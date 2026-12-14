# Vercel runtime debugging

## Before the fix

The public production URL returned:

```text
HTTP/1.1 500 Internal Server Error
X-Vercel-Error: FUNCTION_INVOCATION_FAILED
```

The available local environment had no Vercel CLI credentials or runtime-log connector, so the platform's underlying exception could not be read directly. The merged source showed two serverless hazards on the request path:

1. `api.py` eagerly imported `memory`, which imported the full graph/MCP stack before even `/health` or `/docs` could initialize.
2. API requests always passed a session ID into SQLite checkpointing. Vercel functions do not provide durable writable local storage.
3. Graph retrieval always launched MCP tools over stdio subprocesses, which is not a reliable serverless execution model.

## Fixes

- Lazy-load `memory.run_investigation` and keep session-ID validation local to the API module.
- On Vercel, use stateless graph execution unless `INCIDENT_MEMORY_DB` is explicitly configured. The response still returns a session ID for client compatibility; it is not presented as durable persistence.
- On Vercel, dispatch the existing logs, issue, and runbook implementations in-process. Non-Vercel execution retains the existing stdio MCP path.
- Keep `LLM_MODE=mock` available for safe smoke testing. No provider key is embedded or logged.

## Evidence collected

Local simulated-Vercel TestClient checks passed:

| Request | Result |
|---|---:|
| `GET /health` | 200 JSON |
| `GET /docs` | 200 HTML |
| `POST /investigate` without key | 401 |
| `POST /investigate` with wrong key | 401 |
| Vercel stateless API regression | passed |
| In-process MCP dispatch regression | passed |

The full local suite passed **57 tests**. The PR's Vercel preview deployment completed successfully, but Vercel Authentication protects preview HTTP requests, so unauthenticated curl calls receive Vercel's 401 protection response before reaching the application. PR #15 was merged as `ec4851b`; the public production URL was rechecked afterward and still returned HTTP 500 with `X-Vercel-Error: FUNCTION_INVOCATION_FAILED`. The platform exception is unresolved because runtime logs are not available through the connected local credentials.

## Deployment verification still required

After PR approval/merge, configure `LLM_MODE=mock`, `INCIDENT_COPILOT_API_KEY`, and an appropriate `INVESTIGATION_TIMEOUT_SECONDS` in Vercel, then verify the public production `/health`, `/docs`, missing/wrong-key responses, and an authenticated mock investigation. Configure an external checkpoint database only if durable sessions are required; otherwise report the service as stateless.
