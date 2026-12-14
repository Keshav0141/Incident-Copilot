# Incident Copilot

Graph-orchestrated DevOps root-cause investigation prototype built with **LangGraph + MCP + LangChain + retrieval**.

Given an incident description, the system plans sub-queries, searches logs / mock GitHub issues / runbook docs in parallel via MCP tools, checks for corroboration across at least two source types and produces a cited root-cause hypothesis. The report prompt instructs the model to state when evidence is insufficient; this heuristic is not a guarantee against hallucination.

## Stack

- Python 3.11
- LangGraph `StateGraph` — conditional edges, parallel fan-out, retry loop
- `langchain-mcp-adapters` — loads MCP tools into LangGraph nodes
- `FastMCP` — builds the three MCP tool servers
- `Chroma` (persisted at `./chroma_runbooks/`) + `sentence-transformers/all-MiniLM-L6-v2` for standalone vector retrieval evaluation; the current runbook MCP tool uses a documented keyword fallback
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
- If the server key is unset, `POST /investigate` fails closed with HTTP 503.
- `INVESTIGATION_TIMEOUT_SECONDS` bounds graph execution (default: 120 seconds); an exceeded deadline returns HTTP 504.
- Responses include an `X-Request-ID` header. Logs are JSON and include request ID, method, path, status, duration, and investigation timing. Raw incident text, credentials, and retrieved evidence are intentionally excluded from request logs.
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

## Security and operational limitations

- API-key authentication is a shared-secret capability gate, not enterprise identity management.
- Request timeouts bound the HTTP request, but cancellation of downstream provider or subprocess work is best-effort; external operations may need their own native timeouts.
- JSON serialization and prompt instructions reduce prompt-injection risk but do not eliminate it.
- Citation presence is not proof of independent sources or factual correctness.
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
