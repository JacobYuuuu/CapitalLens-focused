"""Company comparison workspace: two to five companies side by side.

Reuses the screener's per-company metrics row (so the numbers match the screener exactly), adds each company's
five-year operating history from its statements, and compares total-return price performance rebased to 100 on
the first trading day that every company *and* the benchmark have a price. Fiscal years are compared by label;
companies whose fiscal years end in different months are flagged, because "FY2025" then covers different periods.
"""
from __future__ import annotations

import logging

import pandas as pd

from . import screening
from .data import service
from .data.live import DataUnavailable
from .finance.ratios import compute_ratios

log = logging.getLogger("capitallens.compare")
MIN_COMPANIES, MAX_COMPANIES = 2, 5
PERIODS = {"6M": 0.5, "1Y": 1, "3Y": 3, "5Y": 5}

# Series drawn per fiscal year. Values are taken straight from the statements or compute_ratios; None stays None.
SERIES = [
    ("revenue", "Revenue"), ("revenue_growth", "Revenue growth"), ("gross_margin", "Gross margin"),
    ("operating_margin", "Operating margin"), ("net_margin", "Net margin"), ("fcf_margin", "FCF margin"),
    ("roic", "ROIC"), ("roe", "ROE"),
]


def annual_series(fin: dict, ratios: dict) -> dict:
    out = {"fiscal_years": fin["fiscal_years"], "period_ends": fin.get("period_ends"),
           "revenue": fin["income_statement"].get("revenue")}
    for key, _ in SERIES[1:]:
        out[key] = ratios.get(key)
    return out


def rebase(indices: dict[str, pd.Series], start: pd.Timestamp | None) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Inner-join the series on common dates on or after ``start`` and rebase each to 100 on the first one.

    Raises ValueError when the series share no dates in the window."""
    df = pd.concat(indices, axis=1, join="inner").sort_index()
    if start is not None:
        df = df[df.index >= start]
    df = df.dropna()
    if df.empty:
        raise ValueError("These companies have no trading days in common in the selected period.")
    return df / df.iloc[0] * 100.0, df.index[0]


def performance(tickers: list[str], bench: str | None, period: str) -> dict:
    if period not in PERIODS:
        raise ValueError(f"Period must be one of {', '.join(PERIODS)}.")
    idx: dict[str, pd.Series] = {}
    for t in tickers:
        idx[t] = screening._tr_index(t)[0]
    if bench:
        try:
            idx[bench] = screening._tr_index(bench)[0]
        except DataUnavailable:
            bench = None
    last = min(s.index[-1] for s in idx.values())
    start = last - pd.DateOffset(months=int(PERIODS[period] * 12))
    first_common = max(s.index[0] for s in idx.values())
    df, first = rebase(idx, start)
    # Weekly points keep the chart light for 5Y windows; the last day is always kept.
    step = 1 if len(df) <= 300 else 5
    pts = df.iloc[::step]
    if pts.index[-1] != df.index[-1]:
        pts = pd.concat([pts, df.iloc[[-1]]])
    rows = [{"date": d.date().isoformat(), **{k: round(float(v), 3) for k, v in r.items()}} for d, r in pts.iterrows()]
    total = {k: float(df[k].iloc[-1] / 100 - 1) for k in df.columns}
    return {
        "period": period, "start": first.date().isoformat(), "end": df.index[-1].date().isoformat(),
        "rows": rows, "total_return": total, "benchmark": bench,
        "truncated": first > start + pd.Timedelta(days=7),
        "truncated_note": (f"History in common starts {first_common.date().isoformat()}, so the window is shorter than {period}."
                           if first > start + pd.Timedelta(days=7) else None),
    }


def compare(tickers: list[str], period: str = "1Y") -> dict:
    tickers = list(dict.fromkeys(t.strip().upper() for t in tickers if t.strip()))
    if not (MIN_COMPANIES <= len(tickers) <= MAX_COMPANIES):
        raise ValueError(f"Compare between {MIN_COMPANIES} and {MAX_COMPANIES} companies.")
    # Each company's beta is measured against its own benchmark: the Demo Composite for demo companies, SPY for
    # real ones. The performance chart shows a benchmark line only when all companies share one.
    bench_tr: dict[str, pd.Series | None] = {}

    def bench_series(name: str) -> pd.Series | None:
        if name not in bench_tr:
            try:
                bench_tr[name] = screening._tr_index(name)[0]
            except DataUnavailable:
                bench_tr[name] = None
        return bench_tr[name]

    companies, history, skipped = [], {}, []
    for t in tickers:
        try:
            row = screening.company_row(t, bench_series(service.benchmark_for([t])))
            fin = service.financials(t)
            prof = service.profile(t)
            row["source"] = fin.get("source")
            row["period_end"] = (fin.get("period_ends") or [None])[-1]
            row["description"] = prof.get("description")
            companies.append(row)
            history[row["ticker"]] = annual_series(fin, compute_ratios(fin))
        except DataUnavailable as e:
            skipped.append({"ticker": t, "reason": str(e)})
        except Exception:  # noqa: BLE001 - one company's bad filing must not sink the comparison
            log.exception("Comparison could not compute %s", t)
            skipped.append({"ticker": t, "reason": "Metrics could not be computed from this company's filings."})
    if len(companies) < MIN_COMPANIES:
        names = ", ".join(f"{s['ticker']} ({s['reason']})" for s in skipped)
        raise ValueError(f"Fewer than two companies could be compared. Skipped: {names}")
    ok = [c["ticker"] for c in companies]
    benches = {service.benchmark_for([t]) for t in ok}
    perf = performance(ok, benches.pop() if len(benches) == 1 else None, period)
    # Fiscal-year mismatch: companies whose latest year ends in different calendar months.
    months = {c["ticker"]: (c["period_end"] or "")[5:7] for c in companies}
    fy_note = None
    if len({m for m in months.values() if m}) > 1:
        ends = ", ".join(f"{c['ticker']} {c['period_end']}" for c in companies)
        fy_note = f"Latest fiscal years end in different months ({ends}), so the same fiscal-year label covers different periods."
    return {
        "companies": companies, "history": history, "series": [{"key": k, "label": l} for k, l in SERIES],
        "performance": perf, "skipped": skipped, "fiscal_year_note": fy_note,
        "is_demo": all(c["is_demo"] for c in companies), "mixed_data": len({c["is_demo"] for c in companies}) > 1,
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
    }
