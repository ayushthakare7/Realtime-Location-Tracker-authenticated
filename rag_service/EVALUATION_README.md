# Simple Reva offline evaluation

The private dataset is generated from your own Reva location events. You do not need to write questions or copy event IDs manually.

## 1. Generate your private dataset

Configure the Python RAG service environment and install its dependencies. From the repository root, run:

```bash
python rag_service/generate_evaluation_dataset.py YOUR_MONGODB_USER_ID
```

Replace the argument with the MongoDB ObjectId of your own Reva account. Find it in the `_id` field of your account document in MongoDB Atlas Data Explorer or MongoDB Compass.

The generator:
- Reads only events whose `userId` matches the supplied account ID.
- Creates up to 25 questions from recent events.
- Creates date-level questions for days with one distinct place.
- Creates time-specific questions for days with multiple places.
- For time-specific questions, expected events must be at the same place within 30 minutes before or after the reference time.
- Limits repeated answers from one place so one location does not dominate the dataset.
- Exports event IDs, place names, and question date/time only. It does not export coordinates.
- Writes to `rag_service/evaluation_questions.local.json`.

Do not commit or share this private generated file. Ensure `evaluation_questions.local.json` is listed in `.gitignore`.

## 2. Run evaluation

```bash
python rag_service/evaluate.py
```

The evaluator uses the private generated dataset when it exists. Otherwise, it falls back to the example `evaluation_questions.json` template.

The evaluator needs MongoDB, the embedding model/vector index (or configured MongoDB fallback), and Groq credentials for answer generation.

## 3. Metrics

- **Hit@3**: at least one expected event appears in the first 3 retrieved events.
- **Hit@5**: at least one expected event appears in the first 5 retrieved events.
- **Answer accuracy**: all expected answer phrases appear in the generated answer, ignoring capitalization.

Retrieval metrics use the number of questions whose retrieval completed successfully as their denominator. Answer accuracy uses the number whose answer generation completed successfully. A failed answer-generation call therefore does not remove a successful retrieval result from Hit@3 or Hit@5.
