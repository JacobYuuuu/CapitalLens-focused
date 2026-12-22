"""Grounding check for the research assistant: is every number in a response supported by the source it
cites, in the unit and period the response states?

How a response is checked:

1. It is split into claims: a sentence, a bullet or a table row. A table row also counts the citations in
   the table's other rows and in the caption line just above the table.
2. Every number in a claim is parsed with its unit: "%", "pp" (percentage points), "bps", "x" (a multiple),
   "B"/"bn"/"billion" or "M"/"million" (USD), "$" alone (dollars, e.g. a share price) or none. ISO dates are
   ignored, and so are unitless whole numbers that look like years or small counts (1900-2100, or 10 and
   under), because "5 years" or "1." is not a claim about the data. Registry codes such as "SIC 3571" or
   "CIK 320193" are labels, not figures, and are ignored too.
3. The number is converted to the unit the sources store. Sources keep ratios as decimals and amounts in
   USD millions, so 12.3% is compared with 0.123 and $1.2B with 1,200.
4. The tolerance comes from the precision the number is written with: half a unit of its last digit.
   "12.3%" accepts 12.25% to 12.35%; "$1.2B" accepts 1,150 to 1,250. The old check accepted anything
   within 1.5% of any value at any of six scalings, which let most invented numbers through.
5. The number must match a value inside one of the sources its claim cites. A match only in another
   source is reported as a wrong citation; a claim with numbers and no citation is reported as uncited.
6. When the number is tied to a fiscal year ("$9.9B in FY2021", "FY2023: 12.0%") and it matches a
   value in a yearly series (or in a block a source marks with "fiscal_year"), the matched value must
   belong to that year.

Signs are compared on absolute values, because responses legitimately present outflows as positive
amounts ("capital expenditures of $1.2B" for a -1,200 cash-flow line). A sign error is therefore not
caught; this is a documented limitation, measured in docs/grounding-evaluation.md.

Numbers are only part of grounding. ``unsupported_claims`` flags sentences that state facts the
retrieved data cannot contain (guidance, management commentary, consensus estimates, news, deals,
customers). It is a keyword screen, not language understanding, and is reported as such.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CITE = re.compile(r"\[(S\d+)\]")
# A number, optionally signed and prefixed with $, followed by an optional unit. The look-behind keeps
# identifiers such as FY2025, S3 and Q4 out; the unit alternatives end on a word boundary.
NUM = re.compile(
    r"(?<![\w/.:-])(?P<neg>[-−])?(?P<cur>\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<unit>%|pp\b|percentage points?\b|bps\b|basis points?\b|x\b|bn\b|billion\b|B\b|million\b|M\b))?(?!\w|\.\d)")
# ISO dates and times are masked before numbers are read, so "2026-12-18" is not three numbers.
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?")
# Registry codes (an SEC filer's industry code or CIK, a NAICS code) are masked the same way: in live mode
# the company profile reads "SIC 3571: Electronic Computers", and 3571 is a label, not a reported figure.
CODE = re.compile(r"\b(?:SIC|NAICS|CIK)(?: code)?:?\s?#?\d+\b")
FY_AFTER = re.compile(r"^\)?\s*(?:in|for|during|of)\s+FY(\d{4})\b")
FY_BEFORE = re.compile(r"FY(\d{4}):\s*$")

UNSUPPORTED = re.compile(
    r"\b(guidance|guided|management (?:said|says|expects?|believes?|stated|noted|commented|plans?)|"
    r"(?:the )?(?:CEO|CFO|chief executive)|consensus|analysts? (?:expect|estimate|forecast|project)s?|"
    r"analyst estimates?|price target|upgraded?|downgraded?|announced|acquisition of|acquired|"
    r"merger with|lawsuit|settlement|regulators?|market share|contract with|partnership with|"
    r"press release|according to (?:reports|news)|news)\b", re.I)
NEGATED = re.compile(r"\b(not|no|never|isn't|aren't|unavailable|cannot|can't|without|needs? primary research)\b", re.I)


@dataclass
class Leaf:
    source: str
    path: str
    value: float
    year: int | None = None


def _leaves(sources: list[dict]) -> list[Leaf]:
    """Every number in every source, with its path and, for yearly series, its fiscal year."""
    out: list[Leaf] = []

    def walk(obj, sid: str, path: str, years: list | None, year: int | None = None) -> None:
        if isinstance(obj, dict):
            fy = obj.get("fiscal_years") if isinstance(obj.get("fiscal_years"), list) else years
            y = obj.get("fiscal_year") if isinstance(obj.get("fiscal_year"), int) else year   # a block of one year's values
            for k, v in obj.items():
                if k in ("fiscal_years", "fiscal_year"):
                    continue
                walk(v, sid, f"{path}.{k}" if path else str(k), fy, y)
        elif isinstance(obj, list):
            aligned = years is not None and len(obj) == len(years)
            for i, v in enumerate(obj):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append(Leaf(sid, f"{path}[{years[i] if aligned else i}]", float(v), years[i] if aligned else None))
                else:
                    walk(v, sid, f"{path}[{i}]", None)
        elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
            out.append(Leaf(sid, path, float(obj), year))

    for i, s in enumerate(sources):
        walk(s.get("data", {}), s.get("id", f"S{i + 1}"), "", None)
    return out


def _claims(text: str) -> list[tuple[str, set[str]]]:
    """Split a Markdown response into (claim text, cited source ids)."""
    lines = text.split("\n")
    claims: list[tuple[str, set[str]]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            rows = lines[i:j]
            caption = next((lines[k] for k in range(i - 1, -1, -1) if lines[k].strip()), "")
            shared = set(CITE.findall(caption)) | {c for r in rows for c in CITE.findall(r)}
            claims += [(r, shared) for r in rows]
            i = j
            continue
        # Sentences: split after . ! ? followed by space and a capital or markup, keeping citations that
        # trail a full stop ("... grew. [S2]") with the sentence before them.
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z*_#(-])", line)
        merged: list[str] = []
        for p in parts:
            lead = re.match(r"^((?:\[S\d+\])+)\s*", p)
            if lead and merged:
                merged[-1] += " " + lead.group(1)
                p = p[lead.end():]
            if p.strip():
                merged.append(p)
        claims += [(p, set(CITE.findall(p))) for p in merged]
        i += 1
    return claims


def _target(num: str, unit: str | None, cur: bool) -> tuple[float, float, str]:
    """(value in source units, tolerance, unit label) for a number as written."""
    x = float(num.replace(",", ""))
    decimals = len(num.split(".")[1]) if "." in num else 0
    half = 0.5 * 10 ** -decimals
    u = (unit or "").lower()
    if u in ("%", "pp") or u.startswith("percentage point"):
        return x / 100, half / 100, "%" if u == "%" else "pp"
    if u in ("bps",) or u.startswith("basis point"):
        return x / 10000, half / 10000, "bps"
    if u in ("b", "bn", "billion"):
        return x * 1000, half * 1000, "$B"
    if u in ("m", "million"):
        return x, half, "$M"
    if u == "x":
        return x, half, "x"
    return x, half, "$" if cur else ""


def _alternatives(x: float, decimals_half: float) -> list[tuple[float, float, str]]:
    """Other readings of the same digits, used only to explain a mismatch ("found as 12.0% in S5")."""
    return [(x / 100, decimals_half / 100, "%"), (x, decimals_half, "x or $M or $"), (x * 1000, decimals_half * 1000, "$B")]


def _match(leaves: list[Leaf], t: float, tol: float) -> list[Leaf]:
    slack = tol + 1e-9 * max(1.0, abs(t))
    return [lf for lf in leaves if abs(abs(lf.value) - abs(t)) <= slack]


_GENERIC = {"value", "assumptions", "screening", "thresholds", "multiples", "quote", "target", "peers", "formula", "above", "below"}


def _best(cands: list[Leaf], before: str, year: int | None) -> Leaf:
    """The match to show as provenance: the stated year first, then the field whose name best fits the
    words just before the number ("debt/equity 0.5x" -> debt_to_equity), then the latest year."""
    words = set(re.findall(r"[a-z]{3,}", before.lower()))

    def score(lf: Leaf) -> tuple:
        keys = {w for w in re.split(r"[^a-z]+", lf.path.lower()) if len(w) >= 3 and w not in _GENERIC}
        fit = sum(1 for k in keys if any(w.startswith(k[:5]) for w in words))
        return (year is not None and lf.year == year, fit, lf.year or 0)

    return max(cands, key=score)


def check(text: str, sources: list[dict]) -> dict:
    leaves = _leaves(sources)
    by_source: dict[str, list[Leaf]] = {}
    for lf in leaves:
        by_source.setdefault(lf.source, []).append(lf)
    labels = {s.get("id", f"S{i + 1}"): s.get("label", s.get("id", f"S{i + 1}")) for i, s in enumerate(sources)}

    details, unsupported = [], []
    blank = lambda m: " " * len(m.group(0))      # noqa: E731 - keeps offsets so claims stay aligned
    for claim, cites in _claims(CODE.sub(blank, DATE.sub(blank, text))):
        stripped = claim.strip().lstrip("#>*-| ").strip()
        if stripped and UNSUPPORTED.search(claim) and not NEGATED.search(claim):
            unsupported.append({"text": stripped[:240], "trigger": UNSUPPORTED.search(claim).group(0)})
        for m in NUM.finditer(claim):
            num, unit, cur = m.group("num"), m.group("unit"), bool(m.group("cur"))
            raw = float(num.replace(",", ""))
            if not unit and not cur:
                if "." not in num and "," not in num and (1900 <= raw <= 2100 or raw <= 10):
                    continue          # a year, a list number or a small count ("5 years", "1.")
            t, tol, ulabel = _target(num, unit, cur)
            year = None
            after, before = FY_AFTER.match(claim[m.end():m.end() + 24]), FY_BEFORE.search(claim[max(0, m.start() - 12):m.start()])
            if after or before:
                year = int((after or before).group(1))
            rec = {"text": m.group(0).strip(), "value": t, "unit": ulabel, "cited": sorted(cites), "year": year,
                   "status": "verified", "reason": None, "matched": None}

            def in_period(cands: list[Leaf]) -> list[Leaf]:
                if year is None:
                    return cands
                return [c for c in cands if c.year is None or c.year == year]

            cited_hits = [lf for sid in cites for lf in _match(by_source.get(sid, []), t, tol)]
            ok = in_period(cited_hits)
            if ok:
                best = _best(ok, claim[max(0, m.start() - 60):m.start()], year)
                rec["matched"] = {"source": best.source, "path": best.path, "value": best.value, "year": best.year}
            else:
                elsewhere = in_period(_match(leaves, t, tol))
                if cited_hits:
                    yrs = sorted({c.year for c in cited_hits if c.year})
                    rec["status"], rec["reason"] = "wrong_period", (
                        f"matches {', '.join(f'FY{y}' for y in yrs)} in {', '.join(sorted({c.source for c in cited_hits}))}, not FY{year}")
                elif not cites:
                    rec["status"] = "uncited"
                    rec["reason"] = ("no source is cited for this sentence" +
                                     (f"; the value appears in {elsewhere[0].source} ({labels.get(elsewhere[0].source)})" if elsewhere else ""))
                elif elsewhere:
                    rec["status"], rec["reason"] = "wrong_source", (
                        f"not in the cited {', '.join(sorted(cites))}; the value appears in {elsewhere[0].source} ({labels.get(elsewhere[0].source)})")
                else:
                    rec["status"] = "unmatched"
                    dec_half = 0.5 * 10 ** -(len(num.split(".")[1]) if "." in num else 0)
                    pool = [x for sid in cites for x in by_source.get(sid, [])]
                    alt = next((hit[0] for v, at, u in _alternatives(raw, dec_half) if u != ulabel
                                for hit in [_match(pool, v, at)] if hit), None)
                    rec["reason"] = (f"no value in {', '.join(sorted(cites))} matches {rec['text']}"
                                     + (f"; the same digits appear with a different unit ({alt.path} = {alt.value:g}), check the unit" if alt else ""))
            details.append(rec)

    bad = [d for d in details if d["status"] != "verified"]
    return {
        "numbers_checked": len(details),
        "verified": len(details) - len(bad),
        "unverified": sorted({d["text"] for d in bad}),
        "issues": [{k: d[k] for k in ("text", "status", "reason", "cited", "year")} for d in bad],
        "details": details,
        "unsupported_claims": unsupported,
        "method": ("Each number is matched, in the unit it is written in and to the precision it is shown, against the "
                   "sources cited in the same sentence, bullet or table; a number tied to a fiscal year must match that "
                   "year. Sentences about guidance, management commentary, consensus or news are flagged, because the "
                   "retrieved data cannot support them."),
    }
