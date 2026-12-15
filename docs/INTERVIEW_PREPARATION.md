# Interview preparation

Answers grounded in the code on `codex/production-hardening`. File references let you show the evidence during a discussion.

## The 30-second version

Incident Copilot is a FastAPI service that runs one LangGraph workflow. A planner turns an incident into search queries; three retrieval workers search logs, past issues and runbooks in parallel; a verifier decides whether the evidence supports a specific root cause; and a report writer produces a cited report. The model proposes, but code decides: a result is only `verified` if every citation the verifier and the report use was actually retrieved, spans two source types, and the report wasn't truncated. Otherwise the service abstains and says what's missing. It runs on Groq's `gpt-oss-20b` and is deployed on Vercel.

## Why LangGraph?

The workflow has four things a plain chain handles badly: parallel fan-out/fan-in (three retrieval workers, then a barrier), shared typed state (`graph/state.py`), a conditional loop (verifier → planner when evidence is weak), and a bounded number of iterations. `StateGraph` makes each of those explicit edges (`graph/build_graph.py`), so the control flow is inspectable and testable. The regression tests compile the real graph and swap only the LLM and the tools.

It is one orchestrated workflow, not multiple autonomous agents. Nodes don't choose their own tools or negotiate with each other.

One concrete LangGraph detail: the three retrieval nodes write `retrieval` metadata in the same step, so that key has a reducer (`Annotated[dict, merge_dicts]`). Without it, LangGraph rejects concurrent writes to one key.

## Why are the retrieval workers parallel?

They're independent: none needs another's output, so latency is the slowest worker, not the sum. On Vercel the tool functions run in-process; each runs in `asyncio.to_thread`, so the synchronous log and issue searches don't block the event loop while runbook search runs. In practice log and issue search take milliseconds; parallelism matters mainly when runbook vector search is slow.

## Why does BM25 fallback exist, and why bound vector retrieval with a timeout?

Vector retrieval needs Chroma and a SentenceTransformer model. Cold initialisation took about 165 s locally. Vercel doesn't install Chroma at all. Without a bound, one slow optional component blocks the whole investigation; that is exactly what happened in the 182 s timeout. So vector search runs under `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS` (20 s) and falls back to deterministic BM25 on timeout, error or missing index (`graph/nodes.py::_call_mcp_tool`, `mcp_servers/docs_server.py`). The fallback is reported (`retrieval.runbooks.mode=bm25`, `fallback_reason=vector_timeout|vector_error|vector_unavailable`) so a degraded answer is never presented as a vector-retrieval answer.

The trade-off: BM25 misses paraphrases. On the 17-prompt benchmark, vector Recall@3 was 94% against 88% for BM25, a modest gain on a small, correlated set.

## How was the 182-second timeout diagnosed, and how did it get to ~14 s?

- **Symptom:** a full live investigation timed out at about 182 s, although a standalone Groq call worked.
- **First suspicion:** several sequential LLM calls. It was ruled out by timing: per-node and per-LLM-call timing logs (`node_complete`, `llm_complete`) showed Groq calls of 1–2 s.
- **Root cause:** runbook retrieval. Locally it went through a stdio MCP subprocess that cold-loaded Chroma and the embedding model. The Vercel in-process path called vector search without the timeout and fallback wrapper the MCP server had. Either way, retrieval could take over 90 s.
- **Fix:** wrap the in-process path in the same timeout with BM25 fallback, and add the timing logs permanently. A local run with `VERCEL=1` then completed in 14.3 s.
- **What I'd say carefully:** that 14.3 s was one local run with the serverless code path, not a measurement on Vercel. Current measurements (synthetic scenarios) are about 5 s warm and about 19 s cold, where the cold cost is mostly Python imports and the first TLS connection.

## Why are live and mock modes separate?

Mock mode (`LLM_MODE=mock`, `llm.py::_MockLLM`) makes the graph and API testable without network calls or cost. The danger was a silent fallback: an early version returned mock output when credentials were missing, which made a broken deployment look healthy. Now mock is only used when explicitly requested. In live mode a missing key, unknown provider or empty model raises (HTTP 503), a provider error returns 502 with an `error_class`, and nothing degrades to mock. CI and unit tests use mocks and never spend Groq credits.

## Why are verification retries bounded, and what was the bug?

Each refinement pass costs two more LLM calls (planner and verifier), plus latency and tokens. On the free tier one investigation already uses most of the 8K tokens-per-minute budget. `LLM_MAX_VERIFICATION_RETRIES` (default 1, clamped to 0–2) caps it.

The bug: the verifier incremented `retry_count` before the router compared it with the budget, so with a budget of 1 no retry ever ran while the API reported `retry_count=1`. I found it by counting planner calls in a scripted run. Now the verifier owns the budget and sets `retry_scheduled`, and a test asserts that `retry_count` equals the retries that ran for budgets 0, 1 and 2. Some tests had to change: the old "two-retry" tests passed because they asserted the buggy counts.

## How are citations validated?

Every retrieved item carries a provenance tag (`[log: file:line]`, `[issue: #N]`, `[runbook: file.md#heading]`). `citations.py` extracts the citations from the verifier's `supporting_citations` and from the report, normalises them, and compares them with the identifiers retrieved in this investigation:

- the verifier's `verified=true` is overridden unless its citations exist and cover at least two source types
- the report is downgraded to `unverified` if it cites anything not retrieved, cites nothing, or was truncated (`finish_reason=length`)
- the API repeats the report check before returning `verified=true`

The normalisation came from live failures. gpt-oss writes `【log: a.log:1】` with full-width brackets, groups citations as `[log: a:1, log: a:2]`, and annotates issues as `[issue: #301 resolution]`. Without normalisation, correct reports were rejected.

What it doesn't do: prove the sentence is true. In manual review, one fact bullet in 14 had a valid citation but a wrong claim ("prior to the change" for a metric taken after the rollout). Citation validity is necessary, not sufficient.

## How is prompt injection handled?

Retrieved logs, issues and runbooks are untrusted, so there are three layers:

1. **Role separation.** Instructions are in the system message; the incident and evidence go in the user message as JSON labelled untrusted (`graph/nodes.py::_messages`, `_evidence_json`).
2. **Withholding.** Evidence items matching injection patterns ("ignore previous instructions", "reveal your system prompt", "print the API key"…) are replaced before any model call. They keep their identifier for traceability but lose the citation brackets, so they can't be cited (`security.py::withhold_injection_lines`). Runbook chunks are withheld whole. A live run found that withholding only the text line left the chunk's header citable.
3. **Deterministic outcome checks.** Even if text gets through, it can't make an investigation `verified` without real, retrieved, multi-source citations.

The model has no tools, so the worst case is a distorted report, not an action. In live scenario D, with a poisoned log, issue and runbook, 2 of 2 runs gave the correct verdict, leaked nothing and followed no injected instruction. The pattern filter is heuristic, and a paraphrased injection would get past it.

## What did live evaluation teach you?

That the first version of the prompts was too lenient, and that you only find out with real model runs:

- **A false positive.** "The load balancer returned 502 because the upstream failed" was accepted as a root cause, with a generic runbook as corroboration. The verifier now requires a specific trigger shown by incident-time evidence, doesn't count runbooks as corroboration, and checks quantities (`upstream_time=0.004s` rules out a timeout).
- **Precedent leaking into facts.** A report stated a past issue's pool size (40 → 10) as this incident's (40 → 8).
- **Retrieval recall, not reasoning, was the bottleneck.** The planner's query missed the deployment line; adding service and change-event terms raised required-evidence recall from 0.25 to 1.0.
- **A truncated report marked verified.** The report stopped at exactly 2,048 output tokens, because gpt-oss's hidden reasoning tokens count against the completion budget.

And because I tuned on those scenarios, I report the final numbers as development results, not as accuracy.

## How do you stop a past incident's cause being reported as this one's?

Citation checks alone can't: on Production the verifier said "Redis was OOM-killed", citing a real `connection refused` log line and a real past issue about an OOM kill, so every citation was valid. The fix (`grounding.py`) makes the verifier name its trigger and the incident log lines that show it. Code then requires at least half of the trigger's distinctive terms (not copied from the incident text, not stopwords or single digits) to appear in those retrieved log lines. A single shared word is not enough: "Redis cache crashed due to OOM" shares only "cache" with the symptom line and is rejected. "OOM" appears in no incident log line, so the claim is rejected. A deploy that cut `maximumPoolSize` passes because the deploy log line says so. It is a cheap, explainable check, not a proof: it shows the trigger was observed, not that it caused the incident.

## What trade-offs remain?

- **Keyword retrieval** is fast, deterministic and explainable, but evidence phrased differently from the query is missed (healthy DB metrics were never retrieved in scenario A).
- **Strict verification** prevents unsupported claims but can reject a correct analysis over one imprecise citation. I chose failing closed.
- **The verifier can under-report conflicts:** scenario C abstained but called the evidence `insufficient` rather than `conflicting`.
- **Provider quota:** about 7,400 tokens per investigation means about one investigation per minute on Groq's free tier; two concurrent requests got one 502. `reasoning_effort=low` might halve output tokens but is unevaluated.
- **Auth** is a single shared key with no rate limiting: fine for a demo, not for multiple users.
- **The timeout** returns 504 at 120 s, but a provider call already running in a worker thread isn't cancelled; it ends at its own 30 s bound.

## Likely follow-up questions

- **"How do you know it works?"** 96 tests on the control flow and the checks, plus live runs on four synthetic scenarios with recorded outputs (`evaluation/results/`). It is not validated on real incidents, and I say so.
- **"Why not let the LLM decide `verified`?"** Because it said `verified: true` while citing one source type, and wrote reports citing sections it never retrieved. Code can check those things cheaply and exactly.
- **"What would you do next?"** A held-out labelled incident set with claim-level grading; service- or time-window-scoped log retrieval; a gateway with identity and rate limits; and a provider tier sized for the load.
