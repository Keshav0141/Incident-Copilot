# Groq live validation

Groq is the only live provider. The application uses Groq's OpenAI-compatible endpoint `https://api.groq.com/openai/v1` through `langchain_openai.ChatOpenAI`, with Bearer authentication through `GROQ_API_KEY` and the model from `GROQ_MODEL` (default `openai/gpt-oss-20b`), at temperature 0. References: https://console.groq.com/docs/openai, https://console.groq.com/docs/models.

`LLM_MODE=mock` selects a deterministic mock and must be set explicitly. In live mode, a missing key, an unknown provider or an empty model raises a configuration error (HTTP 503 at the API). Provider failures surface as HTTP 502 with a secret-free `error_class`. No live failure falls back to mock output.

## Model status (checked 2026-12-15)

Groq's models page lists `openai/gpt-oss-20b` as a production model with a 131,072-token context and 65,536 maximum completion tokens, with no deprecation notice. The rate-limits page lists base limits of 10 RPM, 100 RPD, 8K TPM and 200K TPD for this model. Response headers from the account used here matched: `x-ratelimit-limit-tokens: 8000`, `x-ratelimit-limit-requests: 100`.

## Results

| Check | Date | Result |
|---|---|---|
| Standalone smoke test, exact sentinel `GROQ_LIVE_TEST_SUCCESS` | 2026-12-14 | Passed, 35.7 s including process start |
| Standalone smoke test | 2026-12-15 | Passed, 28.9 s including client import and connection set-up |
| Full investigation, local `VERCEL=1`, seed corpus | 2026-12-14 | `verified=true`, 14.3 s |
| Four synthetic scenarios, local `VERCEL=1`, final code | 2026-12-15 | 9 of 10 requests completed; see [evaluation report](../EVALUATION_REPORT.md) |
| Groq call latency inside the graph (warm) | 2026-12-15 | Median 0.9 s planner, 1.5 s verifier, 1.7 s report |
| Tokens per investigation | 2026-12-15 | Median 7,351 (range 6,918–8,170) |

The smoke test's 29–36 s is dominated by Python imports and the first TLS connection. Warm Groq calls inside the graph take 0.7–2.6 s.

gpt-oss writes some citations with full-width brackets (`【log: a.log:1】`). The citation parser accepts them, and reports are normalised to `[log: a.log:1]`.

## Not yet validated

- A live investigation against the deployed Preview or Production URL. The Preview is protected by Vercel Authentication, and no bypass token was available. Production still runs the pre-PR code.
- Behaviour on a paid Groq tier. On the free tier, one investigation uses most of the 8K tokens-per-minute budget.

## Running the smoke test

```powershell
$env:LLM_PROVIDER='groq'
$env:LLM_MODE='live'
.\.venv\Scripts\python.exe scripts/groq_smoke_test.py
```

The script validates the exact sentinel response and prints status, model, latency and a classified error type. It never prints credentials or response content. Unit tests mock the client and do not consume Groq credits.
