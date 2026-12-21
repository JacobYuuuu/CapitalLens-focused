"""Screener: metric definitions checked against hand-computed values, filters, presets, API."""
import math

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.finance import screener
from app.main import app


def _series(values, start="2024-01-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_momentum_and_returns_hand_computed():
    # Index grows 0.1% a day for 300 days: every horizon return is 1.001**n - 1.
    s = _series(1.001 ** np.arange(300))
    m = screener.price_metrics(s, None)
    assert m["return_1y"] == pytest.approx(1.001 ** 252 - 1)
    assert m["return_6m"] == pytest.approx(1.001 ** 126 - 1)
    # 12-1: from t-252 to t-21 -> 231 trading days
    assert m["momentum_12_1"] == pytest.approx(1.001 ** 231 - 1)
    assert m["volatility"] == pytest.approx(0.0, abs=1e-9)   # constant return -> zero dispersion
    assert m["beta"] is None


def test_volatility_and_beta():
    rng = np.random.default_rng(7)
    b = rng.normal(0, 0.01, 300)
    a = 1.5 * b + rng.normal(0, 0.002, 300)
    bench = _series(np.cumprod(1 + np.r_[0, b]))
    stock = _series(np.cumprod(1 + np.r_[0, a]))
    m = screener.price_metrics(stock, bench)
    ra, rb = a[-252:], b[-252:]
    assert m["volatility"] == pytest.approx(ra.std(ddof=1) * math.sqrt(252))
    assert m["beta"] == pytest.approx(np.cov(ra, rb, ddof=1)[0, 1] / rb.var(ddof=1))
    assert 1.4 < m["beta"] < 1.6


def test_short_history_gives_none_not_zero():
    m = screener.price_metrics(_series([100, 101, 102] * 5), None)
    assert all(v is None for v in m.values())


def test_ttm_dividend_yield_split_adjusted():
    as_of = pd.Timestamp("2026-12-18")
    divs = pd.Series({pd.Timestamp("2026-02-01"): 1.0, pd.Timestamp("2026-08-01"): 0.5,
                      pd.Timestamp("2025-06-01"): 9.9})        # outside the 12-month window
    splits = pd.Series({pd.Timestamp("2026-05-01"): 2.0})      # 2-for-1 after the Feb dividend
    # Feb dividend is 0.50 in today's shares; Aug 0.50 -> 1.00 / 50
    assert screener.ttm_dividend_yield(divs, splits, 50.0, as_of) == pytest.approx(0.02)
    assert screener.ttm_dividend_yield(pd.Series(dtype=float), pd.Series(dtype=float), 50.0, as_of) == 0.0
    assert screener.ttm_dividend_yield(divs, splits, 0.0, as_of) is None


def test_eps_growth_requires_positive_base():
    fin = {"income_statement": {"eps_diluted": [-1.0, 2.0]}}
    assert screener.fundamental_metrics(fin, {}, {})["eps_growth"] is None
    fin = {"income_statement": {"eps_diluted": [2.0, 2.5]}}
    out = screener.fundamental_metrics(fin, {}, {})
    assert out["eps_growth"] == pytest.approx(0.25)
    assert out["forward_pe"] is None


def test_filters_missing_values_fail_and_are_counted():
    rows = [{"ticker": "A", "pe": 10, "sector": "Energy"}, {"ticker": "B", "pe": None, "sector": "Energy"},
            {"ticker": "C", "pe": 30, "sector": "Utilities"}]
    kept, meta = screener.apply_screen(rows, [{"field": "pe", "op": "<=", "value": 20}])
    assert [r["ticker"] for r in kept] == ["A"]
    assert meta["excluded_for_missing_data"] == {"pe": 1}
    kept, _ = screener.apply_screen(rows, [{"field": "sector", "value": ["energy"]}])
    assert [r["ticker"] for r in kept] == ["A", "B"]
    kept, _ = screener.apply_screen(rows, [{"field": "pe", "op": ">=", "value": None}])
    assert len(kept) == 3   # an empty threshold is not a filter


def test_presets_reference_real_fields():
    for p in screener.PRESETS:
        for f in p["filters"]:
            assert f["field"] in screener.FIELD_BY_KEY
        assert p["sort"]["field"] in screener.FIELD_BY_KEY


def test_screener_api_demo_universe():
    c = TestClient(app)
    d = c.get("/api/screener").json()
    assert d["is_demo"] and len(d["rows"]) == 13 and not d["skipped"]
    keys = {f["key"] for f in d["fields"]}
    for r in d["rows"]:
        assert r["forward_pe"] is None
        assert set(screener.NUMERIC) <= set(r) | keys
        # nothing that is unavailable is reported as zero by accident
        assert r["market_cap"] and r["market_cap"] > 0
    # each preset runs against the universe without error
    for p in d["presets"]:
        screener.apply_screen(d["rows"], p["filters"])


def test_screener_export_xlsx():
    from io import BytesIO

    from openpyxl import load_workbook
    c = TestClient(app)
    body = {"columns": [{"key": "ticker", "label": "Ticker"}, {"key": "pe", "label": "P/E", "fmt": "mult"}],
            "rows": [{"ticker": "AAA", "pe": 12.5}, {"ticker": "BBB", "pe": None}], "title": "t", "note": "n"}
    r = c.post("/api/screener/export", json=body)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    ws = load_workbook(BytesIO(r.content)).active
    assert ws["B5"].value == 12.5 and ws["B6"].value is None


def _price_metrics_pandas(tr_index, bench_tr_index):
    """The original pandas implementation, kept as the reference for the NumPy version."""
    import numpy as np
    import pandas as pd
    s = tr_index.dropna()
    out = {"volatility": None, "beta": None, "momentum_12_1": None, "return_6m": None, "return_1y": None}
    if len(s) < 30:
        return out
    r = s.pct_change(fill_method=None).dropna().iloc[-252:]
    if len(r) >= 60:
        out["volatility"] = float(r.std(ddof=1) * np.sqrt(252))
    if bench_tr_index is not None:
        b = bench_tr_index.pct_change(fill_method=None).dropna()
        df = pd.concat([r, b], axis=1, keys=["a", "b"], join="inner").dropna()
        if len(df) >= 60 and df["b"].var(ddof=1) > 0:
            out["beta"] = float(np.cov(df["a"], df["b"], ddof=1)[0, 1] / df["b"].var(ddof=1))
    if len(s) > 252:
        out["momentum_12_1"] = float(s.iloc[-22] / s.iloc[-253] - 1)
        out["return_1y"] = float(s.iloc[-1] / s.iloc[-253] - 1)
    if len(s) > 126:
        out["return_6m"] = float(s.iloc[-1] / s.iloc[-127] - 1)
    return out


def test_price_metrics_matches_pandas_reference():
    import numpy as np
    import pandas as pd
    from app.finance.screener import price_metrics
    rng = np.random.default_rng(7)
    dates = pd.bdate_range("2021-01-01", periods=420)
    for n, gaps, bench_gaps in [(420, 0, 0), (420, 15, 9), (200, 5, 0), (40, 0, 3), (25, 0, 0)]:
        a = pd.Series(100 * np.cumprod(1 + rng.normal(0.0005, 0.02, n)), index=dates[-n:])
        b = pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, 0.01, 420)), index=dates)
        a.iloc[rng.choice(n, gaps, replace=False)] = np.nan
        b.iloc[rng.choice(420, bench_gaps, replace=False)] = np.nan
        for bench in (b, None, b.iloc[::2]):
            got, want = price_metrics(a, bench), _price_metrics_pandas(a, bench)
            assert got.keys() == want.keys()
            for k in want:
                assert (got[k] is None) == (want[k] is None), (n, k)
                if want[k] is not None:
                    assert got[k] == pytest.approx(want[k], rel=1e-12), (n, k)
