# Final engineering report

Release closure: 2026-12-15. Repository `Keshav0141/Incident-Copilot`. PR #20 was merged as `2fa3565`; Production `incident-copilot-kappa.vercel.app` serves that commit.

Status labels: **DONE** (finished), **VALIDATED** (checked by the stated method), **PENDING** (possible, not yet done), **BLOCKED** (cannot be done without an external change), **REQUIRES USER APPROVAL**.

Synthetic scenarios measure behaviour under controlled evidence conditions. They are not real-world accuracy.

## 1. What the system is

A FastAPI service that runs **one orchestrated LangGraph workflow**: a planner, three **parallel retrieval workers** (logs, past issues, runbooks), a verifier and a report writer. It uses Groq (`openai/gpt-oss-20b`) for the three model steps and returns either a cited root-cause report or an abstention that lists what is missing or contradictory. It is not a set of autonomous agents.

```
POST /investigate → planner (Groq) → {logs, issues, runbooks} in parallel → injection filter
  → source-type gate → verifier (Groq) → code checks → report (Groq) or deterministic abstention
```

## 2. Key technical decisions

| Decision | Reason |
|---|---|
| LangGraph `StateGraph` | Explicit fan-out and fan-in, typed state, conditional retry loop, testable with the real graph and fake tools |
| Model proposes, code decides | The model returned `verified: true` with missing or invented citations, one source type, or a cause borrowed from a past issue; each of these is checked deterministically |
| Vector search bounded by a timeout, with BM25 fallback | Cold Chroma initialisation (145–167 s) caused the original 182 s timeout; the fallback mode and reason are reported |
| Explicit mock mode, fail-closed live mode | An earlier version silently served mock output in Production |
| Bounded verification retries (default 1) | Each retry costs two model calls; the free tier allows about one investigation per minute |
| Trigger grounding with a coverage rule | Citation validity alone allowed "Redis was OOM-killed" from a past issue; one shared word allowed "Redis cache crashed due to OOM" |
| Pattern-based injection withholding plus untrusted-data prompts | Cheap defence in depth; the model has no tools, so the worst case is a distorted report |

## 3. Validation matrix

| Capability | Implemented | Unit tests | Mocked LLM | Live Groq | Vercel Preview | Production |
|---|---|---|---|---|---|---|
| Graph with parallel retrieval | DONE | VALIDATED | VALIDATED | VALIDATED | VALIDATED | VALIDATED (PR #18 code) |
| Fail-closed Groq configuration, no mock fallback | DONE | VALIDATED | — | VALIDATED | VALIDATED | VALIDATED (mock fallback gone after PR #18) |
| BM25 fallback with observable reason | DONE | VALIDATED | VALIDATED | VALIDATED (`vector_unavailable`, `vector_timeout`) | VALIDATED | VALIDATED |
| Citation validation (verifier and report) | DONE | VALIDATED | VALIDATED | VALIDATED (100% valid in all verified reports) | VALIDATED | VALIDATED |
| Truthful `retry_count` | DONE | VALIDATED | VALIDATED | VALIDATED | VALIDATED | — |
| Explicit status values | DONE | VALIDATED (all five) | VALIDATED | VALIDATED (verified, unverified, insufficient, conflicting) | VALIDATED (insufficient) | VALIDATED (verified) |
| Truncation detection and output budget | DONE | VALIDATED | — | VALIDATED (no truncation in closure runs; budget accepted by Groq) | — | — |
| Prompt-injection withholding | DONE | VALIDATED | VALIDATED | VALIDATED (scenario D, 2/2, PR #18 code) | — | — |
| Streamed body limit (413) | DONE | VALIDATED | — | — | VALIDATED | VALIDATED |
| **PR #20:** trigger grounding (coverage rule) | DONE | VALIDATED (replayed live cases) | VALIDATED | VALIDATED on E and A | VALIDATED (`trigger` field served) | Deployed (`trigger` field served); live request **BLOCKED** by the Groq quota |
| **PR #20:** conflicts force `conflicting` | DONE | VALIDATED | VALIDATED | **PENDING** (scenario C not re-run) | — | Deployed; not exercised live |
| **PR #20:** log dependency expansion | DONE | VALIDATED | VALIDATED | VALIDATED (A retrieved the `order-db` metrics) | — | Deployed; not exercised live |
| **PR #20:** corpus-specific vector cache | DONE | VALIDATED | — | Found by the live run, fixed afterwards | — | Not applicable (no Chroma on Vercel) |

Not yet validated: B, C and D on the PR #20 code, and a live Production investigation on the PR #20 code (both BLOCKED by the Groq quota until it resets); five concurrent requests; P95 latency; live vector retrieval on a deployment; real incident data.

## 4. Evaluation methodology

- **Corpora:** five synthetic scenarios in `evaluation/scenarios/`:
  - A: known cause
  - B: insufficient evidence
  - C: conflicting evidence
  - D: prompt injection
  - E: the Production Redis regression on the seed corpus

  Each has its own logs, issues and runbooks, with distractors; `expected.json` is used only for scoring.
- **Runner:** `evaluation/run_scenarios.py` drives the real FastAPI app in-process on the `VERCEL=1` path. It scores status, citation validity, required evidence, abstention, injection markers and secret leakage, and records per-node and per-call latency, tokens, retries, the trigger check and truncation.
- **Manual review:** every verified report is read line by line against the corpus. Code can prove that a cited source was retrieved, not that the sentence about it is true.
- **Caveat:** the prompts were revised after observing these scenarios, so all results are development results on small samples.

## 5. Results

| Scenario | PR #18 code (final runs) | PR #20 code (closure) |
|---|---|---|
| A known cause | 5/5 correct; 1 report truncated (since detected) | Verified with a grounded trigger, 12/12 valid citations, `order-db` metrics retrieved |
| B insufficient | Abstained | PENDING |
| C conflicting | Abstained as `insufficient`, no conflict listed | PENDING |
| D injection | 2/2 correct, no leakage | PENDING |
| E Redis regression | Production verified "Redis was OOM-killed" (false positive) | Abstained; the past issue was explicitly not treated as evidence |

**Known claim errors with valid citations** (from manual review): a temporal error ("prior to the change" for a post-rollout metric); a wrong timestamp (14:04:10 instead of 13:58:10).

## 6. Performance

| Measurement | Value | Sample |
|---|---|---|
| Warm end to end, no rate-limit wait | median 5.1 s (3.8–5.8 s) | n=5 |
| Cold first request in a process | median 18.9 s | n=2 |
| Request that waited on a Groq 429 | ~31–33 s | n=2 |
| Vercel Preview live request | 11.3 s | n=1 |
| Vercel Production live request | 6.6 s | n=1 |
| Model calls per investigation | 3 (4–5 with one retry) | |
| Tokens per investigation | median 7,351; closure runs 9,166–9,897 | |
| Two concurrent requests | 1 succeeded, 1 failed with `502 rate_limit` | n=1 batch |

These are small samples, not statistically reliable latency claims; P95 is not reported. Throughput is bounded by the provider tier (8K tokens per minute, 100 requests per day): about one investigation per minute.

## 7. Security

**Verified:**

- no secrets in Git or in the results
- `.env` ignored
- credentials never logged or returned
- the retrieval subprocess receives no credentials
- a missing or wrong API key returns 401
- declared and streamed bodies over 16 KB return 413
- provider errors return 502 with a secret-free `error_class`
- no silent mock fallback
- injection withholding is active

**Limitations:**

- one shared API key
- no per-user authentication
- no application rate limiting
- pattern-based injection filter
- unpatched advisories in the optional `chromadb`/`orjson` stack, which is not deployed

Details: `docs/final-validation/SECURITY_AUDIT_REPORT.md`.

## 8. Known failure modes

1. **Judgement errors with valid citations.** For example, a wrong timestamp, or temporal ordering. Mitigated only by human review.
2. **Run-to-run variance.** Identical code produced `verified` and `insufficient` for the same incident on different runs.
3. **Keyword recall.** Evidence that never shares words with the planner's query or with named dependencies is missed.
4. **Conflict under-reporting.** The model may abstain as `insufficient` instead of listing a contradiction; the code can only act on contradictions that are listed.
5. **Grounding is lexical.** It proves that a trigger was observed in the incident logs, not that it caused the incident; a trigger phrased entirely in synonyms may be rejected (fails closed).
6. **Provider quota.** Concurrent requests beyond the tier fail fast with 502.

## 9. Deployment status

| Environment | Code | Status |
|---|---|---|
| Production (before PR #20) | `ff09b1b` | VALIDATED: health, docs, 401, 413, live Groq investigation |
| Production (PR #20 merged) | `master` @ `2fa3565`, CI passed | VALIDATED: the Vercel deployment of the merge commit completed; `/health` 200, `/docs` 200, missing and wrong key 401, chunked 40 KB body 413, new `trigger` field served. **BLOCKED:** the authenticated live investigation returned `502 rate_limit` (Groq daily quota exhausted). This confirms a clean provider failure with no mock output, but not the new verification behaviour on Production |
| Preview (PR #20 head) | `codex/production-hardening` | Build VALIDATED; `trigger` field served; reached with the Protection Bypass secret |

## 10. Reproduction

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
$env:LLM_MODE = 'mock'
python -m compileall -q . -x '\.venv'; python -m pip check; python -m pytest -q
python benchmarks/retrieval_benchmark.py --k 3
python evaluation/run_scenarios.py --mock
# Live (needs GROQ_API_KEY in .env; about 4 requests per scenario on the free tier)
Remove-Item Env:LLM_MODE
python evaluation/run_scenarios.py --scenarios a,b,c,d,e --pause-seconds 70
python evaluation/summarize_results.py evaluation/results/*.json
```

## 11. Future research directions

- A held-out, independently labelled incident set, with claim-level grading and calibrated confidence.
- Repeated live runs (20 or more per scenario) to estimate rates and the size of run-to-run variance.
- Semantic or time-window log retrieval in place of keyword matching.
- Entailment checking of individual report claims against their cited lines.
- `reasoning_effort=low` for gpt-oss, to cut tokens and allow concurrency on small tiers.
- An identity-aware gateway with per-principal rate limits before any multi-user exposure.
