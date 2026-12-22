"""Price and valuation alerts.

Alerts are checked on the server whenever the app asks (the header polls on the same schedule as live prices);
there is no background job and nothing is emailed. Each check reads the latest quote, evaluates every active alert
and records an event when a condition *becomes* true (edge-triggered: see ``AlertRecord``).

Valuation alerts compare the current price with a DCF value: either a saved DCF model the user picked (its latest
version's value per share) or the company's default DCF model computed now. Upside = DCF value / price - 1.
A metric that cannot be computed (no P/E for a loss-making company, a DCF the model cannot define) leaves the alert
"unavailable" - it is never treated as zero and never fires.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analysis, saved_models
from .db import AlertEvent, AlertRecord, SavedModel
from .data import service
from .data.live import DataUnavailable
from .finance import dcf
from .finance.ratios import valuation_multiples


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    metric: str          # snapshot field the alert watches
    op: str              # ">=", "<=" or "abs>="
    unit: str            # "usd", "pct" or "x": how the threshold is entered and shown
    help: str


KINDS = {k.key: k for k in [
    Kind("price_above", "Price rises to", "price", ">=", "usd", "Fires when the last price is at or above the level."),
    Kind("price_below", "Price falls to", "price", "<=", "usd", "Fires when the last price is at or below the level."),
    Kind("move_abs", "Daily move of at least", "change_pct", "abs>=", "pct", "Fires when the move since the previous close, up or down, is at least this size."),
    Kind("upside_above", "DCF upside at least", "upside", ">=", "pct", "Fires when the price is at least this far below the DCF value (upside = DCF value / price - 1)."),
    Kind("upside_below", "DCF upside at most", "upside", "<=", "pct", "Fires when upside falls to this level or lower; a negative level means the price is above the DCF value."),
    Kind("pe_below", "P/E falls to", "pe", "<=", "x", "Trailing P/E on the latest fiscal-year EPS. Never fires while EPS is zero or negative."),
    Kind("pe_above", "P/E rises to", "pe", ">=", "x", "Trailing P/E on the latest fiscal-year EPS. Never fires while EPS is zero or negative."),
]}
MAX_EVENTS = 50


def evaluate(kind: str, threshold: float, snap: dict) -> tuple[float | None, bool | None]:
    """(watched value, condition met). Met is None when the value is unavailable."""
    k = KINDS[kind]
    v = snap.get(k.metric)
    if v is None or (k.metric == "pe" and v <= 0):
        return None, None
    if k.op == ">=":
        return v, v >= threshold
    if k.op == "<=":
        return v, v <= threshold
    return v, abs(v) >= threshold


def distance(kind: str, threshold: float, value: float | None) -> float | None:
    """How far the value still has to move to trigger, as a fraction of the current value (0 once met)."""
    if value is None:
        return None
    k = KINDS[kind]
    if k.unit != "pct" and value == 0:     # a relative gap from zero is undefined; percentage gaps are absolute
        return None
    if k.unit == "pct":  # already a fraction: report the gap in percentage points
        gap = threshold - abs(value) if k.op == "abs>=" else (threshold - value if k.op == ">=" else value - threshold)
        return max(gap, 0.0)
    gap = (threshold - value) / value if k.op == ">=" else (value - threshold) / value
    return max(gap, 0.0)


def describe(kind: str, threshold: float) -> str:
    k = KINDS[kind]
    t = f"${threshold:,.2f}" if k.unit == "usd" else f"{threshold:.1f}x" if k.unit == "x" else f"{threshold * 100:+.1f}%" if k.metric == "upside" else f"{threshold * 100:.1f}%"
    return f"{k.label} {t}"


def fmt_value(kind: str, v: float | None) -> str:
    k = KINDS[kind]
    if v is None:
        return "n/a"
    return f"${v:,.2f}" if k.unit == "usd" else f"{v:.1f}x" if k.unit == "x" else f"{v * 100:+.2f}%"


# ---------------------------------------------------------------------------------------------- data snapshots
def _model_value(s: Session, owner: int | None, model_id: int) -> tuple[float | None, str]:
    m = s.get(SavedModel, model_id)
    if m is None or m.owner_id != owner:
        return None, "the saved DCF model was deleted"
    head = saved_models._latest(s, m).headline or {}
    return head.get("value_per_share"), f'saved model "{m.name}" v{m.version}'


def snapshot(s: Session, owner: int | None, ticker: str, model_id: int | None, cache: dict, want_dcf: bool = True) -> dict:
    """Latest data for one ticker. The DCF is only computed for valuation alerts (``want_dcf``)."""
    key = (ticker, model_id, want_dcf)
    if key in cache:
        return cache[key]
    q = service.quote(ticker)
    price = q["price"]
    snap = {"price": price, "change_pct": q.get("change_pct"), "as_of": q.get("quote_time") or q.get("as_of"),
            "is_demo": q.get("is_demo", False), "source": q.get("source"), "pe": None, "dcf_value": None, "upside": None,
            "dcf_basis": None, "notes": []}
    try:
        fin = service.financials(ticker)
        snap["pe"] = valuation_multiples(fin, price, fin["shares_outstanding"]).get("pe")
    except DataUnavailable as e:
        snap["notes"].append(f"P/E unavailable: {e}")
    if not want_dcf:
        pass
    elif model_id is not None:
        snap["dcf_value"], snap["dcf_basis"] = _model_value(s, owner, model_id)
    else:
        try:
            d = analysis.dcf_defaults(ticker)
            snap["dcf_value"] = dcf.run_dcf(dcf.DCFAssumptions(**d["assumptions"]))["value_per_share"]
            snap["dcf_basis"] = "default DCF model"
        except (ValueError, ZeroDivisionError, DataUnavailable) as e:
            snap["notes"].append(f"DCF unavailable: {e}")
    if snap["dcf_value"] is not None and price:
        snap["upside"] = snap["dcf_value"] / price - 1
    cache[key] = snap
    return snap


# ---------------------------------------------------------------------------------------------------- CRUD
def _owned(q, model, owner):
    return q.where(model.owner_id == owner if owner is not None else model.owner_id.is_(None))


def get(s: Session, owner: int | None, aid: int) -> AlertRecord:
    a = s.get(AlertRecord, aid)
    if a is None or a.owner_id != owner:
        raise LookupError(f"No alert {aid}.")
    return a


def validate(s: Session, owner: int | None, ticker: str, kind: str, threshold: float, model_id: int | None) -> None:
    if kind not in KINDS:
        raise ValueError(f"Unknown alert type {kind}.")
    if not isinstance(threshold, (int, float)) or threshold != threshold:
        raise ValueError("Enter a numeric threshold.")
    k = KINDS[kind]
    if k.unit in ("usd", "x") and threshold <= 0:
        raise ValueError("The level must be greater than zero.")
    if kind == "move_abs" and not 0 < threshold < 1:
        raise ValueError("A daily move threshold must be between 0% and 100%.")
    if model_id is not None:
        if k.metric != "upside":
            raise ValueError("Only DCF upside alerts can use a saved model.")
        m = s.get(SavedModel, model_id)
        if m is None or m.owner_id != owner or m.kind != "dcf" or m.ticker != ticker:
            raise ValueError(f"Saved model {model_id} is not a DCF model for {ticker}.")
    service.quote(ticker)  # raises DataUnavailable for an unknown ticker


def create(s: Session, owner: int | None, ticker: str, kind: str, threshold: float, model_id: int | None = None, note: str = "") -> AlertRecord:
    ticker = ticker.strip().upper()
    validate(s, owner, ticker, kind, threshold, model_id)
    a = AlertRecord(owner_id=owner, ticker=ticker, kind=kind, threshold=float(threshold), model_id=model_id, note=note[:200])
    s.add(a)
    s.commit()
    return a


def update(s: Session, owner: int | None, aid: int, **changes) -> AlertRecord:
    a = get(s, owner, aid)
    if "threshold" in changes and changes["threshold"] is not None:
        validate(s, owner, a.ticker, a.kind, changes["threshold"], a.model_id)
        a.threshold, a.armed = float(changes["threshold"]), True  # a new level starts fresh
    if changes.get("active") is not None:
        a.active = bool(changes["active"])
        if a.active:
            a.armed = True
    if changes.get("note") is not None:
        a.note = changes["note"][:200]
    s.commit()
    return a


def delete(s: Session, owner: int | None, aid: int) -> None:
    a = get(s, owner, aid)
    for e in s.scalars(select(AlertEvent).where(AlertEvent.alert_id == aid)):
        s.delete(e)
    s.delete(a)
    s.commit()


# --------------------------------------------------------------------------------------------------- checking
def check(s: Session, owner: int | None) -> dict:
    """Evaluate every alert, record new events, and return alerts with their live status plus recent events."""
    now = dt.datetime.now(dt.UTC)
    cache: dict = {}
    rows = []
    for a in s.scalars(_owned(select(AlertRecord), AlertRecord, owner).order_by(AlertRecord.created_at.desc())):
        k = KINDS[a.kind]
        try:
            snap = snapshot(s, owner, a.ticker, a.model_id, cache, want_dcf=k.metric == "upside")
            value, met = evaluate(a.kind, a.threshold, snap)
            err = None
        except DataUnavailable as e:
            snap, value, met, err = {}, None, None, str(e)
        if met is None:
            status = "unavailable"
        elif not a.active:
            status = "paused"
        elif met:
            status = "triggered"
        else:
            status = "watching"
        if a.active and met is not None:
            if met and a.armed:
                msg = f"{a.ticker}: {describe(a.kind, a.threshold)} - now {fmt_value(a.kind, value)}"
                if k.metric == "upside":
                    msg += f" (DCF ${snap['dcf_value']:,.2f} from {snap['dcf_basis']}, price ${snap['price']:,.2f})"
                s.add(AlertEvent(alert_id=a.id, owner_id=owner, ticker=a.ticker, message=msg, value=value,
                                 data_as_of=snap.get("as_of"), is_demo=bool(snap.get("is_demo")), triggered_at=now))
                a.armed, a.last_triggered_at = False, now
            elif not met:
                a.armed = True
            a.last_checked_at = now
        reason = err or (None if met is not None else
                         "P/E is not meaningful while EPS is zero or negative." if k.metric == "pe" and snap.get("pe") is not None
                         else "; ".join(snap.get("notes", [])) or ("The saved DCF model has no value." if k.metric == "upside" else "Value unavailable."))
        rows.append({
            "id": a.id, "ticker": a.ticker, "kind": a.kind, "threshold": a.threshold, "model_id": a.model_id, "note": a.note,
            "active": a.active, "armed": a.armed, "status": status, "value": value, "reason": reason,
            "distance": distance(a.kind, a.threshold, value) if met is False else (0.0 if met else None),
            "description": describe(a.kind, a.threshold), "price": snap.get("price"), "dcf_value": snap.get("dcf_value"),
            "dcf_basis": snap.get("dcf_basis"), "as_of": snap.get("as_of"), "is_demo": snap.get("is_demo"),
            "created_at": a.created_at.isoformat(), "last_triggered_at": a.last_triggered_at.isoformat() if a.last_triggered_at else None,
        })
    s.commit()
    events = [{"id": e.id, "alert_id": e.alert_id, "ticker": e.ticker, "message": e.message, "value": e.value,
               "data_as_of": e.data_as_of, "is_demo": e.is_demo, "triggered_at": e.triggered_at.isoformat()}
              for e in s.scalars(_owned(select(AlertEvent), AlertEvent, owner).order_by(AlertEvent.id.desc()).limit(MAX_EVENTS))]
    return {"alerts": rows, "events": events, "checked_at": now.isoformat(timespec="seconds"),
            "kinds": [{"key": k.key, "label": k.label, "unit": k.unit, "help": k.help, "valuation": k.metric == "upside"} for k in KINDS.values()]}
