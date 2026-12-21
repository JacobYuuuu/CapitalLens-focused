"""Options engine checks against textbook values and hand-computed payoffs.

Reference values: Hull, "Options, Futures, and Other Derivatives" (pricing example with
S=42, K=40, r=10%, sigma=20%, T=0.5; Greeks example with S=49, K=50, r=5%, sigma=20%, T=20 weeks).
"""
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.stats import norm

from app.finance import options as opt
from app.finance.options import Leg
from app.main import app


def test_black_scholes_matches_hull_example():
    assert opt.price("call", 42, 40, 0.5, 0.10, 0.20) == pytest.approx(4.76, abs=0.005)
    assert opt.price("put", 42, 40, 0.5, 0.10, 0.20) == pytest.approx(0.81, abs=0.005)


def test_greeks_match_hull_example():
    T = 20 / 52
    g = opt.greeks("call", 49, 50, T, 0.05, 0.20)
    assert g["delta"] == pytest.approx(0.522, abs=0.001)
    assert g["gamma"] == pytest.approx(0.066, abs=0.001)
    assert g["theta"] * 365 == pytest.approx(-4.31, abs=0.01)   # per year in Hull
    assert g["vega"] * 100 == pytest.approx(12.1, abs=0.05)     # per 1.00 of vol in Hull
    assert g["rho"] * 100 == pytest.approx(8.91, abs=0.01)


def test_put_call_parity_with_dividend_yield():
    S, K, T, r, s, q = 100, 95, 0.75, 0.04, 0.3, 0.02
    c, p = opt.price("call", S, K, T, r, s, q), opt.price("put", S, K, T, r, s, q)
    assert c - p == pytest.approx(S * math.exp(-q * T) - K * math.exp(-r * T), abs=1e-10)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_greeks_match_finite_differences(kind):
    S, K, T, r, s, q = 120, 110, 0.4, 0.03, 0.35, 0.01
    g = opt.greeks(kind, S, K, T, r, s, q)
    h = 1e-3
    f = lambda **kw: opt.price(kind, **{"S": S, "K": K, "T": T, "r": r, "sigma": s, "q": q, **kw})  # noqa: E731
    assert g["delta"] == pytest.approx((f(S=S + h) - f(S=S - h)) / (2 * h), rel=1e-5)
    assert g["gamma"] == pytest.approx((f(S=S + h) - 2 * f() + f(S=S - h)) / h ** 2, rel=1e-3)
    assert g["vega"] == pytest.approx((f(sigma=s + h) - f(sigma=s - h)) / (2 * h) / 100, rel=1e-5)
    assert g["rho"] == pytest.approx((f(r=r + h) - f(r=r - h)) / (2 * h) / 100, rel=1e-5)
    assert g["theta"] == pytest.approx(-(f(T=T + h) - f(T=T - h)) / (2 * h) / 365, rel=1e-5)


def test_implied_vol_round_trip_and_bounds():
    for kind in ("call", "put"):
        p = opt.price(kind, 50, 55, 0.3, 0.04, 0.42, 0.01)
        assert opt.implied_vol(kind, p, 50, 55, 0.3, 0.04, 0.01) == pytest.approx(0.42, abs=1e-8)
    with pytest.raises(opt.IVError):      # below intrinsic value: no volatility fits
        opt.implied_vol("call", 4.0, 60, 55, 0.3, 0.04)
    with pytest.raises(opt.IVError):      # a call cannot be worth more than the stock
        opt.implied_vol("call", 61, 60, 55, 0.3, 0.04)


def test_expiry_value_is_intrinsic():
    assert opt.price("call", 105, 100, 0, 0.05, 0.3) == 5
    assert opt.price("put", 105, 100, 0, 0.05, 0.3) == 0


def test_bull_call_spread_payoff():
    legs = [Leg("call", 1, 100, 5.0), Leg("call", -1, 110, 2.0)]
    cost = opt.entry_cost(legs, [5.0, 2.0])
    assert cost == 300                                   # (5 - 2) x 100 debit
    ext = opt.extremes(legs, cost)
    assert ext["max_profit"] == pytest.approx(700)       # (10 - 3) x 100
    assert ext["max_loss"] == pytest.approx(-300)
    assert opt.breakevens(legs, cost, 1000) == [103.0]


def test_covered_call_payoff():
    legs = [Leg("stock", 100), Leg("call", -1, 105, 2.0)]
    cost = opt.entry_cost(legs, [100.0, 2.0])            # buy shares at 100, collect 2 per share
    ext = opt.extremes(legs, cost)
    assert ext["max_profit"] == pytest.approx(700)       # (105 - 100 + 2) x 100
    assert ext["max_loss"] == pytest.approx(-9800)       # stock to zero, premium kept
    assert opt.breakevens(legs, cost, 1000) == [98.0]


def test_straddle_and_short_straddle():
    long = [Leg("call", 1, 100), Leg("put", 1, 100)]
    cost = opt.entry_cost(long, [5.0, 5.0])
    ext = opt.extremes(long, cost)
    assert ext["profit_unbounded"] and ext["max_profit"] is None
    assert ext["max_loss"] == pytest.approx(-1000)
    assert opt.breakevens(long, cost, 1000) == [90.0, 110.0]
    short = [Leg("call", -1, 100), Leg("put", -1, 100)]
    ext = opt.extremes(short, opt.entry_cost(short, [5.0, 5.0]))
    assert ext["loss_unbounded"] and ext["max_profit"] == pytest.approx(1000)


def test_iron_condor_payoff():
    legs = [Leg("put", 1, 85), Leg("put", -1, 92), Leg("call", -1, 108), Leg("call", 1, 115)]
    cost = opt.entry_cost(legs, [0.5, 1.5, 1.5, 0.5])
    assert cost == pytest.approx(-200)                   # 2.00 credit per share
    ext = opt.extremes(legs, cost)
    assert ext["max_profit"] == pytest.approx(200)
    assert ext["max_loss"] == pytest.approx(-500)        # (7 - 2) x 100
    assert opt.breakevens(legs, cost, 1000) == [90.0, 110.0]


def test_probability_of_profit_matches_closed_form():
    S, T, r, s = 100, 0.5, 0.04, 0.25
    legs = [Leg("stock", 100)]
    p = opt.prob_profit(legs, S * 100, S, T, r, s, 0.0)
    d2 = (math.log(S / S) + (r - 0.5 * s * s) * T) / (s * math.sqrt(T))
    assert p == pytest.approx(norm.cdf(d2), abs=2e-3)


def test_analyze_today_curve_prices_the_position_at_entry_spot():
    legs = [Leg("call", 1, 100), Leg("put", -1, 95)]
    res = opt.analyze(legs, 100, 30 / 365, 0.04, 0.3, 0.0)
    at_spot = next(row for row in res["payoff"] if row["price"] == 100)
    assert at_spot["today"] == pytest.approx(0, abs=1e-9)   # model premiums: zero P&L at entry
    assert res["decay"][0]["days"] == 30 and res["decay"][-1]["days"] == 0
    assert res["decay"][-1]["pnl"] == pytest.approx(float(opt._expiry_pnl(legs, res["net_cost"], np.array([100.0]))[0]))


def test_template_strikes_on_listed_grid():
    legs = opt.template_legs("iron_condor", 187.3)
    assert [l["strike"] for l in legs] == [160.0, 172.5, 202.5, 215.0]


def test_options_endpoints_demo():
    c = TestClient(app)
    d = c.get("/api/options/defaults", params={"ticker": "NVTK"}).json()
    u = d["underlying"]
    assert u["is_demo"] and u["spot"] > 0 and 0 < u["hist_vol"] < 2
    legs = c.get("/api/options/template", params={"name": "collar", "spot": u["spot"]}).json()
    body = {"spot": u["spot"], "days": 45, "vol": u["hist_vol"], "rate": 0.04, "div_yield": 0.0, "legs": legs}
    r = c.post("/api/options/analyze", json=body)
    assert r.status_code == 200
    out = r.json()
    assert not out["profit_unbounded"] and not out["loss_unbounded"]
    assert out["max_loss"] < 0 < out["max_profit"]
    bad = c.post("/api/options/implied-vol", json={"kind": "call", "price": 0.01, "spot": 100, "strike": 50,
                                                    "days": 30, "rate": 0.04})
    assert bad.status_code == 422 and "no-arbitrage" in bad.json()["detail"]
