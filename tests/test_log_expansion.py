"""Tests for dependency expansion in log search.

In a live run the planner's log query matched order-api lines, one of which
said "pool=order-db", but the healthy order-db metrics were never retrieved
because they shared no words with the query.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_servers import logs_server


def _write_corpus(entries):
    directory = tempfile.mkdtemp()
    with open(Path(directory) / "logs.jsonl", "w", encoding="utf-8") as handle:
        for index, (service, message) in enumerate(entries, start=1):
            handle.write(json.dumps({
                "timestamp": f"2026-11-03T14:0{index % 10}:00Z", "service": service, "level": "INFO",
                "message": message, "file": f"{service}.log", "line": index,
            }) + "\n")
    return directory


class LogExpansionTests(unittest.TestCase):
    def _search(self, entries, query):
        with patch.dict(os.environ, {"INCIDENT_DATA_DIR": _write_corpus(entries)}):
            return logs_server.search_logs(query, 20)

    def test_dependency_named_in_a_matched_line_is_followed(self):
        out = self._search([
            ("order-api", "order-api hikaricp_connections_pending=57 pool=order-db"),
            ("postgres-exporter", "order-db postgres_cpu_utilization=31% slow_queries_per_min=0"),
            ("payments", "POST /v1/charges 200"),
        ], "order-api latency")
        primary, _, related = out.partition("Related component lines")
        self.assertIn("[log: order-api.log:1]", primary)
        self.assertNotIn("postgres-exporter.log", primary)
        self.assertIn("expanded from: order-db", related)
        self.assertIn("[log: postgres-exporter.log:2]", related)
        self.assertNotIn("payments.log", out)

    def test_sibling_application_services_are_not_followed(self):
        out = self._search([
            ("auth-service", "auth-service calling user-service and payment-service"),
            ("payment-service", "payment-service charge failed"),
        ], "auth-service")
        self.assertNotIn("Related component lines", out)

    def test_components_already_in_the_query_are_not_expanded(self):
        out = self._search([
            ("app", "timeout talking to order-db"),
            ("postgres-exporter", "order-db cpu=20%"),
        ], "order-db timeout")
        self.assertNotIn("Related component lines", out)

    def test_expansion_is_bounded(self):
        entries = [("api", "request failed host=db-primary")] + [
            ("db", f"db-primary metric sample {i}") for i in range(20)
        ]
        out = self._search(entries, "request failed")
        related = out.partition("Related component lines")[2]
        self.assertEqual(related.count("[log:"), logs_server.EXPANSION_LIMIT)


if __name__ == "__main__":
    unittest.main()
