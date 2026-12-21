"""Factor regression checks.

Reference values for the Newey-West test were computed independently with statsmodels 0.14
(OLS(...).fit(cov_type="HAC", cov_kwds={"maxlags": 5, "use_correction": False})) on the same
seeded data; statsmodels is not a dependency of the app.
"""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.data.factor_data import parse_french_csv
from app.finance import factors as fx
from app.main import app


def _seeded():
    rng = np.random.default_rng(7)
    n = 500
    F = rng.normal(0, 0.01, (n, 2))
    u = rng.normal(0, 0.008, n)
    e = np.zeros(n)
    for i in range(n):
        e[i] = u[i] + (0.3 * e[i - 1] if i else 0)
    y = 0.0003 + 1.1 * F[:, 0] - 0.4 * F[:, 1] + e
    return y, np.column_stack([np.ones(n), F])


def test_newey_west_matches_statsmodels():
    y, X = _seeded()
    r = fx.ols_hac(y, X)
    assert r["lags"] == 5
    assert r["beta"] == pytest.approx([-2.9946345404647735e-05, 1.0863120368207804, -0.45279613525997714], rel=1e-9)
    assert r["se"] == pytest.approx([0.0005504016787252799, 0.04614973253465398, 0.04745074907895187], rel=1e-9)
    assert r["r2"] == pytest.approx(0.5932753520741202, rel=1e-12)


def test_zero_lags_is_white_hc0():
    y, X = _seeded()
    r = fx.ols_hac(y, X, lags=0)
    e = y - X @ r["beta"]
    inv = np.linalg.inv(X.T @ X)
    hc0 = inv @ (X.T * e ** 2) @ X @ inv
    assert r["se"] == pytest.approx(np.sqrt(np.diag(hc0)), rel=1e-12)


def _frame(n=800, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-01-03", periods=n)
    F = pd.DataFrame(rng.normal(0.0003, 0.01, (n, 6)), index=idx, columns=fx.FACTOR_INFO.keys())
    F["RF"] = 0.0001
    return F, rng


def test_recovers_known_exposures_and_contributions_add_up():
    F, rng = _frame()
    excess = 0.0002 + 1.3 * F["MKT"] + 0.6 * F["SMB"] - 0.5 * F["HML"] + rng.normal(0, 0.004, len(F))
    res = fx.regress(excess + F["RF"], F, "ff3")
    coef = {c["term"]: c["coef"] for c in res["coefficients"]}
    assert coef["MKT"] == pytest.approx(1.3, abs=0.03)
    assert coef["SMB"] == pytest.approx(0.6, abs=0.03)
    assert coef["HML"] == pytest.approx(-0.5, abs=0.03)
    # Average excess return = alpha + sum of beta x mean factor (OLS identity).
    assert sum(res["contributions"].values()) == pytest.approx(res["avg_excess_return"], rel=1e-9)
    assert res["r2"] + res["variance_share"]["residual"] == pytest.approx(1.0)
    assert sum(v for k, v in res["variance_share"].items() if k != "residual") == pytest.approx(res["r2"], rel=1e-9)


def test_capm_r2_is_squared_correlation():
    F, rng = _frame(seed=5)
    r = 0.9 * F["MKT"] + rng.normal(0, 0.01, len(F)) + F["RF"]
    res = fx.regress(r, F, "capm")
    assert res["r2"] == pytest.approx(np.corrcoef(r - F["RF"], F["MKT"])[0, 1] ** 2, rel=1e-9)


def test_monthly_compounding_and_short_sample():
    F, _ = _frame(n=70)
    m = fx.to_monthly(F[["MKT"]])
    first_full = F.index.to_period("M")[0]
    expected = (1 + F["MKT"][F.index.to_period("M") == first_full]).prod() - 1
    assert m["MKT"].iloc[0] == pytest.approx(expected)
    with pytest.raises(ValueError, match="observations"):
        fx.regress(F["MKT"] + F["RF"], F, "capm", "monthly")


def test_parse_french_csv():
    text = ("This file was created by using the CRSP database.\r\n\r\n"
            ",Mkt-RF,SMB,HML,RMW,CMA,RF\r\n"
            "20260102,   0.50,   -0.10,    0.20,   0.00,  -0.30,   0.02\r\n"
            "20260105,  -1.25,    0.30,   -0.40,   0.10,   0.05,   0.02\r\n"
            "\r\n Annual Factors: January-December \r\n,Mkt-RF\r\n  2026,  1.0\r\n"
            "Copyright 2026 Eugene F. Fama and Kenneth R. French\r\n")
    df = parse_french_csv(text)
    assert list(df.columns) == ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "RF"]
    assert len(df) == 2 and df.index[1] == pd.Timestamp("2026-01-05")
    assert df.loc["2026-01-05", "Mkt-RF"] == pytest.approx(-0.0125)


def test_factor_endpoint_demo_portfolio():
    c = TestClient(app)
    r = c.post("/api/factors", json={"holdings": [{"ticker": "NVTK", "shares": 10, "purchase_date": "2022-01-03"},
                                                  {"ticker": "HVLN", "shares": 50, "purchase_date": "2022-01-03"}],
                                     "model": "carhart", "frequency": "monthly", "lookback_years": 4})
    assert r.status_code == 200
    d = r.json()
    assert d["is_demo"] and d["frequency"] == "monthly" and d["observations"] >= 24
    assert [c["term"] for c in d["coefficients"]] == ["alpha", "MKT", "SMB", "HML", "MOM"]
    assert {h["ticker"] for h in d["holdings"]} == {"NVTK", "HVLN"}
    assert sum(d["subject"]["weights"].values()) == pytest.approx(1)
    assert len(d["comparison"]) == 5
