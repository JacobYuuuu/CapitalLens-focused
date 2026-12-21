"""Named watchlists, stored server-side so they survive a cleared browser and, with accounts on, follow the user.

The first request from a browser that has no lists yet creates "Main" from the tickers it sends (its old
browser-only watchlist), so nothing is lost when moving from local storage to the server.
"""
from __future__ import annotations

import datetime as dt
import re
import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import WatchlistRecord

MAX_LISTS, MAX_TICKERS, MAX_NAME = 20, 50, 60
_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
_SEED_LOCK = threading.Lock()


def _owned(owner: int | None):
    return WatchlistRecord.owner_id == owner if owner is not None else WatchlistRecord.owner_id.is_(None)


def clean_tickers(tickers: list[str]) -> list[str]:
    out = []
    for t in tickers:
        u = str(t).strip().upper()
        if not _TICKER.match(u):
            raise ValueError(f"'{t}' is not a valid ticker.")
        if u not in out:
            out.append(u)
    if len(out) > MAX_TICKERS:
        raise ValueError(f"A watchlist holds at most {MAX_TICKERS} tickers.")
    return out


def clean_name(name: str) -> str:
    n = " ".join(str(name).split())
    if not n:
        raise ValueError("Give the watchlist a name.")
    return n[:MAX_NAME]


def as_dict(w: WatchlistRecord) -> dict:
    return {"id": w.id, "name": w.name, "tickers": w.tickers, "position": w.position, "updated_at": w.updated_at.isoformat()}


def list_all(s: Session, owner: int | None, seed: list[str] | None = None) -> list[dict]:
    with _SEED_LOCK:  # two tabs loading at once must not both create "Main"
        rows = list(s.scalars(select(WatchlistRecord).where(_owned(owner)).order_by(WatchlistRecord.position, WatchlistRecord.id)))
        if not rows and seed is not None:
            w = WatchlistRecord(owner_id=owner, name="Main", tickers=clean_tickers(seed), position=0)
            s.add(w)
            s.commit()
            rows = [w]
    return [as_dict(w) for w in rows]


def get(s: Session, owner: int | None, wid: int) -> WatchlistRecord:
    w = s.get(WatchlistRecord, wid)
    if w is None or w.owner_id != owner:
        raise LookupError(f"No watchlist {wid}.")
    return w


def create(s: Session, owner: int | None, name: str, tickers: list[str]) -> dict:
    n = s.scalar(select(func.count()).select_from(WatchlistRecord).where(_owned(owner))) or 0
    if n >= MAX_LISTS:
        raise ValueError(f"At most {MAX_LISTS} watchlists.")
    pos = (s.scalar(select(func.max(WatchlistRecord.position)).where(_owned(owner))) or 0) + 1
    w = WatchlistRecord(owner_id=owner, name=clean_name(name), tickers=clean_tickers(tickers), position=pos)
    s.add(w)
    s.commit()
    return as_dict(w)


def update(s: Session, owner: int | None, wid: int, name: str | None = None, tickers: list[str] | None = None) -> dict:
    w = get(s, owner, wid)
    if name is not None:
        w.name = clean_name(name)
    if tickers is not None:
        w.tickers = clean_tickers(tickers)
    w.updated_at = dt.datetime.now(dt.UTC)
    s.commit()
    return as_dict(w)


def delete(s: Session, owner: int | None, wid: int) -> None:
    w = get(s, owner, wid)
    n = s.scalar(select(func.count()).select_from(WatchlistRecord).where(_owned(owner))) or 0
    if n <= 1:
        raise ValueError("Keep at least one watchlist.")
    s.delete(w)
    s.commit()
