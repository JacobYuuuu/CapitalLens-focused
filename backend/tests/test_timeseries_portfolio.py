import numpy as np
import pandas as pd
import pytest

from app.finance import portfolio, timeseries as ts

EMPTY = pd.Series(dtype=float, index=pd.DatetimeIndex([]))


def test_split_adjustment():
    idx = pd.bdate_range("2024-01-01", periods=4)
    close = pd.Series([400.0, 404.0, 101.0, 102.0], index=idx)
    splits = pd.Series([4.0], index=pd.DatetimeIndex([idx[2]]))
    assert ts.split_adjusted(close, splits).tolist() == pytest.approx([100, 101, 101, 102])


def test_total_return_reinvests_dividends():
    idx = pd.bdate_range("2024-01-01", periods=3)
    close = pd.Series([100.0, 100.0, 100.0], index=idx)
    divs = pd.Series([1.0], index=pd.DatetimeIndex([idx[1]]))
    tr = ts.total_return_index(close, divs, EMPTY)
    r = tr.pct_change().dropna()
    assert r.iloc[0] == pytest.approx(0.01) and r.iloc[1] == pytest.approx(0.0)
    assert tr.iloc[-1] == pytest.approx(100.0)


def test_max_drawdown():
    w = pd.Series([100, 120, 90, 130.0], index=pd.bdate_range("2024-01-01", periods=4))
    dd = ts.max_drawdown(w)
    assert dd["max_drawdown"] == pytest.approx(-0.25)
    assert dd["peak_date"] == w.index[1] and dd["trough_date"] == w.index[2]


def test_annualization():
    r = pd.Series([0.001] * 252)
    assert ts.annualized_return(r) == pytest.approx(1.001 ** 252 - 1)
    assert ts.annualized_volatility(r) == pytest.approx(0.0, abs=1e-12)


def test_align_forward_fills_short_gaps_only_after_listing():
    idx = pd.bdate_range("2024-01-01", periods=10)
    a = pd.Series(range(10), index=idx, dtype=float)
    b = pd.Series([np.nan, np.nan, 1, 2, np.nan, 4, np.nan, np.nan, np.nan, np.nan], index=idx).dropna()
    frame, rep = ts.align({"A": a, "B": b}, max_ffill=2)
    assert frame["B"].iloc[:2].isna().all()                # pre-listing stays missing
    assert frame["B"].iloc[4] == 2                           # one-day gap filled
    assert frame["B"].iloc[6:8].tolist() == [4, 4] and np.isnan(frame["B"].iloc[8])   # limit respected
    assert rep["B"]["forward_filled"] == 3


def _series(growth: float, n: int = 300, start: float = 100.0):
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.Series(start * (1 + growth) ** np.arange(n), index=idx)


def _data(close, divs=EMPTY, splits=EMPTY):
    return {"frame": pd.DataFrame({"close": close}), "dividends": divs, "splits": splits}


def test_portfolio_identical_to_benchmark_has_beta_one_and_zero_alpha():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2023-01-02", periods=400)
    close = pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, 0.01, 400)), index=idx)
    res = portfolio.analyze([portfolio.Holding("X", 10, float(close.iloc[0]), "2023-01-02")], {"X": _data(close)},
                            _data(close), {"X": "Tech"}, 0.0)
    s = res["summary"]
    assert s["beta"] == pytest.approx(1.0)
    assert s["alpha_annualized"] == pytest.approx(0.0, abs=1e-10)
    assert s["tracking_error"] == pytest.approx(0.0, abs=1e-12)
    assert s["time_weighted_return"] == pytest.approx(close.iloc[-1] / close.iloc[0] - 1)


def test_twr_ignores_cash_flows_from_new_purchases():
    a = _series(0.001)
    h = [portfolio.Holding("A", 10, 100, "2023-01-02"), portfolio.Holding("A", 1000, float(a.iloc[150]), a.index[150].date().isoformat())]
    res = portfolio.analyze(h, {"A": _data(a)}, _data(a), {"A": "X"}, 0.0)
    # a big second purchase must not show up as a return; TWR equals the security's return
    assert res["summary"]["time_weighted_return"] == pytest.approx(a.iloc[-1] / a.iloc[0] - 1, rel=1e-9)


def test_split_and_dividend_handling():
    idx = pd.bdate_range("2023-01-02", periods=100)
    adj = pd.Series(50.0, index=idx)
    raw = adj.copy(); raw[idx < idx[50]] *= 2                     # 2-for-1 split on day 50
    splits = pd.Series([2.0], index=pd.DatetimeIndex([idx[50]]))
    divs = pd.Series([1.0, 0.5], index=pd.DatetimeIndex([idx[20], idx[70]]))   # as-traded per-share amounts
    res = portfolio.analyze([portfolio.Holding("S", 10, 100.0, "2023-01-02")], {"S": _data(raw, divs, splits)},
                            _data(adj), {"S": "X"}, 0.0)
    p = res["positions"][0]
    assert p["shares_current"] == 20
    assert p["market_value"] == pytest.approx(20 * 50)
    assert p["dividends_received"] == pytest.approx(10 * 1.0 + 20 * 0.5)
    assert p["total_pl"] == pytest.approx(20 * 50 + 20 - 1000)
    assert res["summary"]["max_drawdown"] == pytest.approx(0.0)


def test_purchase_before_listing_is_rejected():
    a = _series(0.0)
    with pytest.raises(ValueError, match="before the first available price"):
        portfolio.analyze([portfolio.Holding("A", 1, 1, "2020-01-01")], {"A": _data(a)}, _data(a), {}, 0.0)


@pytest.mark.parametrize("buy_day, expected", [(19, 10.0), (20, 0.0)])
def test_dividend_goes_to_holders_before_the_ex_date(buy_day, expected):
    """A purchase on the ex-date is made at the ex-dividend price, so the seller keeps that dividend."""
    idx = pd.bdate_range("2023-01-02", periods=40)
    px = pd.Series(50.0, index=idx)
    divs = pd.Series([1.0], index=pd.DatetimeIndex([idx[20]]))
    res = portfolio.analyze([portfolio.Holding("S", 10, 50.0, idx[buy_day].date().isoformat())], {"S": _data(px, divs)},
                            _data(px), {"S": "X"}, 0.0)
    assert res["positions"][0]["dividends_received"] == pytest.approx(expected)
