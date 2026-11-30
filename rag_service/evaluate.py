"""Offline evaluation against an isolated synthetic Reva account."""
import argparse, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "evaluation" / "golden_set.json"

def load_environment():
    from dotenv import load_dotenv
    load_dotenv()
    uri = os.getenv("EVAL_MONGO_URI", "").strip()
    production_uri = os.getenv("MONGO_URI", "").strip()
    if not uri:
        raise RuntimeError("EVAL_MONGO_URI is required. The evaluator never falls back to production MONGO_URI.")
    if production_uri and uri == production_uri:
        raise RuntimeError("EVAL_MONGO_URI must be a separate evaluation connection string, not MONGO_URI.")
    db_name = os.getenv("EVAL_MONGO_DB_NAME", "reva_evaluation").strip()
    production_db = os.getenv("MONGO_DB_NAME", "").strip()
    if production_db and db_name == production_db:
        raise RuntimeError("EVAL_MONGO_DB_NAME must differ from MONGO_DB_NAME.")
    os.environ["MONGO_URI"] = uri
    os.environ["MONGO_DB_NAME"] = db_name
    os.environ["RAG_DISABLE_EMBEDDINGS"] = "false"
    os.environ["RAG_TOP_K"] = "6"
    return db_name

def parse_date(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)

def load_dataset():
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not data.get("events") or not data.get("queries"):
        raise RuntimeError("Dataset must contain events and labelled queries.")
    for item in data["queries"]:
        if not item.get("expectedEventIds") or not item.get("expectedPhrases"):
            raise RuntimeError(f'{item.get("id", "?")} is missing labels.')
    return data

def wait_for_index(database, index_name, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            indexes = database.command({"listSearchIndexes": "locationevents"}).get("cursor", {}).get("firstBatch", [])
            index = next((x for x in indexes if x.get("name") == index_name), None)
            if index and index.get("status") == "READY" and index.get("queryable", True):
                return
            if index and index.get("status") == "FAILED":
                raise RuntimeError(f"Atlas vector index failed: {index}")
        except RuntimeError:
            raise
        except Exception:
            pass
        time.sleep(3)
    raise RuntimeError(f"Atlas vector index {index_name} did not become READY in {timeout}s.")

def seed(data, coll, database, index_name):
    from bson import ObjectId
    from embeddings import embeddings
    from indexing import event_text
    user_id = ObjectId(data["syntheticUserId"])
    coll.delete_many({"userId": user_id})
    vectors = embeddings().embed_documents([event_text(event) for event in data["events"]])
    if len(vectors) != len(data["events"]) or any(len(v) != 384 for v in vectors):
        raise RuntimeError("Embedding model returned unexpected vector dimensions.")
    docs = []
    for event, vector in zip(data["events"], vectors):
        docs.append({
            "_id": ObjectId(event["_id"]), "userId": user_id,
            "username": event["username"], "eventType": event["eventType"],
            "placeName": event["placeName"], "summary": event["summary"],
            "startAt": parse_date(event["startAt"]), "endAt": parse_date(event["endAt"]),
            "durationMinutes": int(event["durationMinutes"]),
            "recordedAt": parse_date(event["recordedAt"]), "embedding": vector,
        })
    coll.insert_many(docs)
    try:
        database.command({"createSearchIndexes": "locationevents", "indexes": [{
            "name": index_name, "type": "vectorSearch", "definition": {"fields": [
                {"type": "vector", "path": "embedding", "numDimensions": 384, "similarity": "cosine"},
                {"type": "filter", "path": "userId"},
                {"type": "filter", "path": "recordedAt"},
            ]}
        }]})
    except Exception as exc:
        if "already exists" not in str(exc).lower() and "duplicate" not in str(exc).lower():
            print(f"Vector index creation note: {type(exc).__name__}: {exc}")
    wait_for_index(database, index_name)
    return user_id

def main():
    parser = argparse.ArgumentParser(description="Evaluate Reva on synthetic location-history data.")
    parser.add_argument("--no-seed", action="store_true", help="Reuse the existing synthetic fixture records.")
    args = parser.parse_args()
    db_name = load_environment()
    data = load_dataset()

    from bson import ObjectId
    from database import mongo, collection
    from config import VECTOR_INDEX, EMBEDDING_MODEL
    from graph import workflow
    from intent import extract_question_intent

    if mongo is None:
        raise RuntimeError("Could not initialize evaluation MongoDB connection.")
    mongo.admin.command("ping")
    coll = collection()
    if args.no_seed:
        user_id = ObjectId(data["syntheticUserId"])
        count = coll.count_documents({"userId": user_id})
        if count != len(data["events"]):
            raise RuntimeError(f"--no-seed expected {len(data['events'])} events, found {count}. Run without --no-seed.")
        wait_for_index(mongo[db_name], VECTOR_INDEX)
    else:
        user_id = seed(data, coll, mongo[db_name], VECTOR_INDEX)

    rows = []
    for item in data["queries"]:
        started = time.perf_counter()
        extracted = extract_question_intent(item["question"])
        result = workflow.invoke({
            "question": item["question"],
            "authorized_user_ids": [str(user_id)],
            "context": {"currentUserId": str(user_id), "authorizedPeople": []},
            "intent": extracted.get("intent", "other"),
        })
        latency = round((time.perf_counter() - started) * 1000, 2)
        events = result.get("events", []) or []
        retrieved_ids = [str(event.get("_id", "")) for event in events]
        expected_ids = set(item["expectedEventIds"])
        answer = str(result.get("answer", "") or "")
        phrase_ok = any(p.lower() in answer.lower() for p in item["expectedPhrases"])
        hit3 = bool(expected_ids.intersection(retrieved_ids[:3]))
        hit5 = bool(expected_ids.intersection(retrieved_ids[:5]))
        rows.append({"item": item, "retrieved_ids": retrieved_ids, "answer": answer,
                     "hit3": hit3, "hit5": hit5, "phrase_ok": phrase_ok, "latency": latency})
        print(f'{item["id"]}: Hit@3={"Y" if hit3 else "N"} Hit@5={"Y" if hit5 else "N"} '
              f'Phrase={"Y" if phrase_ok else "N"} Latency={latency:.0f}ms')

    total = len(rows)
    metrics = {
        "N": total,
        "Hit@3": round(100 * sum(r["hit3"] for r in rows) / total, 2),
        "Hit@5": round(100 * sum(r["hit5"] for r in rows) / total, 2),
        "phraseMatchAnswerAccuracy": round(100 * sum(r["phrase_ok"] for r in rows) / total, 2),
    }
    report = {
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "database": db_name, "syntheticUserId": str(user_id),
        "embeddingModel": EMBEDDING_MODEL, "vectorIndex": VECTOR_INDEX,
        "metrics": metrics,
        "averageLatencyMs": round(sum(r["latency"] for r in rows) / total, 2),
        "results": [{
            "id": r["item"]["id"], "question": r["item"]["question"],
            "expectedEventIds": r["item"]["expectedEventIds"],
            "retrievedEventIds": r["retrieved_ids"],
            "hitAt3": r["hit3"], "hitAt5": r["hit5"],
            "phraseMatch": r["phrase_ok"], "answer": r["answer"], "latencyMs": r["latency"],
        } for r in rows],
    }
    output = ROOT / "evaluation" / "latest_results.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== REVA OFFLINE EVALUATION ===")
    print(f'N = {metrics["N"]} labelled queries')
    print(f'Hit@3 = {metrics["Hit@3"]}%')
    print(f'Hit@5 = {metrics["Hit@5"]}%')
    print(f'Phrase-match answer accuracy = {metrics["phraseMatchAnswerAccuracy"]}%')
    print(f'Average end-to-end latency = {report["averageLatencyMs"]} ms')
    print(f"Detailed report: {output}")
    mongo.close()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Evaluation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
