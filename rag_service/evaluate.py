"""Run Reva's simple offline retrieval and answer evaluation.

Run from the repository root:
    python rag_service/evaluate.py

The private generated dataset is preferred. The public template is used only
when the private dataset has not been generated.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from retrieval import retrieve_node, evidence_node
from graph import generate_node

HERE = Path(__file__).parent
PRIVATE_DATASET = HERE / "evaluation_questions.local.json"
TEMPLATE_DATASET = HERE / "evaluation_questions.json"
DATASET = PRIVATE_DATASET if PRIVATE_DATASET.exists() else TEMPLATE_DATASET


def contains_all(answer, phrases):
    answer = answer.lower()
    return all(phrase.lower() in answer for phrase in phrases)


def main():
    questions = json.loads(DATASET.read_text(encoding="utf-8"))
    if not questions:
        print("Dataset is empty. Generate it first.")
        return

    hit3 = 0
    hit5 = 0
    answer_correct = 0
    successful = 0

    for number, item in enumerate(questions, start=1):
        state = {
            "question": item["question"],
            "authorized_user_ids": item["authorized_user_ids"],
            "context": {},
            "intent": "other",
        }

        try:
            state.update(retrieve_node(state))
            found_ids = [event["_id"] for event in state.get("events", [])]
            expected_ids = set(item["expected_event_ids"])
            got_hit3 = bool(expected_ids.intersection(found_ids[:3]))
            got_hit5 = bool(expected_ids.intersection(found_ids[:5]))

            if got_hit3:
                hit3 += 1
            if got_hit5:
                hit5 += 1

            state.update(evidence_node(state))
            state.update(generate_node(state, config={}))
            correct = contains_all(
                state.get("answer", ""),
                item["expected_answer_contains"],
            )
            if correct:
                answer_correct += 1

            successful += 1
            print(f"{number}. {item['question']}")
            print(f"   Hit@3: {got_hit3} | Hit@5: {got_hit5} | Answer correct: {correct}")

        except Exception as error:
            print(f"{number}. ERROR: {error}")

    if successful == 0:
        print("No questions completed successfully.")
        return

    print("\n===== REVA OFFLINE EVALUATION =====")
    print(f"Successful questions: {successful}/{len(questions)}")
    print(f"Hit@3:           {hit3}/{successful} = {hit3 / successful * 100:.1f}%")
    print(f"Hit@5:           {hit5}/{successful} = {hit5 / successful * 100:.1f}%")
    print(f"Answer accuracy: {answer_correct}/{successful} = {answer_correct / successful * 100:.1f}%")


if __name__ == "__main__":
    main()
