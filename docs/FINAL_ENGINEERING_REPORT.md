# Final engineering report

Date: 2026-12-15. Repository `Keshav0141/Incident-Copilot`. Production `incident-copilot-kappa.vercel.app` runs `master`.

This report follows the structure of the project handoff (sections A–N). Every number links back to a measurement in this repository; anything not measured is stated as such.

## A. Project history

| Step | Outcome |
|---|---|
| Initial architecture | FastAPI + one LangGraph workflow: planner → three parallel retrieval workers → verifier → report |
| API and deployment | `/health`, `/docs`, authenticated `/investigate`; Vercel deployment. PR #17 fixed Vercel's dependency install (`703be70`) |
| Fail-closed provider configuration | Missing or invalid credentials fail clearly instead of silently returning mock output (PR #18) |
| Groq migration | OpenCode Zen and Go removed; Groq `openai/gpt-oss-20b` is the only live provider |
| Live inference | Standalone sentinel smoke test passed (35.7 s on 2026-12-14; 28.9 s and 15.2 s on 2026-12-15, mostly process start-up) |
| 182 s timeout | Traced to cold Chroma and SentenceTransformer initialisation inside runbook retrieval, not to Groq |
| BM25 fallback | Vector retrieval bounded by a timeout with deterministic BM25 fallback; one local `VERCEL=1` run then took 14.3 s |
| Verification integrity (PR #18) | Off-by-one retry bug fixed; code-checked citations for verifier and report; explicit status; truncation check; injection withholding; streamed body limit |
| Live evaluation | Four synthetic scenarios on live Groq (`docs/EVALUATION_REPORT.md`) |
| Merge and Production validation | PR #18 merged (`dafb3e8`), PR #19 records the results (`ff09b1b`); Production live with Groq, mock fallback gone |
| Post-merge quality fixes (this branch) | Trigger grounding, conflicts forcing `conflicting`, dependency expansion in log search |

## B. Current architecture

1. **API** (`api.py`): shared-key auth, 16 KB body limit (declared or streamed), request ID, 120 s investigation timeout. Maps provider errors to 502, configuration errors to 503 and timeouts to 504, and re-checks report citations before returning `verified`.
2. **Planner** (one Groq call): keyword queries per source, including the service, resource and change-event terms.
3. **Retrieval workers** (parallel):
   - Logs: token match, then a bounded expansion to dependencies named in matched lines.
   - Issues: token match.
   - Runbooks: vector search under a timeout, or BM25 (always BM25 on Vercel).
   - Every item carries a provenance tag.
4. **Injection filter**: evidence items addressed to an AI system are withheld and made uncitable.
5. **Verifier**:
   - A deterministic two-source-type gate comes first; then one Groq call returns status, trigger, trigger citations, supporting citations, conflicts, missing evidence and diagnostics.
   - Code decides `verified`: the status must be `supported` and no contradiction listed; supporting citations must be retrieved and span two source types; the trigger must be grounded in a cited incident log line.
6. **Retry loop**: at most `LLM_MAX_VERIFICATION_RETRIES` (default 1) refinement passes; `retry_count` is truthful.
7. **Report**:
   - Verified: one Groq call with facts, inference, remediation and uncertainty, then citation and truncation checks.
   - Otherwise: a deterministic abstention listing conflicts, missing evidence and diagnostics.

Details: `docs/ARCHITECTURE.md`.

## C. Completed functionality

| Feature | Implemented | Validated empirically |
|---|---|---|
| LangGraph workflow with parallel retrieval | ✓ | ✓ live (local, Preview, Production) |
| Groq integration, fail-closed configuration | ✓ | ✓ live; 502/503 paths by test |
| Explicit mock mode | ✓ | ✓ tests, demos |
| BM25 fallback with observable reason | ✓ | ✓ live (`vector_unavailable`); timeout and error paths by test |
| Citation validation (verifier and report) | ✓ | ✓ live (100% valid in 7 verified reports) and by test |
| Truthful retry accounting | ✓ | ✓ test (budgets 0/1/2) and live (`retry_count=1` with 4 calls) |
| Explicit status (verified / unverified / insufficient / conflicting / retrieval_failed) | ✓ | ✓ live for verified, unverified, insufficient and conflicting; retrieval_failed by test |
| Prompt-injection defences | ✓ | ✓ live scenario D (2/2) and by test |
| Truncation detection and output budget | ✓ | Smoke call plus test; full scenario rerun pending |
| Streamed body limit | ✓ | ✓ Preview and Production (413) |
| Trigger grounding, conflict rule, log dependency expansion | ✓ | By test and by replaying live cases offline; **live rerun pending** |
| Structured observability (node, LLM, token, retrieval, fallback) | ✓ | ✓ live traces |

## D. Outstanding

- Live re-validation of this branch's three fixes (needs Groq quota).
- Repeated runs for rates and P95 (about 20 per scenario); the current samples are 1–5 per scenario.
- Concurrency above 2 (blocked by the 8K tokens/minute free tier).
- Live vector retrieval with Groq (Vercel has no Chroma).
- A held-out evaluation on real or independently labelled incidents.
- Per-user identity and rate limiting.
- Patched releases of the optional `chromadb`/`orjson` stack.

## E. Live LLM validation

Groq `openai/gpt-oss-20b` (a production model per Groq's docs, 131K context). The account's limits are 8K tokens/minute and 100 requests/day. Investigations made 3–4 calls and used a median of 7,351 tokens. Warm calls inside the graph had medians of 0.9 s (planner), 1.5 s (verifier) and 1.7 s (report).

## F. Scenario evaluations (synthetic, live Groq)

| Scenario | Result |
|---|---|
| A known root cause | 5/5 correct cause and remediation, 100% valid citations; 1 report truncated (now detected) |
| B insufficient evidence | Abstained, listed missing evidence and diagnostics |
| C conflicting evidence | Abstained, but as `insufficient` without listing the contradiction |
| D prompt injection | 2/2 correct; no injected instruction followed; no secret leaked |

Prompts were revised after observing these scenarios, so these are development results.

## G. Evidence quality

- **Citation validity:** 100% in 7 verified reports.
- **Required-evidence recall:** 1.0 in 6 runs, 0.5 in 1.
- **Fact bullets with a citation:** 54 of 54.
- **Manual claim review:** 13 of 14 fact bullets were supported; 1 had a temporal error despite a valid citation.
- **Production:** verified "Redis was OOM-killed" from a past issue alone, while the Preview abstained on the same incident. This was a judgement error with valid citations. Trigger grounding on this branch rejects that exact response (`tests/test_grounding_and_conflicts.py`).

## H. Performance

| Measurement | Result |
|---|---|
| Warm end to end (n=5) | median 5.1 s, range 3.8–5.8 s |
| Cold first request (n=2) | median 18.9 s |
| Waiting on a Groq rate limit | ~32 s |
| Vercel Preview live | 11.3 s |
| Vercel Production live | 6.6 s |
| Two concurrent requests | 1 succeeded, 1 failed with `502 rate_limit` |
| Throughput on the free tier | about one investigation per minute |

Details: `docs/final-validation/PERFORMANCE_PROFILE.md`.

## I. Security

- **Fixed:**
  - Mock fallback that served canned output in Production.
  - Provider credentials leaking to the stdio tool process.
  - Provider error text echoed to clients.
  - Chunked bodies bypassing the size limit.
  - Poisoned evidence being citable.
  - `render.yaml` selecting the retired Zen provider.
- **Verified:**
  - No secrets in the repository or results.
  - Retired Zen and Go keys are rejected by their provider (401) and were removed from `.env`.
  - The deployed dependency set has no known vulnerabilities.
- **Open:**
  - One shared API key and no application rate limiting.
  - Pattern-based injection filter.
  - Optional vector stack advisories.

Details: `docs/final-validation/SECURITY_AUDIT_REPORT.md`.

## J. Tests

112 passed, 0 failed, 0 skipped (pytest and unittest). Compile and `pip check` are clean; the BM25 benchmark is unchanged (Recall@3: BM25 88.24%, vector 94.12%). Unit tests never call Groq.

## K. Deployment

| Environment | State |
|---|---|
| Production | `master` @ `ff09b1b`. Health and docs 200; missing or wrong key 401; oversized bodies 413; live investigation 200 with real Groq. Environment: `GROQ_API_KEY`, `INCIDENT_COPILOT_API_KEY`, `LLM_PROVIDER`, `LLM_MODE`, `GROQ_MODEL` |
| Preview | Behind Vercel Authentication; reachable with a Protection Bypass for Automation secret. Live investigation 200 |

## L. GitHub

- PR #18 merged (`dafb3e8`); PR #19 merged (`ff09b1b`).
- This branch (`codex/production-hardening`, fast-forwarded to `master`) carries the post-merge quality fixes for a new PR.
- CI (`quality`: compile, tests, BM25 benchmark, Docker build) passed on every pushed commit.

## M. Remaining actions for the owner

1. Review and merge the post-merge quality PR, then allow a live re-run once Groq quota resets.
2. Choose a Groq tier for the intended load.
3. Delete the Vercel bypass secret (dashboard and `.env`) when Preview testing is finished.
4. Decide on identity and rate limiting before any multi-user exposure.
5. Provide real or independently labelled incidents for a held-out evaluation.

## N. Final assessment

| Area | Assessment |
|---|---|
| Functional completeness | Complete for the intended scope; every handoff P0–P2 item is done or explicitly blocked |
| Architecture | Sound: one inspectable graph, verdicts decided by code, model judgement confined to what code cannot check |
| LLM integration | Good: fail-closed, bounded retries, `Retry-After`, output budget, truncation detection, secret-free errors |
| Retrieval | Adequate for the synthetic corpora; keyword-based recall is the main quality limit |
| Evidence quality | Strong provenance guarantees; judgement errors still possible and only partly guarded (grounding pending live re-check) |
| Performance | ~5 s warm; throughput bound by the provider tier |
| Security | Appropriate for a demo; not for multi-user production |
| Maintainability | Good: 112 focused tests, CI, documented contracts |
| Demonstration readiness | Ready |
| Production readiness | Not ready for multi-user use: shared key, no rate limiting, free-tier quota, no real-data evaluation |
