"""FP&A engine: budget vs actual, variance analysis, rolling forecasts, driver-based planning and KPIs.

Data model: one long table, one row per month x scenario x line, with columns
    month (YYYY-MM) | scenario (Budget | Actual) | category | department | line_item | amount
Categories: Revenue, COGS and Opex are P&L lines (positive amounts); Headcount is FTEs at month end;
KPI rows carry operating metrics such as Customers, New customers and Churned customers.

Sign convention for variances: variance = actual - budget. A variance is favorable when it raises operating
profit: actual revenue above budget, or actual cost below budget. The "profit impact" of a line is its
variance for revenue and minus its variance for costs, so the impacts sum exactly from budget to actual
operating profit (the variance waterfall).
"""
from __future__ import annotations

import io
import math
import re
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

CATEGORIES = ("Revenue", "COGS", "Opex", "Headcount", "KPI")
PNL = ("Revenue", "COGS", "Opex")
MAX_ROWS = 50_000
MATERIAL_PCT = 0.05          # a variance is flagged as material above 5% of budget...
MATERIAL_SHARE = 0.005       # ...and above 0.5% of budgeted revenue for the period

_COL_ALIASES = {
    "line item": "line_item", "lineitem": "line_item", "account": "line_item", "item": "line_item", "line": "line_item",
    "dept": "department", "cost center": "department", "cost_centre": "department", "cost_center": "department",
    "value": "amount", "amt": "amount", "period": "month", "date": "month", "type": "scenario", "version": "scenario",
}
_SCEN = {"actual": "Actual", "actuals": "Actual", "act": "Actual", "budget": "Budget", "plan": "Budget", "bud": "Budget"}
_CAT = {
    "revenue": "Revenue", "revenues": "Revenue", "sales": "Revenue", "income": "Revenue",
    "cogs": "COGS", "cost of revenue": "COGS", "cost of goods sold": "COGS", "cost of sales": "COGS",
    "opex": "Opex", "operating expense": "Opex", "operating expenses": "Opex", "expense": "Opex", "expenses": "Opex",
    "headcount": "Headcount", "fte": "Headcount", "ftes": "Headcount", "kpi": "KPI", "metric": "KPI", "kpis": "KPI",
}
REQUIRED = ("month", "scenario", "category", "line_item", "amount")


# ------------------------------------------------------------------------------------------- parsing
def read_upload(filename: str, content: bytes) -> pd.DataFrame:
    """Read a CSV or Excel upload into a raw DataFrame (all columns as text)."""
    name = filename.lower()
    try:
        if name.endswith((".xlsx", ".xlsm")):
            return pd.read_excel(io.BytesIO(content), dtype=str, engine="openpyxl")
        if name.endswith(".csv") or name.endswith(".txt"):
            return pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig")
    except Exception as e:  # noqa: BLE001 - any parser error becomes a readable message
        raise ValueError(f"Could not read {filename}: {e}") from e
    raise ValueError("Upload a .csv or .xlsx file.")


def _amount(x) -> float | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    s = str(x).strip().replace(",", "").replace("$", "").replace(" ", "")
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _month(x) -> str | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    s = str(x).strip()
    if re.fullmatch(r"\d{4}-\d{1,2}", s):
        y, m = s.split("-")
        return f"{int(y):04d}-{int(m):02d}" if 1 <= int(m) <= 12 else None
    try:
        return pd.Timestamp(s).strftime("%Y-%m")
    except (ValueError, TypeError):
        return None


def parse_table(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Validate and normalize an upload. Raises ValueError listing the problems; returns (rows, warnings)."""
    if raw is None or raw.empty:
        raise ValueError("The file has no rows.")
    if len(raw) > MAX_ROWS:
        raise ValueError(f"The file has {len(raw):,} rows; the limit is {MAX_ROWS:,}.")
    cols = {}
    for c in raw.columns:
        k = str(c).strip().lower().replace("-", " ")
        k = _COL_ALIASES.get(k, k).replace(" ", "_")
        cols[c] = k
    df = raw.rename(columns=cols)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"Missing column(s): {', '.join(missing)}. Required: {', '.join(REQUIRED)} (department is optional).")
    if "department" not in df.columns:
        df["department"] = ""
    errors, warnings, out = [], [], []
    for i, r in enumerate(df.itertuples(index=False), start=2):     # row 1 is the header
        m, sc = _month(r.month), _SCEN.get(str(r.scenario).strip().lower())
        cat = _CAT.get(str(r.category).strip().lower())
        li = "" if pd.isna(r.line_item) else str(r.line_item).strip()
        dep = "" if pd.isna(r.department) else str(r.department).strip()
        amt = _amount(r.amount)
        bad = []
        if m is None:
            bad.append(f"month '{r.month}'")
        if sc is None:
            bad.append(f"scenario '{r.scenario}' (use Budget or Actual)")
        if cat is None:
            bad.append(f"category '{r.category}' (use {', '.join(CATEGORIES)})")
        if not li:
            bad.append("empty line_item")
        if amt is None:
            bad.append(f"amount '{r.amount}'")
        if bad:
            errors.append(f"Row {i}: " + "; ".join(bad))
            continue
        out.append((m, sc, cat, dep, li, amt))
    if errors:
        more = f" (and {len(errors) - 10} more)" if len(errors) > 10 else ""
        raise ValueError("Some rows could not be read: " + " | ".join(errors[:10]) + more)
    rows = pd.DataFrame(out, columns=["month", "scenario", "category", "department", "line_item", "amount"])
    cost = rows["category"].isin(["COGS", "Opex"])
    if cost.any() and (rows.loc[cost, "amount"] < 0).mean() > 0.5:
        rows.loc[cost, "amount"] = -rows.loc[cost, "amount"]
        warnings.append("Most costs were entered as negative numbers; their signs were flipped so costs are positive.")
    no_dept = (rows["category"] == "Opex") & (rows["department"] == "")
    if no_dept.any():
        rows.loc[no_dept, "department"] = "Unassigned"
        warnings.append(f"{int(no_dept.sum())} operating expense row(s) had no department and were grouped as 'Unassigned'.")
    hc_no_dept = (rows["category"] == "Headcount") & (rows["department"] == "")
    if hc_no_dept.any():
        rows.loc[hc_no_dept, "department"] = "Unassigned"
    keys = ["month", "scenario", "category", "department", "line_item"]
    dup = rows.duplicated(keys, keep=False)
    if dup.any():
        warnings.append(f"{int(dup.sum())} rows repeated the same month, scenario and line; they were added together.")
        rows = rows.groupby(keys, as_index=False)["amount"].sum()
    if not (rows["scenario"] == "Budget").any():
        raise ValueError("No Budget rows: the workspace compares actuals with a budget.")
    if not ((rows["scenario"] == "Actual") & rows["category"].isin(PNL)).any():
        raise ValueError("No Actual P&L rows (Revenue, COGS or Opex).")
    if not ((rows["category"] == "Revenue") & (rows["scenario"] == "Budget")).any():
        raise ValueError("The budget has no Revenue rows.")
    return rows.sort_values(keys).reset_index(drop=True), warnings


# ------------------------------------------------------------------------------------------- structure
@dataclass
class Line:
    key: str
    label: str
    kind: str          # revenue | cogs | opex | subtotal
    better: str        # higher | lower
    level: int = 0     # 0 detail, 1 subtotal, 2 key total


class Book:
    """A parsed dataset with its line structure and monthly frames per scenario."""

    def __init__(self, rows: pd.DataFrame):
        self.rows = rows
        pnl = rows[rows["category"].isin(PNL)]
        self.revenue_items = sorted(pnl.loc[pnl["category"] == "Revenue", "line_item"].unique())
        self.cogs_items = sorted(pnl.loc[pnl["category"] == "COGS", "line_item"].unique())
        self.departments = sorted(pnl.loc[pnl["category"] == "Opex", "department"].unique())
        self.budget_months = sorted(rows.loc[rows["scenario"] == "Budget", "month"].unique())
        self.actual_months = sorted(pnl.loc[pnl["scenario"] == "Actual", "month"].unique())
        self.last_actual = self.actual_months[-1]
        self.lines = (
            [Line(f"rev:{x}", x, "revenue", "higher") for x in self.revenue_items]
            + [Line("total_revenue", "Total revenue", "subtotal", "higher", 1)]
            + [Line(f"cogs:{x}", x, "cogs", "lower") for x in self.cogs_items]
            + [Line("total_cogs", "Total cost of revenue", "subtotal", "lower", 1)]
            + [Line("gross_profit", "Gross profit", "subtotal", "higher", 2)]
            + [Line(f"opex:{x}", x, "opex", "lower") for x in self.departments]
            + [Line("total_opex", "Total operating expenses", "subtotal", "lower", 1)]
            + [Line("operating_profit", "Operating profit", "subtotal", "higher", 2)]
        )
        self.detail_keys = [ln.key for ln in self.lines if ln.level == 0]
        self.frames = {s: self._frame(s) for s in ("Budget", "Actual")}

    def _frame(self, scenario: str) -> pd.DataFrame:
        r = self.rows[(self.rows["scenario"] == scenario) & self.rows["category"].isin(PNL)].copy()
        months = self.budget_months if scenario == "Budget" else self.actual_months
        r["key"] = np.where(r["category"] == "Revenue", "rev:" + r["line_item"],
                            np.where(r["category"] == "COGS", "cogs:" + r["line_item"], "opex:" + r["department"]))
        w = r.pivot_table(index="month", columns="key", values="amount", aggfunc="sum").reindex(index=months)
        w = w.reindex(columns=self.detail_keys).fillna(0.0)   # a line with no rows in a reported month had no activity
        return totals(w, self.detail_keys)


def totals(w: pd.DataFrame, detail: list[str]) -> pd.DataFrame:
    w = w.copy()
    rev = [k for k in detail if k.startswith("rev:")]
    cogs = [k for k in detail if k.startswith("cogs:")]
    opex = [k for k in detail if k.startswith("opex:")]
    w["total_revenue"] = w[rev].sum(axis=1)
    w["total_cogs"] = w[cogs].sum(axis=1) if cogs else 0.0
    w["gross_profit"] = w["total_revenue"] - w["total_cogs"]
    w["total_opex"] = w[opex].sum(axis=1) if opex else 0.0
    w["operating_profit"] = w["gross_profit"] - w["total_opex"]
    return w


def _val(x) -> float | None:
    return None if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else float(x)


def fiscal_months(b: Book, month: str, period: str) -> list[str]:
    if month not in b.actual_months:
        raise ValueError(f"{month} has no actuals; the latest closed month is {b.last_actual}.")
    if month not in b.budget_months:
        raise ValueError(f"{month} is outside the budget ({b.budget_months[0]} to {b.budget_months[-1]}).")
    if period == "month":
        return [month]
    if period == "ytd":
        return [m for m in b.budget_months if m <= month and m in b.actual_months]
    if period == "quarter":
        y, mm = map(int, month.split("-"))
        q0 = (mm - 1) // 3 * 3 + 1
        return [m for m in b.budget_months if m.startswith(f"{y:04d}-") and q0 <= int(m[5:]) <= mm and m in b.actual_months]
    raise ValueError("period must be month, quarter or ytd")


# ------------------------------------------------------------------------------------------- variances
def variance_table(b: Book, months: list[str]) -> dict:
    act = b.frames["Actual"].loc[months].sum()
    bud = b.frames["Budget"].loc[months].sum()
    rev_budget = float(bud["total_revenue"]) or 1.0
    rows = []
    for ln in b.lines:
        a, bu = float(act[ln.key]), float(bud[ln.key])
        var = a - bu
        impact = var if ln.better == "higher" else -var
        var_pct = var / abs(bu) if abs(bu) > 1e-9 else None
        rows.append({
            **asdict(ln), "actual": a, "budget": bu, "variance": var, "variance_pct": var_pct, "profit_impact": impact,
            "favorable": None if abs(var) < 1e-9 else impact > 0,
            "material": bool(var_pct is not None and abs(var_pct) >= MATERIAL_PCT and abs(var) >= MATERIAL_SHARE * abs(rev_budget)),
        })
    return {"months": months, "rows": rows, "revenue_budget": float(bud["total_revenue"])}


def waterfall(b: Book, months: list[str]) -> dict:
    """Budget operating profit -> profit impact of each revenue line, cost-of-revenue line and department -> actual."""
    vt = {r["key"]: r for r in variance_table(b, months)["rows"]}
    steps = [{"key": k, "label": vt[k]["label"], "kind": vt[k]["kind"], "value": vt[k]["profit_impact"]} for k in b.detail_keys]
    start, end = vt["operating_profit"]["budget"], vt["operating_profit"]["actual"]
    return {"start": start, "end": end, "steps": steps, "ties": abs(start + sum(s["value"] for s in steps) - end) < 1e-6 * max(1.0, abs(end))}


def commentary(vt: dict, n: int = 3) -> list[str]:
    """Factual statements about the largest variances. They say what moved, not why: that is for management to add."""
    det = [r for r in vt["rows"] if r["level"] == 0 and abs(r["variance"]) > 1e-9]
    fav = sorted([r for r in det if r["favorable"]], key=lambda r: -r["profit_impact"])[:n]
    unf = sorted([r for r in det if r["favorable"] is False], key=lambda r: r["profit_impact"])[:n]
    op = next(r for r in vt["rows"] if r["key"] == "operating_profit")
    rev = next(r for r in vt["rows"] if r["key"] == "total_revenue")

    def say(r):
        what = {"revenue": "revenue", "cogs": "cost of revenue", "opex": "department spending"}[r["kind"]]
        dirn = "above" if r["variance"] > 0 else "below"
        p = f" ({abs(r['variance_pct']):.1%})" if r["variance_pct"] is not None else ""
        return f"{r['label']} {what} was {abs(r['variance']):,.0f}{p} {dirn} budget"

    out = [f"Operating profit was {op['actual']:,.0f} against a budget of {op['budget']:,.0f}, "
           f"{'a favorable' if op['variance'] >= 0 else 'an unfavorable'} variance of {abs(op['variance']):,.0f}; revenue was "
           f"{abs(rev['variance']):,.0f} {'above' if rev['variance'] >= 0 else 'below'} budget."]
    if fav:
        out.append("Largest favorable: " + "; ".join(say(r) for r in fav) + ".")
    if unf:
        out.append("Largest unfavorable: " + "; ".join(say(r) for r in unf) + ".")
    return out


# ------------------------------------------------------------------------------------------- departments, headcount, KPIs
def _hc(b: Book, scenario: str) -> pd.DataFrame:
    r = b.rows[(b.rows["category"] == "Headcount") & (b.rows["scenario"] == scenario)]
    if r.empty:
        return pd.DataFrame()
    return r.pivot_table(index="month", columns="department", values="amount", aggfunc="sum")


def _kpi(b: Book, scenario: str, name: str) -> pd.Series | None:
    r = b.rows[(b.rows["category"] == "KPI") & (b.rows["scenario"] == scenario) & (b.rows["line_item"].str.lower() == name.lower())]
    return None if r.empty else r.groupby("month")["amount"].sum()


def _is_personnel(item: str) -> bool:
    return bool(re.search(r"personnel|salar|wage|payroll|compensation|people|benefit", item, re.I))


def departments(b: Book, months: list[str]) -> list[dict]:
    opex = b.rows[(b.rows["category"] == "Opex") & b.rows["month"].isin(months)]
    hc_a, hc_b = _hc(b, "Actual"), _hc(b, "Budget")
    last = months[-1]
    out = []
    for d in b.departments:
        sub = opex[opex["department"] == d]
        items = []
        for li in sorted(sub["line_item"].unique()):
            a = float(sub[(sub["scenario"] == "Actual") & (sub["line_item"] == li)]["amount"].sum())
            bu = float(sub[(sub["scenario"] == "Budget") & (sub["line_item"] == li)]["amount"].sum())
            items.append({"line_item": li, "actual": a, "budget": bu, "variance": a - bu,
                          "variance_pct": (a - bu) / bu if abs(bu) > 1e-9 else None, "personnel": _is_personnel(li)})
        a, bu = sum(i["actual"] for i in items), sum(i["budget"] for i in items)
        ha = _val(hc_a[d].get(last)) if d in hc_a.columns else None
        hb = _val(hc_b[d].get(last)) if d in hc_b.columns else None
        pers = [i for i in items if i["personnel"]]
        cost_per_fte = None
        if pers and d in hc_a.columns:
            avg_hc = hc_a[d].reindex(months).mean()
            if avg_hc and not math.isnan(avg_hc) and avg_hc > 0:
                cost_per_fte = sum(i["actual"] for i in pers) / avg_hc * 12 / len(months)
        out.append({
            "department": d, "actual": a, "budget": bu, "variance": a - bu, "variance_pct": (a - bu) / bu if abs(bu) > 1e-9 else None,
            "favorable": None if abs(a - bu) < 1e-9 else a < bu, "items": items,
            "headcount_actual": ha, "headcount_budget": hb, "cost_per_fte": cost_per_fte,
            "monthly_actual": [_val(b.frames["Actual"][f"opex:{d}"].get(m)) for m in b.budget_months],
            "monthly_budget": [_val(b.frames["Budget"][f"opex:{d}"].get(m)) for m in b.budget_months],
        })
    return out


def headcount(b: Book) -> dict:
    hc_a, hc_b = _hc(b, "Actual"), _hc(b, "Budget")
    if hc_a.empty and hc_b.empty:
        return {"available": False, "departments": [], "months": b.budget_months}
    deps = sorted(set(hc_a.columns) | set(hc_b.columns))
    months = b.budget_months
    return {"available": True, "months": months, "departments": [
        {"department": d,
         "actual": [_val(hc_a[d].get(m)) if d in hc_a.columns and m in b.actual_months else None for m in months],
         "budget": [_val(hc_b[d].get(m)) if d in hc_b.columns else None for m in months]} for d in deps]}


def kpis(b: Book) -> dict:
    """Monthly KPIs for budget and actual. A KPI whose inputs are missing is None, never zero."""
    months = b.budget_months
    out = {"months": months, "series": []}

    def add(key, label, unit, better, f):
        series = {}
        for s in ("Budget", "Actual"):
            vals = []
            for m in months:
                if s == "Actual" and m not in b.actual_months:
                    vals.append(None)
                    continue
                try:
                    vals.append(_val(f(s, m)))
                except (KeyError, ZeroDivisionError, TypeError):
                    vals.append(None)
            series[s.lower()] = vals
        if any(v is not None for v in series["actual"] + series["budget"]):
            out["series"].append({"key": key, "label": label, "unit": unit, "better": better, **series})

    fr = b.frames

    def hc_total(s, m):
        h = _hc(b, s)
        return float(h.loc[m].sum()) if not h.empty and m in h.index else None

    def kpi(s, m, name):
        k = _kpi(b, s, name)
        return None if k is None or m not in k.index else float(k[m])

    rec_key = recurring_key(b)
    add("revenue", "Revenue", "money", "higher", lambda s, m: fr[s].loc[m, "total_revenue"])
    add("gross_margin", "Gross margin", "pct", "higher", lambda s, m: fr[s].loc[m, "gross_profit"] / fr[s].loc[m, "total_revenue"])
    add("operating_margin", "Operating margin", "pct", "higher", lambda s, m: fr[s].loc[m, "operating_profit"] / fr[s].loc[m, "total_revenue"])
    add("opex_ratio", "Opex % of revenue", "pct", "lower", lambda s, m: fr[s].loc[m, "total_opex"] / fr[s].loc[m, "total_revenue"])
    add("headcount", "Headcount (FTE)", "count", "none", hc_total)
    add("revenue_per_fte", "Revenue per FTE, annualized", "money", "higher",
        lambda s, m: fr[s].loc[m, "total_revenue"] * 12 / hc_total(s, m) if hc_total(s, m) else None)
    add("customers", "Customers", "count", "higher", lambda s, m: kpi(s, m, "Customers"))
    if rec_key:
        def arpu(s, m):
            avg = _avg_customers(b, s, m)
            return fr[s].loc[m, rec_key] / avg if avg else None
        add("arpu", "Recurring revenue per customer (monthly)", "money_small", "higher", arpu)

    def churn(s, m):
        ch, i = kpi(s, m, "Churned customers"), months.index(m)
        prev = kpi(s, months[i - 1], "Customers") if i > 0 else None
        if ch is None:
            return None
        if prev is None:
            c, new = kpi(s, m, "Customers"), kpi(s, m, "New customers")
            prev = c - (new or 0) + ch if c is not None else None
        return ch / prev if prev else None
    add("churn", "Customer churn (monthly)", "pct", "lower", churn)
    return out


def recurring_key(b: Book) -> str | None:
    """The revenue line that customers x ARPU explains: the first line named like subscription or recurring revenue."""
    return next((f"rev:{x}" for x in b.revenue_items if re.search(r"subscri|recurring|saas|licen", x, re.I)), None)


def _avg_customers(b: Book, scenario: str, m: str) -> float | None:
    """Average customers in a month: (opening + closing) / 2, where opening is the prior month's closing count.
    With no prior month in the data, the closing count alone."""
    k = _kpi(b, scenario, "Customers")
    if k is None or m not in k.index or _val(k[m]) is None:
        return None
    prev = _add_months(m, -1)
    return (float(k[m]) + float(k[prev])) / 2 if prev in k.index and _val(k[prev]) is not None else float(k[m])


def _split(aq: float, bq: float, actual: float, budget: float, better: str) -> dict:
    ar, br = actual / aq, budget / bq
    volume, rate = (aq - bq) * br, (ar - br) * aq
    sign = 1 if better == "higher" else -1
    return {"actual_qty": aq, "budget_qty": bq, "actual_rate": ar, "budget_rate": br, "actual": actual, "budget": budget,
            "variance": actual - budget, "volume_effect": volume, "rate_effect": rate,
            "volume_profit_impact": sign * volume, "rate_profit_impact": sign * rate,
            "ties": abs(volume + rate - (actual - budget)) <= 1e-6 * max(1.0, abs(actual), abs(budget))}


VOLUME_RATE_CONVENTION = (
    "Volume effect = (actual quantity - budget quantity) x budget rate. Rate effect = (actual rate - budget rate) x "
    "actual quantity. The two add up exactly to the variance. Some analysts report a third, joint term "
    "(change in quantity x change in rate) separately; here it sits inside the rate effect.")


def volume_rate(b: Book, months: list[str]) -> dict:
    """Split two variances into a quantity part and a rate part.

    * Recurring revenue = customer-months x revenue per customer-month (ARPU).
    * Personnel cost, per department = FTE-months x cost per FTE-month (month-end headcount).

    Returns None for a block whose inputs are missing in either scenario, with the reason."""
    out: dict = {"convention": VOLUME_RATE_CONVENTION, "months": months, "revenue": None, "personnel": None,
                 "revenue_note": None, "personnel_note": None}
    rec = recurring_key(b)
    qty = {s: [_avg_customers(b, s, m) for m in months] for s in ("Actual", "Budget")}
    if rec is None:
        out["revenue_note"] = "No subscription or recurring revenue line to explain with customers x ARPU."
    elif any(q is None for s in qty for q in qty[s]):
        out["revenue_note"] = "Customers KPI rows are missing for budget or actual in this period."
    else:
        aq, bq = sum(qty["Actual"]), sum(qty["Budget"])
        act, bud = (float(b.frames[s].loc[months, rec].sum()) for s in ("Actual", "Budget"))
        if aq > 0 and bq > 0:
            out["revenue"] = {"line": rec[4:], "quantity": "customer-months", "rate": "revenue per customer-month (ARPU)",
                              **_split(aq, bq, act, bud, "higher")}
        else:
            out["revenue_note"] = "Customer counts are zero, so ARPU is undefined."

    hc = {s: _hc(b, s) for s in ("Actual", "Budget")}
    opex = b.rows[(b.rows["category"] == "Opex") & b.rows["month"].isin(months)]
    pers = opex[opex["line_item"].map(_is_personnel)]
    deps = []
    for d in b.departments:
        if any(hc[s].empty or d not in hc[s].columns for s in hc):
            continue
        fte = {s: hc[s][d].reindex(months) for s in hc}
        if any(fte[s].isna().any() or fte[s].sum() <= 0 for s in fte):
            continue
        cost = {s: float(pers[(pers["department"] == d) & (pers["scenario"] == s)]["amount"].sum()) for s in hc}
        if cost["Actual"] == 0 and cost["Budget"] == 0:
            continue
        deps.append({"department": d, **_split(float(fte["Actual"].sum()), float(fte["Budget"].sum()), cost["Actual"], cost["Budget"], "lower")})
    if deps:
        # The total adds the department effects, so the table sums down. Splitting the blended total instead
        # would put a department-mix term (heads moving between cheaper and dearer teams) into the rate effect.
        tq = {k: sum(x[k] for x in deps) for k in ("actual_qty", "budget_qty", "actual", "budget")}
        total = _split(tq["actual_qty"], tq["budget_qty"], tq["actual"], tq["budget"], "lower")
        total["blended_volume_effect"], total["blended_rate_effect"] = total["volume_effect"], total["rate_effect"]
        for k in ("volume_effect", "rate_effect", "volume_profit_impact", "rate_profit_impact"):
            total[k] = sum(x[k] for x in deps)
        # Mix: how much of the department volume effects comes from heads sitting in dearer or cheaper teams
        # than the budget's blend. Zero when every department has the same budget cost per FTE.
        total["mix_effect"] = total["volume_effect"] - total["blended_volume_effect"]
        out["personnel"] = {"quantity": "FTE-months", "rate": "personnel cost per FTE-month", "total": total, "departments": deps,
                            "lines": sorted(set(pers["line_item"]))}
    else:
        out["personnel_note"] = "Needs Headcount rows and a personnel cost line (salaries, payroll, personnel) in both budget and actual."
    return out


def statement(b: Book) -> dict:
    """Monthly P&L: actual where the month is closed, budget for every month."""
    return {"months": b.budget_months, "last_actual": b.last_actual, "lines": [
        {**asdict(ln),
         "actual": [_val(b.frames["Actual"][ln.key].get(m)) if m in b.actual_months else None for m in b.budget_months],
         "budget": [_val(b.frames["Budget"][ln.key].get(m)) for m in b.budget_months]} for ln in b.lines]}


# ------------------------------------------------------------------------------------------- rolling forecast
METHODS = {
    "run_rate": "Average of the last N closed months, held flat.",
    "trend": "Least-squares line through the last N closed months (at least 6), extended; costs and revenue floored at zero.",
    "attainment": "Each month's budget scaled by the line's year-to-date actual / budget ratio.",
    "budget": "The remaining budget, unchanged.",
}


def _add_months(m: str, k: int) -> str:
    y, mm = map(int, m.split("-"))
    t = y * 12 + (mm - 1) + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _budget_for(b: Book, key: str, m: str) -> float:
    """Budget for a month; beyond the budget year, the same calendar month of the budget year (plan repeated)."""
    bf = b.frames["Budget"]
    if m in bf.index:
        return float(bf.at[m, key])
    same = [x for x in b.budget_months if x[5:] == m[5:]]
    return float(bf.at[same[-1], key]) if same else float(bf[key].mean())


def forecast_lines(b: Book, actual: pd.DataFrame, method: str, horizon: int, lookback: int) -> pd.DataFrame:
    """Forecast each detail line for `horizon` months after the last row of `actual`."""
    if method not in METHODS:
        raise ValueError(f"Unknown method {method}; use one of {', '.join(METHODS)}.")
    if not 1 <= lookback <= len(actual):
        raise ValueError(f"Look-back must be between 1 and {len(actual)} closed months.")
    if not 1 <= horizon <= 24:
        raise ValueError("Forecast 1 to 24 months ahead.")
    last = actual.index[-1]
    fmonths = [_add_months(last, k) for k in range(1, horizon + 1)]
    ytd = [m for m in actual.index if m in b.budget_months]
    out = pd.DataFrame(index=fmonths, columns=b.detail_keys, dtype=float)
    for key in b.detail_keys:
        y = actual[key].to_numpy(dtype=float)
        if method == "run_rate":
            out[key] = y[-lookback:].mean()
        elif method == "trend":
            n = min(len(y), max(lookback, 6))
            if n < 2:
                out[key] = y[-1]
            else:
                slope, icpt = np.polyfit(np.arange(n), y[-n:], 1)
                out[key] = np.maximum(0.0, icpt + slope * np.arange(n, n + horizon))
        elif method == "attainment":
            bud_ytd = float(b.frames["Budget"].loc[ytd, key].sum()) if ytd else 0.0
            act_ytd = float(actual.loc[ytd, key].sum()) if ytd else 0.0
            ratio = act_ytd / bud_ytd if abs(bud_ytd) > 1e-9 else 1.0
            out[key] = [_budget_for(b, key, m) * ratio for m in fmonths]
        else:
            out[key] = [_budget_for(b, key, m) for m in fmonths]
    return totals(out, b.detail_keys)


def rolling_forecast(b: Book, method: str = "run_rate", horizon: int = 12, lookback: int = 3) -> dict:
    act = b.frames["Actual"]
    fc = forecast_lines(b, act[b.detail_keys], method, horizon, lookback)
    fy_rest = [m for m in b.budget_months if m > b.last_actual]
    fy_closed = [m for m in b.budget_months if m <= b.last_actual and m in act.index]
    lines = []
    for ln in b.lines:
        ytd = float(act.loc[fy_closed, ln.key].sum()) if fy_closed else 0.0
        rest = float(fc.loc[[m for m in fy_rest if m in fc.index], ln.key].sum())
        missing = [m for m in fy_rest if m not in fc.index]
        fy_budget = float(b.frames["Budget"][ln.key].sum())
        outlook = ytd + rest if not missing else None
        lines.append({
            **asdict(ln), "forecast": [float(x) for x in fc[ln.key]],
            "ytd_actual": ytd, "rest_of_year": rest if not missing else None, "full_year_outlook": outlook, "full_year_budget": fy_budget,
            "outlook_vs_budget": None if outlook is None else outlook - fy_budget,
        })
    return {"method": method, "description": METHODS[method].replace("last N", f"last {lookback}"), "horizon": horizon, "lookback": lookback, "months": list(fc.index),
            "history_months": list(act.index), "history": {k: [float(x) for x in act[k]] for k in ("total_revenue", "total_opex", "operating_profit")},
            "budget_path": {k: [float(b.frames["Budget"].at[m, k]) if m in b.frames["Budget"].index else None
                                for m in list(act.index) + list(fc.index)] for k in ("total_revenue", "operating_profit")},
            "lines": lines, "fiscal_year": {"months": b.budget_months, "closed": fy_closed, "remaining": fy_rest},
            "accuracy": method_accuracy(b, lookback)}


def method_accuracy(b: Book, lookback: int = 3, holdout: int = 3) -> list[dict]:
    """Out-of-sample check: forecast the last `holdout` closed months from the months before them, for each method."""
    act = b.frames["Actual"]
    if len(act) < holdout + max(lookback, 2):
        return []
    train, test = act.iloc[:-holdout][b.detail_keys], act.iloc[-holdout:]
    res = []
    for m in METHODS:
        try:
            fc = forecast_lines(b, train, m, holdout, min(lookback, len(train)))
        except ValueError:
            continue
        rev_err = (fc["total_revenue"].to_numpy() - test["total_revenue"].to_numpy())
        opx_err = (fc["total_opex"].to_numpy() - test["total_opex"].to_numpy())
        op_err = (fc["operating_profit"].to_numpy() - test["operating_profit"].to_numpy())
        res.append({
            "method": m, "months": list(test.index),
            "revenue_mape": float(np.mean(np.abs(rev_err) / np.abs(test["total_revenue"].to_numpy()))) if test["total_revenue"].abs().min() > 0 else None,
            "opex_mape": float(np.mean(np.abs(opx_err) / np.abs(test["total_opex"].to_numpy()))) if test["total_opex"].abs().min() > 0 else None,
            "operating_profit_error_pct_revenue": (float(np.mean(np.abs(op_err)) / np.mean(np.abs(test["total_revenue"].to_numpy())))
                                                   if test["total_revenue"].abs().sum() > 0 else None),
        })
    return res


# ------------------------------------------------------------------------------------------- driver-based plan
@dataclass
class DeptPlan:
    name: str
    start_headcount: float
    hires_per_month: float
    attrition_annual: float = 0.12
    cost_per_fte: float = 0.0             # annual, fully loaded, in dataset units
    non_personnel_monthly: float = 0.0
    non_personnel_growth: float = 0.0     # annual


@dataclass
class DriverAssumptions:
    start_month: str
    months: int = 12
    revenue_mode: str = "customers"       # customers | growth
    start_customers: float = 0.0
    new_customers_per_month: float = 0.0
    churn_monthly: float = 0.0
    arpu_monthly: float = 0.0
    arpu_growth_annual: float = 0.0
    other_revenue_pct: float = 0.0        # other revenue as % of recurring
    start_revenue_monthly: float = 0.0    # growth mode
    revenue_growth_monthly: float = 0.0   # growth mode
    cogs_pct: float = 0.0                 # cost of revenue as % of revenue
    departments: list[DeptPlan] = field(default_factory=list)

    def __post_init__(self):
        self.departments = [d if isinstance(d, DeptPlan) else DeptPlan(**d) for d in self.departments]

    def validate(self) -> None:
        if not 1 <= self.months <= 36:
            raise ValueError("Plan 1 to 36 months.")
        if self.revenue_mode not in ("customers", "growth"):
            raise ValueError("Revenue mode must be customers or growth.")
        if not 0 <= self.churn_monthly < 1:
            raise ValueError("Monthly churn must be between 0% and 100%.")
        if not 0 <= self.cogs_pct < 1:
            raise ValueError("Cost of revenue must be between 0% and 100% of revenue.")
        for d in self.departments:
            if d.start_headcount < 0 or d.cost_per_fte < 0 or not 0 <= d.attrition_annual < 1:
                raise ValueError(f"{d.name}: headcount and cost must be non-negative and attrition below 100%.")
        if _month(self.start_month) is None:
            raise ValueError("start_month must be YYYY-MM.")


def driver_model(a: DriverAssumptions) -> dict:
    """Monthly plan from operating drivers.

    Customers:  C_t = C_{t-1} x (1 - churn) + new;  recurring revenue = average customers x ARPU_t,
                ARPU_t = ARPU x (1 + g)^(t/12);  other revenue = recurring x other %.
    Growth:     revenue_t = start x (1 + g)^t.
    Cost of revenue = revenue x COGS %.
    Headcount:  H_t = H_{t-1} x (1 - attrition / 12) + hires;  personnel cost = average H x cost per FTE / 12.
    Non-personnel = base x (1 + g)^(t/12).
    """
    a.validate()
    months = [_add_months(a.start_month, k) for k in range(a.months)]
    cust, rec, other, rev = [], [], [], []
    c = a.start_customers
    for t in range(a.months):
        if a.revenue_mode == "customers":
            prev = c
            c = c * (1 - a.churn_monthly) + a.new_customers_per_month
            arpu = a.arpu_monthly * (1 + a.arpu_growth_annual) ** ((t + 1) / 12)
            r = (prev + c) / 2 * arpu
            cust.append(c), rec.append(r), other.append(r * a.other_revenue_pct), rev.append(r * (1 + a.other_revenue_pct))
        else:
            r = a.start_revenue_monthly * (1 + a.revenue_growth_monthly) ** (t + 1)
            cust.append(None), rec.append(None), other.append(None), rev.append(r)
    cogs = [r * a.cogs_pct for r in rev]
    depts = []
    for d in a.departments:
        h, hcs, pers, nonp = d.start_headcount, [], [], []
        for t in range(a.months):
            prev = h
            h = h * (1 - d.attrition_annual / 12) + d.hires_per_month
            hcs.append(h)
            pers.append((prev + h) / 2 * d.cost_per_fte / 12)
            nonp.append(d.non_personnel_monthly * (1 + d.non_personnel_growth) ** ((t + 1) / 12))
        depts.append({"name": d.name, "headcount": hcs, "personnel": pers, "non_personnel": nonp,
                      "total": [p + n for p, n in zip(pers, nonp)]})
    opex = [sum(d["total"][t] for d in depts) for t in range(a.months)]
    hc = [sum(d["headcount"][t] for d in depts) for t in range(a.months)]
    gp = [r - c for r, c in zip(rev, cogs)]
    op = [g - o for g, o in zip(gp, opex)]
    tot_rev = sum(rev)
    has_hc = any(d.start_headcount > 0 or d.hires_per_month > 0 for d in a.departments)
    summary = {
        "revenue": tot_rev, "cogs": sum(cogs), "gross_profit": sum(gp), "opex": sum(opex), "operating_profit": sum(op),
        "gross_margin": sum(gp) / tot_rev if tot_rev else None, "operating_margin": sum(op) / tot_rev if tot_rev else None,
        "ending_headcount": hc[-1] if has_hc else None, "ending_customers": cust[-1],
        "exit_arr": (rec[-1] * 12) if rec[-1] is not None else rev[-1] * 12,
        "revenue_per_fte": tot_rev / (sum(hc) / len(hc)) * 12 / a.months if has_hc and sum(hc) > 0 else None,
    }
    return {"months": months, "customers": cust, "recurring_revenue": rec, "other_revenue": other, "revenue": rev, "cogs": cogs,
            "gross_profit": gp, "departments": depts, "opex": opex, "operating_profit": op, "headcount": hc if has_hc else None, "summary": summary,
            "assumptions": asdict(a)}


SCENARIO_DEFAULTS = {
    "upside": {"new_customers": 1.25, "churn": 0.8, "arpu_growth": 0.02, "revenue_growth": 0.005, "hiring": 1.1},
    "downside": {"new_customers": 0.7, "churn": 1.3, "arpu_growth": -0.02, "revenue_growth": -0.005, "hiring": 0.8},
}


def apply_scenario(a: DriverAssumptions, s: dict) -> DriverAssumptions:
    d = asdict(a)
    d["new_customers_per_month"] *= s.get("new_customers", 1.0)
    d["churn_monthly"] = min(0.99, d["churn_monthly"] * s.get("churn", 1.0))
    d["arpu_growth_annual"] += s.get("arpu_growth", 0.0)
    d["revenue_growth_monthly"] += s.get("revenue_growth", 0.0)
    for dp in d["departments"]:
        dp["hires_per_month"] *= s.get("hiring", 1.0)
    return DriverAssumptions(**d)


def scenario_analysis(a: DriverAssumptions, scenarios: dict | None = None) -> dict:
    sc = {"base": {}, **(scenarios or SCENARIO_DEFAULTS)}
    out = {}
    for name, s in sc.items():
        r = driver_model(apply_scenario(a, s))
        out[name] = {"levers": s, "summary": r["summary"], "revenue": r["revenue"], "operating_profit": r["operating_profit"]}
    return out
