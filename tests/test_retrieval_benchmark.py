import unittest
import tempfile
import types
from pathlib import Path
from unittest.mock import Mock, patch

from benchmarks.retrieval_benchmark import (
    load_vector_collection, metrics, ndcg, ranked_metrics, reciprocal_rank,
    vector_rank,
)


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

    def test_ranked_metrics_calculates_multiple_cutoffs(self):
        rows = [{"rankings": {"bm25": {"expected_rank": 2}}},
                {"rankings": {"bm25": {"expected_rank": None}}}]
        result = ranked_metrics(rows, "bm25")
        self.assertEqual(result["recall_at_1"], 0.0)
        self.assertEqual(result["recall_at_3"], 0.5)
        self.assertEqual(result["recall_at_5"], 0.5)
        self.assertEqual(result["mrr"], 0.25)

    def test_missing_chroma_index_is_reported_for_bm25_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = {}
            collection = load_vector_collection(Path(tmp) / "missing", diagnostics)
        self.assertIsNone(collection)
        self.assertEqual(diagnostics["failure"], "index directory is missing")

    def test_corrupt_chroma_initialization_is_reported(self):
        chromadb = types.ModuleType("chromadb")
        chromadb.__path__ = []
        chromadb.PersistentClient = Mock(side_effect=ValueError("invalid index"))
        utils = types.ModuleType("chromadb.utils")
        utils.__path__ = []
        embedding_functions = types.ModuleType("chromadb.utils.embedding_functions")
        embedding_functions.SentenceTransformerEmbeddingFunction = Mock(return_value=object())
        utils.embedding_functions = embedding_functions
        chromadb.utils = utils
        modules = {
            "chromadb": chromadb,
            "chromadb.utils": utils,
            "chromadb.utils.embedding_functions": embedding_functions,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.dict("sys.modules", modules):
            diagnostics = {}
            collection = load_vector_collection(Path(tmp), diagnostics)
        self.assertIsNone(collection)
        self.assertEqual(diagnostics["failure"], "ValueError")


if __name__ == "__main__":
    unittest.main()
