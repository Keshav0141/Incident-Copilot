# Incident Copilot

Multi-agent DevOps root-cause investigation tool built with **LangGraph + MCP + LangChain + RAG**.

Given an incident description, the system plans sub-queries, searches logs / mock GitHub issues / runbook docs in parallel via MCP tools, verifies corroboration across ≥2 independent sources, and produces a cited root-cause report. If evidence is insufficient it says so rather than hallucinating.

## Stack

- Python 3.11
- LangGraph `StateGraph` — conditional edges, parallel fan-out, retry loop
- `langchain-mcp-adapters` — loads MCP tools into LangGraph nodes
- `FastMCP` — builds the three MCP tool servers
- `Chroma` (persisted at `./chroma_runbooks/`) + `sentence-transformers/all-MiniLM-L6-v2` for docs RAG
- LLM: OpenCode Zen free-tier via `ChatOpenAI` (`base_url=https://opencode.ai/zen/v1`, model from `ZEN_MODEL_ID`, default `mimo-v2.5-free`), with 429 retry (3 tries, backoff 10s/20s/40s)
- FastAPI + CLI, `python-dotenv`

## Project Structure

```
.
├── mcp_servers/
│   ├── logs_server.py       # search_logs(query, limit) over seed_data/logs.jsonl
│   ├── github_server.py     # search_issues(query) over seed_data/issues.json
│   └── docs_server.py       # search_runbooks(query, k) over Chroma / runbooks/*.md
├── graph/
│   ├── state.py             # AgentState TypedDict
│   ├── nodes.py             # planner/logs/github/docs/aggregator/verifier/report
│   └── build_graph.py       # StateGraph wiring
├── seed_data/
│   ├── logs.jsonl           # 50 synthetic log lines (4 services)
│   ├── issues.json          # 15 synthetic GitHub issues
│   └── runbooks/            # 5 markdown runbooks
├── ingest_docs.py           # chunks runbooks per heading → Chroma, upsert dedupe
├── llm.py                   # get_llm() + 429 retry + LLM_MODE=mock fallback
├── cli.py                   # python cli.py "incident description"
├── api.py                   # FastAPI POST /investigate
├── eval.py                  # hit-rate@k over eval_questions.json
├── eval_questions.json      # 14 hand-labeled incidents → expected sources
├── .env.example
├── requirements.txt
└── chroma_runbooks/         # persisted Chroma (gitignored, built by ingest_docs.py)
```

## Architecture

```
                    ┌─────────────┐
     incident ──────▶│   planner   │ (LLM → JSON: logs/github/docs sub-queries)
                    └──────┬──────┘
                           │ fan-out (parallel)
              ┌────────────┼────────────┐
              ▼            ▼            ▼
         ┌────────┐  ┌─────────┐  ┌──────────┐
         │  logs  │  │ github  │  │   docs   │  ← MCP tools via langchain-mcp-adapters
         │  MCP   │  │   MCP   │  │   MCP    │    (stdio subprocess per node)
         └───┬────┘  └────┬────┘  └────┬─────┘
              └────────────┼────────────┘ fan-in
                           ▼
                    ┌────────────┐
                    │ aggregator │ (merges findings, no LLM)
                    └─────┬──────┘
                          ▼
                    ┌────────────┐
                    │  verifier  │ (LLM → verified true/false + reasoning)
                    └─────┬──────┘
                          │ conditional edge
              ┌───────────┴───────────┐
              │ retry<2 & !verified   │───▶ planner (refined plan, retry++)
              └───────────┬───────────┘
                          │ else
                          ▼
                    ┌────────────┐
                    │   report   │ (LLM → markdown with [log:..] [issue:#..] [runbook:..])
                    └─────┬──────┘
                          ▼
                         END
```

State: `AgentState(incident_description, plan, log_findings, issue_findings, doc_findings, verified, verifier_reasoning, final_report, retry_count)`

All LLM calls go through `llm.py:get_llm()` / `invoke_llm()` with Zen `base_url` and model `os.environ["ZEN_MODEL_ID"]`.

## Setup

```bash
python -m venv .venv
.\.venv\Scripts\activate        # Windows
# source .venv/bin/activate    # macOS/Linux
pip install -r requirements.txt
cp .env.example .env            # then edit .env
```

`.env`:

```
OPENCODE_ZEN_API_KEY=<your key>   # from https://opencode.ai/zen
ZEN_MODEL_ID=mimo-v2.5-free
EMBEDDING_PROVIDER=local
# optional: LLM_MODE=mock  (deterministic, no network — useful when free tier is 429-limited)
```

Build the runbook vectorstore:

```bash
python ingest_docs.py
# → Ingested 29 chunk(s) from 5 file(s) into ./chroma_runbooks/
```

## Usage

### CLI

```bash
# live LLM (requires OPENCODE_ZEN_API_KEY)
python cli.py "Payment gateway is timing out, stripe-api POST /v1/charges timed out after 10000ms"

# deterministic mock (no network)
python cli.py "Payment gateway is timing out, stripe-api POST /v1/charges timed out after 10000ms" --mock
# or LLM_MODE=mock python cli.py "incident..."
```

### API

```bash
uvicorn api:app --reload --port 8000
curl -X POST http://localhost:8000/investigate -H "Content-Type: application/json" \
  -d '{"incident": "Redis is down, auth-service connection refused to redis.internal:6379"}'
# → {"report": "## Root Cause...", "sources": ["[log: ...]", "[issue: #45]", "[runbook: ...]"]}
```

`GET /health` → `{"status":"ok"}`.

### MCP servers standalone

```bash
# direct function test
python -c "from mcp_servers.logs_server import search_logs; print(search_logs('timeout', limit=2))"
python -c "from mcp_servers.github_server import search_issues; print(search_issues('NullPointer'))"
python -c "from mcp_servers.docs_server import search_runbooks; print(search_runbooks('memory OOM', k=2))"

# via MCP protocol (langchain-mcp-adapters, as the graph does)
python -c "
import asyncio, sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langchain_mcp_adapters.tools import load_mcp_tools
async def main():
    p = StdioServerParameters(command=sys.executable, args=[str(Path('mcp_servers/logs_server.py'))])
    async with stdio_client(p) as (r,w):
        async with ClientSession(r,w) as s:
            await s.initialize()
            tools = await load_mcp_tools(s)
            print(await tools[0].ainvoke({'query':'timeout','limit':3}))
asyncio.run(main())
"
```

## Example Query + Output

```bash
python cli.py "Auth service OutOfMemoryError with Java heap space during cache warmup after deploy" --mock
```

```
========================================================================
## Root Cause Summary
Root cause appears to be memory pressure / OutOfMemoryError due to undersized heap, unbounded batch, or thread leak.

## Evidence
- Log evidence shows the error signature in production logs [log: service-auth.log:203].
- Past incident [issue: #41] describes the same failure mode and its resolution.
- Runbook guidance [runbook: memory-pressure.md#heap-sizing] documents the recommended fix.

## Suggested Fix
Apply the remediation from the cited runbook and past issue: tune connection pools / add retry with backoff, or add null guards / increase heap as appropriate. Verify with health checks and monitor for recurrence.

## Sources
- [log: service-auth.log:203]
- [issue: #41]
- [runbook: memory-pressure.md#heap-sizing]
========================================================================

Sources:
  - [log: service-auth.log:203]
  - [issue: #41]
  - [runbook: memory-pressure.md#heap-sizing]
  ...

Verified: True  retries: 0
Reasoning: Evidence is corroborated across at least 2 independent sources (logs + issues/runbooks) with matching error signatures.
```

Citations are in `[log: file:line]` `[issue: #N]` `[runbook: file.md#heading]` format.

## Evaluation

`eval_questions.json` has 14 incidents mapped to expected sources (log file, issue number, runbook file). `eval.py` runs the full graph per incident and computes:

- **retrieval hit@k (all)** — all expected sources appear in MCP findings
- **retrieval hit@k (any)** — ≥1 expected source in findings
- **report citation rate** — ≥1 expected source cited in the final report

```bash
python eval.py --mock
```

```
[ 1] OK  incident: Users are unable to log in, auth-service logs show connection refuse
      expected=['service-auth.log', '#44', 'connection-refused.md']  all_in_findings=True  report_cited=True
...
========================================================================
EVAL RESULTS  (n=14, k=3 default)
  retrieval hit@k (all expected sources in findings): 14/14 = 100.00%
  retrieval hit@k (any expected source in findings) : 14/14 = 100.00%
  report citation rate (>=1 expected cited in report): 14/14 = 100.00%
========================================================================
```

Run with the live Zen model (may be rate-limited; retries handle 429s):

```bash
python eval.py
```

## Notes

- **Chroma persistence** at `./chroma_runbooks/`, deduped via `collection.upsert` with `hash(filepath#heading:line)` ids. Re-running `ingest_docs.py` is idempotent; for a clean rebuild delete the directory first.
- **Docs MCP** uses keyword search over the markdown files for speed in the MCP subprocess (avoids loading `sentence-transformers` inside the stdio transport, which deadlocks on Windows). The Chroma store is still built and can be queried directly; the ingest path uses the real `all-MiniLM-L6-v2` embeddings.
- **Mock LLM** (`LLM_MODE=mock`) is deterministic and keyed off prompt content (planner/verifier/report), so the pipeline and eval are fully demoable without a Zen key or when the free tier is 429-limited. Real Zen is the default; set `LLM_MODE=mock` explicitly to force it.
- **Rate limits**: Zen free tier may return `FreeUsageLimitError` (429). `llm.py:invoke_llm` retries 3 times with exponential backoff 10s/20s/40s.

## License

MIT
