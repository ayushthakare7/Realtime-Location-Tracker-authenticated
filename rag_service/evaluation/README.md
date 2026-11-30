# Reva offline RAG evaluation

This harness evaluates the current Python RAG retrieval and answer-generation nodes against a manually labeled golden set.

## Metrics

- **Hit@3**: fraction of evaluated questions for which at least one expected LocationEvent ID occurs in the first three retrieved records.
- **Hit@5**: same calculation over the first five records.
- **Answer accuracy**: fraction of generated answers containing every phrase in `expected_answer_contains` (case-insensitive substring matching).
- Average end-to-end retrieval + generation latency is also reported.

Answer accuracy is deliberately a deterministic phrase-match baseline, not an LLM judge. Choose short, unambiguous expected phrases. A later iteration can add human ratings or a separately calibrated semantic judge.

## Prepare the golden set

Edit `golden_set.json`:

1. Keep 25-30 representative questions covering history summaries, visit duration, timelines, time-specific questions, and authorized-friend comparisons.
2. Replace each `authorized_user_ids` placeholder with the MongoDB ObjectId string of a dedicated synthetic/test account. Add only friend IDs that the test account is allowed to access.
3. Replace `expected_event_ids` with the relevant `locationevents._id` values that should answer that question. Add multiple IDs when multiple events are genuinely relevant.
4. Replace `expected_answer_contains` with one or more short phrases that a correct answer must include.
5. Keep the dataset free of real users' location history. The harness prints answers and writes them to its report.

The harness refuses to run if any case is missing labels. This prevents publishing misleading scores from an unlabelled dataset.

## Run

From the repository root, with the same environment variables and Python dependencies as the RAG service:

```bash
python rag_service/eval_harness.py --dataset rag_service/evaluation/golden_set.json --output rag_service/evaluation/latest_report.json
```

The script uses the existing MongoDB connection, embeddings/vector index, and Groq model configuration. It invokes Reva's existing `retrieve_node`, `evidence_node`, and `generate_node` directly. It does not call the public HTTP endpoint, run intent extraction, or use external geocoding; set each case's `intent` to the intended query category when needed.

## Interpretation

- Hit@3/Hit@5 measure whether relevant labeled events were retrieved, not whether every relevant event was retrieved.
- Answer accuracy is strict phrase coverage. It is useful for regression tracking but does not fully assess factuality, completeness, or tone.
- Run against a stable test database and model configuration when comparing commits.
- The harness applies each case's explicit `authorized_user_ids` through the same retrieval filter used by Reva. Never put production users' IDs or private location data in a committed golden set.
