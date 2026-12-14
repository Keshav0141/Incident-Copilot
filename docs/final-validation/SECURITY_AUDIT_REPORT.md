# Security audit report

## Controls observed and tested

- `/investigate` fails closed without a configured server key; compares API keys using constant-time comparison.
- Incident text validation rejects empty and over-4,000-character inputs. The HTTP API now rejects declared request bodies larger than 16 KB.
- Investigation and provider calls have timeouts; provider retry attempts are bounded.
- User incident data and retrieved findings are not written in request-completion logs. New metrics contain source names, timings, counts, and result status only.
- Retrieved evidence is JSON-serialized and explicitly marked untrusted in verifier and report prompts. A deterministic provenance check requires citations from at least two source types before LLM verification.
- Session IDs are validated before becoming LangGraph thread IDs; persistent state is stored in SQLite.
- Docker Compose binds to localhost by default and persists the checkpoint database in a named volume.
- Tests cover missing/wrong/unconfigured credentials, malformed JSON, size limit, timeout, prompt injection in retrieved evidence, conflicting evidence, an unavailable MCP server, and separate checkpoint threads.

## Findings and residual risk

1. **High for shared deployments: shared-key authorization is not user or tenant isolation.** Every holder can call investigations and supply a thread ID. Use an identity-aware gateway and bind sessions server-side before handling multiple tenants.
2. **High if exposed publicly: no distributed rate limit or TLS is configured by this repository.** Keep behind a TLS reverse proxy/API gateway and configure per-principal and per-IP limits.
3. **Medium: current body-size middleware checks `Content-Length`.** A proxy should also enforce an actual streamed-body limit for chunked requests.
4. **Medium: local `.env` is not a production secret store.** The configured Zen API credential has expired. Rotate it in the provider console and deploy secrets through a secret manager; do not paste it into source control or chat.
5. **High for the optional full retrieval environment: known vulnerabilities in Chroma and orjson.** `pip-audit` against `requirements.txt` found 9 advisory entries for `chromadb 1.5.9` and `orjson 3.13.0` (one Chroma entry was duplicated). Chroma advisories include CVE-2026-45829 (pre-auth code injection), CVE-2026-45830 (cross-tenant collection access), CVE-2026-45831 (RBAC scope), and CVE-2026-45833 (code injection with `trust_remote_code`). The four orjson findings include CVE-2026-111182, CVE-2026-111186, CVE-2026-111189, and CVE-2026-120506. The project uses `PersistentClient` locally and does not run or expose Chroma's server API; do not launch/expose a Chroma server with this dependency set. The API-only Docker requirements were audited separately and had no known vulnerabilities. The advisory database reported no fixed package versions for these findings at audit time; re-scan before deployment and replace/upgrade affected optional components when patched releases are available. See the [Chroma advisories](https://osv.dev/list?ecosystem=PyPI&q=chromadb) and [orjson advisories](https://osv.dev/list?ecosystem=PyPI&q=orjson).
6. **Operational: SQLite is suitable for this local prototype, not replicated multi-worker production storage.** Backups, retention, and restore procedures are not configured.
7. **Model risk: prompt serialization and verifier logic do not guarantee prompt-injection resistance or factual correctness.** Human review is required before acting on recommendations.

No raw API key, provider key, incident body, or retrieved evidence was committed. `.env` is ignored. Do not interpret this report as an enterprise security certification.
