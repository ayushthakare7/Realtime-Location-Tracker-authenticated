# Simple Reva offline evaluation

The evaluation dataset is generated from your own Reva location events. You do not need to write questions or copy event IDs manually.

## 1. Generate your private dataset

Make sure the Python RAG service environment is configured and the dependencies are installed. From the repository root, run:

```bash
python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID
```

Replace `YOUR_MONGODB_USER_ID` with the MongoDB ObjectId of your own Reva account. You can copy it from the `_id` field of your account document in MongoDB Atlas Data Explorer or MongoDB Compass.

The generator:
- Reads only events whose `userId` matches the ID you supplied.
- Creates up to 25 questions from your existing events.
- Uses the event's place or summary as a simple expected-answer phrase.
- Does not export latitude/longitude.
- Writes to `rag_service/evaluation_questions.local.json`, which is ignored by Git.

Do not commit or share this private generated file.

## 2. Run evaluation

```bash
python rag_service/evaluate.py
```

The evaluator automatically uses `evaluation_questions.local.json`. It falls back to the example `evaluation_questions.json` only if the private file does not exist.

The evaluator uses Reva's current retrieval and answer generation code. It needs MongoDB, the embedding model/vector index (or configured MongoDB fallback), and Groq credentials.

## 3. Metrics

- **Hit@3**: at least one expected event appears in the first 3 retrieved events.
- **Hit@5**: at least one expected event appears in the first 5 retrieved events.
- **Answer accuracy**: all expected phrases appear in the generated answer, ignoring capitalization.

This is a simple phrase-match check, not a full human or LLM factuality review. The metrics are calculated over successfully completed questions.
