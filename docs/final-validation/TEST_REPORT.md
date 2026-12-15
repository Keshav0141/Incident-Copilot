# Test report

Date: 2026-12-14 (Asia/Calcutta)

## Commands and results

| Command/check | Result |
|---|---|
| `.venv\Scripts\python.exe -m compileall -q api.py graph mcp_servers retrieval tests benchmarks ml examples` | Passed for project sources. |
| `.venv\Scripts\python.exe -m unittest discover -s tests -v` | **55 passed, 0 failed.** |
| `docker run --rm incident-copilot:local python -B -m unittest discover -s tests -v` | **55 passed, 0 failed.** |
| `.venv\Scripts\python.exe -m pip check` | No broken requirements. |
| `docker compose config --quiet` | Passed. |
| `docker compose up --build -d` | Image built and service started. `docker compose ps` showed healthy at `127.0.0.1:8000`. |
| `python examples/run_demonstrations.py` | Three synthetic graph demonstrations completed. Success: verified with citations. Insufficient and conflicting cases: unverified, two retries, explicit abstention. |
| `python benchmarks/retrieval_benchmark.py --k 3 --output artifacts/retrieval-results-complete.json` | BM25, vector, and RRF completed on 17 prompts; results are summarized in the retrieval report. |
| Retrieval benchmark with a missing Chroma path | Completed with BM25 and recorded missing index. |
| Retrieval benchmark with a corrupt Chroma SQLite file | Completed with BM25; Chroma initialization failed safely and reported `InternalError`. |
| Five-case live provider evaluation | **Not re-run after provider migration; requires a secure Groq key and explicit live mode.** |
| `python -m compileall -q .` | Failed only on a Python 3.12 syntax fixture inside the Python 3.11 `.venv` Torch package. Project-only compile passed. |
| `uvx --from pip-audit pip-audit -r requirements-retrieval.txt` | Found 9 advisory entries across optional `chromadb 1.5.9` and `orjson 3.13.0` (one Chroma advisory is duplicated). See the security report. |
| `uvx --from pip-audit pip-audit -r requirements.txt` | No known vulnerabilities in the default/API dependency set. |
| `uvx --from pip-audit pip-audit -r requirements-api.txt` | No known vulnerabilities found in the API-only Docker dependency set. |

## API and runtime checks

- Public `/health`: HTTP 200.
- Authenticated mock `/investigate`: HTTP 200 with report and citations.
- Two concurrent authenticated requests with separate session IDs: both HTTP 200, each with 31 sources.
- Missing/invalid API key, missing server key, invalid input, malformed JSON, oversized body, and timeout paths are covered by tests (401/503/422/422/413/504 respectively).
- After a Compose restart, the service returned healthy and an authenticated follow-up using an existing session ID returned HTTP 200. The mounted SQLite file remained present at 348,160 bytes.
- After the retrieval-mode change, Compose rebuilt and returned healthy at `127.0.0.1:8000`; the three synthetic demos reran with the expected verification/abstention behavior.
- API logs do not include the request body; a regression test checks a synthetic secret-like string is absent from captured logs.

The `.env` used for local Compose has `LLM_MODE=mock`; this file is ignored by Git. Live Groq validation is separate and requires a secure `GROQ_API_KEY`. `pip-audit` ran through a temporary `uvx` environment; it was not added to project dependencies.
