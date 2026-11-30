"""Simple offline evaluation for Reva.

Run from the repository root:
    python rag_service/evaluate.py

Before running, fill in the test user IDs, expected event IDs and answer phrases
in rag_service/evaluation_questions.json.
"""
import json
import sys
from pathlib import Path

# Let this file import the existing RAG modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from retrieval import retrieve_node, evidence_node
from graph import generate_node


DATASET = Path(__file__).parent / "evaluation_questions.json"


def contains_all(answer, phrases):
    """Return True when every expected phrase appears in the answer."""
    answer = answer.lower()
    return all(phrase.lower() in answer for phrase in phrases)


def main():
    questions = json.loads(DATASET.read_text(encoding="utf-8"))

    if len(questions) != 25:
        print(f"Please keep exactly 25 test questions. Found: {len(questions)}")
        return

    hit3 = 0
    hit5 = 0
    answer_correct = 0
    successful = 0

    for number, item in enumerate(questions, start=1):
        # Do not run with unfinished example labels.
        if (
            not item["authorized_user_ids"]
            or any("YOUR_" in value for value in item["authorized_user_ids"])
            or not item["expected_event_ids"]
            or any("YOUR_" in value for value in item["expected_event_ids"])
            or not item["expected_answer_contains"]
            or any("YOUR_" in value for value in item["expected_answer_contains"])
        ):
            print("Fill all YOUR_ placeholders in evaluation_questions.json first.")
            return

        state = {
            "question": item["question"],
            "authorized_user_ids": item["authorized_user_ids"],
            "context": {},
            "intent": "other",
        }

        try:
            # Retrieve the same authorized events used by Reva.
            state.update(retrieve_node(state))
            found_ids = [event["_id"] for event in state.get("events", [])]
            expected_ids = set(item["expected_event_ids"])

            if expected_ids.intersection(found_ids[:3]):
                hit3 += 1
            if expected_ids.intersection(found_ids[:5]):
                hit5 += 1

            # Prepare evidence and ask Reva to generate its answer.
            state.update(evidence_node(state))
            state.update(generate_node(state, config={}))
            answer = state.get("answer", "")

            if contains_all(answer, item["expected_answer_contains"]):
                answer_correct += 1

            successful += 1
            print(f"{number}. {item['question']}")
            print(f"   Hit@3: {bool(expected_ids.intersection(found_ids[:3]))}")
            print(f"   Hit@5: {bool(expected_ids.intersection(found_ids[:5]))}")
            print(f"   Answer correct: {contains_all(answer, item['expected_answer_contains'])}")

        except Exception as error:
            print(f"{number}. ERROR: {error}")

    total = len(questions)
    print("\n===== REVA OFFLINE EVALUATION =====")
    print(f"Hit@3:           {hit3}/{total} = {hit3 / total * 100:.1f}%")
    print(f"Hit@5:           {hit5}/{total} = {hit5 / total * 100:.1f}%")
    print(f"Answer accuracy: {answer_correct}/{total} = {answer_correct / total * 100:.1f}%")


if __name__ == "__main__":
    main()
