"""Use-case layer for the stock screener: build one metrics row per covered company.

The screener covers the platform's *coverage universe* only - the 13 fictional demo companies in
demo mode, or the configured ``LIVE_UNIVERSE`` in live mode - because every row needs full SEC
statements plus a year of daily prices, and free price-data tiers limit how many tickers can be
loaded. The universe is disclosed in the API response and on the page.
"""
from __future__ import annotations

import io
import logging
import threading
import time
from dataclasses import asdict

import pandas as pd

from . import analysis
from .data import demo, service
from .data import live as live_data
from .data.live import DataUnavailable
from .finance import dcf, screener
from .finance.ratios import compute_ratios, valuation_multiples
from .finance.timeseries import total_return_index

log = logging.getLogger("capitallens.screener")
_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()
CACHE_SECONDS = 120


def _tr_index(ticker: str) -> tuple[pd.Series, dict]:
    p = service.prices(ticker)
    return total_return_index(p["frame"]["close"], p["dividends"], p["splits"]), p


def company_row(ticker: str, bench_tr: pd.Series | None) -> dict:
    prof = service.profile(ticker)
    fin = service.financials(ticker)
    tr, p = _tr_index(ticker)
    price = float(p["frame"]["close"].iloc[-1])
    val = valuation_multiples(fin, price, fin["shares_outstanding"])
    row = {
        "ticker": prof["ticker"], "name": prof["name"], "sector": prof.get("sector"), "industry": prof.get("industry"),
        "price": price, "is_demo": prof["is_demo"], "as_of": p["frame"].index[-1].date().isoformat(),
        **screener.fundamental_metrics(fin, compute_ratios(fin), val),
        **screener.price_metrics(tr, bench_tr),
        "dividend_yield": screener.ttm_dividend_yield(p["dividends"], p["splits"], price, p["frame"].index[-1]),
        "fiscal_year": fin["fiscal_years"][-1],
    }
    try:
        d = analysis.dcf_defaults(ticker)
        res = dcf.run_dcf(dcf.DCFAssumptions(**d["assumptions"]))
        row["dcf_value"], row["dcf_upside"] = res["value_per_share"], res["upside"]
    except (ValueError, ZeroDivisionError, DataUnavailable) as e:  # model not defined (e.g. WACC <= g)
        row["dcf_value"], row["dcf_upside"], row["dcf_error"] = None, None, str(e)
    return row


def universe_rows() -> dict:
    live = service.live_prices()
    key = "live" if live else "demo"
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    tickers = service.live_universe_tickers() if live else [s.ticker for s in demo.SPECS]
    bench = "SPY" if live else demo.DEMO_BENCHMARK
    try:
        bench_tr = _tr_index(bench)[0]
    except DataUnavailable:
        bench_tr = None
    rows, skipped = [], []
    for t in tickers:
        try:
            rows.append(company_row(t, bench_tr))
        except DataUnavailable as e:
            log.warning("Screener skipped %s: %s", t, e)
            skipped.append({"ticker": t, "reason": str(e)})
        except Exception:  # noqa: BLE001 - one bad filing must not take down the whole screen
            log.exception("Screener could not compute metrics for %s", t)
            skipped.append({"ticker": t, "reason": "Metrics could not be computed from this company's filings."})
    out = {
        "rows": rows, "skipped": skipped, "benchmark": bench, "is_demo": not live,
        "price_source": live_data.provider_name() if live else None,
        "universe": {
            "name": "Live coverage universe" if live else "Demo coverage universe (fictional companies)",
            "tickers": tickers,
            "description": (f"{len(tickers)} US large caps configured in LIVE_UNIVERSE. Fundamentals: SEC EDGAR 10-K "
                            f"(latest fiscal year). Prices and dividends: {live_data.provider_name()}. Add tickers to "
                            "LIVE_UNIVERSE to widen the screen; each one uses free-tier price requests." if live else
                            f"{len(tickers)} fictional companies with synthetic statements and prices, for demonstration only."),
            "survivorship_note": "The universe is today's company list, so it contains only companies that exist now.",
        },
        "fields": [asdict(f) for f in screener.FIELDS],
        "presets": screener.PRESETS,
        "unavailable": {"forward_pe": "Needs analyst estimates; no free, redistributable source is used, so it is always blank."},
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
    }
    with _LOCK:
        _CACHE[key] = (time.time(), out)
    return out


def export_xlsx(columns: list[dict], rows: list[dict], title: str, note: str) -> bytes:
    """Write the screen exactly as shown (columns and order chosen by the user) to a workbook."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Screen"
    ws["A1"] = title; ws["A1"].font = Font(bold=True, size=14, color="0D1522")
    ws["A2"] = note; ws["A2"].font = Font(italic=True, color="5F6B7D")
    fmt = {"money": '#,##0.00', "pct": "0.0%", "mult": '0.0"x"', "num": "0.00"}
    for j, c in enumerate(columns, start=1):
        cell = ws.cell(row=4, column=j, value=c["label"])
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0D1522")
        cell.alignment = Alignment(horizontal="left" if j == 1 else "right")
        ws.column_dimensions[cell.column_letter].width = 26 if c["key"] in ("name", "industry") else 13
    for i, r in enumerate(rows, start=5):
        for j, c in enumerate(columns, start=1):
            v = r.get(c["key"])
            cell = ws.cell(row=i, column=j, value=v)          # missing values stay empty, never 0
            if c.get("fmt") in fmt and v is not None:
                cell.number_format = fmt[c["fmt"]]
    ws.freeze_panes = "B5"
    ws.sheet_properties.tabColor = "059669"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
