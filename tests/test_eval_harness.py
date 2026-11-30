import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rag_service"))
from eval_harness import score_answer, score_retrieval


class EvaluationMetricTests(unittest.TestCase):
    def test_hit_at_k_uses_expected_event_intersection(self):
        result = score_retrieval(
            ["event-a", "event-b", "event-c", "event-d", "event-e"],
            ["event-c", "event-z"],
        )
        self.assertEqual(result["hit_at_3"], 1)
        self.assertEqual(result["hit_at_5"], 1)
        self.assertEqual(result["matched_event_ids"], ["event-c"])

    def test_hit_at_3_can_be_zero_while_hit_at_5_is_one(self):
        result = score_retrieval(
            ["event-a", "event-b", "event-c", "event-d", "event-e"],
            ["event-e"],
        )
        self.assertEqual(result["hit_at_3"], 0)
        self.assertEqual(result["hit_at_5"], 1)

    def test_answer_accuracy_requires_all_expected_phrases(self):
        result = score_answer(
            "You visited the university for 45 minutes.",
            ["university", "45 minutes"],
        )
        self.assertEqual(result["accurate"], 1)
        self.assertEqual(result["missing_phrases"], [])

    def test_answer_accuracy_fails_when_one_phrase_is_missing(self):
        result = score_answer(
            "You visited the university.",
            ["university", "45 minutes"],
        )
        self.assertEqual(result["accurate"], 0)
        self.assertEqual(result["missing_phrases"], ["45 minutes"])

    def test_answer_matching_is_case_and_whitespace_insensitive(self):
        result = score_answer("Visited   UNIVERSITY", ["visited university"])
        self.assertEqual(result["accurate"], 1)


if __name__ == "__main__":
    unittest.main()
