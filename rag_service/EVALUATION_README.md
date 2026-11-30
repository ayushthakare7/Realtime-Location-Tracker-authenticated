# Simple Reva offline evaluation

## 1. Fill the dataset
Open `rag_service/evaluation_questions.json`. For each question, replace:
- `YOUR_TEST_USER_OBJECTID`: the MongoDB user ID for your test account.
- `YOUR_EXPECTED_EVENT_OBJECTID`: the ID of the location event(s) that should answer the question.
- `YOUR_EXPECTED_ANSWER_PHRASE`: a short phrase that a correct answer should contain.

You can add multiple expected event IDs and answer phrases to a question. Use test data, not private location history.

## 2. Run
From the repository root, with the RAG service environment variables and Python packages installed:

```bash
python rag_service/evaluate.py
```

The script uses Reva's current retrieval and answer generation code. It needs MongoDB, the embedding model/vector index (or the configured MongoDB fallback), and Groq credentials.

## 3. Metrics
- Hit@3: at least one expected event appears in the first 3 retrieved events.
- Hit@5: at least one expected event appears in the first 5 retrieved events.
- Answer accuracy: all expected phrases appear in the generated answer, ignoring capitalization.

This is a simple phrase-match accuracy check, not a full human or LLM factuality review.
