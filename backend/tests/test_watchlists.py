import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _reset(client):
    lists = client.get("/api/watchlists").json()
    for w in lists[1:]:
        client.delete(f"/api/watchlists/{w['id']}")
    return client.get("/api/watchlists").json()


def test_seed_creates_main_once(client):
    from app.db import SessionLocal, WatchlistRecord
    with SessionLocal() as s:  # the test database persists between runs: start from no lists
        s.query(WatchlistRecord).delete()
        s.commit()
    assert client.get("/api/watchlists").json() == []  # no seed: nothing is created
    lists = client.get("/api/watchlists", params={"seed": "nvtk,HLXS,nvtk"}).json()
    assert [(w["name"], w["tickers"]) for w in lists] == [("Main", ["NVTK", "HLXS"])]
    again = client.get("/api/watchlists", params={"seed": "ACLD"}).json()
    assert [w["id"] for w in again] == [w["id"] for w in lists]  # seed ignored once lists exist


def test_crud_and_validation(client):
    _reset(client)
    w = client.post("/api/watchlists", json={"name": "  Semis   to watch ", "tickers": ["hlxs", "NVTK", "HLXS"]}).json()
    assert w["name"] == "Semis to watch" and w["tickers"] == ["HLXS", "NVTK"]
    w = client.put(f"/api/watchlists/{w['id']}", json={"tickers": ["NVTK", "BRK.B"]}).json()
    assert w["tickers"] == ["NVTK", "BRK.B"]
    assert client.put(f"/api/watchlists/{w['id']}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.put(f"/api/watchlists/{w['id']}", json={"tickers": ["not a ticker"]}).status_code == 422
    assert client.post("/api/watchlists", json={"name": "   "}).status_code == 422
    assert client.put("/api/watchlists/999999", json={"name": "x"}).status_code == 404
    assert client.delete(f"/api/watchlists/{w['id']}").status_code == 204
    # The last list cannot be deleted.
    only = client.get("/api/watchlists").json()
    assert len(only) == 1 and client.delete(f"/api/watchlists/{only[0]['id']}").status_code == 422
