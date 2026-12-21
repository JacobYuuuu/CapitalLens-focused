"""Use-case layer for the strategy backtester: load the universe, run the engine, attach disclosures."""
from __future__ import annotations

from .config import get_settings
from .data import demo, service
from .data.live import DataUnavailable
from .finance import backtest
from .finance.timeseries import total_return_index

MAX_TICKERS = 30


def defaults() -> dict:
    live = service.live_prices()
    tickers = service.live_universe_tickers() if live else [s.ticker for s in demo.SPECS]
    return {
        "is_demo": not live, "universe": tickers, "benchmark": "SPY" if live else demo.DEMO_BENCHMARK,
        "strategies": [{"id": k, "name": v} for k, v in backtest.STRATEGIES.items()],
        "screen_fields": backtest.PIT_SCREEN_FIELDS, "frequencies": list(backtest.FREQS),
        "data_start": "2019-01-02" if live else "2020-01-02",
        "end": None, "risk_free_rate": get_settings().risk_free_rate, "max_tickers": MAX_TICKERS,
    }


def run(body: dict) -> dict:
    d = defaults()
    tickers = [t.strip().upper() for t in (body.get("tickers") or d["universe"]) if t.strip()]
    tickers = list(dict.fromkeys(tickers))
    if len(tickers) > MAX_TICKERS:
        raise ValueError(f"Use at most {MAX_TICKERS} tickers (each one is a price and SEC download).")
    bench = (body.get("benchmark") or d["benchmark"]).upper()
    try:
        bp = service.prices(bench)
    except DataUnavailable as e:
        raise ValueError(f"Benchmark {bench}: {e}") from e
    bench_tr = total_return_index(bp["frame"]["close"], bp["dividends"], bp["splits"])
    needs_pit = body.get("strategy") in backtest.FUNDAMENTAL

    def load(t: str):
        p = service.prices(t)
        pit = service.pit_fundamentals(t) if needs_pit else []
        return p, pit

    assets, skipped = backtest.build_assets(tickers, load)
    cfg = backtest.Config(
        strategy=body.get("strategy", "equal_weight"), start=body.get("start") or d["data_start"],
        end=body.get("end") or bench_tr.index[-1].date().isoformat(),
        initial_capital=float(body.get("initial_capital", 100_000)), rebalance=body.get("rebalance", "monthly"),
        cost_bps=float(body.get("cost_bps", 10)), max_weight=float(body.get("max_weight", 1.0)),
        cash_weight=float(body.get("cash_weight", 0.0)), cash_rate=float(body.get("cash_rate", 0.0)),
        top_n=int(body.get("top_n", 5)), fast=int(body.get("fast", 50)), slow=int(body.get("slow", 200)),
        filters=list(body.get("filters") or []), rf=get_settings().risk_free_rate)
    out = backtest.run(cfg, assets, bench_tr, bench)
    is_demo = all(service.is_demo(t) for t in [a.ticker for a in assets] + [bench])
    out["universe"] = [a.ticker for a in assets]
    out["skipped"] = skipped
    out["is_demo"] = is_demo
    out["reliability"] = (
        "Synthetic demo data: this run shows how the engine works and says nothing about real markets." if is_demo else
        "Historical prices and SEC filings, with the survivorship bias and limits listed below. "
        "Treat the result as a description of the past, not an expected return.")
    out["sources"] = ([{"name": "CapitalLens demo generator", "note": "Fictional companies; fundamentals treated as filed 75 days after year end."}]
                      if is_demo else
                      [{"name": "Tiingo end-of-day prices", "note": "As-traded closes, cash dividends and split factors from 2019-01-02."},
                       {"name": "SEC EDGAR XBRL companyfacts", "note": "Annual 10-K values as originally filed, usable from the filing date."}])
    out["limitations"] = limitations(cfg, out, is_demo)
    return out


def limitations(cfg: backtest.Config, out: dict, is_demo: bool) -> list[str]:
    lim = [
        "Survivorship bias: the universe is a list of companies chosen today, so it excludes firms that were delisted, "
        "acquired or went bankrupt during the test. Real strategies would have held some of them.",
        "Signals use data available at the close of the signal day; trades fill at the next day's close at the closing "
        "price plus the cost assumption. Real fills, market impact and taxes are not modelled.",
        "Dividends are reinvested in the paying stock on the ex-date; splits are handled through the total-return index.",
        f"Cash earns {cfg.cash_rate:.2%} a year. Sharpe and alpha use a constant {cfg.rf:.2%} risk-free rate, not the historical T-bill path.",
    ]
    if cfg.strategy in backtest.FUNDAMENTAL:
        lim.append("Fundamentals are the annual 10-K values as first filed, used only after the filing date. Annual data "
                   "updates once a year, so signals can be up to 15 months old. Market cap uses weighted-average diluted shares.")
    if out["metrics"]["years"] < 3:
        lim.append(f"Short sample: {out['metrics']['years']:.1f} years. Annualized statistics from under three years are unstable.")
    if len(out["universe"]) < 10:
        lim.append(f"Small universe ({len(out['universe'])} securities): results depend heavily on a few names.")
    if is_demo:
        lim.insert(0, "All prices and statements are synthetic (demo mode).")
    return lim
