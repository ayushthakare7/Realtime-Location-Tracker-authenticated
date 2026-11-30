"""Offline evaluation harness for Reva's authorized location-history RAG pipeline.

Run from the repository root:
    python rag_service/eval_harness.py --dataset rag_service/evaluation/golden_set.json

Each case must contain authorized_user_ids, expected_event_ids, and
expected_answer_contains. Use synthetic/test accounts and event records.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from bson import ObjectId

RAG_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RAG_DIR))

from graph import generate_node
from retrieval import evidence_node, retrieve_node


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def score_retrieval(retrieved_ids: list[str], expected_ids: list[str]) -> dict[str, Any]:
    expected = set(expected_ids)
    return {
        "hit_at_3": int(bool(expected.intersection(retrieved_ids[:3]))),
        "hit_at_5": int(bool(expected.intersection(retrieved_ids[:5]))),
        "matched_event_ids": [event_id for event_id in retrieved_ids if event_id in expected],
    }


def score_answer(answer: str, expected_phrases: list[str]) -> dict[str, Any]:
    normalized_answer = _normalize(answer)
    matched = [phrase for phrase in expected_phrases if _normalize(phrase) in normalized_answer]
    return {
        "accurate": int(bool(expected_phrases) and len(matched) == len(expected_phrases)),
        "matched_phrases": matched,
        "missing_phrases": [phrase for phrase in expected_phrases if phrase not in matched],
    }


def load_dataset(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else payload
    if not isinstance(cases, list) or not cases:
        raise ValueError("Dataset must be a non-empty JSON array or an object with a 'cases' array.")
    if len(cases) < 25 or len(cases) > 30:
        raise ValueError(f"Golden set must contain 25-30 cases; found {len(cases)}.")
    required = ("id", "question", "authorized_user_ids", "expected_event_ids", "expected_answer_contains")
    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"Case {index} must be a JSON object.")
        missing = [key for key in required if key not in case]
        if missing:
            raise ValueError(f"Case {index} is missing fields: {', '.join(missing)}.")
        if not isinstance(case["question"], str) or not case["question"].strip():
            raise ValueError(f"Case {index} has an empty question.")
        if not isinstance(case["authorized_user_ids"], list) or not case["authorized_user_ids"]:
            raise ValueError(f"Case {index} needs at least one authorized test-user ObjectId.")
        if not all(isinstance(value, str) and ObjectId.is_valid(value) for value in case["authorized_user_ids"]):
            raise ValueError(f"Case {index} contains an invalid authorized_user_id; use real test-account ObjectId strings.")
        if not isinstance(case["expected_event_ids"], list) or not case["expected_event_ids"]:
            raise ValueError(f"Case {index} needs one or more expected event ObjectIds.")
        if not all(isinstance(value, str) and ObjectId.is_valid(value) for value in case["expected_event_ids"]):
            raise ValueError(f"Case {index} contains an invalid expected_event_id; use real LocationEvent ObjectId strings.")
        if not isinstance(case["expected_answer_contains"], list) or not case["expected_answer_contains"]:
            raise ValueError(f"Case {index} needs expected_answer_contains phrases.")
        if not all(isinstance(value, str) and value.strip() and not value.startswith("REPLACE_") for value in case["expected_answer_contains"]):
            raise ValueError(f"Case {index} still contains an answer-phrase placeholder.")
    return cases


def evaluate_case(case: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    state = {
        "question": case["question"],
        "authorized_user_ids": case["authorized_user_ids"],
        "context": case.get("context", {}),
        "intent": case.get("intent", "other"),
    }

    # Invoke the same authorized retrieval and evidence-preparation nodes used
    # by the production graph. No user IDs are inferred or added by this tool.
    retrieved = retrieve_node(state)
    state.update(retrieved)
    event_ids = [str(event.get("_id", "")) for event in state.get("events", [])]
    state.update(evidence_node(state))

    # Generate against precisely the retrieved evidence. Skip external
    # geocoding and intent extraction so this measures retrieval + grounding.
    generated = generate_node(state, config={})
    answer = str(generated.get("answer", ""))
    retrieval_score = score_retrieval(event_ids, case["expected_event_ids"])
    answer_score = score_answer(answer, case["expected_answer_contains"])

    return {
        "id": case["id"],
        "question": case["question"],
        "retrieved_event_ids": event_ids,
        **retrieval_score,
        "answer": answer,
        **answer_score,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Reva RAG retrieval and answer grounding.")
    parser.add_argument("--dataset", type=Path, required=True, help="Path to the golden-set JSON file.")
    parser.add_argument("--output", type=Path, default=None, help="Optional path for the detailed JSON report.")
    args = parser.parse_args()

    try:
        cases = load_dataset(args.dataset)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Dataset error: {exc}", file=sys.stderr)
        return 2

    results = []
    for index, case in enumerate(cases, start=1):
        print(f"[{index}/{len(cases)}] Evaluating {case['id']}: {case['question']}")
        try:
            results.append(evaluate_case(case))
        except Exception as exc:
            results.append({
                "id": case["id"],
                "question": case["question"],
                "error": f"{type(exc).__name__}: {exc}",
                "hit_at_3": 0,
                "hit_at_5": 0,
                "accurate": 0,
            })
            print(f"  ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)

    total = len(results)
    successful = [row for row in results if "error" not in row]
    denominator = len(successful) or 1
    report = {
        "dataset": str(args.dataset),
        "total_cases": total,
        "successful_cases": len(successful),
        "failed_cases": total - len(successful),
        "hit_at_3": round(sum(row.get("hit_at_3", 0) for row in successful) / denominator, 4),
        "hit_at_5": round(sum(row.get("hit_at_5", 0) for row in successful) / denominator, 4),
        "answer_accuracy": round(sum(row.get("accurate", 0) for row in successful) / denominator, 4),
        "average_latency_ms": round(
            sum(row.get("latency_ms", 0) for row in successful) / denominator, 1
        ),
        "results": results,
    }

    print("\n=== REVA OFFLINE EVALUATION ===")
    print(f"Cases:            {total}")
    print(f"Successful:       {len(successful)}")
    print(f"Failed:           {total - len(successful)}")
    print(f"Hit@3:            {report['hit_at_3']:.1%}")
    print(f"Hit@5:            {report['hit_at_5']:.1%}")
    print(f"Answer accuracy:  {report['answer_accuracy']:.1%}")
    print(f"Average latency:  {report['average_latency_ms']} ms")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Detailed report:  {args.output}")

    return 1 if report["failed_cases"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
