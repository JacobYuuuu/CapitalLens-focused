"""Quarterly reported results and earnings-release events.

Live (SEC EDGAR, free):
* Quarterly figures come from XBRL company facts. Three-month facts (80-100 day periods) from
  10-Q and 10-K filings are used as first reported (earliest filing). Fourth quarters are usually
  not tagged on their own, so Q4 = fiscal year (10-K) minus the nine-month year-to-date figure
  from the Q3 10-Q, and is flagged as derived. Derived Q4 EPS is approximate because share
  counts differ between periods.
* Release events are 8-K filings with Item 2.02 ("Results of Operations and Financial
  Condition"). EDGAR's acceptance timestamp (UTC) shows whether results came out before the
  open, during the session or after the close, which decides the reaction day.

Demo: quarterly figures are a synthetic seasonal split of each demo company's annual
statements (quarters sum to the fiscal year), extended three quarters into FY2026 at the last
growth rate, with synthetic release dates. Nothing in the demo is a real result.
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..config import get_settings
from . import demo, live
from .live import SEC_BUCKET, DataUnavailable, _http_get_json, _sec_headers

ET = ZoneInfo("America/New_York")
LINES = ["revenue", "gross_profit", "operating_income", "net_income", "eps_diluted"]
TAGS = {line: live.TAGS["income_statement"][line] for line in LINES}
FLOW_DAYS = {"q": (80, 100), "ytd9": (260, 285), "fy": (350, 380)}


def _norm_end(d: dt.date) -> dt.date:
    """52/53-week years can end in the first days of the next month; count those as the prior month."""
    return d - dt.timedelta(days=7) if d.day <= 7 else d


def fiscal_label(end: dt.date, fye_month: int) -> tuple[int, int]:
    """(fiscal year, fiscal quarter 1-4) of a quarter ending on ``end`` for a year ending in ``fye_month``."""
    n = _norm_end(end)
    q = ((n.month - fye_month - 1) % 12) // 3 + 1
    fy = n.year + (1 if n.month > fye_month else 0)
    return fy, q


def fiscal_year_end_month(mmdd: str | None) -> int:
    """EDGAR's fiscalYearEnd is MMDD. 52/53-week filers can show the first days of the next month
    (J&J: "0101" for a year ending on the Sunday nearest 31 December), which belong to the month before."""
    if not mmdd or len(mmdd) != 4:
        return 12
    m, d = int(mmdd[:2]), int(mmdd[2:])
    return (m - 2) % 12 + 1 if d <= 7 else m


def _facts_by_kind(facts: dict, tags: list[str]) -> dict[str, dict[str, dict]]:
    """For each period kind, {end: fact} using the earliest filing (as first reported).
    Tags are tried in order; a later tag only fills ends the earlier ones lack."""
    out: dict[str, dict[str, dict]] = {k: {} for k in FLOW_DAYS}
    for tag in tags:
        node = facts.get("us-gaap", {}).get(tag)
        if not node:
            continue
        for f in next(iter(node["units"].values())):
            if f.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A") or "start" not in f:
                continue
            days = (dt.date.fromisoformat(f["end"]) - dt.date.fromisoformat(f["start"])).days
            for kind, (lo, hi) in FLOW_DAYS.items():
                if lo <= days <= hi:
                    cur = out[kind].get(f["end"])
                    if cur is None or (cur["_tag"] == tag and f["filed"] < cur["filed"]):
                        out[kind][f["end"]] = {**f, "_tag": tag}
    return out


def quarters_from_facts(facts: dict, fye_month: int, cik: int) -> list[dict]:
    by_line = {line: _facts_by_kind(facts, tags) for line, tags in TAGS.items()}
    rev = by_line["revenue"]
    ends = set(rev["q"])
    for e, f in rev["fy"].items():                     # fiscal year ends give derivable Q4s
        if f.get("form", "").startswith("10-K"):
            ends.add(e)
    rows: dict[str, dict] = {}
    for e in sorted(ends):
        end = dt.date.fromisoformat(e)
        fy, q = fiscal_label(end, fye_month)
        row = {"period_end": e, "fiscal_year": fy, "fiscal_quarter": q, "derived": {}, "filed": None, "form": None,
               "accession": None}
        for line, kinds in by_line.items():
            val, derived, src = None, False, None
            if e in kinds["q"]:
                src = kinds["q"][e]
                val = float(src["val"])
            elif e in kinds["fy"] and q == 4:
                fyf = kinds["fy"][e]
                ytd = next((f for f in kinds["ytd9"].values() if f["start"] == fyf["start"]), None)
                if ytd is not None:
                    val, derived, src = float(fyf["val"]) - float(ytd["val"]), True, fyf
            if val is not None:
                row[line] = round(val, 4) if line == "eps_diluted" else round(val / 1e6, 3)
                if derived:
                    row["derived"][line] = True
                if line == "revenue" or row["filed"] is None:
                    row["filed"], row["form"], row["accession"] = src["filed"], src["form"], src["accn"]
            else:
                row[line] = None
        if row["revenue"] is not None:
            rows[e] = row
    out = sorted(rows.values(), key=lambda r: r["period_end"])
    for r in out:
        if r["accession"]:
            r["filing_url"] = _filing_url(cik, r["accession"])
    return out


def _filing_url(cik: int, accession: str, doc: str | None = None) -> str:
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
    return base + doc if doc else base


def _all_filings(cik: str, subs: dict) -> pd.DataFrame:
    """Recent filings plus the older submission pages when the recent block is short."""
    frames = [pd.DataFrame(subs["filings"]["recent"])]
    recent_oldest = frames[0]["filingDate"].min() if len(frames[0]) else "9999"
    if recent_oldest > (dt.date.today() - dt.timedelta(days=6 * 365)).isoformat():
        for page in subs["filings"].get("files", [])[:3]:
            data, _ = _http_get_json(f"{get_settings().sec_base_url}/submissions/{page['name']}", bucket=SEC_BUCKET,
                                     headers=_sec_headers(), cache_key=f"sec:subs-page:{page['name']}", ttl=7 * 86400)
            frames.append(pd.DataFrame(data))
    return pd.concat(frames, ignore_index=True)


def _session(accepted_utc: str | None) -> tuple[str | None, str]:
    """Local ET timestamp and whether it fell before the open, in the session or after the close."""
    if not accepted_utc:
        return None, "unknown"
    t = dt.datetime.fromisoformat(accepted_utc.replace("Z", "+00:00")).astimezone(ET)
    hm = t.hour * 60 + t.minute
    when = "before_open" if hm < 9 * 60 + 30 else "after_close" if hm >= 16 * 60 else "intraday"
    return t.isoformat(timespec="minutes"), when


def live_earnings(ticker: str) -> dict:
    t = ticker.upper()
    m = live.sec_ticker_map().get(t)
    if not m:
        raise DataUnavailable(f"{t} was not found in the SEC EDGAR ticker list.")
    cik = f"{m['cik']:010d}"
    s = get_settings()
    facts, fetched = _http_get_json(f"{s.sec_base_url}/api/xbrl/companyfacts/CIK{cik}.json", bucket=SEC_BUCKET,
                                    headers=_sec_headers(), cache_key=f"sec:facts:{cik}", ttl=s.cache_ttl_seconds)
    subs, _ = _http_get_json(f"{s.sec_base_url}/submissions/CIK{cik}.json", bucket=SEC_BUCKET,
                             headers=_sec_headers(), cache_key=f"sec:subs:{cik}", ttl=86400)
    fye_month = fiscal_year_end_month(subs.get("fiscalYearEnd"))
    quarters = quarters_from_facts(facts.get("facts", {}), fye_month, m["cik"])
    filings = _all_filings(cik, subs)

    releases = []
    for _, f in filings[(filings["form"] == "8-K") & filings["items"].astype(str).str.contains("2.02", regex=False)].iterrows():
        local, when = _session(f.get("acceptanceDateTime"))
        releases.append({"date": f["filingDate"], "accepted_et": local, "session": when, "accession": f["accessionNumber"],
                         "url": _filing_url(m["cik"], f["accessionNumber"], f.get("primaryDocument") or None),
                         "index_url": _filing_url(m["cik"], f["accessionNumber"])})
    releases.sort(key=lambda r: r["date"])
    periodic = filings[filings["form"].isin(["10-K", "10-Q", "8-K"])].head(400)
    recent_filings = []
    for _, f in periodic.iterrows():
        if f["form"] == "8-K" and "2.02" not in str(f.get("items")):
            continue
        recent_filings.append({"form": f["form"], "filed": f["filingDate"], "period": f.get("reportDate") or None,
                               "accession": f["accessionNumber"], "items": f.get("items") or None,
                               "url": _filing_url(m["cik"], f["accessionNumber"], f.get("primaryDocument") or None),
                               "description": f.get("primaryDocDescription") or None})
    return {"ticker": t, "name": m["name"], "cik": m["cik"], "fiscal_year_end_month": fye_month, "quarters": quarters,
            "releases": releases, "filings": recent_filings[:24], "is_demo": False,
            "source": {"name": "SEC EDGAR (XBRL company facts and filing index)", "kind": "live", "retrieved_at": fetched,
                       "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"}}


# ---------------------------------------------------------------------------------- demo
@lru_cache(maxsize=32)
def demo_earnings(ticker: str) -> dict:
    t = ticker.upper()
    spec = demo.SPEC_BY_TICKER[t]
    fin = demo.financials(t)
    inc = fin["income_statement"]
    rng = np.random.default_rng(sum(map(ord, t)) * 7919)
    season = np.array([0.235, 0.245, 0.250, 0.270]) + rng.normal(0, 0.006, 4)
    quarters = []
    years = list(fin["fiscal_years"])
    annual = {y: {k: inc[k][i] for k in ("revenue", "gross_profit", "operating_income", "net_income", "shares_diluted")}
              for i, y in enumerate(years)}
    g = spec.growth[-1]
    annual[years[-1] + 1] = {k: (v * (1 + g) if k != "shares_diluted" else v) for k, v in annual[years[-1]].items()}
    for y in years + [years[-1] + 1]:
        a = annual[y]
        w_rev = season * (1 + rng.normal(0, 0.012, 4))
        w_rev = w_rev / w_rev.sum()
        w_inc = w_rev * (1 + rng.normal(0, 0.06, 4))
        w_inc = w_inc / w_inc.sum()
        nq = 3 if y > years[-1] else 4
        for q in range(nq):
            end = (pd.Timestamp(f"{y}-01-01") + pd.offsets.QuarterEnd(q + 1)).date()
            row = {"period_end": end.isoformat(), "fiscal_year": y, "fiscal_quarter": q + 1, "derived": {}}
            for k in ("revenue", "gross_profit"):
                row[k] = a[k] * w_rev[q]
            for k in ("operating_income", "net_income"):
                row[k] = a[k] * w_inc[q]
            row["eps_diluted"] = row["net_income"] / a["shares_diluted"]
            lag = int(rng.integers(24, 36))
            rel = pd.Timestamp(end) + pd.Timedelta(days=lag)
            rel = rel + pd.offsets.BDay(0)   # roll a weekend date forward to Monday
            row["release"] = rel.date().isoformat()
            row["filed"] = (rel + pd.offsets.BDay(4 if q < 3 else 20)).date().isoformat()
            row["form"] = "10-K" if q == 3 else "10-Q"
            row["accession"] = None
            quarters.append(row)
    as_of = demo.DEMO_AS_OF.date().isoformat()
    quarters = [r for r in quarters if r["release"] <= as_of]
    releases = [{"date": r["release"], "accepted_et": f"{r['release']}T16:05-05:00", "session": "after_close",
                 "accession": None, "url": None, "index_url": None} for r in quarters]
    for r in quarters:
        r.pop("release")
    return {"ticker": t, "name": spec.name, "cik": None, "fiscal_year_end_month": 12, "quarters": quarters,
            "releases": releases, "filings": [], "is_demo": True,
            "source": {**demo.DEMO_SOURCE, "retrieved_at": demo.DEMO_AS_OF.isoformat(),
                       "note": "Synthetic quarters: a seasonal split of the demo annual statements, extended into FY2026."}}
