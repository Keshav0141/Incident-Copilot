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
- **BLOCKED until the Groq quota resets:** an authenticated live Redis investigation on Production with the PR #20 code (`2fa3565`). The deploy, endpoints, auth, limits and the `trigger` field are already confirmed.
- Conflicting evidence is under-reported: scenario C abstains but labels its result `insufficient`.
- Retrieval recall depends on planner keywords (healthy DB metrics were never retrieved in scenario A). Consider service-scoped or time-window log retrieval.
- Evaluate `reasoning_effort=low` for gpt-oss to cut tokens and latency.

## Production hardening

- Identity-aware gateway, per-principal rate limits, streamed-body limits, TLS.
- Persistent session storage and retention policy if sessions are needed on Vercel.
- Re-audit and patch the optional `chromadb`/`orjson` stack before using vector search in any deployed path.
- The LoRA experiment (`ml/finetune_lora.py`) remains untrained; it needs a labelled dataset.

## Repository housekeeping (recommendations, nothing deleted)

- **Safe to delete (their PRs are merged; most were squash-merged, so their commits are not ancestors of `master`):** `reliability-and-security-improvements` (#1), `reliability-hardening` (#2), `end-to-end-graph-regression` (#3), `evaluation-quality-and-adversarial-tests` (#4), `production-api-hardening` (#5), `hybrid-retrieval-reliability` (#6), `context-memory-peft-cloud-readiness` (#7), `evaluation-memory-lora-validation` (#8), `final-validation-performance-hardening` (#9), `post-validation-remediation` (#11), `portfolio-release-materials` (#12), `vercel-fastapi-entrypoint` (#14), `vercel-runtime-fix` (#15), `fix/vercel-python-dependencies` (#17), `docs/production-validation` (#19); and `codex/production-hardening` once PR #20 is merged.
- **Decide first:** open PRs #13 (`render-free-tier-demo`) and #16 (`codex/portfolio-release`), from 2026-12-14 and not reviewed; closed-unmerged #10 (`complete-validation`, 4 commits not in `master`).
- **Stash on `master`** ("preserve local pre-sync work"): edits to `.env.example`, `README.md`, `api.py`, `graph/nodes.py` and `llm.py` from before the Groq migration. Probably superseded; inspect with `git stash show -p stash@{0}` before dropping.
- **Local `master`** is stale at `703be70`; run `git switch master` and `git pull` after the final merge.
- **Ignored local folders:** `artifacts/` and `.pytest_cache/` are disposable; keep `chroma_runbooks/` only for local vector search.
- **Vercel Protection Bypass secret:** revoke it under Deployment Protection and remove `VERCEL_AUTOMATION_BYPASS_SECRET` from `.env` when Preview testing is finished.
- Optional: enable "Automatically delete head branches" in the GitHub repository settings.
