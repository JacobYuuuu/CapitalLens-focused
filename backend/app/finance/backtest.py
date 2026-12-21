"""Strategy backtesting engine.

Timing (no look-ahead)
----------------------
* A signal on day *t* uses only prices up to the close of *t* and only fundamentals whose 10-K was
  filed **before** *t* (point-in-time records, values as originally reported).
* Trades execute at the close of the next trading day, *t+1*.

Mechanics
---------
* Positions are held in units of each security's total-return index (split- and dividend-adjusted),
  so dividends are reinvested in the paying stock on the ex-date and splits need no special case.
* Valuation ratios use as-traded prices with per-share data restated for splits after the filing.
  Market cap = weighted-average diluted shares (split-adjusted) x as-traded close.
* Transaction costs: ``cost_bps`` on every dollar traded, including the initial purchase.
* Position limit: weights above ``max_weight`` are capped and the excess re-spread pro rata over
  uncapped names; anything that cannot be placed stays in cash. ``cash_weight`` is held back first.
* Cash earns ``cash_rate`` (annual, simple daily accrual).
* The benchmark is bought at the same close as the first portfolio trade, with no costs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from . import screener
from .portfolio import risk_metrics
from .timeseries import TRADING_DAYS

STRATEGIES = {
    "buy_hold": "Buy and hold",
    "equal_weight": "Equal weight",
    "market_cap": "Market-cap weight",
    "ma_crossover": "Moving-average crossover",
    "momentum": "Momentum (12-1)",
    "value": "Value (earnings yield)",
    "growth": "Growth (revenue growth)",
    "dividend": "Dividend yield",
    "screen": "Custom screen",
}
FUNDAMENTAL = {"market_cap", "value", "growth", "screen"}
PIT_SCREEN_FIELDS = ["market_cap", "pe", "ps", "pb", "fcf_yield", "dividend_yield", "revenue_growth", "eps_growth",
                     "operating_margin", "net_margin", "roe", "debt_to_equity", "beta", "volatility",
                     "momentum_12_1", "return_6m", "return_1y"]
FREQS = ("daily", "weekly", "monthly", "quarterly", "annual")


@dataclass
class Config:
    strategy: str
    start: str
    end: str
    initial_capital: float = 100_000.0
    rebalance: str = "monthly"
    cost_bps: float = 10.0
    max_weight: float = 1.0
    cash_weight: float = 0.0
    cash_rate: float = 0.0
    top_n: int = 5
    fast: int = 50
    slow: int = 200
    filters: list[dict] = field(default_factory=list)
    rf: float = 0.0


@dataclass
class Asset:
    ticker: str
    close: pd.Series            # as-traded close
    tr: pd.Series               # total-return index
    splits: pd.Series
    dividends: pd.Series
    pit: list[dict]             # point-in-time annual records, sorted by "available"


# ------------------------------------------------------------------------- helpers
def rebalance_flags(dates: pd.DatetimeIndex, freq: str) -> np.ndarray:
    """True on the last trading day of each period (the signal day)."""
    if freq == "daily":
        return np.ones(len(dates), dtype=bool)
    key = {"weekly": dates.to_period("W-FRI"), "monthly": dates.to_period("M"), "quarterly": dates.to_period("Q"),
           "annual": dates.to_period("Y")}[freq]
    k = np.asarray(key.astype(str))
    flags = np.zeros(len(dates), dtype=bool)
    flags[:-1] = k[:-1] != k[1:]
    flags[-1] = True
    return flags


def cap_weights(w: dict[str, float], cap: float) -> dict[str, float]:
    """Water-fill: clip at ``cap`` and redistribute the excess pro rata; the residual goes to cash."""
    w = {k: v for k, v in w.items() if v > 0}
    if cap >= 1 or not w:
        return w
    capped: dict[str, float] = {}
    free = dict(w)
    budget = sum(w.values())
    for _ in range(len(w) + 1):
        total_free = sum(free.values())
        if total_free <= 0:
            break
        scale = (budget - sum(capped.values())) / total_free
        over = {k for k, v in free.items() if v * scale > cap + 1e-12}
        if not over:
            return {**capped, **{k: v * scale for k, v in free.items()}}
        for k in over:
            capped[k] = cap
            free.pop(k)
    return capped


def split_factor_between(splits: pd.Series, after: pd.Timestamp, upto: pd.Timestamp) -> float:
    f = 1.0
    for d, r in splits.items():
        d = pd.Timestamp(d)
        if after < d <= upto:
            f *= float(r)
    return f


def pit_record(pit: list[dict], d: pd.Timestamp, back: int = 0) -> dict | None:
    """The latest record filed strictly before ``d`` (``back`` = 1 gives the one before it)."""
    avail = [r for r in pit if pd.Timestamp(r["available"]) < d]
    return avail[-1 - back] if len(avail) > back else None


def _ratio(a, b, positive=True):
    if a is None or b is None or b == 0 or (positive and b < 0):
        return None
    return a / b


PRICE_WINDOW = 400  # rows of price history handed to price_metrics (needs 253)


def metrics_at(a: Asset, i: int, d: pd.Timestamp, bench_tr: pd.Series | None) -> dict:
    """Point-in-time metrics for one security at signal day ``d`` (row ``i`` of its aligned series)."""
    # price_metrics looks back at most a year (TRADING_DAYS + 1 prices), so a window of
    # PRICE_WINDOW rows gives identical results without rescanning the whole history each date.
    tr = a.tr.iloc[max(0, i + 1 - PRICE_WINDOW): i + 1].dropna()
    if len(tr) <= screener.TRADING_DAYS + 1 and i + 1 > PRICE_WINDOW:  # many gaps: fall back to full history
        tr = a.tr.iloc[: i + 1].dropna()
    price = a.close.iloc[i]
    out: dict = {"ticker": a.ticker, "price": price}
    bench = None if bench_tr is None else bench_tr.loc[tr.index[0] if len(tr) else d: d]
    out.update(screener.price_metrics(tr, bench))
    # dividends paid in the last 365 days, restated into today's share terms
    upto = lambda x: x[pd.DatetimeIndex(x.index) <= d] if len(x) else x  # noqa: E731
    out["dividend_yield"] = screener.ttm_dividend_yield(upto(a.dividends), upto(a.splits), price, d)
    rec, prev = pit_record(a.pit, d), pit_record(a.pit, d, 1)
    if rec:
        f = split_factor_between(a.splits, pd.Timestamp(rec["available"]), d)
        eps = None if rec["eps_diluted"] is None else rec["eps_diluted"] / f
        shares = None if rec["shares_diluted"] is None else rec["shares_diluted"] * f
        mcap = None if shares is None else shares * price
        debt = None if rec["long_term_debt"] is None and rec["short_term_debt"] is None else (rec["long_term_debt"] or 0) + (rec["short_term_debt"] or 0)
        fcf = None if rec["operating_cash_flow"] is None else rec["operating_cash_flow"] + (rec["capital_expenditures"] or 0)
        out.update({
            "market_cap": mcap, "pe": _ratio(price, eps), "earnings_yield": _ratio(eps, price),
            "ps": _ratio(mcap, rec["revenue"]), "pb": _ratio(mcap, rec["total_equity"]), "fcf_yield": _ratio(fcf, mcap),
            "operating_margin": _ratio(rec["operating_income"], rec["revenue"]), "net_margin": _ratio(rec["net_income"], rec["revenue"]),
            "roe": _ratio(rec["net_income"], rec["total_equity"]), "debt_to_equity": _ratio(debt, rec["total_equity"]),
            "fiscal_year": rec["fiscal_year"], "filed": rec["available"],
        })
        if prev:
            out["revenue_growth"] = None if _ratio(rec["revenue"], prev["revenue"]) is None else rec["revenue"] / prev["revenue"] - 1
            pe_prev = prev["eps_diluted"]
            if pe_prev and pe_prev > 0 and rec["eps_diluted"] is not None:
                # restate the prior EPS into the same share terms as the latest record
                g = split_factor_between(a.splits, pd.Timestamp(prev["available"]), pd.Timestamp(rec["available"]))
                out["eps_growth"] = rec["eps_diluted"] / (pe_prev / g) - 1
    return out


# ------------------------------------------------------------------------- signals
def _top(rows: list[dict], key: str, n: int, positive: bool = False) -> dict[str, float]:
    ok = [r for r in rows if r.get(key) is not None and math.isfinite(r[key]) and (not positive or r[key] > 0)]
    ok.sort(key=lambda r: r[key], reverse=True)
    pick = ok[:n]
    return {r["ticker"]: 1 / len(pick) for r in pick} if pick else {}


def signal(cfg: Config, rows: list[dict], sma: dict[str, tuple[float | None, float | None]], n_universe: int) -> dict[str, float]:
    s = cfg.strategy
    if s in ("buy_hold", "equal_weight"):
        return {r["ticker"]: 1 / len(rows) for r in rows} if rows else {}
    if s == "market_cap":
        caps = {r["ticker"]: r["market_cap"] for r in rows if r.get("market_cap")}
        tot = sum(caps.values())
        return {t: c / tot for t, c in caps.items()} if tot > 0 else {}
    if s == "ma_crossover":
        # each security owns an equal 1/N sleeve: invested while fast SMA > slow SMA, otherwise cash
        return {t: 1 / n_universe for t, (f, sl) in sma.items() if f is not None and sl is not None and f > sl}
    if s == "momentum":
        return _top(rows, "momentum_12_1", cfg.top_n)
    if s == "value":
        return _top(rows, "earnings_yield", cfg.top_n, positive=True)
    if s == "growth":
        return _top(rows, "revenue_growth", cfg.top_n)
    if s == "dividend":
        return _top(rows, "dividend_yield", cfg.top_n, positive=True)
    if s == "screen":
        keep = [r for r in rows if screener.passes(r, cfg.filters)]
        return {r["ticker"]: 1 / len(keep) for r in keep} if keep else {}
    raise ValueError(f"Unknown strategy {s!r}.")


def _ready(cfg: Config, assets: list[Asset], i: int, d: pd.Timestamp, obs: pd.DataFrame, sma_s: pd.DataFrame) -> bool:
    """Whether the strategy's inputs exist on day ``d`` (sets the effective start). Cheap checks only."""
    s = cfg.strategy
    need = min(2, len(assets))
    year = lambda a: obs.iat[i, obs.columns.get_loc(a.ticker)] > TRADING_DAYS  # noqa: E731
    filed = lambda a, back=0: pit_record(a.pit, d, back) is not None  # noqa: E731
    if s == "ma_crossover":
        return bool(sma_s.iloc[i].notna().any())
    if s in ("momentum", "dividend"):
        return sum(map(year, assets)) >= need
    if s in ("market_cap", "value"):
        return sum(1 for a in assets if filed(a)) >= need
    if s == "growth":
        return sum(1 for a in assets if filed(a, 1)) >= need
    if s == "screen":
        keys = {f["field"] for f in cfg.filters}
        price_keys = {"beta", "volatility", "momentum_12_1", "return_6m", "return_1y", "dividend_yield"}
        fund_keys = keys - price_keys
        growth_keys = {"revenue_growth", "eps_growth"} & keys
        return ((not keys & price_keys or sum(map(year, assets)) >= 1)
                and (not fund_keys or any(filed(a) for a in assets))
                and (not growth_keys or any(filed(a, 1) for a in assets)))
    return True


# ------------------------------------------------------------------------- engine
def run(cfg: Config, assets: list[Asset], bench_tr: pd.Series, bench_name: str) -> dict:
    if cfg.strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {cfg.strategy!r}.")
    if cfg.rebalance not in FREQS:
        raise ValueError(f"Rebalance frequency must be one of {', '.join(FREQS)}.")
    if not 0 <= cfg.cash_weight < 1 or not 0 < cfg.max_weight <= 1 or cfg.cost_bps < 0 or cfg.initial_capital <= 0:
        raise ValueError("Check the inputs: cash 0-99%, position limit 1-100%, costs >= 0, capital > 0.")
    if cfg.strategy == "ma_crossover" and not 1 < cfg.fast < cfg.slow:
        raise ValueError("The fast moving average must be shorter than the slow one (and longer than 1 day).")
    if not assets:
        raise ValueError("The investment universe is empty.")

    warnings: list[str] = []
    cal = bench_tr.dropna().index
    start, end = pd.Timestamp(cfg.start), pd.Timestamp(cfg.end)
    tr = pd.DataFrame({a.ticker: a.tr for a in assets}).reindex(cal).ffill(limit=5)
    close = pd.DataFrame({a.ticker: a.close for a in assets}).reindex(cal).ffill(limit=5)
    for a in assets:   # re-point each asset at the aligned rows so positions and metrics share an index
        a.tr, a.close = tr[a.ticker], close[a.ticker]
    flags = rebalance_flags(cal, cfg.rebalance)
    in_window = (cal >= start) & (cal <= end)
    idx = np.flatnonzero(in_window)
    if len(idx) < 30:
        raise ValueError("The date range has fewer than 30 trading days of benchmark data.")
    sma_f = tr.rolling(cfg.fast, min_periods=cfg.fast).mean()
    sma_s = tr.rolling(cfg.slow, min_periods=cfg.slow).mean()

    def rows_at(i: int) -> tuple[list[dict], dict]:
        d = cal[i]
        live = [a for a in assets if not math.isnan(tr.iat[i, tr.columns.get_loc(a.ticker)])]
        rows = [metrics_at(a, i, d, bench_tr) for a in live] if cfg.strategy not in ("buy_hold", "equal_weight", "ma_crossover") else \
            [{"ticker": a.ticker} for a in live]
        sma = {a.ticker: (None if math.isnan(sma_f.at[d, a.ticker]) else float(sma_f.at[d, a.ticker]),
                          None if math.isnan(sma_s.at[d, a.ticker]) else float(sma_s.at[d, a.ticker])) for a in live}
        return rows, sma

    # effective start: first day in the window with the inputs the strategy needs
    obs = tr.notna().cumsum()
    first = next((i for i in idx[:-1] if tr.iloc[i].notna().any() and _ready(cfg, assets, i, cal[i], obs, sma_s)), None)
    if first is None:
        raise ValueError("No day in the selected range has the data this strategy needs "
                         "(a year of prices for momentum and dividend strategies, the slow moving average for "
                         "crossovers, or a filed 10-K for fundamental strategies).")
    if cal[first] > cal[idx[0]] + pd.Timedelta(days=5):
        what = {"ma_crossover": f"{cfg.slow} days of prices for the slow average", "momentum": "a year of prices",
                "dividend": "a year of dividend history", "growth": "two filed 10-Ks"}.get(cfg.strategy, "the data the filters use"
                                                                                               if cfg.strategy == "screen" else "a filed 10-K")
        warnings.append(f"Start moved from {cal[idx[0]].date()} to {cal[first].date()}, the first day with {what}.")
    last = idx[-1]

    units = {a.ticker: 0.0 for a in assets}
    cash = cfg.initial_capital
    daily_cash = cfg.cash_rate / TRADING_DAYS
    values, cash_w, names = [], [], []
    trades: list[dict] = []
    turnover_events: list[float] = []
    costs = 0.0
    pending: dict[str, float] | None = None
    executed_first = None
    held_names: list[int] = []
    for i in range(first, last + 1):
        d = cal[i]
        if i > first:
            cash *= 1 + daily_cash
        px = {t: tr.iat[i, tr.columns.get_loc(t)] for t in units}
        if pending is not None:
            v = cash + sum(u * px[t] for t, u in units.items() if u and not math.isnan(px[t]))
            target = {t: w for t, w in pending.items() if not math.isnan(px[t])}
            target = cap_weights(target, cfg.max_weight)
            invest = 1 - cfg.cash_weight
            target = {t: w * invest for t, w in target.items()}
            cur_val = {t: (u * px[t] if u and not math.isnan(px[t]) else 0.0) for t, u in units.items()}
            notional = sum(abs(target.get(t, 0.0) * v - cur_val[t]) for t in units)
            cost = notional * cfg.cost_bps / 1e4
            v_net = v - cost
            costs += cost
            for t in units:
                new_val = target.get(t, 0.0) * v_net
                delta = new_val - cur_val[t]
                if abs(delta) > 1e-7 * v:
                    trades.append({"date": d.date().isoformat(), "ticker": t, "side": "BUY" if delta > 0 else "SELL",
                                   "value": abs(delta), "price": float(close.iat[i, close.columns.get_loc(t)]),
                                   "weight_after": target.get(t, 0.0)})
                units[t] = new_val / px[t] if new_val else 0.0
            cash = v_net * (1 - sum(target.values()))
            if executed_first is None:
                executed_first = i
            else:
                turnover_events.append(notional / (2 * v))
            held_names.append(len(target))
            pending = None
        v = cash + sum(u * px[t] for t, u in units.items() if u and not math.isnan(px[t]))
        values.append(v)
        cash_w.append(cash / v if v else 1.0)
        names.append(sum(1 for u in units.values() if u))
        if i < last and (i == first or (flags[i] and cfg.strategy != "buy_hold")):
            rows, sma = rows_at(i)
            pending = signal(cfg, rows, sma, len(assets))

    dates = cal[first: last + 1]
    port = pd.Series(values, index=dates)
    ex0 = executed_first if executed_first is not None else first
    bench_v = pd.Series(cfg.initial_capital, index=dates, dtype=float)
    b_after = bench_tr.loc[cal[ex0]: cal[last]]
    bench_v.loc[b_after.index] = cfg.initial_capital * b_after / b_after.iloc[0]
    return _report(cfg, port, bench_v, pd.Series(cash_w, index=dates), pd.Series(names, index=dates), trades,
                   turnover_events, costs, held_names, warnings, bench_name)


# ------------------------------------------------------------------------- report
def _dd(v: pd.Series) -> pd.Series:
    return v / v.cummax() - 1


def _period_returns(v: pd.Series, rule: str) -> pd.Series:
    ends = v.groupby(v.index.to_period(rule)).last()
    starts_prev = ends.shift(1)
    starts_prev.iloc[0] = v.iloc[0]
    return ends / starts_prev - 1


def _report(cfg, port, bench, cash_w, names, trades, turnover_events, costs, held_names, warnings, bench_name) -> dict:
    pr, br = port.pct_change().dropna(), bench.pct_change().dropna()
    years = max((port.index[-1] - port.index[0]).days / 365.25, 1 / 365.25)
    m = risk_metrics(pr, br, cfg.rf)
    dd_p, dd_b = _dd(port), _dd(bench)
    trough = dd_p.idxmin()
    peak = port.loc[:trough].idxmax()
    rec = port.loc[trough:]
    recovered = rec[rec >= port.loc[peak]]
    mp, mb = _period_returns(port, "M"), _period_returns(bench, "M")
    yp, yb = _period_returns(port, "Y"), _period_returns(bench, "Y")
    m.update({
        "start": port.index[0].date().isoformat(), "end": port.index[-1].date().isoformat(), "years": years,
        "initial_capital": cfg.initial_capital, "final_value": float(port.iloc[-1]), "benchmark_final_value": float(bench.iloc[-1]),
        "cumulative_return": float(port.iloc[-1] / port.iloc[0] - 1), "benchmark_cumulative_return": float(bench.iloc[-1] / bench.iloc[0] - 1),
        "max_drawdown": float(dd_p.min()), "benchmark_max_drawdown": float(dd_b.min()),
        "max_drawdown_peak": peak.date().isoformat(), "max_drawdown_trough": trough.date().isoformat(),
        "max_drawdown_recovery": recovered.index[0].date().isoformat() if len(recovered) else None,
        "calmar_ratio": (m["annualized_return"] / -dd_p.min()) if dd_p.min() < 0 else None,
        "annual_turnover": float(sum(turnover_events) / years),
        "rebalances": len(turnover_events) + 1, "trades": len(trades), "total_costs": costs,
        "average_holdings": float(np.mean(held_names)) if held_names else 0.0,
        "average_cash_weight": float(cash_w.mean()),
        "positive_months": float((mp > 0).mean()) if len(mp) else None,
        "best_month": float(mp.max()) if len(mp) else None, "worst_month": float(mp.min()) if len(mp) else None,
    })
    # rolling 1-year statistics, sampled weekly
    roll = pd.DataFrame({"p": pr, "b": br})
    w = TRADING_DAYS
    rolling = []
    if len(roll) > w:
        rp = (1 + roll["p"]).rolling(w).apply(np.prod, raw=True) - 1
        rb = (1 + roll["b"]).rolling(w).apply(np.prod, raw=True) - 1
        vol = roll["p"].rolling(w).std() * math.sqrt(w)
        exr = roll["p"] - cfg.rf / w
        sharpe = exr.rolling(w).mean() / exr.rolling(w).std() * math.sqrt(w)
        beta = roll["p"].rolling(w).cov(roll["b"]) / roll["b"].rolling(w).var()
        frame = pd.DataFrame({"ret": rp, "bench_ret": rb, "vol": vol, "sharpe": sharpe, "beta": beta}).dropna()
        frame = frame.groupby(frame.index.to_period("W-FRI")).tail(1)
        rolling = [{"date": d.date().isoformat(), **{k: float(v) for k, v in r.items()}} for d, r in frame.iterrows()]
    equity = [{"date": d.date().isoformat(), "portfolio": float(port[d]), "benchmark": float(bench[d]),
               "drawdown": float(dd_p[d]), "benchmark_drawdown": float(dd_b[d]), "cash_weight": float(cash_w[d]),
               "holdings": int(names[d])} for d in port.index]
    return {
        "config": {**cfg.__dict__, "strategy_name": STRATEGIES[cfg.strategy]}, "benchmark": bench_name,
        "metrics": m, "equity": equity, "rolling": rolling,
        "monthly": [{"year": p.year, "month": p.month, "portfolio": float(mp[p]), "benchmark": float(mb.get(p, np.nan))} for p in mp.index],
        "annual": [{"year": p.year, "portfolio": float(yp[p]), "benchmark": float(yb.get(p, np.nan)),
                    "partial": bool(p == yp.index[0] and port.index[0].dayofyear > 7 or p == yp.index[-1] and port.index[-1].month < 12)}
                   for p in yp.index],
        "trades": trades[::-1][:1000], "trade_count": len(trades),
        "warnings": warnings,
    }


def build_assets(tickers: list[str], loader: Callable[[str], tuple[dict, list[dict]]]) -> tuple[list[Asset], list[dict]]:
    """``loader(ticker) -> (prices dict, pit records)``; failures are returned, not raised."""
    from .timeseries import total_return_index
    out, skipped = [], []
    for t in tickers:
        try:
            p, pit = loader(t)
        except Exception as e:  # noqa: BLE001 - report every reason a ticker was left out
            skipped.append({"ticker": t, "reason": str(e)})
            continue
        c = p["frame"]["close"]
        out.append(Asset(t, c, total_return_index(c, p["dividends"], p["splits"]), p["splits"], p["dividends"],
                         sorted(pit, key=lambda r: r["available"])))
    return out, skipped
