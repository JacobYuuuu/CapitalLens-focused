"""Investment thesis builder: structured research notes with scenarios, imported model results and
full revision history.

Content shape (stored as JSON, one copy per revision):

    {
      "rating": "buy" | "hold" | "sell" | "none",
      "horizon_months": int,
      "sections": {key: markdown text, ...}            # keys in SECTIONS
      "scenarios": [{"name", "target", "probability", "narrative"}, ...]   # bull, base, bear
      "imports": {"dcf": snapshot | null, "comps": snapshot | null}
    }

Imports are snapshots: the model output at the moment of import, with its timestamp and data
source, so a later revision still shows what the thesis was based on at the time.
Opinions in the text are the author's; figures inserted by "financial summary" and the imported
snapshots come from the data layer and say so.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analysis
from .data import service
from .data.live import DataUnavailable
from .db import ThesisRecord, ThesisRevision, owned
from .finance import dcf
from .finance.ratios import compute_ratios

SECTIONS: list[tuple[str, str, str]] = [
    ("overview", "Company overview", "What the company does, its segments and where it sells."),
    ("business_model", "Business model", "How it makes money: pricing, revenue mix, recurring vs one-off, unit economics."),
    ("thesis", "Investment thesis", "The two or three claims that make this a mispriced opportunity, and why the market misses them."),
    ("moat", "Competitive advantages", "Sources of durable advantage: scale, switching costs, network effects, intangibles, cost."),
    ("industry", "Industry analysis", "Market size and growth, structure, competitors, regulation, cyclicality."),
    ("catalysts", "Growth catalysts", "Events that could close the gap between price and value, with timing."),
    ("financials", "Financial performance", "Growth, margins, returns on capital and balance-sheet strength."),
    ("valuation", "Valuation assumptions", "Key DCF and multiple assumptions and how they compare with history and peers."),
    ("risks", "Key risks", "What would make the thesis wrong, how likely, and what you would watch."),
]
SECTION_KEYS = [k for k, _, _ in SECTIONS]
RATINGS = ("buy", "hold", "sell", "none")
DEFAULT_SCENARIOS = [
    {"name": "Bull", "target": None, "probability": 0.25, "narrative": ""},
    {"name": "Base", "target": None, "probability": 0.5, "narrative": ""},
    {"name": "Bear", "target": None, "probability": 0.25, "narrative": ""},
]


def blank_content() -> dict:
    return {"rating": "none", "horizon_months": 12, "sections": {k: "" for k in SECTION_KEYS},
            "scenarios": [dict(s) for s in DEFAULT_SCENARIOS], "imports": {"dcf": None, "comps": None}}


def normalize(content: dict) -> dict:
    """Validate and fill a content payload. Raises ValueError with a readable message."""
    c = blank_content()
    rating = content.get("rating", "none")
    if rating not in RATINGS:
        raise ValueError(f"Rating must be one of {', '.join(RATINGS)}.")
    c["rating"] = rating
    h = int(content.get("horizon_months", 12))
    if not 1 <= h <= 60:
        raise ValueError("The time horizon must be between 1 and 60 months.")
    c["horizon_months"] = h
    for k in SECTION_KEYS:
        text = str((content.get("sections") or {}).get(k, "") or "")
        if len(text) > 20_000:
            raise ValueError(f"The {k.replace('_', ' ')} section is longer than 20,000 characters.")
        c["sections"][k] = text
    scen = content.get("scenarios") or c["scenarios"]
    if not 1 <= len(scen) <= 5:
        raise ValueError("Use between one and five scenarios.")
    out = []
    for s in scen:
        target = s.get("target")
        if target is not None:
            target = float(target)
            if target < 0:
                raise ValueError("Price targets cannot be negative.")
        p = float(s.get("probability") or 0)
        if not 0 <= p <= 1:
            raise ValueError("Scenario probabilities must be between 0% and 100%.")
        out.append({"name": str(s.get("name") or "Scenario")[:40], "target": target, "probability": p,
                    "narrative": str(s.get("narrative") or "")[:4000]})
    c["scenarios"] = out
    imp = content.get("imports") or {}
    c["imports"] = {"dcf": imp.get("dcf"), "comps": imp.get("comps")}
    return c


def weighted_target(scenarios: list[dict]) -> dict:
    """Probability-weighted price target. Defined only when every scenario has a target and the
    probabilities add up to 100%."""
    total_p = sum(s["probability"] for s in scenarios)
    missing = [s["name"] for s in scenarios if s["target"] is None]
    if missing:
        return {"value": None, "probability_sum": total_p, "issue": f"No target for {', '.join(missing)}."}
    if abs(total_p - 1) > 1e-6:
        return {"value": None, "probability_sum": total_p, "issue": f"Probabilities add up to {total_p:.0%}, not 100%."}
    return {"value": sum(s["target"] * s["probability"] for s in scenarios), "probability_sum": total_p, "issue": None}


def _price(ticker: str) -> float | None:
    try:
        return service.current_price(ticker)
    except DataUnavailable:
        return None


def _summary(rec: ThesisRecord) -> dict:
    c = rec.content
    w = weighted_target(c["scenarios"])
    return {"id": rec.id, "ticker": rec.ticker, "title": rec.title, "rating": c["rating"], "version": rec.version,
            "weighted_target": w["value"], "horizon_months": c["horizon_months"],
            "updated_at": rec.updated_at.isoformat(), "is_demo": service.is_demo(rec.ticker)}


def detail(s: Session, rec: ThesisRecord) -> dict:
    price = _price(rec.ticker)
    w = weighted_target(rec.content["scenarios"])
    revs = s.scalars(select(ThesisRevision).where(ThesisRevision.thesis_id == rec.id).order_by(ThesisRevision.version.desc()))
    history = []
    for r in revs:
        wt = weighted_target(r.content["scenarios"])
        history.append({"version": r.version, "note": r.note, "created_at": r.created_at.isoformat(),
                        "rating": r.content["rating"], "weighted_target": wt["value"], "price_at_save": r.price_at_save})
    return {**_summary(rec), "content": rec.content, "created_at": rec.created_at.isoformat(), "current_price": price,
            "weighted": w, "upside": (w["value"] / price - 1) if (w["value"] is not None and price) else None,
            "history": history, "sections_meta": [{"key": k, "label": l, "prompt": p} for k, l, p in SECTIONS]}


def list_all(s: Session, ticker: str | None = None, owner: int | None = None) -> list[dict]:
    q = select(ThesisRecord).where(owned(ThesisRecord, owner)).order_by(ThesisRecord.updated_at.desc())
    if ticker:
        q = q.where(ThesisRecord.ticker == ticker.upper())
    return [_summary(r) for r in s.scalars(q)]


def create(s: Session, ticker: str, title: str, content: dict | None = None, note: str = "Created", owner: int | None = None) -> ThesisRecord:
    t = ticker.upper()
    service.profile(t)                       # validates the ticker (raises DataUnavailable)
    c = normalize(content or blank_content())
    now = dt.datetime.now(dt.UTC)
    rec = ThesisRecord(owner_id=owner, ticker=t, title=title.strip() or f"{t} thesis", content=c, version=1, created_at=now, updated_at=now)
    s.add(rec)
    s.flush()
    s.add(ThesisRevision(thesis_id=rec.id, version=1, content=c, note=note[:300], price_at_save=_price(t), created_at=now))
    s.commit()
    return rec


def save(s: Session, rec: ThesisRecord, title: str, content: dict, note: str) -> tuple[ThesisRecord, bool]:
    """Save a new revision. Returns (record, changed); an unchanged save adds no revision."""
    c = normalize(content)
    title = title.strip() or rec.title
    if c == rec.content and title == rec.title:
        return rec, False
    now = dt.datetime.now(dt.UTC)
    rec.version += 1
    rec.content, rec.title, rec.updated_at = c, title, now
    s.add(ThesisRevision(thesis_id=rec.id, version=rec.version, content=c, note=(note or "").strip()[:300] or "Edited",
                         price_at_save=_price(rec.ticker), created_at=now))
    s.commit()
    return rec, True


def revision(s: Session, thesis_id: int, version: int) -> ThesisRevision | None:
    return s.scalars(select(ThesisRevision).where(ThesisRevision.thesis_id == thesis_id, ThesisRevision.version == version)).first()


def delete(s: Session, rec: ThesisRecord) -> None:
    for r in s.scalars(select(ThesisRevision).where(ThesisRevision.thesis_id == rec.id)):
        s.delete(r)
    s.delete(rec)
    s.commit()


# ------------------------------------------------------------------------------ imports
def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def import_dcf(ticker: str, model: dict | None) -> dict:
    """Snapshot of a DCF run: the user's edited model when given, else the platform defaults."""
    t = ticker.upper()
    d = analysis.dcf_defaults(t)
    origin = "model as last shown on the DCF page" if model else "default model"
    if model:
        m = dict(model)
        raw = m.pop("scenarios", None)
        a = dcf.DCFAssumptions(**{k: v for k, v in m.items() if k in dcf.DCFAssumptions.__dataclass_fields__})
    else:
        a = dcf.DCFAssumptions(**d["assumptions"])
        a.wacc = d["wacc"]["wacc"]
        raw = d["scenarios"]
    shifts = [dcf.ScenarioShift(**sc) for sc in raw] if raw else None
    out = analysis.full_dcf(a, shifts)
    r = out["result"]
    scen = out.get("scenarios") or {}
    return {
        "kind": "dcf", "ticker": t, "imported_at": _now(), "origin": origin, "is_demo": d["is_demo"],
        "source": d["source"].get("name"),
        "value_per_share": r["value_per_share"], "current_price": r["current_price"], "upside": r["upside"],
        "enterprise_value": r["enterprise_value"], "equity_value": r["equity_value"],
        "terminal_value_share": r["terminal_value_share_of_ev"],
        "assumptions": {"wacc": a.wacc, "terminal_method": a.terminal_method, "terminal_growth": a.terminal_growth,
                        "exit_multiple": a.exit_multiple, "revenue_growth": list(a.revenue_growth),
                        "ebit_margin": list(a.ebit_margin), "tax_rate": a.tax_rate, "base_year": a.base_year},
        "scenarios": [{"name": x["name"], "value_per_share": x.get("value_per_share"), "probability": x.get("probability")}
                      for x in scen.get("scenarios", [])],
        "probability_weighted_value": scen.get("probability_weighted_value"),
    }


def import_comps(ticker: str, peers: list[str] | None) -> dict:
    t = ticker.upper()
    out = analysis.comps_for(t, peers)
    return {
        "kind": "comps", "ticker": t, "imported_at": _now(), "is_demo": out["is_demo"],
        "peers": [p["ticker"] for p in out["peers"]], "skipped": [x["ticker"] for x in out.get("skipped", [])],
        "current_price": out["target"].get("price"),
        "blended_implied_price": out["blended_implied_price"], "blended_upside": out["blended_upside"],
        "implied": [{"label": r["label"], "peer_median": r["peer_median"], "target_multiple": r["target_multiple"],
                     "implied_price_median": r["implied_price_median"], "low": r["implied_price_low"], "high": r["implied_price_high"]}
                    for r in out["implied_prices"]],
    }


def financial_summary(ticker: str) -> dict:
    """A factual summary of reported results for the financial-performance section, with its source."""
    t = ticker.upper()
    fin = service.financials(t)
    r = compute_ratios(fin)
    yrs = fin["fiscal_years"]
    inc = fin["income_statement"]
    i = len(yrs) - 1

    def pct(x):
        return "n/a" if x is None else f"{x * 100:.1f}%"

    def times(x):
        return "n/a" if x is None else f"{x:.2f}x"

    def money(x):
        if x is None:
            return "n/a"
        sign, a = ("-" if x < 0 else ""), abs(x)
        return f"{sign}${a / 1000:,.1f}B" if a >= 1000 else f"{sign}${a:,.0f}M"

    def net_debt(x):
        if x is None:
            return "net debt n/a"
        return f"net cash {money(-x)}" if x < 0 else f"net debt {money(x)}"

    lines = [
        f"- Revenue {money(inc['revenue'][i])} in FY{yrs[i]} ({pct(r['revenue_growth'][i])} growth); "
        f"{len(yrs) - 1}-year CAGR {pct(r['cagr']['revenue'])} since FY{yrs[0]}.",
        f"- Margins FY{yrs[i]}: gross {pct(r['gross_margin'][i])}, operating {pct(r['operating_margin'][i])}, "
        f"net {pct(r['net_margin'][i])}, free cash flow {pct(r['fcf_margin'][i])} "
        f"(FY{yrs[0]}: operating {pct(r['operating_margin'][0])}).",
        f"- Returns FY{yrs[i]}: ROE {pct(r['roe'][i])}, ROA {pct(r['roa'][i])}, ROIC {pct(r['roic'][i])}.",
        f"- Balance sheet FY{yrs[i]}: {net_debt(r['net_debt'][i])}, debt/equity {times(r['debt_to_equity'][i])}, "
        f"current ratio {times(r['current_ratio'][i])}.",
    ]
    src = fin["source"]
    label = "demonstration data (synthetic)" if fin.get("is_demo") else src.get("name", "SEC EDGAR")
    lines.append(f"\n_Source: {label}, fiscal years {yrs[0]}–{yrs[-1]}, retrieved {str(src.get('retrieved_at', ''))[:10]}._")
    return {"text": "\n".join(lines), "is_demo": fin.get("is_demo", False)}


def to_markdown(d: dict) -> str:
    c = d["content"]
    w = d["weighted"]
    out = [f"# {d['title']}", "",
           f"**{d['ticker']}** · rating: {c['rating'].upper()} · horizon: {c['horizon_months']} months · version {d['version']} · "
           f"updated {d['updated_at'][:10]}", ""]
    if d.get("is_demo"):
        out += ["> Demonstration data: the company and its figures are fictional.", ""]
    if d.get("current_price") is not None:
        line = f"Price ${d['current_price']:,.2f}"
        if w["value"] is not None:
            line += f" · probability-weighted target ${w['value']:,.2f} ({d['upside'] * 100:+.1f}%)"
        out += [line, ""]
    out += ["## Scenarios", "", "| Scenario | Target | Probability | Narrative |", "|---|---:|---:|---|"]
    for s in c["scenarios"]:
        tgt = "—" if s["target"] is None else f"${s['target']:,.2f}"
        out.append(f"| {s['name']} | {tgt} | {s['probability'] * 100:.0f}% | {s['narrative'].replace(chr(10), ' ')} |")
    out.append("")
    for k, label, _ in SECTIONS:
        if c["sections"].get(k, "").strip():
            out += [f"## {label}", "", c["sections"][k].strip(), ""]
    dsnap, csnap = c["imports"].get("dcf"), c["imports"].get("comps")
    if dsnap or csnap:
        out += ["## Imported model results", ""]
    if dsnap:
        out.append(f"- DCF ({dsnap['origin']}, imported {dsnap['imported_at'][:10]}): ${dsnap['value_per_share']:,.2f} per share "
                   f"vs price ${dsnap['current_price']:,.2f}; WACC {dsnap['assumptions']['wacc'] * 100:.2f}%, "
                   f"terminal {dsnap['assumptions']['terminal_method'].replace('_', ' ')}.")
    if csnap and csnap.get("blended_implied_price") is not None:
        out.append(f"- Comparables (peers {', '.join(csnap['peers'])}, imported {csnap['imported_at'][:10]}): blended implied "
                   f"price ${csnap['blended_implied_price']:,.2f}.")
    out += ["", "## Revision history", ""]
    for h in d["history"]:
        tgt = "—" if h["weighted_target"] is None else f"${h['weighted_target']:,.2f}"
        out.append(f"- v{h['version']} · {h['created_at'][:10]} · {h['rating'].upper()} · target {tgt} · {h['note']}")
    out += ["", "_Generated by CapitalLens. Educational project, not investment advice._", ""]
    return "\n".join(out)


def seed_example(s: Session, owner: int | None = None) -> None:
    """One example thesis on the demo company NVTK so the module is not empty on first run. Its
    narrative is illustrative; every figure in it comes from the demo data and model imports."""
    if s.scalars(select(ThesisRecord).where(owned(ThesisRecord, owner))).first() is not None:
        return
    t = "NVTK"
    content: dict[str, Any] = blank_content()
    content["rating"] = "hold"
    fin = financial_summary(t)["text"]
    dsnap = import_dcf(t, None)
    csnap = import_comps(t, None)
    content["imports"] = {"dcf": dsnap, "comps": csnap}
    prof = service.profile(t)
    up = dsnap["upside"]
    blended = csnap.get("blended_implied_price")
    price = dsnap["current_price"]
    if up is None:
        claim2 = "2. The DCF has no market price to compare with."
    elif up < 0:
        claim2 = (f"2. The price (${price:,.2f}) is {-up:.0%} above the base-case DCF value, so the shares already "
                  "discount growth beyond the model's fade; upside needs that growth to arrive.")
    else:
        claim2 = f"2. The base-case DCF value is {up:.0%} above the price (${price:,.2f})."
    claim3 = ""
    if blended is not None:
        rel = "above" if blended > price else "below"
        claim3 = f"\n3. Peer median multiples imply ${blended:,.2f}, {rel} the current price."
    content["sections"].update({
        "overview": f"{prof['name']} (fictional): {prof['description']} This is an example thesis on demonstration "
                    "data, written to show how the builder works.",
        "thesis": "1. Growth, margins and returns are summarised under financial performance, from the reported "
                  "statements.\n" + claim2 + claim3,
        "financials": fin,
        "valuation": f"Base-case DCF value ${dsnap['value_per_share']:,.2f} per share at a "
                     f"{dsnap['assumptions']['wacc'] * 100:.2f}% WACC and {dsnap['terminal_value_share']:.0%} of "
                     f"enterprise value in the terminal value, against a price of ${price:,.2f}."
                     + (f" Peer median multiples imply ${blended:,.2f}." if blended is not None else ""),
        "risks": "- Renewal risk: multi-year subscriptions concentrate churn at renewal dates.\n"
                 f"- Valuation: {dsnap['terminal_value_share']:.0%} of the DCF value sits in the terminal value, so small "
                 "changes in WACC or terminal growth move it a lot (see the sensitivity table on the DCF page).",
    })
    scen = {x["name"].lower(): x for x in dsnap["scenarios"]}
    for sc in content["scenarios"]:
        v = scen.get(sc["name"].lower(), {}).get("value_per_share")
        sc["target"] = None if v is None else round(v, 2)
        sc["narrative"] = "From the DCF page's " + sc["name"].lower() + " case."
    create(s, t, "NVTK: growth priced in (example)", content, note="Example thesis created on first run", owner=owner)
