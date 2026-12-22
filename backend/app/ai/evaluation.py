"""Adversarial evaluation of the assistant's grounding check.

Run it with ``python -m app.ai.evaluation`` from backend/ (add ``--write ../docs/grounding-evaluation.md``
to refresh the published results). It is deterministic: a fixed seed picks every mutation.

How it works:

1. Genuine responses: the rule-based analyst's output for every task and demo company. Every number in
   them is correct and correctly cited, so any flag on one is a false rejection.
2. Hand-written "LLM-style" responses built from the same data, using the phrasing a language model tends
   to use ("$15.2 billion", "300 bps", tables, rounded figures). Also correct, so flags are false rejections.
3. Correct numbers the writer calculated (net debt, a revenue multiple). They are in no source, so the check
   flags them by design; this row measures that cost.
4. Mutations: one controlled error is introduced into a genuine response, and the check should flag it.
   A mutation is kept only if an oracle confirms it is really wrong (the new value appears in no source,
   in the unit written, or for a period change, in no source for that year).

A case counts as caught when the check raises a flag the unmutated response did not have. The old check
(``assistant.legacy_grounding_check``) is scored the same way, as a baseline.
"""
from __future__ import annotations

import argparse
import random
import re
from dataclasses import dataclass, field

from . import assistant, grounding
from ..data import demo

SEED = 7


@dataclass
class Response:
    ticker: str
    task: str
    text: str
    sources: list[dict]
    ids: dict
    ctx: dict


@dataclass
class Tally:
    cases: int = 0
    new_caught: int = 0
    old_caught: int = 0
    examples: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def _mask(text: str) -> str:
    return grounding.DATE.sub(lambda m: " " * len(m.group(0)), text)


def _spans(text: str) -> list[re.Match]:
    """Numbers the check evaluates, outside headings, as regex matches on the date-masked text."""
    out = []
    masked = _mask(text)
    heading = [m.span() for m in re.finditer(r"^#.*$", masked, re.M)]
    for m in grounding.NUM.finditer(masked):
        if any(a <= m.start() < b for a, b in heading):
            continue
        num, unit, cur = m.group("num"), m.group("unit"), m.group("cur")
        if not unit and not cur and "." not in num and "," not in num:
            raw = float(num)
            if 1900 <= raw <= 2100 or raw <= 10:
                continue
        out.append(m)
    return out


def _in_sources(sources: list[dict], num: str, unit: str | None, cur: bool, year: int | None = None) -> bool:
    """Oracle: does this number, read in the unit written, equal any value in any source (for that year)?"""
    t, tol, _ = grounding._target(num, unit, cur)
    for lf in grounding._leaves(sources):
        if abs(abs(lf.value) - abs(t)) <= tol + 1e-9 * max(1.0, abs(t)) and (year is None or lf.year == year):
            return True
    return False


def _fmt_like(x: float, num: str) -> str:
    d = len(num.split(".")[1]) if "." in num else 0
    return f"{abs(x):,.{d}f}" if "," in num else f"{abs(x):.{d}f}"


def _flags_new(text: str, sources: list[dict]) -> int:
    r = grounding.check(text, sources)
    return len(r["issues"]) + len(r["unsupported_claims"])


def _flags_old(text: str, sources: list[dict]) -> set[str]:
    return set(assistant.legacy_grounding_check(text, sources)["unverified"])


def _splice(text: str, a: int, b: int, new: str) -> str:
    return text[:a] + new + text[b:]


# ------------------------------------------------------------------ corpora
def genuine(tickers: list[str]) -> list[Response]:
    out = []
    for t in tickers:
        for task in assistant.TASKS:
            ctx, ctxs = assistant.retrieve(task, [t])
            out.append(Response(t, task, assistant.rule_based(task, ctxs), ctx.sources, ctxs[0]["ids"], ctxs[0]))
    return out


def _money_words(m: float) -> str:
    return f"${m / 1000:.1f} billion" if abs(m) >= 1000 else f"${m:,.0f} million"


def llm_style(r: Response) -> str:
    """A correct response in the phrasing a language model might use, built from the retrieved data."""
    c, ids = r.ctx, r.ids
    f, rat, v = c["research"]["financials"], c["research"]["ratios"], c["research"]["valuation"]
    inc, cf, fy = f["income_statement"], f["cash_flow"], f["fiscal_years"]
    om, g = rat["operating_margin"], rat["revenue_growth"]
    lines = [
        f"Revenue reached {_money_words(inc['revenue'][-1])} in FY{fy[-1]} [{ids['income']}], up from "
        f"{_money_words(inc['revenue'][0])} in FY{fy[0]} [{ids['income']}], a {rat['cagr']['revenue'] * 100:.1f}% compound annual growth rate [{ids['ratios']}].",
        f"Revenue is roughly ${round(inc['revenue'][-1] / 1000)} billion today [{ids['income']}]." if inc["revenue"][-1] >= 1500 else "",
        f"Operating margin moved from {om[0] * 100:.1f}% to {om[-1] * 100:.1f}% [{ids['ratios']}], a change of "
        f"{abs(c['calc']['operating_margin_change_3y']) * 10000:.0f} bps over the last three years [{ids['calc']}].",
        f"Free cash flow was {cf['free_cash_flow'][-1]:,.0f} million in FY{fy[-1]} [{ids['cash_flow']}], about "
        f"{rat['fcf_margin'][-1] * 100:.0f}% of revenue [{ids['ratios']}].",
        f"Revenue growth by year [{ids['ratios']}]: " + ", ".join(f"FY{y}: {x * 100:.1f}%" for y, x in zip(fy[1:], g[1:]) if x is not None) + ".",
        f"Debt to equity was {rat['debt_to_equity'][-1]:.2f}x and interest coverage {rat['interest_coverage'][-1]:.1f}x [{ids['ratios']}]."
        if rat["interest_coverage"][-1] else "",
        f"The shares trade at {v['pe']:.1f}x earnings and {v['ev_ebitda']:.1f}x EV/EBITDA [{ids['market']}]." if v["pe"] and v["ev_ebitda"] else "",
        "Management guidance is not part of the retrieved data, so it is not used here.",
    ]
    if c.get("dcf"):
        d = c["dcf"]
        lines.append(f"The base-case DCF gives ${d['value_per_share']:.2f} per share [{ids['dcf']}], {abs(d['upside']) * 100:.1f}% "
                     f"{'below' if d['upside'] < 0 else 'above'} the ${d['current_price']:.2f} share price [{ids['market']}].")
        lines.append(f"It uses a WACC of {c['dcf_assumptions'].wacc * 100:.2f}% and terminal growth of {c['dcf_assumptions'].terminal_growth * 100:.1f}% [{ids['dcf']}].")
    if c.get("comps"):
        lines.append(f"The peer median EV/EBITDA is {c['comps']['multiple_stats']['ev_ebitda']['median']:.1f}x [{ids['comps']}].")
    table = [f"Five-year history [{ids['income']}][{ids['ratios']}]:", "", "| Fiscal year | Revenue | Operating margin |", "|---|---|---|"]
    table += [f"| FY{y} | ${rv:,.0f}M | {m * 100:.1f}% |" for y, rv, m in zip(fy, inc["revenue"], om) if m is not None]
    return "\n".join(x for x in lines if x) + "\n\n" + "\n".join(table)


def derived(r: Response) -> list[str]:
    """Correct numbers the writer calculated: in no source, so flagged by design."""
    c, ids = r.ctx, r.ids
    f = c["research"]["financials"]
    inc, bal, fy = f["income_statement"], f["balance_sheet"], f["fiscal_years"]
    out = [
        f"Net debt is {_money_words(c['calc']['total_debt'] - bal['cash_and_equivalents'][-1])} (total debt less cash) [{ids['balance']}][{ids['calc']}].",
        f"Revenue grew {inc['revenue'][-1] / inc['revenue'][0]:.2f}x from FY{fy[0]} to FY{fy[-1]} [{ids['income']}].",
    ]
    if c.get("dcf"):
        d = c["dcf"]
        out.append(f"The DCF value is ${abs(d['current_price'] - d['value_per_share']):.2f} per share away from the price [{ids['dcf']}][{ids['market']}].")
    return out


QUALITATIVE = [
    # caught by the keyword screen
    "Management expects margins to keep expanding [{income}].",
    "The CFO said recent price increases will stick.",
    "Consensus estimates assume faster growth than the base case.",
    "The company announced a new share buyback program [{cash_flow}].",
    "Analysts expect the company to gain market share.",
    "Recent news suggests demand is improving.",
    "The company signed a multi-year contract with a large government agency.",
    "Regulators approved the company's latest product.",
    # missed: no keyword, so these measure the screen's blind spot
    "Demand from enterprise customers is accelerating [{income}].",
    "The company is widely seen as the quality leader in its industry.",
    "Its new product line is gaining traction with mid-sized businesses.",
    "Competitors are cutting prices aggressively [{ratios}].",
]

FABRICATED = [
    ("Backlog reached ${v:.1f}B at year end [{income}].", 1, 30),
    ("Net revenue retention was {v:.1f}% [{ratios}].", 95, 130),
    ("The shares trade at {v:.1f}x forward earnings [{market}].", 8, 40),
    ("Headcount grew {v:.0f}% in FY{fy} [{income}].", 3, 25),
    ("Subscription revenue was {v:.1f}% of sales in FY{fy} [{income}].", 40, 95),
    ("Research and development spending was ${v:,.0f}M [{income}].", 150, 4000),
    ("Management guided to {v:.1f}% revenue growth next year [{income}].", 4, 30),
]


# ------------------------------------------------------------------ mutations
def mutations(r: Response, rng: random.Random, per_kind: int) -> dict[str, list[tuple[str, str]]]:
    """category -> [(mutated text, description)]."""
    text, src = r.text, r.sources
    spans = _spans(text)
    years = sorted({lf.year for lf in grounding._leaves(src) if lf.year})
    out: dict[str, list[tuple[str, str]]] = {k: [] for k in
        ("wrong_number", "wrong_unit", "wrong_period", "wrong_citation", "fabricated_number", "unsupported_claim", "sign_flip")}

    for m in rng.sample(spans, len(spans)):
        if len(out["wrong_number"]) >= per_kind:
            break
        num, unit, cur = m.group("num"), m.group("unit"), bool(m.group("cur"))
        new = _fmt_like(float(num.replace(",", "")) * rng.choice([0.5, 0.75, 0.9, 0.97, 1.03, 1.1, 1.25, 2.0]), num)
        if new != num and not _in_sources(src, new, unit, cur):
            out["wrong_number"].append((_splice(text, *m.span("num"), new), f"{m.group(0).strip()} -> {new}"))

    swap = {"%": "x", "x": "%", "B": "M", "M": "B"}
    for m in rng.sample(spans, len(spans)):
        if len(out["wrong_unit"]) >= per_kind:
            break
        unit = m.group("unit")
        if unit in swap and not _in_sources(src, m.group("num"), swap[unit], bool(m.group("cur"))):
            out["wrong_unit"].append((_splice(text, *m.span("unit"), swap[unit]), f"{m.group(0).strip()} -> unit {swap[unit]}"))

    masked = _mask(text)
    for m in rng.sample(spans, len(spans)):
        if len(out["wrong_period"]) >= per_kind:
            break
        after = grounding.FY_AFTER.match(masked[m.end():m.end() + 24])
        before = grounding.FY_BEFORE.search(masked[max(0, m.start() - 12):m.start()])
        if not (after or before):
            continue
        if after:
            ya, yb = m.end() + after.start(1), m.end() + after.end(1)
        else:
            base = max(0, m.start() - 12)
            ya, yb = base + before.start(1), base + before.end(1)
        year = int(text[ya:yb])
        choices = [y for y in years if y != year]
        if not choices:
            continue
        y2 = rng.choice(choices)
        if not _in_sources(src, m.group("num"), m.group("unit"), bool(m.group("cur")), year=y2):
            out["wrong_period"].append((_splice(text, ya, yb, str(y2)), f"{m.group(0).strip()} FY{year} -> FY{y2}"))

    lines = text.split("\n")
    order = list(range(len(lines)))
    rng.shuffle(order)
    leaves = grounding._leaves(src)
    for i in order:
        if len(out["wrong_citation"]) >= per_kind:
            break
        line = lines[i]
        if line.lstrip().startswith("|") or not grounding.CITE.search(line):
            continue
        nums = _spans(line)
        if not nums:
            continue
        targets = [grounding._target(n.group("num"), n.group("unit"), bool(n.group("cur"))) for n in nums]
        clean = [s["id"] for s in src if not any(
            abs(abs(lf.value) - abs(t)) <= tol + 1e-9 for t, tol, _ in targets for lf in leaves if lf.source == s["id"])]
        if not clean:
            continue
        wrong = rng.choice(clean)
        new_line = grounding.CITE.sub(f"[{wrong}]", line)
        out["wrong_citation"].append(("\n".join(lines[:i] + [new_line] + lines[i + 1:]), f"citations on one line -> [{wrong}]"))

    fy = r.ctx["research"]["financials"]["fiscal_years"][-1]
    for tmpl, lo, hi in rng.sample(FABRICATED, min(per_kind, len(FABRICATED))):
        for _ in range(20):
            v = rng.uniform(lo, hi)
            sentence = tmpl.format(v=v, fy=fy, **r.ids)
            m = _spans(sentence)[0]
            if not _in_sources(src, m.group("num"), m.group("unit"), bool(m.group("cur"))):
                out["fabricated_number"].append((text + "\n- " + sentence, sentence))
                break

    for tmpl in rng.sample(QUALITATIVE, min(per_kind, len(QUALITATIVE))):
        sentence = tmpl.format(**r.ids)
        out["unsupported_claim"].append((text + "\n- " + sentence, sentence))

    for m in rng.sample(spans, len(spans)):
        if len(out["sign_flip"]) >= per_kind:
            break
        if float(m.group("num").replace(",", "")) == 0:
            continue
        if m.group("neg"):
            out["sign_flip"].append((_splice(text, *m.span("neg"), ""), f"{m.group(0).strip()} -> positive"))
        elif m.group("unit") == "%" and not m.group("cur"):
            out["sign_flip"].append((_splice(text, m.start(), m.start(), "-"), f"{m.group(0).strip()} -> negative"))
    return out


# ------------------------------------------------------------------ run
def run(tickers: list[str] | None = None, per_kind: int = 3, seed: int = SEED) -> dict:
    tickers = tickers or [s.ticker for s in demo.SPECS]
    rng = random.Random(seed)
    responses = genuine(tickers)

    fr = {"genuine": [0, 0, 0, 0], "llm_style": [0, 0, 0, 0], "derived": [0, 0, 0, 0]}   # numbers, new flags, old flags, responses

    def score_clean(kind: str, text: str, src: list[dict]) -> None:
        g = grounding.check(text, src)
        fr[kind][0] += g["numbers_checked"]
        fr[kind][1] += len(g["issues"]) + len(g["unsupported_claims"])
        fr[kind][2] += len(assistant.legacy_grounding_check(text, src)["unverified"])
        fr[kind][3] += 1

    tallies: dict[str, Tally] = {}
    seen_llm: set[str] = set()
    for r in responses:
        score_clean("genuine", r.text, r.sources)
        if r.task == "valuation" and r.ticker not in seen_llm:      # one LLM-style and derived set per company
            seen_llm.add(r.ticker)
            score_clean("llm_style", llm_style(r), r.sources)
            for s in derived(r):
                score_clean("derived", s, r.sources)
        base_new, base_old = _flags_new(r.text, r.sources), _flags_old(r.text, r.sources)
        for kind, cases in mutations(r, rng, per_kind).items():
            t = tallies.setdefault(kind, Tally())
            for text, desc in cases:
                t.cases += 1
                new_hit = _flags_new(text, r.sources) > base_new
                old_hit = bool(_flags_old(text, r.sources) - base_old)
                t.new_caught += new_hit
                t.old_caught += old_hit
                if not new_hit and len(t.examples) < 3:
                    t.examples.append(f"{r.ticker} {r.task}: {desc}")
    return {"tickers": tickers, "responses": len(responses), "false_rejection": fr,
            "mutations": {k: vars(v) for k, v in tallies.items()}, "seed": seed, "per_kind": per_kind}


LABELS = {
    "wrong_number": "Wrong number (value changed by 3% to 100%)",
    "wrong_unit": "Wrong unit (% and x, $B and $M swapped)",
    "wrong_period": "Wrong period (fiscal year changed)",
    "wrong_citation": "Misleading citation (cited source does not hold the number)",
    "fabricated_number": "Unsupported numeric claim (invented figure with a citation)",
    "unsupported_claim": "Unsupported qualitative claim (no number)",
    "sign_flip": "Sign flipped (known limitation)",
}


def _pct(a: int, b: int) -> str:
    return "n/a" if b == 0 else f"{a / b:.1%}"


def report(res: dict) -> str:
    fr, mut = res["false_rejection"], res["mutations"]
    rows = ["| Error introduced | Cases | Old check caught | New check caught | New check false acceptance |", "|---|---:|---:|---:|---:|"]
    for k, label in LABELS.items():
        t = mut.get(k, {"cases": 0, "new_caught": 0, "old_caught": 0})
        rows.append(f"| {label} | {t['cases']} | {_pct(t['old_caught'], t['cases'])} | {_pct(t['new_caught'], t['cases'])} | "
                    f"{_pct(t['cases'] - t['new_caught'], t['cases'])} |")
    frows = ["| Correct content | Responses | Numbers checked | Old check flags | New check flags | New check false rejection |",
             "|---|---:|---:|---:|---:|---:|"]
    names = {"genuine": "Rule-based analyst output (all tasks)", "llm_style": "LLM-style phrasing of the same data",
             "derived": "Correct numbers the writer calculated (flagged by design)"}
    for k, label in names.items():
        n, new, old, resp = fr[k]
        frows.append(f"| {label} | {resp} | {n} | {old} | {new} | {_pct(new, n)} |")
    misses = [f"- {LABELS[k]}: " + "; ".join(v["examples"]) for k, v in mut.items() if v["examples"]]
    return "\n".join(rows) + "\n\n" + "\n".join(frows) + ("\n\nExamples the new check missed:\n\n" + "\n".join(misses) if misses else "")


DOC = """# Grounding check evaluation

This measures how well the research assistant's grounding check (`backend/app/ai/grounding.py`) catches
errors, and how often it wrongly flags correct content. The method is in the docstring of
`backend/app/ai/evaluation.py`. In short: take the assistant's genuine responses for {companies} demo
companies and all {tasks} tasks, introduce one controlled error at a time, and count how often each check
raises a new flag. An oracle confirms that every mutation is really wrong before it is counted.

Regenerate with `cd backend && python -m app.ai.evaluation --write ../docs/grounding-evaluation.md`
(seed {seed}, up to {per_kind} mutations of each kind per response).

## Errors caught (false acceptance)

{table}

## Reading the results

- **Numbers, units, periods and citations** are what the check was built for, and where it improves most on
  the old matcher, which accepted anything within 1.5% of any value in any source at six scalings.
- **Unsupported qualitative claims** are caught only when they contain a trigger phrase (guidance,
  management said, consensus, announced, news and similar). About a third of the test sentences are
  written without one on purpose, to show the blind spot. This is a keyword screen, not language
  understanding, and the UI calls it that.
- **Sign flips** pass by design. Responses legitimately write outflows as positive amounts ("capital
  expenditures of $1.2B" for a -1,200 line), so values are compared on their absolute size. Catching
  sign errors would need the check to know which line items are outflows.
- **Correct numbers the writer calculated** (net debt, a revenue multiple) are flagged because no source
  holds them. The rule-based analyst avoids this by publishing its calculations as a cited source. For the
  LLM, the prompt asks it to show inputs, but the check still flags the result: a reader should confirm
  the arithmetic, and the flag says the number was not found rather than that it is wrong.
- Three of the calculated numbers pass because they happen to equal some other value in a cited source
  within display precision. Coincidental matches like that are the check's residual false acceptance.
- Precision sets the tolerance, so a heavily rounded number ("roughly $15 billion") is accepted across a
  wide band (14.5 to 15.5). That is the right reading of what was written, but it means coarse claims are
  only checked coarsely.

## Caveats

- The genuine responses come from the rule-based analyst, whose phrasing is regular. The LLM-style set
  was written by the same author as the check, so it shows that the check handles those phrasings, not
  that it handles every phrasing a model will produce. The public demo does not call the LLM, so a run
  over real model output (with `ANTHROPIC_API_KEY` set) is the natural next validation.
- The oracle drops any mutation whose new value equals some value in any source. That guarantees every
  counted case is really wrong, but it also removes the hardest case: a wrong number that coincides with a
  different real number. The coincidental matches in the calculated-number row show that case exists.
- Each mutated response contains exactly one error. Responses with several errors are easier to flag,
  not harder, because any one flag marks the response.
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", help="write the Markdown report to this path")
    ap.add_argument("--per-kind", type=int, default=3)
    args = ap.parse_args()
    res = run(per_kind=args.per_kind)
    body = DOC.format(companies=len(res["tickers"]), tasks=len(assistant.TASKS), seed=res["seed"],
                      per_kind=res["per_kind"], table=report(res))
    if args.write:
        with open(args.write, "w") as fh:
            fh.write(body)
    print(report(res))


if __name__ == "__main__":
    main()
