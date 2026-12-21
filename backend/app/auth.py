"""Optional accounts, guest workspaces and the public demo.

Off by default (``AUTH_ENABLED`` and ``PUBLIC_DEMO`` unset): a single-user local app where every saved item has
owner ``None`` and there is no sign-in. With either flag on, every browser gets a *session*:

* ``GET /api/session`` creates a private guest workspace on first visit (seeded with the example portfolio and
  thesis). Other personal endpoints answer 401 ``session_required`` until a session exists; the frontend then
  calls ``/api/session`` once and retries, so concurrent first requests cannot create several guests.
* With ``AUTH_ENABLED`` a guest can create an account (email + password), which keeps the guest's data, and can
  sign in from another browser, change the password, or delete the account and everything it owns.
* ``PUBLIC_DEMO`` is for a public deployment: guests only, demonstration data forced (see ``service.live_enabled``),
  a reset button, and guests unseen for ``GUEST_TTL_DAYS`` deleted with their data.

Security: passwords are hashed with scrypt (random 16-byte salt) and compared in constant time. Session tokens are
32 random bytes; only their SHA-256 hash is stored. The cookie is HttpOnly and SameSite=Lax (Secure when
``SESSION_COOKIE_SECURE``). Sign-in and guest creation are rate-limited in memory per client.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete as sa_delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import (AlertEvent, AlertRecord, FpaDataset, PortfolioRecord, SavedModel, SavedModelRevision, SessionLocal,
                 SessionRecord, ThesisRecord, ThesisRevision, UserRecord, WatchlistRecord, get_session)

COOKIE = "cl_session"
SESSION_REQUIRED = "session_required"
MIN_PASSWORD, MAX_PASSWORD = 10, 200
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}


def sessions_enabled() -> bool:
    s = get_settings()
    return bool(s.auth_enabled or s.public_demo)


def accounts_enabled() -> bool:
    s = get_settings()
    return bool(s.auth_enabled and not s.public_demo)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _aware(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)  # SQLite returns naive datetimes


# ------------------------------------------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_b64, h_b64 = stored.split("$")
    h = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), **_SCRYPT)
    return hmac.compare_digest(h, base64.b64decode(h_b64))


def validate_credentials(email: str, password: str) -> str:
    e = email.strip().lower()
    if not _EMAIL.match(e) or len(e) > 254:
        raise ValueError("Enter a valid email address.")
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"Use a password of {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    return e


# ------------------------------------------------------------------------------------------------ rate limits
class RateLimiter:
    """At most ``limit`` events per ``window`` seconds per key (in memory: per process, reset on restart)."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self.events: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def hit(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.events[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self.lock:
            self.events.clear()


LOGIN_FAILURES = RateLimiter(10, 15 * 60)   # failed sign-ins per email and per client
GUEST_CREATION = RateLimiter(30, 60 * 60)   # new guest workspaces per client


def client_key(request: Request) -> str:
    # Behind the Next.js proxy every request comes from the proxy, so prefer the first forwarded address.
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


# ------------------------------------------------------------------------------------------------- sessions
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def resolve(s: Session, token: str | None) -> UserRecord | None:
    if not token:
        return None
    rec = s.get(SessionRecord, _hash_token(token))
    if rec is None or _aware(rec.expires_at) < _now():
        return None
    user = s.get(UserRecord, rec.user_id)
    if user is not None and (_now() - _aware(user.last_seen_at)).total_seconds() > 3600:
        user.last_seen_at = _now()  # at most hourly, to keep writes down
        s.commit()
    return user


def start_session(s: Session, request: Request, user: UserRecord) -> None:
    token = secrets.token_urlsafe(32)
    s.add(SessionRecord(token_hash=_hash_token(token), user_id=user.id, expires_at=_now() + dt.timedelta(days=get_settings().session_days)))
    s.commit()
    request.state.new_token = token
    request.state.user_id = user.id


def end_session(s: Session, request: Request) -> None:
    tok = request.cookies.get(COOKIE)
    if tok:
        s.execute(sa_delete(SessionRecord).where(SessionRecord.token_hash == _hash_token(tok)))
        s.commit()
    request.state.clear_cookie = True
    request.state.user_id = None


async def session_middleware(request: Request, call_next):
    """Resolves the session cookie before the endpoint runs and writes any new or cleared cookie afterwards."""
    request.state.user_id = None
    if sessions_enabled() and request.url.path.startswith("/api/"):
        with SessionLocal() as s:
            user = resolve(s, request.cookies.get(COOKIE))
            request.state.user_id = user.id if user else None
    response = await call_next(request)
    token = getattr(request.state, "new_token", None)
    if token:
        cfg = get_settings()
        response.set_cookie(COOKIE, token, max_age=cfg.session_days * 86400, httponly=True, samesite="lax",
                            secure=cfg.session_cookie_secure, path="/")
    elif getattr(request.state, "clear_cookie", False):
        response.delete_cookie(COOKIE, path="/")
    return response


def current_owner(request: Request) -> int | None:
    """Owner id for saved data: None when sessions are off; otherwise the session's user (401 without one)."""
    if not sessions_enabled():
        return None
    uid = getattr(request.state, "user_id", None)
    if uid is None:
        raise HTTPException(401, SESSION_REQUIRED)
    return uid


# --------------------------------------------------------------------------------------------- owned data
def seed_owner(s: Session, owner: int | None) -> None:
    """The example portfolio and thesis, so a new workspace is not empty."""
    from . import analysis, theses
    from .data import demo
    if s.scalars(select(PortfolioRecord).where(PortfolioRecord.owner_id == owner if owner is not None else PortfolioRecord.owner_id.is_(None))).first() is None:
        s.add(PortfolioRecord(owner_id=owner, name="Example Growth & Income (demo)", benchmark=demo.DEMO_BENCHMARK,
                              holdings=analysis.example_holdings()))
        s.commit()
    try:
        theses.seed_example(s, owner)
    except Exception:  # noqa: BLE001 - the example is a convenience; never block on it
        import logging
        logging.getLogger("capitallens").exception("Could not create the example thesis")


def delete_owned(s: Session, owner: int) -> None:
    """Every saved item that belongs to ``owner``."""
    thesis_ids = list(s.scalars(select(ThesisRecord.id).where(ThesisRecord.owner_id == owner)))
    model_ids = list(s.scalars(select(SavedModel.id).where(SavedModel.owner_id == owner)))
    alert_ids = list(s.scalars(select(AlertRecord.id).where(AlertRecord.owner_id == owner)))
    if thesis_ids:
        s.execute(sa_delete(ThesisRevision).where(ThesisRevision.thesis_id.in_(thesis_ids)))
    if model_ids:
        s.execute(sa_delete(SavedModelRevision).where(SavedModelRevision.model_id.in_(model_ids)))
    if alert_ids:
        s.execute(sa_delete(AlertEvent).where(AlertEvent.alert_id.in_(alert_ids)))
    for model in (ThesisRecord, SavedModel, AlertRecord, AlertEvent, PortfolioRecord, WatchlistRecord, FpaDataset):
        s.execute(sa_delete(model).where(model.owner_id == owner))
    s.commit()


def delete_user(s: Session, user_id: int) -> None:
    delete_owned(s, user_id)
    s.execute(sa_delete(SessionRecord).where(SessionRecord.user_id == user_id))
    s.execute(sa_delete(UserRecord).where(UserRecord.id == user_id))
    s.commit()


def purge_guests(s: Session) -> int:
    """Delete guest workspaces not seen for GUEST_TTL_DAYS, and expired sessions."""
    cutoff = _now() - dt.timedelta(days=get_settings().guest_ttl_days)
    old = list(s.scalars(select(UserRecord.id).where(UserRecord.is_guest.is_(True), UserRecord.last_seen_at < cutoff)))
    for uid in old:
        delete_user(s, uid)
    s.execute(sa_delete(SessionRecord).where(SessionRecord.expires_at < _now()))
    s.commit()
    return len(old)


# ---------------------------------------------------------------------------------------------- endpoints
router = APIRouter(prefix="/api")
_created = 0


def _user_out(u: UserRecord | None) -> dict | None:
    if u is None:
        return None
    return {"id": u.id, "email": u.email, "guest": u.is_guest, "created_at": u.created_at.isoformat()}


def session_info(u: UserRecord | None) -> dict:
    cfg = get_settings()
    return {"sessions": sessions_enabled(), "accounts": accounts_enabled(), "public_demo": bool(cfg.public_demo),
            "guest_ttl_days": cfg.guest_ttl_days, "user": _user_out(u)}


@router.get("/session")
def get_session_info(request: Request, s: Session = Depends(get_session)):
    """Current session; creates a private guest workspace on first visit when sessions are on."""
    global _created
    if not sessions_enabled():
        return session_info(None)
    uid = request.state.user_id
    if uid is None:
        if not GUEST_CREATION.hit(client_key(request)):
            raise HTTPException(429, "Too many new workspaces from this address. Try again later.")
        user = UserRecord(is_guest=True)
        s.add(user)
        s.commit()
        seed_owner(s, user.id)
        start_session(s, request, user)
        _created += 1
        if _created % 100 == 0:
            purge_guests(s)
        return session_info(user)
    return session_info(s.get(UserRecord, uid))


class Credentials(BaseModel):
    email: str
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class PasswordConfirm(BaseModel):
    password: str


def _require_accounts() -> None:
    if not accounts_enabled():
        raise HTTPException(404, "Accounts are not enabled on this server.")


@router.post("/auth/signup")
def signup(body: Credentials, request: Request, s: Session = Depends(get_session)):
    """Create an account. A guest's workspace becomes the account's, so nothing made as a guest is lost."""
    _require_accounts()
    try:
        email = validate_credentials(body.email, body.password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if s.scalar(select(UserRecord.id).where(UserRecord.email == email)) is not None:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    uid = request.state.user_id
    user = s.get(UserRecord, uid) if uid is not None else None
    if user is None or not user.is_guest:
        user = UserRecord()
        s.add(user)
        s.flush()
        fresh = True
    else:
        fresh = False
    user.email, user.password_hash, user.is_guest, user.last_seen_at = email, hash_password(body.password), False, _now()
    s.commit()
    if fresh:
        seed_owner(s, user.id)
    end_session(s, request)        # rotate the token on every privilege change
    request.state.clear_cookie = False
    start_session(s, request, user)
    return session_info(user)


@router.post("/auth/login")
def login(body: Credentials, request: Request, s: Session = Depends(get_session)):
    _require_accounts()
    email = body.email.strip().lower()
    if not (LOGIN_FAILURES.hit(f"email:{email}") and LOGIN_FAILURES.hit(f"ip:{client_key(request)}")):
        raise HTTPException(429, "Too many sign-in attempts. Wait 15 minutes and try again.")
    user = s.scalar(select(UserRecord).where(UserRecord.email == email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    # A successful sign-in does not count against the limit.
    for key in (f"email:{email}", f"ip:{client_key(request)}"):
        q = LOGIN_FAILURES.events.get(key)
        if q:
            q.pop()
    end_session(s, request)
    request.state.clear_cookie = False
    user.last_seen_at = _now()
    start_session(s, request, user)
    return session_info(user)


@router.post("/auth/logout")
def logout(request: Request, s: Session = Depends(get_session)):
    if sessions_enabled():
        end_session(s, request)
    return session_info(None)


def _registered(request: Request, s: Session) -> UserRecord:
    _require_accounts()
    uid = request.state.user_id
    user = s.get(UserRecord, uid) if uid is not None else None
    if user is None or user.is_guest:
        raise HTTPException(401, "Sign in first.")
    return user


@router.post("/auth/password")
def change_password(body: PasswordChange, request: Request, s: Session = Depends(get_session)):
    user = _registered(request, s)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(401, "The current password is incorrect.")
    try:
        validate_credentials(user.email or "", body.new_password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    user.password_hash = hash_password(body.new_password)
    s.execute(sa_delete(SessionRecord).where(SessionRecord.user_id == user.id))  # sign out everywhere else
    s.commit()
    start_session(s, request, user)
    return {"ok": True}


@router.post("/auth/delete-account")
def delete_account(body: PasswordConfirm, request: Request, s: Session = Depends(get_session)):
    user = _registered(request, s)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "The password is incorrect.")
    delete_user(s, user.id)
    request.state.clear_cookie = True
    return session_info(None)


@router.post("/session/reset")
def reset_workspace(request: Request, s: Session = Depends(get_session)):
    """Guests only: delete everything in this workspace and restore the examples."""
    if not sessions_enabled():
        raise HTTPException(404, "Sessions are not enabled on this server.")
    uid = request.state.user_id
    user = s.get(UserRecord, uid) if uid is not None else None
    if user is None:
        raise HTTPException(401, SESSION_REQUIRED)
    if not user.is_guest:
        raise HTTPException(403, "Only a guest workspace can be reset. Delete the account instead.")
    delete_owned(s, user.id)
    seed_owner(s, user.id)
    return session_info(user)
