"""Macroeconomic data: FRED when a (free) FRED_API_KEY is set, otherwise the original publishers.

Sources
-------
* FRED API (St. Louis Fed) - every series below, plus release names and release calendars.
  Free key: https://fred.stlouisfed.org/docs/api/api_key.html. FRED's keyless CSV download refuses
  automated clients, so it is not used.
* Without a key, the series whose original publisher offers a keyless official API:
    - U.S. Treasury daily par yield curve (home.treasury.gov) - 1M..30Y yields, 2Y, 10Y, 10Y-2Y
    - New York Fed effective federal funds rate (markets.newyorkfed.org), from March 2016
    - BLS public API v1 - CPI, core CPI (seasonally adjusted) and the unemployment rate
  GDP, consumer sentiment, ICE BofA credit spreads, crude oil and the NBER recession indicator are
  distributed through FRED only, so they are reported as unavailable without a key - never filled.

Every observation keeps its own date. Responses are cached in the database (12 h, or a year for
completed Treasury years) and the last good copy is served for up to 30 days if a source is down.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import logging
import threading
from dataclasses import dataclass
from typing import Any, Callable

import httpx
import pandas as pd

from ..config import get_settings
from ..db import cache_get, cache_put
from .live import STALE_MAX_SECONDS, DataUnavailable
from .ratelimit import TokenBucket

log = logging.getLogger("capitallens.macro")
FRED_BUCKET = TokenBucket(2)          # FRED allows 120 requests/minute
PUBLIC_BUCKET = TokenBucket(2)
TTL = 12 * 3600
HISTORY_START = "2000-01-01"
FRED_SERIES_URL = "https://fred.stlouisfed.org/series/{id}"
TREASURY_URL = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"


@dataclass(frozen=True)
class Series:
    key: str
    title: str
    group: str
    unit: str                 # "%", "index", "$/bbl", "pp"
    fred_id: str
    description: str
    transform: str = "level"  # "level" | "yoy" (12-month % change of an index level)
    fallback: str | None = None
    copyright: str | None = None


SERIES: list[Series] = [
    Series("fed_funds", "Effective fed funds rate", "Rates", "%", "DFF",
           "Volume-weighted median rate on overnight federal funds transactions.", fallback="nyfed"),
    Series("ust_2y", "2-year Treasury yield", "Rates", "%", "DGS2", "Constant-maturity par yield, 2 years.", fallback="treasury:2 Yr"),
    Series("ust_10y", "10-year Treasury yield", "Rates", "%", "DGS10", "Constant-maturity par yield, 10 years.", fallback="treasury:10 Yr"),
    Series("spread_10y_2y", "10Y minus 2Y spread", "Rates", "pp", "T10Y2Y",
           "10-year less 2-year constant-maturity yield. Negative = inverted curve.", fallback="treasury:spread"),
    Series("cpi_yoy", "CPI inflation", "Inflation", "%", "CPIAUCSL",
           "CPI for all urban consumers, seasonally adjusted; 12-month % change.", "yoy", fallback="bls:CUSR0000SA0"),
    Series("core_cpi_yoy", "Core CPI inflation", "Inflation", "%", "CPILFESL",
           "CPI less food and energy, seasonally adjusted; 12-month % change.", "yoy", fallback="bls:CUSR0000SA0L1E"),
    Series("gdp_growth", "Real GDP growth", "Growth", "%", "A191RL1Q225SBEA",
           "Real GDP, % change from the prior quarter, seasonally adjusted annual rate (BEA)."),
    Series("unemployment", "Unemployment rate", "Growth", "%", "UNRATE", "Civilian unemployment rate, seasonally adjusted.",
           fallback="bls:LNS14000000"),
    Series("sentiment", "Consumer sentiment", "Growth", "index", "UMCSENT", "University of Michigan index of consumer sentiment (1966:Q1 = 100).",
           copyright="© University of Michigan; shown via FRED with attribution."),
    Series("ig_spread", "IG corporate OAS", "Credit", "%", "BAMLC0A0CM", "ICE BofA US Corporate Index option-adjusted spread.",
           copyright="© ICE Data Indices, LLC; used with permission via FRED. FRED distributes only recent history."),
    Series("hy_spread", "High-yield OAS", "Credit", "%", "BAMLH0A0HYM2", "ICE BofA US High Yield Index option-adjusted spread.",
           copyright="© ICE Data Indices, LLC; used with permission via FRED. FRED distributes only recent history."),
    Series("wti", "WTI crude oil", "Commodities", "$/bbl", "DCOILWTICO", "Cushing, OK spot price (EIA)."),
    Series("brent", "Brent crude oil", "Commodities", "$/bbl", "DCOILBRENTEU", "Europe spot price FOB (EIA)."),
]
SERIES_BY_KEY = {s.key: s for s in SERIES}
CURVE_TENORS = [("1 Mo", "1M", 1 / 12), ("3 Mo", "3M", 0.25), ("6 Mo", "6M", 0.5), ("1 Yr", "1Y", 1), ("2 Yr", "2Y", 2),
                ("3 Yr", "3Y", 3), ("5 Yr", "5Y", 5), ("7 Yr", "7Y", 7), ("10 Yr", "10Y", 10), ("20 Yr", "20Y", 20), ("30 Yr", "30Y", 30)]

# NBER business-cycle peaks and troughs (https://www.nber.org/research/business-cycle-dating), used
# for recession shading only when FRED's USREC series is unavailable. As of the latest NBER
# announcement included in this build; NBER dates recessions months after they begin.
NBER_RECESSIONS = [("2001-04-01", "2001-11-30"), ("2008-01-01", "2009-06-30"), ("2020-03-01", "2020-04-30")]
NBER_NOTE = "NBER chronology as of this build (latest trough April 2020); NBER announces turning points with a lag."


# ------------------------------------------------------------------------------- fetching
def _cached(key: str, ttl: int, fetch: Callable[[], Any]) -> tuple[Any, str]:
    hit = cache_get(key, ttl)
    if hit is not None:
        return hit["data"], hit["fetched_at"]
    try:
        data = fetch()
        return data, cache_put(key, data)
    except (DataUnavailable, httpx.HTTPError, ValueError, KeyError) as e:
        stale = cache_get(key, STALE_MAX_SECONDS)
        if stale is None:
            raise DataUnavailable(f"{key.split(':')[0]} unavailable: {e}") from e
        log.warning("Serving stale macro cache for %s: %s", key, e)
        return stale["data"], stale["fetched_at"]


def _get(url: str, bucket: TokenBucket, **kw) -> httpx.Response:
    bucket.acquire()
    r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "CapitalLens research app"}, **kw)
    if r.status_code >= 400:
        raise DataUnavailable(f"HTTP {r.status_code} from {url.split('/')[2]}")
    return r


def fred_key() -> str | None:
    return get_settings().fred_api_key or None


def _fred(path: str, **params) -> dict:
    r = _get(f"https://api.stlouisfed.org/fred/{path}", FRED_BUCKET,
             params={**params, "api_key": fred_key(), "file_type": "json"})
    return r.json()


def fred_observations(series_id: str) -> tuple[list[list], str]:
    def fetch():
        obs = _fred("series/observations", series_id=series_id, observation_start=HISTORY_START)["observations"]
        return [[o["date"], float(o["value"])] for o in obs if o["value"] not in (".", "")]   # "." = no observation
    return _cached(f"fred:obs:{series_id}", TTL, fetch)


def fred_release(series_id: str) -> dict | None:
    """Release name/link plus the latest and next scheduled release dates."""
    def fetch():
        rel = _fred("series/release", series_id=series_id)["releases"][0]
        today = dt.date.today()
        dates = _fred("release/dates", release_id=rel["id"], include_release_dates_with_no_data="true",
                      realtime_start=(today - dt.timedelta(days=400)).isoformat(), realtime_end="9999-12-31",
                      sort_order="asc", limit=1000)["release_dates"]
        days = sorted({d["date"] for d in dates})
        past = [d for d in days if d <= today.isoformat()]
        future = [d for d in days if d > today.isoformat()]
        return {"name": rel["name"], "link": rel.get("link"), "last_release": past[-1] if past else None,
                "next_release": future[0] if future else None}
    try:
        return _cached(f"fred:rel:{series_id}", TTL, fetch)[0]
    except DataUnavailable as e:
        log.warning("No release calendar for %s: %s", series_id, e)
        return None


def parse_treasury_csv(text: str) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        d = dt.datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat()
        rows.append({"date": d, **{k: float(v) for k, v in r.items() if k != "Date" and v not in ("", "N/A")}})
    return sorted(rows, key=lambda x: x["date"])


def treasury_curve(start_year: int) -> tuple[list[dict], str]:
    rows: list[dict] = []
    fetched = ""
    this_year = dt.date.today().year
    for y in range(start_year, this_year + 1):
        def fetch(y=y):
            r = _get(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all",
                     PUBLIC_BUCKET, params={"type": "daily_treasury_yield_curve", "field_tdr_date_value": str(y), "page": "", "_format": "csv"})
            return parse_treasury_csv(r.text)
        part, f = _cached(f"treasury:{y}", TTL if y == this_year else 365 * 86400, fetch)
        rows += part
        fetched = max(fetched, f)
    return rows, fetched


def nyfed_effr() -> tuple[dict, str]:
    def fetch():
        r = _get("https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json", PUBLIC_BUCKET,
                 params={"startDate": "2016-03-01", "endDate": dt.date.today().isoformat()})
        rates = sorted(r.json()["refRates"], key=lambda x: x["effectiveDate"])
        last = rates[-1]
        return {"obs": [[x["effectiveDate"], float(x["percentRate"])] for x in rates],
                "target": [last.get("targetRateFrom"), last.get("targetRateTo")]}
    return _cached("nyfed:effr", TTL, fetch)


def bls_series(ids: list[str], start_year: int) -> tuple[dict[str, list[list]], str]:
    """BLS API v1 (no key): at most 10 years per request, 25 requests per day - cached for 12 h."""
    def fetch():
        out: dict[str, list[list]] = {i: [] for i in ids}
        end = dt.date.today().year
        y0 = start_year
        while y0 <= end:
            y1 = min(y0 + 9, end)
            PUBLIC_BUCKET.acquire()
            r = httpx.post("https://api.bls.gov/publicAPI/v1/timeseries/data/", timeout=30,
                           json={"seriesid": ids, "startyear": str(y0), "endyear": str(y1)})
            body = r.json()
            if body.get("status") != "REQUEST_SUCCEEDED":
                raise DataUnavailable("BLS: " + "; ".join(body.get("message") or ["request failed"]))
            for s in body["Results"]["series"]:
                for o in s["data"]:
                    if o["period"].startswith("M") and o["period"] != "M13" and o["value"] not in ("-", ""):
                        out[s["seriesID"]].append([f"{o['year']}-{o['period'][1:]}-01", float(o["value"])])
            y0 = y1 + 1
        return {k: sorted(v) for k, v in out.items()}
    return _cached("bls:" + ",".join(ids) + f":{start_year}", TTL, fetch)


# ------------------------------------------------------------------------------ transforms
def yoy(obs: list[list]) -> list[list]:
    """12-month % change of a monthly index; a month without the value 12 months earlier is skipped."""
    by = {d: v for d, v in obs}
    out = []
    for d, v in obs:
        y, m = int(d[:4]), int(d[5:7])
        prev = by.get(f"{y - 1:04d}-{m:02d}-01")
        if prev:
            out.append([d, (v / prev - 1) * 100])
    return out


def thin(obs: list[list], daily_days: int = 760) -> list[list]:
    """Keep daily points for the last ~2 years and the last observation of each week before that."""
    if len(obs) < 2:
        return obs
    cutoff = (dt.date.fromisoformat(obs[-1][0]) - dt.timedelta(days=daily_days)).isoformat()
    old, recent = [o for o in obs if o[0] < cutoff], [o for o in obs if o[0] >= cutoff]
    if not old:
        return recent
    s = pd.Series([v for _, v in old], index=pd.to_datetime([d for d, _ in old]))
    wk = s.groupby(s.index.to_period("W-FRI")).tail(1)
    return [[d.date().isoformat(), float(v)] for d, v in wk.items()] + recent


def recession_periods(usrec: list[list]) -> list[list[str]]:
    """Contiguous runs of USREC == 1 -> [first month, last day of last month]."""
    out, start, last = [], None, None
    for d, v in usrec:
        if v >= 1 and start is None:
            start = d
        if v < 1 and start is not None:
            out.append([start, (pd.Timestamp(last) + pd.offsets.MonthEnd(0)).date().isoformat()]); start = None
        last = d
    if start is not None:
        out.append([start, (pd.Timestamp(last) + pd.offsets.MonthEnd(0)).date().isoformat()])
    return out


def _stats(obs: list[list]) -> dict:
    if not obs:
        return {}
    last_d, last_v = obs[-1]
    def ago(days):
        target = (dt.date.fromisoformat(last_d) - dt.timedelta(days=days)).isoformat()
        prior = [v for d, v in obs if d <= target]
        return prior[-1] if prior else None
    y = ago(365)
    return {"last_date": last_d, "last": last_v, "prior": obs[-2][1] if len(obs) > 1 else None,
            "year_ago": y, "change_1y": None if y is None else last_v - y}


# ------------------------------------------------------------------------------ assembly
_LOCK = threading.Lock()


def dashboard() -> dict:
    """All macro series, the yield curve and recession periods, with per-series source metadata."""
    if not get_settings().macro_data_enabled:
        raise DataUnavailable("Macro data is disabled (MACRO_DATA_ENABLED=false).")
    with _LOCK:
        return _dashboard()


def _dashboard() -> dict:
    key = fred_key()
    out: dict[str, dict] = {}
    treasury: tuple[list[dict], str] | None = None
    bls: tuple[dict, str] | None = None
    errors: list[str] = []

    def get_treasury():
        nonlocal treasury
        if treasury is None:
            treasury = treasury_curve(dt.date.today().year - 10)
        return treasury

    for s in SERIES:
        entry: dict[str, Any] = {"key": s.key, "title": s.title, "group": s.group, "unit": s.unit, "description": s.description,
                                 "copyright": s.copyright, "obs": [], "release": None, "available": False}
        try:
            if key:
                raw, fetched = fred_observations(s.fred_id)
                entry["source"] = {"name": "FRED, Federal Reserve Bank of St. Louis", "series_id": s.fred_id,
                                   "url": FRED_SERIES_URL.format(id=s.fred_id), "retrieved_at": fetched}
                entry["release"] = fred_release(s.fred_id)
            elif s.fallback and s.fallback.startswith("treasury:"):
                rows, fetched = get_treasury()
                col = s.fallback.split(":")[1]
                raw = ([[r["date"], round(r["10 Yr"] - r["2 Yr"], 4)] for r in rows if "10 Yr" in r and "2 Yr" in r] if col == "spread"
                       else [[r["date"], r[col]] for r in rows if col in r])
                entry["source"] = {"name": "U.S. Department of the Treasury, daily par yield curve", "url": TREASURY_URL, "retrieved_at": fetched,
                                   "note": "Equivalent to FRED " + s.fred_id + (" (computed as 10 Yr - 2 Yr)" if col == "spread" else "")}
            elif s.fallback == "nyfed":
                data, fetched = nyfed_effr()
                raw = data["obs"]
                entry["target_range"] = data["target"]
                entry["source"] = {"name": "Federal Reserve Bank of New York, EFFR", "url": "https://www.newyorkfed.org/markets/reference-rates/effr",
                                   "retrieved_at": fetched, "note": "History from March 2016 (NY Fed API)."}
            elif s.fallback and s.fallback.startswith("bls:"):
                if bls is None:
                    ids = [x.fallback.split(":")[1] for x in SERIES if x.fallback and x.fallback.startswith("bls:")]
                    bls = bls_series(ids, dt.date.today().year - 10)
                sid = s.fallback.split(":")[1]
                raw, fetched = bls[0][sid], bls[1]
                entry["source"] = {"name": "U.S. Bureau of Labor Statistics", "series_id": sid,
                                   "url": f"https://data.bls.gov/timeseries/{sid}", "retrieved_at": fetched}
            else:
                entry["unavailable_reason"] = "Distributed through FRED only. Add a free FRED_API_KEY to load it."
                out[s.key] = entry
                continue
            obs = yoy(raw) if s.transform == "yoy" else raw
            entry["obs"] = thin(obs)
            entry["stats"] = _stats(obs)
            entry["available"] = bool(obs)
            if s.transform == "yoy" and raw:
                entry["index_last"] = raw[-1]
        except DataUnavailable as e:
            entry["unavailable_reason"] = str(e)
            errors.append(f"{s.title}: {e}")
        out[s.key] = entry

    # Yield curve (Treasury is the original publisher whether or not a FRED key is set).
    curve: dict[str, Any] = {"available": False}
    try:
        rows, fetched = get_treasury()
        last = rows[-1]
        def snap(days):
            t = (dt.date.fromisoformat(last["date"]) - dt.timedelta(days=days)).isoformat()
            prior = [r for r in rows if r["date"] <= t]
            return prior[-1] if prior else None
        snaps = [("Latest", last), ("1 month ago", snap(30)), ("1 year ago", snap(365))]
        curve = {"available": True, "tenors": [{"label": lbl, "years": yrs, "col": col} for col, lbl, yrs in CURVE_TENORS],
                 "snapshots": [{"label": n, "date": r["date"], "yields": {lbl: r.get(col) for col, lbl, _ in CURVE_TENORS}}
                               for n, r in snaps if r],
                 "source": {"name": "U.S. Department of the Treasury, daily par yield curve", "url": TREASURY_URL, "retrieved_at": fetched}}
    except DataUnavailable as e:
        curve["unavailable_reason"] = str(e)
        errors.append(f"Yield curve: {e}")

    # Recession shading
    recessions: dict[str, Any] = {"periods": [list(p) for p in NBER_RECESSIONS], "source": "NBER", "note": NBER_NOTE}
    if key:
        try:
            usrec, fetched = fred_observations("USREC")
            recessions = {"periods": recession_periods(usrec), "source": "FRED USREC (NBER-based)",
                          "note": "NBER-based recession indicator; months from the period after the peak through the trough.",
                          "url": FRED_SERIES_URL.format(id="USREC"), "retrieved_at": fetched}
        except DataUnavailable as e:
            errors.append(f"Recession indicator: {e}")

    return {"series": [out[s.key] for s in SERIES], "curve": curve, "recessions": recessions,
            "fred_key_configured": bool(key), "errors": errors,
            "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}
