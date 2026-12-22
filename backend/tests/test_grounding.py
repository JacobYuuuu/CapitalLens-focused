"""Unit tests for the assistant's grounding check (app/ai/grounding.py)."""
import pytest

from app.ai.grounding import check

SOURCES = [
    {"id": "S1", "label": "profile", "data": {"name": "Demo Co"}},
    {"id": "S2", "label": "income statement",
     "data": {"fiscal_years": [2023, 2024, 2025], "revenue": [1000.0, 1100.0, 1250.0], "capital_expenditures": [-80.0, -90.0, -120.0]}},
    {"id": "S3", "label": "ratios", "data": {"fiscal_years": [2023, 2024, 2025], "operating_margin": [0.20, 0.215, 0.23], "pe": 18.4}},
]


def statuses(text):
    return [d["status"] for d in check(text, SOURCES)["details"]]


def test_correct_numbers_in_their_cited_source_pass():
    r = check("Revenue was $1,250M in FY2025 [S2] and the operating margin was 23.0% [S3]; P/E is 18.4x [S3].", SOURCES)
    assert r["numbers_checked"] == 3 and r["verified"] == 3 and r["issues"] == []


@pytest.mark.parametrize("text", ["Revenue was $1.25B [S2].", "Revenue was $1.3B [S2].", "Revenue was $1.25 billion [S2].",
                                  "Revenue was 1,250 million [S2].", "Revenue was $1,250M [S2]."])
def test_amounts_are_compared_in_millions_at_the_precision_written(text):
    assert statuses(text) == ["verified"]


def test_tolerance_is_half_a_unit_of_the_last_digit():
    assert statuses("Margin 21.5% [S3].") == ["verified"]
    assert statuses("Margin 21.6% [S3].") == ["unmatched"]      # 21.55% to 21.65% does not contain 21.5%
    assert statuses("Margin 22% [S3].") == ["verified"]         # 21.5% rounds to 22%: the tolerance includes its edges
    assert statuses("Margin 24% [S3].") == ["unmatched"]        # 23.5% to 24.5% holds none of 20.0%, 21.5%, 23.0%
    assert statuses("Revenue was $1.1B [S2].") == ["verified"]   # 1,050 to 1,150 contains 1,100


def test_small_whole_percentages_are_checked():
    """The old check skipped every whole number up to 10, so "margin of 7%" was never verified."""
    assert statuses("Margin of 7% [S3].") == ["unmatched"]


def test_wrong_unit_is_rejected_and_explained():
    r = check("Operating margin was 23.0x [S3].", SOURCES)
    assert r["details"][0]["status"] == "unmatched" and "different unit" in r["details"][0]["reason"]
    assert statuses("Revenue was $1,250B [S2].") == ["unmatched"]


def test_wrong_fiscal_year_is_rejected():
    r = check("Revenue was $1,100M in FY2025 [S2].", SOURCES)
    assert r["details"][0]["status"] == "wrong_period" and "FY2024" in r["details"][0]["reason"]
    assert statuses("FY2024: 21.5% [S3]") == ["verified"]
    assert statuses("FY2023: 21.5% [S3]") == ["wrong_period"]


def test_citation_must_contain_the_number():
    r = check("Revenue was $1,250M [S1].", SOURCES)
    assert r["details"][0]["status"] == "wrong_source" and "S2" in r["details"][0]["reason"]
    assert statuses("Revenue was $1,250M.") == ["uncited"]


def test_citation_scope_is_the_sentence_and_trailing_citations_attach_backwards():
    assert statuses("Revenue was $1,250M. [S2]") == ["verified"]
    assert statuses("Revenue was $1,250M [S2]. Margin was 23.0%.") == ["verified", "uncited"]


def test_table_rows_use_the_caption_and_other_rows_citations():
    text = "Latest figures [S3]:\n\n| Metric | Value |\n|---|---|\n| Margin | 23.0% |\n| P/E | 18.4x |\n| Revenue | $1.25B [S2] |"
    assert statuses(text) == ["verified", "verified", "verified"]


def test_dates_years_and_list_numbers_are_not_claims():
    assert check("As of 2026-12-18, in FY2025 and over 5 years [S2].", SOURCES)["numbers_checked"] == 0


def test_registry_codes_are_labels_not_claims():
    """Live SEC profiles describe the industry as "SIC 3571: Electronic Computers"; real AAPL data flagged 3571."""
    r = check("SIC 3571: Electronic Computers [S1]. CIK 320193 [S1]. NAICS code 334111 [S1].", SOURCES)
    assert r["numbers_checked"] == 0 and r["issues"] == []
    # a figure in the same sentence is still checked
    assert statuses("SIC 3571; revenue was $1,250M in FY2025 [S2].") == ["verified"]
    assert statuses("SIC 3571; revenue was $9,999M [S2].") == ["unmatched"]


def test_outflows_may_be_written_as_positive_amounts():
    assert statuses("Capital expenditures were $120M in FY2025 [S2].") == ["verified"]


def test_known_limitation_sign_is_not_checked():
    """Documented in docs/grounding-evaluation.md: matching is on absolute values."""
    assert statuses("Revenue was -$1,250M [S2].") == ["verified"]


@pytest.mark.parametrize("text", ["Management expects margins to expand [S3].", "Consensus estimates call for 20% growth.",
                                  "The company announced a buyback [S2].", "The CEO said demand is strong."])
def test_unsupported_qualitative_claims_are_flagged(text):
    assert check(text, SOURCES)["unsupported_claims"]


@pytest.mark.parametrize("text", ["Guidance is not in the retrieved data.", "Management quality needs primary research (10-K)."])
def test_negated_mentions_are_not_flagged(text):
    assert check(text, SOURCES)["unsupported_claims"] == []


def test_a_block_marked_with_a_fiscal_year_is_period_checked():
    src = SOURCES + [{"id": "S4", "data": {"fiscal_year": 2025, "fcf_conversion": 1.21}}]
    assert [d["status"] for d in check("Conversion was 1.21x in FY2025 [S4].", src)["details"]] == ["verified"]
    assert [d["status"] for d in check("Conversion was 1.21x in FY2023 [S4].", src)["details"]] == ["wrong_period"]


def test_provenance_prefers_the_field_named_in_the_sentence_then_the_latest_year():
    src = [{"id": "S1", "data": {"fiscal_years": [2024, 2025], "roe": [0.5, 0.31], "debt_to_equity": [0.52, 0.48]}}]
    m = check("Debt/equity of 0.5x [S1].", src)["details"][0]["matched"]
    assert m["path"] == "debt_to_equity[2025]"
    m = check("ROE was 0.5x in FY2024 [S1].", src)["details"][0]["matched"]
    assert m["path"] == "roe[2024]"
