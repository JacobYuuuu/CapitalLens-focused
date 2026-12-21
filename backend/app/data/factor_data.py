"""Factor return data.

Live securities use the Fama-French 5-factor (2x3) and momentum daily returns from the
Kenneth R. French Data Library (Tuck School of Business, Dartmouth). The files are free to
download; CapitalLens fetches them on demand, caches them, cites the library and does not
redistribute them. French's returns are in percent and are converted to decimals here.

The demo companies are fictional, so regressing them on real-world factors would be
meaningless. For demo securities CapitalLens builds a demonstration factor set from the 13
demo stocks with the same characteristic sorts Fama and French use (size, book-to-market,
operating profitability, asset growth, prior 12-1 month return), equal-weighting the top and
bottom thirds. Thirteen stocks are far too few for these factors to mean anything
economically: they show the method, and are labelled as demo data.
"""
from __future__ import annotations

import io
import logging
import re
import threading
import zipfile
from functools import lru_cache

import httpx
import numpy as np
import pandas as pd

from ..config import get_settings
from ..db import cache_get, cache_put
from . import demo, service
from .live import STALE_MAX_SECONDS, DataUnavailable

log = logging.getLogger("capitallens.factors")

FRENCH_BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FRENCH_FILES = {"ff5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip", "mom": "F-F_Momentum_Factor_daily_CSV.zip"}
FRENCH_PAGE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html"
FACTORS = ["MKT", "SMB", "HML", "RMW", "CMA", "MOM"]
CACHE_TTL = 86400
_LOCK = threading.Lock()


def parse_french_csv(text: str) -> pd.DataFrame:
    """Parse a French library daily CSV: free-text preamble, a header line starting with a comma,
    YYYYMMDD rows in percent, then a copyright line. Only the first data block is read."""
    lines = text.splitlines()
    header = None
    rows: list[list[str]] = []
    for ln in lines:
        s = ln.strip()
        if header is None:
            if s.startswith(","):
                header = [h.strip() for h in s.split(",")[1:]]
            continue
        if re.match(r"^\d{8}\s*,", s):
            rows.append([p.strip() for p in s.split(",")])
        elif rows:
            break
    if header is None or not rows:
        raise DataUnavailable("Unrecognised Fama-French file format.")
    idx = pd.to_datetime([r[0] for r in rows], format="%Y%m%d")
    vals = np.array([[float(x) for x in r[1:len(header) + 1]] for r in rows]) / 100.0
    return pd.DataFrame(vals, index=idx, columns=header)


def _download(name: str) -> str:
    try:
        r = httpx.get(FRENCH_BASE + FRENCH_FILES[name], timeout=30, follow_redirects=True)
    except httpx.HTTPError as e:
        raise DataUnavailable(f"Could not reach the Kenneth French Data Library: {e}") from e
    if r.status_code != 200:
        raise DataUnavailable(f"Kenneth French Data Library returned HTTP {r.status_code}.")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return z.read(z.namelist()[0]).decode("latin-1")


def _french_frame(name: str) -> tuple[pd.DataFrame, str]:
    key = f"french:{name}:daily"
    cached = cache_get(key, CACHE_TTL)
    if cached is None:
        try:
            df = parse_french_csv(_download(name))
            payload = {"index": [d.strftime("%Y-%m-%d") for d in df.index], "columns": list(df.columns),
                       "values": df.round(6).values.tolist()}
            fetched = cache_put(key, payload)
            return df, fetched
        except DataUnavailable as e:
            cached = cache_get(key, STALE_MAX_SECONDS)
            if cached is None:
                raise
            log.warning("Serving stale Fama-French data: %s", e)
    d = cached["data"]
    return pd.DataFrame(d["values"], index=pd.to_datetime(d["index"]), columns=d["columns"]), cached["fetched_at"]


def french_factors() -> dict:
    """Daily MKT (=Mkt-RF), SMB, HML, RMW, CMA, MOM and RF, as decimals."""
    with _LOCK:
        ff5, f1 = _french_frame("ff5")
        mom, _ = _french_frame("mom")
    df = ff5.rename(columns={"Mkt-RF": "MKT"}).join(mom.rename(columns={mom.columns[0]: "MOM"}), how="inner")
    return {"frame": df[FACTORS + ["RF"]], "is_demo": False,
            "source": {"name": "Kenneth R. French Data Library (Fama-French 5 factors 2x3 and momentum, daily)",
                       "kind": "live", "url": FRENCH_PAGE, "retrieved_at": f1,
                       "note": f"Factor data through {df.index[-1].date()}; the library updates monthly with a lag."}}


# ------------------------------------------------------------------------------ demo factors
def _demo_characteristics(date: pd.Timestamp, closes: pd.DataFrame, fins: dict, splits: dict) -> pd.DataFrame:
    """Characteristics known on ``date``: the latest fiscal year filed (period end + 75 days) before it."""
    rows = {}
    for t, fin in fins.items():
        avail = [i for i, e in enumerate(fin["period_ends"])
                 if pd.Timestamp(e) + pd.Timedelta(days=service.DEMO_FILING_LAG_DAYS) < date]
        if not avail:
            continue
        i = avail[-1]
        end = pd.Timestamp(fin["period_ends"][i])
        inc, bal = fin["income_statement"], fin["balance_sheet"]
        px = closes[t].asof(date)
        split = 1.0
        for sd, r in splits[t].items():
            if end < pd.Timestamp(sd) <= date:
                split *= float(r)
        shares = inc["shares_diluted"][i] * split
        mcap = px * shares
        eq = bal["total_equity"][i]
        assets = bal["total_assets"]
        rows[t] = {
            "size": mcap,
            "bm": eq / mcap if eq and eq > 0 and mcap > 0 else np.nan,
            "op": inc["operating_income"][i] / eq if eq and eq > 0 else np.nan,
            "inv": assets[i] / assets[i - 1] - 1 if i >= 1 and assets[i - 1] else np.nan,
        }
    return pd.DataFrame(rows).T


def _spread(values: pd.Series, rets: pd.Series, high_minus_low: bool = True) -> float:
    v = values.dropna()
    if len(v) < 6:
        return np.nan
    k = len(v) // 3
    srt = v.sort_values()
    lo, hi = srt.index[:k], srt.index[-k:]
    d = rets[hi].mean() - rets[lo].mean()
    return d if high_minus_low else -d


@lru_cache(maxsize=1)
def demo_factors() -> dict:
    tickers = list(demo.SPEC_BY_TICKER)
    px = {t: demo.prices(t) for t in tickers}
    closes = pd.DataFrame({t: p["frame"]["close"] for t, p in px.items()})
    from ..finance.timeseries import total_return_index
    tr = pd.DataFrame({t: total_return_index(p["frame"]["close"], p["dividends"], p["splits"]) for t, p in px.items()})
    rets = tr.pct_change(fill_method=None)
    fins = {t: demo.financials(t) for t in tickers}
    splits = {t: p["splits"] for t, p in px.items()}
    bp = demo.prices(demo.DEMO_BENCHMARK)
    bench = total_return_index(bp["frame"]["close"], bp["dividends"], bp["splits"]).pct_change(fill_method=None)
    rf_d = (1 + get_settings().risk_free_rate) ** (1 / 252) - 1

    months = rets.index.to_series().groupby(rets.index.to_period("M")).first()
    out = []
    chars = None
    mom_sig = None
    for day in rets.index[1:]:
        if day in months.values:          # monthly rebalance on the month's first trading day
            chars = _demo_characteristics(day, closes, fins, splits)
            i = tr.index.get_loc(day)
            mom_sig = tr.iloc[i - 21] / tr.iloc[i - 252] - 1 if i >= 252 else None
        if chars is None or chars.empty:
            continue
        r = rets.loc[day]
        out.append({"date": day, "MKT": bench.loc[day] - rf_d,
                    "SMB": _spread(chars["size"], r, high_minus_low=False),
                    "HML": _spread(chars["bm"], r), "RMW": _spread(chars["op"], r),
                    "CMA": _spread(chars["inv"], r, high_minus_low=False),
                    "MOM": _spread(mom_sig, r) if mom_sig is not None else np.nan, "RF": rf_d})
    df = pd.DataFrame(out).set_index("date")
    return {"frame": df, "is_demo": True,
            "source": {**demo.DEMO_SOURCE, "name": "CapitalLens demonstration factors (built from the 13 demo stocks)",
                       "retrieved_at": demo.DEMO_AS_OF.isoformat(),
                       "note": "Characteristic-sorted long-short portfolios (top minus bottom third, equal-weighted, "
                               "rebalanced monthly on fundamentals filed by then). Market = Demo Composite 500 less a "
                               "constant risk-free rate. Each demo stock is also one of the 13 stocks the factors are built from, "
                               "which inflates the fit. For showing the method only."}}


def factors_for(tickers: list[str]) -> dict:
    demo_flags = {service.is_demo(t) for t in tickers}
    if len(demo_flags) > 1:
        raise DataUnavailable("Factor analysis cannot mix demonstration and live securities.")
    if demo_flags == {True}:
        return demo_factors()
    if not service.live_enabled():
        raise DataUnavailable("Live data is off, so real factor data is not loaded.")
    return french_factors()

