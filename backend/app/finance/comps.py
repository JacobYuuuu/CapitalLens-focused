"""Comparable-company (trading multiples) analysis.

Implied share price from a peer multiple M:
    Equity multiples (P/E, P/S, P/B):   price = M x target metric (NI, revenue, book equity) / shares
    EV multiples (EV/EBITDA, EV/Rev):   price = (M x target metric - net debt) / shares

Negative or undefined peer multiples are excluded from the statistics (reported as NM),
which is the standard treatment because a negative P/E carries no valuation information.
Multiples above 100x are also excluded as outliers (near-zero earnings distort the average)."""
from __future__ import annotations

import statistics

import numpy as np

from .ratios import compute_ratios, total_debt, valuation_multiples

MULTIPLES = {
    "pe": {"label": "P/E", "kind": "equity", "metric": "net_income"},
    "ev_ebitda": {"label": "EV/EBITDA", "kind": "ev", "metric": "ebitda"},
    "ev_revenue": {"label": "EV/Revenue", "kind": "ev", "metric": "revenue"},
    "ps": {"label": "P/S", "kind": "equity", "metric": "revenue"},
    "pb": {"label": "P/B", "kind": "equity", "metric": "book_equity"},
}


def company_snapshot(ticker: str, name: str, fin: dict, price: float, shares: float) -> dict:
    v = valuation_multiples(fin, price, shares)
    r = compute_ratios(fin)
    inc, bal = fin["income_statement"], fin["balance_sheet"]
    return {
        "ticker": ticker, "name": name, "price": price, "market_cap": v["market_cap"],
        "enterprise_value": v["enterprise_value"],
        **{k: v[k] for k in MULTIPLES},
        "revenue": inc["revenue"][-1], "ebitda": v["ebitda"], "net_income": inc["net_income"][-1],
        "book_equity": bal["total_equity"][-1],
        "net_debt": total_debt(bal, len(fin["fiscal_years"]) - 1) - (bal["cash_and_equivalents"][-1] or 0),
        "shares": shares,
        "revenue_growth": r["revenue_growth"][-1], "gross_margin": r["gross_margin"][-1],
        "ebitda_margin": r["ebitda_margin"][-1], "operating_margin": r["operating_margin"][-1],
        "net_margin": r["net_margin"][-1], "roe": r["roe"][-1], "roic": r["roic"][-1],
        "debt_to_equity": r["debt_to_equity"][-1],
    }


OUTLIER_CAP = 100.0   # multiples above 100x are treated as not meaningful (near-zero denominators)


def _usable(v: float | None) -> bool:
    return v is not None and np.isfinite(v) and 0 < v <= OUTLIER_CAP


def _stats(values: list[float | None]) -> dict:
    clean = [v for v in values if _usable(v)]
    if not clean:
        return {"median": None, "mean": None, "p25": None, "p75": None, "min": None, "max": None, "n": 0}
    return {
        "median": statistics.median(clean), "mean": statistics.fmean(clean),
        "p25": float(np.percentile(clean, 25)), "p75": float(np.percentile(clean, 75)),
        "min": min(clean), "max": max(clean), "n": len(clean),
    }


def implied_price(multiple_key: str, multiple: float | None, target: dict) -> float | None:
    if multiple is None:
        return None
    cfg = MULTIPLES[multiple_key]
    metric = target[cfg["metric"]]
    if metric is None or metric <= 0 or not target.get("shares"):
        return None
    value = multiple * metric
    if cfg["kind"] == "ev":
        value -= target["net_debt"] or 0.0
    # Net debt above the implied enterprise value leaves no equity: not meaningful, rather than a negative price.
    return value / target["shares"] if value > 0 else None


def run_comps(target: dict, peers: list[dict]) -> dict:
    if not peers:
        raise ValueError("Select at least one peer company.")
    stats = {k: _stats([p[k] for p in peers]) for k in MULTIPLES}
    operating = {k: _stats([p[k] for p in peers]) for k in
                 ("revenue_growth", "gross_margin", "ebitda_margin", "net_margin", "roe", "roic")}
    implied = []
    for k, cfg in MULTIPLES.items():
        s = stats[k]
        row = {
            "multiple": k, "label": cfg["label"], "kind": cfg["kind"], "target_multiple": target[k],
            "peer_median": s["median"], "peer_mean": s["mean"],
            "implied_price_median": implied_price(k, s["median"], target),
            "implied_price_mean": implied_price(k, s["mean"], target),
            "implied_price_low": implied_price(k, s["p25"], target),
            "implied_price_high": implied_price(k, s["p75"], target),
            "excluded_peers": [p["ticker"] for p in peers if not _usable(p[k])],
        }
        if row["implied_price_median"] is not None:
            row["formula"] = (
                (f"({s['median']:.2f}x x {target[cfg['metric']]:,.1f}"
                 + (f" - {target['net_debt']:,.1f} net debt)" if target["net_debt"] >= 0 else f" + {-target['net_debt']:,.1f} net cash)")
                 if cfg["kind"] == "ev" else f"{s['median']:.2f}x x {target[cfg['metric']]:,.1f}")
                + f" / {target['shares']:,.2f} shares = {row['implied_price_median']:,.2f}"
            )
        implied.append(row)
    medians = [r["implied_price_median"] for r in implied if r["implied_price_median"] is not None]
    blended = statistics.median(medians) if medians else None
    return {
        "target": target, "peers": peers, "multiple_stats": stats, "operating_stats": operating,
        "implied_prices": implied, "blended_implied_price": blended,
        "blended_upside": (blended / target["price"] - 1) if blended and target["price"] else None,
    }
