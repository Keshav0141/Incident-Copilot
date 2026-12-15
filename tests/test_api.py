"""API security, timeout, and observability regression tests."""

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import api


class ApiHardeningTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"INCIDENT_COPILOT_API_KEY": "test-secret", "INVESTIGATION_TIMEOUT_SECONDS": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(api.app)

    def test_health_is_public_and_returns_request_id(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertTrue(response.headers.get("X-Request-ID"))

    def test_investigate_rejects_missing_api_key(self):
        response = self.client.post("/investigate", json={"incident": "gateway timeout"})
        self.assertEqual(response.status_code, 401)

    def test_investigate_rejects_wrong_api_key(self):
        response = self.client.post(
            "/investigate",
            json={"incident": "gateway timeout"},
            headers={"X-API-Key": "wrong-secret"},
        )
        self.assertEqual(response.status_code, 401)

    def test_investigate_fails_closed_when_server_key_is_not_configured(self):
        with patch.dict(os.environ, {"INCIDENT_COPILOT_API_KEY": ""}):
            response = self.client.post(
                "/investigate",
                json={"incident": "gateway timeout"},
                headers={"X-API-Key": "test-secret"},
            )
        self.assertEqual(response.status_code, 503)

    def test_investigate_rejects_invalid_incident_after_authentication(self):
        response = self.client.post(
            "/investigate",
            json={"incident": "   "},
            headers={"X-API-Key": "test-secret"},
        )
        self.assertEqual(response.status_code, 422)

    def test_investigate_rejects_oversized_request_body(self):
        response = self.client.post(
            "/investigate",
            content=json.dumps({"incident": "x" * 20_000}),
            headers={"X-API-Key": "test-secret", "Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 413)

    def test_chunked_body_without_content_length_is_limited(self):
        def chunks():
            yield b'{"incident": "'
            for _ in range(40):
                yield b"x" * 1024
            yield b'"}'

        response = self.client.post(
            "/investigate",
            content=chunks(),
            headers={"X-API-Key": "test-secret", "Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 413)

    def test_small_chunked_body_is_accepted(self):
        class FakeGraph:
            async def ainvoke(self, _initial, session_id=None):
                return {"final_report": "r", "verified": False, "verification_status": "insufficient"}

        def chunks():
            yield b'{"incident": "gateway '
            yield b'timeout"}'

        with patch.object(api, "run_investigation", side_effect=FakeGraph().ainvoke):
            response = self.client.post(
                "/investigate",
                content=chunks(),
                headers={"X-API-Key": "test-secret", "Content-Type": "application/json"},
            )
        self.assertEqual(response.status_code, 200)

    def test_malformed_json_is_rejected_without_logging_body(self):
        sensitive = '{"incident":"synthetic-customer-token=do-not-log"'
        with self.assertLogs("incident_copilot.api", level="INFO") as captured:
            response = self.client.post(
                "/investigate", content=sensitive,
                headers={"X-API-Key": "test-secret", "Content-Type": "application/json"},
            )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("synthetic-customer-token", "\n".join(captured.output))

    def test_investigation_timeout_returns_504(self):
        class SlowGraph:
            async def ainvoke(self, _initial, session_id=None):
                await asyncio.sleep(0.05)
                return {"final_report": "too late"}

        with patch.object(api, "run_investigation", side_effect=SlowGraph().ainvoke), patch.dict(
            os.environ, {"INVESTIGATION_TIMEOUT_SECONDS": "0.001"}
        ):
            response = self.client.post(
                "/investigate",
                json={"incident": "gateway timeout"},
                headers={"X-API-Key": "test-secret"},
            )
        self.assertEqual(response.status_code, 504)

    def test_successful_investigation_returns_sources(self):
        class FakeGraph:
            async def ainvoke(self, _initial, session_id=None):
                return {
                    "final_report": "Cause supported [issue: #42].",
                    "log_findings": "[log: payments.log:12]",
                    "issue_findings": "[issue: #42]",
                    "doc_findings": "[runbook: gateway.md#timeouts]",
                    "verified": True,
                    "retry_count": 1,
                    "verifier_reasoning": "Corroborated across logs and issues.",
                }

        with patch.object(api, "run_investigation", side_effect=FakeGraph().ainvoke):
            response = self.client.post(
                "/investigate",
                json={"incident": "gateway timeout"},
                headers={"X-API-Key": "test-secret"},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        # sources lists only report citations validated against retrieved evidence.
        self.assertEqual(body["sources"], ["[issue: #42]"])
        self.assertEqual(
            body["retrieved_sources"],
            ["[log: payments.log:12]", "[issue: #42]", "[runbook: gateway.md#timeouts]"],
        )
        self.assertEqual(body["citations"]["invalid"], [])
        self.assertEqual(body["citations"]["validity"], 1.0)
        self.assertEqual(body["status"], "verified")
        self.assertEqual(body["request_id"], response.headers["X-Request-ID"])
        self.assertTrue(response.json()["verified"])
        self.assertEqual(response.json()["retry_count"], 1)
        self.assertEqual(response.json()["verifier_reasoning"], "Corroborated across logs and issues.")

    def test_vercel_request_uses_stateless_graph_without_database(self):
        class FakeGraph:
            async def ainvoke(self, _initial, session_id=None):
                self_session = session_id
                return {
                    "final_report": "Mock report [log: payments.log:12]",
                    "log_findings": "[log: payments.log:12]",
                    "issue_findings": "[issue: #42]",
                    "doc_findings": "[runbook: gateway.md#timeouts]",
                    "session_id_seen": self_session,
                }

        async def fake_run(initial, session_id=None):
            self.assertIsNone(session_id)
            return await FakeGraph().ainvoke(initial, session_id=session_id)

        with patch.object(api, "run_investigation", side_effect=fake_run), patch.dict(
            os.environ, {"VERCEL": "1"}, clear=False
        ):
            os.environ.pop("INCIDENT_MEMORY_DB", None)
            response = self.client.post(
                "/investigate", json={"incident": "gateway timeout"},
                headers={"X-API-Key": "test-secret"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["session_id"])

    def test_timeout_setting_must_be_positive(self):
        with patch.dict(os.environ, {"INVESTIGATION_TIMEOUT_SECONDS": "0"}):
            with self.assertRaises(RuntimeError):
                api._request_timeout_seconds()


if __name__ == "__main__":
    unittest.main()
