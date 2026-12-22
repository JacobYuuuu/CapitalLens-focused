import pytest

from app.finance import comps, ratios


def fin_fixture():
    return {
        "fiscal_years": [2023, 2024, 2025],
        "income_statement": {"revenue": [100, 110, 121], "gross_profit": [40, 44, 48.4], "operating_income": [20, 22, 24.2],
                             "net_income": [10, 12, 14], "eps_diluted": [1.0, 1.2, 1.4], "pretax_income": [13, 15.6, 18.2],
                             "income_tax": [3, 3.6, 4.2], "interest_expense": [2, 2, 2]},
        "balance_sheet": {"total_equity": [50, 60, 70], "total_assets": [100, 110, 120], "cash_and_equivalents": [10, 10, 20],
                          "short_term_debt": [5, 5, 5], "long_term_debt": [25, 25, 25], "total_current_assets": [40, 45, 50],
                          "total_current_liabilities": [20, 20, 25], "inventory": [10, 10, 10]},
        "cash_flow": {"depreciation_amortization": [5, 5, 6], "operating_cash_flow": [15, 17, 19], "capital_expenditures": [-5, -5, -6]},
    }


def test_growth_margins_and_cagr():
    r = ratios.compute_ratios(fin_fixture())
    assert r["revenue_growth"] == [None, pytest.approx(0.10), pytest.approx(0.10)]
    assert r["gross_margin"][-1] == pytest.approx(0.40)
    assert r["operating_margin"][-1] == pytest.approx(0.20)
    assert r["net_margin"][-1] == pytest.approx(14 / 121)
    assert r["cagr"]["revenue"] == pytest.approx(0.10)
    assert ratios.cagr(100, 161.051, 5) == pytest.approx(0.10, abs=1e-6)


def test_returns_use_average_balances():
    r = ratios.compute_ratios(fin_fixture())
    assert r["roe"][-1] == pytest.approx(14 / 65)          # avg equity (60 + 70) / 2
    assert r["roa"][-1] == pytest.approx(14 / 115)
    etr = 4.2 / 18.2
    ic = ((30 + 60 - 10) + (30 + 70 - 20)) / 2
    assert r["roic"][-1] == pytest.approx(24.2 * (1 - etr) / ic)


def test_leverage_and_liquidity():
    r = ratios.compute_ratios(fin_fixture())
    assert r["debt_to_equity"][-1] == pytest.approx(30 / 70)
    assert r["current_ratio"][-1] == pytest.approx(2.0)
    assert r["quick_ratio"][-1] == pytest.approx(40 / 25)
    assert r["interest_coverage"][-1] == pytest.approx(12.1)


def test_undefined_ratios_return_none():
    assert ratios.safe_div(1, 0) is None
    assert ratios.growth_series([-5, 10]) == [None, None]     # growth off a negative base is not meaningful
    assert ratios.cagr(0, 10, 3) is None


def test_valuation_multiples():
    v = ratios.valuation_multiples(fin_fixture(), price=28.0, shares_outstanding=10)
    assert v["market_cap"] == 280
    assert v["enterprise_value"] == pytest.approx(280 + 30 - 20)
    assert v["pe"] == pytest.approx(20.0)
    assert v["ev_ebitda"] == pytest.approx(290 / 30.2)
    assert v["ps"] == pytest.approx(280 / 121)
    assert v["pb"] == pytest.approx(4.0)
    f = fin_fixture(); f["income_statement"]["eps_diluted"][-1] = -0.5
    assert ratios.valuation_multiples(f, 28.0, 10)["pe"] is None


def _snap(t, **kw):
    base = dict(ticker=t, price=10.0, market_cap=100, enterprise_value=120, pe=15.0, ev_ebitda=10.0, ev_revenue=2.0, ps=1.5,
                pb=3.0, revenue=60, ebitda=12, net_income=6, book_equity=30, net_debt=20, shares=10, revenue_growth=0.1,
                gross_margin=0.5, ebitda_margin=0.2, operating_margin=0.15, net_margin=0.1, roe=0.2, roic=0.15, debt_to_equity=0.5)
    base.update(kw)
    return base


def test_comps_median_mean_and_implied_prices():
    target = _snap("T", net_income=8, ebitda=20, net_debt=40, shares=10)
    peers = [_snap("A", pe=10.0, ev_ebitda=8.0), _snap("B", pe=20.0, ev_ebitda=12.0), _snap("C", pe=30.0, ev_ebitda=-5.0),
             _snap("D", pe=250.0, ev_ebitda=10.0)]
    out = comps.run_comps(target, peers)
    st = out["multiple_stats"]
    assert st["pe"]["median"] == 20.0 and st["pe"]["n"] == 3          # 250x excluded as outlier
    assert st["ev_ebitda"]["median"] == 10.0 and st["ev_ebitda"]["mean"] == pytest.approx(10.0)  # negative excluded
    row = {r["multiple"]: r for r in out["implied_prices"]}
    assert row["pe"]["implied_price_median"] == pytest.approx(20 * 8 / 10)
    assert row["ev_ebitda"]["implied_price_median"] == pytest.approx((10 * 20 - 40) / 10)
    assert set(row["pe"]["excluded_peers"]) == {"D"} and set(row["ev_ebitda"]["excluded_peers"]) == {"C"}


def test_comps_requires_peers_and_handles_negative_target_metric():
    with pytest.raises(ValueError):
        comps.run_comps(_snap("T"), [])
    out = comps.run_comps(_snap("T", net_income=-3), [_snap("A")])
    assert {r["multiple"]: r for r in out["implied_prices"]}["pe"]["implied_price_median"] is None


def test_implied_price_is_not_meaningful_when_net_debt_exceeds_implied_ev():
    """EV/EBITDA 10x on EBITDA 12 = EV 120; net debt 150 leaves negative equity, so no implied price."""
    out = comps.run_comps(_snap("T", ebitda=12, net_debt=150), [_snap("A", ev_ebitda=10.0), _snap("B", ev_ebitda=10.0)])
    row = {r["multiple"]: r for r in out["implied_prices"]}
    assert row["ev_ebitda"]["implied_price_median"] is None
    assert row["pe"]["implied_price_median"] == pytest.approx(15 * 6 / 10)         # equity multiples unaffected
    assert all(p is None or p > 0 for r in out["implied_prices"] for p in (r["implied_price_low"], r["implied_price_high"]))


def test_implied_price_with_zero_shares_is_none():
    assert comps.implied_price("pe", 15.0, _snap("T", shares=0)) is None


@pytest.mark.parametrize("net_debt, words", [(-20.0, "+ 20.0 net cash)"), (20.0, "- 20.0 net debt)")])
def test_ev_formula_reads_correctly_for_net_cash_and_net_debt(net_debt, words):
    """The arithmetic shown for an EV multiple is bracketed and never prints a double minus."""
    out = comps.run_comps(_snap("T", ebitda=12, net_debt=net_debt), [_snap("A", ev_ebitda=10.0), _snap("B", ev_ebitda=10.0)])
    f = {r["multiple"]: r for r in out["implied_prices"]}["ev_ebitda"]["formula"]
    assert f.startswith("(10.00x x 12.0 ") and words in f and "- -" not in f
