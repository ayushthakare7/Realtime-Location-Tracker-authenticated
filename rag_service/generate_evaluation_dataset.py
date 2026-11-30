"""Generate a private Reva evaluation dataset from one user's own events.

Run from the repository root:
    python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID

Only event IDs, dates/times, and place names are written locally.
Coordinates and other users' events are never exported.
"""
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from bson import ObjectId
from database import collection

OUTPUT = Path(__file__).parent / "evaluation_questions.local.json"
LIMIT = 25
A_COUNT = 15
MAX_PER_PLACE = 3
FETCH_LIMIT = 1000
LOCAL_OFFSET = timedelta(hours=5, minutes=30)  # IST
TIME_WINDOW_MINUTES = 30


def event_time(event):
    """Return the event's local time, using startAt then recordedAt."""
    value = event.get("startAt") or event.get("recordedAt")
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # MongoDB dates are normally UTC. Treat naive values as UTC.
    if value.utcoffset() is None:
        value = value.replace(tzinfo=None)
    return value + LOCAL_OFFSET


def spread_pick(items, count):
    """Choose items across the full list instead of only its newest end."""
    if count <= 0 or not items:
        return []
    if len(items) <= count:
        return list(items)
    step = (len(items) - 1) / (count - 1) if count > 1 else 0
    return [items[round(i * step)] for i in range(count)]


def main():
    if len(sys.argv) != 2 or not ObjectId.is_valid(sys.argv[1]):
        print("Usage: python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID")
        return

    user_id = ObjectId(sys.argv[1])

    # The explicit userId filter prevents other users' events from being read.
    events = list(
        collection().find(
            {"userId": user_id},
            {"_id": 1, "placeName": 1, "recordedAt": 1, "startAt": 1},
        ).sort("recordedAt", -1).limit(FETCH_LIMIT)
    )

    days = defaultdict(list)
    for event in events:
        place = str(event.get("placeName") or "").strip()
        time = event_time(event)
        if not place or time is None:
            continue
        days[time.date()].append({
            "id": str(event["_id"]),
            "place": place,
            "time": time,
        })

    single_days = []
    multi_days = []
    for day, items in sorted(days.items()):
        unique_places = {item["place"].casefold() for item in items}
        if len(unique_places) == 1:
            single_days.append(day)
        else:
            multi_days.append(day)

    questions = []
    place_use = defaultdict(int)
    used_event_ids = set()

    def add(question, event_ids, place):
        # Each question needs at least one known expected event.
        event_ids = [event_id for event_id in event_ids if event_id]
        if not event_ids:
            return False
        questions.append({
            "id": f"Q{len(questions) + 1:02d}",
            "question": question,
            "authorized_user_ids": [str(user_id)],
            "expected_event_ids": event_ids,
            "expected_answer_contains": [place],
        })
        place_use[place.casefold()] += 1
        used_event_ids.update(event_ids)
        return True

    # Type A: days containing events at only one distinct place.
    # Walk all eligible days so a place cap cannot prematurely stop sampling.
    for day in spread_pick(single_days, len(single_days)):
        if len(questions) >= A_COUNT:
            break
        items = days[day]
        place = items[0]["place"]
        if place_use[place.casefold()] >= MAX_PER_PLACE:
            continue
        add(
            f"Where was I on {day.strftime('%d %B %Y')}?",
            [item["id"] for item in items],
            place,
        )

    # Type B: multi-place days. Expected events are restricted to the same
    # place within +/- 30 minutes of the question's reference time.
    candidates = [
        (day, item)
        for day in multi_days
        for item in sorted(days[day], key=lambda row: row["time"])
    ]
    for day, target in spread_pick(candidates, len(candidates)):
        if len(questions) >= LIMIT:
            break
        place = target["place"]
        if place_use[place.casefold()] >= MAX_PER_PLACE:
            continue
        if target["id"] in used_event_ids:
            continue

        window = timedelta(minutes=TIME_WINDOW_MINUTES)
        expected_ids = [
            item["id"]
            for item in days[day]
            if item["place"].casefold() == place.casefold()
            and abs(item["time"] - target["time"]) <= window
        ]
        when = target["time"].strftime("%I:%M %p")
        add(
            f"Where was I around {when} on {day.strftime('%d %B %Y')}?",
            expected_ids,
            place,
        )

    if not questions:
        print("No usable location events found for this account.")
        print("Check the user ID and confirm events have placeName and a timestamp.")
        return

    OUTPUT.write_text(
        json.dumps(questions, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    type_a = sum("Where was I on " in item["question"] for item in questions)
    type_b = len(questions) - type_a
    print(f"Created {len(questions)} private evaluation questions ({type_a} date questions, {type_b} time questions).")
    print(OUTPUT)
    if len(questions) < LIMIT:
        print(f"Only {len(questions)} suitable questions could be built from the available events.")
    print(f"Type-B expected events use a +/- {TIME_WINDOW_MINUTES}-minute window.")
    print("The file should remain local and must not be committed or shared.")


if __name__ == "__main__":
    main()
