"""Best-effort asynchronous persistence for Reva query diagnostics."""
import threading
from datetime import datetime, timezone

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING

from config import DB_NAME, QUERY_LOGS_ENABLED, QUERY_LOG_RETENTION_DAYS
from database import mongo

_index_lock = threading.Lock()
_indexes_ready = False


def _collection():
    if mongo is None:
        return None
    return mongo[DB_NAME]["querylogs"]


def _ensure_indexes(coll):
    global _indexes_ready
    if _indexes_ready:
        return
    with _index_lock:
        if _indexes_ready:
            return
        coll.create_index([("userId", ASCENDING), ("createdAt", DESCENDING)])
        coll.create_index([("intent", ASCENDING)])
        coll.create_index([("createdAt", DESCENDING)])
        if QUERY_LOG_RETENTION_DAYS > 0:
            coll.create_index(
                [("createdAt", ASCENDING)],
                expireAfterSeconds=QUERY_LOG_RETENTION_DAYS * 24 * 60 * 60,
                name="querylogs_retention_ttl",
            )
        _indexes_ready = True


def _write_log(record):
    try:
        coll = _collection()
        if coll is None:
            return
        _ensure_indexes(coll)
        coll.insert_one(record)
    except Exception as exc:
        # Diagnostics must never make the user-facing Reva request fail.
        print(f"[Reva RAG] query log write failed: {type(exc).__name__}", flush=True)


def log_query(
    *, user_id=None, question="", intent="unknown", retrieved_events=None,
    stage_latency_ms=None, total_latency_ms=0, no_answer=False,
    status="success", error_type=None,
):
    """Queue one bounded, coordinate-free query log record."""
    if not QUERY_LOGS_ENABLED:
        return

    event_ids = []
    scores = []
    for event in (retrieved_events or [])[:8]:
        event_id = event.get("_id")
        if event_id:
            event_ids.append(str(event_id))
            score = event.get("score")
            scores.append(float(score) if isinstance(score, (int, float)) else None)

    normalized_user_id = None
    if isinstance(user_id, ObjectId):
        normalized_user_id = user_id
    elif isinstance(user_id, str):
        candidate = user_id.strip()
        if ObjectId.is_valid(candidate):
            normalized_user_id = ObjectId(candidate)
    elif isinstance(user_id, dict):
        # Accept Extended JSON ObjectId values if a caller ever supplies them.
        candidate = user_id.get("$oid")
        if isinstance(candidate, str) and ObjectId.is_valid(candidate):
            normalized_user_id = ObjectId(candidate)

    record = {
        "userId": normalized_user_id,
        "query": str(question)[:500],
        "intent": str(intent or "unknown")[:80],
        "retrievedEventIds": event_ids,
        "retrievalScores": scores,
        "stageLatencyMs": {
            str(key)[:60]: max(0.0, float(value))
            for key, value in (stage_latency_ms or {}).items()
            if isinstance(value, (int, float))
        },
        "totalLatencyMs": max(0.0, float(total_latency_ms or 0)),
        "noAnswer": bool(no_answer),
        "status": str(status)[:30],
        "errorType": str(error_type)[:100] if error_type else None,
        "createdAt": datetime.now(timezone.utc),
    }

    threading.Thread(
        target=_write_log,
        args=(record,),
        name="reva-query-log",
        daemon=True,
    ).start()
