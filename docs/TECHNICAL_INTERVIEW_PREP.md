# Technical interview preparation

## Architecture

FastAPI authenticates and bounds requests, then invokes a LangGraph state machine. Retrieval runs in parallel across logs, issues, and runbooks; verification checks corroboration and citation provenance before reporting. MCP tools isolate source-specific access. On Vercel, the same implementations are dispatched in-process because stdio subprocesses are not serverless-safe.

## LangGraph and reliability

The graph has explicit state, bounded retries, timeout handling, and an abstention path for insufficient or conflicting evidence. Checkpoint persistence is useful locally, but Vercel execution is stateless unless an explicitly configured external database is supplied.

## Retrieval and evaluation

BM25, Chroma vector retrieval, and optional RRF are benchmarked on the same fixtures. The current 17-prompt set contains correlated paraphrases, so the 30-case inventory is a planning/annotation workflow rather than fabricated ground truth. Reported metrics include Recall@1/3/5, MRR, nDCG, latency, failures, citation precision/recall, and root-cause accuracy only when labels exist.

## MCP and security

Tool results are untrusted evidence and are passed with provenance. Prompt-injection strings are treated as data, not instructions. API keys are environment variables, request bodies are size-limited, and logs redact common credential patterns. The single API key is capability authentication, not multi-tenant authorization; distributed rate limiting still requires external infrastructure.

## Deployment discussion

The API-only container intentionally excludes optional Chroma and sentence-transformers dependencies. Vercel health/docs should be verified on the public deployment after each release. The current public deployment still reports `FUNCTION_INVOCATION_FAILED`; platform runtime logs or project environment configuration are required to identify the remaining exception. No paid service or live-provider success is claimed.

## Honest trade-offs

Direct vector retrieval currently beats RRF on the small local benchmark, so RRF remains opt-in. Mock mode makes demonstrations reproducible, while live evaluation is a separate script and is blocked until a valid provider credential is configured securely.
