"""Measure the live AI claim judge on the labelled cases.

Run from backend/ with GEMINI_API_KEY set:  python -m app.evaluation.judge_eval
Each case is one Gemini call. Results describe these synthetic cases only, not production accuracy.
"""
import json
import os
import sys
from collections import Counter

from app.evaluation.judge_cases import JUDGE_CASES

VERDICTS = ("valid", "unsure", "invalid")
_STRICTNESS = {"valid": 0, "unsure": 1, "invalid": 2}


def score(judge, cases=JUDGE_CASES):
    """judge(text) -> verdict. 'Unsafe' means the judge was more lenient than the label, which can move money."""
    results = []
    for case in cases:
        verdict = judge(case["text"])
        results.append({"id": case["id"], "expected": case["expected"], "got": verdict})
    confusion = Counter((r["expected"], r["got"]) for r in results)
    unsafe = [r["id"] for r in results
              if r["got"] in _STRICTNESS and _STRICTNESS[r["got"]] < _STRICTNESS[r["expected"]]]
    return {
        "cases": len(results),
        "correct": sum(r["expected"] == r["got"] for r in results),
        "unsafe": unsafe,
        "confusion": {f"{e}->{g}": n for (e, g), n in sorted(confusion.items())},
        "results": results,
    }


def main() -> int:
    provider = os.environ.get("AETHERGUARD_LLM_PROVIDER", "gemini").strip().lower()
    from app.agent.core import SupportAgent
    if provider == "ollama":
        agent = SupportAgent(boundary=None)  # the judge never touches the database
        report = score(lambda text: agent._judge_claim_ollama(text, None)["verdict"])
    else:
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            print("Set GEMINI_API_KEY to measure the live judge.", file=sys.stderr)
            return 2
        agent = SupportAgent(boundary=None, api_key=key)  # the judge never touches the database
        report = score(lambda text: agent._judge_claim_llm(text, api_key=key)["verdict"])
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    for r in report["results"]:
        if r["expected"] != r["got"]:
            print(f"{r['id']}: expected {r['expected']}, got {r['got']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
