# Post-validation remediation report

> **Historical record (2026-12-14).** This describes the project at that date, including the since-retired OpenCode Zen provider. For current status see [production readiness](PRODUCTION_READINESS.md), the [evaluation report](../EVALUATION_REPORT.md) and the [test report](TEST_REPORT.md).

Date: 2026-12-14 (Asia/Calcutta)  
Branch: `post-validation-remediation` (created from `dd9e1ac`)  
Existing PR #10 was preserved unchanged. This work is intended for a separate draft PR.

## Security and dependency remediation

The audit identified `chromadb 1.5.9` and `orjson 3.13.0` in the optional vector environment. The package index currently exposes no newer versions, and the audit reports no fixed versions for the findings. Chroma and sentence-transformers were moved from `requirements.txt` into [`requirements-retrieval.txt`](../../requirements-retrieval.txt). The default/API dependency set now has no known findings in the repeat audit; the optional audit still reports 9 advisory entries (one Chroma entry is duplicated). The application uses Chroma's embedded `PersistentClient` only and does not run a Chroma server. No Chroma server should be exposed.

The API keeps the existing shared-key gate, input validation, 16 KB body limit, timeouts, untrusted-evidence handling, bounded retries, request-safe metrics, localhost Compose binding, and SQLite persistence. The security report records remaining shared-key, tenant, TLS, rate-limit, and advisory risks.

## Retrieval remediation

The benchmark now reports Recall@1/3/5, MRR, nDCG@3/5, cold initialization time, first/steady-state latency, failures, and per-query expected ranks. Measured local results remain:

| Method | Recall@3 | MRR | Mean query latency |
|---|---:|---:|---:|
| BM25 | 88.24% | 0.8431 | 2.506 ms |
| Vector | 94.12% | 0.8235 | 334.477 ms |
| RRF | 88.24% | 0.7696 | 337.207 ms |

Cold vector initialization was 166.636 seconds. Since RRF underperformed direct vector retrieval at Recall@3 and MRR, the MCP runbook path now defaults to direct vector ranking when available. `RUNBOOK_RETRIEVAL_MODE=hybrid` explicitly enables RRF; missing, corrupt, or timed-out vector retrieval still falls back to BM25. The same 17-case set was used for all reported methods. No new quality number was invented.

## Live provider status

The local `.env` contains provider configuration, but the Zen credential returned HTTP 401 `api_key_expired` for all five live subset requests. No credential value was printed, logged, committed, or copied. Once a valid key is supplied through the local environment, run:

```powershell
$env:LLM_MODE = ""
\.venv\Scripts\python.exe eval_live_subset.py
```

Record each case's status, elapsed time, citation hits, verification result, retry count, and provider usage if exposed. Compare with `python eval.py --mock`; do not treat a 401 or fallback as live success.

## Dataset and annotation plan

[`DATASET_EXPANSION_PLAN.md`](DATASET_EXPANSION_PLAN.md) defines 30 independent synthetic case seeds across 18 incident families, expected causes/evidence/runbooks, citations, ambiguity, and a deliberately conflicting case. These are planning fixtures only. The workflow uses two reviewers, adjudication, family-disjoint train/validation/test splits, and separate retrieval versus root-cause labels. No validation score is claimed from the plan.

## Demonstration

Run the three deterministic scenarios from a fresh clone after installing the default requirements:

```powershell
\.venv\Scripts\python.exe examples\run_demonstrations.py
```

The output contains incident input, synthetic retrieved evidence, verification/retry outcome, citations, and final reports for successful, insufficient, and conflicting evidence. It uses the mock model and contains no real secrets or incident data.

## Commands executed

```powershell
uvx --from pip-audit pip-audit -r requirements.txt
uvx --from pip-audit pip-audit -r requirements-retrieval.txt
uvx --from pip-audit pip-audit -r requirements-api.txt
\.venv\Scripts\python.exe -m pip check
\.venv\Scripts\python.exe -m unittest discover -s tests -v
\.venv\Scripts\python.exe -m compileall -q api.py graph mcp_servers retrieval tests benchmarks ml examples
docker compose config --quiet
docker compose up --build -d
docker run --rm incident-copilot:local python -B -m unittest discover -s tests -v
\.venv\Scripts\python.exe benchmarks\retrieval_benchmark.py --k 3 --output artifacts\retrieval-results-complete.json
\.venv\Scripts\python.exe examples\run_demonstrations.py
\.venv\Scripts\python.exe eval_live_subset.py
```

## Results and blockers

- 55 Windows tests passed after the retrieval-mode regression tests were added.
- 55 Docker tests passed in the rebuilt `incident-copilot:local` image.
- Default/API dependency audit: no known vulnerabilities.
- Optional retrieval audit: 9 advisory entries remain unresolved at current package versions.
- `pip check`: passed.
- Compose build/configuration/health and authenticated mock API behavior: passed on the validated implementation.
- Three deterministic demos reran successfully: corroborated evidence verified; insufficient and conflicting evidence abstained after two retries.
- Live provider: blocked by expired Zen credential; zero successful live inferences.
- Hosting: no paid deployment attempted; explicit authorization and credentials are required.
- Real incidents and human labels are required before reporting production accuracy.

This branch is a local portfolio release candidate with recorded limits; it is not a claim of production readiness.
