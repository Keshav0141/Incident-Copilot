# Context, PEFT, and deployment readiness

## Thread-scoped context and memory

The API accepts an optional `session_id`. When supplied, LangGraph's SQLite
checkpointer persists graph state under that thread ID. Reusing the same ID
continues the same thread; omitting it preserves stateless request behaviour.
The API returns the session ID so a client can continue the thread.

- `INCIDENT_MEMORY_DB` selects the SQLite database path.
- In containers, mount persistent storage at the configured path or checkpoints
  will be lost when the container is replaced.
- Session IDs are validated and never interpreted as filesystem paths.
- This prototype uses one shared API key. It is not multi-tenant: do not expose
  session IDs across users. A production multi-user service must bind thread IDs
  to authenticated tenant/user identity and enforce authorization.
- Checkpoints can contain incident text and retrieved evidence. Protect the
  database as sensitive operational data, define retention/deletion, and encrypt
  storage/backups where required.

This is thread-scoped state persistence, not a vector memory store or a claim
that the model has learned durable facts.

## LoRA / PEFT experiment

An optional sequence-classification adapter experiment is provided in
`ml/finetune_lora.py`. It uses PEFT LoRA and expects separate human-labelled
JSONL training and validation files. Install optional dependencies with
`pip install -r requirements-peft.txt`.

Do not train on the tiny seed issue set and report it as a meaningful benchmark.
Build a larger, deduplicated, independently labelled dataset, split by
incident/root-cause family to avoid paraphrase leakage, and compare the adapter
against the untuned base model on a held-out test set before claiming an
improvement. The adapter is an offline experiment and is not loaded by the
online incident-reporting graph. No fine-tuning result is claimed yet.

## Container and cloud deployment

The Dockerfile builds a lightweight API image from `requirements-api.txt` and exposes a health check. Because the persisted Chroma index is excluded from the image, the cloud container uses the documented BM25 fallback unless vector dependencies and a separately managed Chroma index are provisioned. `render.yaml`
provides a Render Blueprint with a persistent disk for SQLite checkpoints and
environment variables for secrets/provider configuration.

Deployment still requires a hosting account, provider credentials, and a
successful live smoke test. The blueprint is deployment configuration, not
evidence that a public service is already running. The current shared API key
is a prototype access gate, not enterprise SSO, tenant isolation, or a secrets
management platform.

Before production: configure TLS/custom domain, secret rotation, tenant-bound
authorization, rate limiting, audit policy, database backup/retention, provider
quotas, and monitoring.
