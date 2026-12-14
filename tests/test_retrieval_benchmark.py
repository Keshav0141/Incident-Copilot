import unittest

from benchmarks.retrieval_benchmark import ndcg, reciprocal_rank


class RetrievalBenchmarkMetricTests(unittest.TestCase):
    def test_reciprocal_rank_is_first_relevant_position(self):
        ranked = [{"filepath": "a.md"}, {"filepath": "b.md"}]
        self.assertEqual(reciprocal_rank("b.md", ranked), 0.5)

    def test_missing_expected_file_has_zero_reciprocal_rank(self):
        self.assertEqual(reciprocal_rank("missing.md", [{"filepath": "a.md"}]), 0.0)

    def test_ndcg_rewards_higher_rank(self):
        ranked = [{"filepath": "a.md"}, {"filepath": "b.md"}]
        self.assertGreater(ndcg("a.md", ranked, 2), ndcg("b.md", ranked, 2))


if __name__ == "__main__":
    unittest.main()
