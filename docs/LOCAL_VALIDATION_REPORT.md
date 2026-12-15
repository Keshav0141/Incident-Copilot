# Local Validation Report - 2026-12-14

> **Historical record (2026-12-14).** This describes the project at that date, including the since-retired OpenCode Zen provider. For current status see [production readiness](final-validation/PRODUCTION_READINESS.md), the [evaluation report](EVALUATION_REPORT.md) and the [test report](final-validation/TEST_REPORT.md).

Validation ran on fetched `master` baseline `94a0d76` from branch `complete-validation`. The repository contains synthetic incident fixtures; no independent real-incident dataset is available.

## Changes made during validation

- Fixed benchmark aggregation, which previously read nested per-backend results from the wrong level and reported zero queries.
- Fixed MCP startup to launch package modules from the project root, restoring runbook retrieval imports.
- Fixed graph checkpoint forwarding and bound the local Compose service to localhost.
- Expanded retrieval reporting with multiple cutoffs, per-query latency/failures, vector initialization timing, and per-case ranks.
- Added a 16 KB API request-body limit and content-free retrieval/provider metrics logs.
- Added deterministic synthetic end-to-end demos for successful, insufficient, and conflicting evidence.

## Executed checks

- Windows unit suite: **53 passed, 0 failed** (`.venv\\Scripts\\python.exe -m unittest discover -s tests -v`).
- Docker unit suite in the latest image: **53 passed, 0 failed** (`docker run --rm incident-copilot:local python -B -m unittest discover -s tests -v`).
- Project-source compile passed: `.venv\\Scripts\\python.exe -m compileall -q api.py graph mcp_servers retrieval tests benchmarks ml examples`.
- `python -m compileall -q .` failed inside the local `.venv`: a third-party Torch `py312_intrinsics.py` fixture uses Python 3.12 syntax, but this environment is Python 3.11. Project-only compile passed; CI runs in a clean checkout.
- `pip check`: no broken requirements. A temporary `uvx`-run `pip-audit` found 9 advisory entries in the optional full retrieval dependency set; a separate audit of `requirements-api.txt` found no known vulnerabilities. See the security report for scope and package IDs.
- Docker image build, `docker compose config --quiet`, and Compose startup passed. The service is healthy at `127.0.0.1:8000`.
- Three end-to-end scripted graph demonstrations completed: success was verified with citations; insufficient and conflicting evidence both ended unverified after the two-retry budget with an abstention report.
- Five live Zen evaluation cases were attempted. Every provider request returned HTTP 401 `api_key_expired`; no live model output was produced. The error did not include or expose the credential value.
- The local app-only API key is stored in ignored `.env`, was not printed, and is not tracked by Git.
- Authenticated mock investigations returned HTTP 200 with 31 cited sources. Two simultaneous authenticated requests with separate session IDs both returned HTTP 200. After a Compose restart, health recovered, the SQLite file remained present at 348,160 bytes, and an authenticated follow-up returned HTTP 200.

## Retrieval benchmark

The benchmark used the local persisted Chroma `runbooks` collection, sentence-transformer embeddings, 17 existing queries, and expected runbook-file labels. These prompts include correlated paraphrases; treat results as development measurements, not 17 independent incidents or production accuracy.

| Method | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@3 | nDCG@5 | Mean query ms | Failure rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 82.35% | 88.24% | 88.24% | 0.8431 | 0.8529 | 0.8529 | 2.506 | 0% |
| Vector | 70.59% | 94.12% | 94.12% | 0.8235 | 0.8543 | 0.8543 | 334.477 | 0% |
| BM25 + vector RRF | 64.71% | 88.24% | 94.12% | 0.7696 | 0.7878 | 0.8131 | 337.207 | 0% |

RRF did not improve Recall@3 or reciprocal-rank quality over BM25, although its Recall@5 matched vector retrieval. BM25 ranked the expected runbook higher for queries 2, 5, and 16; vector retrieval ranked it higher for queries 15 and 17. The full case file is `artifacts/retrieval-results-complete.json` (ignored local artifact).

Cold vector initialization took **166.636 s** in this run. The first vector query took **3.386 s**; steady-state vector queries averaged **143.786 ms**. The persisted Chroma index and embedding cache are local ignored data and are not included in the Git push.

Missing-index and corrupt-persistence fallbacks were run: both produced BM25 results for all 17 queries. The corrupt index failed Chroma initialization with `InternalError`, which was recorded, while BM25 continued.

## Still requiring external data or credentials

- Replace the expired Zen key in `.env` to perform a real-provider evaluation; no successful inference was recorded.
- No Render CLI/account authentication was found or used. Cloud deployment was not attempted and no paid service was created.
- Production retrieval and root-cause evaluation need an independently sourced, de-identified, human-labelled incident set with incident-family splits and human review.
- Tenant identity, distributed rate limiting, TLS, secret rotation, and production backup/restore require deployment infrastructure and operator configuration.
