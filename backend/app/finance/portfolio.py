"""Portfolio analytics.

Methodology
-----------
* Splits: quantities and purchase prices are entered as traded on the purchase date; shares
  are converted to today's share terms with the cumulative split factor after that date.
* Dividends: cash dividends received while a position is held accumulate as portfolio cash
  (not reinvested), so they count toward value and return.
* Returns: time-weighted return (TWR). On a purchase date the new position's closing value is
  treated as an external cash flow:  r_t = (V_t - CF_t) / V_{t-1} - 1.
* Missing data: gaps of <= 5 trading days are forward-filled; longer gaps and pre-listing dates
  are excluded. The benchmark is aligned to the portfolio's trading dates.
* Risk: volatility, Sharpe (excess over a constant risk-free rate), beta and Jensen's alpha by
  OLS of daily excess returns on benchmark excess returns, max drawdown on the TWR index.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .timeseries import (TRADING_DAYS, align, annualized_return, annualized_volatility, max_drawdown,
                         split_factor_series, total_return_index)


@dataclass
class Holding:
    ticker: str
    shares: float
    purchase_price: float
    purchase_date: str


def _daily_rf(rf_annual: float) -> float:
    return (1 + rf_annual) ** (1 / TRADING_DAYS) - 1


def risk_metrics(port: pd.Series, bench: pd.Series, rf_annual: float) -> dict:
    """port/bench: aligned daily simple returns."""
    df = pd.concat([port, bench], axis=1, keys=["p", "b"]).dropna()
    rf = _daily_rf(rf_annual)
    ex_p, ex_b = df["p"] - rf, df["b"] - rf
    vol = annualized_volatility(df["p"])
    sharpe = float(ex_p.mean() / ex_p.std(ddof=1) * np.sqrt(TRADING_DAYS)) if ex_p.std(ddof=1) > 0 else None
    downside = ex_p[ex_p < 0]
    dd_dev = float(np.sqrt((downside ** 2).sum() / len(ex_p)) * np.sqrt(TRADING_DAYS)) if len(ex_p) else None
    sortino = float(ex_p.mean() * TRADING_DAYS / dd_dev) if dd_dev else None
    var_b = float(np.var(ex_b, ddof=1))
    beta = float(np.cov(ex_p, ex_b, ddof=1)[0, 1] / var_b) if var_b > 0 else None
    alpha_daily = float(ex_p.mean() - (beta or 0) * ex_b.mean())
    active = df["p"] - df["b"]
    te = float(active.std(ddof=1) * np.sqrt(TRADING_DAYS))
    ann_p, ann_b = annualized_return(df["p"]), annualized_return(df["b"])
    return {
        "annualized_return": ann_p, "benchmark_annualized_return": ann_b,
        "annualized_volatility": vol, "benchmark_volatility": annualized_volatility(df["b"]),
        "sharpe_ratio": sharpe, "sortino_ratio": sortino, "beta": beta,
        "alpha_annualized": alpha_daily * TRADING_DAYS,
        "tracking_error": te, "information_ratio": (ann_p - ann_b) / te if te > 0 else None,
        "correlation_to_benchmark": float(df["p"].corr(df["b"])),
        "observations": len(df), "risk_free_rate": rf_annual,
    }


def analyze(holdings: list[Holding], data: dict[str, dict], benchmark: dict, sectors: dict[str, str],
            rf_annual: float) -> dict:
    """data[ticker] = {"frame": OHLCV df (raw close), "dividends": Series, "splits": Series}."""
    if not holdings:
        raise ValueError("Add at least one holding.")
    raw_close, adj_close, tr_index = {}, {}, {}
    for t in {h.ticker for h in holdings}:
        d = data[t]
        close = d["frame"]["close"]
        raw_close[t] = close
        adj_close[t] = close / split_factor_series(close.index, d["splits"])
        tr_index[t] = total_return_index(close, d["dividends"], d["splits"])
    bench_tr = total_return_index(benchmark["frame"]["close"], benchmark["dividends"], benchmark["splits"])

    adj, fill_report = align(adj_close)
    dates = adj.index
    values = pd.DataFrame(0.0, index=dates, columns=range(len(holdings)))
    cash_div = pd.Series(0.0, index=dates)
    flows = pd.Series(0.0, index=dates)
    positions = []
    warnings: list[str] = []

    for k, h in enumerate(holdings):
        d = data[h.ticker]
        pdate = pd.Timestamp(h.purchase_date)
        first = adj[h.ticker].first_valid_index()
        if pdate < first:
            raise ValueError(f"{h.ticker}: purchase date {pdate.date()} is before the first available "
                             f"price ({first.date()}); the security may not have been listed yet.")
        if pdate > dates[-1]:
            raise ValueError(f"{h.ticker}: purchase date is after the latest available price.")
        start = dates[dates.searchsorted(pdate)]
        if start != pdate:
            warnings.append(f"{h.ticker}: {pdate.date()} was not a trading day; position starts {start.date()}.")
        later_splits = d["splits"][d["splits"].index > pdate]
        split_mult = float(np.prod(later_splits.values)) if len(later_splits) else 1.0
        shares_now = h.shares * split_mult
        if split_mult != 1:
            warnings.append(f"{h.ticker}: {h.shares:g} shares adjusted to {shares_now:g} for "
                            f"{len(later_splits)} stock split(s) after purchase.")
        held = dates >= start
        values.loc[held, k] = shares_now * adj.loc[held, h.ticker]
        flows[start] += values.loc[start, k]
        sf = split_factor_series(d["frame"].index, d["splits"])
        div_cash = 0.0
        for dd, amt in d["dividends"].items():
            if dd >= start and dd in cash_div.index:
                cash = shares_now * float(amt) / float(sf.get(dd, 1.0))
                cash_div[dd:] += cash
                div_cash += cash
        last_px = float(adj[h.ticker].iloc[-1])
        mv = shares_now * last_px
        cost = h.shares * h.purchase_price
        positions.append({
            "ticker": h.ticker, "sector": sectors.get(h.ticker, "Unknown"),
            "shares_entered": h.shares, "shares_current": shares_now, "purchase_price": h.purchase_price,
            "purchase_date": h.purchase_date, "cost_basis": cost, "last_price": last_px,
            "raw_last_price": float(raw_close[h.ticker].iloc[-1]), "market_value": mv,
            "dividends_received": div_cash, "unrealized_pl": mv - cost, "total_pl": mv + div_cash - cost,
            "total_return": (mv + div_cash) / cost - 1 if cost else None,
        })

    total_value = values.sum(axis=1) + cash_div
    start = flows[flows > 0].index.min()
    total_value, flows = total_value[start:], flows[start:]
    prev = total_value.shift(1)
    twr = ((total_value - flows) / prev - 1).where(prev > 0)
    twr.iloc[0] = 0.0

    bench_r = bench_tr.reindex(total_value.index).ffill().pct_change(fill_method=None)
    bench_r.iloc[0] = 0.0
    wealth = (1 + twr).cumprod() * 100
    bench_wealth = (1 + bench_r.fillna(0)).cumprod() * 100
    dd = max_drawdown(wealth)
    bdd = max_drawdown(bench_wealth)
    metrics = risk_metrics(twr.iloc[1:], bench_r.iloc[1:], rf_annual)

    mv_total = sum(p["market_value"] for p in positions)
    cost_total = sum(p["cost_basis"] for p in positions)
    div_total = sum(p["dividends_received"] for p in positions)
    for p in positions:
        p["weight"] = p["market_value"] / mv_total if mv_total else 0
        p["contribution_to_return"] = p["total_pl"] / cost_total if cost_total else 0

    sector_alloc: dict[str, float] = {}
    for p in positions:
        sector_alloc[p["sector"]] = sector_alloc.get(p["sector"], 0) + p["weight"]

    # correlation of holdings' total-return daily returns over each pair's overlapping window
    tr_frame, _ = align(tr_index)
    tickers = sorted(tr_index)
    corr = tr_frame[tickers].pct_change(fill_method=None).corr(min_periods=60)

    def series_out(s: pd.Series) -> list[dict]:
        return [{"date": d.date().isoformat(), "value": None if pd.isna(v) else round(float(v), 4)} for d, v in s.items()]

    return {
        "summary": {
            "market_value": mv_total, "cash_from_dividends": div_total, "total_value": mv_total + div_total,
            "cost_basis": cost_total, "total_pl": mv_total + div_total - cost_total,
            "total_return": (mv_total + div_total) / cost_total - 1 if cost_total else None,
            "time_weighted_return": float(wealth.iloc[-1] / 100 - 1),
            "benchmark_return": float(bench_wealth.iloc[-1] / 100 - 1),
            "max_drawdown": dd["max_drawdown"], "max_drawdown_peak": dd["peak_date"].date().isoformat(),
            "max_drawdown_trough": dd["trough_date"].date().isoformat(),
            "benchmark_max_drawdown": bdd["max_drawdown"],
            "start_date": start.date().isoformat(), "end_date": total_value.index[-1].date().isoformat(),
            **metrics,
        },
        "positions": sorted(positions, key=lambda p: -p["market_value"]),
        "sector_allocation": [{"sector": k, "weight": v} for k, v in sorted(sector_alloc.items(), key=lambda kv: -kv[1])],
        "correlation": {"tickers": tickers,
                        "matrix": [[None if pd.isna(corr.loc[a, b]) else round(float(corr.loc[a, b]), 3) for b in tickers] for a in tickers]},
        "performance": [{"date": d.date().isoformat(), "portfolio": round(float(w), 3), "benchmark": round(float(b), 3),
                         "drawdown": round(float(x), 4)}
                        for d, w, b, x in zip(wealth.index, wealth.values, bench_wealth.values, dd["series"].values)],
        "data_quality": {"forward_filled": {k: v["forward_filled"] for k, v in fill_report.items()},
                         "first_dates": {k: v["first_date"] for k, v in fill_report.items()},
                         "warnings": warnings},
        "_daily_returns": tr_frame[tickers].pct_change(fill_method=None),
        "_weights": {p["ticker"]: p["weight"] for p in positions},
    }
