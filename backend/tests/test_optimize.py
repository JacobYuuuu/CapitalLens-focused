"""Optimizer checked against closed-form solutions."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.finance import optimize as opt
from app.main import app

S1, S2, RHO = 0.20, 0.30, 0.25
COV2 = np.array([[S1 ** 2, RHO * S1 * S2], [RHO * S1 * S2, S2 ** 2]])


def test_two_asset_min_variance_closed_form():
    c12 = COV2[0, 1]
    w1 = (S2 ** 2 - c12) / (S1 ** 2 + S2 ** 2 - 2 * c12)
    w = opt.min_variance(COV2)
    assert w[0] == pytest.approx(w1, abs=1e-6) and w.sum() == pytest.approx(1)


def test_unconstrained_max_sharpe_is_tangency_portfolio():
    mu = np.array([0.08, 0.12, 0.10])
    vols = np.array([0.15, 0.25, 0.20])
    corr = np.array([[1, 0.3, 0.2], [0.3, 1, 0.4], [0.2, 0.4, 1]])
    cov = corr * np.outer(vols, vols)
    rf = 0.03
    z = np.linalg.solve(cov, mu - rf)
    tangency = z / z.sum()
    w = opt.max_sharpe(mu, cov, rf, lower=-2, upper=2)
    assert w == pytest.approx(tangency, abs=1e-4)


def test_risk_parity_diagonal_is_inverse_volatility():
    vols = np.array([0.10, 0.20, 0.40])
    w = opt.risk_parity(np.diag(vols ** 2))
    inv = (1 / vols) / (1 / vols).sum()
    assert w == pytest.approx(inv, abs=1e-6)
    rc = opt.stats(w, np.zeros(3), np.diag(vols ** 2), 0)["risk_contributions"]
    assert rc == pytest.approx([1 / 3] * 3, abs=1e-6)


def test_risk_parity_with_correlation_equalizes_contributions():
    vols = np.array([0.12, 0.18, 0.30, 0.22])
    corr = np.full((4, 4), 0.35); np.fill_diagonal(corr, 1)
    cov = corr * np.outer(vols, vols)
    rc = opt.stats(opt.risk_parity(cov), np.zeros(4), cov, 0)["risk_contributions"]
    assert rc == pytest.approx([0.25] * 4, abs=1e-5)


def test_target_return_and_volatility_hit_their_targets():
    mu = np.array([0.06, 0.10, 0.14])
    cov = np.diag([0.1, 0.2, 0.3]) ** 2 + 0.002
    w = opt.target_return(mu, cov, 0.11)
    assert w @ mu == pytest.approx(0.11, abs=1e-6) and w.min() >= -1e-9
    w = opt.target_volatility(mu, cov, 0.15)
    assert np.sqrt(w @ cov @ w) == pytest.approx(0.15, abs=1e-5)
    with pytest.raises(opt.OptimizationError):
        opt.target_return(mu, cov, 0.20)            # above the best single asset, long-only


def test_bounds_are_respected_and_infeasible_bounds_raise():
    mu = np.array([0.05, 0.20, 0.07, 0.06])
    cov = np.diag([0.1, 0.3, 0.15, 0.12]) ** 2
    w = opt.max_sharpe(mu, cov, 0.02, lower=0.05, upper=0.40)
    assert w.min() >= 0.05 - 1e-9 and w.max() <= 0.40 + 1e-9 and w.sum() == pytest.approx(1)
    with pytest.raises(opt.OptimizationError):
        opt.min_variance(cov, upper=0.2)            # 4 x 20% < 100%


def test_frontier_is_efficient_and_monotone():
    rng = np.random.default_rng(1)
    R = rng.normal([0.0004, 0.0006, 0.0003, 0.0005], [0.01, 0.015, 0.008, 0.012], size=(750, 4))
    mu, cov = opt.historical_inputs(R)
    f = opt.frontier(mu, cov, points=15)
    rets, vols = [p["expected_return"] for p in f], [p["volatility"] for p in f]
    assert all(b >= a - 1e-9 for a, b in zip(rets, rets[1:]))
    assert all(b >= a - 1e-7 for a, b in zip(vols, vols[1:]))
    w_ms = opt.max_sharpe(mu, cov, 0.0)
    s_ms = opt.stats(w_ms, mu, cov, 0.0)["sharpe"]
    assert all(p["expected_return"] / p["volatility"] <= s_ms + 1e-6 for p in f)   # tangency dominates


def test_shrinkage_keeps_variances_and_moves_correlations_to_average():
    cov = np.array([[0.04, 0.018, 0.0], [0.018, 0.09, 0.009], [0.0, 0.009, 0.01]])
    full = opt.shrink_covariance(cov, 1.0)
    assert np.diag(full) == pytest.approx(np.diag(cov))
    sd = np.sqrt(np.diag(cov))
    corr = full / np.outer(sd, sd)
    off = corr[~np.eye(3, dtype=bool)]
    assert off == pytest.approx([off[0]] * 6)
    assert opt.shrink_covariance(cov, 0.0) is cov


def test_capm_expected_returns():
    rng = np.random.default_rng(2)
    b = rng.normal(0, 0.01, 1000)
    R = np.column_stack([1.5 * b, 0.5 * b + rng.normal(0, 0.001, 1000)])
    mu, betas = opt.capm_returns(R, b, 0.04, 0.05)
    assert betas == pytest.approx([1.5, 0.5], abs=0.01)
    assert mu == pytest.approx(0.04 + betas * 0.05)


def test_optimizer_api_demo():
    c = TestClient(app)
    body = {"tickers": ["NVTK", "HLXS", "MRDV", "CRVT", "RDGW"], "lookback_years": 3, "max_weight": 0.5,
            "holdings": [{"ticker": "NVTK", "shares": 10, "purchase_price": 100, "purchase_date": "2023-01-03"},
                         {"ticker": "RDGW", "shares": 20, "purchase_price": 100, "purchase_date": "2023-01-03"}],
            "target_return": None, "target_volatility": None, "bootstrap": 30}
    r = c.post("/api/optimize", json=body)
    assert r.status_code == 200, r.text
    d = r.json()
    names = {p["id"] for p in d["portfolios"]}
    assert {"min_variance", "max_sharpe", "equal_weight", "risk_parity", "current"} <= names
    for p in d["portfolios"]:
        assert sum(p["weights"]) == pytest.approx(1, abs=1e-6)
        if p["id"] != "current":
            assert max(p["weights"]) <= 0.5 + 1e-6
    cur = next(p for p in d["portfolios"] if p["id"] == "current")
    assert cur["weights"][1:4] == [0, 0, 0]
    assert len(d["frontier"]) > 5 and d["bootstrap"]["draws"] > 0
    assert d["is_demo"]
