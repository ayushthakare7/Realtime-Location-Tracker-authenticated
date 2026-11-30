"""Generate a private Reva evaluation dataset from one user's own events.

Run from the repository root:
    python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID

Only event IDs and short place/event descriptions are written to the local dataset.
Coordinates and other users' events are not exported.
"""
import json
import sys
from pathlib import Path

from bson import ObjectId
from database import collection, mongo
from config import DB_NAME

OUTPUT = Path(__file__).parent / "evaluation_questions.local.json"
LIMIT = 25


def main():
    if len(sys.argv) != 2 or not ObjectId.is_valid(sys.argv[1]):
        print("Usage: python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID")
        return

    user_id = ObjectId(sys.argv[1])

    # Query only the account ID explicitly supplied by the user.
    events = list(
        collection().find(
            {"userId": user_id},
            {
                "_id": 1,
                "eventType": 1,
                "placeName": 1,
                "summary": 1,
                "recordedAt": 1,
                "startAt": 1,
            },
        ).sort("recordedAt", -1).limit(200)
    )

    questions = []
    used_ids = set()

    for event in events:
        event_id = str(event.get("_id", ""))
        if not event_id or event_id in used_ids:
            continue

        place = str(event.get("placeName") or "").strip()
        event_type = str(event.get("eventType") or "location").strip()
        summary = str(event.get("summary") or "").strip()

        # Skip events that do not contain enough information for a useful
        # expected answer. Never export latitude/longitude.
        expected_phrase = place or summary
        if not expected_phrase:
            continue

        if place:
            question = f"What was recorded during my {event_type} event at {place}?"
        else:
            question = f"What happened in my recorded event: {summary[:100]}?"

        questions.append({
            "id": f"Q{len(questions) + 1:02d}",
            "question": question,
            "authorized_user_ids": [str(user_id)],
            "expected_event_ids": [event_id],
            "expected_answer_contains": [expected_phrase],
        })
        used_ids.add(event_id)

        if len(questions) == LIMIT:
            break

    if not questions:
        print("No usable location events found for this account.")
        print("Check the user ID and confirm your account has location history.")
        return

    OUTPUT.write_text(
        json.dumps(questions, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Created {len(questions)} private evaluation questions:")
    print(OUTPUT)
    if len(questions) < LIMIT:
        print(f"Only {len(questions)} usable events were found. The evaluator will use these.")
    print("This file is git-ignored and should not be committed or shared.")


if __name__ == "__main__":
    main()
