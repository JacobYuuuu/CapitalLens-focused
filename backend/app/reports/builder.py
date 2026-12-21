"""Collects everything a report needs into one dict (shared by the PDF and Excel renderers)."""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict

from .. import analysis
from ..ai.assistant import _risks
from ..ai.context import Context, company_context
from ..finance import dcf


def build_report_data(ticker: str, peers: list[str] | None, assumptions: dcf.DCFAssumptions | None,
                      holdings: list[dict] | None) -> dict:
    ctx = Context()
    c = company_context(ctx, ticker, with_valuation=True)
    defaults = analysis.dcf_defaults(ticker)
    a = assumptions or dcf.DCFAssumptions(**defaults["assumptions"])
    full = analysis.full_dcf(a)
    comps = analysis.comps_for(ticker, peers) if (peers or c["research"]["profile"].get("default_peers")) else None
    port = None
    if holdings:
        port, _ = analysis.analyze_portfolio(holdings)
    prices = analysis.service.ohlcv(ticker)["rows"]
    return {
        "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "ticker": ticker, "research": c["research"], "dcf_assumptions": asdict(a),
        "dcf_rationale": defaults["rationale"], "wacc": defaults["wacc"], "wacc_notes": defaults["wacc_notes"],
        "dcf": full["result"], "sensitivity": full["sensitivity"], "scenarios": full["scenarios"],
        "comps": comps, "risks": _risks(c), "portfolio": port, "prices": prices,
        "sources": ctx.sources, "is_demo": c["research"]["profile"]["is_demo"],
        "used_custom_assumptions": assumptions is not None,
    }
