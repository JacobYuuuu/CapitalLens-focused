"""FP&A workspace: parsing, variance arithmetic, forecasts, the driver model, exports and the API."""
import base64
import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app import fpa_workspace
from app.finance import fpa
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def tiny() -> pd.DataFrame:
    """Two budget months, two actual months, one revenue line, one COGS line, two departments."""
    rows = []
    for m, (rb, ra, cb, ca, sb, sa, gb, ga) in {
        "2026-01": (100, 110, 20, 25, 30, 28, 10, 10),
        "2026-02": (120, 115, 24, 22, 30, 33, 10, 9),
    }.items():
        rows += [(m, "Budget", "Revenue", "", "Product", rb), (m, "Actual", "Revenue", "", "Product", ra),
                 (m, "Budget", "COGS", "", "Materials", cb), (m, "Actual", "COGS", "", "Materials", ca),
                 (m, "Budget", "Opex", "Sales", "Personnel", sb), (m, "Actual", "Opex", "Sales", "Personnel", sa),
                 (m, "Budget", "Opex", "G&A", "Rent", gb), (m, "Actual", "Opex", "G&A", "Rent", ga)]
    return pd.DataFrame(rows, columns=["month", "scenario", "category", "department", "line_item", "amount"])


def test_hand_variance_and_favorability():
    b = fpa.Book(tiny())
    vt = {r["key"]: r for r in fpa.variance_table(b, ["2026-01"])["rows"]}
    assert vt["rev:Product"]["variance"] == 10 and vt["rev:Product"]["favorable"] is True
    assert vt["cogs:Materials"]["variance"] == 5 and vt["cogs:Materials"]["favorable"] is False
    assert vt["opex:Sales"]["variance"] == -2 and vt["opex:Sales"]["favorable"] is True
    assert vt["opex:G&A"]["favorable"] is None
    # operating profit: actual 110-25-28-10 = 47, budget 100-20-30-10 = 40
    assert vt["operating_profit"]["actual"] == 47 and vt["operating_profit"]["budget"] == 40
    assert vt["operating_profit"]["variance_pct"] == pytest.approx(7 / 40)
    ytd = {r["key"]: r for r in fpa.variance_table(b, fpa.fiscal_months(b, "2026-02", "ytd"))["rows"]}
    assert ytd["total_revenue"]["actual"] == 225 and ytd["total_revenue"]["budget"] == 220
    assert ytd["gross_profit"]["actual"] == 225 - 47


def test_waterfall_ties_and_signs():
    b = fpa.Book(tiny())
    wf = fpa.waterfall(b, ["2026-01", "2026-02"])
    steps = {s["key"]: s["value"] for s in wf["steps"]}
    assert steps == {"rev:Product": 5, "cogs:Materials": -3, "opex:G&A": 1, "opex:Sales": -1}
    assert wf["start"] + sum(steps.values()) == pytest.approx(wf["end"]) and wf["ties"]


def test_period_validation():
    b = fpa.Book(tiny())
    with pytest.raises(ValueError, match="no actuals"):
        fpa.fiscal_months(b, "2026-03", "month")
    assert fpa.fiscal_months(b, "2026-02", "quarter") == ["2026-01", "2026-02"]


def test_parse_aliases_negatives_and_duplicates():
    raw = pd.DataFrame({
        "Period": ["Jan 2026", "2026-01", "2026-01", "2026-01", "2026-01", "2026-01"],
        "Version": ["Plan", "Actuals", "budget", "actual", "Actual", "Budget"],
        "Category": ["Sales", "sales", "Operating Expenses", "expense", "expense", "COGS"],
        "Dept": ["", "", "", "Ops", "Ops", ""],
        "Account": ["Widgets", "Widgets", "Travel", "Travel", "Travel", "Parts"],
        "Value": ["$1,000", "1,100", "(50)", "-40", "-5", "(300)"],
    })
    rows, warnings = fpa.parse_table(raw)
    assert any("signs were flipped" in w for w in warnings)
    assert any("Unassigned" in w for w in warnings)
    assert any("added together" in w for w in warnings)
    act_travel = rows[(rows["scenario"] == "Actual") & (rows["line_item"] == "Travel")]
    assert len(act_travel) == 1 and act_travel["amount"].iloc[0] == 45
    assert set(rows["month"]) == {"2026-01"}
    assert rows.loc[rows["line_item"] == "Parts", "amount"].iloc[0] == 300


def test_parse_errors_name_rows_and_columns():
    with pytest.raises(ValueError, match="Missing column"):
        fpa.parse_table(pd.DataFrame({"month": ["2026-01"], "amount": ["1"]}))
    bad = tiny().astype(str)
    bad.loc[3, "amount"] = "abc"
    bad.loc[5, "scenario"] = "Forecast"
    with pytest.raises(ValueError, match=r"Row 5: amount 'abc'.*Row 7: scenario 'Forecast'"):
        fpa.parse_table(bad)
    only_actual = tiny()[tiny()["scenario"] == "Actual"].astype(str)
    with pytest.raises(ValueError, match="No Budget rows"):
        fpa.parse_table(only_actual)


def test_forecast_methods_closed_form():
    rows = []
    for i, m in enumerate([f"2026-{k:02d}" for k in range(1, 13)]):
        rows.append((m, "Budget", "Revenue", "", "Product", 100.0))
        rows.append((m, "Budget", "Opex", "Ops", "Staff", 50.0))
        if i < 8:
            rows.append((m, "Actual", "Revenue", "", "Product", 80.0 + 5 * i))      # perfectly linear
            rows.append((m, "Actual", "Opex", "Ops", "Staff", 40.0))
    b = fpa.Book(pd.DataFrame(rows, columns=["month", "scenario", "category", "department", "line_item", "amount"]))
    act = b.frames["Actual"][b.detail_keys]
    rr = fpa.forecast_lines(b, act, "run_rate", 4, 3)
    assert rr["rev:Product"].tolist() == pytest.approx([110.0] * 4)          # mean of 105, 110, 115
    tr = fpa.forecast_lines(b, act, "trend", 4, 3)
    assert tr["rev:Product"].tolist() == pytest.approx([120, 125, 130, 135])
    at = fpa.forecast_lines(b, act, "attainment", 4, 3)
    ratio = sum(80 + 5 * i for i in range(8)) / 800
    assert at["rev:Product"].tolist() == pytest.approx([100 * ratio] * 4)
    assert at["opex:Ops"].tolist() == pytest.approx([40.0] * 4)
    bu = fpa.forecast_lines(b, act, "budget", 6, 3)
    assert list(bu.index) == ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02"]
    assert bu["rev:Product"].tolist() == pytest.approx([100.0] * 6)          # beyond the plan: same month repeated
    out = fpa.rolling_forecast(b, "trend", 4, 3)
    rev = next(x for x in out["lines"] if x["key"] == "total_revenue")
    assert rev["full_year_outlook"] == pytest.approx(sum(80 + 5 * i for i in range(8)) + 120 + 125 + 130 + 135)
    assert rev["outlook_vs_budget"] == pytest.approx(rev["full_year_outlook"] - 1200)


def test_driver_model_hand_example():
    a = fpa.DriverAssumptions(start_month="2027-01", months=2, start_customers=100, new_customers_per_month=10, churn_monthly=0.1,
                              arpu_monthly=1.0, other_revenue_pct=0.5, cogs_pct=0.2,
                              departments=[fpa.DeptPlan("Ops", 10, 1, 0.12, 120, 5)])
    r = fpa.driver_model(a)
    assert r["customers"] == pytest.approx([100, 100])
    assert r["revenue"] == pytest.approx([150, 150])
    assert r["cogs"] == pytest.approx([30, 30])
    h1 = 10 * 0.99 + 1
    assert r["headcount"][0] == pytest.approx(h1)
    assert r["departments"][0]["personnel"][0] == pytest.approx((10 + h1) / 2 * 10)
    assert r["operating_profit"][0] == pytest.approx(150 - 30 - (10 + h1) / 2 * 10 - 5)
    g = fpa.driver_model(fpa.DriverAssumptions(start_month="2027-01", months=3, revenue_mode="growth", start_revenue_monthly=100,
                                               revenue_growth_monthly=0.1))
    assert g["revenue"] == pytest.approx([110, 121, 133.1])
    with pytest.raises(ValueError, match="churn"):
        fpa.driver_model(fpa.DriverAssumptions(start_month="2027-01", churn_monthly=1.2))


def test_demo_dataset_is_deterministic_and_complete():
    b = fpa.Book(fpa_workspace.demo_rows())
    assert len(b.budget_months) == 12 and b.last_actual == "2026-11"
    assert fpa_workspace.demo_rows().equals(fpa_workspace.demo_rows())
    k = {s["key"]: s for s in fpa.kpis(b)["series"]}
    assert k["revenue"]["actual"][-1] is None                     # December is not closed: unavailable, not zero
    assert all(v is not None for v in k["customers"]["actual"][:11])
    wf = fpa.waterfall(b, fpa.fiscal_months(b, "2026-11", "ytd"))
    assert wf["ties"]
    sc = fpa.scenario_analysis(fpa.DriverAssumptions(**fpa_workspace.driver_defaults(b, fpa_workspace._meta_demo())["assumptions"]))
    assert sc["upside"]["summary"]["revenue"] > sc["base"]["summary"]["revenue"] > sc["downside"]["summary"]["revenue"]
    acc = fpa.method_accuracy(b)
    assert {x["method"] for x in acc} == set(fpa.METHODS) and all(x["revenue_mape"] >= 0 for x in acc)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_api_upload_view_and_delete(client):
    csv = tiny().to_csv(index=False).encode()
    r = client.post("/api/fpa/datasets", json={"name": "Tiny Co", "units": "$", "filename": "tiny.csv", "content_b64": _b64(csv)})
    assert r.status_code == 201, r.text
    ds = r.json()["id"]
    o = client.get(f"/api/fpa/{ds}/overview", params={"period": "ytd"}).json()
    assert o["dataset"]["name"] == "Tiny Co" and o["dataset"]["is_demo"] is False
    op = next(x for x in o["variance"]["rows"] if x["key"] == "operating_profit")
    assert op["actual"] == 47 + (115 - 22 - 33 - 9)
    assert client.get(f"/api/fpa/{ds}/drivers").json()["assumptions"]["revenue_mode"] == "growth"
    assert ds in [d["id"] for d in client.get("/api/fpa/datasets").json()]
    assert client.delete(f"/api/fpa/datasets/{ds}").status_code == 204
    assert client.get(f"/api/fpa/{ds}/overview").status_code == 404


def test_api_upload_xlsx_and_errors(client):
    wb = Workbook()
    ws = wb.active
    df = tiny()
    ws.append(list(df.columns))
    for row in df.itertuples(index=False):
        ws.append(list(row))
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/fpa/datasets", json={"filename": "plan.xlsx", "content_b64": _b64(buf.getvalue())})
    assert r.status_code == 201, r.text
    client.delete(f"/api/fpa/datasets/{r.json()['id']}")
    bad = tiny().astype(str)
    bad.loc[0, "month"] = "someday"
    r = client.post("/api/fpa/datasets", json={"filename": "bad.csv", "content_b64": _b64(bad.to_csv(index=False).encode())})
    assert r.status_code == 422 and "Row 2" in r.json()["detail"]
    assert client.post("/api/fpa/datasets", json={"filename": "x.pdf", "content_b64": _b64(b"%PDF")}).status_code == 422
    assert client.delete("/api/fpa/datasets/demo").status_code == 422


def test_api_template_forecast_drivers_and_reports(client):
    t = client.get("/api/fpa/template.csv")
    assert t.status_code == 200 and t.text.startswith("month,scenario,category,department,line_item,amount")
    f = client.post("/api/fpa/demo/forecast", json={"method": "attainment", "horizon": 6, "lookback": 3}).json()
    assert len(f["months"]) == 6 and f["months"][0] == "2026-12"
    d = client.get("/api/fpa/demo/drivers").json()
    p = client.post("/api/fpa/drivers", json={"assumptions": d["assumptions"]}).json()
    assert len(p["plan"]["revenue"]) == 12 and set(p["scenarios"]) == {"base", "upside", "downside"}
    x = client.get("/api/fpa/demo/report.xlsx", params={"month": "2026-10"})
    assert x.status_code == 200 and "2026-10" in x.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(x.content))
    assert wb["Month BvA"]["D6"].value == "=B6-C6"
    pdf = client.get("/api/fpa/demo/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get("/api/fpa/demo/report.pdf", params={"month": "2026-12"}).status_code == 422


def test_driver_model_without_headcount_reports_none_not_zero():
    a = fpa.DriverAssumptions(start_month="2027-01", months=3, revenue_mode="growth", start_revenue_monthly=100,
                              departments=[fpa.DeptPlan("Ops", 0, 0, 0, 0, 40)])
    r = fpa.driver_model(a)
    assert r["headcount"] is None and r["summary"]["ending_headcount"] is None and r["summary"]["revenue_per_fte"] is None
    assert r["operating_profit"] == pytest.approx([60, 60, 60])


# ------------------------------------------------------------------ periods and forecast accuracy
def linear(n: int = 6, last_revenue: float | None = None) -> pd.DataFrame:
    rows = []
    for i in range(12):
        m = f"2026-{i + 1:02d}"
        rows += [(m, "Budget", "Revenue", "", "Product", 100 + 10 * i), (m, "Budget", "Opex", "Sales", "Personnel", 50)]
        if i < n:
            rev = last_revenue if (last_revenue is not None and i == n - 1) else 100 + 10 * i
            rows += [(m, "Actual", "Revenue", "", "Product", rev), (m, "Actual", "Opex", "Sales", "Personnel", 50)]
    return pd.DataFrame(rows, columns=["month", "scenario", "category", "department", "line_item", "amount"])


def test_quarter_and_ytd_periods():
    b = fpa.Book(linear())
    assert fpa.fiscal_months(b, "2026-05", "quarter") == ["2026-04", "2026-05"]
    assert fpa.fiscal_months(b, "2026-03", "quarter") == ["2026-01", "2026-02", "2026-03"]
    assert fpa.fiscal_months(b, "2026-06", "ytd") == [f"2026-{i:02d}" for i in range(1, 7)]


def test_method_accuracy_hand_values():
    acc = {a["method"]: a for a in fpa.method_accuracy(fpa.Book(linear()), lookback=3, holdout=3)}
    # trained on 100, 110, 120; tested on 130, 140, 150
    assert acc["run_rate"]["revenue_mape"] == pytest.approx((20 / 130 + 30 / 140 + 40 / 150) / 3)
    assert acc["trend"]["revenue_mape"] == pytest.approx(0, abs=1e-9)         # a straight line is recovered exactly
    assert acc["budget"]["revenue_mape"] == pytest.approx(0) and acc["attainment"]["revenue_mape"] == pytest.approx(0)
    assert acc["run_rate"]["opex_mape"] == pytest.approx(0)


def test_method_accuracy_does_not_divide_by_zero_revenue():
    acc = fpa.method_accuracy(fpa.Book(linear(last_revenue=0)), lookback=3, holdout=3)
    assert acc and all(a["revenue_mape"] is None for a in acc)
    assert all(a["operating_profit_error_pct_revenue"] is not None for a in acc)
