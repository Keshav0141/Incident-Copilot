"""Regression tests: verification fields must reflect what actually ran.

Covers the retry budget, verifier status handling, citation validation of both
the verifier and the report, retrieval/fallback metadata, and the API states.
The LLM and retrieval tools are scripted; no provider is called.
"""

import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import api
from citations import validate_citations
from graph.build_graph import build_graph
from tests.test_graph_regression import ScriptedLLM


def _corroborated(server_file, query, extra_kwargs=None):
    return {
        "logs_server.py": "pool exhausted [log: api.log:7]",
        "github_server.py": "past pool incident [issue: #12]",
    }.get(server_file, "Found 1 runbook chunk(s) using BM25 fallback (vector timeout) for query 'x':\n"
                       "pool.md:1 [runbook: pool.md#tuning]\nraise pool size")


REPORT = "## Root cause summary\nPool exhaustion [log: api.log:7] [issue: #12] [runbook: pool.md#tuning]"
UNVERIFIED = {"status": "insufficient", "verified": False, "reasoning": "weak", "missing_angle": "pool"}


class RetryBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, budget, verifier_responses, retrieve=_corroborated):
        llm = ScriptedLLM(verifier_responses)
        llm.report_text = REPORT
        with patch.dict(os.environ, {"LLM_MAX_VERIFICATION_RETRIES": str(budget)}), \
                patch("graph.nodes.get_llm", return_value=llm), \
                patch("graph.nodes._call_mcp_tool", AsyncMock(side_effect=retrieve)):
            result = await build_graph().ainvoke({"incident_description": "API latency", "retry_count": 0})
        planner_calls = sum("you are the planner" in p.lower() for p in llm.prompts)
        return result, planner_calls, llm

    async def test_retry_count_equals_retries_that_ran(self):
        for budget in (0, 1, 2):
            with self.subTest(budget=budget):
                result, planner_calls, _ = await self._run(budget, [UNVERIFIED] * 3)
                self.assertFalse(result["verified"])
                self.assertEqual(result["retry_count"], budget)
                self.assertEqual(planner_calls, budget + 1)

    async def test_default_live_budget_runs_exactly_one_retry(self):
        llm = ScriptedLLM([UNVERIFIED] * 3)
        env = {k: v for k, v in os.environ.items() if k != "LLM_MAX_VERIFICATION_RETRIES"}
        with patch.dict(os.environ, env, clear=True), \
                patch("graph.nodes.get_llm", return_value=llm), \
                patch("graph.nodes._call_mcp_tool", AsyncMock(side_effect=_corroborated)):
            result = await build_graph().ainvoke({"incident_description": "API latency", "retry_count": 0})
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(sum("you are the planner" in p.lower() for p in llm.prompts), 2)

    async def test_success_on_first_pass_reports_zero_retries(self):
        result, planner_calls, llm = await self._run(1, [])
        self.assertTrue(result["verified"])
        self.assertEqual(result["retry_count"], 0)
        self.assertEqual(planner_calls, 1)
        self.assertEqual(result["llm_calls"], 3)

    def test_invalid_budget_fails_clearly(self):
        from graph.nodes import max_verification_retries
        with patch.dict(os.environ, {"LLM_MAX_VERIFICATION_RETRIES": "many"}):
            with self.assertRaises(RuntimeError):
                max_verification_retries()


class VerifierCitationTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, verifier_response, report_text=None):
        llm = ScriptedLLM([verifier_response])
        llm.report_text = REPORT
        if report_text is not None:
            llm.report_text = report_text
        with patch.dict(os.environ, {"LLM_MAX_VERIFICATION_RETRIES": "0"}), \
                patch("graph.nodes.get_llm", return_value=llm), \
                patch("graph.nodes._call_mcp_tool", AsyncMock(side_effect=_corroborated)):
            result = await build_graph().ainvoke({"incident_description": "API latency", "retry_count": 0})
        return result, llm

    async def test_verifier_citing_unretrieved_identifier_is_rejected(self):
        result, llm = await self._run({
            "status": "supported", "verified": True, "reasoning": "ok",
            "supporting_citations": ["[log: api.log:7]", "[issue: #999]"],
        })
        self.assertFalse(result["verified"])
        self.assertIn("[issue: #999]", result["verifier_reasoning"])
        self.assertFalse(any("final report writer" in p.lower() for p in llm.prompts))

    async def test_verifier_with_single_source_type_is_rejected(self):
        result, _ = await self._run({
            "status": "supported", "verified": True, "reasoning": "ok",
            "supporting_citations": ["[log: api.log:7]"],
        })
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "insufficient")

    async def test_verifier_without_citations_is_rejected(self):
        result, _ = await self._run({"verified": True, "reasoning": "trust me"})
        self.assertFalse(result["verified"])

    async def test_verified_flag_with_conflicting_status_is_not_verified(self):
        result, _ = await self._run({
            "status": "conflicting", "verified": True, "reasoning": "metrics disagree",
            "supporting_citations": ["[log: api.log:7]", "[issue: #12]"],
            "conflicts": ["Pool errors [log: api.log:7] but pool metrics are normal."],
        })
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "conflicting")
        self.assertIn("Pool errors", result["final_report"])

    async def test_non_boolean_verified_value_is_not_trusted(self):
        result, _ = await self._run({
            "status": "supported", "verified": "true", "reasoning": "ok",
            "supporting_citations": ["[log: api.log:7]", "[issue: #12]"],
        })
        self.assertFalse(result["verified"])

    async def test_report_with_fabricated_citation_is_unverified(self):
        result, _ = await self._run(
            {"status": "supported", "verified": True, "reasoning": "ok",
             "supporting_citations": ["[log: api.log:7]", "[issue: #12]"]},
            report_text="Pool exhaustion [log: api.log:7] [issue: #4242]",
        )
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "unverified_report")
        self.assertEqual(result["citation_check"]["report"]["invalid"], ["[issue: #4242]"])

    async def test_report_without_citations_is_unverified(self):
        result, _ = await self._run(
            {"status": "supported", "verified": True, "reasoning": "ok",
             "supporting_citations": ["[log: api.log:7]", "[issue: #12]"]},
            report_text="Pool exhaustion caused the outage.",
        )
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "unverified_report")

    async def test_runbook_fallback_is_observable_and_not_reported_as_vector(self):
        result, _ = await self._run({
            "status": "supported", "verified": True, "reasoning": "ok",
            "supporting_citations": ["[log: api.log:7]", "[issue: #12]"],
        })
        runbooks = result["retrieval"]["runbooks"]
        self.assertEqual(runbooks["mode"], "bm25")
        self.assertTrue(runbooks["fallback"])
        self.assertEqual(runbooks["fallback_reason"], "vector_timeout")
        self.assertEqual(result["retrieval"]["logs"]["status"], "ok")


class CitationValidatorTests(unittest.TestCase):
    def test_normalizes_spacing_case_and_issue_hash(self):
        check = validate_citations(
            "[log:API.log:7] [issue: 12] [Runbook: pool.md#Tuning]",
            ["[log: api.log:7] [issue: #12] [runbook: pool.md#tuning]"],
        )
        self.assertEqual(check["invalid"], [])
        self.assertEqual(check["validity"], 1.0)

    def test_grouped_and_file_level_citations(self):
        check = validate_citations(
            "[issue: #12, #13] [runbook: pool.md] [log: api.log:8]",
            ["[issue: #12] [runbook: pool.md#tuning] [log: api.log:7]"],
        )
        self.assertEqual(check["valid"], ["[issue: #12]", "[runbook: pool.md]"])
        self.assertEqual(check["invalid"], ["[issue: #13]", "[log: api.log:8]"])
        self.assertEqual(check["validity"], 0.5)

    def test_no_citations_has_null_validity(self):
        self.assertIsNone(validate_citations("no citations", ["[log: a:1]"])["validity"])


class ApiStatusTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"INCIDENT_COPILOT_API_KEY": "test-secret",
                                           "INVESTIGATION_TIMEOUT_SECONDS": "5"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(api.app)

    def _post(self, result=None, side_effect=None):
        async def fake_run(initial, session_id=None):
            if side_effect:
                raise side_effect
            return result
        with patch.object(api, "run_investigation", side_effect=fake_run):
            return self.client.post("/investigate", json={"incident": "latency"},
                                    headers={"X-API-Key": "test-secret"})

    def test_status_values(self):
        cases = [
            ({"verified": False, "verification_status": "insufficient"}, "insufficient_evidence"),
            ({"verified": False, "verification_status": "conflicting"}, "conflicting_evidence"),
            ({"verified": False, "verification_status": "unverified_report"}, "unverified"),
            ({"verified": False, "verification_status": "insufficient",
              "retrieval": {s: {"status": "failed"} for s in ("logs", "issues", "runbooks")}}, "retrieval_failed"),
        ]
        for result, expected in cases:
            with self.subTest(expected=expected):
                response = self._post({"final_report": "r", **result})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], expected)
                self.assertFalse(response.json()["verified"])

    def test_api_refuses_verified_report_with_fabricated_citation(self):
        response = self._post({
            "final_report": "cause [log: a.log:1] [issue: #77]",
            "log_findings": "[log: a.log:1]", "issue_findings": "[issue: #1]",
            "verified": True, "verification_status": "supported",
        })
        body = response.json()
        self.assertFalse(body["verified"])
        self.assertEqual(body["status"], "unverified")
        self.assertEqual(body["citations"]["invalid"], ["[issue: #77]"])
        self.assertEqual(body["sources"], ["[log: a.log:1]"])

    def test_provider_failure_returns_safe_502(self):
        import httpx
        import openai
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        error = openai.AuthenticationError(
            "Invalid API Key gsk_live_secret_value",
            response=httpx.Response(401, request=request), body=None,
        )
        response = self._post(side_effect=error)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"]["error_class"], "authentication_failure")
        self.assertNotIn("gsk_live_secret_value", response.text)

    def test_unexpected_bug_is_not_masked_as_provider_error(self):
        with self.assertRaises(ZeroDivisionError):
            self._post(side_effect=ZeroDivisionError("bug"))


class ToolProcessIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_tool_process_does_not_receive_provider_credentials(self):
        captured = {}

        class _Stop(Exception):
            pass

        def fake_stdio_client(params):
            captured["env"] = params.env
            raise _Stop()

        from graph import nodes
        env = {"GROQ_API_KEY": "gsk_should_not_leak", "INCIDENT_COPILOT_API_KEY": "k",
               "INCIDENT_DATA_DIR": "/tmp/corpus"}
        with patch.dict(os.environ, env), patch("mcp.client.stdio.stdio_client", fake_stdio_client):
            os.environ.pop("VERCEL", None)
            with self.assertRaises(_Stop):
                await nodes._call_mcp_tool("logs_server.py", "timeout")
        self.assertNotIn("GROQ_API_KEY", captured["env"])
        self.assertNotIn("INCIDENT_COPILOT_API_KEY", captured["env"])
        self.assertEqual(captured["env"]["INCIDENT_DATA_DIR"], "/tmp/corpus")


if __name__ == "__main__":
    unittest.main()
