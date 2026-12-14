# Incident-Copilot demo (4–6 minutes)

This walkthrough is deterministic, local, and uses synthetic evidence. It does not claim live-provider quality.

## Start

```powershell
git clone https://github.com/Keshav0141/Incident-Copilot
cd Incident-Copilot
Copy-Item .env.example .env
# Set LLM_MODE=mock and choose a local INCIDENT_COPILOT_API_KEY in .env
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
```

## Three graph outcomes

```powershell
.\.venv\Scripts\python.exe examples/run_demonstrations.py
```

The generated JSON shows the incident input, retrieved synthetic evidence, citations, verification decision, retry/abstention behavior, and final report for corroborated, insufficient, and conflicting evidence. It writes `examples/demonstration_results.json`.

## API smoke test

```powershell
$env:LLM_MODE='mock'
$env:INCIDENT_COPILOT_API_KEY='local-demo-key'
uvicorn api:app --port 8000
```

In another terminal:

```powershell
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/investigate -H 'X-API-Key: local-demo-key' -H 'Content-Type: application/json' -d '{"incident":"Payment gateway is timing out"}'
```

Show that `/health` is public, while missing or incorrect `X-API-Key` values receive 401. Stop the server after the demo. For measured retrieval results and limitations, see `docs/final-validation/RETRIEVAL_BENCHMARK_REPORT.md` and `POST_VALIDATION_REMEDIATION.md`.
