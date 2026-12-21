"""Database layer: SQLAlchemy models for saved portfolios and a persistent API cache."""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


class PortfolioRecord(Base):
    __tablename__ = "portfolios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    benchmark: Mapped[str] = mapped_column(String(20))
    holdings: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.UTC))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.UTC))


class CacheEntry(Base):
    """Persistent cache for upstream API responses (survives restarts, shared across workers)."""
    __tablename__ = "api_cache"
    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    payload: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime)


_settings = get_settings()
_connect_args = {"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {}
engine = create_engine(_settings.database_url, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_session():
    with SessionLocal() as session:
        yield session


def cache_get(key: str, ttl_seconds: int) -> Any | None:
    with SessionLocal() as s:
        row = s.get(CacheEntry, key)
        if row is None:
            return None
        fetched = row.fetched_at if row.fetched_at.tzinfo else row.fetched_at.replace(tzinfo=dt.UTC)
        if (dt.datetime.now(dt.UTC) - fetched).total_seconds() > ttl_seconds:
            return None
        return {"data": json.loads(row.payload), "fetched_at": fetched.isoformat()}


def cache_put(key: str, data: Any) -> str:
    now = dt.datetime.now(dt.UTC)
    with SessionLocal() as s:
        row = s.get(CacheEntry, key)
        if row is None:
            s.add(CacheEntry(key=key, payload=json.dumps(data), fetched_at=now))
        else:
            row.payload, row.fetched_at = json.dumps(data), now
        s.commit()
    return now.isoformat()


def list_portfolios(s: Session) -> list[PortfolioRecord]:
    return list(s.scalars(select(PortfolioRecord).order_by(PortfolioRecord.id)))
