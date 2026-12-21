"""Data-access facade: routes each request to the demo universe or live providers and returns
uniform structures that always carry a ``source`` block (provider, kind demo|live, timestamp)."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from ..config import get_settings
from . import demo, live
from .live import DataUnavailable

log = logging.getLogger("capitallens.service")

# Index levels are not free to redistribute, so live mode tracks each index through its ETF.
LIVE_INDEX_PROXIES = {
    "SPY": "S&P 500 (SPY ETF)",
    "QQQ": "Nasdaq-100 (QQQ ETF)",
    "IWM": "Russell 2000 (IWM ETF)",
    "DIA": "Dow Jones (DIA ETF)",
}
LIVE_SECTOR_ETFS = {
    "Information Technology": "XLK", "Health Care": "XLV", "Financials": "XLF",
    "Consumer Discretionary": "XLY", "Communication Services": "XLC", "Industrials": "XLI",
    "Consumer Staples": "XLP", "Energy": "XLE", "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB",
}


def live_enabled() -> bool:
    s = get_settings()
    return s.live_data_enabled and not s.public_demo  # a public demo never spends the owner's API quota


def live_prices() -> bool:
    s = get_settings()
    return bool(live_enabled() and s.tiingo_api_key)


def live_universe_tickers() -> list[str]:
    return [t.strip().upper() for t in get_settings().live_universe.split(",") if t.strip()]


# Sectors of the default live universe (GICS). SEC only reports SIC industry codes, which do not
# line up with the sector ETFs on the dashboard; other tickers fall back to SEC's SIC description.
LIVE_GICS = {
    "AAPL": "Information Technology", "MSFT": "Information Technology", "NVDA": "Information Technology",
    "AVGO": "Information Technology", "AMZN": "Consumer Discretionary", "GOOGL": "Communication Services",
    "META": "Communication Services", "JNJ": "Health Care", "CVX": "Energy", "WMT": "Consumer Staples",
    "COST": "Consumer Staples", "CAT": "Industrials",
}


# Default comparable-company sets for well-known US issuers: business-model peers that file 10-Ks with
# the SEC (banks and foreign filers are left out because the industrial template does not fit them).
# These are starting points only; users can change the peer group on the Comparables page.
LIVE_PEERS: dict[str, list[str]] = {
    "AAPL": ["MSFT", "GOOGL", "AMZN", "META"], "MSFT": ["AAPL", "GOOGL", "ORCL", "CRM"],
    "NVDA": ["AVGO", "AMD", "QCOM", "INTC"], "AMZN": ["WMT", "COST", "GOOGL", "MSFT"],
    "GOOGL": ["META", "MSFT", "AMZN", "AAPL"], "GOOG": ["META", "MSFT", "AMZN", "AAPL"],
    "META": ["GOOGL", "NFLX", "MSFT", "AMZN"], "AVGO": ["NVDA", "QCOM", "TXN", "AMD"],
    "TSLA": ["GM", "F", "RIVN"], "JNJ": ["PFE", "MRK", "ABBV", "LLY"], "LLY": ["JNJ", "MRK", "ABBV", "PFE"],
    "PFE": ["JNJ", "MRK", "ABBV", "BMY"], "MRK": ["JNJ", "PFE", "ABBV", "LLY"], "ABBV": ["JNJ", "MRK", "PFE", "LLY"],
    "UNH": ["CVS", "ELV", "CI"], "CVX": ["COP", "EOG"], "XOM": ["CVX", "COP", "EOG"],
    "WMT": ["COST", "TGT", "AMZN", "HD"], "COST": ["WMT", "TGT", "AMZN"], "HD": ["LOW", "WMT", "TGT"],
    "PG": ["KO", "PEP", "CL", "KMB"], "KO": ["PEP", "PG", "MDLZ", "KDP"], "PEP": ["KO", "MDLZ", "KDP", "PG"],
    "MCD": ["SBUX", "YUM", "CMG"], "SBUX": ["MCD", "CMG", "YUM"], "NKE": ["LULU", "DECK", "VFC"],
    "DIS": ["NFLX", "CMCSA", "WBD"], "NFLX": ["DIS", "WBD", "CMCSA"],
    "ADBE": ["CRM", "MSFT", "ORCL", "INTU"], "CRM": ["ORCL", "MSFT", "ADBE", "NOW"], "ORCL": ["MSFT", "CRM", "IBM", "NOW"],
    "CSCO": ["ANET", "HPE", "IBM"], "INTC": ["AMD", "NVDA", "TXN", "QCOM"], "AMD": ["NVDA", "INTC", "AVGO", "QCOM"],
    "QCOM": ["AVGO", "NVDA", "TXN", "AMD"], "TXN": ["ADI", "MCHP", "NXPI", "QCOM"], "IBM": ["ACN", "ORCL", "MSFT"],
    "CAT": ["DE", "CMI"], "DE": ["CAT", "AGCO", "CMI"], "BA": ["LMT", "RTX", "GD", "NOC"],
    "GE": ["RTX", "HON", "LMT"], "HON": ["GE", "MMM", "EMR", "ETN"], "UPS": ["FDX", "EXPD"],
    "T": ["VZ", "TMUS", "CMCSA"], "VZ": ["T", "TMUS", "CMCSA"], "UBER": ["LYFT", "DASH", "ABNB"],
    "V": ["MA", "PYPL", "FI"], "MA": ["V", "PYPL", "FI"], "PYPL": ["V", "MA", "FI"],
}


def default_peers(ticker: str) -> list[str]:
    """Curated peers if we have them, else the other live-universe companies in the same sector."""
    t = ticker.upper()
    if t in LIVE_PEERS:
        return [p for p in LIVE_PEERS[t] if p != t]
    sector = LIVE_GICS.get(t)
    return [u for u in live_universe_tickers() if u != t and sector and LIVE_GICS.get(u) == sector][:5]


def default_tracked() -> list[str]:
    """Everything the dashboard shows in live mode, so one quote request covers it all."""
    return [*LIVE_INDEX_PROXIES, *LIVE_SECTOR_ETFS.values(), *live_universe_tickers()]


def is_demo(ticker: str) -> bool:
    return demo.is_demo_ticker(ticker)


def _require_live(ticker: str) -> None:
    if not live_enabled():
        raise DataUnavailable(
            f"'{ticker.upper()}' is not in the demo universe. Live data is disabled; set LIVE_DATA_ENABLED=true "
            "(SEC EDGAR needs no key; prices need a free TIINGO_API_KEY) or choose a demo ticker.")


def search(query: str) -> list[dict]:
    q = query.upper().strip()
    results = [
        {"ticker": s.ticker, "name": s.name, "sector": s.sector, "is_demo": True}
        for s in demo.SPECS if not q or s.ticker.startswith(q) or q in s.name.upper()
    ]
    if live_enabled() and q:
        try:
            results += [r for r in live.sec_search(q) if not demo.is_demo_ticker(r["ticker"])]
        except DataUnavailable:
            pass
    return results[:20]


def universe() -> list[dict]:
    """Companies shown on the dashboard: the live universe in live mode, else the demo set."""
    if live_prices():
        names = {}
        try:
            names = live.sec_ticker_map()
        except DataUnavailable:
            pass
        return [{"ticker": t, "name": names.get(t, {}).get("name", t), "sector": LIVE_GICS.get(t, "—"),
                 "industry": "", "is_demo": False} for t in live_universe_tickers()]
    return [{"ticker": s.ticker, "name": s.name, "sector": s.sector, "industry": s.industry, "is_demo": True}
            for s in demo.SPECS]


def profile(ticker: str) -> dict:
    t = ticker.upper()
    if t in demo.SPEC_BY_TICKER:
        return demo.profile(t)
    _require_live(t)
    prof = live.sec_financials(t)[1]
    return {**prof, "sector": LIVE_GICS.get(t, prof["sector"]), "default_peers": default_peers(t)}


def financials(ticker: str) -> dict:
    t = ticker.upper()
    if t in demo.SPEC_BY_TICKER:
        return demo.financials(t)
    _require_live(t)
    return live.sec_financials(t)[0]


DEMO_FILING_LAG_DAYS = 75


def pit_fundamentals(ticker: str) -> list[dict]:
    """Point-in-time annual fundamentals (see ``live.sec_pit_fundamentals``). Demo statements
    are synthetic, so each demo fiscal year is treated as filed 75 days after its period end."""
    t = ticker.upper()
    if t in demo.SPEC_BY_TICKER:
        fin = demo.financials(t)
        inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
        out = []
        for i, end in enumerate(fin["period_ends"]):
            avail = (pd.Timestamp(end) + pd.Timedelta(days=DEMO_FILING_LAG_DAYS)).date().isoformat()
            g = lambda d, k: d.get(k, [None] * (i + 1))[i]  # noqa: E731
            out.append({"period_end": end, "fiscal_year": fin["fiscal_years"][i], "available": avail, "accession": None,
                        "revenue": g(inc, "revenue"), "net_income": g(inc, "net_income"), "eps_diluted": g(inc, "eps_diluted"),
                        "shares_diluted": g(inc, "shares_diluted"), "operating_income": g(inc, "operating_income"),
                        "total_equity": g(bal, "total_equity"), "long_term_debt": g(bal, "long_term_debt"),
                        "short_term_debt": g(bal, "short_term_debt"), "operating_cash_flow": g(cf, "operating_cash_flow"),
                        "capital_expenditures": g(cf, "capital_expenditures")})
        return out
    _require_live(t)
    return live.sec_pit_fundamentals(t)


def prices(ticker: str) -> dict:
    t = ticker.upper()
    if demo.is_demo_ticker(t):
        p = demo.prices(t)
        return {**p, "source": {**demo.DEMO_SOURCE, "retrieved_at": demo.DEMO_AS_OF.isoformat()}}
    _require_live(t)
    p = live.tiingo_prices(t)
    live.track(default_tracked())  # first quote request then covers the whole dashboard
    return live.overlay_quote(p, live.iex_quotes([t]).get(t))


def benchmark_for(tickers: list[str]) -> str:
    """Demo portfolios are benchmarked to the synthetic Demo Composite; live ones to SPY."""
    if all(is_demo(t) for t in tickers):
        return demo.DEMO_BENCHMARK
    if any(is_demo(t) for t in tickers):
        raise DataUnavailable("A portfolio cannot mix demonstration and live securities.")
    return "SPY"


def quote(ticker: str) -> dict:
    p = prices(ticker)
    f = p["frame"]
    close = f["close"]
    last, prev = float(close.iloc[-1]), float(close.iloc[-2])
    yr = close[close.index > close.index[-1] - pd.Timedelta(days=365)]
    from ..finance.timeseries import split_adjusted
    adj = split_adjusted(close, p["splits"])
    def ret(days: int) -> float | None:
        past = adj[adj.index <= adj.index[-1] - pd.Timedelta(days=days)]
        return None if past.empty else float(adj.iloc[-1] / past.iloc[-1] - 1)
    ytd_base = adj[adj.index < pd.Timestamp(adj.index[-1].year, 1, 1)]
    return {
        "ticker": ticker.upper(), "price": last, "previous_close": prev, "change": last - prev,
        "change_pct": last / prev - 1, "as_of": close.index[-1].date().isoformat(),
        "high_52w": float(split_adjusted(yr, p["splits"]).max()), "low_52w": float(split_adjusted(yr, p["splits"]).min()),
        "avg_volume_3m": float(f["volume"].iloc[-63:].mean()),
        "return_1m": ret(30), "return_1y": ret(365),
        "return_ytd": None if ytd_base.empty else float(adj.iloc[-1] / ytd_base.iloc[-1] - 1),
        "is_demo": is_demo(ticker), "source": p["source"], "quote_time": p["source"].get("quote_time"),
    }


def ohlcv(ticker: str, start: str | None = None) -> dict:
    """Split-adjusted OHLCV for charting plus 50/200-day moving averages."""
    p = prices(ticker)
    from ..finance.timeseries import split_factor_series
    f = p["frame"].copy()
    sf = split_factor_series(f.index, p["splits"])
    for c in ("open", "high", "low", "close"):
        f[c] = f[c] / sf
    f["volume"] = f["volume"] * sf
    f["sma50"] = f["close"].rolling(50).mean()
    f["sma200"] = f["close"].rolling(200).mean()
    if start:
        f = f[f.index >= pd.Timestamp(start)]
    # Vectorised (no iterrows): this is the largest payload on the dashboard.
    out = f.astype(float).round(4)
    out = out.astype(object).where(out.notna(), None)
    out.insert(0, "date", [d.date().isoformat() for d in f.index])
    rows = out.to_dict("records")
    return {"ticker": ticker.upper(), "rows": rows, "adjustment": "split-adjusted (not dividend-adjusted)",
            "splits": [{"date": d.date().isoformat(), "ratio": float(r)} for d, r in p["splits"].items()],
            "is_demo": is_demo(ticker), "source": p["source"]}


def indices() -> list[dict]:
    if live_prices():
        live.track(default_tracked())
        items = LIVE_INDEX_PROXIES.items()
    else:
        items = [(k, v["name"]) for k, v in demo.INDICES.items()]
    out = []
    for t, name in items:
        q = quote(t)
        spark = prices(t)["frame"]["close"].iloc[-120:]
        out.append({**q, "name": name, "sparkline": [round(float(x), 2) for x in spark.values]})
    return out


def sector_performance() -> dict:
    periods = {"1D": 1, "1W": 5, "1M": 21, "3M": 63, "YTD": None, "1Y": 252}
    if live_prices():
        live.track(default_tracked())
        series = {s: prices(etf)["frame"]["close"] for s, etf in LIVE_SECTOR_ETFS.items()}
        series = {s: c.pct_change().fillna(0) for s, c in series.items()}
        source = {"name": "Tiingo (SPDR sector ETFs as proxies)", "kind": "live",
                  "retrieved_at": prices("XLK")["source"].get("retrieved_at")}
    else:
        series = demo.sector_index_returns()
        source = {**demo.DEMO_SOURCE, "retrieved_at": demo.DEMO_AS_OF.isoformat()}
    rows = []
    for sector, r in series.items():
        wealth = (1 + r).cumprod()
        row = {"sector": sector}
        for label, n in periods.items():
            if n is None:
                base = wealth[wealth.index < pd.Timestamp(wealth.index[-1].year, 1, 1)]
                row[label] = float(wealth.iloc[-1] / base.iloc[-1] - 1) if not base.empty else None
            else:
                row[label] = float(wealth.iloc[-1] / wealth.iloc[-1 - n] - 1)
        rows.append(row)
    return {"sectors": rows, "source": source, "as_of": str(next(iter(series.values())).index[-1].date())}


def daily_returns(ticker: str) -> pd.Series:
    from ..finance.timeseries import total_return_index
    p = prices(ticker)
    tr = total_return_index(p["frame"]["close"], p["dividends"], p["splits"])
    return tr.pct_change(fill_method=None)


def beta_estimate(ticker: str, years: int = 2) -> dict:
    from ..finance.wacc import regression_beta
    bench = demo.DEMO_BENCHMARK if is_demo(ticker) else "SPY"
    a, m = daily_returns(ticker), daily_returns(bench)
    cutoff = a.index[-1] - pd.Timedelta(days=365 * years)
    try:
        b = regression_beta(a[a.index > cutoff], m[m.index > cutoff])
    except ValueError:
        b = {"raw_beta": 1.0, "adjusted_beta": 1.0, "r_squared": None, "observations": 0}
    return {**b, "benchmark": bench, "window_years": years,
            "method": "OLS of daily total returns vs benchmark, Blume-adjusted (0.67 x raw + 0.33)"}


def current_price(ticker: str) -> float:
    return float(prices(ticker)["frame"]["close"].iloc[-1])


def market_overview() -> list[dict]:
    """Key valuation metrics for the dashboard universe. A company whose live data cannot be
    loaded is skipped rather than failing the whole table."""
    if not live_prices():
        return [snapshot(s.ticker) for s in demo.SPECS]
    out = []
    for t in live_universe_tickers():
        try:
            out.append(snapshot(t))
        except DataUnavailable as e:
            log.warning("Skipping %s in market overview: %s", t, e)
    return out


def snapshot(ticker: str) -> dict:
    from ..finance.ratios import compute_ratios, valuation_multiples
    prof = profile(ticker)
    fin = financials(ticker)
    q = quote(ticker)
    v = valuation_multiples(fin, q["price"], fin["shares_outstanding"])
    r = compute_ratios(fin)
    return {"ticker": prof["ticker"], "name": prof["name"], "sector": prof["sector"], "price": q["price"],
            "change_pct": q["change_pct"], "return_ytd": q["return_ytd"], "market_cap": v["market_cap"],
            "enterprise_value": v["enterprise_value"], "pe": v["pe"], "ev_ebitda": v["ev_ebitda"], "ps": v["ps"],
            "pb": v["pb"], "revenue_growth": r["revenue_growth"][-1], "operating_margin": r["operating_margin"][-1],
            "is_demo": prof["is_demo"]}


def clean(obj):
    """Make numpy/pandas values JSON-safe (NaN/inf -> None)."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if not np.isfinite(f) else f
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.isoformat()
    return obj
