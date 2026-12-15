"""Regression tests for trigger grounding and conflict handling.

The cases come from live runs: Production once verified "Redis was OOM-killed"
when only a past issue mentioned an OOM kill and the incident's own logs showed
nothing but "connection refused".
"""

import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import api
from graph.build_graph import build_graph
from grounding import check_trigger_grounding, distinctive_terms
from tests.test_graph_regression import ScriptedLLM

REDIS_INCIDENT = "Redis is down, auth-service logs connection refused to redis.internal:6379 and logins fail."
REDIS_LOGS = (
    "Found 2 matching log line(s) for query 'redis':\n"
    "2026-09-04T08:19:05Z [auth-service] ERROR service-auth.log:131 Connection refused to redis cache "
    "at redis.internal:6379 — cannot fetch session [log: service-auth.log:131]\n"
    "2026-09-04T08:36:00Z [order-service] ERROR service-orders.log:279 Connection refused to redis at "
    "redis.internal:6379 [log: service-orders.log:279]"
)
REDIS_ISSUE = "#45 Redis connection refused breaks auth sessions | Redis was down after OOM kill. [issue: #45]"

DEPLOY_INCIDENT = "order-api p99 latency rose to 4 s and /api/orders returns 503."
DEPLOY_LOGS = (
    "2026-11-03T13:58:10Z [deploy-controller] INFO deploy-events.log:311 Deployment order-api v2.14.0 "
    "started; config change: spring.datasource.hikari.maximumPoolSize 40 -> 8 [log: deploy-events.log:311]\n"
    "2026-11-03T14:06:12Z [order-api] ERROR service-order-api.log:20455 HikariPool-1 - Connection is not "
    "available (total=8, active=8, waiting=57) [log: service-order-api.log:20455]"
)


class GroundingUnitTests(unittest.TestCase):
    def test_borrowed_cause_from_past_issue_is_not_grounded(self):
        result = check_trigger_grounding(
            "Redis was OOM-killed", ["[log: service-auth.log:131]"], REDIS_INCIDENT, REDIS_LOGS
        )
        self.assertFalse(result["grounded"])
        self.assertIn("oom", result["reason"])

    def test_trigger_observed_in_incident_logs_is_grounded(self):
        result = check_trigger_grounding(
            "deploy v2.14.0 cut maximumPoolSize from 40 to 8",
            ["[log: deploy-events.log:311]"], DEPLOY_INCIDENT, DEPLOY_LOGS,
        )
        self.assertTrue(result["grounded"])
        self.assertIn("maximumpoolsize", result["matched_terms"])

    def test_symptom_restatement_is_not_a_trigger(self):
        result = check_trigger_grounding(
            "order-api latency 503", ["[log: service-order-api.log:20455]"], DEPLOY_INCIDENT, DEPLOY_LOGS
        )
        self.assertFalse(result["grounded"])
        self.assertIn("restates", result["reason"])

    def test_trigger_must_cite_a_retrieved_log_line(self):
        for citations in ([], ["[issue: #45]"], ["[log: service-auth.log:999]"]):
            with self.subTest(citations=citations):
                result = check_trigger_grounding("pool size cut to 8", citations, DEPLOY_INCIDENT, DEPLOY_LOGS)
                self.assertFalse(result["grounded"])
                self.assertIn("incident-time log line", result["reason"])

    def test_one_shared_word_does_not_ground_a_borrowed_cause(self):
        # "cache" appears in the symptom line ("redis cache"), but the claim itself
        # (crash, OOM) does not; one shared word must not be enough.
        for trigger in ("Redis cache crashed due to OOM", "Redis cache instance down after an out-of-memory kill"):
            with self.subTest(trigger=trigger):
                result = check_trigger_grounding(
                    trigger, ["[log: service-auth.log:131]"], REDIS_INCIDENT, REDIS_LOGS
                )
                self.assertFalse(result["grounded"])
                self.assertIn("most of the trigger", result["reason"])

    def test_honest_paraphrases_of_an_observed_trigger_are_grounded(self):
        for trigger in (
            "Deployment cut the connection pool limit from 40 to 8",
            "config change in order-api v2.14.0 lowered maximumPoolSize to 8",
        ):
            with self.subTest(trigger=trigger):
                self.assertTrue(check_trigger_grounding(
                    trigger, ["[log: deploy-events.log:311]", "[log: service-order-api.log:20455]"],
                    DEPLOY_INCIDENT, DEPLOY_LOGS,
                )["grounded"])

    def test_numbers_must_match_whole_tokens(self):
        # "40" is in the log; "400" is not, and must not match by substring.
        self.assertFalse(check_trigger_grounding(
            "pool reduced to 400", ["[log: deploy-events.log:311]"], DEPLOY_INCIDENT, DEPLOY_LOGS
        )["grounded"])

    def test_missing_trigger_is_not_grounded(self):
        self.assertFalse(check_trigger_grounding("", ["[log: deploy-events.log:311]"], DEPLOY_INCIDENT, DEPLOY_LOGS)["grounded"])

    def test_single_digits_do_not_count_as_evidence(self):
        self.assertNotIn("8", distinctive_terms("retry 8 times", "incident"))
        self.assertIn("40", distinctive_terms("pool 40", "incident"))


async def _retrieve_redis(server_file, query, extra_kwargs=None):
    return {"logs_server.py": REDIS_LOGS, "github_server.py": REDIS_ISSUE}.get(
        server_file, "Use Sentinel failover [runbook: connection-refused.md#redis-failover]"
    )


class GraphGroundingTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, verifier_response, retrieve=_retrieve_redis, incident=REDIS_INCIDENT):
        llm = ScriptedLLM([verifier_response])
        with patch.dict(os.environ, {"LLM_MAX_VERIFICATION_RETRIES": "0"}), \
                patch("graph.nodes.get_llm", return_value=llm), \
                patch("graph.nodes._call_mcp_tool", AsyncMock(side_effect=retrieve)):
            result = await build_graph().ainvoke({"incident_description": incident, "retry_count": 0})
        return result, llm

    async def test_production_redis_false_positive_is_now_rejected(self):
        # The verifier response observed on Production, reduced to its essentials.
        result, llm = await self._run({
            "status": "supported", "verified": True,
            "reasoning": "Logs show connection refused and issue #45 documents a Redis OOM kill.",
            "trigger": "Redis was OOM-killed",
            "trigger_citations": ["[log: service-auth.log:131]"],
            "supporting_citations": ["[log: service-auth.log:131]", "[issue: #45]"],
        })
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "insufficient")
        self.assertIn("no distinctive part of the trigger", result["verifier_reasoning"])
        self.assertFalse(result["citation_check"]["verifier"]["trigger_grounding"]["grounded"])
        self.assertFalse(any("final report writer" in p.lower() for p in llm.prompts))

    async def test_trigger_cited_only_from_past_issue_is_rejected(self):
        result, _ = await self._run({
            "status": "supported", "verified": True, "reasoning": "ok",
            "trigger": "Redis OOM kill", "trigger_citations": ["[issue: #45]"],
            "supporting_citations": ["[log: service-auth.log:131]", "[issue: #45]"],
        })
        self.assertFalse(result["verified"])
        self.assertIn("incident-time log line", result["verifier_reasoning"])

    async def test_trigger_check_is_reported_even_when_not_verified(self):
        result, _ = await self._run({
            "status": "insufficient", "verified": False, "reasoning": "no trigger observed",
            "trigger": "Redis OOM kill", "trigger_citations": ["[log: service-auth.log:131]"],
        })
        grounding = result["citation_check"]["verifier"]["trigger_grounding"]
        self.assertFalse(grounding["grounded"])
        self.assertEqual(result["citation_check"]["verifier"]["trigger"], "Redis OOM kill")

    async def test_listed_conflict_forces_conflicting_status(self):
        result, _ = await self._run({
            "status": "insufficient", "verified": False, "reasoning": "unclear",
            "conflicts": ["App logs blame the database [log: service-auth.log:131] but DB CPU is 18%."],
        })
        self.assertEqual(result["verification_status"], "conflicting")
        self.assertIn("Retrieved evidence is conflicting", result["final_report"])

    async def test_verified_with_conflict_is_downgraded(self):
        result, _ = await self._run({
            "status": "supported", "verified": True, "reasoning": "ok",
            "trigger": "deploy", "trigger_citations": ["[log: service-auth.log:131]"],
            "supporting_citations": ["[log: service-auth.log:131]", "[issue: #45]"],
            "conflicts": ["Redis metrics are healthy while clients are refused."],
        })
        self.assertFalse(result["verified"])
        self.assertEqual(result["verification_status"], "conflicting")

    async def test_filler_conflict_entries_are_ignored(self):
        result, _ = await self._run({
            "status": "insufficient", "verified": False, "reasoning": "sparse",
            "conflicts": ["None", "No conflicts identified."],
        })
        self.assertEqual(result["verification_status"], "insufficient")
        self.assertEqual(result["conflicts"], [])


class ApiTriggerFieldTests(unittest.TestCase):
    def test_trigger_check_is_returned(self):
        async def fake_run(initial, session_id=None):
            return {
                "final_report": "r", "verified": False, "verification_status": "insufficient",
                "citation_check": {"verifier": {
                    "trigger": "Redis was OOM-killed",
                    "trigger_grounding": {"grounded": False, "matched_terms": [], "reason": "no distinctive part"},
                }},
            }

        with patch.dict(os.environ, {"INCIDENT_COPILOT_API_KEY": "k"}), \
                patch.object(api, "run_investigation", side_effect=fake_run):
            body = TestClient(api.app).post(
                "/investigate", json={"incident": "redis down"}, headers={"X-API-Key": "k"}
            ).json()
        self.assertEqual(body["trigger"]["text"], "Redis was OOM-killed")
        self.assertFalse(body["trigger"]["grounded"])


if __name__ == "__main__":
    unittest.main()
