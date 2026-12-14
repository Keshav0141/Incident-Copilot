"""Tests for BM25 ranking and hybrid reciprocal-rank fusion."""

import unittest

from retrieval.hybrid import bm25_rank, hybrid_rank, reciprocal_rank_fusion


class HybridRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            {"filepath": "db.md", "heading": "Connection pool exhaustion",
             "start_line": 1, "text": "Database connections time out when the pool is exhausted."},
            {"filepath": "cache.md", "heading": "Redis eviction",
             "start_line": 4, "text": "Eviction policy and cache memory pressure."},
            {"filepath": "gateway.md", "heading": "Gateway retries",
             "start_line": 8, "text": "Retry gateway requests with exponential backoff after timeout."},
        ]

    def test_bm25_ranks_exact_lexical_match_first(self):
        ranked = bm25_rank("database connection pool timeout", self.chunks)
        self.assertEqual(ranked[0]["filepath"], "db.md")

    def test_empty_query_returns_no_lexical_results(self):
        self.assertEqual(bm25_rank("   ", self.chunks), [])

    def test_rrf_promotes_candidate_high_in_both_lists(self):
        lexical = [self.chunks[0], self.chunks[1]]
        semantic = [self.chunks[1], self.chunks[0]]
        fused = reciprocal_rank_fusion([lexical, semantic], limit=2)
        self.assertEqual({item["filepath"] for item in fused}, {"db.md", "cache.md"})
        self.assertEqual(fused[0]["retrieval_score"], fused[1]["retrieval_score"])

    def test_hybrid_retrieval_can_surface_semantic_candidate(self):
        vector = [self.chunks[2], self.chunks[0]]
        ranked = hybrid_rank("database outage symptoms", self.chunks, vector, limit=2)
        self.assertEqual(ranked[0]["filepath"], "db.md")
        self.assertEqual(len(ranked), 2)

    def test_rrf_deduplicates_same_chunk(self):
        fused = reciprocal_rank_fusion([[self.chunks[0]], [self.chunks[0]]], limit=3)
        self.assertEqual(len(fused), 1)


if __name__ == "__main__":
    unittest.main()
