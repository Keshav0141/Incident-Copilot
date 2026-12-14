# Remaining work

## Blocked on operator credentials

- **Live provider evaluation:** replace the expired OpenCode Zen key in the provider console and update the local/deployment secret. Five synthetic calls were attempted and returned 401 `api_key_expired`; no real-model inference or quality score exists. Do not try the other configured provider key without confirming its quota/billing terms.
- **Cloud deployment:** connect an authorized Render (or other host) account, provide provider and API secrets, and approve any paid plan before creating the service. No cloud endpoint exists yet.
- **Dependency remediation:** `pip-audit` found affected optional `chromadb 1.5.9` and `orjson 3.13.0` versions in `requirements-retrieval.txt`; the default/API-only requirements had no known findings. Chroma's affected server endpoints are not used by this app's embedded `PersistentClient`, but do not run/expose the Chroma server. No fixed versions were reported by the audit; re-scan and update/replace these optional dependencies when fixed releases are available.

## Blocked on real labelled data

- Collect permissioned, de-identified incidents, relevant logs/issues/runbooks, and root-cause evidence. Label source relevance, entailment, conflicting evidence, root cause, and whether abstention is expected using `docs/INCIDENT_ANNOTATION_SCHEMA.md`.
- Split by incident family/time and reserve a frozen test set. The bundled 17 prompts are correlated synthetic development fixtures; they cannot establish generalization.
- Human-grade report claim support, citation entailment, root-cause correctness, and remediation safety. The keyword proxy is not semantic accuracy.
- Train/evaluate LoRA only after an adequate human-labelled dataset and suitable compute are available. No adapter has been trained.

## Production hardening

- Add identity-aware authorization and server-side tenant/thread binding.
- Enforce distributed per-user/IP rate limits, TLS, and actual streamed-body size limits at the gateway.
- Move secrets to a secret manager; rotate provider/API keys; add audit retention, alerts, provider quota monitoring, and backup/restore validation.
- Run sustained load, latency percentile, memory, and multi-worker tests after deployment architecture is selected.
- Revisit RRF weights/ranking only against independently reviewed relevance labels; on the current local set it did not improve MRR or Recall@3 over BM25.
