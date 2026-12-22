"""M&A accretion/dilution: hand example, textbook accretion rules and the API."""
import random

import pytest
from fastapi.testclient import TestClient

from app.finance.merger import MergerAssumptions, Party, run_merger, sensitivity, transaction
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def hand_deal(**kw) -> MergerAssumptions:
    acq = Party("ACQ", "Acquirer", price=50, shares=100, net_income=[400], revenue=4000, ebitda=700, cash=400, debt=300, book_equity=2000)
    tgt = Party("TGT", "Target", price=20, shares=50, net_income=[100], revenue=1000, ebitda=200, cash=50, debt=150, book_equity=750)
    base = dict(acquirer=acq, target=tgt, premium=0.25, pct_stock=0.4, cash_available=262.5, debt_rate=0.08, cash_yield=0.04,
                advisory_fee_pct=0.01, financing_fee_pct=0.2, financing_fee_years=5, synergies=100, synergy_phase=[1.0],
                integration_costs=[40], intangibles_pct=0.4, intangibles_life=10, tax_rate=0.25)
    base.update(kw)
    return MergerAssumptions(**base)


def test_hand_example_transaction():
    tx = transaction(hand_deal())
    assert tx["offer_price"] == pytest.approx(25)
    assert tx["equity_value"] == pytest.approx(1250)
    assert tx["stock_consideration"] == pytest.approx(500)
    assert tx["new_shares"] == pytest.approx(10)
    assert tx["advisory_fees"] == pytest.approx(12.5)
    assert tx["cash_used"] == pytest.approx(262.5)
    # 500 still needed; fees of 20% come out of the proceeds: 500 / 0.8
    assert tx["new_debt"] == pytest.approx(625)
    assert tx["financing_fees"] == pytest.approx(125)
    assert tx["total_sources"] == pytest.approx(1387.5)
    assert tx["total_uses"] == pytest.approx(1387.5)
    assert tx["enterprise_value"] == pytest.approx(1350)
    assert tx["ppa"]["intangibles"] == pytest.approx(200)
    assert tx["ppa"]["goodwill"] == pytest.approx(300)
    assert tx["offer_pe"] == pytest.approx(12.5)
    assert tx["acquirer_pe"] == pytest.approx(12.5)


def test_hand_example_accretion():
    y = run_merger(hand_deal())["years"][0]
    # interest 50, forgone 10.5, fee amortization 25, intangibles 20 -> 105.5 pre-tax
    assert y["interest_new_debt"] == pytest.approx(50)
    assert y["forgone_interest"] == pytest.approx(10.5)
    assert y["fee_amortization"] == pytest.approx(25)
    assert y["intangible_amortization"] == pytest.approx(20)
    assert y["pro_forma_ni"] == pytest.approx(400 + 100 + (100 - 105.5) * 0.75)   # 495.875
    assert y["pro_forma_shares"] == pytest.approx(110)
    assert y["pro_forma_eps"] == pytest.approx(495.875 / 110)
    assert y["accretion"] == pytest.approx(495.875 / 110 / 4 - 1)
    assert y["pro_forma_ni_reported"] == pytest.approx(495.875 - 30)
    # break-even synergies: (4.0 x 110 - 500) / 0.75 + 105.5 = 25.5
    assert y["breakeven_synergies"] == pytest.approx(25.5)


def test_breakeven_synergies_give_zero_accretion():
    for seed in range(15):
        rng = random.Random(seed)
        a = hand_deal(premium=rng.uniform(0, 0.6), pct_stock=rng.uniform(0, 1), synergies=rng.uniform(0, 300))
        be = run_merger(a)["years"][0]["breakeven_synergies"]
        a.synergies = be
        assert run_merger(a)["years"][0]["accretion"] == pytest.approx(0, abs=1e-12)


def _plain(pct_stock, cash_available=0.0, **kw):
    """No fees, synergies or amortization: isolates the financing effect."""
    return hand_deal(pct_stock=pct_stock, cash_available=cash_available, advisory_fee_pct=0, financing_fee_pct=0,
                     synergies=0, intangibles_pct=0, integration_costs=[0], **kw)


def test_all_stock_accretive_iff_offer_pe_below_acquirer_pe():
    rng = random.Random(7)
    for _ in range(40):
        a = _plain(1.0, premium=rng.uniform(-0.3, 1.5))
        a.acquirer.price = rng.uniform(20, 120)
        out = run_merger(a)
        tx = out["transaction"]
        acc = out["years"][0]["accretion"]
        if abs(tx["offer_pe"] - tx["acquirer_pe"]) > 1e-6:
            assert (acc > 0) == (tx["offer_pe"] < tx["acquirer_pe"])
        # closed form: PF EPS = (NIa + NIt) / (Sa + E / Pa)
        assert out["years"][0]["pro_forma_eps"] == pytest.approx(500 / (100 + tx["equity_value"] / a.acquirer.price))


def test_all_debt_accretive_iff_earnings_yield_above_after_tax_cost():
    rng = random.Random(11)
    for _ in range(40):
        a = _plain(0.0, premium=rng.uniform(-0.3, 1.5), debt_rate=rng.uniform(0.02, 0.2))
        out = run_merger(a)
        tx = out["transaction"]
        ey = 100 / tx["equity_value"]
        after_tax = a.debt_rate * (1 - a.tax_rate)
        acc = out["years"][0]["accretion"]
        if abs(ey - after_tax) > 1e-9:
            assert (acc > 0) == (ey > after_tax)
        assert acc == pytest.approx((400 + 100 - tx["equity_value"] * after_tax) / 400 - 1)


def test_all_cash_on_hand_uses_forgone_yield():
    a = _plain(0.0, cash_available=10_000, cash_yield=0.03)
    out = run_merger(a)
    assert out["transaction"]["new_debt"] == pytest.approx(0)
    assert out["years"][0]["forgone_interest"] == pytest.approx(1250 * 0.03)


def test_ownership_contribution_and_checks():
    out = run_merger(hand_deal())
    assert out["ownership"]["acquirer"] == pytest.approx(100 / 110)
    assert out["contribution"]["revenue"]["acquirer_pct"] == pytest.approx(0.8)
    assert out["checks"]["sources_equal_uses"] and out["checks"]["ownership_sums"] and out["checks"]["cash_within_available"]
    pf = out["pro_forma"]
    assert pf["debt"] == pytest.approx(300 + 150 + 625)
    assert pf["cash"] == pytest.approx(400 - 262.5 + 50)
    assert pf["ebitda"] == pytest.approx(1000)


def test_multi_year_amortization_stops():
    a = hand_deal(financing_fee_years=2, synergy_phase=[0.5, 1, 1], integration_costs=[40, 20, 0])
    a.acquirer.net_income = [400, 420, 440]
    a.target.net_income = [100, 110, 120]
    ys = run_merger(a)["years"]
    assert [y["fee_amortization"] for y in ys] == pytest.approx([62.5, 62.5, 0])
    assert [y["synergies"] for y in ys] == pytest.approx([50, 100, 100])


def test_sensitivity_centre_matches_base_case():
    a = hand_deal()
    base = run_merger(a)["years"][0]["accretion"]
    s = sensitivity(a, [0.15, 0.25, 0.35], [0.0, 0.4, 1.0], "premium", "pct_stock")
    assert s["values"][1][1] == pytest.approx(base)
    # higher premium is always worse for the acquirer
    for j in range(3):
        col = [s["values"][i][j] for i in range(3)]
        assert col == sorted(col, reverse=True)


@pytest.mark.parametrize("kw,msg", [
    (dict(pct_stock=1.2), "stock share"),
    (dict(premium=-1.0), "premium"),
    (dict(tax_rate=1.0), "tax rate"),
    (dict(synergy_phase=[1, 1]), "synergy phase-in"),
    (dict(intangibles_life=0), "Amortization"),
])
def test_invalid_assumptions_rejected(kw, msg):
    with pytest.raises(ValueError, match=msg):
        run_merger(hand_deal(**kw))


def test_same_company_rejected():
    a = hand_deal()
    a.target.ticker = "ACQ"
    with pytest.raises(ValueError, match="different companies"):
        run_merger(a)


def test_api_defaults_and_run(client):
    r = client.get("/api/merger/defaults", params={"acquirer": "HVLN", "target": "SLVN"})
    assert r.status_code == 200
    d = r.json()
    a = d["assumptions"]
    assert a["acquirer"]["ticker"] == "HVLN" and a["target"]["ticker"] == "SLVN"
    assert d["is_demo"] is True
    assert len(a["acquirer"]["net_income"]) == 3
    out = client.post("/api/merger", json={"assumptions": a})
    assert out.status_code == 200
    o = out.json()
    assert o["checks"]["sources_equal_uses"]
    assert len(o["sensitivity_mix"]["values"]) == len(o["sensitivity_mix"]["rows"])
    # changing the mix changes the answer: the endpoint recalculates rather than returning stored figures
    a2 = {**a, "pct_stock": 1.0}
    o2 = client.post("/api/merger", json={"assumptions": a2}).json()
    assert o2["years"][0]["accretion"] != o["years"][0]["accretion"]
    bad = client.post("/api/merger", json={"assumptions": {**a, "pct_stock": 2}})
    assert bad.status_code == 422


def test_api_default_target_is_a_peer(client):
    d = client.get("/api/merger/defaults", params={"acquirer": "NVTK"}).json()
    assert d["assumptions"]["target"]["ticker"] != "NVTK"


def test_warnings_for_oversized_and_loss_making_deals():
    a = hand_deal(pct_stock=0.0, cash_available=0, debt_rate=0.5, premium=5.0)
    w = run_merger(a)["checks"]["warnings"]
    assert any("market value" in x for x in w)
    assert any("negative" in x for x in w)
    assert run_merger(hand_deal())["checks"]["warnings"] == []


def test_fractional_amortization_life_charges_the_remainder_in_the_last_year():
    """Intangibles of 0.4 x (1,250 - 750) = 200 over 2.5 years: 80, 80, 40. The old code charged 80 three times."""
    acq = Party("ACQ", "Acquirer", price=50, shares=100, net_income=[400] * 4, revenue=4000, ebitda=700, cash=400, debt=300, book_equity=2000)
    tgt = Party("TGT", "Target", price=20, shares=50, net_income=[100] * 4, revenue=1000, ebitda=200, cash=50, debt=150, book_equity=750)
    d = hand_deal(acquirer=acq, target=tgt, synergy_phase=[1.0] * 4, integration_costs=[40, 0, 0, 0],
                  intangibles_life=2.5, financing_fee_years=2.5)
    rows = run_merger(d)["years"]
    assert [r["intangible_amortization"] for r in rows] == pytest.approx([80, 80, 40, 0])
    assert sum(r["fee_amortization"] for r in rows) == pytest.approx(125)          # all of the financing fees, no more
