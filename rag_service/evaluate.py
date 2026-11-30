"""Run Reva's simple offline retrieval and answer evaluation.

Run from the repository root:
    python rag_service/evaluate.py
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
    answer = answer.casefold()
    return all(phrase.casefold() in answer for phrase in phrases)


def main():
    if not DATASET.exists():
        print("Dataset not found. Generate it first.")
        return

    questions = json.loads(DATASET.read_text(encoding="utf-8"))
    if not questions:
        print("Dataset is empty. Generate it again.")
        return

    retrieval_hit3 = 0
    retrieval_hit5 = 0
    retrieval_completed = 0
    answer_correct = 0
    answer_completed = 0

    for number, item in enumerate(questions, start=1):
        state = {
            "question": item["question"],
            "authorized_user_ids": item["authorized_user_ids"],
            "context": {},
            "intent": "other",
        }

        print(f"{number}. {item['question']}")
        try:
            state.update(retrieve_node(state))
            found_ids = [str(event["_id"]) for event in state.get("events", [])]
            expected_ids = {str(event_id) for event_id in item["expected_event_ids"]}

            got_hit3 = bool(expected_ids.intersection(found_ids[:3]))
            got_hit5 = bool(expected_ids.intersection(found_ids[:5]))
            retrieval_hit3 += int(got_hit3)
            retrieval_hit5 += int(got_hit5)
            retrieval_completed += 1

            print(f"   Hit@3: {got_hit3} | Hit@5: {got_hit5}")

        except Exception as error:
            print(f"   RETRIEVAL ERROR: {error}")
            continue

        try:
            state.update(evidence_node(state))
            state.update(generate_node(state, config={}))
            correct = contains_all(
                state.get("answer", ""),
                item["expected_answer_contains"],
            )
            answer_correct += int(correct)
            answer_completed += 1
            print(f"   Answer correct: {correct}")
        except Exception as error:
            print(f"   ANSWER ERROR: {error}")

    print("\n===== REVA OFFLINE EVALUATION =====")
    print(f"Questions in dataset: {len(questions)}")

    if retrieval_completed:
        print(f"Retrieval evaluations: {retrieval_completed}/{len(questions)}")
        print(f"Hit@3: {retrieval_hit3}/{retrieval_completed} = {retrieval_hit3 / retrieval_completed * 100:.1f}%")
        print(f"Hit@5: {retrieval_hit5}/{retrieval_completed} = {retrieval_hit5 / retrieval_completed * 100:.1f}%")
    else:
        print("No retrieval questions completed successfully.")

    if answer_completed:
        print(f"Answer evaluations: {answer_completed}/{len(questions)}")
        print(f"Answer accuracy: {answer_correct}/{answer_completed} = {answer_correct / answer_completed * 100:.1f}%")
    else:
        print("No answer-generation questions completed successfully.")


if __name__ == "__main__":
    main()
