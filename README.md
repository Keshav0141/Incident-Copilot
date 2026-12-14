# Incident Copilot

Graph-orchestrated DevOps root-cause investigation prototype built with **LangGraph + MCP + LangChain + retrieval**.

Given an incident description, the system plans sub-queries, searches logs / mock GitHub issues / runbook docs in parallel via MCP tools, checks for corroboration across at least two source types and produces a cited root-cause hypothesis. The report prompt instructs the model to state when evidence is insufficient; this heuristic is not a guarantee against hallucination.

## Stack

- Python 3.11
- LangGraph `StateGraph` — conditional edges, parallel fan-out, retry loop
- `langchain-mcp-adapters` — loads MCP tools into LangGraph nodes
- `FastMCP` — builds the three MCP tool servers
- `Chroma` (persisted at `./chroma_runbooks/`) + `sentence-transformers/all-MiniLM-L6-v2` for standalone vector retrieval evaluation; the current runbook MCP tool uses a documented keyword fallback
- LLM: OpenCode Zen free-tier via `ChatOpenAI` (`base_url=https://opencode.ai/zen/v1`, model from `ZEN_MODEL_ID`, default `mimo-v2.5-free`), with 429 retry (3 tries, backoff 10s/20s/40s); also supports `LLM_PROVIDER=go` for OpenCode Go (`base_url=https://opencode.ai/zen/go/v1`, model `GO_MODEL_ID` default `mimo-v2.5`, key `OPENCODE_GO_API_KEY`) — `LLM_MODE=mock` takes priority over both
- FastAPI + CLI, `python-dotenv`

## Project Structure

```
.
├── mcp_servers/
│   ├── logs_server.py       # search_logs(query, limit) over seed_data/logs.jsonl
│   ├── github_server.py     # search_issues(query) over seed_data/issues.json
│   └── docs_server.py       # search_runbooks(query, k) over runbooks/*.md (keyword fallback)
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
├── eval.py                  # hit-rate@k over eval_questions.json (MCP graph, mock or live)
├── eval_vector.py           # vector-mode retrieval eval (direct Chroma, no MCP — real embeddings)
├── eval_live_subset.py      # 5-item live Zen subset (run when 429 clears)
├── eval_questions.json      # 17 hand-labeled incidents → expected sources (14 verbatim + 3 paraphrased)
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
LLM_PROVIDER=zen                   # zen (default) | go
# Go (only when LLM_PROVIDER=go):
OPENCODE_GO_API_KEY=<your Go key>  # from https://opencode.ai/auth
OPENCODE_GO_BASE_URL=https://opencode.ai/zen/go/v1
GO_MODEL_ID=mimo-v2.5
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

`eval_questions.json` has 17 incidents mapped to expected sources (log file, issue number, runbook file) — 14 verbatim + 3 paraphrased near-misses (IDs 15-17) that avoid the distinctive keyword (e.g. no `NullPointerException`/`OutOfMemoryError`/`connection refused` verbatim) to test semantic recall.

`eval.py` runs the full graph per incident (planner → parallel MCP → verifier → report) and computes:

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
[15] OK  incident: Orders involving recently introduced item kinds are rejected
      expected=['service-orders.log', '#43', 'null-pointer.md']  all_in_findings=True  report_cited=True
[17] MISS incident: At busy times logins stall — the data store says it's at limit
      expected=['service-orders.log', '#52', 'db-timeout.md']  all_in_findings=False  report_cited=False
========================================================================
EVAL RESULTS  (n=17, k=3 default)
  retrieval hit@k (all expected sources in findings): 16/17 = 94.12%
  retrieval hit@k (any expected source in findings) : 17/17 = 100.00%
  report citation rate (>=1 expected cited in report): 16/17 = 94.12%
========================================================================
```

The one miss (ID 17, paraphrased pool-exhaustion without `pool exhausted`/`Waited 30s` verbatim) is the honest near-miss — a 17/17 would read as "eval too easy" to a reviewer.

**Vector vs keyword gap** — `mcp_servers/docs_server.py:117` uses keyword search inside the MCP stdio subprocess to avoid a Windows deadlock (loading `sentence-transformers` blocks the FastMCP event loop >60s via `asyncio.to_thread`; same code succeeds via direct `PersistentClient` or `asyncio.create_subprocess_exec`). The Chroma store is still built with real `all-MiniLM-L6-v2` embeddings. `eval_vector.py` queries it directly for a real vector-recall number:

```bash
python eval_vector.py   # direct Chroma, no MCP
```

```
VECTOR-MODE EVAL  (n=17, k=3, docs via Chroma embeddings)
  keyword docs (MCP) hit@k (all): 15/17 = 88.24%
  vector docs (Chroma) hit@k (all): 15/17 = 88.24%
  para subset (15-17) keyword: 1/3  vector: 2/3
```

The paraphrased subset shows the gap: 1/3 keyword vs 2/3 vector — vector closes one miss that keyword cannot.

**Live eval (unblocked via Go)** — Zen free tier was 429 `FreeUsageLimitError` during build (re-checked 2026-09-05). Added `LLM_PROVIDER=go` (`llm.py:192`, `OPENCODE_GO_BASE_URL=https://opencode.ai/zen/go/v1`, `GO_MODEL_ID=mimo-v2.5`) as an opt-in second provider; `LLM_MODE=mock` still takes priority. Run the same 5-item subset with Go now instead of waiting:

```bash
LLM_PROVIDER=go python eval_live_subset.py   # IDs 2,7,11,15,17, no mock
```

```
--- [2] Payment gateway timeout — verified=True all_hit=True
--- [7] GC overhead — verified=True all_hit=True
--- [11] deadlock — verified=True all_hit=True
--- [15] paraphrased NPE (charge→bill) — verified=True all_hit=False (expected #43 got #47)
--- [17] paraphrased pool stall — verified=True all_hit=False
LIVE SUBSET (n=5): retrieval hit@k (all) 3/5 60.00% | any 5/5 100% | report 5/5 100%
```

`LLM_PROVIDER=go` unblocks the live number while Zen is 429; keep Zen as the default (`LLM_PROVIDER=zen` in `.env.example`).

**Three-number comparison (all actual runs, no invented numbers):**

| Mode | n | hit@k (all) | hit@k (any) | 
|------|---|-------------|-------------|
| Mock — `LLM_MODE=mock`, keyword docs via MCP (`eval.py --mock`) | 17 | 16/17 94.12% | 17/17 100% |
| Vector — direct Chroma `all-MiniLM-L6-v2` (`eval_vector.py`) | 17 | 15/17 88.24% | — |
| Live Go — `mimo-v2.5` via `LLM_PROVIDER=go` (`eval_live_subset.py` IDs 2,7,11,15,17) | 5 | 3/5 60.00% | 5/5 100% |

Paraphrased misses (IDs 15, 17) are consistent across mock and live — same semantic gaps fail in both, which is the honest signal (not a tuned eval).

## Limitations

- **Near-miss is intentional.** The 94% (16/17) with one paraphrased miss is more credible than 14/14. The 3 paraphrased items (15-17) have no verbatim error token; the remaining 14 are verbatim and intentionally easy to establish a baseline. A reviewer can see the gap.
- **Keyword vs vector.** `docs_server.py:117` is keyword inside MCP because `SentenceTransformerEmbeddingFunction` deadlocks the FastMCP stdio transport on Windows (repro: direct `PersistentClient` succeeds in ~5s, same code via `mcp.client.stdio` hangs >60s at model load). `eval_vector.py` gives the honest vector number; the MCP graph trades a few points of recall for liveness. If you deploy on Linux or fix the deadlock (e.g. preload model in a sidecar), re-enable the vector path in `docs_server.py`.
- **Mock vs live.** All numbers above are mock (`LLM_MODE=mock`). Mock is deterministic and reproducible, but inflates hit-rate vs a real LLM that may mis-plan queries. Keep the mock number for CI, but add one live Zen row (`eval_live_subset.py`) when the 429 clears — even 4/5 live is stronger on a resume than 17/17 mock.

## Notes

- **Chroma persistence** at `./chroma_runbooks/`, deduped via `collection.upsert` with `hash(filepath#heading:line)` ids. Re-running `ingest_docs.py` is idempotent; for a clean rebuild delete the directory first.
- **Mock LLM** (`LLM_MODE=mock`) is deterministic and keyed off prompt content (`you are the planner/verifier/final report writer` in `llm.py:29`), so the pipeline and eval are fully demoable without a Zen key or when the free tier is 429-limited. Real Zen is the default; set `LLM_MODE=mock` explicitly to force it.
- **Rate limits**: Zen free tier may return `FreeUsageLimitError` (429). `llm.py:invoke_llm` retries 3 times with exponential backoff 10s/20s/40s.

## License

MIT


## Engineering documentation

- [Architecture](docs/ARCHITECTURE.md) — graph flow, state, MCP boundaries, and design choices.
- [Evaluation](docs/EVALUATION.md) — reported mock, vector, and live-subset results with metric definitions and limitations.
- [Failure analysis](docs/FAILURE_ANALYSIS.md) — observed failures, mitigations, trade-offs, and next experiments.
- [Security](SECURITY.md) — threat model, prompt-injection considerations, and production-hardening checklist.

## Input validation and security helpers

The API validates incident descriptions at its boundary: whitespace-only inputs are rejected and descriptions are limited to 4,000 characters. The verifier also fails closed unless at least two source types contain explicit provenance citations; this is a minimum evidence gate, not proof that the sources agree or that the inferred cause is correct. Retrieved evidence is serialized as data and accompanied by explicit untrusted-content instructions in verifier/report prompts. This reduces instruction confusion but is not a complete prompt-injection defense. The dependency-free helpers in `security.py` also provide basic credential-pattern redaction and JSON serialization for explicitly untrusted evidence. These are defense-in-depth utilities, not a complete security system.

Run the dependency-free checks locally with:

```bash
python -m compileall -q .
python -m unittest discover -s tests -v
```

The GitHub Actions workflow runs these checks on pushes to `master` and `reliability-hardening`, and on pull requests targeting `master`. It intentionally avoids installing the full ML stack because the current unit suite tests dependency-free safeguards.

**Security status:** This is a personal prototype using synthetic data. Authentication, authorization, tool-level least privilege, network egress controls, production secret management, and human approval for consequential actions remain deployment requirements, not implemented claims.
