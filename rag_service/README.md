# Reva Python RAG Service

## Module map

- `main.py`: process startup, HTTP server lifecycle, graceful shutdown.
- `config.py`: environment configuration and model/index settings.
- `api.py`: authenticated HTTP endpoints, payload validation, health checks.
- `database.py`: MongoDB client, collection access, Atlas vector-index setup.
- `embeddings.py`: lazy FastEmbed/Groq clients and background warm-up status.
- `indexing.py`: location-event text serialization and embedding writes.
- `intent.py`: GraphState and natural-language intent extraction/fallback classification.
- `retrieval.py`: authorized event retrieval, location-tool routing, evidence formatting.
- `graph.py`: LangGraph node wiring and answer generation.
- `time_queries.py`: existing deterministic time-specific history answers.
- `location_tools.py`: existing public geocoding/location-label tools.

## Compatibility notes

The public endpoints remain `GET /health`, `POST /ask`, `POST /index-event`, and `POST /reindex`. Authorization remains the existing Bearer token contract. Keep this service on the standard-library HTTP server; no FastAPI migration is introduced. The Node.js caller and existing request/response fields are intentionally unchanged.

## Local checks

From this directory, run `python -m compileall -q .` and the existing project tests. Then smoke-test `GET /health`, an authorized `POST /ask`, and `POST /index-event` against a non-production environment.

## Persistent query logs

Reva stores best-effort diagnostics in the MongoDB `querylogs` collection. Records include the bounded question text, intent, retrieved event IDs, vector-search scores when available, per-stage timings, total latency, whether the answer was empty, request status, a safe exception type, and creation time. Raw GPS coordinates and authorization tokens are not copied into query logs.

The writer runs on a daemon background thread. If MongoDB logging is unavailable, the answer flow continues and a short error is written to the service log. This is diagnostic logging, not a durable message queue.

### Configuration

- `QUERY_LOGS_ENABLED=true`: enable logging (default).
- `QUERY_LOG_RETENTION_DAYS=90`: automatically expire records after 90 days. Set to `0` to disable TTL expiration.

Indexes are created automatically on first log write: `userId + createdAt`, `intent`, and `createdAt` (plus a TTL index when retention is enabled). The `userId` field is populated when the caller supplies `userId` or `user_id`; otherwise it is left null rather than guessing which authorized user asked the question. Retrieval scores are null when the MongoDB fallback, rather than vector search, supplies an event.

Example document:

```json
{
  "userId": "ObjectId(...)",
  "query": "Where was I yesterday?",
  "intent": "location_at_time",
  "retrievedEventIds": ["..."],
  "retrievalScores": [0.82],
  "stageLatencyMs": {
    "intentExtraction": 120,
    "locationTools": 2,
    "retrieval": 85,
    "evidence": 1,
    "generation": 640
  },
  "totalLatencyMs": 900,
  "noAnswer": false,
  "status": "success",
  "errorType": null,
  "createdAt": "UTC datetime"
}
```

Questions may contain personal information, so restrict access to this collection to trusted operators and retain logs only as long as needed. No admin-facing query-log API is exposed.


## Offline evaluation

The isolated synthetic benchmark is documented in [EVALUATION_README.md](EVALUATION_README.md). It uses a dedicated `EVAL_MONGO_URI`, a reserved synthetic user ID, 10 fictional location events, and 12 labelled queries. Run `python rag_service/evaluate.py` from the repository root after configuring a separate evaluation database and Groq credentials. It reports Hit@3, Hit@5, phrase-match answer accuracy, and per-query results. Generated `rag_service/evaluation/latest_results.json` is intentionally git-ignored.
