"""Excel workbook export (openpyxl). The DCF sheet is built with live Excel formulas so the
model stays auditable and editable: change a blue input cell and every output recalculates."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# Brand palette shared with the web app and PDF.
NAVY = PatternFill("solid", fgColor="0D1522")
LIGHT = PatternFill("solid", fgColor="F5F7FA")
WARN = PatternFill("solid", fgColor="FEF3C7")
WHITE_BOLD = Font(color="FFFFFF", bold=True)
BOLD = Font(bold=True)
INPUT = Font(color="1D4ED8")          # banker convention: blue = hard-coded input
TITLE = Font(bold=True, size=14, color="0D1522")
THIN = Border(bottom=Side(style="thin", color="94A3B8"))
NUM, PCT, MULT, USD = "#,##0;(#,##0)", "0.0%", '0.0"x"', '"$"#,##0.00'


def _header(ws, row: int, values: list, start_col: int = 1) -> None:
    for i, v in enumerate(values):
        c = ws.cell(row=row, column=start_col + i, value=v)
        c.fill, c.font = NAVY, WHITE_BOLD
        c.alignment = Alignment(horizontal="center" if i else "left")


def _title(ws, text: str, sub: str, demo: bool) -> None:
    ws["A1"] = text; ws["A1"].font = TITLE
    ws["A2"] = sub; ws["A2"].font = Font(italic=True, color="5F6B7D")
    ws.sheet_properties.tabColor = "059669"
    ws.oddHeader.right.text = "CapitalLens"; ws.oddHeader.right.color = "059669"
    ws.oddFooter.left.text = "CapitalLens - educational analysis, not investment advice"; ws.oddFooter.right.text = "Page &P of &N"
    if demo:
        ws["A3"] = "DEMONSTRATION DATA - fictional company; all values are synthetic."
        ws["A3"].fill, ws["A3"].font = WARN, Font(bold=True, color="92400E")


def _widths(ws, first: int = 34, rest: int = 14, n: int = 12) -> None:
    ws.column_dimensions["A"].width = first
    for i in range(2, n + 2):
        ws.column_dimensions[get_column_letter(i)].width = rest


def _statement_sheet(wb, name: str, d: dict, stmt_key: str) -> None:
    f = d["research"]["financials"]
    ws = wb.create_sheet(name)
    _title(ws, f"{d['research']['profile']['name']} - {name}", f"{f['units']}. Source: {f['source']['name']}", d["is_demo"])
    _header(ws, 5, ["Line item"] + [f"FY{y}" for y in f["fiscal_years"]])
    ws.cell(row=6, column=1, value="Period end").font = Font(italic=True)
    for j, e in enumerate(f["period_ends"]):
        ws.cell(row=6, column=2 + j, value=e).font = Font(italic=True)
    for i, (k, vals) in enumerate(f[stmt_key].items()):
        r = 7 + i
        ws.cell(row=r, column=1, value=k.replace("_", " ").capitalize())
        for j, v in enumerate(vals):
            c = ws.cell(row=r, column=2 + j, value=v)
            c.number_format = '0.00' if k == "eps_diluted" else NUM
        if i % 2:
            for j in range(len(vals) + 1):
                ws.cell(row=r, column=1 + j).fill = LIGHT
    _widths(ws)
    ws.freeze_panes = "B7"


def _dcf_sheet(wb, d: dict) -> None:
    a, res = d["dcf_assumptions"], d["dcf"]
    n = len(a["revenue_growth"])
    ws = wb.create_sheet("DCF")
    _title(ws, f"{d['research']['profile']['name']} - Discounted cash flow model",
           "Blue cells are inputs; black cells are live formulas. USD millions except per share.", d["is_demo"])
    inputs = [("Base revenue (last FY)", a["base_revenue"], NUM), ("Tax rate", a["tax_rate"], PCT),
              ("Change in NWC, % of incremental revenue", a["nwc_pct"], PCT), ("WACC", a["wacc"], "0.00%"),
              ("Terminal growth", a["terminal_growth"], PCT), ("Exit EV/EBITDA multiple", a["exit_multiple"], MULT),
              ("Net debt", a["net_debt"], NUM), ("Diluted shares (millions)", a["shares_outstanding"], "#,##0.0"),
              ("Current share price", a["current_price"] or 0, USD),
              ('Terminal method ("perpetuity" or "exit_multiple")', a["terminal_method"], "@"),
              ("Mid-year convention (1 = yes)", 1 if a["mid_year"] else 0, "0")]
    _header(ws, 5, ["Assumptions", "Value"])
    for i, (label, val, fmt) in enumerate(inputs):
        ws.cell(row=6 + i, column=1, value=label)
        c = ws.cell(row=6 + i, column=2, value=val); c.font, c.number_format = INPUT, fmt
    B = {k: f"$B${6 + i}" for i, k in enumerate(["rev", "tax", "nwc", "wacc", "g", "mult", "netdebt", "shares", "price", "method", "mid"])}

    hr = 19
    cols = [get_column_letter(2 + j) for j in range(n + 1)]   # B = base year, C.. = projections
    _header(ws, hr, ["Projection", f"FY{a['base_year']}A"] + [f"FY{a['base_year'] + t}E" for t in range(1, n + 1)])
    drivers = [("Revenue growth", a["revenue_growth"], PCT), ("EBIT margin", a["ebit_margin"], PCT),
               ("D&A % of revenue", a["da_pct"], PCT), ("CapEx % of revenue", a["capex_pct"], PCT)]
    for i, (label, vals, fmt) in enumerate(drivers):
        r = hr + 1 + i
        ws.cell(row=r, column=1, value=label)
        for j, v in enumerate(vals):
            c = ws.cell(row=r, column=3 + j, value=v); c.font, c.number_format = INPUT, fmt
    R = {name: hr + 6 + i for i, name in enumerate(
        ["revenue", "ebit", "taxes", "nopat", "da", "capex", "nwc", "ufcf", "period", "df", "pv", "ebitda"])}
    labels = {"revenue": "Revenue", "ebit": "EBIT", "taxes": "Taxes on EBIT", "nopat": "NOPAT", "da": "+ D&A",
              "capex": "- Capital expenditures", "nwc": "- Change in NWC", "ufcf": "Unlevered free cash flow",
              "period": "Discount period (years)", "df": "Discount factor", "pv": "PV of UFCF", "ebitda": "EBITDA"}
    for k, r in R.items():
        ws.cell(row=r, column=1, value=labels[k]).font = BOLD if k in ("ufcf", "pv") else Font()
    ws[f"B{R['revenue']}"] = f"={B['rev']}"; ws[f"B{R['revenue']}"].number_format = NUM
    g_r, m_r, da_r, cx_r = hr + 1, hr + 2, hr + 3, hr + 4
    for j in range(1, n + 1):
        c, p = cols[j], cols[j - 1]
        f = {
            "revenue": f"={p}{R['revenue']}*(1+{c}{g_r})", "ebit": f"={c}{R['revenue']}*{c}{m_r}",
            "taxes": f"={c}{R['ebit']}*{B['tax']}", "nopat": f"={c}{R['ebit']}-{c}{R['taxes']}",
            "da": f"={c}{R['revenue']}*{c}{da_r}", "capex": f"={c}{R['revenue']}*{c}{cx_r}",
            "nwc": f"=({c}{R['revenue']}-{p}{R['revenue']})*{B['nwc']}",
            "ufcf": f"={c}{R['nopat']}+{c}{R['da']}-{c}{R['capex']}-{c}{R['nwc']}",
            "period": f"={j}-IF({B['mid']}=1,0.5,0)", "df": f"=1/(1+{B['wacc']})^{c}{R['period']}",
            "pv": f"={c}{R['ufcf']}*{c}{R['df']}", "ebitda": f"={c}{R['ebit']}+{c}{R['da']}",
        }
        for k, formula in f.items():
            cell = ws[f"{c}{R[k]}"]
            cell.value = formula
            cell.number_format = "0.0000" if k == "df" else "0.0" if k == "period" else NUM
    last = cols[-1]
    v0 = R["ebitda"] + 2
    _header(ws, v0, ["Valuation", "Value"])
    vals = [
        ("Sum of PV of UFCF", f"=SUM(C{R['pv']}:{last}{R['pv']})", NUM),
        ("Terminal value - perpetuity growth", f"={last}{R['ufcf']}*(1+{B['g']})/({B['wacc']}-{B['g']})", NUM),
        ("Terminal value - exit multiple", f"={last}{R['ebitda']}*{B['mult']}", NUM),
        ("Terminal value used", f'=IF({B["method"]}="perpetuity",B{v0 + 2},B{v0 + 3})', NUM),
        # Mid-year convention: the perpetuity value sits at N - 0.5, an exit-multiple value at N (see finance/dcf.py).
        ("PV of terminal value", f'=B{v0 + 4}/(1+{B["wacc"]})^({n}-IF(AND({B["mid"]}=1,{B["method"]}="perpetuity"),0.5,0))', NUM),
        ("Enterprise value", f"=B{v0 + 1}+B{v0 + 5}", NUM),
        ("Less: net debt", f"={B['netdebt']}", NUM),
        ("Equity value", f"=B{v0 + 6}-B{v0 + 7}", NUM),
        ("Intrinsic value per share", f"=B{v0 + 8}/{B['shares']}", USD),
        ("Upside / (downside) vs price", f"=IF({B['price']}>0,B{v0 + 9}/{B['price']}-1,\"n/a\")", PCT),
        ("Terminal value % of EV", f"=B{v0 + 5}/B{v0 + 6}", PCT),
    ]
    for i, (label, formula, fmt) in enumerate(vals):
        ws.cell(row=v0 + 1 + i, column=1, value=label).font = BOLD if "per share" in label else Font()
        c = ws.cell(row=v0 + 1 + i, column=2, value=formula); c.number_format = fmt
    note = v0 + len(vals) + 2
    ws.cell(row=note, column=1, value=f"Check: CapitalLens engine computed ${res['value_per_share']:,.2f} per share "
                                      "for these inputs (should match the formula above).").font = Font(italic=True, color="64748B")
    _widths(ws, 44, 14, n + 1)

    chart = BarChart(); chart.title = "Unlevered FCF vs present value"; chart.height, chart.width = 7, 16
    chart.add_data(Reference(ws, min_col=3, max_col=2 + n, min_row=R["ufcf"]), from_rows=True, titles_from_data=False)
    chart.add_data(Reference(ws, min_col=3, max_col=2 + n, min_row=R["pv"]), from_rows=True, titles_from_data=False)
    chart.set_categories(Reference(ws, min_col=3, max_col=2 + n, min_row=hr))
    ws.add_chart(chart, f"E{v0}")


def render_excel(d: dict) -> bytes:
    wb = Workbook()
    r = d["research"]; prof, q, v, rat, f = r["profile"], r["quote"], r["valuation"], r["ratios"], r["financials"]
    res = d["dcf"]

    ws = wb.active; ws.title = "Summary"
    _title(ws, f"CapitalLens report - {prof['name']} ({prof['ticker']})", f"Generated {d['generated_at']}", d["is_demo"])
    rows = [("Sector", prof["sector"]), ("Industry", prof["industry"]), ("Price", q["price"]), ("Price as of", q["as_of"]),
            ("Market cap ($m)", v["market_cap"]), ("Enterprise value ($m)", v["enterprise_value"]), ("P/E", v["pe"]),
            ("EV/EBITDA", v["ev_ebitda"]), ("P/S", v["ps"]), ("P/B", v["pb"]),
            ("DCF value per share", res["value_per_share"]), ("DCF upside", res["upside"]),
            ("Probability-weighted scenario value", d["scenarios"]["probability_weighted_value"]),
            ("Comps blended implied price", d["comps"]["blended_implied_price"] if d["comps"] else None)]
    fmts = {"Price": USD, "DCF value per share": USD, "Probability-weighted scenario value": USD, "Comps blended implied price": USD,
            "Market cap ($m)": NUM, "Enterprise value ($m)": NUM, "DCF upside": PCT, "P/E": MULT, "EV/EBITDA": MULT, "P/S": MULT, "P/B": MULT}
    _header(ws, 5, ["Executive summary", "Value"])
    for i, (k, val) in enumerate(rows):
        ws.cell(row=6 + i, column=1, value=k)
        c = ws.cell(row=6 + i, column=2, value="NM" if val is None else val)
        if k in fmts and val is not None:
            c.number_format = fmts[k]
    rr = 6 + len(rows) + 1
    _header(ws, rr, ["Key risks", ""])
    for i, (k, txt) in enumerate(d["risks"]):
        ws.cell(row=rr + 1 + i, column=1, value=k).font = BOLD
        ws.cell(row=rr + 1 + i, column=2, value=txt)
    _widths(ws, 36, 18, 2); ws.column_dimensions["B"].width = 120

    _statement_sheet(wb, "Income Statement", d, "income_statement")
    _statement_sheet(wb, "Balance Sheet", d, "balance_sheet")
    _statement_sheet(wb, "Cash Flow", d, "cash_flow")

    ws = wb.create_sheet("Ratios")
    _title(ws, "Financial ratios", "Computed by CapitalLens from the statements (NM = not meaningful)", d["is_demo"])
    _header(ws, 5, ["Ratio"] + [f"FY{y}" for y in f["fiscal_years"]])
    pct_keys = {"revenue_growth", "net_income_growth", "eps_growth", "gross_margin", "operating_margin", "ebitda_margin",
                "net_margin", "fcf_margin", "effective_tax_rate", "roe", "roa", "roic"}
    i = 0
    for k, vals in rat.items():
        if not isinstance(vals, list):
            continue
        ws.cell(row=6 + i, column=1, value=k.replace("_", " ").upper() if len(k) <= 4 else k.replace("_", " ").capitalize())
        for j, x in enumerate(vals):
            c = ws.cell(row=6 + i, column=2 + j, value="NM" if x is None else x)
            c.number_format = PCT if k in pct_keys else NUM if k == "net_debt" else '0.00'
        i += 1
    rev_row = 6 + list(k for k, v in rat.items() if isinstance(v, list)).index("revenue_growth")
    om_row = 6 + list(k for k, v in rat.items() if isinstance(v, list)).index("operating_margin")
    lc = LineChart(); lc.title = "Revenue growth and operating margin"; lc.height, lc.width = 7, 16
    lc.add_data(Reference(ws, min_col=1, max_col=1 + len(f["fiscal_years"]), min_row=rev_row), from_rows=True, titles_from_data=True)
    lc.add_data(Reference(ws, min_col=1, max_col=1 + len(f["fiscal_years"]), min_row=om_row), from_rows=True, titles_from_data=True)
    lc.set_categories(Reference(ws, min_col=2, max_col=1 + len(f["fiscal_years"]), min_row=5))
    ws.add_chart(lc, "I5")
    _widths(ws)

    _dcf_sheet(wb, d)

    ws = wb.create_sheet("Sensitivity")
    sens = d["sensitivity"]
    _title(ws, "DCF sensitivity - value per share", f"Rows: WACC; columns: {sens['second_axis'].replace('_', ' ')}", d["is_demo"])
    _header(ws, 5, ["WACC"] + sens["second_values"])
    for j, x in enumerate(sens["second_values"]):
        ws.cell(row=5, column=2 + j).number_format = PCT if sens["second_axis"] == "terminal_growth" else MULT
    for i, (w, row) in enumerate(zip(sens["wacc"], sens["values"])):
        ws.cell(row=6 + i, column=1, value=w).number_format = "0.00%"
        for j, x in enumerate(row):
            ws.cell(row=6 + i, column=2 + j, value=x if x is not None else "n/a").number_format = USD
    sc0 = 6 + len(sens["wacc"]) + 2
    _header(ws, sc0, ["Scenario", "Growth shift", "Margin shift", "WACC shift", "Probability", "Value / share", "Upside"])
    for i, s in enumerate(d["scenarios"]["scenarios"]):
        vals = [s["name"], s["growth_shift"], s["margin_shift"], s["wacc_shift"], s["probability"], s["value_per_share"], s["upside"]]
        for j, x in enumerate(vals):
            c = ws.cell(row=sc0 + 1 + i, column=1 + j, value=x)
            c.number_format = USD if j == 5 else PCT
    _widths(ws, 16, 14, 8)

    if d["comps"]:
        c = d["comps"]
        ws = wb.create_sheet("Comps")
        _title(ws, "Comparable company analysis", "Negative and >100x multiples excluded from statistics", d["is_demo"])
        cols = ["ticker", "name", "price", "market_cap", "enterprise_value", "pe", "ev_ebitda", "ev_revenue", "ps", "pb",
                "revenue_growth", "ebitda_margin", "net_margin", "roe", "roic"]
        _header(ws, 5, [x.replace("_", " ").upper() if len(x) <= 4 else x.replace("_", " ").capitalize() for x in cols])
        fm = {"price": USD, "market_cap": NUM, "enterprise_value": NUM, "pe": MULT, "ev_ebitda": MULT, "ev_revenue": MULT,
              "ps": MULT, "pb": MULT}
        for i, p in enumerate([c["target"]] + c["peers"]):
            for j, k in enumerate(cols):
                cell = ws.cell(row=6 + i, column=1 + j, value="NM" if p[k] is None else p[k])
                cell.number_format = fm.get(k, PCT)
                if i == 0:
                    cell.font = BOLD
        r0 = 6 + len(c["peers"]) + 2
        _header(ws, r0, ["Multiple", "Peer median", "Peer mean", "Implied (median)", "Implied (mean)", "Low (p25)", "High (p75)"])
        for i, x in enumerate(c["implied_prices"]):
            for j, k in enumerate(["label", "peer_median", "peer_mean", "implied_price_median", "implied_price_mean",
                                   "implied_price_low", "implied_price_high"]):
                cell = ws.cell(row=r0 + 1 + i, column=1 + j, value=x[k] if x[k] is not None else "n/a")
                cell.number_format = MULT if j in (1, 2) else USD
        _widths(ws, 12, 14, 15); ws.column_dimensions["B"].width = 26

    p = d["portfolio"]
    if p:
        ws = wb.create_sheet("Portfolio")
        _title(ws, "Portfolio analytics", f"Benchmark: {p['benchmark']['name']}; {p['summary']['start_date']} to {p['summary']['end_date']}", p["is_demo"])
        sm = p["summary"]
        keys = [("total_value", NUM), ("cost_basis", NUM), ("total_pl", NUM), ("total_return", PCT), ("time_weighted_return", PCT),
                ("benchmark_return", PCT), ("annualized_return", PCT), ("annualized_volatility", PCT), ("sharpe_ratio", "0.00"),
                ("sortino_ratio", "0.00"), ("beta", "0.00"), ("alpha_annualized", PCT), ("max_drawdown", PCT), ("tracking_error", PCT),
                ("information_ratio", "0.00")]
        _header(ws, 5, ["Metric", "Value"])
        for i, (k, fmt) in enumerate(keys):
            ws.cell(row=6 + i, column=1, value=k.replace("_", " ").capitalize())
            ws.cell(row=6 + i, column=2, value=sm[k]).number_format = fmt
        r0 = 6 + len(keys) + 2
        cols = ["ticker", "sector", "shares_current", "purchase_price", "purchase_date", "cost_basis", "last_price", "market_value",
                "dividends_received", "total_pl", "total_return", "weight", "contribution_to_return"]
        _header(ws, r0, [c_.replace("_", " ").capitalize() for c_ in cols])
        for i, x in enumerate(p["positions"]):
            for j, k in enumerate(cols):
                ws.cell(row=r0 + 1 + i, column=1 + j, value=x[k]).number_format = PCT if k in ("total_return", "weight", "contribution_to_return") else '#,##0.00'
        ps = wb.create_sheet("Performance")
        _header(ps, 1, ["Date", "Portfolio (TWR, rebased 100)", "Benchmark (rebased 100)", "Drawdown"])
        for i, x in enumerate(p["performance"]):
            ps.cell(row=2 + i, column=1, value=x["date"]); ps.cell(row=2 + i, column=2, value=x["portfolio"])
            ps.cell(row=2 + i, column=3, value=x["benchmark"]); ps.cell(row=2 + i, column=4, value=x["drawdown"]).number_format = PCT
        lc = LineChart(); lc.title = "Growth of 100"; lc.height, lc.width = 8, 18
        lc.add_data(Reference(ps, min_col=2, max_col=3, min_row=1, max_row=1 + len(p["performance"])), titles_from_data=True)
        ps.add_chart(lc, "F2")
        _widths(ws, 22, 14, 13); _widths(ps, 12, 24, 4)

    ws = wb.create_sheet("Sources")
    _title(ws, "Sources, timestamps and methodology", "Every figure in this workbook traces to one of these sources", d["is_demo"])
    _header(ws, 5, ["Id", "Description", "Provider", "Kind", "Period", "Retrieved"])
    for i, s in enumerate(d["sources"]):
        for j, k in enumerate(["id", "label", "provider", "kind", "period", "retrieved_at"]):
            ws.cell(row=6 + i, column=1 + j, value=s.get(k))
    _widths(ws, 8, 30, 6); ws.column_dimensions["B"].width = 70

    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
