"""Earnings analytics on reported quarterly results.

Model-based surprise. Analyst consensus estimates are licensed data with no free source, so
CapitalLens does not show "actual vs estimate". Instead it measures surprise against a
statistical expectation, the seasonal random walk with drift used in the post-earnings-
announcement-drift literature (Foster, Olsen and Shevlin 1984; Bernard and Thomas 1989):

    expected_t  = X_{t-4} + mean(X_{s} - X_{s-4}) over the previous n quarters (n = 4..8)
    SUE_t       = (X_t - expected_t) / stdev(X_{s} - X_{s-4}) over the same quarters

SUE (standardized unexpected earnings) is reported for EPS; revenue surprise is shown as a
percentage of the expected value. Both need at least four earlier year-over-year changes.

Price reaction. The reaction day is the first session that could trade on the news: the
release date itself when results came out before the open or during the session, the next
trading day when they came out after the close. The 1-day reaction is that day's total
return; the 3-day window is the event-study [-1, +1] window: the day before, the reaction day and the
day after, measured from the close two sessions before the reaction day to the close after it.
Excess reaction = stock return minus benchmark return over the same window.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

MIN_DIFFS = 4
MAX_DIFFS = 8


def yoy(rows: list[dict], key: str) -> list[float | None]:
    """Growth versus the same fiscal quarter a year earlier (None when either value is missing
    or the base is not positive)."""
    idx = {(r["fiscal_year"], r["fiscal_quarter"]): r.get(key) for r in rows}
    out = []
    for r in rows:
        prev = idx.get((r["fiscal_year"] - 1, r["fiscal_quarter"]))
        cur = r.get(key)
        out.append(None if cur is None or prev is None or prev <= 0 else cur / prev - 1)
    return out


def seasonal_surprise(rows: list[dict], key: str) -> list[dict | None]:
    """Seasonal random walk with drift expectation, SUE and percentage surprise for each quarter."""
    idx = {(r["fiscal_year"], r["fiscal_quarter"]): r.get(key) for r in rows}
    order = [(r["fiscal_year"], r["fiscal_quarter"]) for r in rows]
    diffs: dict[tuple, float] = {}
    for k in order:
        cur, prev = idx.get(k), idx.get((k[0] - 1, k[1]))
        if cur is not None and prev is not None:
            diffs[k] = cur - prev
    out: list[dict | None] = []
    for i, k in enumerate(order):
        prior = [diffs[p] for p in order[:i] if p in diffs][-MAX_DIFFS:]
        base, cur = idx.get((k[0] - 1, k[1])), idx.get(k)
        if len(prior) < MIN_DIFFS or base is None or cur is None:
            out.append(None)
            continue
        drift = float(np.mean(prior))
        sd = float(np.std(prior, ddof=1))
        expected = base + drift
        out.append({"expected": expected, "drift": drift, "n": len(prior),
                    "sue": (cur - expected) / sd if sd > 0 else None,
                    "surprise_pct": (cur - expected) / abs(expected) if expected not in (0, None) and abs(expected) > 1e-9 else None})
    return out


def match_releases(rows: list[dict], releases: list[dict]) -> list[dict | None]:
    """The earnings release for each quarter: the last Item 2.02 8-K after the period end and on or
    before the 10-Q/10-K filing date (skips mid-quarter updates such as guidance warnings)."""
    out = []
    for r in rows:
        cands = [x for x in releases if r["period_end"] < x["date"] <= (r.get("filed") or r["period_end"])]
        if not cands:   # some filers release with or after the periodic report: take the first within 100 days
            limit = (pd.Timestamp(r["period_end"]) + pd.Timedelta(days=100)).date().isoformat()
            cands = [x for x in releases if r["period_end"] < x["date"] <= limit][:1]
        out.append(cands[-1] if cands else None)
    return out


def reaction_day(index: pd.DatetimeIndex, release_date: str, session: str) -> pd.Timestamp | None:
    d = pd.Timestamp(release_date)
    pos = index.searchsorted(d)              # first trading day on or after the release date
    if pos >= len(index):
        return None
    if session == "after_close" and index[pos] == d:
        pos += 1
    return index[pos] if pos < len(index) else None


def reaction(tr: pd.Series, bench_tr: pd.Series, release_date: str, session: str) -> dict | None:
    """1-day and 3-day total-return reactions and their excess over the benchmark."""
    day = reaction_day(tr.index, release_date, session)
    if day is None:
        return None
    i = tr.index.get_loc(day)
    if i < 2:
        return None
    j = min(i + 1, len(tr) - 1)
    r1 = tr.iloc[i] / tr.iloc[i - 1] - 1
    r3 = tr.iloc[j] / tr.iloc[i - 2] - 1

    def bench(a: pd.Timestamp, b: pd.Timestamp) -> float | None:
        x, y = bench_tr.asof(a), bench_tr.asof(b)
        return None if pd.isna(x) or pd.isna(y) else y / x - 1

    b1, b3 = bench(tr.index[i - 1], day), bench(tr.index[i - 2], tr.index[j])
    return {"reaction_date": str(day.date()), "ret_1d": float(r1), "ret_3d": float(r3) if j > i else None,
            "bench_1d": b1, "excess_1d": float(r1 - b1) if b1 is not None else None,
            "excess_3d": float(r3 - b3) if b3 is not None and j > i else None}


def project_next(rows: list[dict], matched: list[dict | None], as_of: str) -> dict | None:
    """Projected next release: last year's release date for the coming fiscal quarter plus 52 weeks
    (keeps the weekday). A projection from the company's own pattern, not a confirmed date."""
    if not rows:
        return None
    last = rows[-1]
    fy, q = last["fiscal_year"], last["fiscal_quarter"]
    nfy, nq = (fy + 1, 1) if q == 4 else (fy, q + 1)
    prior = next((m for r, m in zip(rows, matched) if m and r["fiscal_year"] == nfy - 1 and r["fiscal_quarter"] == nq), None)
    if prior is None:
        return {"fiscal_year": nfy, "fiscal_quarter": nq, "date": None, "basis": "No release a year earlier to project from."}
    proj = (pd.Timestamp(prior["date"]) + pd.Timedelta(weeks=52)).date().isoformat()
    status = "upcoming" if proj >= as_of else "past_projection"
    return {"fiscal_year": nfy, "fiscal_quarter": nq, "date": proj, "session": prior.get("session"), "status": status,
            "basis": f"Q{nq} FY{nfy - 1} was released on {prior['date']}; projected 52 weeks later."}


def finite(x) -> float | None:
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else x
