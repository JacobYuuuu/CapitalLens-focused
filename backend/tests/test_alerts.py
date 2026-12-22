import pytest
from fastapi.testclient import TestClient

from app import alerts
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean(client):
    for a in client.get("/api/alerts").json()["alerts"]:
        client.delete(f"/api/alerts/{a['id']}")
    yield


def test_evaluate_hand_examples():
    snap = {"price": 100.0, "change_pct": -0.031, "upside": 0.25, "pe": 18.0}
    assert alerts.evaluate("price_above", 100.0, snap) == (100.0, True)   # at the level counts
    assert alerts.evaluate("price_below", 99.99, snap) == (100.0, False)
    assert alerts.evaluate("move_abs", 0.03, snap) == (-0.031, True)      # a fall counts: |-3.1%| >= 3%
    assert alerts.evaluate("move_abs", 0.04, snap)[1] is False
    assert alerts.evaluate("upside_above", 0.20, snap)[1] is True
    assert alerts.evaluate("upside_below", -0.10, snap)[1] is False
    assert alerts.evaluate("pe_below", 20, snap)[1] is True
    # Negative EPS: P/E is not meaningful, so the alert is unavailable, never met.
    assert alerts.evaluate("pe_below", 20, {**snap, "pe": -12.0}) == (None, None)
    assert alerts.evaluate("upside_above", 0.2, {**snap, "upside": None}) == (None, None)


def test_distance():
    assert alerts.distance("price_above", 110, 100) == pytest.approx(0.10)  # needs +10%
    assert alerts.distance("price_below", 90, 100) == pytest.approx(0.10)   # needs -10%
    assert alerts.distance("upside_above", 0.20, 0.05) == pytest.approx(0.15)  # 15 points of upside to go
    assert alerts.distance("move_abs", 0.03, -0.01) == pytest.approx(0.02)
    assert alerts.distance("upside_above", 0.10, 0.0) == pytest.approx(0.10)   # zero upside is a value, not missing
    assert alerts.distance("price_above", 10, 0) is None                        # relative gap from a zero price is undefined


def test_edge_triggered_firing(client):
    price = client.get("/api/quote/NVTK").json()["price"]
    above = client.post("/api/alerts", json={"ticker": "nvtk", "kind": "price_above", "threshold": round(price * 0.9, 2)}).json()["id"]
    far = client.post("/api/alerts", json={"ticker": "NVTK", "kind": "price_above", "threshold": round(price * 1.5, 2)}).json()["id"]
    j = client.get("/api/alerts").json()
    by = {a["id"]: a for a in j["alerts"]}
    assert by[above]["status"] == "triggered" and by[above]["armed"] is False
    assert by[far]["status"] == "watching" and by[far]["distance"] == pytest.approx(0.5, rel=1e-3)
    assert by[far]["dcf_basis"] is None and by[far]["dcf_value"] is None  # price alerts never compute a DCF
    assert [e["alert_id"] for e in j["events"]] == [above]
    assert "NVTK: Price rises to" in j["events"][0]["message"] and j["events"][0]["is_demo"] is True
    # Still above the level on the next check: no second event.
    assert len(client.get("/api/alerts").json()["events"]) == 1
    # Moving the level re-arms; pausing stops evaluation of state; resuming re-arms.
    assert client.patch(f"/api/alerts/{above}", json={"threshold": round(price * 2, 2)}).status_code == 200
    assert {a["id"]: a for a in client.get("/api/alerts").json()["alerts"]}[above]["status"] == "watching"
    client.patch(f"/api/alerts/{above}", json={"threshold": round(price * 0.5, 2)})
    j = client.get("/api/alerts").json()
    assert len(j["events"]) == 2
    client.patch(f"/api/alerts/{far}", json={"active": False})
    assert {a["id"]: a for a in client.get("/api/alerts").json()["alerts"]}[far]["status"] == "paused"


def test_valuation_alert_uses_saved_model(client):
    d = client.get("/api/dcf/NVTK/defaults").json()
    content = {"assumptions": {**d["assumptions"], "revenue_growth": [0.4] * 5}, "wacc_inputs": d["wacc_inputs"], "use_calc_wacc": True, "scenarios": d["scenarios"]}
    m = client.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "Bull", "content": content}).json()
    try:
        vps = m["headline"]["value_per_share"]
        price = client.get("/api/quote/NVTK").json()["price"]
        aid = client.post("/api/alerts", json={"ticker": "NVTK", "kind": "upside_above", "threshold": 0.0, "model_id": m["id"]}).json()["id"]
        a = {x["id"]: x for x in client.get("/api/alerts").json()["alerts"]}[aid]
        assert a["dcf_value"] == pytest.approx(vps) and a["value"] == pytest.approx(vps / price - 1)
        assert a["status"] == ("triggered" if vps >= price else "watching")
        # Default model (no saved model): the screener's DCF upside.
        aid2 = client.post("/api/alerts", json={"ticker": "NVTK", "kind": "upside_below", "threshold": -0.2}).json()["id"]
        a2 = {x["id"]: x for x in client.get("/api/alerts").json()["alerts"]}[aid2]
        assert a2["dcf_basis"] == "default DCF model" and a2["value"] == pytest.approx(-0.3384, abs=1e-3) and a2["status"] == "triggered"
        # Deleting the saved model makes its alert unavailable rather than firing on a zero.
        client.delete(f"/api/models/{m['id']}")
        a = {x["id"]: x for x in client.get("/api/alerts").json()["alerts"]}[aid]
        assert a["status"] == "unavailable" and a["value"] is None
    finally:
        client.delete(f"/api/models/{m['id']}")


def test_validation(client):
    bad = [
        {"ticker": "NVTK", "kind": "price_above", "threshold": -5},
        {"ticker": "NVTK", "kind": "move_abs", "threshold": 3},       # 300%: entered as a whole number by mistake
        {"ticker": "NVTK", "kind": "nope", "threshold": 1},
        {"ticker": "NVTK", "kind": "price_above", "threshold": 10, "model_id": 1},  # model only for upside alerts
    ]
    for b in bad:
        assert client.post("/api/alerts", json=b).status_code == 422, b
    assert client.post("/api/alerts", json={"ticker": "ZZZZ", "kind": "price_above", "threshold": 10}).status_code == 404
    assert client.delete("/api/alerts/999999").status_code == 404
