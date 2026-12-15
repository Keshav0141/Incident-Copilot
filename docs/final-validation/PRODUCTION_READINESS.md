# Production readiness

Date: 2026-12-15. PR [#18](https://github.com/Keshav0141/Incident-Copilot/pull/18) was merged into `master` as `dafb3e8` and is deployed to Production.

## PR #20 status

PR #20 was merged as `2fa3565` (CI passed on `master`) and deployed. Production checks after the merge:

- `/health` 200 and `/docs` 200.
- Missing key 401, wrong key 401, chunked 40 KB body 413.
- The OpenAPI schema includes the new `trigger` field.
- **The authenticated live investigation is BLOCKED.** Groq's daily quota was exhausted, and the request returned `502 {"error_class": "rate_limit"}` after 6 s. That confirms a clean failure with no mock output; re-run the Redis incident after the quota resets.

## Summary

**Ready for a technical demonstration and an independent code review. Not ready for multi-user production use.**

The service behaves correctly and fails closed on the paths it was tested on. The blockers to production are identity and rate limiting, evaluation on real incident data, and a provider tier that supports more than about one investigation per minute.

## Deployment status

| Environment | Code | What was verified | Result |
|---|---|---|---|
| Production `incident-copilot-kappa.vercel.app` | Pre-PR (`703be70`), before merge | `/health`, `/docs`, `/investigate` without a key and with a wrong key | 200, 200, 401, 401 (2026-12-15) |
| Production | Pre-PR (`703be70`), before merge | Provider configuration | **Served mock reports.** Vercel defines only `INCIDENT_COPILOT_API_KEY` (Production scope); no provider key exists. `master`'s `get_llm()` falls back to the mock model when `OPENCODE_ZEN_API_KEY` is unset, so authenticated investigations return canned output without any LLM call. PR #18 replaces this with a 503 until `GROQ_API_KEY` is configured |
| Production | `master` @ `dafb3e8` (PR #18 merged), redeployed after setting Production `GROQ_API_KEY` and a new `INCIDENT_COPILOT_API_KEY` | Endpoints and limits (2026-12-15) | `/health` 200, `/docs` 200, new response contract served, missing key 401, wrong key 401, declared 20 KB body 413, chunked 40 KB body 413 |
| Production | same | Authenticated live investigation (seed-corpus Redis incident) | **HTTP 200 in 6.6 s, real Groq**, 3 LLM calls, `retry_count=0`, runbooks `bm25` (`vector_unavailable`), no mock output. Verdict `verified`: "Redis was OOM-killed, high confidence". **Quality caveat:** the incident-time logs show only `connection refused`; the OOM cause comes from past issue #45. This is the precedent-as-fact error the verifier rules target, and the same incident correctly abstained on Preview. Treat it as run-to-run variance in judgement; the citations themselves were valid |
| Preview `incident-copilot-git-codex-production-hardening-aryanp007.vercel.app` | PR head | Vercel build status | Build succeeded for each pushed commit |
| Preview | PR head (`da5c05a`) | Reached with a Protection Bypass for Automation secret (created 2026-12-15) | `/health` 200, `/docs` 200, OpenAPI exposes the new response contract, oversized body 413. Without the bypass header: 302 to Vercel login |
| Preview | PR head (`da5c05a`, before variables) | `/investigate` | 503 "API authentication is not configured": correct fail-closed behaviour while the Preview environment had no variables |
| Preview | `ff81ca8`, after adding `GROQ_API_KEY`, `INCIDENT_COPILOT_API_KEY`, `LLM_PROVIDER`, `LLM_MODE`, `GROQ_MODEL` for Preview | Auth and live investigation (2026-12-15) | Missing key 401, wrong key 401, oversized body 413. **Authenticated live investigation on Vercel: HTTP 200 in 11.3 s**, real Groq, 4 LLM calls, `retry_count=1`, runbooks `bm25` with `fallback_reason=vector_unavailable`, status `insufficient_evidence` (seed-corpus Redis incident; the verifier would not adopt past issue #45 as this incident's cause) |
| Local, `VERCEL=1` path | PR head | Live scenario evaluation | See the [evaluation report](../EVALUATION_REPORT.md) |
| CI (GitHub Actions `quality`) | Each pushed commit | Compile, tests, BM25 benchmark, Docker build | Passed |

Deployment readiness (the build succeeds and the endpoints respond) is not the same as functional validation (an authenticated live investigation returns a correct report). Production has the first but not the second for this PR's code.

## Readiness by area

| Area | State | Evidence or gap |
|---|---|---|
| Functional workflow | Implemented and validated on synthetic data | 96 tests; live scenarios A–D; live investigation on the Vercel Preview |
| LLM integration | Implemented and validated live | Groq `openai/gpt-oss-20b`; fail-closed configuration; 502 with `error_class` on provider errors; output budget and truncation check |
| Verification integrity | Implemented and validated | Code-checked citations for verifier and report; retry count truthful; truncated or fabricated reports cannot be `verified` |
| Retrieval reliability | Implemented and validated | Bounded vector search with observable BM25 fallback; per-source failure isolation |
| Answer quality | Partially validated | Synthetic, small samples, prompts tuned on the same scenarios; conflicts under-reported; keyword recall gaps |
| Performance | Measured | Warm median 5.1 s, cold ~19 s, about 7,400 tokens per investigation |
| Throughput | **Limited by provider tier** | About 1 investigation per minute on Groq's free tier; 1 of 2 simultaneous requests rate-limited |
| Authentication | Prototype level | One shared key; no per-user identity or tenant binding of sessions |
| Abuse protection | Partial | Streamed and declared bodies are capped at 16 KB; **no application rate limiting** |
| Prompt injection | Defence in depth, not a guarantee | Role separation, a pattern filter and citation checks; validated against one live poisoned scenario |
| Observability | Implemented | Structured logs with node, LLM, retrieval and fallback timings and token counts; no incident content logged |
| Secrets | Clean | No secrets tracked; `.env` ignored; stdio tools get no credentials |
| Dependencies | Clean on the deployed path | Optional vector stack has unpatched `chromadb`/`orjson` advisories (not deployed) |
| Persistence | Stateless on Vercel | SQLite checkpoints only where a disk is mounted |

## Required before production use

1. Put the API behind an identity-aware gateway with per-principal rate limits and streamed-body limits.
2. Move to a Groq tier sized for the expected load (about 7,400 tokens per investigation), or reduce tokens, for example with `reasoning_effort=low`, which Groq supports for gpt-oss but was not evaluated here.
3. Evaluate on a held-out, independently labelled set of real or realistic incidents, including conflicting-evidence cases, and review claims, not just citations.
4. Validate the merged code on Production with an authenticated live investigation.
5. Decide whether vector retrieval is needed in the deployed path. If so, provision it with patched dependencies and measure cold starts.

## Owner actions

- Vercel environment variables are now set for Preview and Production (done 2026-12-15). Production picks them up when the merged code deploys.
- Delete the stray `INCIDENT_COPILOT` variable (Production) created by mistake during setup; the app ignores it, and it may hold the bypass secret.
- A Protection Bypass for Automation secret now exists for Preview testing; it is stored in the local `.env` as `VERCEL_AUTOMATION_BYPASS_SECRET`. Delete it under Deployment Protection when it is no longer needed.
- Review and merge PR #18 when satisfied, then run a Production validation.
- Revoke the retired OpenCode Zen and Go keys still present in the local `.env`, if they are valid.
