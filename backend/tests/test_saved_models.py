"""Saved valuation models: headline results recomputed on save, versions, diffs, restore and validation."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.saved_models import diff


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def dcf_content(client, ticker="NVTK"):
    d = client.get(f"/api/dcf/{ticker}/defaults").json()
    return {"assumptions": d["assumptions"], "wacc_inputs": d["wacc_inputs"], "use_calc_wacc": True, "scenarios": d["scenarios"]}


def test_diff_lists_changed_paths():
    old = {"a": {"g": [0.1, 0.2]}, "b": 1, "c": "x"}
    new = {"a": {"g": [0.1, 0.25]}, "b": 1.0, "c": "y", "d": True}
    assert diff(old, new) == [
        {"path": "a.g[1]", "old": 0.2, "new": 0.25}, {"path": "c", "old": "x", "new": "y"}, {"path": "d", "old": None, "new": True},
    ]
    assert diff(None, new) == []


def test_dcf_save_version_restore_and_delete(client):
    content = dcf_content(client)
    r = client.post("/api/models", json={"kind": "dcf", "ticker": "nvtk", "name": "Base case", "content": content})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["ticker"] == "NVTK" and m["version"] == 1
    # The headline is recomputed on the server and matches the DCF endpoint for the same inputs.
    wacc = client.post("/api/wacc", json=content["wacc_inputs"]).json()["wacc"]
    direct = client.post("/api/dcf", json={**content["assumptions"], "wacc": round(wacc, 6)}).json()["result"]["value_per_share"]
    assert m["headline"]["value_per_share"] == pytest.approx(direct)
    assert m["headline"]["value_per_share"] == pytest.approx(138.62, abs=0.01)

    same = client.put(f"/api/models/{m['id']}", json={"content": content, "note": "no change"}).json()
    assert same["unchanged"] is True and same["version"] == 1

    bumped = {**content, "assumptions": {**content["assumptions"], "revenue_growth": [0.2] + content["assumptions"]["revenue_growth"][1:]}}
    v2 = client.put(f"/api/models/{m['id']}", json={"content": bumped, "note": "faster year 1"}).json()
    assert v2["version"] == 2 and v2["unchanged"] is False
    assert v2["revisions"][0]["changes"] == [{"path": "assumptions.revenue_growth[0]", "old": content["assumptions"]["revenue_growth"][0], "new": 0.2}]
    assert v2["headline"]["value_per_share"] > m["headline"]["value_per_share"]

    old = client.get(f"/api/models/{m['id']}/versions/1").json()
    assert old["content"] == content
    v3 = client.post(f"/api/models/{m['id']}/restore/1").json()
    assert v3["version"] == 3 and v3["content"] == content and v3["revisions"][0]["note"] == "Restored version 1"
    assert [x["id"] for x in client.get("/api/models", params={"kind": "dcf", "ticker": "NVTK"}).json()].count(m["id"]) == 1

    assert client.delete(f"/api/models/{m['id']}").status_code == 204
    assert client.get(f"/api/models/{m['id']}").status_code == 404


def test_lbo_merger_and_model3_headlines(client):
    lbo = client.get("/api/lbo/NVTK/defaults").json()
    r = client.post("/api/models", json={"kind": "lbo", "ticker": "NVTK", "name": "LBO", "content": {"assumptions": lbo["assumptions"], "target_irr": 0.2}}).json()
    run = client.post("/api/lbo", json={"ticker": "NVTK", "assumptions": lbo["assumptions"], "target_irr": 0.2}).json()
    assert r["headline"]["irr"] == pytest.approx(run["exit"]["irr"])
    ma = client.get("/api/merger/defaults", params={"acquirer": "HVLN", "target": "SLVN"}).json()
    r2 = client.post("/api/models", json={"kind": "merger", "ticker": "HVLN", "name": "HVLN/SLVN", "content": {"assumptions": ma["assumptions"]}}).json()
    assert r2["headline"]["target"] == "SLVN" and r2["headline"]["accretion_y1"] > 0
    m3 = client.get("/api/model3/NVTK/defaults").json()
    r3 = client.post("/api/models", json={"kind": "model3", "ticker": "NVTK", "name": "3S", "content": {"assumptions": m3["assumptions"], "wacc": m3["wacc"]}}).json()
    assert r3["headline"]["balanced"] is True and r3["headline"]["value_per_share"] > 0
    for x in (r, r2, r3):
        client.delete(f"/api/models/{x['id']}")


def test_invalid_models_are_rejected(client):
    assert client.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "x", "content": {"assumptions": {}}}).status_code == 422
    content = dcf_content(client)
    bad = {**content, "use_calc_wacc": False, "assumptions": {**content["assumptions"], "wacc": 0.02, "terminal_growth": 0.03}}
    assert client.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "x", "content": bad}).status_code == 422
    assert client.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "  ", "content": content}).status_code == 422
    assert client.post("/api/models", json={"kind": "swap", "ticker": "NVTK", "name": "x", "content": content}).status_code == 422
