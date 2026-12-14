# Local Validation Report — 2026-12-14

Validation ran on the fetched `master` baseline `94a0d76` and a local working branch. No provider credentials were used.

## Changes made during validation

- Fixed retrieval benchmark aggregation. Evaluation rows store per-backend metrics under `rankings`, but the summary previously read them from the row root and silently returned zero queries.
- Changed MCP server launches to use `python -m mcp_servers.<server>` with the project root as the working directory. Running `docs_server.py` by file path had prevented it from importing the `retrieval` package; the runbook source had been unavailable during actual investigations.
- Fixed persistent graph memory: `memory.py` supplied a checkpointer to `build_graph()`, but the graph builder did not accept or forward it.
- Bound the Compose port to localhost so the local demo is not exposed to the LAN by default.
- Added regression tests for nested benchmark aggregation and graph checkpointer forwarding.

## Checks

- Unit suite on Windows: **48 passed, 0 failed** (`python -m unittest discover -s tests -v`). The project virtual environment initially lacked the declared `langgraph-checkpoint-sqlite` dependency; installing that dependency enabled the complete suite.
- Unit suite in the built Docker image before the checkpointer-forwarding fix: **47 passed, 0 failed**. Rebuild and rerun after the latest checkpointer change is pending.
- Docker image build: passed for `incident-copilot:local`.
- Compose configuration validation: passed (`docker compose config --quiet`).
- Container health endpoint: returned `{"status":"ok"}`; container reached healthy state.
- Unauthenticated API investigation: returned 503 when the app key was not configured. A random app-only key is now stored in ignored local `.env`; its value was not printed or committed.
- Mock CLI investigation in the container: completed with log, issue, and runbook citations. It uses synthetic fixtures and a scripted mock model; it is a deterministic demo, not a real incident diagnosis.

## Measured retrieval and mock graph evaluation

The corpus has 17 prompts with correlated paraphrases. These are development measurements, not statistically independent production cases.

The full graph evaluation ran in the container with `LLM_MODE=mock`. The API dependency image does not include Chroma or the embedding model, so runbook search used BM25 fallback and vector/hybrid metrics were unavailable.

- Strict retrieval success: **15/17 (88.24%)**.
- Any-source retrieval success: **17/17 (100.00%)**.
- Mean citation precision: **80.39%**.
- Mean citation recall: **80.39%**.
- Root-cause keyword proxy: **11/17 (64.71%)**. This is keyword matching, not semantic or human-graded correctness.

The standalone runbook BM25 benchmark used the same 17 prompts, `k=3`, and no vector index:

- Recall@3: **88.24%**.
- MRR: **0.8431**.
- nDCG@3: **0.8529**.

Detailed per-case BM25 output is in the ignored local artifact `artifacts/retrieval-results-local.json` and is not part of the commit.

## Still requiring operator credentials or separate validation

- Configure a real `INCIDENT_COPILOT_API_KEY` before calling `/investigate` through the API or Compose.
- Run the vector/hybrid benchmark with the Chroma collection and embedding model available.
- Run a real provider evaluation with authorized provider credentials. No provider key was read, printed, or used.
- Cloud deployment remains unconfigured and was not attempted.
- The root-cause keyword proxy and correlated synthetic prompts do not establish production accuracy. Human-labelled, independent incidents and review are still needed.
