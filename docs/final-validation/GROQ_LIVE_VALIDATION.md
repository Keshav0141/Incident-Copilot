# Groq live validation

Groq is the only configured live provider. The application uses the official
OpenAI-compatible endpoint `https://api.groq.com/openai/v1`, Bearer
authentication through `GROQ_API_KEY`, and `GROQ_MODEL` (default:
`openai/gpt-oss-20b`). Groq documents this endpoint and model catalog at
https://console.groq.com/docs/openai and https://console.groq.com/docs/models.

The local `.env` is intentionally mock-mode unless explicitly changed in the
process environment. Run the independent smoke test with a secure key:

```powershell
$env:LLM_PROVIDER='groq'
$env:LLM_MODE='live'
.\\.venv\\Scripts\\python.exe scripts/groq_smoke_test.py
```

The smoke test validates the exact sentinel response, records model and
latency, and never prints credentials or response content. Unit tests mock the
client; they do not consume Groq credits.
