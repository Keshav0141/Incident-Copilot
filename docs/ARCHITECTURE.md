# Architecture

## Goal

Incident Copilot investigates a production incident by retrieving evidence from three source types: logs (including metric and deployment events written as log lines), historical issues, and runbooks. It then either returns a root-cause report whose citations are checked against the retrieved evidence, or abstains and explains what is missing or contradictory.

It is one orchestrated LangGraph workflow with parallel retrieval workers. It is not a set of independent autonomous agents.

## Data flow

```mermaid
flowchart TD
    Client["Client: POST /investigate<br/>X-API-Key"] --> API["FastAPI api.py<br/>auth, size limits, request ID, 120 s timeout"]
    API --> Planner["planner (Groq)<br/>source-specific keyword queries"]
    Planner --> Logs["logs worker<br/>keyword search"]
    Planner --> Issues["issues worker<br/>keyword search"]
    Planner --> Runbooks["runbooks worker<br/>vector (bounded) or BM25 fallback"]
    Logs --> Filter["injection filter<br/>withhold matching items"]
    Issues --> Filter
    Runbooks --> Filter
    Filter --> Agg["aggregator<br/>fan-in barrier"]
    Agg --> Gate{"citations from<br/>>= 2 source types?"}
    Gate -- no --> Retry{"retry budget left?"}
    Gate -- yes --> Verifier["verifier (Groq)<br/>supported / insufficient / conflicting"]
    Verifier --> Check{"status supported AND<br/>verifier citations retrieved<br/>from >= 2 types?"}
    Check -- no --> Retry
    Retry -- yes --> Planner
    Retry -- no --> Abstain["deterministic report<br/>conflicts, missing evidence, diagnostics"]
    Check -- yes --> Report["report (Groq)<br/>facts / inference / remediation"]
    Report --> Cite{"every report citation retrieved,<br/>at least one, not truncated?"}
    Cite -- yes --> Verified["status=verified"]
    Cite -- no --> Unverified["status=unverified"]
    Abstain --> Response["JSON response<br/>status, citations, retrieval, timings"]
    Verified --> Response
    Unverified --> Response
```

## Components

| Component | File | Behaviour |
|---|---|---|
| API | `api.py` | Shared-key auth (`X-API-Key`, constant-time compare). 16 KB `Content-Length` limit, 4,000-char incident limit, request ID, `INVESTIGATION_TIMEOUT_SECONDS`. Maps provider errors to 502, configuration errors to 503, timeouts to 504. Re-validates report citations before returning `verified=true` |
| Graph wiring | `graph/build_graph.py` | `START → planner → {logs, github, docs} → aggregator → verifier → (planner \| report) → END` |
| State | `graph/state.py` | Incident, plan, three findings strings, verification fields, retry count, `retry_scheduled`, citation checks, LLM call count, and per-source `retrieval` metadata (merged with a reducer because the retrieval nodes write in parallel) |
| Planner | `graph/nodes.py` | One Groq call that turns the incident into three keyword queries (service, error, resource and change-event terms). Falls back to incident keywords if the JSON is unusable |
| Retrieval workers | `graph/nodes.py`, `mcp_servers/*.py` | Logs and issues: token match over `logs.jsonl` and `issues.json`; log search then follows dependency identifiers named in matched lines (`*-db`, `*-cache`, `*-lb`, `host=`, `pool=`, …) and appends up to 6 related lines under a labelled heading. Runbooks: Chroma vector search bounded by `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS`, BM25 on timeout, error or missing index. Every evidence item carries a provenance tag such as `[log: file:line]`, `[issue: #N]` or `[runbook: file.md#heading]` |
| Transport | `graph/nodes.py::_call_mcp_tool` | Locally: each tool runs as a FastMCP server over stdio and receives only retrieval settings, no credentials. On Vercel (`VERCEL` set): the same functions run in-process in worker threads, because serverless functions cannot keep stdio child processes |
| Injection filter | `security.py::withhold_injection_lines` | Pattern-based. Withholds whole evidence items (lines, or runbook chunks) that address an AI system; keeps the identifier, drops the citation brackets so the item cannot be cited |
| Verifier | `graph/nodes.py::verifier_node` | Deterministic gate first: at least two source types must carry citations, otherwise `insufficient` with no LLM call. Then one Groq call returns status, supporting citations, conflicts, missing evidence and diagnostics. Code accepts `verified` only if status is `supported`, no real contradiction is listed (any listed contradiction makes the status `conflicting`), the supporting citations exist in this investigation's evidence across at least two source types, and the named trigger is grounded: at least half of the trigger's distinctive terms (numbers as whole tokens, long words by stem) appear in the cited, retrieved incident log lines (`grounding.py`). The trigger check is reported on every run that names a trigger |
| Retry loop | `verifier_node` + `_route_after_verifier` | The verifier schedules a refinement pass only while `retry_count < LLM_MAX_VERIFICATION_RETRIES` (0–2, default 1) and appends its `missing_angle` to the queries. `retry_count` equals the retries that ran |
| Report | `graph/nodes.py::report_node` | Verified: one Groq call with a facts / inference / remediation / uncertainty structure, then a deterministic citation check and truncation check. Unverified: deterministic text built from the verifier's conflicts, missing evidence and diagnostics, with no root-cause claim and no LLM call |
| Citations | `citations.py` | Extracts and normalises citations (full-width brackets, grouped citations, issue numbers) and compares them with the identifiers retrieved in this investigation |
| LLM client | `llm.py` | `ChatOpenAI` pointed at Groq. Explicit mock mode, fail-closed configuration, per-request timeout, output-token budget, bounded retries for transient errors honouring `Retry-After` up to a cap, and timing, token and truncation logs |
| Persistence | `memory.py` | Optional SQLite LangGraph checkpoints per `session_id`. Disabled on Vercel unless `INCIDENT_MEMORY_DB` is set |

## Why the verdict is computed in code

Trigger grounding was added after Production verified "Redis was OOM-killed" when only a past issue mentioned an OOM kill and the incident's logs showed only `connection refused`. The citations were valid, so the error was in the judgement; a code check that the trigger appears in this incident's logs now blocks it.

The model proposes, and code decides. A model may answer `"verified": true` while citing an identifier that was never retrieved, a single source type, or nothing at all. It may write a report that cites an invented line or stops mid-sentence. Each of those cases is caught by a deterministic check that needs no model call. The model's judgement is still needed for the parts code cannot check (does this evidence actually support this cause?), which is why the verifier prompt carries explicit rules on symptoms versus triggers, precedent versus observation, and quantities.

## Response contract

`POST /investigate` returns, in addition to `report`, `session_id` and `verifier_reasoning`:

| Field | Meaning |
|---|---|
| `status` | `verified`, `unverified` (a verified analysis whose report failed the citation or truncation checks), `insufficient_evidence`, `conflicting_evidence`, or `retrieval_failed` (every retrieval source failed) |
| `verified` | `true` only when `status=verified` |
| `retry_count` | Evidence-refinement retries that actually ran |
| `sources` | Report citations that exist in the retrieved evidence |
| `citations` | `cited`, `valid`, `invalid` and `validity` for the report |
| `verifier_citations` | The same check applied to the verifier's supporting citations |
| `trigger` | The verifier's claimed trigger, whether it is grounded in a cited incident log line, the matched terms, and the rejection reason |
| `retrieved_sources` | Every citation the retrieval tools returned |
| `retrieval` | Per source: `query`, `status` (ok / empty / failed), `mode` (keyword / vector / hybrid_rrf / bm25), `fallback`, `fallback_reason`, `withheld_items`, `citation_count`, `duration_ms` |
| `conflicts`, `missing_evidence`, `next_diagnostics` | The verifier's lists (model-generated, labelled as such in the report) |
| `request_id`, `duration_ms`, `llm_calls` | Same request ID as the `X-Request-ID` header |

Errors: 401 (missing or wrong key), 413 (declared body over 16 KB), 422 (invalid input), 502 `{"message", "error_class"}` (provider failure: `authentication_failure`, `rate_limit`, `model_unavailable`, `timeout`, …), 503 (server configuration), 504 (investigation timeout).

A sanitised sample response is in [`examples/sample_investigation_response.json`](../examples/sample_investigation_response.json).

## Observability

All logs are structured and never contain the incident text, retrieved evidence, prompts or report.

A sanitised trace of one warm, verified Scenario A investigation (`evaluation/results/*perf-sequential.json`, run `a-2-1`), reconstructed from its metrics log lines:

```text
llm_complete provider=groq duration_ms=838.08 attempts=1 failed=false response_chars=… input_tokens=400 output_tokens=343
node_complete node=planner duration_ms=851.91 llm_calls=1 retry_count=0
retrieval_complete source=logs duration_ms=5.73 citation_count=13 failed=False mode=keyword fallback=False
retrieval_complete source=issues duration_ms=10.30 citation_count=4 failed=False mode=keyword fallback=False
retrieval_complete source=runbooks duration_ms=17.53 citation_count=2 failed=False mode=bm25 fallback=True
llm_complete provider=groq duration_ms=1633.56 attempts=1 failed=false response_chars=… input_tokens=2230 output_tokens=1088
node_complete node=verifier duration_ms=1640.28 llm_calls=1 verified=True status=supported retry_count=0 retry_scheduled=False
llm_complete provider=groq duration_ms=2631.81 attempts=1 failed=false response_chars=… input_tokens=2061 output_tokens=2048
node_complete node=report duration_ms=2638.49 llm_calls=1 verified=True cited=… invalid_citations=0
{"message": "investigation_complete", "request_id": "…", "status": "verified", "duration_ms": 5244.87, "llm_calls": 3, "retry_count": 0, "citation_count": …, "invalid_citation_count": 0, "runbook_mode": "bm25", "runbook_fallback": true}
```

This run's report hit the 2,048-token output cap (`output_tokens=2048`) and was cut off. It led to the explicit output budget and the truncation check added in `21e45ff`. Under the current code, a `finish_reason=length` report is returned as `status=unverified`, and an `llm_truncated` warning is logged.

## Deployment shape

- **Vercel** (`pyproject.toml` → `api:app`): installs only the default dependencies, so runbook search is BM25 (`fallback_reason=vector_unavailable`). Requests are stateless. Vercel's default function duration is 300 s, above the app's 120 s bound.
- **Docker / Render** (`Dockerfile`, `render.yaml`): the API-only image, also BM25. `render.yaml` mounts a disk for SQLite checkpoints.
- **Local**: the optional `requirements-retrieval.txt` plus `python ingest_docs.py` enable Chroma vector search over `seed_data/runbooks`. Cold initialisation takes about 165 s, hence the timeout and fallback.
