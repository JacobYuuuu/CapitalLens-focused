import io

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_meta_and_market_endpoints(client):
    m = client.get("/api/meta").json()
    assert m["live_data_enabled"] is False and len(m["universe"]) == 13
    assert len(client.get("/api/market/indices").json()) == 4
    assert len(client.get("/api/market/sectors").json()["sectors"]) == 11
    assert client.get("/api/search", params={"q": "heli"}).json()[0]["ticker"] == "HLXS"
    rows = client.get("/api/prices/HLXS", params={"start": "2024-06-01"}).json()["rows"]
    closes = [r["close"] for r in rows[:10]]
    assert max(closes) / min(closes) < 1.3        # split-adjusted: no 4x jump around the split


def test_unknown_ticker_explains_how_to_enable_live_data(client):
    r = client.get("/api/company/ZZZZ")
    assert r.status_code == 404 and "LIVE_DATA_ENABLED" in r.json()["detail"]


def test_dcf_round_trip_and_validation(client):
    d = client.get("/api/dcf/NVTK/defaults").json()
    a = d["assumptions"]
    out = client.post("/api/dcf", json=a).json()
    assert out["result"]["value_per_share"] > 0 and len(out["sensitivity"]["values"]) == 5
    a2 = {**a, "revenue_growth": [g + 0.05 for g in a["revenue_growth"]]}
    assert client.post("/api/dcf", json=a2).json()["result"]["value_per_share"] > out["result"]["value_per_share"]
    bad = client.post("/api/dcf", json={**a, "terminal_growth": a["wacc"] + 0.01})
    assert bad.status_code == 422 and "below WACC" in bad.json()["detail"]


def test_portfolio_crud_analysis_and_monte_carlo(client):
    pf = client.get("/api/portfolios").json()[0]
    assert pf["holdings"]
    res = client.post("/api/portfolio/analyze", json={"name": "x", "holdings": pf["holdings"]}).json()
    assert res["benchmark"]["ticker"] == "DM500" and res["summary"]["sharpe_ratio"] is not None
    created = client.post("/api/portfolios", json={"name": "Test", "holdings": [
        {"ticker": "nvtk", "shares": 10, "purchase_price": 100, "purchase_date": "2023-05-01"}]})
    assert created.status_code == 201
    pid = created.json()["id"]
    upd = client.put(f"/api/portfolios/{pid}", json={"name": "Test 2", "holdings": [
        {"ticker": "HVLN", "shares": 5, "purchase_price": 50, "purchase_date": "2023-05-01"}]})
    assert upd.json()["name"] == "Test 2"
    assert client.delete(f"/api/portfolios/{pid}").status_code == 204
    bad = client.post("/api/portfolios", json={"name": "x", "holdings": [
        {"ticker": "QNTV", "shares": 1, "purchase_price": 10, "purchase_date": "2021-01-04"}]})
    assert bad.status_code == 422 and "before the first available price" in bad.json()["detail"]


def test_assistant_endpoint(client):
    r = client.post("/api/assistant", json={"task": "question", "tickers": ["HVLN"], "question": "Is it risky?"}).json()
    assert r["mode"] == "rule_based" and "need an LLM" in r["notice"]


def test_reports(client):
    pdf = client.post("/api/reports", json={"ticker": "NVTK", "portfolio_id": 1, "format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    xl = client.post("/api/reports", json={"ticker": "HVLN", "format": "xlsx"})
    assert xl.status_code == 200
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(xl.content))
    assert {"Summary", "Income Statement", "DCF", "Comps", "Sources"} <= set(wb.sheetnames)


@pytest.mark.parametrize("variant", [{}, {"mid_year": True}, {"mid_year": True, "terminal_method": "exit_multiple"}])
def test_excel_dcf_formulas_reproduce_engine(client, tmp_path, variant):
    formulas = pytest.importorskip("formulas")
    a = {**client.get("/api/dcf/MRDV/defaults").json()["assumptions"], **variant}
    xl = client.post("/api/reports", json={"ticker": "MRDV", "format": "xlsx", "dcf": a})
    path = tmp_path / "m.xlsx"
    path.write_bytes(xl.content)
    engine = client.post("/api/dcf", json=a).json()["result"]["value_per_share"]
    sol = formulas.ExcelModel().loads(str(path)).finish().calculate()
    from openpyxl import load_workbook
    ws = load_workbook(path)["DCF"]
    row = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Intrinsic value per share")
    key = next(k for k in sol if k.upper().endswith(f"DCF'!B{row}"))
    assert float(sol[key].value[0, 0]) == pytest.approx(engine, rel=1e-6)


def test_pdf_report_states_the_engine_values_and_labels_demo_data(client):
    """The PDF is read back as text: its DCF value must be the engine's, and fictional data must say so."""
    fitz = pytest.importorskip("fitz")
    a = client.get("/api/dcf/NVTK/defaults").json()["assumptions"]
    engine = client.post("/api/dcf", json=a).json()["result"]
    pdf = client.post("/api/reports", json={"ticker": "NVTK", "format": "pdf"})
    text = " ".join(page.get_text() for page in fitz.open(stream=pdf.content, filetype="pdf"))
    assert f"${engine['value_per_share']:,.2f}" in text
    assert "Novatek" in text and ("demo" in text.lower() or "fictional" in text.lower())
