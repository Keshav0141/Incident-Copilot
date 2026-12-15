# Production readiness

Date: 2026-12-15. Branch `codex/production-hardening`, PR [#18](https://github.com/Keshav0141/Incident-Copilot/pull/18) (open, draft, not merged).

## Summary

**Ready for a technical demonstration and an independent code review. Not ready for multi-user production use.**

The service behaves correctly and fails closed on the paths it was tested on. The blockers to production are identity and rate limiting, evaluation on real incident data, and a provider tier that supports more than about one investigation per minute.

## Deployment status

| Environment | Code | What was verified | Result |
|---|---|---|---|
| Production `incident-copilot-kappa.vercel.app` | Pre-PR (`master`) | `/health`, `/docs`, `/investigate` without a key and with a wrong key | 200, 200, 401, 401 (2026-12-15) |
| Production | — | Live authenticated investigation | **Not run.** Production does not yet contain this PR's code; validate after merge |
| Preview `incident-copilot-git-codex-production-hardening-aryanp007.vercel.app` | PR head | Vercel build status | Build succeeded for each pushed commit |
| Preview | PR head | `/health`, auth, live investigation | **Blocked.** Vercel Authentication (deployment protection) returns 401 before the app is reached; no bypass token was available |
| Local, `VERCEL=1` path | PR head | Live scenario evaluation | See the [evaluation report](../EVALUATION_REPORT.md) |
| CI (GitHub Actions `quality`) | Each pushed commit | Compile, tests, BM25 benchmark, Docker build | Passed |

Deployment readiness (the build succeeds and the endpoints respond) is not the same as functional validation (an authenticated live investigation returns a correct report). Production has the first but not the second for this PR's code.

## Readiness by area

| Area | State | Evidence or gap |
|---|---|---|
| Functional workflow | Implemented and validated on synthetic data | 94 tests; live scenarios A–D |
| LLM integration | Implemented and validated live | Groq `openai/gpt-oss-20b`; fail-closed configuration; 502 with `error_class` on provider errors; output budget and truncation check |
| Verification integrity | Implemented and validated | Code-checked citations for verifier and report; retry count truthful; truncated or fabricated reports cannot be `verified` |
| Retrieval reliability | Implemented and validated | Bounded vector search with observable BM25 fallback; per-source failure isolation |
| Answer quality | Partially validated | Synthetic, small samples, prompts tuned on the same scenarios; conflicts under-reported; keyword recall gaps |
| Performance | Measured | Warm median 5.1 s, cold ~19 s, about 7,400 tokens per investigation |
| Throughput | **Limited by provider tier** | About 1 investigation per minute on Groq's free tier; 1 of 2 simultaneous requests rate-limited |
| Authentication | Prototype level | One shared key; no per-user identity or tenant binding of sessions |
| Abuse protection | **Missing** | No application rate limiting; body limit relies on `Content-Length` |
| Prompt injection | Defence in depth, not a guarantee | Role separation, a pattern filter and citation checks; validated against one live poisoned scenario |
| Observability | Implemented | Structured logs with node, LLM, retrieval and fallback timings and token counts; no incident content logged |
| Secrets | Clean | No secrets tracked; `.env` ignored; stdio tools get no credentials |
| Dependencies | Clean on the deployed path | Optional vector stack has unpatched `chromadb`/`orjson` advisories (not deployed) |
| Persistence | Stateless on Vercel | SQLite checkpoints only where a disk is mounted |

## Required before production use

1. Put the API behind an identity-aware gateway with per-principal rate limits and streamed-body limits.
2. Move to a Groq tier sized for the expected load (about 7,400 tokens per investigation), or reduce tokens, for example with `reasoning_effort=low`, which Groq supports for gpt-oss but was not evaluated here.
3. Evaluate on a held-out, independently labelled set of real or realistic incidents, including conflicting-evidence cases, and review claims, not just citations.
4. Validate the merged code on Production with an authenticated live investigation.
5. Decide whether vector retrieval is needed in the deployed path. If so, provision it with patched dependencies and measure cold starts.

## Owner actions

- Provide a Vercel Protection Bypass for Automation token, or temporarily allow access to Preview, so the Preview can be validated end to end. Store the token as an environment variable; do not paste it into chat.
- Review and merge PR #18 when satisfied, then run a Production validation.
- Revoke the retired OpenCode Zen and Go keys still present in the local `.env`, if they are valid.
