import os
import unittest
from unittest.mock import patch

from mcp_servers import docs_server


class DocsRetrievalModeTests(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            {"filepath": "lexical.md", "heading": "Lexical", "start_line": 1, "text": "lexical"},
            {"filepath": "vector.md", "heading": "Vector", "start_line": 1, "text": "vector"},
        ]
        self.vector = [self.chunks[1], self.chunks[0]]

    def test_vector_mode_avoids_rrf_by_default(self):
        with patch.object(docs_server, "_parse_runbooks", return_value=self.chunks), patch.object(
            docs_server, "_vector_search", return_value=self.vector
        ), patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RUNBOOK_RETRIEVAL_MODE", None)
            result = docs_server._hybrid_search("query", 1)
        self.assertIn("using Chroma vector", result)
        self.assertIn("vector.md", result)

    def test_hybrid_mode_remains_explicit(self):
        with patch.object(docs_server, "_parse_runbooks", return_value=self.chunks), patch.object(
            docs_server, "_vector_search", return_value=self.vector
        ), patch.dict(os.environ, {"RUNBOOK_RETRIEVAL_MODE": "hybrid"}):
            result = docs_server._hybrid_search("query", 1)
        self.assertIn("using BM25 + Chroma vector (RRF fusion)", result)


if __name__ == "__main__":
    unittest.main()
