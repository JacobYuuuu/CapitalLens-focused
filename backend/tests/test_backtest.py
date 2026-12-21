"""Backtest engine checked against hand-computed portfolios: timing, costs, rebalancing,
position limits, point-in-time fundamentals and corporate actions."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.finance import backtest as bt
from app.main import app

DATES = pd.bdate_range("2024-01-01", "2024-06-28")
EMPTY = pd.Series(dtype=float)


def asset(t, prices, pit=None, splits=EMPTY, dividends=EMPTY):
    s = pd.Series(prices, index=DATES[: len(prices)], dtype=float)
    return bt.Asset(t, s, s.copy(), splits, dividends, pit or [])


def cfg(**kw):
    base = dict(strategy="equal_weight", start="2024-01-01", end="2024-06-28", initial_capital=1000.0, rebalance="monthly", cost_bps=0.0)
    return bt.Config(**{**base, **kw})


def bench(n=len(DATES)):
    return pd.Series(np.linspace(100, 110, n), index=DATES[:n])


def test_buy_and_hold_matches_hand_calculation():
    a = asset("A", np.linspace(10, 20, len(DATES)))      # doubles
    b = asset("B", np.full(len(DATES), 50.0))            # flat
    out = bt.run(cfg(strategy="buy_hold"), [a, b], bench(), "BM")
    # signal on day 0, buy at day-1 close: 500 in A at price A[1], 500 in B
    a1 = np.linspace(10, 20, len(DATES))[1]
    expected = 500 * 20 / a1 + 500
    assert out["metrics"]["final_value"] == pytest.approx(expected)
    assert out["metrics"]["trades"] == 2 and out["metrics"]["annual_turnover"] == 0


def test_monthly_rebalance_restores_equal_weights_next_day():
    pa = np.linspace(10, 30, len(DATES))
    out = bt.run(cfg(), [asset("A", pa), asset("B", np.full(len(DATES), 50.0))], bench(), "BM")
    # first trade the day after the start; later trades the first trading day of each month
    trade_dates = sorted({t["date"] for t in out["trades"]})
    month_ends = [d for d in DATES[:-1] if d.month != (d + pd.offsets.BDay(1)).month]
    assert trade_dates[0] == DATES[1].date().isoformat()
    assert trade_dates[1:] == [(d + pd.offsets.BDay(1)).date().isoformat() for d in month_ends]
    after = {t["ticker"]: t["weight_after"] for t in out["trades"] if t["date"] == trade_dates[-1]}
    assert after == {"A": pytest.approx(0.5), "B": pytest.approx(0.5)}


def test_costs_charged_on_every_dollar_traded():
    flat = np.full(len(DATES), 10.0)
    out = bt.run(cfg(strategy="buy_hold", cost_bps=25), [asset("A", flat), asset("B", flat)], bench(), "BM")
    # 1000 traded at 25 bp = 2.50, prices never move
    assert out["metrics"]["total_costs"] == pytest.approx(2.5)
    assert out["metrics"]["final_value"] == pytest.approx(997.5)


def test_cash_weight_and_position_limit():
    flat = np.full(len(DATES), 10.0)
    out = bt.run(cfg(strategy="buy_hold", cash_weight=0.2, max_weight=0.3), [asset("A", flat), asset("B", flat)], bench(), "BM")
    w = {t["ticker"]: t["weight_after"] for t in out["trades"]}
    # each name capped at 30% of the invested 80% -> 24% of the portfolio; the rest is cash
    assert w == {"A": pytest.approx(0.24), "B": pytest.approx(0.24)}
    assert out["equity"][-1]["cash_weight"] == pytest.approx(0.52)


def test_cap_weights_water_fill():
    assert bt.cap_weights({"a": 0.6, "b": 0.3, "c": 0.1}, 0.4) == pytest.approx({"a": 0.4, "b": 0.4, "c": 0.2})
    assert bt.cap_weights({"a": 0.5, "b": 0.5}, 0.3) == {"a": 0.3, "b": 0.3}


def test_momentum_uses_only_past_prices():
    n = len(DATES)
    # 20 rising days then a crash for A; B steady. Short lookback via MA crossover isn't needed:
    # check that a jump on day k is not traded on before day k+1.
    pa = np.full(n, 10.0); pa[60:] = 20.0        # jumps on day 60
    pb = np.full(n, 10.0)
    out = bt.run(cfg(strategy="ma_crossover", fast=2, slow=5, rebalance="daily"), [asset("A", pa), asset("B", pb)], bench(), "BM")
    buys_a = [t for t in out["trades"] if t["ticker"] == "A" and t["side"] == "BUY"]
    assert buys_a and buys_a[-1]["date"] == DATES[61].date().isoformat()   # signal at day-60 close, fill day 61


def test_point_in_time_fundamentals_not_used_before_filing():
    n = len(DATES)
    pit_a = [{"period_end": "2023-12-31", "fiscal_year": 2023, "available": "2024-03-01", "revenue": 100, "net_income": 10,
              "eps_diluted": 1.0, "shares_diluted": 10, "operating_income": 15, "total_equity": 50, "long_term_debt": 0,
              "short_term_debt": 0, "operating_cash_flow": 12, "capital_expenditures": -2}]
    pit_b = [{**pit_a[0], "available": "2024-02-01", "eps_diluted": 0.5}]
    a, b = asset("A", np.full(n, 10.0), pit_a), asset("B", np.full(n, 10.0), pit_b)
    out = bt.run(cfg(strategy="value", top_n=1), [a, b], bench(), "BM")
    # both records must be filed before the start moves forward; A is filed 2024-03-01
    assert out["metrics"]["start"] == "2024-03-04"           # first trading day strictly after 2024-03-01
    assert {t["ticker"] for t in out["trades"] if t["side"] == "BUY"} == {"A"}   # E/P 10% beats 5%


def test_split_restates_per_share_data():
    n = len(DATES)
    split_day = DATES[40]
    prices = np.where(DATES[:n] < split_day, 100.0, 50.0)
    splits = pd.Series({split_day: 2.0})
    a = bt.Asset("A", pd.Series(prices, index=DATES), pd.Series(100.0, index=DATES), splits, EMPTY,
                 [{"available": "2023-12-01", "fiscal_year": 2023, "eps_diluted": 5.0, "shares_diluted": 10.0, "revenue": 1.0,
                   "net_income": 1.0, "operating_income": 1, "total_equity": 1, "long_term_debt": 0, "short_term_debt": 0,
                   "operating_cash_flow": 1, "capital_expenditures": 0}])
    before, after = bt.metrics_at(a, 20, DATES[20], None), bt.metrics_at(a, 60, DATES[60], None)
    assert before["pe"] == pytest.approx(20) and after["pe"] == pytest.approx(20)        # 100/5 then 50/2.5
    assert before["market_cap"] == pytest.approx(1000) and after["market_cap"] == pytest.approx(1000)


def test_risk_outputs_are_consistent():
    rng = np.random.default_rng(3)
    pa = 100 * np.cumprod(1 + rng.normal(0.0005, 0.01, len(DATES)))
    out = bt.run(cfg(strategy="buy_hold"), [asset("A", pa)], pd.Series(pa, index=DATES), "BM")
    m = out["metrics"]
    # one asset bought at the benchmark's own price path: beta 1, zero tracking error after day 1
    assert m["beta"] == pytest.approx(1, abs=1e-6) and m["tracking_error"] < 1e-6
    eq = pd.Series([e["portfolio"] for e in out["equity"]])
    assert m["max_drawdown"] == pytest.approx((eq / eq.cummax() - 1).min())
    assert sum(1 for x in out["monthly"]) == 6


def test_invalid_inputs():
    a = asset("A", np.full(len(DATES), 10.0))
    with pytest.raises(ValueError):
        bt.run(cfg(strategy="ma_crossover", fast=50, slow=20), [a], bench(), "BM")
    with pytest.raises(ValueError):
        bt.run(cfg(strategy="momentum"), [a], bench(), "BM")     # never has a year of prices


def test_api_demo_backtest():
    c = TestClient(app)
    d = c.get("/api/backtest/defaults").json()
    assert d["is_demo"] and len(d["universe"]) == 13
    r = c.post("/api/backtest", json={"strategy": "value", "top_n": 3, "cost_bps": 10, "max_weight": 0.4})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["is_demo"] and "Synthetic" in out["reliability"]
    assert any("Survivorship" in x for x in out["limitations"])
    assert all(t["weight_after"] <= 0.4 + 1e-9 for t in out["trades"])
    assert c.post("/api/backtest", json={"strategy": "nope"}).status_code == 422
