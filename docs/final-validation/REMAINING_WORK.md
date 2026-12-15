# Remaining work

Current as of 2026-12-15. The detailed status is in [production readiness](PRODUCTION_READINESS.md).

## Needs the owner

- Done 2026-12-15: Preview and Production validated end to end, and PR #18 merged.
- Revoke the retired OpenCode Zen and Go keys still listed in the local `.env`, if they are valid.
- Choose a Groq tier for the intended load; the free tier allows about one investigation per minute.

## Evaluation

- Build a held-out, independently labelled incident set (see `docs/INCIDENT_ANNOTATION_SCHEMA.md`), including conflicting-evidence cases, and grade claims, not just citations.
- Repeat each scenario enough times to estimate rates; current samples are 1–5 runs per scenario.
- Measure concurrency beyond two requests on a provider tier that permits it.

## Quality

- PR #20 live closure runs: the Redis regression (E) abstained and scenario A verified with a grounded trigger. **Pending:** re-run B, C and D on the PR #20 code when the Groq quota resets (about 11 requests).
- Production validation of PR #20 after merge (authenticated live request, `trigger` field present).
- Conflicting evidence is under-reported: scenario C abstains but labels its result `insufficient`.
- Retrieval recall depends on planner keywords (healthy DB metrics were never retrieved in scenario A). Consider service-scoped or time-window log retrieval.
- Evaluate `reasoning_effort=low` for gpt-oss to cut tokens and latency.

## Production hardening

- Identity-aware gateway, per-principal rate limits, streamed-body limits, TLS.
- Persistent session storage and retention policy if sessions are needed on Vercel.
- Re-audit and patch the optional `chromadb`/`orjson` stack before using vector search in any deployed path.
- The LoRA experiment (`ml/finetune_lora.py`) remains untrained; it needs a labelled dataset.
