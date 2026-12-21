"""LBO model: a hand-worked one-year deal, IRR, the iterative interest solve, the revolver, the
returns bridge and sensitivities."""
import random

import pytest
from fastapi.testclient import TestClient

from app.finance import lbo
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def deal(n=1, **kw) -> lbo.LBOAssumptions:
    a = dict(ltm_revenue=1000.0, ltm_ebitda=100.0, entry_multiple=10.0, exit_multiple=10.0,
             revenue_growth=[0.0] * n, ebitda_margin=[0.10] * n, da_pct=0.01, capex_pct=0.01, nwc_pct=0.0, tax_rate=0.25,
             tranches=[lbo.Tranche("TLB", 3.0, 0.08, 0.01, True), lbo.Tranche("Notes", 2.0, 0.10, 0.0, False)],
             transaction_fee_pct=0.02, financing_fee_pct=0.02, min_cash=0.0, sweep_pct=1.0, revolver_rate=0.07,
             interest_on_average=False)
    a.update(kw)
    return lbo.LBOAssumptions(**a)


def test_one_year_deal_by_hand():
    r = lbo.run_lbo(deal())
    su = r["sources_uses"]
    # EV 1,000; fees 20 + 2% x 500 = 10; uses 1,030; debt 500 -> sponsor equity 530
    assert su["entry_ev"] == pytest.approx(1000) and su["total_uses"] == pytest.approx(1030)
    assert su["sponsor_equity"] == pytest.approx(530)
    y = r["years"][0]
    # EBITDA 100, D&A 10, EBIT 90; interest 300 x 8% + 200 x 10% = 44; fee amortization 10
    assert y["interest"] == pytest.approx(44) and y["fee_amortization"] == pytest.approx(10)
    # pre-tax 36, tax 9, NI 27; FCF = 27 + 10 + 10 - 10 = 37; mandatory 3, sweep 34
    assert y["net_income"] == pytest.approx(27) and y["fcf"] == pytest.approx(37)
    assert y["mandatory"] == pytest.approx([3, 0]) and y["sweep"] == pytest.approx([34, 0])
    assert y["closing_debt"] == pytest.approx([263, 200])
    # Exit: 10x 100 = 1,000 - 463 debt = 537 equity; MOIC 537/530; IRR = MOIC - 1 for one year
    e = r["exit"]
    assert e["equity_value"] == pytest.approx(537)
    assert e["moic"] == pytest.approx(537 / 530) and e["irr"] == pytest.approx(537 / 530 - 1, abs=1e-9)
    # Bridge: no EBITDA growth or multiple change; 37 of debt repaid less 30 of fees = 7
    assert r["bridge"]["Debt repaid"] == pytest.approx(37) and r["bridge"]["Fees"] == pytest.approx(-30)
    assert sum(r["bridge"].values()) == pytest.approx(7) and r["checks"]["bridge_ties"]


def test_irr_matches_closed_form():
    assert lbo.irr([-100, 0, 0, 150]) == pytest.approx(1.5 ** (1 / 3) - 1, abs=1e-10)
    assert lbo.irr([-100, 10, 10, 110]) == pytest.approx(0.10, abs=1e-10)
    assert lbo.irr([-100, -5]) is None


def test_average_interest_with_sweep_matches_closed_form():
    """One prepayable tranche, average-balance interest, 100% sweep: closing debt C solves
    C (1 - r(1-t)/2) = O - c0 + min cash - K + r(1-t) O / 2, K = (EBIT - fee amort)(1-t) + D&A + fee amort - CapEx."""
    a = deal(tranches=[lbo.Tranche("TLB", 5.0, 0.08, 0.0, True)], interest_on_average=True)
    r = lbo.run_lbo(a)
    o, r_, t, fa = 500.0, 0.08, 0.25, 10.0
    k = (90 - fa) * (1 - t) + 10 + fa - 10
    c = (o - 0 + 0 - k + r_ * (1 - t) * o / 2) / (1 - r_ * (1 - t) / 2)
    assert r["years"][0]["closing_debt"][0] == pytest.approx(c, rel=1e-10)
    assert r["years"][0]["interest"] == pytest.approx(r_ * (o + c) / 2, rel=1e-10)


def test_revolver_covers_shortfalls_and_is_repaid_first():
    # CapEx of 30% of revenue; financing fees of 10 amortize at 5 a year over two years.
    # Year-1 FCF = (90 - 44 - 5) x 0.75 + 10 + 5 - 300 = -254.25. With 3 of mandatory amortization and cash
    # already at the 50 minimum, the revolver draws 257.25 and nothing is swept.
    a = deal(n=2, capex_pct=0.30, min_cash=50.0, ebitda_margin=[0.10, 0.90])
    r = lbo.run_lbo(a)
    y1, y2 = r["years"]
    assert y1["fcf"] == pytest.approx(-254.25) and y1["revolver"] == pytest.approx(257.25)
    assert y1["cash"] == pytest.approx(50) and y1["sweep"] == pytest.approx([0, 0])
    # Year 2 (90% margin) generates enough to repay the revolver in full before anything is swept.
    assert y2["revolver"] == pytest.approx(0) and y2["revolver_change"] == pytest.approx(-257.25)
    assert y2["sweep"][0] > 0 and y2["cash"] == pytest.approx(50)
    assert r["checks"]["min_cash_kept"] and r["checks"]["revolver_years"] == [2026]


@pytest.mark.parametrize("seed", range(20))
def test_sources_uses_and_bridge_always_tie(seed):
    rnd = random.Random(seed)
    n = rnd.randint(1, 7)
    a = deal(n=n, entry_multiple=rnd.uniform(5, 15), exit_multiple=rnd.uniform(5, 15),
             revenue_growth=[rnd.uniform(-0.1, 0.2) for _ in range(n)], ebitda_margin=[rnd.uniform(0.05, 0.4) for _ in range(n)],
             da_pct=rnd.uniform(0, 0.05), capex_pct=rnd.uniform(0, 0.1), nwc_pct=rnd.uniform(-0.05, 0.2),
             tax_rate=rnd.uniform(0, 0.35), min_cash=rnd.uniform(0, 80), sweep_pct=rnd.uniform(0, 1),
             interest_on_average=rnd.random() < 0.5,
             tranches=[lbo.Tranche("TLB", rnd.uniform(0, 4), rnd.uniform(0.04, 0.1), rnd.uniform(0, 0.1), True),
                       lbo.Tranche("Notes", rnd.uniform(0, 3), rnd.uniform(0.06, 0.12), 0.0, rnd.random() < 0.5)])
    r = lbo.run_lbo(a)
    c = r["checks"]
    assert c["sources_equal_uses"] and c["bridge_ties"] and c["debt_non_negative"] and c["min_cash_kept"]


def test_sensitivity_moves_the_right_way():
    s = lbo.sensitivity(deal(n=5, revenue_growth=[0.05] * 5), [8.0, 9.0, 10.0, 11.0, 12.0], [8.0, 9.0, 10.0, 11.0, 12.0])
    for row in s["irr"]:
        assert all(row[j] < row[j + 1] for j in range(4))            # higher exit -> higher IRR
    for j in range(5):
        col = [s["irr"][i][j] for i in range(5)]
        assert all(col[i] > col[i + 1] for i in range(4))             # higher entry -> lower IRR


def test_invalid_deals_are_rejected(client):
    with pytest.raises(ValueError):
        lbo.run_lbo(deal(ltm_ebitda=0.0))
    d = client.get("/api/lbo/PNHR/defaults").json()
    bad = client.post("/api/lbo", json={"ticker": "PNHR", "assumptions": {**d["assumptions"], "entry_multiple": -1}})
    assert bad.status_code == 422


def test_api_defaults_and_run(client):
    d = client.get("/api/lbo/PNHR/defaults").json()
    a = d["assumptions"]
    assert a["exit_multiple"] == a["entry_multiple"] and len(a["tranches"]) == 2
    # The default entry multiple is a 25% premium to the share price.
    assert d["offer"]["premium"] == pytest.approx(0.25, abs=0.01)
    r = client.post("/api/lbo", json={"ticker": "PNHR", "assumptions": a}).json()
    assert r["checks"]["sources_equal_uses"] and r["checks"]["bridge_ties"]
    assert len(r["sensitivity"]["irr"]) == 5 and r["exit"]["irr"] is not None


def test_max_entry_multiple_hits_the_target_irr():
    a = deal(n=5, revenue_growth=[0.05] * 5, ebitda_margin=[0.12] * 5)
    m = lbo.max_entry_multiple(a, 0.20)
    assert m is not None
    at = lbo.run_lbo(lbo.LBOAssumptions(**{**a.__dict__, "tranches": a.tranches, "entry_multiple": m}))["exit"]["irr"]
    assert at == pytest.approx(0.20, abs=1e-6)
    # Near the multiple where debt covers the whole price, IRR is unbounded, so any high target is reachable;
    # a target so low that even a 100x entry beats it has no answer.
    assert lbo.max_entry_multiple(a, 5.0) is not None
    assert lbo.max_entry_multiple(a, -0.9) is None
