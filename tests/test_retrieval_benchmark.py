import unittest

from benchmarks.retrieval_benchmark import metrics, ndcg, reciprocal_rank, vector_rank


class RetrievalBenchmarkMetricTests(unittest.TestCase):
    def test_reciprocal_rank_is_first_relevant_position(self):
        ranked = [{"filepath": "a.md"}, {"filepath": "b.md"}]
        self.assertEqual(reciprocal_rank("b.md", ranked), 0.5)

    def test_missing_expected_file_has_zero_reciprocal_rank(self):
        self.assertEqual(reciprocal_rank("missing.md", [{"filepath": "a.md"}]), 0.0)

    def test_ndcg_rewards_higher_rank(self):
        ranked = [{"filepath": "a.md"}, {"filepath": "b.md"}]
        self.assertGreater(ndcg("a.md", ranked, 2), ndcg("b.md", ranked, 2))

    def test_metrics_reads_nested_rankings_from_benchmark_rows(self):
        rows = [
            {"id": 1, "rankings": {"bm25": {"hit": 1, "rr": 1.0, "ndcg": 1.0}}},
            {"id": 2, "rankings": {"bm25": {"hit": 0, "rr": 0.0, "ndcg": 0.0}}},
        ]
        self.assertEqual(
            metrics(rows, "bm25", 3),
            {"n_queries": 2, "recall_at_k": 0.5, "mrr": 0.5, "ndcg_at_k": 0.5},
        )

    def test_vector_rank_skips_when_backend_is_unavailable(self):
        self.assertIsNone(vector_rank("database timeout", None, 5))

    def test_vector_rank_normalizes_chroma_results(self):
        class FakeCollection:
            def count(self):
                return 1

            def query(self, **kwargs):
                self.asserted_n = kwargs["n_results"]
                return {
                    "documents": [["database connection pool exhausted"]],
                    "metadatas": [[{"filepath": "db-timeout.md", "heading": "Pool", "start_line": 4}]],
                }

        collection = FakeCollection()
        ranked = vector_rank("database timeout", collection, 5)
        self.assertEqual(collection.asserted_n, 1)
        self.assertEqual(ranked[0]["filepath"], "db-timeout.md")
        self.assertEqual(ranked[0]["start_line"], 4)


if __name__ == "__main__":
    unittest.main()
