"""Optional accounts, guest workspaces and the public demo: hashing, sessions, isolation, reset, deletion."""
import base64
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from app.db import (PortfolioRecord, SavedModel, SessionLocal, SessionRecord, ThesisRecord, UserRecord,
                    WatchlistRecord)
from app.main import app
from tests.test_fpa import tiny
from tests.test_saved_models import dcf_content


@pytest.fixture
def accounts(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    monkeypatch.setattr(get_settings(), "public_demo", False)
    auth.LOGIN_FAILURES.reset()
    auth.GUEST_CREATION.reset()
    yield
    auth.LOGIN_FAILURES.reset()
    auth.GUEST_CREATION.reset()


@pytest.fixture
def public_demo(monkeypatch):
    monkeypatch.setattr(get_settings(), "public_demo", True)
    monkeypatch.setattr(get_settings(), "auth_enabled", False)
    auth.GUEST_CREATION.reset()
    yield


def browser():
    """A separate cookie jar: one visitor."""
    return TestClient(app)


def _cleanup(*emails):
    with SessionLocal() as s:
        for e in emails:
            u = s.query(UserRecord).filter_by(email=e).first()
            if u:
                auth.delete_user(s, u.id)


# ----------------------------------------------------------------------------------------------- units
def test_password_hashing():
    h = auth.hash_password("correct horse battery")
    assert h.startswith("scrypt$") and "correct" not in h
    assert auth.verify_password("correct horse battery", h)
    assert not auth.verify_password("correct horse batterz", h)
    assert auth.hash_password("correct horse battery") != h  # random salt
    assert not auth.verify_password("x", None) and not auth.verify_password("x", "plain")


def test_credentials_validation():
    assert auth.validate_credentials("  Ana@Example.COM ", "0123456789") == "ana@example.com"
    for email, pw in [("not-an-email", "0123456789"), ("a@b", "0123456789"), ("a@b.co", "short")]:
        with pytest.raises(ValueError):
            auth.validate_credentials(email, pw)


def test_rate_limiter_window():
    rl = auth.RateLimiter(2, 60)
    assert rl.hit("k") and rl.hit("k") and not rl.hit("k")
    assert rl.hit("other")


# ------------------------------------------------------------------------------------------ off by default
def test_sessions_off_by_default_keep_shared_workspace():
    with TestClient(app) as c:
        info = c.get("/api/session").json()
        assert info == {**info, "sessions": False, "accounts": False, "user": None}
        assert c.get("/api/portfolios").status_code == 200
        assert "cl_session" not in c.cookies
        assert c.post("/api/auth/login", json={"email": "a@b.co", "password": "0123456789"}).status_code == 404
        m = c.get("/api/meta").json()
        assert m["sessions_enabled"] is False and m["accounts_enabled"] is False


# --------------------------------------------------------------------------------------------- sessions on
def test_personal_endpoints_require_a_session(accounts):
    with browser() as c:
        for path in ["/api/portfolios", "/api/theses", "/api/models", "/api/alerts", "/api/watchlists", "/api/fpa/datasets"]:
            r = c.get(path)
            assert r.status_code == 401 and r.json()["detail"] == "session_required", path
        assert c.get("/api/market/indices").status_code == 200  # market data needs no session


def test_guest_workspace_is_seeded_and_private(accounts):
    with browser() as a, browser() as b:
        ia, ib = a.get("/api/session").json(), b.get("/api/session").json()
        assert ia["user"]["guest"] and ib["user"]["guest"] and ia["user"]["id"] != ib["user"]["id"]
        cookie = a.cookies.get("cl_session")
        assert cookie and len(cookie) >= 40
        with SessionLocal() as s:  # only the hash of the token is stored
            assert s.get(SessionRecord, cookie) is None
            assert s.get(SessionRecord, auth._hash_token(cookie)) is not None
        assert a.get("/api/session").json()["user"]["id"] == ia["user"]["id"]  # same visitor, same workspace

        # every guest starts with the examples
        pa = a.get("/api/portfolios").json()
        assert [p["name"] for p in pa] == ["Example Growth & Income (demo)"]
        assert len(a.get("/api/theses").json()) == 1

        # what one visitor makes, the other can neither list nor open, change or delete
        pid = pa[0]["id"]
        assert pid not in [p["id"] for p in b.get("/api/portfolios").json()]
        body = {"name": "x", "holdings": pa[0]["holdings"]}
        assert b.put(f"/api/portfolios/{pid}", json=body).status_code == 404
        assert b.delete(f"/api/portfolios/{pid}").status_code == 404
        assert b.post("/api/reports", json={"ticker": "NVTK", "portfolio_id": pid, "format": "xlsx"}).status_code == 404

        tid = a.get("/api/theses").json()[0]["id"]
        assert b.get(f"/api/theses/{tid}").status_code == 404
        assert b.get(f"/api/theses/{tid}/revisions/1").status_code == 404
        assert b.delete(f"/api/theses/{tid}").status_code == 404

        m = a.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "Mine", "content": dcf_content(a)}).json()
        assert b.get(f"/api/models/{m['id']}").status_code == 404
        assert [x["id"] for x in b.get("/api/models").json()] == []
        # a saved model of another visitor cannot back an alert
        r = b.post("/api/alerts", json={"ticker": "NVTK", "kind": "upside_above", "threshold": 0.1, "model_id": m["id"]})
        assert r.status_code == 422

        al = a.post("/api/alerts", json={"ticker": "NVTK", "kind": "price_above", "threshold": 9999}).json()
        assert b.patch(f"/api/alerts/{al['id']}", json={"active": False}).status_code == 404
        assert b.delete(f"/api/alerts/{al['id']}").status_code == 404

        w = a.post("/api/watchlists", json={"name": "Private", "tickers": ["NVTK"]}).json()
        assert b.put(f"/api/watchlists/{w['id']}", json={"name": "Stolen"}).status_code == 404
        assert b.delete(f"/api/watchlists/{w['id']}").status_code == 404

        csv = tiny().to_csv(index=False).encode()
        ds = a.post("/api/fpa/datasets", json={"name": "Mine", "filename": "t.csv",
                                               "content_b64": base64.b64encode(csv).decode()}).json()["id"]
        assert b.get(f"/api/fpa/{ds}/overview").status_code == 404
        assert b.delete(f"/api/fpa/datasets/{ds}").status_code == 404
        assert ds not in [d["id"] for d in b.get("/api/fpa/datasets").json()]
        assert a.get(f"/api/fpa/{ds}/overview").status_code == 200
        assert b.get("/api/fpa/demo/overview").status_code == 200  # the built-in fictional dataset is shared


def test_signup_keeps_guest_work_then_login_logout(accounts):
    email = "signup-test@example.com"
    _cleanup(email)
    with browser() as a:
        guest = a.get("/api/session").json()["user"]
        a.post("/api/watchlists", json={"name": "Kept", "tickers": ["HLXS"]})
        old = a.cookies.get("cl_session")
        r = a.post("/api/auth/signup", json={"email": email.upper(), "password": "a long password"})
        assert r.status_code == 200, r.text
        u = r.json()["user"]
        assert u["id"] == guest["id"] and u["email"] == email and u["guest"] is False
        assert a.cookies.get("cl_session") != old  # the token rotates when the session gains an account
        assert "Kept" in [w["name"] for w in a.get("/api/watchlists").json()]
        assert a.post("/api/auth/signup", json={"email": email, "password": "a long password"}).status_code == 409
        assert a.post("/api/auth/logout").status_code == 200
        assert a.get("/api/watchlists").status_code == 401

    with browser() as other:  # sign in from another browser: same workspace
        bad = other.post("/api/auth/login", json={"email": email, "password": "wrong password!"})
        assert bad.status_code == 401
        ok = other.post("/api/auth/login", json={"email": email, "password": "a long password"})
        assert ok.status_code == 200 and ok.json()["user"]["id"] == guest["id"]
        assert "Kept" in [w["name"] for w in other.get("/api/watchlists").json()]
    _cleanup(email)


def test_password_change_and_account_deletion(accounts):
    email = "delete-test@example.com"
    _cleanup(email)
    with browser() as a, browser() as second:
        a.get("/api/session")
        uid = a.post("/api/auth/signup", json={"email": email, "password": "first password"}).json()["user"]["id"]
        second.post("/api/auth/login", json={"email": email, "password": "first password"})
        assert second.get("/api/portfolios").status_code == 200
        assert a.post("/api/auth/password", json={"current_password": "nope nope nope", "new_password": "second password"}).status_code == 401
        assert a.post("/api/auth/password", json={"current_password": "first password", "new_password": "short"}).status_code == 422
        assert a.post("/api/auth/password", json={"current_password": "first password", "new_password": "second password"}).status_code == 200
        assert second.get("/api/portfolios").status_code == 401  # other sessions are signed out
        assert a.get("/api/portfolios").status_code == 200       # this one continues
        a.post("/api/models", json={"kind": "dcf", "ticker": "NVTK", "name": "Gone", "content": dcf_content(a)})

        assert a.post("/api/auth/delete-account", json={"password": "first password"}).status_code == 401
        assert a.post("/api/auth/delete-account", json={"password": "second password"}).status_code == 200
        with SessionLocal() as s:
            assert s.get(UserRecord, uid) is None
            for model in (PortfolioRecord, ThesisRecord, SavedModel, WatchlistRecord, SessionRecord):
                col = model.user_id if model is SessionRecord else model.owner_id
                assert s.query(model).filter(col == uid).count() == 0, model.__name__
        assert a.get("/api/portfolios").status_code == 401


def test_login_rate_limit(accounts):
    with browser() as c:
        codes = [c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong password"}).status_code
                 for _ in range(11)]
        assert codes[:10] == [401] * 10 and codes[10] == 429


def test_guest_creation_rate_limit(accounts, monkeypatch):
    monkeypatch.setattr(auth, "GUEST_CREATION", auth.RateLimiter(2, 3600))
    with browser() as a, browser() as b, browser() as c:
        assert a.get("/api/session").status_code == 200
        assert b.get("/api/session").status_code == 200
        assert c.get("/api/session").status_code == 429


# -------------------------------------------------------------------------------------------- public demo
def test_public_demo_guest_only_reset_and_demo_data(public_demo, monkeypatch):
    from app.data import service
    monkeypatch.setattr(get_settings(), "live_data_enabled", True)
    monkeypatch.setattr(get_settings(), "tiingo_api_key", "x")
    assert service.live_enabled() is False and service.live_prices() is False  # the owner's keys are never used
    with browser() as c:
        info = c.get("/api/session").json()
        assert info["public_demo"] and info["accounts"] is False and info["user"]["guest"]
        assert c.post("/api/auth/signup", json={"email": "a@example.com", "password": "0123456789"}).status_code == 404
        m = c.get("/api/meta").json()
        assert m["public_demo"] and m["live_data_enabled"] is False and m["llm_configured"] is False
        pid = c.get("/api/portfolios").json()[0]["id"]
        c.delete(f"/api/portfolios/{pid}")
        c.post("/api/watchlists", json={"name": "Temp", "tickers": ["NVTK"]})
        assert c.get("/api/portfolios").json() == []
        r = c.post("/api/session/reset")
        assert r.status_code == 200
        assert [p["name"] for p in c.get("/api/portfolios").json()] == ["Example Growth & Income (demo)"]
        assert c.get("/api/watchlists").json() == []


def test_inactive_guests_are_purged(public_demo):
    with browser() as c:
        uid = c.get("/api/session").json()["user"]["id"]
        with SessionLocal() as s:
            u = s.get(UserRecord, uid)
            u.last_seen_at = dt.datetime.now(dt.UTC) - dt.timedelta(days=get_settings().guest_ttl_days + 1)
            s.commit()
            assert auth.purge_guests(s) >= 1
            assert s.get(UserRecord, uid) is None
            assert s.query(PortfolioRecord).filter(PortfolioRecord.owner_id == uid).count() == 0
        assert c.get("/api/portfolios").status_code == 401  # the stale cookie no longer resolves


def test_public_demo_scales_monte_carlo_to_fit(public_demo):
    from fastapi import HTTPException

    from app.main import _public_demo_paths
    hold = [{"ticker": "NVTK", "shares": 10, "purchase_price": 100, "purchase_date": "2024-01-02"}]
    with browser() as c:
        big = c.post("/api/montecarlo", json={"holdings": hold, "n_sims": 50_000, "horizon_days": 2520})
        assert big.status_code == 200, big.text
        assert big.json()["inputs"]["n_sims"] == 12_000 and "12,000 paths instead of the 50,000" in big.json()["notice"]
        ok = c.post("/api/montecarlo", json={"holdings": hold, "n_sims": 10_000, "horizon_days": 252}).json()
        assert ok["inputs"]["n_sims"] == 10_000 and ok["notice"] is None
    assert _public_demo_paths(10_000, 1260, 9) == 2_600          # 5-year horizon, 9 holdings
    with pytest.raises(HTTPException):
        _public_demo_paths(10_000, 2520, 13)                      # would need fewer than 1,000 paths


def test_monte_carlo_is_not_reduced_outside_the_public_demo():
    hold = [{"ticker": "NVTK", "shares": 10, "purchase_price": 100, "purchase_date": "2024-01-02"}]
    with TestClient(app) as c:
        r = c.post("/api/montecarlo", json={"holdings": hold, "n_sims": 20_000, "horizon_days": 1260}).json()
        assert r["inputs"]["n_sims"] == 20_000 and r["notice"] is None
