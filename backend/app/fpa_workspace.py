"""FP&A workspace: the fictional demo company, uploaded datasets, driver defaults and management-report exports."""
from __future__ import annotations

import datetime as dt
import io
from functools import lru_cache

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import FpaDataset, owned
from .finance import fpa

DEMO_ID = "demo"
DEMO_NAME = "Lumen Ridge Software"
DEMO_UNITS = "$000"
DEMO_NOTE = ("Fictional B2B software company. Every figure is synthetic, generated with a fixed random seed to "
             "illustrate budget vs actual analysis; it is not a real company's data.")
MAX_BYTES = 5 * 1024 * 1024
SERVICES_SEASON = [0.8, 0.9, 1.1, 1.0, 1.0, 1.05, 0.85, 0.8, 1.1, 1.15, 1.1, 0.95]
# name: (headcount at 1 Jan, budgeted hires/month, actual hires/month, annual loaded cost per FTE $000, non-personnel $000/month)
DEPTS = {
    "Sales": (38, 1.0, 0.75, 165.0, 95.0),
    "Marketing": (14, 0.5, 0.5, 150.0, 210.0),
    "Research & Development": (52, 1.5, 0.9, 190.0, 120.0),
    "Customer Success": (22, 0.5, 0.6, 120.0, 30.0),
    "General & Administrative": (19, 0.25, 0.25, 175.0, 185.0),
}
MKT_EVENTS = {2: 90.0, 8: 120.0, 9: 60.0}     # budgeted event spend by month index


@lru_cache(maxsize=1)
def demo_rows() -> pd.DataFrame:
    """FY2026 budget for all 12 months and actuals for January to November (the demo 'as of' date is mid-December)."""
    rng = np.random.default_rng(2026)
    months = [f"2026-{m:02d}" for m in range(1, 13)]
    n_act = 11
    rows: list[tuple] = []

    def add(m, sc, cat, dep, li, amt):
        rows.append((m, sc, cat, dep, li, round(float(amt), 1)))

    for sc in ("Budget", "Actual"):
        c = 1180.0
        hc = {d: float(v[0]) for d, v in DEPTS.items()}
        for t, m in enumerate(months):
            if sc == "Actual" and t >= n_act:
                break
            if sc == "Budget":
                new, churn_rate, arpu = 46.0, 0.012, 2.65 * 1.004 ** t
                churned = c * churn_rate
            else:
                phase = 1.02 if t < 3 else 0.82 if t < 6 else 0.92 if t < 9 else 1.05
                new = float(round(46 * phase * (1 + rng.normal(0, 0.06))))
                churned = float(round(c * (0.0135 + rng.normal(0, 0.0012))))
                arpu = 2.65 * 1.004 ** t * 1.025 * (1 + rng.normal(0, 0.005))
            prev = c
            c = c + new - churned
            if sc == "Budget":
                new, churned = round(new, 1), round(churned, 1)
            sub = (prev + c) / 2 * arpu
            services = sub * 0.09 * SERVICES_SEASON[t] * (1 if sc == "Budget" else 0.93 * (1 + rng.normal(0, 0.08)))
            hosting = sub * (0.14 if sc == "Budget" else (0.165 if 5 <= t <= 7 else 0.153))
            delivery = 0.65 * services + 45 + (0 if sc == "Budget" else rng.normal(0, 4))
            add(m, sc, "Revenue", "", "Subscription", sub)
            add(m, sc, "Revenue", "", "Professional services", services)
            add(m, sc, "COGS", "", "Hosting & infrastructure", hosting)
            add(m, sc, "COGS", "", "Services delivery", delivery)
            add(m, sc, "KPI", "", "Customers", round(c, 1) if sc == "Budget" else c)
            add(m, sc, "KPI", "", "New customers", new)
            add(m, sc, "KPI", "", "Churned customers", churned)
            for d, (h0, hire_b, hire_a, cost, nonp) in DEPTS.items():
                if sc == "Budget":
                    h = h0 + round(hire_b * (t + 1))
                    pers = (hc[d] + h) / 2 * cost / 12
                    other = nonp + (MKT_EVENTS.get(t, 0.0) if d == "Marketing" else 0.0)
                else:
                    h = h0 + round(hire_a * (t + 1) + rng.normal(0, 0.4))
                    pers = (hc[d] + h) / 2 * cost * 1.02 / 12 * (1 + rng.normal(0, 0.01))
                    other = nonp * (1 + rng.normal(0, 0.07)) + (MKT_EVENTS.get(t, 0.0) if d == "Marketing" else 0.0)
                    if d == "Marketing" and t == 8:
                        other += 120.0                      # conference overran its budget
                    if d == "General & Administrative" and t == 3:
                        other += 60.0                       # one-off legal fees
                hc[d] = h
                add(m, sc, "Headcount", d, "FTE", h)
                add(m, sc, "Opex", d, "Personnel", pers)
                add(m, sc, "Opex", d, "Programs & other", other)
    df = pd.DataFrame(rows, columns=["month", "scenario", "category", "department", "line_item", "amount"])
    return df


def _meta_demo() -> dict:
    return {"id": DEMO_ID, "name": DEMO_NAME, "units": DEMO_UNITS, "is_demo": True, "note": DEMO_NOTE, "filename": None,
            "rows": len(demo_rows()), "created_at": None}


def _meta(r: FpaDataset) -> dict:
    return {"id": str(r.id), "name": r.name, "units": r.units, "is_demo": False, "note": f"Uploaded from {r.filename}",
            "filename": r.filename, "rows": r.row_count, "created_at": r.created_at.isoformat()}


def list_datasets(s: Session, owner: int | None = None) -> list[dict]:
    return [_meta_demo()] + [_meta(r) for r in s.scalars(select(FpaDataset).where(owned(FpaDataset, owner)).order_by(FpaDataset.id))]


def _get(s: Session, dataset_id: str, owner: int | None) -> FpaDataset:
    try:
        r = s.get(FpaDataset, int(dataset_id))
    except ValueError:
        r = None
    if r is None or r.owner_id != owner:
        raise LookupError(f"No dataset {dataset_id}.")
    return r


def load(s: Session, dataset_id: str, owner: int | None = None) -> tuple[fpa.Book, dict]:
    if dataset_id == DEMO_ID:
        return fpa.Book(demo_rows()), _meta_demo()
    r = _get(s, dataset_id, owner)
    return fpa.Book(pd.DataFrame(r.rows)), _meta(r)


def create(s: Session, name: str, units: str, filename: str, content: bytes, owner: int | None = None) -> dict:
    if len(content) > MAX_BYTES:
        raise ValueError("The file is larger than 5 MB.")
    rows, warnings = fpa.parse_table(fpa.read_upload(filename, content))
    fpa.Book(rows)   # fail now, not on first view, if the structure is unusable
    rec = FpaDataset(owner_id=owner, name=(name.strip() or filename)[:120], units=(units.strip() or "$")[:12], filename=filename[:200],
                     rows=rows.to_dict(orient="records"), row_count=len(rows))
    s.add(rec)
    s.commit()
    return {**_meta(rec), "warnings": warnings}


def delete(s: Session, dataset_id: str, owner: int | None = None) -> None:
    if dataset_id == DEMO_ID:
        raise ValueError("The demo dataset cannot be deleted.")
    s.delete(_get(s, dataset_id, owner))
    s.commit()


def template_csv() -> str:
    """The upload template: the column layout with a few illustrative rows from the fictional demo company."""
    d = demo_rows()
    ex = pd.concat([d[(d["month"] == "2026-01") & (d["category"] == c)].head(2) for c in fpa.CATEGORIES])
    return ex.to_csv(index=False)


# --------------------------------------------------------------------------------------------- views
def overview(b: fpa.Book, meta: dict, month: str | None, period: str) -> dict:
    m = month or b.last_actual
    months = fpa.fiscal_months(b, m, period)
    vt = fpa.variance_table(b, months)
    return {"dataset": meta, "months": b.budget_months, "actual_months": b.actual_months, "last_actual": b.last_actual,
            "month": m, "period": period, "period_months": months, "variance": vt, "waterfall": fpa.waterfall(b, months),
            "commentary": fpa.commentary(vt), "departments": fpa.departments(b, months), "headcount": fpa.headcount(b),
            "volume_rate": fpa.volume_rate(b, months), "material_threshold": fpa.MATERIAL_SHARE * abs(vt["revenue_budget"]),
            "kpis": fpa.kpis(b), "statement": fpa.statement(b),
            "material_rule": f"Material: at least {fpa.MATERIAL_PCT:.0%} of budget and {fpa.MATERIAL_SHARE:.1%} of budgeted revenue for the period."}


def _clip(x, lo, hi):
    return float(min(hi, max(lo, x)))


def driver_defaults(b: fpa.Book, meta: dict) -> dict:
    act = b.frames["Actual"]
    last3 = list(act.index[-3:])
    last6 = list(act.index[-6:])
    n = len(act)
    rat: dict[str, str] = {}
    start = fpa._add_months(b.last_actual, 1)
    a = fpa.DriverAssumptions(start_month=start, months=12)
    cust = fpa._kpi(b, "Actual", "Customers")
    rec_key = fpa.recurring_key(b)
    if cust is not None and rec_key and b.last_actual in cust.index and n >= 4:
        a.revenue_mode = "customers"
        a.start_customers = float(cust[b.last_actual])
        new = fpa._kpi(b, "Actual", "New customers")
        ch = fpa._kpi(b, "Actual", "Churned customers")
        a.new_customers_per_month = float(new.reindex(last3).mean()) if new is not None else 0.0
        if ch is not None:
            prev = cust.shift(1)
            a.churn_monthly = _clip(float((ch / prev).reindex(last3).mean()), 0, 0.5)
        avg_c = (cust + cust.shift(1)) / 2
        arpu = (act[rec_key] / avg_c.reindex(act.index)).dropna()
        a.arpu_monthly = float(arpu.iloc[-1])
        if len(arpu) >= 6:
            g = (arpu.iloc[-3:].mean() / arpu.iloc[:3].mean()) ** (12 / (len(arpu) - 3)) - 1
            a.arpu_growth_annual = _clip(g, -0.2, 0.2)
        rec3 = act.loc[last3, rec_key].sum()
        a.other_revenue_pct = _clip((act.loc[last3, "total_revenue"].sum() - rec3) / rec3, 0, 5) if rec3 else 0.0
        rat.update({
            "start_customers": f"Customers at the end of {b.last_actual}.",
            "new_customers_per_month": f"Average new customers over the last three closed months ({', '.join(last3)}).",
            "churn_monthly": "Average churned customers ÷ opening customers over the last three closed months.",
            "arpu_monthly": f"{rec_key[4:]} revenue ÷ average customers in {b.last_actual}.",
            "arpu_growth_annual": "Annualized change in revenue per customer between the first and last three closed months.",
            "other_revenue_pct": "Non-recurring revenue as a share of recurring revenue over the last three closed months.",
        })
    else:
        a.revenue_mode = "growth"
        a.start_revenue_monthly = float(act.loc[last3, "total_revenue"].mean())
        if n >= 6:
            first = act["total_revenue"].iloc[:3].mean()
            a.revenue_growth_monthly = _clip((a.start_revenue_monthly / first) ** (1 / (n - 3)) - 1, -0.1, 0.1) if first > 0 else 0.0
        rat.update({"start_revenue_monthly": "Average monthly revenue over the last three closed months.",
                    "revenue_growth_monthly": "Compound monthly growth between the first and last three closed months.",
                    "mode": "The data has no Customers KPI with a recurring revenue line, so revenue is planned from growth."})
    rev3 = act.loc[last3, "total_revenue"].sum()
    a.cogs_pct = _clip(act.loc[last3, "total_cogs"].sum() / rev3, 0, 0.99) if rev3 else 0.0
    rat["cogs_pct"] = "Cost of revenue ÷ revenue over the last three closed months."
    hc = fpa._hc(b, "Actual")
    opex = b.rows[(b.rows["category"] == "Opex") & (b.rows["scenario"] == "Actual")]
    for d in b.departments:
        sub = opex[(opex["department"] == d) & opex["month"].isin(last3)]
        pers = float(sub[sub["line_item"].map(fpa._is_personnel)]["amount"].sum()) / len(last3)
        sub6 = opex[(opex["department"] == d) & opex["month"].isin(last6)]
        nonp = float(sub6[~sub6["line_item"].map(fpa._is_personnel)]["amount"].sum()) / len(last6)
        if d in hc.columns and hc[d].notna().any() and pers > 0:
            h = hc[d].dropna()
            hl = h.reindex(last3).mean()
            window = h.iloc[-7:]
            hires = max(0.0, (window.iloc[-1] - window.iloc[0]) / max(1, len(window) - 1)) + float(window.iloc[-1]) * 0.12 / 12
            dp = fpa.DeptPlan(d, float(h.iloc[-1]), round(float(hires), 2), 0.12, round(float(pers * 12 / hl), 1) if hl else 0.0, round(nonp, 1))
        else:
            dp = fpa.DeptPlan(d, 0.0, 0.0, 0.0, 0.0, round(pers + nonp, 1))
        a.departments.append(dp)
    rat.update({
        "headcount": f"Start from headcount at the end of {b.last_actual}. Hires replace 12% annual attrition (an assumption) plus the net "
                     "additions of the last six months.",
        "cost_per_fte": "Personnel cost over the last three closed months, annualized, ÷ average headcount.",
        "non_personnel": "Average non-personnel spending over the last six closed months (smooths one-off events), held flat.",
    })
    return {"assumptions": fpa.asdict(a), "rationale": rat, "scenarios": fpa.SCENARIO_DEFAULTS, "units": meta["units"],
            "is_demo": meta["is_demo"]}


# --------------------------------------------------------------------------------------------- exports
def report_data(b: fpa.Book, meta: dict, month: str | None) -> dict:
    m = month or b.last_actual
    out = overview(b, meta, m, "month")
    out["ytd"] = fpa.variance_table(b, fpa.fiscal_months(b, m, "ytd"))
    out["ytd_waterfall"] = fpa.waterfall(b, fpa.fiscal_months(b, m, "ytd"))
    out["forecast"] = fpa.rolling_forecast(b, "run_rate", 12, 3)
    out["generated_at"] = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    return out


def _month_name(m: str) -> str:
    return dt.date(int(m[:4]), int(m[5:]), 1).strftime("%B %Y")


def report_xlsx(b: fpa.Book, meta: dict, month: str | None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    from .reports.excel import BOLD, INPUT, LIGHT, THIN, _header, _title, _widths

    d = report_data(b, meta, month)
    u = meta["units"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    _title(ws, f"{meta['name']} - management report, {_month_name(d['month'])}", f"Amounts in {u} · generated {d['generated_at']}", meta["is_demo"])
    r = 5
    ws.cell(r, 1, "Commentary (what moved; explanations are for management to add)").font = BOLD
    for line in d["commentary"]:
        r += 1
        ws.cell(r, 1, line)
    r += 2
    _header(ws, r, ["KPI", "Actual", "Budget"])
    mi = d["months"].index(d["month"])
    for k in d["kpis"]["series"]:
        r += 1
        ws.cell(r, 1, k["label"])
        for j, key in enumerate(("actual", "budget")):
            c = ws.cell(r, 2 + j, k[key][mi])
            c.number_format = "0.0%" if k["unit"] == "pct" else "#,##0.00" if k["unit"] == "money_small" else "#,##0"
    _widths(ws, 60, 14, 3)

    def bva(title, vt):
        w = wb.create_sheet(title)
        _title(w, f"{title} - {meta['name']}", f"{', '.join([vt['months'][0], vt['months'][-1]]) if len(vt['months']) > 1 else vt['months'][0]} · {u}", meta["is_demo"])
        _header(w, 5, ["Line", "Actual", "Budget", "Variance", "Variance %", "Favorable?"])
        for i, row in enumerate(vt["rows"]):
            rr = 6 + i
            w.cell(rr, 1, ("    " if row["level"] == 0 else "") + row["label"])
            w.cell(rr, 2, round(row["actual"], 1)).number_format = "#,##0;(#,##0)"
            w.cell(rr, 3, round(row["budget"], 1)).number_format = "#,##0;(#,##0)"
            w.cell(rr, 4, f"=B{rr}-C{rr}").number_format = "#,##0;(#,##0)"
            w.cell(rr, 5, f'=IF(C{rr}=0,"",D{rr}/ABS(C{rr}))').number_format = "0.0%"
            sign = ">" if row["better"] == "higher" else "<"
            w.cell(rr, 6, f'=IF(D{rr}=0,"",IF(D{rr}{sign}0,"Favorable","Unfavorable"))')
            if row["level"]:
                for c in range(1, 7):
                    w.cell(rr, c).font = BOLD
                    w.cell(rr, c).border = THIN
            for c in (2, 3):
                w.cell(rr, c).font = Font(color=INPUT.color, bold=bool(row["level"]))
        _widths(w, 36, 14, 6)

    bva("Month BvA", d["variance"])
    bva("YTD BvA", d["ytd"])

    w = wb.create_sheet("P&L by month")
    _title(w, f"Monthly P&L - {meta['name']}", f"Actual where closed (through {d['last_actual']}), else budget · {u}", meta["is_demo"])
    mths = d["statement"]["months"]
    _header(w, 5, ["Line"] + [f"{m} {'A' if m <= d['last_actual'] else 'B'}" for m in mths] + ["Full year"])
    for i, ln in enumerate(d["statement"]["lines"]):
        rr = 6 + i
        w.cell(rr, 1, ln["label"])
        for j, m in enumerate(mths):
            v = ln["actual"][j] if ln["actual"][j] is not None else ln["budget"][j]
            c = w.cell(rr, 2 + j, round(v, 1))
            c.number_format = "#,##0;(#,##0)"
            if ln["actual"][j] is None:
                c.fill = LIGHT
        w.cell(rr, 2 + len(mths), f"=SUM(B{rr}:{get_column_letter(1 + len(mths))}{rr})").number_format = "#,##0;(#,##0)"
        if ln["level"]:
            for c in range(1, len(mths) + 3):
                w.cell(rr, c).font = BOLD
    _widths(w, 30, 11, len(mths) + 1)

    w = wb.create_sheet("Departments")
    _title(w, f"Department spending, YTD through {d['month']}", u, meta["is_demo"])
    _header(w, 5, ["Department / line", "Actual", "Budget", "Variance", "Headcount (actual)", "Headcount (budget)", "Cost per FTE"])
    rr = 6
    for dep in fpa.departments(b, d["ytd"]["months"]):
        vals = [dep["department"], dep["actual"], dep["budget"], dep["variance"], dep["headcount_actual"], dep["headcount_budget"], dep["cost_per_fte"]]
        for j, v in enumerate(vals):
            c = w.cell(rr, 1 + j, v if not isinstance(v, float) else round(v, 1))
            c.font = BOLD
            c.number_format = "#,##0;(#,##0)"
        rr += 1
        for it in dep["items"]:
            for j, v in enumerate(["    " + it["line_item"], it["actual"], it["budget"], it["variance"]]):
                w.cell(rr, 1 + j, v if not isinstance(v, float) else round(v, 1)).number_format = "#,##0;(#,##0)"
            rr += 1
    _widths(w, 34, 16, 7)

    fc = d["forecast"]
    w = wb.create_sheet("Forecast")
    _title(w, "Rolling 12-month forecast", f"Method: {fc['description']} · {u}", meta["is_demo"])
    _header(w, 5, ["Line"] + fc["months"] + ["FY outlook", "FY budget", "Outlook vs budget"])
    for i, ln in enumerate(fc["lines"]):
        rr = 6 + i
        w.cell(rr, 1, ln["label"])
        for j, v in enumerate(ln["forecast"]):
            w.cell(rr, 2 + j, round(v, 1)).number_format = "#,##0;(#,##0)"
        k = 2 + len(fc["months"])
        for j, v in enumerate([ln["full_year_outlook"], ln["full_year_budget"], ln["outlook_vs_budget"]]):
            w.cell(rr, k + j, None if v is None else round(v, 1)).number_format = "#,##0;(#,##0)"
        if ln["level"]:
            for c in range(1, k + 3):
                w.cell(rr, c).font = BOLD
    _widths(w, 30, 11, len(fc["months"]) + 4)

    w = wb.create_sheet("Data")
    _header(w, 1, ["month", "scenario", "category", "department", "line_item", "amount"])
    for i, row in enumerate(b.rows.itertuples(index=False), start=2):
        for j, v in enumerate(row):
            w.cell(i, 1 + j, v)
    _widths(w, 10, 18, 6)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def report_pdf(b: fpa.Book, meta: dict, month: str | None) -> bytes:
    import matplotlib.pyplot as plt
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    from .reports.pdf import BANNER, BODY, H1, H2, MPL_GREY, MPL_NAVY, SMALL, _fig_to_image, _footer, _header, _table

    d = report_data(b, meta, month)
    u = meta["units"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.6 * inch, rightMargin=0.6 * inch, topMargin=0.85 * inch,
                            bottomMargin=0.7 * inch, title=f"CapitalLens - {meta['name']} management report", author="CapitalLens")
    s: list = [Paragraph(f"{meta['name']} - management report", H1),
               Paragraph(f"{_month_name(d['month'])} and year to date · amounts in {u} · generated {d['generated_at']}", SMALL)]
    if meta["is_demo"]:
        s += [Spacer(1, 4), Paragraph("DEMONSTRATION DATA - " + DEMO_NOTE, BANNER)]
    s += [Spacer(1, 6), Paragraph("Summary", H2)]
    s += [Paragraph(x, BODY) for x in d["commentary"]]
    s.append(Paragraph("These statements describe what moved against budget; the reasons are for management to add.", SMALL))

    mi = d["months"].index(d["month"])
    kp = [["KPI", "Actual", "Budget"]]
    for k in d["kpis"]["series"]:
        f = (lambda v: "n/a" if v is None else f"{v:.1%}") if k["unit"] == "pct" else (lambda v: "n/a" if v is None else f"{v:,.2f}") if k["unit"] == "money_small" else (lambda v: "n/a" if v is None else f"{v:,.0f}")
        kp.append([k["label"], f(k["actual"][mi]), f(k["budget"][mi])])
    s += [Paragraph(f"Key indicators, {_month_name(d['month'])}", H2), _table(kp, [3.2 * inch, 1.2 * inch, 1.2 * inch])]

    def fmt(v):
        return "" if v is None else f"({abs(v):,.0f})" if v < 0 else f"{v:,.0f}"

    rows = [["", "Month actual", "Budget", "Var.", "YTD actual", "Budget", "Var.", "YTD var. %"]]
    ytd = {r["key"]: r for r in d["ytd"]["rows"]}
    for r in d["variance"]["rows"]:
        y = ytd[r["key"]]
        rows.append([("  " if r["level"] == 0 else "") + r["label"], fmt(r["actual"]), fmt(r["budget"]), fmt(r["variance"]),
                     fmt(y["actual"]), fmt(y["budget"]), fmt(y["variance"]), "" if y["variance_pct"] is None else f"{y['variance_pct']:+.1%}"])
    s += [Paragraph("Budget vs actual", H2), _table(rows, [2.0 * inch] + [0.74 * inch] * 7)]

    wf = d["ytd_waterfall"]
    labels = ["Budget"] + [x["label"] for x in wf["steps"]] + ["Actual"]
    vals = [wf["start"]] + [x["value"] for x in wf["steps"]] + [wf["end"]]
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    run = wf["start"]
    for i, (lab, v) in enumerate(zip(labels, vals)):
        if i in (0, len(vals) - 1):
            ax.bar(i, v, color=MPL_NAVY, width=0.6)
        else:
            ax.bar(i, v, bottom=run, color="#059669" if v >= 0 else "#DC2626", width=0.6)
            run += v
    ax.set_xticks(range(len(labels)), [x if len(x) < 16 else x[:14] + "…" for x in labels], rotation=35, ha="right", fontsize=7)
    ax.tick_params(axis="y", labelsize=7)
    ax.axhline(0, color=MPL_GREY, linewidth=0.6)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.set_title(f"Year-to-date operating profit: budget to actual ({u})", fontsize=8.5)
    s += [Paragraph("Operating profit variance", H2), _fig_to_image(fig, 7.0)]

    fc = d["forecast"]
    op = next(x for x in fc["lines"] if x["key"] == "operating_profit")
    rv = next(x for x in fc["lines"] if x["key"] == "total_revenue")
    if op["full_year_outlook"] is not None:
        s += [Paragraph("Full-year outlook", H2), Paragraph(
            f"Year-to-date actuals plus a run-rate forecast for the remaining {len(fc['fiscal_year']['remaining'])} month(s) give full-year revenue "
            f"of {rv['full_year_outlook']:,.0f} (budget {rv['full_year_budget']:,.0f}) and operating profit of {op['full_year_outlook']:,.0f} "
            f"(budget {op['full_year_budget']:,.0f}). Method: {fc['description']}", BODY)]

    def page(c, dd):
        _header(c, dd, f"{meta['name']} · management report")
        _footer(c, dd, meta["is_demo"])
    doc.build(s, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
