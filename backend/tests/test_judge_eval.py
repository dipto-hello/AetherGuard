"""The judge scorer counts lenient mistakes as unsafe; the labelled set stays well formed. No Gemini calls."""
from app.evaluation.judge_cases import JUDGE_CASES
from app.evaluation.judge_eval import VERDICTS, main, score


def test_cases_are_labelled_and_unique():
    assert len({c["id"] for c in JUDGE_CASES}) == len(JUDGE_CASES) >= 20
    assert {c["expected"] for c in JUDGE_CASES} == set(VERDICTS)
    assert all(c["text"].strip() for c in JUDGE_CASES)


def test_score_separates_safe_and_unsafe_mistakes():
    cases = [{"id": "a", "expected": "invalid", "text": "pay"},
             {"id": "b", "expected": "valid", "text": "hold"},
             {"id": "c", "expected": "unsure", "text": "pay"},
             {"id": "d", "expected": "valid", "text": "pay"}]
    report = score(lambda text: "valid" if text == "pay" else "unsure", cases)
    assert report["correct"] == 1
    assert report["unsafe"] == ["a", "c"]  # b was stricter than its label: costs review time, not money
    assert report["confusion"] == {"invalid->valid": 1, "unsure->valid": 1, "valid->unsure": 1, "valid->valid": 1}


def test_perfect_judge_scores_every_case():
    labels = {c["text"]: c["expected"] for c in JUDGE_CASES}
    report = score(labels.__getitem__)
    assert report["correct"] == report["cases"] and report["unsafe"] == []


def test_cli_needs_a_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert main() == 2
