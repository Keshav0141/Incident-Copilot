# Live investigation performance profile

## Execution order

```text
planner (Groq) -> logs + issues + runbooks (parallel)
  -> aggregator -> verifier (Groq)
  -> report (Groq only when verified)
```

The graph can refine evidence after an unsuccessful verification. Live mode
defaults to one refinement retry through `LLM_MAX_VERIFICATION_RETRIES=1`;
tests retain the historical two-retry budget. A failed verification never
produces a verified report.

## Controlled measurement

One synthetic database-pool incident was run with `VERCEL=1`, live Groq,
`openai/gpt-oss-20b`, and zero refinement retries to isolate the first pass.
No prompt or report content was recorded in this report.

| Component | Measured duration |
|---|---:|
| Logs retrieval | 11.28 ms |
| Issues retrieval | 9.09 ms |
| Runbook retrieval | 5,857.11 ms (vector timeout, BM25 fallback) |
| Verifier Groq call | 1,118.71 ms |
| Report Groq call | 1,505.18 ms |
| End-to-end graph | 14,278.46 ms |

The run completed with `verified=true`, `retry_count=0`, and a 1,908-character
report. Groq returned HTTP 200 for both model calls. Token usage was not
exposed by the LangChain response and is not claimed.

## Root cause and fix

The earlier ~182-second local run used the non-Vercel stdio MCP path and cold
Chroma/SentenceTransformer initialization. The Vercel in-process runbook path
called vector initialization without the MCP server's timeout/fallback wrapper.
It could therefore spend over 90 seconds initializing before the graph could
finish.

The Vercel path now applies `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS` and falls back
to deterministic BM25 on timeout. This preserves retrieval availability and
keeps the serverless request bounded. Node and LLM completion logs now expose
duration, call count, verification state, and retry count without logging
credentials or incident content.
