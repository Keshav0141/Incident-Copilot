# Live investigation performance profile

## Execution order

```text
planner (Groq) -> logs + issues + runbooks (parallel)
  -> aggregator -> verifier (Groq)
  -> [planner -> retrieval -> verifier again, at most LLM_MAX_VERIFICATION_RETRIES times]
  -> report (Groq only when verified; deterministic text otherwise)
```

A first-pass verified investigation makes 3 LLM calls. An investigation that uses its one refinement retry makes 4 or 5.

## History

| Date | Measurement | Notes |
|---|---|---|
| 2026-12-14 | ~182 s, timed out | Cold local stdio MCP path; Chroma and SentenceTransformer initialisation exceeded 90 s inside runbook retrieval |
| 2026-12-14 | 14,278 ms end to end | One local run with `VERCEL=1`, runbook vector retrieval bounded at 5.9 s, then BM25 fallback; seed corpus; commit `5e5b8b8` |
| 2026-12-15 | 3.8–5.8 s warm, ~18–20 s cold | 9 successful live runs on the final code, scenario corpora, BM25 runbooks (below) |

The 182 s → 14.3 s improvement came from bounding vector retrieval with a timeout and a BM25 fallback. The 2026-12-15 numbers are not directly comparable to the 14.3 s run: they use different corpora, the runbook path never attempts vector search (as on Vercel), and they separate cold and warm requests.

**Correction to earlier notes.** The 14.28 s run was a local process with `VERCEL=1` set, not a request to a Vercel deployment. Also, at that commit `LLM_MAX_VERIFICATION_RETRIES=1` actually allowed zero retries because of an off-by-one bug (fixed in `0bd6930`).

## 2026-12-15 measurements

Setup: in-process FastAPI on Windows (Python 3.11.9), `VERCEL=1` path, Groq `openai/gpt-oss-20b`. Runs were sequential and at least 70 s apart unless stated. The figures come from the 10 requests in [`evaluation/results/`](../../evaluation/results): 9 succeeded, 1 was rate-limited. Reproduce them with `evaluation/summarize_results.py evaluation/results/*.json`.

| End-to-end latency | n | median | mean | min | max |
|---|---:|---:|---:|---:|---:|
| Warm, no rate-limit wait | 5 | 5,133 ms | 4,832 ms | 3,821 ms | 5,790 ms |
| Cold first request in a process | 2 | 18,881 ms | 18,881 ms | 17,950 ms | 19,812 ms |
| Waited on a Groq rate limit | 2 | 31,895 ms | 31,895 ms | 30,741 ms | 33,049 ms |

| Component (runs without rate-limit waits) | n | median | min | max |
|---|---:|---:|---:|---:|
| Planner node (one Groq call) | 9 | 906 ms | 706 ms | 9,703 ms (first call in a cold process) |
| Verifier node (one Groq call) | 9 | 1,514 ms | 1,222 ms | 1,983 ms |
| Report node (Groq call when verified; 0 ms when deterministic) | 7 | 1,746 ms | 0 ms | 2,639 ms |
| Logs retrieval | 11 | 6 ms | 2 ms | 44 ms |
| Issues retrieval | 11 | 10 ms | 4 ms | 47 ms |
| Runbook retrieval (BM25, vector unavailable) | 11 | 18 ms | 8 ms | 1,736 ms (first call, module import) |

| Per successful request | n | median | range |
|---|---:|---:|---:|
| LLM calls | 9 | 3 | 3–4 |
| Total tokens (input + output, from provider usage metadata) | 9 | 7,351 | 6,918–8,170 |
| Verification retries | 9 | 0 | 0–1 |

The development runs in `evaluation/results/development/` (intermediate code) show the same pattern: a warm median of 5.0 s (n=7) and a cold median of 16.7 s (n=6).

The cold path adds about 13 s, mostly from importing the LangChain/LangGraph stack and opening the first TLS connection to Groq. On Vercel this cost applies to cold function instances.

P95 is not reported; the sample is too small.

## Concurrency and provider quota

The Groq account used here reports `x-ratelimit-limit-tokens: 8000` (per minute) and `x-ratelimit-limit-requests: 100` (per day). These match Groq's published base limits for `openai/gpt-oss-20b`: 10 RPM, 100 RPD, 8K TPM and 200K TPD.

| Concurrency | Requests | Succeeded | Failed | Notes |
|---|---:|---:|---:|---|
| 1 (sequential, 70 s apart) | 8 | 8 | 0 | One run waited on a 429 within the 15 s cap and still completed |
| 2 (simultaneous) | 2 | 1 | 1 | Failure: HTTP 502, `error_class=rate_limit`; Groq's `retry-after` exceeded the 15 s cap, so the request failed fast instead of waiting |
| 5 | not run | — | — | Five investigations need about 37K tokens in one minute against an 8K quota, so the outcome is predictable. Running it would have spent about 15% of the daily request quota |

**Throughput on this quota is about one investigation per minute.** This is a provider-tier limit, not an application bottleneck: retrieval contention was not observed, since retrieval takes milliseconds. A paid Groq tier changes this; Groq's models page lists 250K TPM and 1K RPM for this model on the Developer plan. A rate-limited request fails with a clear 502 and `error_class=rate_limit`. It never returns mock or partial output.

## Fallback reliability

| Condition | Behaviour | Evidence |
|---|---|---|
| Vector retrieval succeeds | `retrieval.runbooks.mode=vector`, `fallback=false` | `tests/test_docs_retrieval.py` |
| Vector retrieval exceeds `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS` | BM25 result, `fallback=true`, `fallback_reason=vector_timeout` | `tests/test_serverless_runtime.py`, `tests/test_verification_correctness.py` |
| Vector backend raises an error (Vercel path) | BM25 result, `fallback_reason=vector_error` | Added in `0bd6930`; the stdio path already did this |
| Chroma not installed or index missing (Vercel, Docker API image) | BM25, `fallback_reason=vector_unavailable` | All 2026-12-15 live runs |
| A retrieval tool raises | `retrieval.<source>.status=failed`; graph continues on the other sources | `tests/test_graph_regression.py` |
| All three retrieval tools fail | API `status=retrieval_failed`, `verified=false` | `tests/test_verification_correctness.py` |

A BM25 fallback is never reported as vector retrieval: the API returns the mode and reason for every investigation.

## Time budgets

| Bound | Default | Where |
|---|---:|---|
| Per Groq request (`LLM_REQUEST_TIMEOUT_SECONDS`) | 30 s | `llm.py` HTTP client |
| Attempts per LLM call (`LLM_MAX_ATTEMPTS`) | 3 | `llm.py`, transient errors only |
| Longest provider `Retry-After` honoured (`LLM_MAX_RETRY_AFTER_SECONDS`) | 15 s | `llm.py`; longer waits fail fast |
| Runbook vector retrieval (`RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS`) | 20 s | Then BM25 |
| Whole investigation (`INVESTIGATION_TIMEOUT_SECONDS`) | 120 s | API returns 504 |
| Vercel function duration | 300 s default and maximum on Hobby with fluid compute (800 s maximum on Pro) | Vercel docs, last updated 2026-08-24 |

The 120 s application bound sits inside Vercel's 300 s limit, so the client receives the application's own 504 rather than a platform kill. After a 504, a synchronous provider call already running in a worker thread is not cancelled; it finishes or times out at its own 30 s bound.

None of these defaults was raised to make measurements pass.
