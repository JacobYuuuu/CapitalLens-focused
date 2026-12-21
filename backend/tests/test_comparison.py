import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import comparison, screening
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_rebase_hand_example():
    d = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
    a = pd.Series([50.0, 55.0, 60.0, 66.0], index=d)
    b = pd.Series([20.0, 19.0, 21.0], index=d[1:])  # starts a day later: the common window starts 01-02
    df, first = comparison.rebase({"A": a, "B": b}, None)
    assert first == d[1]
    assert df["A"].tolist() == pytest.approx([100.0, 60 / 55 * 100, 120.0])  # 01-01 dropped: B has no price
    assert df["B"].tolist() == pytest.approx([100.0, 95.0, 105.0])
    with pytest.raises(ValueError):
        comparison.rebase({"A": a, "B": b}, pd.Timestamp("2025-01-01"))


def test_compare_matches_screener_and_statements(client):
    r = client.get("/api/compare", params={"tickers": "NVTK,ACLD,SLVN", "period": "1Y"})
    assert r.status_code == 200
    j = r.json()
    assert [c["ticker"] for c in j["companies"]] == ["NVTK", "ACLD", "SLVN"]
    screen = {row["ticker"]: row for row in screening.universe_rows()["rows"]}
    for c in j["companies"]:
        for k in ("pe", "ev_ebitda", "roic", "operating_margin", "dcf_value", "market_cap"):
            assert c[k] == pytest.approx(screen[c["ticker"]][k]), (c["ticker"], k)
    # Total return over the window = last rebased value / 100 - 1, and every series starts at 100.
    perf = j["performance"]
    assert all(perf["rows"][0][t] == pytest.approx(100.0) for t in ["NVTK", "ACLD", "SLVN", perf["benchmark"]])
    for t, tr in perf["total_return"].items():
        assert perf["rows"][-1][t] == pytest.approx(100 * (1 + tr), abs=1e-3)
    h = j["history"]["NVTK"]
    assert len(h["revenue"]) == len(h["fiscal_years"]) == 5 and h["revenue_growth"][0] is None


def test_compare_validation(client):
    assert client.get("/api/compare", params={"tickers": "NVTK"}).status_code == 422
    assert client.get("/api/compare", params={"tickers": "NVTK,ACLD,SLVN,NVTK,A,B,C"}).status_code == 422
    assert client.get("/api/compare", params={"tickers": "NVTK,ACLD", "period": "2W"}).status_code == 422
    # Duplicates collapse: NVTK twice + ACLD is a valid two-company comparison.
    assert client.get("/api/compare", params={"tickers": "nvtk,NVTK,acld"}).status_code == 200


def test_unknown_company_is_skipped_not_fatal(client):
    r = client.get("/api/compare", params={"tickers": "NVTK,ACLD,ZZZZ"})
    assert r.status_code == 200
    assert [s["ticker"] for s in r.json()["skipped"]] == ["ZZZZ"]
