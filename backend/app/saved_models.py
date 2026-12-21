"""Saved valuation models (DCF, three-statement, LBO, M&A) with full revision history.

A saved model stores exactly what its page edits (the "content"). Every save that changes the content writes a
revision holding the full content, a note, the headline results recomputed on the server at that moment, and the
list of inputs that changed since the previous version. Saving unchanged content creates no version.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SavedModel, SavedModelRevision

KINDS = {"dcf": "DCF valuation", "model3": "Three-statement model", "lbo": "LBO model", "merger": "M&A model"}
MAX_CHANGES = 40


def headline(kind: str, ticker: str, content: dict) -> dict:
    """Recompute the model's key outputs. Raises ValueError/TypeError if the content is not a valid model."""
    if kind == "dcf":
        from .finance import dcf
        from .finance.wacc import WaccInputs, compute_wacc
        a = dict(content["assumptions"])
        if content.get("use_calc_wacc", True) and content.get("wacc_inputs"):
            a["wacc"] = round(compute_wacc(WaccInputs(**content["wacc_inputs"]))["wacc"], 6)
        r = dcf.run_dcf(dcf.DCFAssumptions(**{k: v for k, v in a.items() if k in dcf.DCFAssumptions.__dataclass_fields__}))
        return {"value_per_share": r["value_per_share"], "price_at_save": r["current_price"], "upside": r["upside"], "wacc": a["wacc"],
                "enterprise_value": r["enterprise_value"]}
    if kind == "model3":
        from . import statement_model
        out = statement_model.run(ticker, content["assumptions"], content.get("wacc"))
        last = out["years"][-1]
        return {"value_per_share": (out.get("transfer_check") or {}).get("value_per_share"), "final_year": last["year"],
                "revenue_final": last["revenue"], "eps_final": last.get("eps"), "balanced": out["checks"]["balanced"]}
    if kind == "lbo":
        from . import lbo_model
        out = lbo_model.run(ticker, content["assumptions"], content.get("target_irr", 0.2))
        return {"irr": out["exit"]["irr"], "moic": out["exit"]["moic"], "entry_multiple": content["assumptions"]["entry_multiple"],
                "sponsor_equity": out["sources_uses"]["sponsor_equity"]}
    if kind == "merger":
        from . import merger_model
        out = merger_model.run(content["assumptions"])
        return {"target": content["assumptions"]["target"]["ticker"], "offer_price": out["transaction"]["offer_price"],
                "accretion_y1": out["years"][0]["accretion"], "accretion_last": out["years"][-1]["accretion"]}
    raise ValueError(f"Unknown model kind {kind}.")


def _flatten(x: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(x, dict):
        out: dict[str, Any] = {}
        for k, v in x.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    if isinstance(x, list):
        out = {}
        for i, v in enumerate(x):
            out.update(_flatten(v, f"{prefix}[{i}]"))
        if not x:
            out[prefix] = []
        return out
    return {prefix: x}


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def diff(old: dict | None, new: dict) -> list[dict]:
    """Inputs that differ between two versions, as {path, old, new}."""
    if old is None:
        return []
    fo, fn = _flatten(old), _flatten(new)
    keys = sorted(set(fo) | set(fn))
    return [{"path": k, "old": fo.get(k), "new": fn.get(k)} for k in keys if not _same(fo.get(k), fn.get(k))]


def _rev(r: SavedModelRevision, full: bool = False) -> dict:
    d = {"version": r.version, "note": r.note, "headline": r.headline, "changes": r.changes, "created_at": r.created_at.isoformat()}
    if full:
        d["content"] = r.content
    return d


def summary(m: SavedModel, latest: SavedModelRevision | None) -> dict:
    return {"id": m.id, "kind": m.kind, "kind_label": KINDS[m.kind], "ticker": m.ticker, "name": m.name, "version": m.version,
            "created_at": m.created_at.isoformat(), "updated_at": m.updated_at.isoformat(),
            "headline": latest.headline if latest else None, "owner_id": m.owner_id}


def _latest(s: Session, m: SavedModel) -> SavedModelRevision | None:
    return s.scalar(select(SavedModelRevision).where(SavedModelRevision.model_id == m.id, SavedModelRevision.version == m.version))


def list_models(s: Session, owner: int | None, kind: str | None = None, ticker: str | None = None) -> list[dict]:
    q = select(SavedModel).where(SavedModel.owner_id == owner if owner is not None else SavedModel.owner_id.is_(None))
    if kind:
        q = q.where(SavedModel.kind == kind)
    if ticker:
        q = q.where(SavedModel.ticker == ticker.upper())
    return [summary(m, _latest(s, m)) for m in s.scalars(q.order_by(SavedModel.updated_at.desc()))]


def get(s: Session, owner: int | None, mid: int) -> SavedModel:
    m = s.get(SavedModel, mid)
    if m is None or m.owner_id != owner:
        raise LookupError(f"No saved model {mid}.")
    return m


def detail(s: Session, m: SavedModel) -> dict:
    revs = list(s.scalars(select(SavedModelRevision).where(SavedModelRevision.model_id == m.id).order_by(SavedModelRevision.version.desc())))
    latest = revs[0] if revs else None
    return {**summary(m, latest), "content": latest.content if latest else None, "revisions": [_rev(r) for r in revs]}


def revision(s: Session, m: SavedModel, version: int) -> dict:
    r = s.scalar(select(SavedModelRevision).where(SavedModelRevision.model_id == m.id, SavedModelRevision.version == version))
    if r is None:
        raise LookupError(f"Version {version} not found.")
    return _rev(r, full=True)


def create(s: Session, owner: int | None, kind: str, ticker: str, name: str, content: dict, note: str = "") -> dict:
    if kind not in KINDS:
        raise ValueError(f"Kind must be one of {', '.join(KINDS)}.")
    name = name.strip()
    if not name:
        raise ValueError("Give the model a name.")
    h = headline(kind, ticker.upper(), content)
    now = dt.datetime.now(dt.UTC)
    m = SavedModel(owner_id=owner, kind=kind, ticker=ticker.upper(), name=name[:120], version=1, created_at=now, updated_at=now)
    s.add(m)
    s.flush()
    s.add(SavedModelRevision(model_id=m.id, version=1, content=content, note=(note or "First version")[:300], headline=h, changes=[], created_at=now))
    s.commit()
    return detail(s, m)


def save(s: Session, m: SavedModel, content: dict, note: str = "", name: str | None = None) -> dict:
    """Add a version if the content changed (a rename alone does not create one)."""
    if name is not None and name.strip():
        m.name = name.strip()[:120]
    latest = _latest(s, m)
    changes = diff(latest.content if latest else None, content)
    if latest is not None and not changes:
        s.commit()
        return {**detail(s, m), "unchanged": True}
    h = headline(m.kind, m.ticker, content)
    now = dt.datetime.now(dt.UTC)
    m.version += 1
    m.updated_at = now
    s.add(SavedModelRevision(model_id=m.id, version=m.version, content=content, note=note[:300], headline=h,
                             changes=changes[:MAX_CHANGES] + ([{"path": f"… and {len(changes) - MAX_CHANGES} more", "old": None, "new": None}]
                                                              if len(changes) > MAX_CHANGES else []), created_at=now))
    s.commit()
    return {**detail(s, m), "unchanged": False}


def restore(s: Session, m: SavedModel, version: int) -> dict:
    r = revision(s, m, version)
    return save(s, m, r["content"], note=f"Restored version {version}")


def delete(s: Session, m: SavedModel) -> None:
    for r in s.scalars(select(SavedModelRevision).where(SavedModelRevision.model_id == m.id)):
        s.delete(r)
    s.delete(m)
    s.commit()
