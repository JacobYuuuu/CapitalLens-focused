"""Thesis builder: validation, weighted targets, revisions, imports and export."""
import pytest
from fastapi.testclient import TestClient

from app import theses
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:      # runs startup, which seeds the example thesis
        yield c


def test_weighted_target_rules():
    sc = [{"name": "Bull", "target": 150.0, "probability": 0.25}, {"name": "Base", "target": 120.0, "probability": 0.5},
          {"name": "Bear", "target": 80.0, "probability": 0.25}]
    assert theses.weighted_target(sc)["value"] == pytest.approx(0.25 * 150 + 0.5 * 120 + 0.25 * 80)
    sc[2]["probability"] = 0.2
    w = theses.weighted_target(sc)
    assert w["value"] is None and "95%" in w["issue"]
    sc[2]["probability"], sc[0]["target"] = 0.25, None
    assert "Bull" in theses.weighted_target(sc)["issue"]


def test_normalize_rejects_bad_input():
    with pytest.raises(ValueError, match="Rating"):
        theses.normalize({"rating": "strong buy"})
    with pytest.raises(ValueError, match="horizon"):
        theses.normalize({"horizon_months": 0})
    with pytest.raises(ValueError, match="negative"):
        theses.normalize({"scenarios": [{"name": "Bear", "target": -1, "probability": 1}]})
    c = theses.normalize({"sections": {"thesis": "x", "unknown": "dropped"}})
    assert c["sections"]["thesis"] == "x" and "unknown" not in c["sections"]


def test_example_thesis_is_seeded(client):
    lst = client.get("/api/theses").json()
    ex = next(t for t in lst if t["ticker"] == "NVTK" and "example" in t["title"])
    d = client.get(f"/api/theses/{ex['id']}").json()
    dcf_snap = d["content"]["imports"]["dcf"]
    assert dcf_snap["value_per_share"] == pytest.approx(138.62, abs=0.01)   # the DCF page's default value
    assert d["weighted"]["value"] is not None and d["history"][0]["version"] == 1


def test_create_save_revisions_and_export(client):
    r = client.post("/api/theses", json={"ticker": "hlxs", "title": "Helix thesis"})
    assert r.status_code == 201
    d = r.json()
    tid = d["id"]
    assert d["ticker"] == "HLXS" and d["version"] == 1
    content = d["content"]
    content["rating"] = "buy"
    content["sections"]["thesis"] = "Margin expansion is underappreciated."
    for s, t in zip(content["scenarios"], (200, 150, 90)):
        s["target"] = t
    r = client.put(f"/api/theses/{tid}", json={"title": "Helix thesis", "content": content, "note": "First pass"})
    assert r.status_code == 200 and r.json()["changed"] and r.json()["version"] == 2
    w = r.json()["weighted"]["value"]
    assert w == pytest.approx(0.25 * 200 + 0.5 * 150 + 0.25 * 90)
    # Saving identical content adds no revision.
    r = client.put(f"/api/theses/{tid}", json={"title": "Helix thesis", "content": content, "note": "noop"})
    assert not r.json()["changed"] and r.json()["version"] == 2
    hist = r.json()["history"]
    assert [h["version"] for h in hist] == [2, 1] and hist[0]["note"] == "First pass" and hist[0]["rating"] == "buy"
    v1 = client.get(f"/api/theses/{tid}/revisions/1").json()
    assert v1["content"]["rating"] == "none"
    md = client.get(f"/api/theses/{tid}/export.md")
    assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
    assert "Margin expansion is underappreciated." in md.text and "v2" in md.text and "fictional" in md.text
    bad = client.put(f"/api/theses/{tid}", json={"title": "x", "content": {**content, "rating": "moon"}})
    assert bad.status_code == 422
    assert client.delete(f"/api/theses/{tid}").status_code == 204
    assert client.get(f"/api/theses/{tid}").status_code == 404


def test_imports_use_the_edited_model(client):
    base = client.post("/api/thesis-tools/import", json={"ticker": "NVTK", "kind": "dcf"}).json()
    defaults = client.get("/api/dcf/NVTK/defaults").json()
    model = {**defaults["assumptions"], "wacc": defaults["wacc"]["wacc"] + 0.01}
    edited = client.post("/api/thesis-tools/import", json={"ticker": "NVTK", "kind": "dcf", "model": model}).json()
    assert edited["origin"].startswith("model as last shown") and edited["value_per_share"] < base["value_per_share"]
    comps = client.post("/api/thesis-tools/import", json={"ticker": "NVTK", "kind": "comps", "peers": ["ACLD", "QNTV"]}).json()
    assert comps["peers"] == ["ACLD", "QNTV"] and comps["blended_implied_price"] > 0
    summ = client.get("/api/thesis-tools/summary/NVTK").json()
    assert "Revenue" in summ["text"] and "demonstration data" in summ["text"]
