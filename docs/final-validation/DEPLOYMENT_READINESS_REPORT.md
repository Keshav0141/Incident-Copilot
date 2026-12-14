# Deployment readiness report

## Local Docker

- `docker compose config --quiet`: passed.
- `docker compose up --build -d`: built and started the service.
- Health check: healthy at `127.0.0.1:8000`.
- Authenticated synthetic mock requests: successful, including two concurrent requests with separate session IDs.
- Restart: container became healthy again, retained its named volume and SQLite checkpoint file, and served an authenticated follow-up request.
- Compose's `.env` has `LLM_MODE=mock` locally so the expired provider credential cannot break the local demo. `.env` is ignored and not included in Git.
- `pip-audit` found advisories in the optional full retrieval requirements (`chromadb`/`orjson`); the API-only container requirements had no known vulnerabilities. The app does not run a Chroma HTTP server. Do not expose one with the vulnerable package set; re-audit the vector environment before deployment.

## Cloud

No cloud deployment was attempted. The repository includes `render.yaml`, but no Render CLI or authenticated hosting account was present. No paid service was created. The configured Zen provider key is expired, so a cloud instance needs a rotated provider secret as well as an API key.

Before any public deployment, configure TLS, secret management, identity/tenant authorization, distributed rate limits, persistent production storage and backups, monitoring/alerts, provider quotas, and an explicit retention policy. Decide whether the service will be BM25-only or will provision the Chroma index and embedding model. The current shared API key and SQLite volume are for a local single-user prototype.
