# Reva Offline Evaluation

This evaluates Reva using fictional location events owned by a reserved synthetic test user. It does not read real users' location histories.

## Metrics

- **Hit@3**: percentage of labelled questions with at least one expected event ID in the first 3 retrieved results.
- **Hit@5**: same calculation using the first 5 retrieved results.
- **Phrase-match answer accuracy**: percentage of generated answers containing at least one expected phrase, case-insensitively.

Phrase matching is a simple literal check, not semantic equivalence. Results are specific to this synthetic dataset and configured model.

## Isolated MongoDB setup

1. Create a dedicated MongoDB database for evaluation, preferably with a separate database user/connection string that has access only to that database.
2. Add these variables to a local .env file. Never commit credentials:

   \`\`\`env
   EVAL_MONGO_URI=mongodb+srv://<evaluation-user>:<password>@<cluster>/
   EVAL_MONGO_DB_NAME=reva_evaluation
   GROQ_API_KEY=<your-groq-key>
   GROQ_MODEL=openai/gpt-oss-120b
   \`\`\`

3. EVAL_MONGO_URI is mandatory. The script never falls back to production MONGO_URI. EVAL_MONGO_DB_NAME must differ from MONGO_DB_NAME.
4. Create the Vector Search index in the Atlas UI before running the evaluator. Use the exact index name configured by Reva (`location_event_vector_index_384`) and the same fields: `embedding` as a 384-dimensional cosine vector, plus `userId` and `recordedAt` as filter fields. Wait until Atlas shows the index status as READY. The evaluator deliberately does not create or poll the index through database commands, which are not available in every Atlas tier/driver combination.
5. Install dependencies from rag_service/requirements.txt.

## Run

From the repository root:

\`\`\`bash
python rag_service/evaluate.py
\`\`\`

The script seeds 10 fictional location events for the fixed synthetic user ID, embeds them with Reva's FastEmbed model, and runs 12 labelled questions through the actual LangGraph retrieval and answer-generation workflow. It assumes the Atlas Vector Search index already exists and is READY. It prints Hit@3, Hit@5, phrase-match answer accuracy, and average latency. Per-question details are saved to rag_service/evaluation/latest_results.json.

To rerun without reseeding:

\`\`\`bash
python rag_service/evaluate.py --no-seed
\`\`\`

The script replaces only records for its reserved synthetic user ID inside the isolated evaluation database. Do not point EVAL_MONGO_URI at a production-only database.

## Labels

Add questions to golden_set.json with id, question, expectedEventIds, and expectedPhrases. Expected event IDs must refer to fixture events. Add fictional events when more evidence is required.
