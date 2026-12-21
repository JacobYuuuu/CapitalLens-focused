"""Fake SEC EDGAR + Tiingo server for testing live mode without keys or network access.

DEVELOPMENT TOOL ONLY. It answers the same URLs, in the same JSON shapes, as the real providers,
but every number is synthetic: each real ticker is mapped onto one of the fictional demo
companies, and its company name is prefixed with "FAKE". Never point a real deployment at it.

    uvicorn tests.fake_upstream:app --port 8765

then run the backend with
    LIVE_DATA_ENABLED=true TIINGO_API_KEY=test SEC_USER_AGENT="test test@example.com"
    TIINGO_BASE_URL=http://localhost:8765 SEC_BASE_URL=http://localhost:8765
    SEC_WWW_URL=http://localhost:8765 LIVE_FORCE_MARKET_OPEN=true LIVE_QUOTE_TTL_SECONDS=15

Intraday "last" prices drift a little every few seconds so quote refresh is visible.
"""
from __future__ import annotations

import datetime as dt
import math

from fastapi import FastAPI, HTTPException, Query

from app.data import demo
from app.data.live import NEGATE, PER_SHARE, TAGS
from app.data.service import LIVE_INDEX_PROXIES, LIVE_SECTOR_ETFS

app = FastAPI(title="Fake upstream (testing only)")

REAL = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "JNJ", "XOM", "WMT", "COST", "CAT",
        "TSLA", "ORCL"]
ETFS = [*LIVE_INDEX_PROXIES, *LIVE_SECTOR_ETFS.values()]
ALL = REAL + ETFS
SPECS = [s.ticker for s in demo.SPECS]
MAP = {t: SPECS[i % len(SPECS)] for i, t in enumerate(ALL)}
CIK = {t: 900000 + i for i, t in enumerate(REAL)}
BY_CIK = {v: k for k, v in CIK.items()}


@app.get("/files/company_tickers.json")
def tickers():
    return {str(i): {"cik_str": CIK[t], "ticker": t, "title": f"FAKE {t} Corp"} for i, t in enumerate(REAL)}


def _cik(cik: str) -> str:
    t = BY_CIK.get(int(cik.removeprefix("CIK").removesuffix(".json")))
    if not t:
        raise HTTPException(404)
    return t


@app.get("/api/xbrl/companyfacts/{cik}")
def facts(cik: str):
    t = _cik(cik)
    f = demo.financials(MAP[t])
    gaap: dict = {}
    for stmt, lines in TAGS.items():
        for line, tags in lines.items():
            vals = f[stmt].get(line)
            if vals is None:
                continue
            unit = "USD/shares" if line in PER_SHARE else "USD"
            rows = []
            for end, v in zip(f["period_ends"], vals):
                if v is None:
                    continue
                v = abs(v) if line in NEGATE else v
                row = {"end": end, "val": v if line in PER_SHARE else v * 1e6, "form": "10-K", "fp": "FY",
                       "filed": end[:4] + "-12-31", "accn": f"fake-{t}-{end[:4]}"}
                if stmt != "balance_sheet":
                    row["start"] = (dt.date.fromisoformat(end) - dt.timedelta(days=364)).isoformat()
                rows.append(row)
            gaap[tags[0]] = {"units": {unit: rows}}
    shares = [{"end": f["period_ends"][-1], "val": f["shares_outstanding"] * 1e6}]
    return {"facts": {"us-gaap": gaap, "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": shares}}}}}


@app.get("/submissions/{cik}")
def submissions(cik: str):
    t = _cik(cik)
    return {"name": f"FAKE {t} Corp", "sic": "7372", "sicDescription": "Services-Prepackaged Software",
            "exchanges": ["Nasdaq"]}


def _frame(t: str):
    if t.upper() not in MAP:
        raise HTTPException(404)
    return demo.prices(MAP[t.upper()])


@app.get("/tiingo/daily/{t}/prices")
def daily(t: str, startDate: str = "2019-01-01"):
    p = _frame(t)
    f = p["frame"][p["frame"].index >= startDate]
    div, spl = p["dividends"], p["splits"]
    return [{"date": d.date().isoformat() + "T00:00:00.000Z", "open": r.open, "high": r.high, "low": r.low,
             "close": r.close, "volume": r.volume, "divCash": float(div.get(d, 0.0)),
             "splitFactor": float(spl.get(d, 1.0))} for d, r in f.iterrows()]


@app.get("/iex/")
def iex(tickers: str = Query("")):
    now = dt.datetime.now(dt.UTC)
    out = []
    for t in [x for x in tickers.upper().split(",") if x in MAP]:
        close = float(_frame(t)["frame"]["close"].iloc[-1])
        drift = 0.01 * math.sin(now.timestamp() / 20 + len(t))  # moves every few seconds
        last = round(close * (1 + drift), 2)
        out.append({"ticker": t, "tngoLast": last, "last": last, "prevClose": close, "open": close,
                    "high": max(close, last), "low": min(close, last), "volume": 1_000_000,
                    "timestamp": now.isoformat()})
    return out
