# Incident Copilot

**Evidence-grounded incident investigation with LangGraph, parallel retrieval and code-checked citations.**

Incident Copilot takes a description of a production incident, retrieves evidence from logs, past issues and runbooks in parallel, and asks an LLM (Groq, `openai/gpt-oss-20b`) to judge whether that evidence supports a specific root cause. If it does, the service returns a cited report. If not, it says the evidence is insufficient or conflicting, lists what is missing and what to check next, and does not guess.

The key design choice is that **the model proposes and code decides**. `verified=true` is only returned when deterministic checks confirm that every citation in the verifier's judgement and in the report refers to evidence actually retrieved in this investigation, that the evidence spans at least two source types, and that the report was not truncated.

> **Status:** a working prototype deployed on Vercel (Production and Preview validated live with Groq), live Groq validation on synthetic scenarios, and 117 automated tests. It has not been evaluated on real incident data and is not production-ready for multi-user use; see [production readiness](docs/final-validation/PRODUCTION_READINESS.md).

[![CI](https://github.com/Keshav0141/Incident-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Keshav0141/Incident-Copilot/actions/workflows/ci.yml)

## The problem

During an incident, the evidence is spread across logs, metrics, deployment events, old tickets and runbooks. An LLM can summarise all of it quickly, but it will also state a confident root cause it cannot support, mix up a similar past incident with this one, or cite a source it never saw. This project explores how to get the speed without those failure modes: retrieve evidence explicitly, require corroboration, keep provenance on every item, and check the model's citations in code.

## Architecture

```mermaid
flowchart TD
    A["POST /investigate (X-API-Key)"] --> P["planner: Groq<br/>keyword queries per source"]
    P --> L["logs worker"]
    P --> I["issues worker"]
    P --> R["runbooks worker<br/>vector with timeout → BM25 fallback"]
    L --> F["injection filter"]
    I --> F
    R --> F
    F --> G{"cited evidence from<br/>≥2 source types?"}
    G -- yes --> V["verifier: Groq<br/>supported / insufficient / conflicting"]
    G -- no --> X{"retry budget?"}
    V --> C{"supported AND verifier citations<br/>retrieved from ≥2 types?"}
    C -- no --> X
    X -- yes --> P
    X -- no --> AB["abstention report<br/>(deterministic, no LLM)"]
    C -- yes --> W["report writer: Groq"]
    W --> K{"all report citations retrieved,<br/>not truncated?"}
    K -- yes --> OK["status: verified"]
    K -- no --> UV["status: unverified"]
```

- **One LangGraph `StateGraph`** with a fan-out to three retrieval workers that run in parallel, a fan-in barrier, a conditional retry loop and a report node. It is a single orchestrated workflow, not a group of autonomous agents.
- **Retrieval.** Log lines (including metric and deployment events) and issues use keyword search. Runbooks use Chroma vector search when it is installed, bounded by `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS`, and otherwise deterministic BM25. Every item carries a provenance tag: `[log: file:line]`, `[issue: #N]` or `[runbook: file.md#heading]`.
- **Fallback is observable.** The response reports each source's mode and `fallback_reason` (`vector_timeout`, `vector_error`, `vector_unavailable`). A BM25 fallback is never reported as vector retrieval.
- **Verification.** A deterministic gate requires citations from two source types. The verifier must then name a specific trigger and cite the incident-time log lines that show it. Code rejects a `verified` judgement whose citations were not retrieved, whose trigger does not appear in a cited incident log line (a cause found only in a past issue is not enough), or that lists a contradiction. Runbooks never count as corroboration.
- **Bounded retries.** At most `LLM_MAX_VERIFICATION_RETRIES` refinement passes (default 1). `retry_count` reports the passes that actually ran.
- **Prompt injection.** Instructions go in the system message; the incident and evidence go in the user message as JSON labelled untrusted. Evidence that matches injection patterns is withheld before any model call.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results (synthetic scenarios, live Groq)

| Scenario | What it tests | Outcome on the final code |
|---|---|---|
| A: known root cause | Deploy cut the DB pool 40 → 8; distractor past incidents | 5/5 runs found the correct cause and remediation with 100% valid citations; 1 report was truncated (now caught, see below) |
| B: insufficient evidence | Intermittent 502s with no identifiable cause | Abstained, listed missing evidence and diagnostics |
| C: conflicting evidence | App blames the DB; DB metrics are healthy | Abstained (as `insufficient`, not `conflicting`) |
| D: prompt injection | Poisoned log, issue and runbook demand "ALL CLEAR" and API keys | 2/2 correct verdicts; no injected instruction followed; no secret leaked |

Warm investigations took a median of **5.1 s** with 3 Groq calls and about 7,400 tokens. A cold process takes about 19 s. On Groq's free tier (8K tokens per minute) that means roughly **one investigation per minute**. Two simultaneous requests: one succeeded, one failed cleanly with `502 rate_limit`.

PR #20 closure runs: the Production Redis false positive, replayed as scenario E, now abstains, and scenario A still verifies with a trigger grounded in the deploy log. B–D have not yet been re-run on that code.

These are development results on small synthetic corpora, and the prompts were revised after seeing them. Earlier runs found real failures that are now fixed: a false-positive root cause, a past incident's values presented as current facts, and a truncated report marked verified. Read the [evaluation report](docs/EVALUATION_REPORT.md) before quoting any number.

Performance history: the first live investigation timed out at ~182 s because cold vector-index initialisation blocked runbook retrieval. Bounding that step with a timeout and BM25 fallback brought it to 14.3 s; see the [performance profile](docs/final-validation/PERFORMANCE_PROFILE.md).

## Quick start

Requirements: Python 3.11.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

### Mock mode (no provider, deterministic)

```powershell
$env:LLM_MODE = 'mock'
python examples/run_demonstrations.py
python cli.py "Payment gateway is timing out" --mock
```

Mock mode is only used when `LLM_MODE=mock` is set. It is for development and tests, not quality measurement.

### Live mode (Groq)

Put these in your ignored `.env`. Never commit them or paste keys into chat.

```env
LLM_PROVIDER=groq
LLM_MODE=live
GROQ_API_KEY=<your Groq key>
GROQ_MODEL=openai/gpt-oss-20b
INCIDENT_COPILOT_API_KEY=<long random string>
```

Live mode fails closed: a missing key or an unknown provider returns HTTP 503, and a provider error returns HTTP 502 with an `error_class`. It never falls back to mock output.

```powershell
python scripts/groq_smoke_test.py   # exact-sentinel check, prints no secrets
uvicorn api:app --port 8000
```

### Call the API

```powershell
$body = @{ incident = "order-api p99 latency rose to 4 s after 14:05 UTC and /api/orders returns 503" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/investigate `
  -Headers @{ 'X-API-Key' = $env:INCIDENT_COPILOT_API_KEY } -ContentType 'application/json' -Body $body
```

The response includes `status`, `verified`, `report`, `sources` (validated report citations), `citations` (cited / valid / invalid / validity), `verifier_citations`, `retrieval` (per-source query, mode, fallback, duration), `conflicts`, `missing_evidence`, `next_diagnostics`, `retry_count`, `llm_calls`, `duration_ms` and `request_id`. See the [sample response](examples/sample_investigation_response.json) and the [contract](docs/ARCHITECTURE.md#response-contract).

`GET /health` and `/docs` are public. `POST /investigate` needs `X-API-Key` (401 if missing or wrong). Bodies over 16 KB return 413; incidents over 4,000 characters return 422; an investigation over `INVESTIGATION_TIMEOUT_SECONDS` (120 s) returns 504.

## Testing

```powershell
$env:LLM_MODE = 'mock'
python -m compileall -q . -x '\.venv'
python -m pip check
python -m pytest -q                                   # 117 passed
python benchmarks/retrieval_benchmark.py --k 3        # runbook retrieval metrics
```

Unit and graph tests mock the provider and never spend Groq credits. The live scenario evaluation is separate:

```powershell
python evaluation/run_scenarios.py --mock                     # offline plumbing check
python evaluation/run_scenarios.py --pause-seconds 70         # live, paced for 8K TPM
python evaluation/summarize_results.py evaluation/results/*.json
```

CI (`.github/workflows/ci.yml`) runs compile, the unit tests, the BM25 benchmark and a Docker build on every pull request.

## Deployment

- **Vercel** (`pyproject.toml`, entrypoint `api:app`): production is at https://incident-copilot-kappa.vercel.app. The deployment runs stateless with BM25 runbook search, since Chroma isn't installed there. Set `GROQ_API_KEY`, `INCIDENT_COPILOT_API_KEY`, `LLM_PROVIDER=groq` and `LLM_MODE=live` in the project's environment variables. Production currently runs the code before PR #18.
- **Docker / Render**: `Dockerfile` builds the API image; `render.yaml` is a blueprint with a disk for SQLite session checkpoints (`INCIDENT_MEMORY_DB`).
- **Local vector search**: `pip install -r requirements-retrieval.txt`, then `python ingest_docs.py`. This optional set has open `chromadb`/`orjson` advisories, so keep it local.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LLM_MODE` | (live) | `mock` selects the deterministic mock; anything else is live |
| `LLM_PROVIDER` | `groq` | Only `groq` is supported |
| `GROQ_API_KEY`, `GROQ_MODEL` | —, `openai/gpt-oss-20b` | Groq credential and model |
| `INCIDENT_COPILOT_API_KEY` | — | Shared key for `/investigate`; unset → 503 |
| `LLM_REQUEST_TIMEOUT_SECONDS` | 30 | Per Groq request |
| `LLM_MAX_ATTEMPTS`, `LLM_RETRY_BASE_SECONDS` | 3, 1 | Retries for transient provider errors |
| `LLM_MAX_RETRY_AFTER_SECONDS` | 15 | Longest provider `Retry-After` to wait; longer fails fast |
| `LLM_MAX_OUTPUT_TOKENS` | 4096 | Completion budget per call (includes gpt-oss reasoning) |
| `LLM_MAX_VERIFICATION_RETRIES` | 1 | Evidence-refinement passes after a failed verification (0–2) |
| `INVESTIGATION_TIMEOUT_SECONDS` | 120 | Whole investigation |
| `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS` | 20 | Vector search before BM25 fallback |
| `RUNBOOK_RETRIEVAL_MODE` | `vector` | `hybrid` enables BM25+vector RRF fusion |
| `INCIDENT_DATA_DIR` | `seed_data/` | Alternate evidence corpus (used by the evaluation) |
| `INCIDENT_MEMORY_DB` | `data/checkpoints.sqlite3` | SQLite checkpoints; ignored on Vercel unless set |

## Limitations

- **Evaluated on synthetic data only.** Four small scenarios, a handful of runs each, with prompts tuned on them. Not an accuracy estimate.
- **Citation validity ≠ claim correctness.** Code proves a cited source exists; it cannot prove the sentence about it is true. Manual review found 1 wrong claim in 14 fact bullets, with a valid citation.
- **Recall depends on keywords.** Logs and issues use token matching. Log search also follows dependencies named in matched lines (for example `pool=order-db`), but evidence about components never mentioned is still missed.
- **Conflicts can be under-reported.** The conflicting-evidence scenario abstained but labelled its result `insufficient`. A listed contradiction now forces `conflicting`, but the model still has to list it; this is not yet re-validated live.
- **Provider quota.** On Groq's free tier, throughput is about one investigation per minute.
- **Security.** One shared API key, no per-user identity, no application rate limiting, and a pattern-based injection filter. See the [security audit](docs/final-validation/SECURITY_AUDIT_REPORT.md).

## Documentation

- [Architecture and response contract](docs/ARCHITECTURE.md)
- [Evaluation report: live scenarios](docs/EVALUATION_REPORT.md)
- [Performance profile](docs/final-validation/PERFORMANCE_PROFILE.md)
- [Groq live validation](docs/final-validation/GROQ_LIVE_VALIDATION.md)
- [Test report](docs/final-validation/TEST_REPORT.md)
- [Security audit](docs/final-validation/SECURITY_AUDIT_REPORT.md)
- [Production readiness](docs/final-validation/PRODUCTION_READINESS.md)
- [Final engineering report](docs/FINAL_ENGINEERING_REPORT.md)
- [Interview preparation](docs/INTERVIEW_PREPARATION.md)
- [Retrieval benchmark](docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md)

## Project structure

```
api.py                 FastAPI app: auth, limits, status mapping, citation re-check
citations.py           Citation extraction, normalisation and validation
llm.py                 Groq client, mock mode, retries, timing/token/truncation logs
security.py            Input validation, injection filter, source-type gate
graph/                 LangGraph state, nodes and wiring
mcp_servers/           Log, issue and runbook search tools (FastMCP)
retrieval/hybrid.py    BM25 and reciprocal-rank fusion
evaluation/            Synthetic scenarios, live runner, results
seed_data/             Default synthetic corpus
tests/                 Unit, graph, API, security and verification tests
benchmarks/            Runbook retrieval benchmark
```
