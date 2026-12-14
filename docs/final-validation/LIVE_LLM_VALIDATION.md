# Live OpenCode Zen validation

The application uses the Zen OpenAI-compatible endpoint
https://opencode.ai/zen/v1 and default model mimo-v2.5-free. Current OpenCode
Zen documentation lists that model and endpoint. Authentication uses the
OPENCODE_ZEN_API_KEY Bearer credential; its value is never logged.

The local `.env` is configured with `LLM_MODE=mock`, so it is not evidence of
live inference. Run the smoke test with a process-only override:

```powershell
$env:LLM_MODE='live'
$env:LLM_PROVIDER='zen'
.\\.venv\\Scripts\\python.exe scripts/zen_smoke_test.py
```

The latest secure smoke test reached the provider and failed with
OpenAIAuthenticationError after approximately 63.8 seconds. No completion was
received, and no live inference or token usage is claimed. The five-case live
evaluation is also blocked until the credential is accepted.

The code fails closed when the Zen key is missing and never falls back to mock
after a live provider failure. Authentication errors are not retried; only
bounded transient failures are eligible for retry. The remaining action is to
verify key status and account access in the official OpenCode dashboard, then
rerun this script without changing source code.
