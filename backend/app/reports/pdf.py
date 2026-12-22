"""Professional PDF report (ReportLab + Matplotlib charts)."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import LETTER  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,  # noqa: E402
                                Table, TableStyle)

from ..ai.context import fmt_money, mult, pct  # noqa: E402

# Brand palette - the same values as the web app (sidebar navy, emerald accent, slate text).
NAVY = colors.HexColor("#0D1522")
EMERALD = colors.HexColor("#059669")
EMERALD_LIGHT = colors.HexColor("#34D399")
GREY = colors.HexColor("#5F6B7D")
LIGHT = colors.HexColor("#F5F7FA")
MPL_NAVY, MPL_EM, MPL_GREY = "#0D1522", "#059669", "#94A3B8"

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], textColor=NAVY, fontSize=18, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=7.5, textColor=GREY, leading=10)
BANNER = ParagraphStyle("Banner", parent=BODY, textColor=colors.white, backColor=colors.HexColor("#B45309"),
                        borderPadding=4, fontSize=8.5)

ASSUMPTION_LABELS = {
    "revenue_growth": "Revenue growth", "ebit_margin": "EBIT margin", "tax_rate": "Tax rate", "da_pct": "D&amp;A % of revenue",
    "capex_pct": "CapEx % of revenue", "nwc_pct": "Working capital % of incremental revenue", "exit_multiple": "Exit multiple",
    "terminal_growth": "Terminal growth", "net_debt": "Net debt",
}


def _table(rows: list[list], col_widths=None, header=True, align_right_from=1) -> Table:
    t = Table(rows, colWidths=col_widths, repeatRows=1 if header else 0)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, GREY),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8)]
    t.setStyle(TableStyle(style))
    return t


def _fig_to_image(fig, width=7.0) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    return Image(buf, width=width * inch, height=width * h / w * inch)


def _style_ax(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=7, colors="#334155")
    ax.grid(axis="y", color="#E2E8F0", linewidth=0.6)


def _chart_financials(d: dict) -> Image:
    """Revenue and margins as two side-by-side panels (one y-axis each, never a dual axis)."""
    f = d["research"]["financials"]; r = d["research"]["ratios"]
    fy = [f"FY{y}" for y in f["fiscal_years"]]
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(7, 2.5))
    rev = [v / 1000 for v in f["income_statement"]["revenue"]]
    bars = ax.bar(fy, rev, color=MPL_NAVY, width=0.6)
    ax.bar_label(bars, labels=[f"{v:,.1f}" for v in rev], fontsize=6, padding=2)
    ax.set_title("Revenue ($bn)", fontsize=9, loc="left")
    for key, color, marker, name in (("gross_margin", MPL_GREY, "^", "Gross"), ("operating_margin", MPL_EM, "o", "Operating"),
                                     ("net_margin", MPL_NAVY, "s", "Net")):
        ys = [x * 100 if x is not None else None for x in r[key]]
        ax2.plot(fy, ys, color=color, marker=marker, markersize=4, linewidth=1.5, label=name)
        if ys[-1] is not None:
            ax2.annotate(f"{ys[-1]:.1f}%", (len(fy) - 1, ys[-1]), xytext=(4, 0), textcoords="offset points", fontsize=6, va="center")
    ax2.set_ylim(bottom=min(0, *(x * 100 for k in ("net_margin",) for x in r[k] if x is not None)))
    ax2.set_title("Margins (%)", fontsize=9, loc="left")
    ax2.legend(fontsize=6, frameon=False, ncol=3, loc="lower left")
    for a in (ax, ax2):
        _style_ax(a)
    fig.tight_layout()
    return _fig_to_image(fig)


def _chart_price(d: dict) -> Image:
    rows = d["prices"][-756:]
    dates = pd.to_datetime([x["date"] for x in rows])
    fig, ax = plt.subplots(figsize=(7, 2.3))
    ax.plot(dates, [x["close"] for x in rows], color=MPL_NAVY, linewidth=1, label="Close (split-adj.)")
    ax.plot(dates, [x["sma200"] for x in rows], color=MPL_EM, linewidth=1, label="200-day SMA")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    _style_ax(ax); ax.legend(fontsize=7, frameon=False)
    ax.set_title("Share price, last three years", fontsize=9, loc="left")
    return _fig_to_image(fig)


def _chart_fcf(d: dict) -> Image:
    p = d["dcf"]["projections"]
    fig, ax = plt.subplots(figsize=(7, 2.3))
    yrs = [f"FY{x['year']}E" for x in p]
    ax.bar(yrs, [x["ufcf"] / 1000 for x in p], color=MPL_NAVY, label="Unlevered FCF ($bn)")
    ax.bar(yrs, [x["pv_ufcf"] / 1000 for x in p], color=MPL_EM, width=0.4, label="Present value ($bn)")
    _style_ax(ax); ax.legend(fontsize=7, frameon=False)
    ax.set_title("Projected free cash flow", fontsize=9, loc="left")
    return _fig_to_image(fig)


def _chart_football(d: dict) -> Image | None:
    c = d["comps"]
    if not c:
        return None
    bars = [(r["label"], r["implied_price_low"], r["implied_price_high"]) for r in c["implied_prices"]
            if r["implied_price_low"] is not None and r["implied_price_high"] is not None]
    sc = [s for s in d["scenarios"]["scenarios"] if s["value_per_share"] is not None]
    if sc:
        bars.append(("DCF scenarios", min(s["value_per_share"] for s in sc), max(s["value_per_share"] for s in sc)))
    if not bars:
        return None
    fig, ax = plt.subplots(figsize=(7, 0.45 * len(bars) + 0.8))
    for i, (label, lo, hi) in enumerate(bars):
        ax.barh(i, hi - lo, left=lo, color=MPL_EM if label.startswith("DCF") else MPL_NAVY, height=0.5)
        ax.text(hi, i, f"  ${lo:,.0f}-${hi:,.0f}", va="center", fontsize=7)
    ax.axvline(d["research"]["quote"]["price"], color="#DC2626", linestyle="--", linewidth=1, label="Current price")
    ax.set_yticks(range(len(bars)), [b[0] for b in bars], fontsize=7)
    _style_ax(ax); ax.legend(fontsize=7, frameon=False, loc="lower right")
    ax.set_title("Valuation range (football field): peer 25th-75th percentile and DCF scenarios", fontsize=9, loc="left")
    return _fig_to_image(fig)


def _chart_portfolio(p: dict) -> Image:
    perf = p["performance"]
    dates = pd.to_datetime([x["date"] for x in perf])
    fig, ax = plt.subplots(figsize=(7, 2.4))
    ax.plot(dates, [x["portfolio"] for x in perf], color=MPL_EM, linewidth=1.2, label="Portfolio (TWR)")
    ax.plot(dates, [x["benchmark"] for x in perf], color=MPL_NAVY, linewidth=1, label=p["benchmark"]["name"])
    _style_ax(ax); ax.legend(fontsize=7, frameon=False)
    ax.set_title("Growth of 100", fontsize=9, loc="left")
    return _fig_to_image(fig)


def _logo(canvas, x: float, y: float, size: float) -> None:
    """Draw the CapitalLens mark (lens + rising line on an emerald tile) with its lower-left corner at (x, y)."""
    k = size / 24.0
    px = lambda u: x + u * k  # noqa: E731
    py = lambda v: y + (24 - v) * k  # noqa: E731  (SVG y runs down)
    canvas.setFillColor(EMERALD); canvas.roundRect(x, y, size, size, 6 * k, stroke=0, fill=1)
    canvas.setStrokeColor(colors.white); canvas.setLineCap(1); canvas.setLineJoin(1)
    canvas.setLineWidth(1.8 * k); canvas.circle(px(10.6), py(10.6), 5.6 * k, stroke=1, fill=0)
    canvas.setLineWidth(2.2 * k); canvas.line(px(14.7), py(14.7), px(18.6), py(18.6))
    canvas.setLineWidth(1.5 * k)
    pts = [(7.6, 12.4), (9.6, 10.3), (11.1, 11.5), (13.5, 8.7)]
    path = canvas.beginPath(); path.moveTo(px(pts[0][0]), py(pts[0][1]))
    for u, v in pts[1:]:
        path.lineTo(px(u), py(v))
    canvas.drawPath(path, stroke=1, fill=0)


def _header(canvas, doc, title: str):
    canvas.saveState()
    top = LETTER[1] - 0.42 * inch
    _logo(canvas, 0.6 * inch, top - 14, 14)
    canvas.setFont("Helvetica-Bold", 10.5); canvas.setFillColor(NAVY)
    canvas.drawString(0.6 * inch + 19, top - 10.5, "Capital")
    w = canvas.stringWidth("Capital", "Helvetica-Bold", 10.5)
    canvas.setFillColor(EMERALD); canvas.drawString(0.6 * inch + 19 + w, top - 10.5, "Lens")
    canvas.setFont("Helvetica", 7.5); canvas.setFillColor(GREY)
    canvas.drawRightString(LETTER[0] - 0.6 * inch, top - 10, title)
    canvas.setStrokeColor(EMERALD); canvas.setLineWidth(0.8)
    canvas.line(0.6 * inch, top - 20, LETTER[0] - 0.6 * inch, top - 20)
    canvas.restoreState()


def _footer(canvas, doc, demo: bool):
    canvas.saveState()
    canvas.setFont("Helvetica", 7); canvas.setFillColor(GREY)
    canvas.drawString(0.6 * inch, 0.45 * inch, "CapitalLens - educational analysis, not investment advice."
                      + ("  DEMONSTRATION DATA: fictional company." if demo else ""))
    canvas.drawRightString(LETTER[0] - 0.6 * inch, 0.45 * inch, f"Page {doc.page}")
    canvas.restoreState()


def render_pdf(d: dict) -> bytes:
    r = d["research"]; prof, q, v, rat, f = r["profile"], r["quote"], r["valuation"], r["ratios"], r["financials"]
    res = d["dcf"]; a = d["dcf_assumptions"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.85 * inch, bottomMargin=0.7 * inch, title=f"CapitalLens - {prof['name']}",
                            author="CapitalLens")
    s: list = []
    s.append(Paragraph(f"{prof['name']} ({prof['ticker']})", H1))
    s.append(Paragraph(f"{prof['sector']} | {prof['industry']} | Report generated {d['generated_at']}", SMALL))
    if d["is_demo"]:
        s.append(Spacer(1, 4))
        s.append(Paragraph("DEMONSTRATION DATA - this is a fictional company. All financial statements and prices are synthetic "
                           "and were generated for illustration; they are not real market data.", BANNER))
    s.append(Spacer(1, 8))

    # Executive summary
    s.append(Paragraph("Executive summary", H2))
    comps_px = d["comps"]["blended_implied_price"] if d["comps"] else None
    pw = d["scenarios"]["probability_weighted_value"]
    summary = (f"At ${q['price']:,.2f} (as of {q['as_of']}) the company trades at {mult(v['pe'])} trailing earnings and "
               f"{mult(v['ev_ebitda'])} EV/EBITDA, with a market capitalisation of {fmt_money(v['market_cap'])}. "
               f"Revenue reached {fmt_money(f['income_statement']['revenue'][-1])} in FY{f['fiscal_years'][-1]} "
               f"({pct(rat['cagr']['revenue'])} five-year CAGR) at a {pct(rat['operating_margin'][-1])} operating margin. "
               f"The base-case DCF ({'perpetuity growth' if a['terminal_method'] == 'perpetuity' else 'exit multiple'}, "
               f"WACC {pct(a['wacc'], 2)}) estimates intrinsic value of <b>${res['value_per_share']:,.2f}</b> per share "
               f"({pct(res['upside'])} vs market)")
    summary += (f"; the probability-weighted scenario value is ${pw:,.2f}" if pw else "")
    summary += (f"; peer multiples imply a median of ${comps_px:,.2f}." if comps_px else ".")
    s.append(Paragraph(summary, BODY))
    key = [["Price", f"${q['price']:,.2f}", "Market cap", fmt_money(v["market_cap"]), "EV", fmt_money(v["enterprise_value"])],
           ["P/E", mult(v["pe"]), "EV/EBITDA", mult(v["ev_ebitda"]), "P/S", mult(v["ps"])],
           ["ROE", pct(rat["roe"][-1]), "ROIC", pct(rat["roic"][-1]), "Debt/Equity", mult(rat["debt_to_equity"][-1])]]
    s.append(Spacer(1, 4)); s.append(_table(key, header=False, align_right_from=1))

    # Company overview
    s.append(Paragraph("Company financial overview", H2))
    s.append(Paragraph(prof["description"], BODY))
    s.append(_chart_financials(d))
    fy = [f"FY{y}" for y in f["fiscal_years"]]
    inc, bal, cf = f["income_statement"], f["balance_sheet"], f["cash_flow"]
    rows = [["USD millions"] + fy]
    for label, series in [("Revenue", inc["revenue"]), ("Gross profit", inc["gross_profit"]),
                          ("Operating income", inc["operating_income"]), ("Net income", inc["net_income"]),
                          ("Diluted EPS ($)", inc["eps_diluted"]), ("Operating cash flow", cf["operating_cash_flow"]),
                          ("Free cash flow", cf["free_cash_flow"]), ("Total assets", bal["total_assets"]),
                          ("Total equity", bal["total_equity"])]:
        rows.append([label] + [("-" if x is None else f"{x:,.2f}" if "EPS" in label else f"{x:,.0f}") for x in series])
    for label, key_, fn in [("Revenue growth", "revenue_growth", pct), ("Gross margin", "gross_margin", pct),
                            ("Operating margin", "operating_margin", pct), ("Net margin", "net_margin", pct),
                            ("ROE", "roe", pct), ("ROA", "roa", pct), ("ROIC", "roic", pct),
                            ("Debt / equity", "debt_to_equity", mult), ("Current ratio", "current_ratio", mult)]:
        rows.append([label] + [fn(x) if x is not None else "NM" for x in rat[key_]])
    s.append(_table(rows, col_widths=[1.9 * inch] + [1.0 * inch] * len(fy)))
    s.append(Paragraph(f"Source: {f['source']['name']}; fiscal years ending {', '.join(f['period_ends'])}.", SMALL))
    s.append(_chart_price(d))

    # DCF
    s.append(PageBreak())
    s.append(Paragraph("DCF valuation", H2))
    s.append(Paragraph(("Custom assumptions supplied by the user." if d["used_custom_assumptions"] else
                        "Default assumptions derived from the company's reported history (rationale below)."), SMALL))
    proj = res["projections"]
    rows = [["USD millions"] + [f"FY{p['year']}E" for p in proj]]
    for label, k, fn in [("Revenue", "revenue", lambda x: f"{x:,.0f}"), ("Growth", "revenue_growth", pct),
                         ("EBIT", "ebit", lambda x: f"{x:,.0f}"), ("EBIT margin", "ebit_margin", pct),
                         ("NOPAT", "nopat", lambda x: f"{x:,.0f}"), ("+ D&A", "da", lambda x: f"{x:,.0f}"),
                         ("- CapEx", "capex", lambda x: f"{x:,.0f}"), ("- Change in NWC", "change_nwc", lambda x: f"{x:,.0f}"),
                         ("Unlevered FCF", "ufcf", lambda x: f"{x:,.0f}"), ("Discount factor", "discount_factor", lambda x: f"{x:.4f}"),
                         ("PV of FCF", "pv_ufcf", lambda x: f"{x:,.0f}")]:
        rows.append([label] + [fn(p[k]) for p in proj])
    s.append(_table(rows, col_widths=[1.9 * inch] + [1.0 * inch] * len(proj)))
    s.append(_chart_fcf(d))
    bridge = [["Valuation bridge", "USD millions"], ["Sum of PV of FCF", f"{res['sum_pv_fcf']:,.0f}"],
              ["PV of terminal value", f"{res['pv_terminal_value']:,.0f}"], ["Enterprise value", f"{res['enterprise_value']:,.0f}"],
              ["Less: net debt", f"{res['net_debt']:,.0f}"], ["Equity value", f"{res['equity_value']:,.0f}"],
              ["Diluted shares (m)", f"{a['shares_outstanding']:,.1f}"], ["Intrinsic value per share", f"${res['value_per_share']:,.2f}"],
              ["Current price", f"${q['price']:,.2f}"], ["Implied upside / (downside)", pct(res["upside"])],
              ["Terminal value % of EV", pct(res["terminal_value_share_of_ev"])]]
    w = d["wacc"]
    wacc_rows = [["WACC (CAPM)", ""], ["Risk-free rate", pct(w["inputs"]["risk_free_rate"], 2)], ["Beta", f"{w['inputs']['beta']:.2f}"],
                 ["Equity risk premium", pct(w["inputs"]["equity_risk_premium"], 2)], ["Cost of equity", pct(w["cost_of_equity"], 2)],
                 ["After-tax cost of debt", pct(w["after_tax_cost_of_debt"], 2)], ["Equity / debt weight", f"{pct(w['weight_equity'])} / {pct(w['weight_debt'])}"],
                 ["WACC used", pct(a["wacc"], 2)], ["Terminal growth", pct(a["terminal_growth"])], ["Exit multiple", f"{a['exit_multiple']:.1f}x"]]
    s.append(Table([[_table(bridge, col_widths=[1.9 * inch, 1.2 * inch]), _table(wacc_rows, col_widths=[1.9 * inch, 1.2 * inch])]]))
    sens = d["sensitivity"]
    axis = "Terminal growth" if sens["second_axis"] == "terminal_growth" else "Exit multiple"
    fmt2 = pct if sens["second_axis"] == "terminal_growth" else (lambda x: f"{x:.1f}x")
    srows = [[f"WACC \\ {axis}"] + [fmt2(x) for x in sens["second_values"]]]
    for wv, row in zip(sens["wacc"], sens["values"]):
        srows.append([pct(wv, 2)] + [("n/a" if x is None else f"${x:,.2f}") for x in row])
    s.append(KeepTogether([Paragraph("Sensitivity: value per share", H2), _table(srows)]))
    sc = d["scenarios"]
    sc_rows = [["Scenario", "Growth shift", "Margin shift", "WACC shift", "Probability", "Value / share", "Upside"]]
    for x in sc["scenarios"]:
        sc_rows.append([x["name"], pct(x["growth_shift"]), pct(x["margin_shift"]), pct(x["wacc_shift"]), pct(x["probability"], 0),
                        "n/a" if x["value_per_share"] is None else f"${x['value_per_share']:,.2f}", pct(x["upside"])])
    s.append(KeepTogether([Paragraph("Bull / base / bear scenarios", H2), _table(sc_rows)]))

    # Comps
    if d["comps"]:
        c = d["comps"]
        s.append(PageBreak())
        s.append(Paragraph("Comparable company analysis", H2))
        rows = [["Company", "Mkt cap", "P/E", "EV/EBITDA", "EV/Rev", "P/S", "P/B", "Rev growth", "EBITDA mgn", "ROIC"]]
        for p in [c["target"]] + c["peers"]:
            rows.append([p["ticker"], fmt_money(p["market_cap"]), mult(p["pe"]), mult(p["ev_ebitda"]), mult(p["ev_revenue"]),
                         mult(p["ps"]), mult(p["pb"]), pct(p["revenue_growth"]), pct(p["ebitda_margin"]), pct(p["roic"])])
        st = c["multiple_stats"]
        rows.append(["Peer median", "", *[mult(st[k]["median"]) for k in ("pe", "ev_ebitda", "ev_revenue", "ps", "pb")], "", "", ""])
        rows.append(["Peer mean", "", *[mult(st[k]["mean"]) for k in ("pe", "ev_ebitda", "ev_revenue", "ps", "pb")], "", "", ""])
        s.append(_table(rows))
        irows = [["Multiple", "Peer median", "Implied price (median)", "Implied price (mean)", "Excluded as NM"]]
        for x in c["implied_prices"]:
            irows.append([x["label"], mult(x["peer_median"]), "n/a" if x["implied_price_median"] is None else f"${x['implied_price_median']:,.2f}",
                          "n/a" if x["implied_price_mean"] is None else f"${x['implied_price_mean']:,.2f}", ", ".join(x["excluded_peers"]) or "-"])
        s.append(Spacer(1, 6)); s.append(_table(irows))
        fb = _chart_football(d)
        if fb:
            s.append(fb)

    # Risks & assumptions
    s.append(Paragraph("Key risks", H2))
    for k, txt in d["risks"]:
        s.append(Paragraph(f"<b>{k}.</b> {txt}", BODY))
    s.append(Paragraph("Key assumptions", H2))
    for k, txt in d["dcf_rationale"].items():
        s.append(Paragraph(f"<b>{ASSUMPTION_LABELS.get(k, k.replace('_', ' ').capitalize())}:</b> {txt}", BODY))
    for k, txt in d["wacc_notes"].items():
        s.append(Paragraph(f"<b>WACC - {k.replace('_', ' ')}:</b> {txt}", BODY))

    # Portfolio
    p = d["portfolio"]
    if p:
        s.append(PageBreak())
        s.append(Paragraph("Portfolio performance", H2))
        sm = p["summary"]
        rows = [["Metric", "Portfolio", "Benchmark"],
                ["Total value", f"${sm['total_value']:,.0f}", ""], ["Cost basis", f"${sm['cost_basis']:,.0f}", ""],
                ["Total return (money)", pct(sm["total_return"]), ""], ["Time-weighted return", pct(sm["time_weighted_return"]), pct(sm["benchmark_return"])],
                ["Annualized return", pct(sm["annualized_return"]), pct(sm["benchmark_annualized_return"])],
                ["Annualized volatility", pct(sm["annualized_volatility"]), pct(sm["benchmark_volatility"])],
                ["Sharpe ratio", f"{sm['sharpe_ratio']:.2f}" if sm["sharpe_ratio"] is not None else "n/a", ""],
                ["Beta", f"{sm['beta']:.2f}" if sm["beta"] is not None else "n/a", "1.00"],
                ["Alpha (annualized)", pct(sm["alpha_annualized"]), ""],
                ["Max drawdown", pct(sm["max_drawdown"]), pct(sm["benchmark_max_drawdown"])]]
        s.append(_table(rows, col_widths=[2.2 * inch, 1.4 * inch, 1.4 * inch]))
        s.append(_chart_portfolio(p))
        rows = [["Ticker", "Sector", "Shares", "Cost", "Market value", "Dividends", "Total P&L", "Weight", "Contribution"]]
        for x in p["positions"]:
            rows.append([x["ticker"], x["sector"][:22], f"{x['shares_current']:,.0f}", f"${x['cost_basis']:,.0f}", f"${x['market_value']:,.0f}",
                         f"${x['dividends_received']:,.0f}", f"${x['total_pl']:,.0f}", pct(x["weight"]), pct(x["contribution_to_return"])])
        s.append(_table(rows))
        if p["data_quality"]["warnings"]:
            s.append(Paragraph("Data handling: " + " ".join(p["data_quality"]["warnings"]), SMALL))

    # Sources
    s.append(Paragraph("Sources and methodology", H2))
    for src in d["sources"]:
        s.append(Paragraph(f"[{src['id']}] {src['label']} - {src['provider']} ({src['kind']}); period {src['period']}"
                           + (f"; retrieved {src['retrieved_at']}" if src.get("retrieved_at") else ""), SMALL))
    s.append(Paragraph("DCF: unlevered FCF = EBIT x (1 - t) + D&amp;A - CapEx - change in NWC, discounted at WACC; "
                       "terminal value by Gordon growth or EV/EBITDA exit multiple. WACC from CAPM. Comps exclude negative and "
                       ">100x multiples. Portfolio returns are time-weighted; dividends accumulate as cash; splits adjust share counts.", SMALL))
    run_head = f"Equity research report  |  {prof['ticker']}  |  {d['generated_at'][:10]}"

    def _page(c, dd):
        _header(c, dd, run_head)
        _footer(c, dd, d["is_demo"])
    doc.build(s, onFirstPage=_page, onLaterPages=_page)
    return buf.getvalue()
