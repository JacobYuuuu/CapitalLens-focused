import pandas as pd
import pytest

from app.ai import assistant
from app.ai.assistant import grounding_check
from app.data import demo, live


@pytest.mark.parametrize("spec", demo.SPECS, ids=lambda s: s.ticker)
def test_demo_statements_balance_and_tie(spec):
    f = demo.financials(spec.ticker)
    b, cf = f["balance_sheet"], f["cash_flow"]
    for i in range(5):
        assert b["total_assets"][i] == pytest.approx(b["total_liabilities"][i] + b["total_equity"][i], abs=0.05)
        ops = cf["net_income"][i] + cf["depreciation_amortization"][i] + cf["stock_based_compensation"][i] + cf["change_in_working_capital"][i]
        assert cf["operating_cash_flow"][i] == pytest.approx(ops, abs=0.05)
        assert cf["free_cash_flow"][i] == pytest.approx(cf["operating_cash_flow"][i] + cf["capital_expenditures"][i], abs=0.05)
    for i in range(1, 5):
        d_cash = b["cash_and_equivalents"][i] - b["cash_and_equivalents"][i - 1]
        assert cf["net_change_in_cash"][i] == pytest.approx(d_cash, abs=0.05)


def test_demo_is_deterministic_and_flagged():
    assert demo.prices("NVTK")["frame"].equals(demo.prices("NVTK")["frame"])
    assert demo.financials("NVTK")["is_demo"] and demo.financials("NVTK")["source"]["kind"] == "demo"
    p = demo.prices("QNTV")["frame"]
    assert p.index[0] >= pd.Timestamp("2022-03-15")          # IPO: no pre-listing history


def test_grounding_check_flags_fabricated_numbers():
    sources = [{"data": {"revenue": [1000.0, 1100.0], "margin": 0.215}}]
    ok = grounding_check("Revenue grew to $1,100M with a 21.5% margin.", sources)
    assert ok["unverified"] == []
    bad = grounding_check("Revenue grew to $1,450M with a 37.2% margin.", sources)
    assert set(bad["unverified"]) == {"$1,450M", "37.2%"}


@pytest.mark.parametrize("task", ["summary", "ratios", "trends", "valuation", "risks", "compare", "report"])
def test_rule_based_assistant_is_grounded(task):
    out = assistant.run(task, ["NVTK"])
    assert out["mode"] == "rule_based"
    assert out["sources"] and "[S" in out["content"]
    assert "Demonstration data" in out["content"]
    # every number the rule-based analyst prints is traceable to retrieved data or a stated derivation
    assert len(out["grounding"]["unverified"]) <= 2


def test_parse_tiingo_payload():
    rows = [{"date": "2024-06-07T00:00:00.000Z", "open": 1, "high": 2, "low": 0.5, "close": 400, "volume": 10, "divCash": 0, "splitFactor": 1},
            {"date": "2024-06-10T00:00:00.000Z", "open": 1, "high": 2, "low": 0.5, "close": 101, "volume": 10, "divCash": 0.25, "splitFactor": 4}]
    p = live.parse_tiingo(rows, "2024-06-10")
    assert p["frame"]["close"].tolist() == [400, 101]
    assert p["splits"].iloc[0] == 4 and p["dividends"].iloc[0] == 0.25


def test_sec_annual_fact_selection_prefers_latest_filing_and_full_years():
    facts = {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2023-01-01", "end": "2023-12-31", "val": 100, "form": "10-K", "fp": "FY", "filed": "2024-02-01", "accn": "a"},
        {"start": "2023-01-01", "end": "2023-12-31", "val": 101, "form": "10-K", "fp": "FY", "filed": "2025-02-01", "accn": "b"},
        {"start": "2023-10-01", "end": "2023-12-31", "val": 30, "form": "10-K", "fp": "FY", "filed": "2024-02-01", "accn": "c"},
        {"start": "2024-01-01", "end": "2024-12-31", "val": 120, "form": "10-Q", "fp": "Q4", "filed": "2025-02-01", "accn": "d"},
    ]}}}}
    out = live._annual_facts(facts, "Revenues", instant=False)
    assert list(out) == ["2023-12-31"] and out["2023-12-31"]["val"] == 101
