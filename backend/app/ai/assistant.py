"""AI financial research assistant.

Pipeline:  retrieve (ai.context) -> generate -> grounding check.

* ``rule_based`` (default, no key needed): a deterministic analyst that writes the response
  from templates and computed signals. Every number it prints comes from retrieved data.
* ``llm``: Claude via the official Anthropic SDK (set ANTHROPIC_API_KEY; model configurable with
  LLM_MODEL). The model receives only the retrieved context, must cite [S#] ids, and must
  separate facts from assumptions. Its output is then checked: every number in the response is
  matched against the retrieved data and unmatched numbers are flagged for the reader.
"""
from __future__ import annotations

import json
import logging
import re

from ..config import get_settings
from ..data.service import clean
from . import grounding
from .context import SCREENS, Context, company_context, fmt_money, mult, pct

log = logging.getLogger(__name__)

TASKS = {
    "summary": "Summarize the financial statements",
    "ratios": "Explain the key financial ratios",
    "trends": "Identify historical financial trends",
    "valuation": "Explain the valuation results",
    "risks": "Highlight potential business and financial risks",
    "compare": "Compare the company with peers",
    "report": "Generate a structured equity research report",
}

SYSTEM_PROMPT = """You are CapitalLens Research Assistant, an equity research analyst writing for a finance student's portfolio project.

Rules you must follow:
1. Use ONLY the data in the <context> block. Do not use outside knowledge about any company, market, or event. If something needed is not in the context, say it is not available.
2. Cite every number with its source id in square brackets in the same sentence or bullet, e.g. "revenue grew 11.0% in FY2025 [S5]". Write units explicitly: % for ratios and growth, pp for changes in a percentage, x for multiples, $M or $B for amounts. A number you calculate yourself must show its inputs and their citations.
3. Keep three things clearly separate, using these headings where relevant: "Facts" (reported or computed from the context), "Analysis" (your interpretation), and "Assumptions" (model inputs and judgments, e.g. DCF growth rates). DCF and comps outputs are model estimates driven by assumptions, never facts.
4. Never invent numbers, events, management commentary, guidance, customers, or news. Do not round in a way that changes meaning; amounts are in USD millions unless stated.
5. If a source is marked kind "demo", state once that the company and its data are fictional demonstration data.
6. This is educational analysis, not investment advice; do not give buy/sell/hold recommendations or price targets beyond describing model outputs.
Write in concise Markdown with headings and short bullet points."""


# ------------------------------------------------------------------ rule-based analyst
def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _trend_word(x: float | None, up: str = "expanded", down: str = "contracted", flat: str = "was stable") -> str:
    if x is None:
        return "could not be assessed"
    return up if x > 0.005 else down if x < -0.005 else flat


def _risks(c: dict) -> list[tuple[str, str]]:
    r = c["research"]
    rat, ids = r["ratios"], c["ids"]
    out = []
    de, ic = rat["debt_to_equity"][-1], rat["interest_coverage"][-1]
    if de is not None and de > SCREENS["debt_to_equity_above"]:
        out.append(("Leverage", f"Debt-to-equity of {de:.2f}x is elevated [{ids['ratios']}]; higher rates or weaker cash flow would pressure the balance sheet."))
    if ic is not None and ic < SCREENS["interest_coverage_below"]:
        out.append(("Interest coverage", f"EBIT covers interest only {ic:.1f}x [{ids['ratios']}]."))
    om = rat["operating_margin"]
    if len(om) >= 4 and om[-1] is not None and om[-4] is not None and om[-1] - om[-4] < SCREENS["operating_margin_change_3y_below"]:
        out.append(("Margin compression", f"Operating margin fell from {pct(om[-4])} to {pct(om[-1])} over three years [{ids['ratios']}]."))
    g = rat["revenue_growth"]
    if g[-1] is not None and g[-2] is not None and g[-1] < g[-2] - SCREENS["growth_slowdown_more_than"]:
        out.append(("Growth deceleration", f"Revenue growth slowed from {pct(g[-2])} to {pct(g[-1])} [{ids['ratios']}]."))
    if any(x is not None and x < 0 for x in g[1:]):
        out.append(("Cyclicality", f"Revenue declined in at least one of the last five years [{ids['ratios']}], indicating sensitivity to the cycle."))
    fcf = r["financials"]["cash_flow"].get("free_cash_flow", [None])[-1]
    if fcf is not None and fcf < 0:
        out.append(("Negative free cash flow", f"FY free cash flow was {fmt_money(fcf)} [{ids['cash_flow']}]; growth depends on external financing."))
    nm = rat["net_margin"][-1]
    if nm is not None and nm < SCREENS["net_margin_below"]:
        out.append(("Thin profitability", f"Net margin of {pct(nm)} [{ids['ratios']}] leaves little room for cost shocks."))
    cr = rat["current_ratio"][-1]
    if cr is not None and cr < SCREENS["current_ratio_below"]:
        out.append(("Liquidity", f"Current ratio of {cr:.2f}x [{ids['ratios']}] is below 1.0x [{ids['calc']}]."))
    if c.get("dcf") and c["dcf"]["terminal_value_share_of_ev"] and c["dcf"]["terminal_value_share_of_ev"] > SCREENS["terminal_value_share_above"]:
        out.append(("Valuation sensitivity", f"{pct(c['dcf']['terminal_value_share_of_ev'])} of the modelled enterprise value comes from the terminal value [{ids['dcf']}], so the estimate is highly sensitive to WACC and terminal assumptions."))
    d = c.get("dcf")
    if d and d.get("upside") is not None and d["upside"] < -SCREENS["price_above_dcf_by_more_than"]:
        out.append(("Expectations risk", f"The base-case DCF value of ${d['value_per_share']:,.2f} is {pct(-d['upside'])} below the share price of ${d['current_price']:,.2f} [{ids['dcf']}]: "
                    "the market is pricing in faster growth, higher margins or a lower discount rate than the base case assumes."))
    v = r["valuation"]
    if c.get("comps"):
        med = c["comps"]["multiple_stats"]["ev_ebitda"]["median"]
        if v["ev_ebitda"] and med and v["ev_ebitda"] > med * (1 + SCREENS["ev_ebitda_premium_to_peers_above"]):
            out.append(("Valuation premium", f"EV/EBITDA of {mult(v['ev_ebitda'])} [{ids['market']}] is {pct(c['calc']['ev_ebitda_premium_to_peers'], 0)} above the peer median of {mult(med)} "
                        f"[{ids['comps']}][{ids['calc']}], past the 30% screen; the premium requires sustained outperformance."))
    out.append(("Not assessable from this data", "Customer concentration, competitive dynamics, regulation, litigation and management quality are not in the retrieved data and need primary research (10-K risk factors, MD&A)."))
    return out


def _section_summary(c: dict) -> str:
    r = c["research"]; f = r["financials"]; ids = c["ids"]; rat = r["ratios"]
    inc, bal, cf = f["income_statement"], f["balance_sheet"], f["cash_flow"]
    fy = f["fiscal_years"]
    calc = c["calc"]
    return "\n".join([
        "### Facts",
        f"- **Revenue:** {fmt_money(inc['revenue'][-1])} in FY{fy[-1]}, up from {fmt_money(inc['revenue'][0])} in FY{fy[0]} "
        f"({pct(rat['cagr']['revenue'])} CAGR) [{ids['income']}][{ids['ratios']}].",
        f"- **Profitability:** gross margin {pct(rat['gross_margin'][-1])}, operating margin {pct(rat['operating_margin'][-1])}, "
        f"net margin {pct(rat['net_margin'][-1])}; net income {fmt_money(inc['net_income'][-1])}, diluted EPS ${inc['eps_diluted'][-1]:.2f} [{ids['income']}][{ids['ratios']}].",
        f"- **Balance sheet:** total assets {fmt_money(bal['total_assets'][-1])}, cash {fmt_money(bal['cash_and_equivalents'][-1])}, "
        f"total debt {fmt_money(calc.get('total_debt'))}, shareholders' equity {fmt_money(bal['total_equity'][-1])} [{ids['balance']}][{ids['calc']}].",
        f"- **Cash flow:** operating cash flow {fmt_money(cf['operating_cash_flow'][-1])}, capital expenditures "
        f"{fmt_money(-(cf['capital_expenditures'][-1] or 0))}, free cash flow {fmt_money(cf['free_cash_flow'][-1])} "
        f"({pct(rat['fcf_margin'][-1])} of revenue) [{ids['cash_flow']}][{ids['ratios']}].",
        f"- **Capital returns:** dividends {fmt_money(-(cf['dividends_paid'][-1] or 0))}, buybacks {fmt_money(-(cf['share_repurchases'][-1] or 0))} [{ids['cash_flow']}].",
        "### Analysis",
        f"- Operating margin {_trend_word((rat['operating_margin'][-1] or 0) - (rat['operating_margin'][0] or 0))} over the period "
        f"({pct(rat['operating_margin'][0])} to {pct(rat['operating_margin'][-1])}) [{ids['ratios']}].",
        f"- Free cash flow conversion (FCF / net income) was {calc['fcf_conversion']:.2f}x in FY{fy[-1]} [{ids['calc']}]."
        if calc.get("fcf_conversion") is not None else
        "- Free cash flow conversion is not meaningful because net income is not positive.",
    ])


def _section_ratios(c: dict) -> str:
    rat = c["research"]["ratios"]; ids = c["ids"]; v = c["research"]["valuation"]
    rows = [
        ("Gross margin", pct(rat["gross_margin"][-1]), "Gross profit / revenue: pricing power and production cost."),
        ("Operating margin", pct(rat["operating_margin"][-1]), "EBIT / revenue: profitability after operating expenses."),
        ("Net margin", pct(rat["net_margin"][-1]), "Net income / revenue: profit after interest and tax."),
        ("ROE", pct(rat["roe"][-1]), "Net income / average shareholders' equity: return to owners (boosted by leverage)."),
        ("ROA", pct(rat["roa"][-1]), "Net income / average total assets: asset efficiency."),
        ("ROIC", pct(rat["roic"][-1]), "NOPAT / average invested capital (debt + equity - cash): compare with WACC to judge value creation."),
        ("Debt / equity", mult(rat["debt_to_equity"][-1]), "Total debt / shareholders' equity: financial leverage."),
        ("Current ratio", mult(rat["current_ratio"][-1]), "Current assets / current liabilities: short-term liquidity."),
        ("Quick ratio", mult(rat["quick_ratio"][-1]), "(Current assets - inventory) / current liabilities."),
        ("Interest coverage", mult(rat["interest_coverage"][-1]), "EBIT / interest expense: ability to service debt."),
        ("P/E", mult(v["pe"]), "Price / diluted EPS."),
        ("EV/EBITDA", mult(v["ev_ebitda"]), "(Market cap + debt - cash) / EBITDA: capital-structure-neutral multiple."),
        ("P/S", mult(v["ps"]), "Market cap / revenue."),
        ("P/B", mult(v["pb"]), "Market cap / book equity."),
    ]
    table = "| Ratio | Latest | What it measures |\n|---|---|---|\n" + "\n".join(f"| {a} | {b} | {d} |" for a, b, d in rows)
    lines = ["### Facts", f"Latest fiscal-year ratios [{ids['ratios']}] and trailing multiples [{ids['market']}]:", "", table, "", "### Analysis"]
    roic = rat["roic"][-1]
    if roic is not None and c.get("wacc"):
        w = c["wacc"]["wacc"]
        verdict = "above" if roic > w else "below"
        lines.append(f"- ROIC of {pct(roic)} is {verdict} the modelled WACC of {pct(w)} [{ids['ratios']}][{ids['dcf']}], "
                     f"suggesting the company {'creates' if roic > w else 'does not currently create'} economic value on invested capital (WACC is an assumption-driven estimate).")
    roe, roa = rat["roe"][-1], rat["roa"][-1]
    if roe and roa:
        lines.append(f"- ROE / ROA of {roe / roa:.1f}x reflects the equity multiplier (leverage) [{ids['calc']}].")
    return "\n".join(lines)


def _section_trends(c: dict) -> str:
    rat = c["research"]["ratios"]; f = c["research"]["financials"]; ids = c["ids"]; fy = f["fiscal_years"]
    def series(name, key, fn=pct):
        return f"- **{name}:** " + " -> ".join(f"FY{y}: {fn(v)}" for y, v in zip(fy, rat[key]) if v is not None) + f" [{ids['ratios']}]"
    lines = ["### Facts", series("Revenue growth", "revenue_growth"), series("Operating margin", "operating_margin"),
             series("Net margin", "net_margin"), series("ROIC", "roic"), series("Debt / equity", "debt_to_equity", mult), "### Analysis"]
    g = [x for x in rat["revenue_growth"] if x is not None]
    if len(g) >= 2:
        lines.append(f"- Growth is {'accelerating' if g[-1] > g[0] + 0.01 else 'decelerating' if g[-1] < g[0] - 0.01 else 'broadly steady'} "
                     f"({pct(g[0])} in FY{fy[1]} vs {pct(g[-1])} in FY{fy[-1]}) [{ids['ratios']}].")
    om = rat["operating_margin"]
    if om[0] is not None and om[-1] is not None:
        lines.append(f"- Operating margin {_trend_word(om[-1] - om[0])} by {abs(om[-1] - om[0]) * 100:.1f} percentage points from FY{fy[0]} to FY{fy[-1]} "
                     f"[{ids['calc']}], indicating " + ("operating leverage." if om[-1] > om[0] else "cost pressure or mix shift."))
    eps_c, rev_c = rat["cagr"]["eps"], rat["cagr"]["revenue"]
    if eps_c is not None and rev_c is not None:
        lines.append(f"- EPS compounded at {pct(eps_c)} vs revenue at {pct(rev_c)}; the gap reflects margin change and share-count change [{ids['ratios']}].")
    return "\n".join(lines)


def _section_valuation(c: dict) -> str:
    ids = c["ids"]; q = c["research"]["quote"]; v = c["research"]["valuation"]
    lines = ["### Facts", f"- Share price ${q['price']:.2f} (as of {q['as_of']}), market cap {fmt_money(v['market_cap'])}, "
             f"enterprise value {fmt_money(v['enterprise_value'])}; P/E {mult(v['pe'])}, EV/EBITDA {mult(v['ev_ebitda'])} [{ids['market']}]."]
    if c.get("dcf"):
        d, a = c["dcf"], c["dcf_assumptions"]
        lines += ["### Model estimates (assumption-driven)",
                  f"- **DCF:** {'perpetuity-growth' if a.terminal_method == 'perpetuity' else 'exit-multiple'} method gives an intrinsic value of "
                  f"${d['value_per_share']:.2f} per share, {pct(d['upside'])} versus the market price [{ids['dcf']}].",
                  f"- Terminal value is {pct(d['terminal_value_share_of_ev'])} of enterprise value [{ids['dcf']}].",
                  "- Scenario values: " + ", ".join(f"{s['name']} ${s['value_per_share']:.2f}" for s in c["scenarios"]["scenarios"] if s["value_per_share"])
                  + (f"; probability-weighted ${c['scenarios']['probability_weighted_value']:.2f} [{ids['dcf']}]." if c["scenarios"]["probability_weighted_value"] else ".")]
        if c.get("comps") and c["comps"]["blended_implied_price"]:
            lines.append(f"- **Comparables:** median of peer-multiple implied prices is ${c['comps']['blended_implied_price']:.2f} "
                         f"({pct(c['comps']['blended_upside'])}) [{ids['comps']}].")
        lines += ["### Assumptions", f"- WACC {pct(a.wacc, 2)} (CAPM), terminal growth {pct(a.terminal_growth)}, exit multiple {a.exit_multiple:.1f}x, "
                  f"tax rate {pct(a.tax_rate)} [{ids['dcf']}].",
                  "- Revenue growth path: " + ", ".join(pct(g) for g in a.revenue_growth) + "; EBIT margin path: " + ", ".join(pct(m) for m in a.ebit_margin) + f" [{ids['dcf']}].",
                  "- Rationale: " + c["dcf_rationale"]["revenue_growth"].rstrip(".") + f" [{ids['dcf']}].",
                  "### Analysis",
                  "- A gap between DCF and comps is normal: the DCF capitalises the company's own cash flows, while comps embed the market's current sentiment toward peers. "
                  "Use the WACC / terminal-growth sensitivity table to see which assumptions drive the gap."]
    return "\n".join(lines)


def _section_risks(c: dict) -> str:
    rat, ids = c["research"]["ratios"], c["ids"]
    S = SCREENS
    chg = c["calc"].get("operating_margin_change_3y")
    screens = (f"Screens applied [{ids['ratios']}][{ids['calc']}]: debt/equity {mult(rat['debt_to_equity'][-1])} (flag > {S['debt_to_equity_above']:.1f}x), "
               f"interest coverage {mult(rat['interest_coverage'][-1])} (flag < {S['interest_coverage_below']:.0f}x), current ratio {mult(rat['current_ratio'][-1])} "
               f"(flag < {S['current_ratio_below']:.1f}x), net margin {pct(rat['net_margin'][-1])} (flag < {S['net_margin_below']:.0%}), 3-year operating-margin change "
               + ("n/a" if chg is None else f"{chg * 100:+.1f}pp") + f" (flag < {S['operating_margin_change_3y_below'] * 100:.0f}pp), plus growth "
               f"deceleration, negative FCF, terminal-value dependence (> {S['terminal_value_share_above']:.0%} of EV), price above base-case DCF "
               f"(by > {S['price_above_dcf_by_more_than']:.0%}) and peer valuation premium (> {S['ev_ebitda_premium_to_peers_above']:.0%}).")
    risks = _risks(c)
    lines = ["### Identified from the data"] + [f"- **{k}:** {v}" for k, v in risks]
    if len(risks) == 1:
        lines.insert(1, "- No quantitative red flags were triggered by the screens below.")
    return "\n".join(lines + ["", f"_{screens}_"])


def _section_compare(cs: list[dict]) -> str:
    head = "| Metric | " + " | ".join(c["research"]["profile"]["ticker"] for c in cs) + " |\n|---|" + "---|" * len(cs)
    def row(label, fn):
        return f"| {label} | " + " | ".join(fn(c) for c in cs) + " |"
    lines = [head,
             row("Revenue", lambda c: fmt_money(c["research"]["financials"]["income_statement"]["revenue"][-1])),
             row("Revenue growth", lambda c: pct(c["research"]["ratios"]["revenue_growth"][-1])),
             row("Operating margin", lambda c: pct(c["research"]["ratios"]["operating_margin"][-1])),
             row("Net margin", lambda c: pct(c["research"]["ratios"]["net_margin"][-1])),
             row("ROIC", lambda c: pct(c["research"]["ratios"]["roic"][-1])),
             row("Debt / equity", lambda c: mult(c["research"]["ratios"]["debt_to_equity"][-1])),
             row("Market cap", lambda c: fmt_money(c["research"]["valuation"]["market_cap"])),
             row("P/E", lambda c: mult(c["research"]["valuation"]["pe"])),
             row("EV/EBITDA", lambda c: mult(c["research"]["valuation"]["ev_ebitda"])),
             row("Sources", lambda c: f"[{c['ids']['income']}][{c['ids']['ratios']}][{c['ids']['market']}]")]
    def best(key, src="ratios", hi=True):
        vals = [(c["research"][src][key][-1] if src == "ratios" else c["research"][src][key], c["research"]["profile"]["ticker"]) for c in cs]
        vals = [v for v in vals if v[0] is not None]
        return (max if hi else min)(vals)[1] if vals else "n/a"
    lines += ["", "### Analysis",
              f"- Fastest growth: **{best('revenue_growth')}**; highest operating margin: **{best('operating_margin')}**; "
              f"highest ROIC: **{best('roic')}**; lowest leverage: **{best('debt_to_equity', hi=False)}**.",
              f"- Cheapest on EV/EBITDA: **{best('ev_ebitda', 'valuation', hi=False)}**. A lower multiple is only 'cheap' if growth and returns are comparable."]
    return "\n".join(lines)


def rule_based(task: str, ctxs: list[dict]) -> str:
    c = ctxs[0]
    prof = c["research"]["profile"]
    title = f"## {prof['name']} ({prof['ticker']}) - {TASKS.get(task, 'Research')}"
    demo_note = ("> **Demonstration data.** This is a fictional company; all figures are synthetic and generated "
                 "for illustration.\n" if prof["is_demo"] else "")
    if task == "summary":
        body = _section_summary(c)
    elif task == "ratios":
        body = _section_ratios(c)
    elif task == "trends":
        body = _section_trends(c)
    elif task == "valuation":
        body = _section_valuation(c)
    elif task == "risks":
        body = _section_risks(c)
    elif task == "compare":
        body = _section_compare(ctxs)
    else:  # report
        title = f"## Equity Research Report: {prof['name']} ({prof['ticker']})"
        d = c.get("dcf")
        body = "\n\n".join([
            "### Executive summary",
            f"{prof['name']} is {_article(prof['industry'])} {prof['industry'].lower()} company in the {prof['sector']} sector [{c['ids']['profile']}]. "
            + (f"The base-case DCF implies ${d['value_per_share']:.2f} per share ({pct(d['upside'])} vs the current price) [{c['ids']['dcf']}]"
               + (f", and peer multiples imply ${c['comps']['blended_implied_price']:.2f} [{c['ids']['comps']}]." if c.get("comps") and c["comps"]["blended_implied_price"] else ".")
               if d else ""),
            "## 1. Business overview", prof["description"] + f" [{c['ids']['profile']}]",
            "## 2. Financial performance", _section_summary(c),
            "## 3. Trends", _section_trends(c),
            "## 4. Ratio analysis", _section_ratios(c),
            "## 5. Valuation", _section_valuation(c),
            "## 6. Key risks", _section_risks(c),
            "## 7. Limitations",
            "- Educational analysis generated from the retrieved data only; not investment advice.\n"
            "- Model outputs (DCF, comps) depend on assumptions listed above and change materially with them.",
        ])
    return f"{title}\n\n{demo_note}\n{body}"


# ------------------------------------------------------------------ grounding check
_NUM = re.compile(r"(?<![\w\[])-?\$?\d[\d,]*\.?\d*\s?(%|x|B|M)?(?![\w\]])")


def _context_numbers(obj, acc: set[float]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _context_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _context_numbers(v, acc)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        acc.add(float(obj))


def legacy_grounding_check(text: str, sources: list[dict]) -> dict:
    """The original check, kept only as the baseline in scripts/eval_grounding.py. It matches any value in
    any source within 1.5% at six scalings and skips whole numbers up to 10, so most invented numbers pass."""
    known: set[float] = set()
    for s in sources:
        _context_numbers(s["data"], known)
    derived = set()
    for v in known:
        derived |= {v, v * 100, v / 1000, abs(v), abs(v) * 100, abs(v) / 1000}
    values = sorted(derived)
    unverified, checked = [], 0
    for m in _NUM.finditer(text):
        token = m.group(0).strip()
        raw = token.replace("$", "").replace(",", "").rstrip("%xBM ").strip()
        try:
            x = float(raw)
        except ValueError:
            continue
        if (1990 <= x <= 2100 and "." not in raw) or abs(x) <= 10 and "." not in raw:
            continue      # years and small counts
        checked += 1
        import bisect
        i = bisect.bisect_left(values, abs(x) * 0.985)
        ok = i < len(values) and values[i] <= abs(x) * 1.015 + 0.06
        if not ok:
            unverified.append(token)
    return {"numbers_checked": checked, "unverified": sorted(set(unverified)),
            "method": "Every number in the response is matched (+/-1.5%, any of x1/x100/÷1000 scaling) against the retrieved source data."}


grounding_check = grounding.check


# ------------------------------------------------------------------ orchestration
def _llm(task: str, question: str | None, sources: list[dict]) -> tuple[str, str]:
    import anthropic

    s = get_settings()
    client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    context = json.dumps([{k: v for k, v in src.items()} for src in clean(sources)], default=str)
    ask = question or TASKS[task]
    if task == "report":
        ask += (". Structure: Executive summary; Business overview; Financial performance; Trends; Ratio analysis; "
                "Valuation (DCF and comps, clearly labelled as model estimates); Key risks; Assumptions; Limitations.")
    response = client.beta.messages.create(
        model=s.llm_model,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        output_config={"effort": s.llm_effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": f"<context>\n{context}\n</context>\n\nTask: {ask}"}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("The model declined this request.")
    text = "".join(b.text for b in response.content if b.type == "text")
    return text, response.model


def retrieve(task: str, tickers: list[str]) -> tuple[Context, list[dict]]:
    """Retrieval step: every source a response may rely on, numbered [S1], [S2], ..."""
    if task not in TASKS and task != "question":
        raise ValueError(f"Unknown task '{task}'.")
    if not tickers:
        raise ValueError("Provide at least one ticker.")
    ctx = Context()
    ctxs = [company_context(ctx, tickers[0], with_valuation=True)]
    for t in tickers[1:4]:
        ctxs.append(company_context(ctx, t, with_valuation=False))
    if task == "compare" and len(ctxs) == 1:
        peers = ctxs[0]["research"]["profile"].get("default_peers", [])[:3]
        ctxs += [company_context(ctx, t, with_valuation=False) for t in peers]
    return ctx, ctxs


def run(task: str, tickers: list[str], question: str | None = None, use_llm: bool | None = None) -> dict:
    ctx, ctxs = retrieve(task, tickers)

    settings = get_settings()
    llm_available = bool(settings.anthropic_api_key) and not settings.public_demo  # a public demo never spends the owner's LLM credit
    want_llm = llm_available if use_llm is None else (use_llm and llm_available)
    mode, model, notice = "rule_based", None, None
    if task == "question" and not want_llm:
        notice = ("Free-form questions need an LLM (set ANTHROPIC_API_KEY). Showing the rule-based "
                  "summary and risk review of the retrieved data instead.")
    if want_llm:
        try:
            content, model = _llm(task, question, ctx.sources)
            mode = "llm"
        except Exception as e:  # noqa: BLE001 - surface any provider failure and fall back safely
            log.warning("LLM call failed: %s", e)
            notice = f"LLM unavailable ({type(e).__name__}); used the rule-based analyst instead."
            content = None
    else:
        content = None
    if content is None:
        if task == "question":
            content = rule_based("summary", ctxs) + "\n\n### Risks\n" + _section_risks(ctxs[0])
        else:
            content = rule_based(task, ctxs)
    return clean({
        "task": task, "mode": mode, "model": model, "notice": notice, "content": content,
        "grounding": grounding.check(content, ctx.sources),
        "sources": [{k: v for k, v in s.items() if k != "data"} for s in ctx.sources],
        "llm_configured": llm_available,
        "disclaimer": "Educational analysis generated from retrieved data; not investment advice.",
    })
