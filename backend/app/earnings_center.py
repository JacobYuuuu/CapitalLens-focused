"""Earnings center: reported quarterly results, model-based surprise, price reactions, filings."""
from __future__ import annotations

import logging
import threading
import time

from .data import demo, earnings_data, service
from .data.live import DataUnavailable
from .finance import earnings as er
from .finance.timeseries import total_return_index

log = logging.getLogger("capitallens.earnings")
_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()
CACHE_SECONDS = 600

DATA_NOTES = {
    "reported": "Reported results are from the company's 10-Q and 10-K filings as first filed (SEC XBRL). "
                "Fourth quarters marked 'derived' are the fiscal year less the first nine months.",
    "estimates": "Analyst consensus estimates are not shown: they are licensed data with no free, redistributable "
                 "source. Surprise here is model-based (seasonal random walk), not versus consensus.",
    "guidance": "Company guidance is not shown: it is not published in structured SEC data. Read it in the "
                "results press release (8-K, Exhibit 99.1) linked for each quarter.",
    "transcripts": "Earnings-call transcripts are copyrighted and have no free licensed source. The press release "
                   "and the 10-Q/10-K are the primary documents and are linked instead.",
    "dates": "Release dates and times are EDGAR acceptance timestamps of Item 2.02 8-K filings. Next dates are "
             "projected from last year's pattern, not confirmed by the company.",
}

DEMO_NOTES = {
    "reported": "Demo quarters are synthetic: a seasonal split of the fictional company's annual statements, so the "
                "four quarters of each fiscal year add up to it. FY2026 quarters extend the last growth rate.",
    "dates": "Demo release dates and times are synthetic. Next dates are projected from last year's pattern.",
}


def _raw(ticker: str) -> dict:
    t = ticker.upper()
    if demo.is_demo_ticker(t):
        return earnings_data.demo_earnings(t)
    service._require_live(t)
    return earnings_data.live_earnings(t)


def _tr(ticker: str):
    p = service.prices(ticker)
    return total_return_index(p["frame"]["close"], p["dividends"], p["splits"])


def analyze(ticker: str) -> dict:
    t = ticker.upper()
    with _LOCK:
        hit = _CACHE.get(t)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    raw = _raw(t)
    rows = raw["quarters"][-24:]
    if not rows:
        raise DataUnavailable(f"No quarterly results were found in {t}'s XBRL filings.")
    matched = er.match_releases(rows, raw["releases"])
    rev_yoy, eps_yoy, ni_yoy = er.yoy(rows, "revenue"), er.yoy(rows, "eps_diluted"), er.yoy(rows, "net_income")
    eps_s, rev_s = er.seasonal_surprise(rows, "eps_diluted"), er.seasonal_surprise(rows, "revenue")

    try:
        tr = _tr(t)
        bench = service.benchmark_for([t])
        btr = _tr(bench)
    except DataUnavailable as e:
        log.warning("No prices for earnings reactions of %s: %s", t, e)
        tr = btr = None
        bench = None

    out_rows = []
    for i, r in enumerate(rows):
        rel = matched[i]
        react = er.reaction(tr, btr, rel["date"], rel["session"]) if (rel and tr is not None) else None
        rev, gp, oi, ni = r.get("revenue"), r.get("gross_profit"), r.get("operating_income"), r.get("net_income")
        out_rows.append({
            **{k: r.get(k) for k in ("period_end", "fiscal_year", "fiscal_quarter", "revenue", "gross_profit",
                                     "operating_income", "net_income", "eps_diluted", "filed", "form", "filing_url")},
            "label": f"Q{r['fiscal_quarter']} FY{r['fiscal_year']}",
            "derived": sorted(r.get("derived", {})),
            "gross_margin": gp / rev if gp is not None and rev else None,
            "operating_margin": oi / rev if oi is not None and rev else None,
            "net_margin": ni / rev if ni is not None and rev else None,
            "revenue_yoy": rev_yoy[i], "eps_yoy": eps_yoy[i], "net_income_yoy": ni_yoy[i],
            "eps_surprise": eps_s[i], "revenue_surprise": rev_s[i],
            "release": rel, "reaction": react,
        })

    as_of = (demo.DEMO_AS_OF.date().isoformat() if raw["is_demo"]
             else str(tr.index[-1].date()) if tr is not None else rows[-1]["period_end"])
    nxt = er.project_next(rows, matched, as_of)
    reacts = [r["reaction"] for r in out_rows if r["reaction"]]
    abs_moves = [abs(x["ret_1d"]) for x in reacts]
    summary = {
        "quarters": len(out_rows),
        "avg_abs_move_1d": sum(abs_moves) / len(abs_moves) if abs_moves else None,
        "positive_reactions": sum(1 for x in reacts if x["ret_1d"] > 0),
        "reactions": len(reacts),
        "beats_model": sum(1 for r in out_rows if r["eps_surprise"] and r["eps_surprise"]["sue"] is not None and r["eps_surprise"]["sue"] > 0),
        "with_model": sum(1 for r in out_rows if r["eps_surprise"] and r["eps_surprise"]["sue"] is not None),
    }
    res = {"ticker": t, "name": raw["name"], "fiscal_year_end_month": raw["fiscal_year_end_month"],
           "quarters": out_rows, "next": nxt, "filings": raw["filings"], "benchmark": bench, "summary": summary,
           "as_of": as_of, "is_demo": raw["is_demo"], "source": raw["source"],
           "notes": {**DATA_NOTES, **DEMO_NOTES} if raw["is_demo"] else DATA_NOTES}
    with _LOCK:
        _CACHE[t] = (time.time(), res)
    return res


def calendar() -> dict:
    """Projected next releases for the coverage universe (demo + live tickers on the dashboard)."""
    tickers = [u["ticker"] for u in service.universe()]
    rows, errors = [], []
    for t in tickers:
        try:
            a = analyze(t)
        except Exception as e:  # one filer's odd data must not break the calendar
            log.warning("Earnings calendar skipped %s: %s", t, e)
            errors.append({"ticker": t, "reason": str(e) if isinstance(e, DataUnavailable) else "Could not parse filings."})
            continue
        last = a["quarters"][-1]
        rows.append({"ticker": t, "name": a["name"], "is_demo": a["is_demo"], "next": a["next"],
                     "last_label": last["label"], "last_release": (last["release"] or {}).get("date"),
                     "last_reaction": (last["reaction"] or {}).get("ret_1d"),
                     "last_eps_yoy": last["eps_yoy"], "last_revenue_yoy": last["revenue_yoy"]})
    rows.sort(key=lambda r: ((r["next"] or {}).get("date") or "9999"))
    demo_only = all(r["is_demo"] for r in rows)
    return {"rows": rows, "skipped": errors, "note": DEMO_NOTES["dates"] if demo_only else DATA_NOTES["dates"]}
