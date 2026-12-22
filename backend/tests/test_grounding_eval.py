"""The adversarial grounding evaluation, run on three companies with thresholds the check must keep."""
import pytest

from app.ai import evaluation


@pytest.fixture(scope="module")
def res():
    return evaluation.run(tickers=["NVTK", "ACLD", "QNTV"], per_kind=3)


@pytest.mark.parametrize("kind", ["wrong_number", "wrong_unit", "wrong_period", "wrong_citation", "fabricated_number"])
def test_targeted_errors_are_caught(res, kind):
    t = res["mutations"][kind]
    assert t["cases"] >= 10
    assert t["new_caught"] / t["cases"] >= 0.95
    assert t["new_caught"] > t["old_caught"]


def test_keyword_screen_catches_phrased_unsupported_claims(res):
    t = res["mutations"]["unsupported_claim"]
    assert t["new_caught"] / t["cases"] >= 0.5


def test_correct_content_is_not_flagged(res):
    for kind in ("genuine", "llm_style"):
        numbers, new_flags, _, _ = res["false_rejection"][kind]
        assert numbers > 50 and new_flags == 0


def test_report_renders(res):
    md = evaluation.report(res)
    assert "| Wrong unit" in md and "false rejection" in md
