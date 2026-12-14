# Incident Copilot

**Evidence-grounded DevOps incident investigation using LangGraph, MCP and retrieval.**

Incident-Copilot is a research/portfolio prototype that retrieves evidence from logs, historical issue records and runbooks in parallel, checks whether multiple source types corroborate a hypothesis, and returns a cited report or abstains when evidence is insufficient or conflicting.

> **Project status:** core implementation and local validation are complete. Live-provider evaluation, independent human-labelled incident evaluation and public cloud deployment remain outstanding. This is not presented as production-ready software.

[![CI](https://github.com/Keshav0141/Incident-Copilot/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Keshav0141/Incident-Copilot/actions/workflows/ci.yml)
[Latest post-merge CI run](https://github.com/Keshav0141/Incident-Copilot/actions/runs/49309227274)

## What this project demonstrates

- **Graph orchestration:** LangGraph StateGraph with explicit state, parallel retrieval fan-out, conditional routing and bounded verifier retries.
- **Tool integration:** three MCP servers for logs, issue records and runbooks.
- **Evidence verification:** minimum citation coverage across at least two source types followed by semantic corroboration checking.
- **Safe failure behaviour:** insufficient or conflicting evidence can lead to abstention instead of an unsupported root-cause claim.
- **Retrieval evaluation:** BM25, optional Chroma vector retrieval and configurable reciprocal-rank fusion (RRF).
- **Backend reliability:** authenticated FastAPI endpoint, request-size limits, timeouts, structured content-minimizing logs and optional SQLite checkpoints.
- **Testing and reproducibility:** graph/API regression tests, deterministic synthetic demonstrations, retrieval metrics and Docker/CI validation.

## Architecture

~~~mermaid
flowchart TD
    A["Incident description"] --> B["FastAPI / CLI"]
    B --> C["LangGraph planner"]
    C --> D["Logs MCP"]
    C --> E["Issues MCP"]
    C --> F["Runbooks MCP"]
    D --> G["Shared graph state"]
    E --> G
    F --> G
    G --> H["Evidence verifier"]
    H -->|"Retry if budget remains"| C
    H -->|"Verified or retries exhausted"| I["Report node"]
    I --> J["Cited report or abstention"]
    K["SQLite checkpointer"] <--> C
~~~

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for implementation details.

## Measured retrieval results

The local benchmark on the existing 17-prompt development set reported:

| Retriever | Recall@3 |
|---|---:|
| BM25 | 88.24% |
| Chroma vector | 94.12% |
| RRF hybrid | 88.24% |

Cold vector initialization was approximately **167 seconds** in that environment.

**Interpretation matters:** the 17 prompts include correlated paraphrases and are not independent real incidents. These figures measure runbook retrieval, not end-to-end root-cause accuracy. RRF did not improve over BM25 on this set, so direct vector ranking is the configured runbook mode when the vector backend is available; hybrid RRF remains opt-in with RUNBOOK_RETRIEVAL_MODE=hybrid. BM25 remains the fallback when vector retrieval is unavailable or too slow.

Full metrics and limitations: [retrieval benchmark report](docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md).

## Validation status

The post-validation remediation reported:

- **55 tests passed locally**.
- **55 tests passed in rebuilt Docker**.
- Project compilation and pip check passed.
- Docker Compose startup, health and SQLite persistence checks passed.
- All three deterministic demonstrations passed.
- [GitHub Actions run #85](https://github.com/Keshav0141/Incident-Copilot/actions/runs/49309227274) passed after merge to master.

These results validate tested software behaviour; they do not establish production accuracy or operational readiness under real incidents.

## Quick start

Requirements: Python 3.11.

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
~~~

Configure provider credentials and a long random INCIDENT_COPILOT_API_KEY in your ignored local .env. Never commit credentials. For deterministic local graph demonstrations, use mock mode.

### Run the demonstrations

~~~bash
python examples/run_demonstrations.py
~~~

The script uses synthetic evidence and a mock model. It demonstrates three graph outcomes: corroborated evidence, insufficient evidence and conflicting evidence. It is not a live-provider evaluation.

### Run tests

~~~bash
python -m compileall .
python -m unittest discover -s tests -v
python -m pip check
~~~

### Run the API

~~~bash
uvicorn api:app --reload --port 8000
~~~

GET /health is public. POST /investigate requires X-API-Key. See the API section below and [docs/PRODUCTION_CHECKLIST.md](docs/PRODUCTION_CHECKLIST.md).

### Docker Compose

Configure .env, then:

~~~bash
docker compose up --build -d
docker compose ps
curl http://localhost:8000/health
~~~

Compose is intended for local validation. It does not configure public TLS, distributed rate limiting or tenant identity.

## Reports and demo material

- [Architecture](docs/ARCHITECTURE.md)
- [Evaluation methodology and limitations](docs/EVALUATION.md)
- [Production checklist](docs/PRODUCTION_CHECKLIST.md)
- [Security audit](docs/final-validation/SECURITY_AUDIT_REPORT.md)
- [Retrieval benchmark report](docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md)
- [Test report](docs/final-validation/TEST_REPORT.md)
- [Portfolio demo script and interview guide](docs/PORTFOLIO_DEMO.md)

## Stack

- Python 3.11
- LangGraph `StateGraph` — conditional edges, parallel fan-out, retry loop
- `langchain-mcp-adapters` — loads MCP tools into LangGraph nodes
- `FastMCP` — builds the three MCP tool servers
- Configurable runbook retrieval: direct vector ranking by default when the optional Chroma index is available; RRF is opt-in with `RUNBOOK_RETRIEVAL_MODE=hybrid`; BM25 remains the fallback. Review the optional dependency audit before installing `requirements-retrieval.txt`.
- LLM: OpenCode Zen free-tier via `ChatOpenAI`, with optional OpenCode Go and mock mode
- FastAPI + CLI, `python-dotenv`

## Project Structure

```
.
├── mcp_servers/              # logs, issue, and runbook MCP servers
├── graph/                    # LangGraph state, nodes, and graph wiring
├── seed_data/                # synthetic logs, issues, and runbooks
├── tests/                    # security, graph, evaluation, and API tests
├── api.py                    # authenticated FastAPI endpoint
├── security.py               # input validation and evidence-safety helpers
├── eval.py                   # retrieval and root-cause proxy evaluation
├── eval_vector.py             # direct Chroma retrieval evaluation
├── eval_live_subset.py        # small live-provider evaluation
└── requirements.txt
```

## Setup

```bash
python -m venv .venv
.\\.venv\\Scripts\\activate        # Windows
# source .venv/bin/activate    # macOS/Linux
pip install -r requirements.txt
cp .env.example .env
```

Configure provider credentials in `.env`. For API access, also set a long random `INCIDENT_COPILOT_API_KEY` and keep it out of source control. The server deliberately refuses `POST /investigate` with HTTP 503 when this key is not configured. Do not commit real keys.

## API

Start the service:

```bash
uvicorn api:app --reload --port 8000
```

`POST /investigate` requires the `X-API-Key` header:

```bash
curl -X POST http://localhost:8000/investigate \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: $INCIDENT_COPILOT_API_KEY" \\
  -d '{"incident": "Redis is down, auth-service connection refused to redis.internal:6379"}'
```

- `GET /health` is public and returns process health only.
- `POST /investigate` requires the configured API key. The key grants the single `investigate` capability; missing or invalid keys receive HTTP 401.
- Requests larger than 16 KB are rejected with HTTP 413, and incident descriptions are limited to 4,000 characters.
- If the server key is unset, `POST /investigate` fails closed with HTTP 503.
- `INVESTIGATION_TIMEOUT_SECONDS` bounds graph execution (default: 120 seconds); an exceeded deadline returns HTTP 504.
- Responses include an `X-Request-ID` header. Logs are JSON and include request ID, method, path, status, duration, and investigation timing. Raw incident text, credentials, and retrieved evidence are intentionally excluded from request logs.
- Lightweight metrics logs record per-source retrieval time and citation count, provider call time and attempt count, and investigation verification/retry totals without recording the prompt or evidence text.
- Keep the API behind TLS and a trusted reverse proxy in any network deployment. This prototype uses one shared API key, not per-user identity, key rotation, or fine-grained multi-tenant authorization.

## Local Docker Compose

Copy `.env.example` to `.env`, configure provider credentials and a long random `INCIDENT_COPILOT_API_KEY`, then run:

```bash
docker compose up --build -d
curl http://localhost:8000/health
```

The Compose setup persists SQLite checkpoints in a named Docker volume. It is for local development; it does not configure public TLS, distributed rate limiting, or tenant identity. See [docs/PRODUCTION_CHECKLIST.md](docs/PRODUCTION_CHECKLIST.md) for the remaining external validation and production requirements.

## CLI

```bash
python cli.py "Payment gateway is timing out, stripe-api POST /v1/charges timed out after 10000ms"
python cli.py "Payment gateway is timing out" --mock
```

## Evaluation

`eval.py` reports retrieval hit rates, citation precision/recall, and a labelled root-cause keyword proxy. The root-cause proxy is not semantic or human-graded accuracy. The current 17 prompts include three correlated paraphrases and are not 17 independent incidents. See [docs/EVALUATION.md](docs/EVALUATION.md) for metric definitions, baselines, and limitations.

Run deterministic graph and API tests with:

```bash
python -m unittest discover -s tests -v
```

Run the BM25, vector, and RRF comparison (when the Chroma index and embedding model are available):

```bash
python benchmarks/retrieval_benchmark.py --k 3 --output artifacts/retrieval-results.json
```

It reports Recall@1/3/5, MRR, nDCG@3/5, average and first-query latency, per-backend failures, initialization time, and per-case rankings. The bundled 17 prompts are correlated development fixtures, not independent production incidents.

Run the three scripted, synthetic graph demonstrations with:

```bash
python examples/run_demonstrations.py
```

This uses deterministic fake evidence and a mock model, and writes `examples/demonstration_results.json`. It demonstrates graph behavior only, not live-provider quality.

## Environment variables

| Variable | Purpose |
|---|---|
| `INCIDENT_COPILOT_API_KEY` | Required shared API key for `/investigate`; keep it in an ignored local `.env` or a secret manager. |
| `LLM_MODE=mock` | Runs the deterministic local mock without a provider request. |
| `LLM_PROVIDER=zen` or `go` | Selects the configured OpenCode provider. |
| `OPENCODE_ZEN_API_KEY`, `ZEN_MODEL_ID` | Zen provider credential and model. |
| `OPENCODE_GO_API_KEY`, `OPENCODE_GO_BASE_URL`, `GO_MODEL_ID` | Go provider credential, endpoint, and model. |
| `LLM_REQUEST_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS`, `LLM_RETRY_BASE_SECONDS` | Provider timeout and bounded retry settings. |
| `INVESTIGATION_TIMEOUT_SECONDS` | Overall API graph timeout. |
| `INCIDENT_MEMORY_DB` | SQLite checkpoint database path; mount persistent storage for containers. |
| `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS` | Runbook vector/hybrid timeout before BM25 fallback. |
| `RUNBOOK_RETRIEVAL_MODE` | `vector` (default when Chroma is available) or `hybrid` for explicit RRF fusion; BM25 remains the fallback. |

`EMBEDDING_PROVIDER` in older `.env` files is currently unused; the local Chroma integration selects its sentence-transformer model in code.

The default `requirements.txt` is the API/test dependency set. The optional `requirements-retrieval.txt` adds Chroma and sentence-transformers for local vector work. It is intentionally separate because the current package index has unresolved security advisories for the latest available Chroma/orjson versions.

## Security and operational limitations

- API-key authentication is a shared-secret capability gate, not enterprise identity management.
- Request timeouts bound the HTTP request, but cancellation of downstream provider or subprocess work is best-effort; external operations may need their own native timeouts.
- JSON serialization and prompt instructions reduce prompt-injection risk but do not eliminate it.
- Citation presence is not proof of independent sources or factual correctness.
- The 2026-12-14 audit found known advisories in the optional full retrieval requirements (`chromadb` and `orjson`); the API-only Docker requirements had no known findings. The app uses Chroma's local persistent client and does not start its server API. Do not expose a Chroma server with the optional dependency set; see [the security audit](docs/final-validation/SECURITY_AUDIT_REPORT.md).
- Use TLS, secret management, provider-side limits, and human review before production deployment.


## Persistent sessions, PEFT experiment, and deployment

- Optional `session_id` values enable thread-scoped LangGraph checkpointing in SQLite. The API returns a session ID that can be reused for the same investigation thread. Configure `INCIDENT_MEMORY_DB`; persistent container storage is required.
- The optional LoRA experiment lives in `ml/finetune_lora.py`. Install `requirements-peft.txt` separately and supply human-labelled JSONL train/validation files. No adapter training result is claimed; see [docs/CONTEXT_PEFT_DEPLOYMENT.md](docs/CONTEXT_PEFT_DEPLOYMENT.md).
- `Dockerfile` builds the API image. `render.yaml` is a Render deployment blueprint with persistent storage. This repository contains deployment configuration, not a currently running public deployment.


## Validation commands

- `python -m unittest discover -s tests -v` runs unit, graph, API, retrieval-metric and SQLite checkpoint tests.
- `python benchmarks/retrieval_benchmark.py --k 3` compares BM25 with optional persisted Chroma vector and RRF hybrid rankings using runbook-file Recall@k, MRR and nDCG@k. The vector embedding model and Chroma collection are initialized once per run, not once per prompt. The 17 prompts contain correlated paraphrases; see [docs/REMAINING_VALIDATION.md](docs/REMAINING_VALIDATION.md) and [docs/PRODUCTION_CHECKLIST.md](docs/PRODUCTION_CHECKLIST.md) before interpreting results.
- CI runs the deterministic BM25 benchmark and builds the Docker image. A successful image build is not a live cloud deployment.
- The LoRA experiment requires an independently labelled dataset. The synthetic seed fixtures are not presented as a valid training benchmark.
- Retrieval figures in [docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md](docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md) were measured on the local ignored Chroma index and the correlated development prompt set; they do not establish production accuracy.
