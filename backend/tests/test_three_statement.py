"""Three-statement model: hand-calculated examples, the iterative interest solve, the revolver,
depreciation schedules, balance-sheet integrity and the DCF hand-off."""
import random

import pytest
from fastapi.testclient import TestClient

from app.finance import dcf
from app.finance import three_statement as ts
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def base(**kw) -> ts.BaseBalances:
    # Opening balance sheet: assets 100 + 100 + 40 + 500 = 740; liabilities 40 + 200 = 240; equity 500.
    b = dict(year=2025, revenue=1000.0, cogs=400.0, cash=100.0, receivables=100.0, inventory=40.0,
             other_current_assets=0.0, ppe=500.0, goodwill_intangibles=0.0, other_assets=0.0, payables=40.0,
             accrued=0.0, other_current_liabilities=0.0, debt=200.0, revolver=0.0, other_liabilities=0.0,
             equity=500.0, shares=100.0, da=50.0)
    b.update(kw)
    return ts.BaseBalances(**b)


def assume(n=1, **kw) -> ts.ModelAssumptions:
    a = dict(revenue_growth=[0.10] * n, gross_margin=[0.60] * n, opex_pct=[0.30] * n, sbc_pct=[0.0] * n,
             capex_pct=[0.05] * n, debt_change=[0.0] * n, tax_rate=0.25, dso=36.5, dio=36.5, dpo=36.5,
             accrued_pct=0.0, other_ca_pct=0.0, other_cl_pct=0.0, useful_life=10, existing_ppe_life=10,
             debt_rate=0.05, revolver_rate=0.06, cash_rate=0.0, min_cash=0.0, dividend_payout=0.0, buyback_pct=0.0,
             share_price=None, interest_on_average=False, da_method="pct_revenue", da_pct=[0.05] * n)
    a.update(kw)
    return ts.ModelAssumptions(**a)


def test_one_year_by_hand():
    y = ts.run_model(base(), assume())["years"][0]
    # Revenue 1,100; COGS 440; GP 660; opex 330; EBITDA 330; D&A 55; EBIT 275
    assert y["revenue"] == pytest.approx(1100) and y["ebitda"] == pytest.approx(330) and y["ebit"] == pytest.approx(275)
    # Interest 5% x 200 opening debt = 10; pre-tax 265; tax 66.25; NI 198.75
    assert y["interest_expense"] == pytest.approx(10) and y["net_income"] == pytest.approx(198.75)
    # AR 110, inventory 44, AP 44 -> NWC 110 vs 100: change 10
    assert y["receivables"] == pytest.approx(110) and y["inventory"] == pytest.approx(44) and y["payables"] == pytest.approx(44)
    assert y["change_nwc"] == pytest.approx(10)
    # CFO = 198.75 + 55 - 10 = 243.75; cash = 100 + 243.75 - 55 = 288.75; PP&E 500 + 55 - 55
    assert y["cfo"] == pytest.approx(243.75) and y["cash"] == pytest.approx(288.75) and y["ppe"] == pytest.approx(500)
    assert y["equity"] == pytest.approx(698.75)
    assert y["total_assets"] == pytest.approx(942.75) and y["balance_check"] == pytest.approx(0, abs=1e-9)
    # UFCF = 275 x 0.75 + 55 - 55 - 10 = 196.25
    assert y["ufcf"] == pytest.approx(196.25)


def test_average_interest_matches_closed_form():
    """With a constant debt balance and no revolver, cash at year end solves a linear equation:
    X (1 - r_c (1 - t) / 2) = C0 + (EBIT - I + r_c C0 / 2)(1 - t) + D&A - dNWC - CapEx."""
    a = assume(cash_rate=0.04, interest_on_average=True)
    out = ts.run_model(base(), a)
    y = out["years"][0]
    rc, t, c0 = 0.04, 0.25, 100.0
    x = (c0 + (275 - 10 + rc * c0 / 2) * (1 - t) + 55 - 10 - 55) / (1 - rc * (1 - t) / 2)
    assert y["cash"] == pytest.approx(x, rel=1e-10)
    assert y["interest_income"] == pytest.approx(rc * (c0 + x) / 2, rel=1e-10)
    assert out["checks"]["converged"] and out["checks"]["balanced"]


def test_revolver_draws_to_minimum_cash_and_is_repaid():
    # Year 1: cash before the revolver is 288.75 (as in the hand example), below the 400 minimum -> draw 111.25.
    a = assume(n=2, min_cash=400.0)
    b = base()
    out = ts.run_model(b, a)
    y1, y2 = out["years"]
    assert y1["revolver"] == pytest.approx(400 - 288.75) and y1["cash"] == pytest.approx(400)
    # Year 2 generates cash, so the revolver is repaid before cash builds above the minimum.
    assert y2["revolver"] < y1["revolver"]
    assert y2["interest_expense"] == pytest.approx(0.05 * 200 + 0.06 * y1["revolver"])  # opening balances
    assert out["checks"]["balanced"] and out["checks"]["revolver_used"]


def test_waterfall_depreciation_by_vintage():
    a = assume(n=5, da_method="waterfall", existing_ppe_life=3, useful_life=4, capex_pct=[0.0] * 5)
    b = base(ppe=300.0)
    capex = [100.0] * 5
    dep = ts.depreciation_schedule(b, a, capex, [1000.0] * 5)
    # Existing 300 over 3 years; each 100 vintage over 4 years from the year it is spent.
    assert dep["existing"] == pytest.approx([100, 100, 100, 0, 0])
    assert dep["total"] == pytest.approx([125, 150, 175, 100, 100])


def test_pct_revenue_depreciation_never_drives_ppe_negative():
    a = assume(n=2, da_pct=[0.9, 0.9], capex_pct=[0.0, 0.0])
    out = ts.run_model(base(ppe=50.0), a)
    assert all(y["ppe"] >= -1e-9 for y in out["years"])
    assert out["years"][0]["da"] == pytest.approx(50)


@pytest.mark.parametrize("seed", range(25))
def test_balance_sheet_always_balances(seed):
    rnd = random.Random(seed)
    n = rnd.randint(1, 7)
    a = assume(
        n=n, revenue_growth=[rnd.uniform(-0.3, 0.4) for _ in range(n)], gross_margin=[rnd.uniform(0.1, 0.9) for _ in range(n)],
        opex_pct=[rnd.uniform(0.0, 0.8) for _ in range(n)], sbc_pct=[rnd.uniform(0, 0.08) for _ in range(n)],
        capex_pct=[rnd.uniform(0, 0.2) for _ in range(n)], debt_change=[rnd.uniform(-30, 80) for _ in range(n)],
        tax_rate=rnd.uniform(0, 0.4), dso=rnd.uniform(0, 120), dio=rnd.uniform(0, 120), dpo=rnd.uniform(0, 120),
        accrued_pct=rnd.uniform(0, 0.1), other_ca_pct=rnd.uniform(0, 0.1), other_cl_pct=rnd.uniform(0, 0.1),
        useful_life=rnd.randint(2, 15), existing_ppe_life=rnd.uniform(1, 10), debt_rate=rnd.uniform(0, 0.12),
        revolver_rate=rnd.uniform(0, 0.15), cash_rate=rnd.uniform(0, 0.06), min_cash=rnd.uniform(0, 300),
        dividend_payout=rnd.uniform(0, 0.6), buyback_pct=rnd.uniform(0, 0.6), share_price=rnd.uniform(5, 100),
        interest_on_average=rnd.random() < 0.7, da_method=rnd.choice(["pct_revenue", "waterfall"]),
        da_pct=[rnd.uniform(0, 0.15) for _ in range(n)])
    out = ts.run_model(base(debt=400.0, equity=300.0), a)
    assert out["checks"]["balanced"], out["checks"]
    assert out["checks"]["converged"]
    for y in out["years"]:
        assert y["cash"] >= min(a.min_cash, 1e18) - 1e-6 or y["revolver"] == pytest.approx(0)
        assert y["revolver"] >= -1e-9


def test_dcf_handoff_is_exact_when_working_capital_scales_with_revenue():
    # Base days equal the forecast days and the gross margin is unchanged, so NWC is a constant
    # share of revenue and the DCF's single NWC % reproduces every year's change exactly.
    a = assume(n=5, revenue_growth=[0.12, 0.10, 0.08, 0.06, 0.04], tax_rate=0.21, da_pct=[0.05] * 5)
    b = base()
    out = ts.run_model(b, a)
    t = ts.to_dcf_inputs(b, a, out)
    d = dcf.run_dcf(dcf.DCFAssumptions(**t, wacc=0.09, terminal_growth=0.025, exit_multiple=10.0))
    for p, y in zip(d["projections"], out["years"]):
        assert p["ufcf"] == pytest.approx(y["ufcf"], rel=1e-10)
    assert t["nwc_pct"] == pytest.approx(0.10)       # NWC = 10% of revenue: 100 / 1,000


def test_repaying_more_debt_than_outstanding_is_rejected():
    with pytest.raises(ValueError, match="exceed"):
        ts.run_model(base(), assume(debt_change=[-250.0]))


def test_mapped_base_balances_for_every_demo_company(client):
    from app.data import service
    for t in ["NVTK", "ALTV", "HLXS", "QNTV", "MRDV", "PNHR", "SLVN", "VNTR", "RDGW", "HVLN"]:
        fin = service.financials(t)
        for row in ts.historical_rows(fin):
            assert row["balance_check"] == pytest.approx(0, abs=1e-6)


def test_api_defaults_run_and_handoff(client):
    d = client.get("/api/model3/NVTK/defaults").json()
    assert d["is_demo"] and d["assumptions"]["da_method"] == "pct_revenue"
    r = client.post("/api/model3", json={"ticker": "NVTK", "assumptions": d["assumptions"]}).json()
    assert r["checks"]["balanced"] and len(r["years"]) == 5 and len(r["historical"]) == 5
    # The hand-off reproduces the DCF page's default value to within working-capital timing.
    dcf_default = client.post("/api/dcf", json={**client.get("/api/dcf/NVTK/defaults").json()["assumptions"],
                                                 "wacc": d["wacc"]}).json()["result"]["value_per_share"]
    assert r["transfer_check"]["value_per_share"] == pytest.approx(dcf_default, rel=0.01)
    assert r["transfer_check"]["max_relative_difference"] < 0.01
    bad = client.post("/api/model3", json={"ticker": "NVTK", "assumptions": {**d["assumptions"], "debt_change": [-1e6] * 5}})
    assert bad.status_code == 422
