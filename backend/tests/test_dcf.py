"""DCF and WACC formulas checked against hand-computed examples."""
import pytest

from app.finance import dcf
from app.finance.dcf import DCFAssumptions, ScenarioShift
from app.finance.wacc import WaccInputs, compute_wacc, cost_of_equity, regression_beta


def base(**kw) -> DCFAssumptions:
    a = dict(base_revenue=1000, revenue_growth=[0.10, 0.10], ebit_margin=[0.20, 0.20], tax_rate=0.25,
             da_pct=[0.05, 0.05], capex_pct=[0.05, 0.05], nwc_pct=0.10, wacc=0.10, terminal_growth=0.02,
             exit_multiple=10.0, net_debt=100, shares_outstanding=10, current_price=150.0)
    a.update(kw)
    return DCFAssumptions(**a)


def test_capm_and_wacc_textbook_example():
    # k_e = 4% + 1.2 x 5% = 10%; k_d after tax = 6% x 0.75 = 4.5%; WACC = 0.8 x 10% + 0.2 x 4.5% = 8.9%
    assert cost_of_equity(0.04, 1.2, 0.05) == pytest.approx(0.10)
    w = compute_wacc(WaccInputs(0.04, 1.2, 0.05, 0.06, 0.25, 800, 200))
    assert w["cost_of_equity"] == pytest.approx(0.10)
    assert w["after_tax_cost_of_debt"] == pytest.approx(0.045)
    assert w["wacc"] == pytest.approx(0.089)


def test_wacc_rejects_zero_capital():
    with pytest.raises(ValueError):
        compute_wacc(WaccInputs(0.04, 1, 0.05, 0.05, 0.2, 0, 0))


def test_gordon_growth_terminal_value():
    assert dcf.gordon_terminal_value(100, 0.10, 0.02) == pytest.approx(1275.0)
    with pytest.raises(ValueError):
        dcf.gordon_terminal_value(100, 0.05, 0.05)


def test_two_year_dcf_matches_hand_calculation():
    r = dcf.run_dcf(base())
    p1, p2 = r["projections"]
    # Year 1: revenue 1100, EBIT 220, NOPAT 165, D&A 55, CapEx 55, dNWC 10 -> UFCF 155
    assert p1["revenue"] == pytest.approx(1100) and p1["ufcf"] == pytest.approx(155)
    # Year 2: revenue 1210, NOPAT 181.5, D&A 60.5, CapEx 60.5, dNWC 11 -> UFCF 170.5
    assert p2["ufcf"] == pytest.approx(170.5)
    assert p1["pv_ufcf"] == pytest.approx(155 / 1.1)
    assert p2["pv_ufcf"] == pytest.approx(170.5 / 1.21)
    tv = 170.5 * 1.02 / 0.08
    assert r["terminal_value"] == pytest.approx(tv)
    ev = 155 / 1.1 + 170.5 / 1.21 + tv / 1.21
    assert r["enterprise_value"] == pytest.approx(ev)
    assert r["equity_value"] == pytest.approx(ev - 100)
    assert r["value_per_share"] == pytest.approx((ev - 100) / 10)
    assert r["upside"] == pytest.approx((ev - 100) / 10 / 150 - 1)


def test_exit_multiple_method():
    r = dcf.run_dcf(base(terminal_method="exit_multiple"))
    ebitda_2 = 1210 * 0.20 + 1210 * 0.05
    assert r["terminal_value"] == pytest.approx(ebitda_2 * 10)


def test_mid_year_convention_discounts_half_period_earlier():
    r = dcf.run_dcf(base(mid_year=True))
    assert r["projections"][0]["discount_factor"] == pytest.approx(1 / 1.1 ** 0.5)
    assert r["projections"][1]["discount_factor"] == pytest.approx(1 / 1.1 ** 1.5)
    assert r["value_per_share"] > dcf.run_dcf(base())["value_per_share"]


def test_cross_checks_are_mutually_consistent():
    r = dcf.run_dcf(base())
    # implied growth from the perpetuity TV must give back the assumed terminal growth
    assert dcf.implied_perpetual_growth(r["cross_check"]["perpetuity_tv"], r["projections"][-1]["ufcf"], 0.10) == pytest.approx(0.02)
    assert r["cross_check"]["implied_exit_multiple"] == pytest.approx(r["cross_check"]["perpetuity_tv"] / 302.5)


@pytest.mark.parametrize("bad", [dict(terminal_growth=0.10), dict(revenue_growth=[0.1]), dict(shares_outstanding=0),
                                 dict(tax_rate=1.2), dict(base_revenue=-5)])
def test_invalid_assumptions_are_rejected(bad):
    with pytest.raises(ValueError):
        dcf.run_dcf(base(**bad))


def test_sensitivity_centre_equals_base_and_is_monotonic_in_wacc():
    a = base()
    s = dcf.sensitivity(a)
    assert s["values"][2][2] == pytest.approx(dcf.run_dcf(a)["value_per_share"])
    col = [row[2] for row in s["values"]]
    assert all(x > y for x, y in zip(col, col[1:]))           # higher WACC -> lower value
    assert all(x < y for x, y in zip(s["values"][2], s["values"][2][1:]))  # higher g -> higher value


def test_sensitivity_marks_invalid_cells():
    s = dcf.sensitivity(base(wacc=0.03, terminal_growth=0.02))
    assert any(v is None for row in s["values"] for v in row)


def test_scenarios_probability_weighting():
    a = base()
    shifts = [ScenarioShift("Bear", -0.05, -0.02, 0.01, 0, 0, 0.25), ScenarioShift("Base", probability=0.5),
              ScenarioShift("Bull", 0.05, 0.02, -0.01, 0, 0, 0.25)]
    out = dcf.scenarios(a, shifts)
    v = {s["name"]: s["value_per_share"] for s in out["scenarios"]}
    assert v["Bear"] < v["Base"] < v["Bull"]
    assert v["Base"] == pytest.approx(dcf.run_dcf(a)["value_per_share"])
    assert out["probability_weighted_value"] == pytest.approx(0.25 * v["Bear"] + 0.5 * v["Base"] + 0.25 * v["Bull"])
    out2 = dcf.scenarios(a, shifts[:2])
    assert out2["probability_weighted_value"] is None and out2["note"]


def test_regression_beta_recovers_known_beta():
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(0)
    m = pd.Series(rng.normal(0, 0.01, 2000))
    asset = 1.5 * m + pd.Series(rng.normal(0, 0.002, 2000))
    b = regression_beta(asset, m, blume_adjust=False)
    assert b["raw_beta"] == pytest.approx(1.5, abs=0.02)
    assert regression_beta(asset, m)["adjusted_beta"] == pytest.approx(0.67 * b["raw_beta"] + 0.33)


def test_default_assumptions_are_derived_from_history():
    from app.data import demo
    fin = demo.financials("NVTK")
    a, rationale = dcf.default_assumptions(fin, 200.0, fin["shares_outstanding"], 0.09)
    assert a.base_revenue == fin["income_statement"]["revenue"][-1]
    assert len(a.revenue_growth) == 5 and a.revenue_growth[-1] <= a.revenue_growth[0]
    assert 0.10 <= a.tax_rate <= 0.30
    assert set(rationale) >= {"revenue_growth", "ebit_margin", "tax_rate", "exit_multiple"}
    dcf.run_dcf(a)  # defaults must always produce a valid model


def test_default_assumptions_skip_unreported_years():
    """A filer that omits D&A or capex for a year (None in the statements) must not break the defaults."""
    from app.data import service
    from app.finance import dcf as d
    fin = service.financials("NVTK")
    fin = {**fin, "cash_flow": {**fin["cash_flow"], "depreciation_amortization": [None, None, None, 400.0, None]}}
    a, why = d.default_assumptions(fin, 100.0, fin["shares_outstanding"], 0.09)
    assert a.da_pct[0] == pytest.approx(min(0.3, 400.0 / fin["income_statement"]["revenue"][3]))
    assert "1 year" in why["da_pct"]
    fin = {**fin, "cash_flow": {**fin["cash_flow"], "depreciation_amortization": [None] * 5, "capital_expenditures": [None] * 5}}
    a, why = d.default_assumptions(fin, 100.0, fin["shares_outstanding"], 0.09)
    assert a.da_pct[0] == 0.03 and a.capex_pct[0] == 0.04 and "not reported" in why["capex_pct"]


# ---------------------------------------------------------------- terminal value timing (mid-year convention)
def test_mid_year_perpetuity_value_is_discounted_from_n_minus_half():
    """Regression test: the perpetuity terminal value used to be discounted N years under the mid-year
    convention. The Gordon value of a stream arriving mid-year sits at N - 0.5, so it is discounted 1.5
    years here, not 2 (Wall Street Prep, Breaking Into Wall Street)."""
    r = dcf.run_dcf(base(mid_year=True))
    tv = 170.5 * 1.02 / 0.08                                     # 2,173.875
    ev = 155 / 1.1 ** 0.5 + 170.5 / 1.1 ** 1.5 + tv / 1.1 ** 1.5
    assert r["terminal_discount_period"] == 1.5
    assert r["pv_terminal_value"] == pytest.approx(tv / 1.1 ** 1.5)
    assert r["enterprise_value"] == pytest.approx(ev)
    assert r["value_per_share"] == pytest.approx((ev - 100) / 10)
    assert "^1.5" in r["formulas"]["pv_terminal_value"]


def test_mid_year_exit_multiple_value_is_discounted_from_year_end():
    r = dcf.run_dcf(base(mid_year=True, terminal_method="exit_multiple"))
    assert r["terminal_discount_period"] == 2
    assert r["pv_terminal_value"] == pytest.approx(302.5 * 10 / 1.1 ** 2)


@pytest.mark.parametrize("mid_year", [False, True])
def test_terminal_methods_agree_when_the_multiple_is_the_implied_one(mid_year):
    """With the exit multiple set to the multiple implied by g, both methods must give the same EV, and
    the growth implied by that multiple must be g again: the cross-check is on one timing basis."""
    perp = dcf.run_dcf(base(mid_year=mid_year))
    m = perp["cross_check"]["implied_exit_multiple"]
    exit_ = dcf.run_dcf(base(mid_year=mid_year, terminal_method="exit_multiple", exit_multiple=m))
    assert exit_["enterprise_value"] == pytest.approx(perp["enterprise_value"])
    assert exit_["cross_check"]["implied_perpetual_growth"] == pytest.approx(0.02)


# ---------------------------------------------------------------- validation and warnings
@pytest.mark.parametrize("bad", [dict(terminal_method="exit_multiple", exit_multiple=0), dict(revenue_growth=[-1.0, 0.1]),
                                 dict(ebit_margin=[1.2, 0.2]), dict(capex_pct=[-0.01, 0.05]), dict(wacc=1.0), dict(nwc_pct=1.5)])
def test_more_invalid_assumptions_are_rejected(bad):
    with pytest.raises(ValueError):
        dcf.run_dcf(base(**bad))


def test_clean_model_has_no_warnings():
    assert dcf.run_dcf(base(wacc=0.12))["warnings"] == []


def test_warnings_flag_negative_terminal_cash_flow_and_equity():
    r = dcf.run_dcf(base(ebit_margin=[-0.30, -0.30], net_debt=5000))
    text = " ".join(r["warnings"])
    assert "perpetuity terminal value is negative" in text
    assert "equity value is not positive" in text
    assert r["value_per_share"] < 0          # still computed: the arithmetic is shown, the warning explains it


def test_warnings_flag_growth_above_the_economy():
    assert any("above long-run nominal GDP" in w for w in dcf.run_dcf(base(terminal_growth=0.05))["warnings"])
    exit_rich = dcf.run_dcf(base(terminal_method="exit_multiple", exit_multiple=40))
    assert exit_rich["cross_check"]["implied_perpetual_growth"] > 0.04
    assert any("exit multiple implies perpetual growth" in w for w in exit_rich["warnings"])


def test_non_positive_price_is_ignored():
    r = dcf.run_dcf(base(current_price=0))
    assert r["current_price"] is None and r["upside"] is None


# ---------------------------------------------------------------- default assumptions

def test_default_exit_multiple_is_the_current_trading_multiple():
    """Regression test: the default was computed from the projected final-year margin, not the latest
    reported EBITDA, although the rationale called it the current trading multiple."""
    from app.data import demo
    fin = demo.financials("NVTK")
    inc, cf, bal = fin["income_statement"], fin["cash_flow"], fin["balance_sheet"]
    price, shares = 200.0, fin["shares_outstanding"]
    ebitda = inc["operating_income"][-1] + cf["depreciation_amortization"][-1]
    ev = price * shares + (bal["short_term_debt"][-1] or 0) + (bal["long_term_debt"][-1] or 0) - bal["cash_and_equivalents"][-1]
    a, why = dcf.default_assumptions(fin, price, shares, 0.09)
    assert a.exit_multiple == pytest.approx(round(min(30, max(6, ev / ebitda)), 1))
    assert "EBITDA" in why["exit_multiple"]


def test_default_assumptions_cope_with_two_years_of_history():
    from app.data import demo
    fin = demo.financials("NVTK")
    cut = lambda d: {k: (v[-2:] if isinstance(v, list) else v) for k, v in d.items()}  # noqa: E731
    short = {**fin, "fiscal_years": fin["fiscal_years"][-2:], "period_ends": fin["period_ends"][-2:],
             "income_statement": cut(fin["income_statement"]), "balance_sheet": cut(fin["balance_sheet"]),
             "cash_flow": cut(fin["cash_flow"])}
    a, _ = dcf.default_assumptions(short, 200.0, fin["shares_outstanding"], 0.09)
    dcf.run_dcf(a)


def _with_balance_sheet(fin: dict, revenue: list, cf_wc: list, **bal) -> dict:
    """NVTK's statements with the last years' revenue, working-capital cash flow and balance sheet replaced."""
    n = len(revenue)
    cut = lambda d: {k: (v[-n:] if isinstance(v, list) else v) for k, v in d.items()}  # noqa: E731
    inc, cf = cut(fin["income_statement"]), cut(fin["cash_flow"])
    b = {**cut(fin["balance_sheet"]), "accrued_liabilities": [0.0] * n, "inventory": [0.0] * n, **bal}
    return {**fin, "fiscal_years": fin["fiscal_years"][-n:], "period_ends": fin["period_ends"][-n:],
            "income_statement": {**inc, "revenue": revenue}, "balance_sheet": b,
            "cash_flow": {**cf, "change_in_working_capital": cf_wc}}


def test_default_nwc_is_operating_working_capital_share_of_revenue():
    """Hand check: operating NWC = receivables + inventory - payables - accrued, averaged as a share of
    revenue over the last 3 years: (100+50-60-10)/800, (110+55-66-11)/880, (121+60-72-12)/968 = 10.0% each."""
    from app.data import demo
    fin = _with_balance_sheet(demo.financials("NVTK"), [800.0, 880.0, 968.0], [0.0, 0.0, 0.0],
                              receivables=[100.0, 110.0, 121.0], inventory=[50.0, 55.0, 60.0],
                              accounts_payable=[60.0, 66.0, 72.0], accrued_liabilities=[10.0, 11.0, 12.0])
    expected = (80 / 800 + 88 / 880 + 97 / 968) / 3
    a, why = dcf.default_assumptions(fin, 200.0, fin["shares_outstanding"], 0.09)
    assert a.nwc_pct == pytest.approx(expected)
    assert "10.0% of revenue over the last 3 years" in why["nwc_pct"]


def test_default_nwc_ignores_a_noisy_cash_flow_working_capital_line():
    """Regression test with Apple's FY2023-FY2026 SEC figures ($m). Live mode derives the cash-flow
    working-capital line as OCF - net income - D&A - SBC, a residual that also carries deferred taxes and
    one-off payments. The old default (median of -line / revenue change) gave 22.8% for a company whose
    payables exceed its receivables and inventory. The balance sheet gives -6.0%, floored at 0%."""
    from app.data import demo
    fin = _with_balance_sheet(demo.financials("NVTK"), [383285.0, 391035.0, 416161.0, 478834.0],
                              [-8804.0, 1385.0, -25089.0, -14290.0],
                              receivables=[29508.0, 33410.0, 39777.0, 43817.0], inventory=[6331.0, 7286.0, 5718.0, 14541.0],
                              accounts_payable=[62611.0, 68960.0, 69860.0, 82252.0])
    a, why = dcf.default_assumptions(fin, 342.01, fin["shares_outstanding"], 0.0958)
    assert a.nwc_pct == 0.0
    assert "-6.0% of revenue" in why["nwc_pct"] and "Set to 0%" in why["nwc_pct"]


def test_default_nwc_falls_back_when_receivables_and_payables_are_missing():
    from app.data import demo
    fin = demo.financials("NVTK")
    bal = {**fin["balance_sheet"], "receivables": [None] * 5, "accounts_payable": [None] * 5}
    a, why = dcf.default_assumptions({**fin, "balance_sheet": bal}, 200.0, fin["shares_outstanding"], 0.09)
    assert a.nwc_pct == 0.05 and "not reported" in why["nwc_pct"]


# ---------------------------------------------------------------- default scenarios

@pytest.mark.parametrize("margin,scale", [(0.31, 1.0), (0.15, 1.0), (0.06, 0.4), (0.0376, 0.0376 / 0.15), (-0.05, 1.0)])
def test_scenario_margin_shifts_scale_below_a_15_percent_margin(margin, scale):
    assert dcf.margin_shift_scale([0.2, margin]) == pytest.approx(scale)    # the final (steady-state) year decides


def _costco() -> dcf.DCFAssumptions:
    """Costco's live-mode defaults from its FY2026 10-K (USD millions), as the app derived them."""
    return dcf.DCFAssumptions(
        base_revenue=303154.0, revenue_growth=[0.0778, 0.0733, 0.0689, 0.0644, 0.06], ebit_margin=[0.0376] * 5,
        tax_rate=0.2473, da_pct=[0.0088] * 5, capex_pct=[0.0199] * 5, nwc_pct=0.0, wacc=0.0683,
        terminal_growth=0.025, exit_multiple=30.0, net_debt=-14045.0, shares_outstanding=443.77, current_price=1030.56)


def test_bear_case_does_not_wipe_out_a_thin_margin():
    """Regression test: the fixed -3 pp bear margin shift took Costco's 3.8% operating margin to 0.8%, an 80%
    cut far below its 3.3%-3.9% five-year range, and valued the shares below zero. Scaled to the margin, the
    bear case is a 20% cut (to 3.0%) and stays positive."""
    a = _costco()
    old = {s["name"]: s["value_per_share"] for s in dcf.scenarios(a, dcf.DEFAULT_SCENARIOS)["scenarios"]}
    assert old["Bear"] < 0
    shifts = {s.name: s for s in dcf.default_scenarios(a)}
    assert shifts["Bear"].margin_shift == pytest.approx(-0.03 * 0.0376 / 0.15, abs=1e-6)
    assert shifts["Bull"].margin_shift == pytest.approx(0.02 * 0.0376 / 0.15, abs=1e-6)
    assert a.ebit_margin[-1] + shifts["Bear"].margin_shift == pytest.approx(0.0376 * 0.8)
    new = {s["name"]: s["value_per_share"] for s in dcf.scenarios(a)["scenarios"]}
    assert 0 < new["Bear"] < new["Base"] < new["Bull"]


def test_default_scenarios_keep_full_shifts_at_normal_margins_and_explicit_shifts_are_used_as_entered():
    a = base(ebit_margin=[0.25, 0.25])
    assert dcf.default_scenarios(a) == dcf.DEFAULT_SCENARIOS
    thin = base(ebit_margin=[0.05, 0.05])
    typed = [ScenarioShift("Bear", margin_shift=-0.03, probability=0.5), ScenarioShift("Base", probability=0.5)]
    assert dcf.scenarios(thin, typed)["scenarios"][0]["margin_shift"] == -0.03     # what the user typed is kept


def test_dcf_defaults_return_the_scaled_scenarios_with_their_rationale():
    from app import analysis
    d = analysis.dcf_defaults("ALTV")                     # demo company with a 6.8% margin
    m = d["assumptions"]["ebit_margin"][-1]
    bear = next(s for s in d["scenarios"] if s["name"] == "Bear")
    assert bear["margin_shift"] == pytest.approx(-0.03 * m / 0.15, abs=1e-6)
    assert "scaled" in d["rationale"]["scenarios"]
    nvtk = analysis.dcf_defaults("NVTK")                  # 31% margin: unchanged
    assert next(s for s in nvtk["scenarios"] if s["name"] == "Bear")["margin_shift"] == -0.03


# ---------------------------------------------------------------- reverse DCF
@pytest.mark.parametrize("g", [-0.05, 0.0, 0.07, 0.25])
def test_reverse_dcf_recovers_the_growth_behind_a_price(g):
    a = base(revenue_growth=[0.10, 0.10, 0.10, 0.10, 0.10], ebit_margin=[0.2] * 5, da_pct=[0.05] * 5, capex_pct=[0.05] * 5)
    price = dcf.run_dcf(dcf.replace(a, revenue_growth=[g] * 5))["value_per_share"]
    r = dcf.implied_growth(a, price)
    assert r["available"] and r["implied_growth"] == pytest.approx(g, abs=1e-6)
    assert r["value_at_implied_growth"] == pytest.approx(price, rel=1e-6)
    assert r["base_growth_cagr"] == pytest.approx(0.10)
    assert r["gap_vs_base"] == pytest.approx(g - 0.10, abs=1e-6)


def test_reverse_dcf_uses_the_current_price_by_default_and_matches_hand_solution():
    # One year, no reinvestment: V(g) = [1000(1+g) x 0.2 x 0.75 x (1 + 1/0.08 x 1.02)] / 1.1 / 10 per share.
    a = base(revenue_growth=[0.0], ebit_margin=[0.2], da_pct=[0.0], capex_pct=[0.0], nwc_pct=0.0, net_debt=0)
    k = 0.2 * 0.75 * (1 + 1.02 / 0.08) / 1.1 / 10 * 1000      # value per share per unit of revenue index
    price = 230.0
    r = dcf.implied_growth(dcf.replace(a, current_price=price))
    assert r["implied_growth"] == pytest.approx(price / k - 1, abs=1e-6)


def test_reverse_dcf_explains_when_no_growth_rate_reaches_the_price():
    a = base()
    r = dcf.implied_growth(a, 1e6)
    assert not r["available"] and "No constant growth rate" in r["reason"] and "always below" in r["reason"]
    assert not dcf.implied_growth(a, None if a.current_price is None else -1)["available"]


def test_reverse_dcf_finds_the_lower_root_when_growth_destroys_value():
    """If each extra dollar of revenue needs more working capital than it earns, value falls with growth
    and the solver must still bracket the price rather than assume monotonicity."""
    a = base(revenue_growth=[0.1] * 3, ebit_margin=[0.10] * 3, da_pct=[0.0] * 3, capex_pct=[0.0] * 3, nwc_pct=0.9)
    slow = dcf.run_dcf(dcf.replace(a, revenue_growth=[-0.1] * 3))["value_per_share"]
    flat = dcf.run_dcf(dcf.replace(a, revenue_growth=[0.0] * 3))["value_per_share"]
    assert 0 < flat < slow                                     # value decreasing in growth
    target = (slow + flat) / 2
    r = dcf.implied_growth(a, target)
    assert r["available"] and -0.1 < r["implied_growth"] < 0.0
    assert r["value_at_implied_growth"] == pytest.approx(target, rel=1e-6)


# ---------------------------------------------------------------- WACC
def test_wacc_weights_formula_and_warnings():
    w = compute_wacc(WaccInputs(0.04, 1.2, 0.05, 0.06, 0.25, 800, 200))
    assert w["warnings"] == []
    assert "800.0 / 1,000.0 = 0.8000" in w["formula"]["weights"]
    w = compute_wacc(WaccInputs(0.04, 0.3, 0.05, 0.12, 0.0, 500, 500))   # k_d 12% > k_e 5.5%
    assert any("cost of debt is above the cost of equity" in x for x in w["warnings"])


@pytest.mark.parametrize("bad", [dict(debt_value=-1), dict(tax_rate=1.0), dict(risk_free_rate=4.2), dict(equity_risk_premium=0.9)])
def test_wacc_rejects_implausible_inputs(bad):
    x = dict(risk_free_rate=0.04, beta=1.0, equity_risk_premium=0.05, pre_tax_cost_of_debt=0.06, tax_rate=0.25,
             equity_value=800, debt_value=200)
    with pytest.raises(ValueError):
        compute_wacc(WaccInputs(**{**x, **bad}))
