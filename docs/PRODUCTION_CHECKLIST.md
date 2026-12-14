# Production completion checklist

This checklist distinguishes repository work from evidence that requires real operational data, external services, or an accountable operator. A green CI run does not complete the latter.

## Can be validated from this repository

- [x] API shared-key gate, request validation, outer investigation timeout.
- [x] Structured request logging that excludes incident payloads and retrieved evidence.
- [x] Evidence citation/provenance gate and fail-closed report path.
- [x] Deterministic graph, API, security, and SQLite checkpoint regression tests.
- [x] Docker image build in CI.
- [x] Local Docker Compose configuration with persistent SQLite volume and health check.
- [x] BM25, vector, and RRF measured on the available local Chroma set; independent production retrieval validation remains external. Vector dependencies are isolated in `requirements-retrieval.txt`.
- [x] LoRA data schema and incident-family split validation.

## Requires real data or external access

- [ ] **Independent incident benchmark:** collect a permissioned, de-identified corpus of real incidents, logs, issue records, and runbooks. Have qualified reviewers label root cause and relevant evidence. Split by incident family and time to prevent paraphrase and temporal leakage. Keep a final untouched test set.
- [ ] **Retrieval comparison:** ingest the same runbook corpus into Chroma, run BM25/vector/RRF on the independent test set, and report Recall@k, MRR, nDCG@k, latency, and failure cases. The repository's 17 prompts are correlated development fixtures, not a production benchmark.
- [ ] **LoRA experiment:** train only after the labelled corpus exists. Compare the base model and adapter on the same held-out incident-family test set; report macro-F1, per-class precision/recall, calibration where relevant, model revision, compute, and seeds. The adapter is not connected to online inference.
- [ ] **Cloud deployment:** deploy the Docker image through a hosting account, configure provider secrets and a persistent disk, then perform authenticated live smoke tests. No public endpoint is claimed by this repository.
- [ ] **Identity and tenant isolation:** replace the shared API key with an identity-aware gateway or OAuth/OIDC integration. Bind each checkpoint thread to an authenticated tenant/user server-side. Never trust a caller-supplied session ID as authorization.
- [ ] **Rate limiting:** configure a distributed rate limit at the API gateway/reverse proxy (per authenticated principal and IP), with explicit 429 behavior. In-process limits are insufficient across multiple workers or replicas.
- [ ] **Operations:** configure TLS, secret rotation, provider quotas, alerting, audit/retention policy, SQLite backup/restore or a production database, and incident response ownership.

## Local container run

1. Copy `.env.example` to `.env`.
2. Set a real provider key and a long random `INCIDENT_COPILOT_API_KEY`.
3. Start with `docker compose up --build -d`.
4. Check `curl http://localhost:8000/health`.
5. Send an authenticated request with `X-API-Key`; never expose the API directly to the public internet without TLS and an access-control layer.
6. Stop with `docker compose down`. The named volume retains SQLite checkpoints; `docker compose down -v` deletes that data.

The local Compose file is a reproducible developer deployment, not a substitute for cloud deployment, distributed rate limiting, or tenant authorization.
