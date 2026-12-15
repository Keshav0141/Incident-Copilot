# Test report

Date: 2026-12-15. Code: branch `codex/production-hardening` (PR #18 head). Environment: Windows 11, Python 3.11.9, project `.venv`.

## Commands and results

| Command / check | Result |
|---|---|
| `LLM_MODE=mock python -m pytest -q` | **117 passed, 0 failed, 0 skipped** (plus 11 subtests passed); 1 third-party deprecation warning from Starlette's test client |
| `LLM_MODE=mock python -m unittest discover -s tests` (the CI command) | **Ran 117 tests, OK** |
| `python -m compileall -q . -x '\.venv'` | Passed |
| `python -m pip check` | No broken requirements |
| `python benchmarks/retrieval_benchmark.py --k 3` | Completed on 17 prompts; reproduced on PR #20 with identical metrics. Recall@3: BM25 88.24%, Chroma vector 94.12%, RRF 88.24%. Cold vector initialisation 145–165 s |
| `python examples/run_demonstrations.py` (mock) | 3 demonstrations: corroborated → verified, 0 retries; insufficient → unverified, 1 retry; conflicting → unverified, 1 retry |
| `python scripts/groq_smoke_test.py` (live) | `status=success`, exact sentinel matched: 28.9 s before and 15.2 s after the output-budget change |
| `python evaluation/run_scenarios.py` (live) | PR #20 closure: E (Redis regression) abstained, A verified with a grounded trigger. Earlier: 10 requests on commits `81c5852`/`3a47b57`, 9 completed, 1 rate-limited; see the [evaluation report](../EVALUATION_REPORT.md) |
| `uvx --from pip-audit pip-audit -r requirements.txt` | No known vulnerabilities |
| `uvx --from pip-audit pip-audit -r requirements-api.txt` | No known vulnerabilities |
| `uvx --from pip-audit pip-audit -r requirements-retrieval.txt` | 9 advisory entries for `chromadb 1.5.9` and `orjson 3.13.0`, no fixed versions published (optional dependency set; see the security report) |
| GitHub Actions `quality` | Passed on PR #20's final head `b45444a` and on `master` after the merge (`2fa3565`): compile, unit tests, BM25 benchmark, Docker build |
| Vercel Preview build on `0e0a09c` | Deployment completed. Application checks are blocked by Vercel Authentication (see the production readiness report) |

Unit and graph tests mock the provider and never consume Groq credits.

## Test growth on this branch

62 tests at `5e5b8b8` → 96 at PR #18's merge → 117 on PR #20 (trigger grounding with a coverage rule, conflict handling, log expansion, and corpus-specific vector caching). The new tests are mostly in `tests/test_verification_correctness.py` and cover:

- `retry_count` equals the number of retries that ran, for budgets 0, 1 and 2, and the default budget performs exactly one retry
- a verifier `verified=true` is rejected when its citations are missing or untraceable, come from fewer than two source types, contradict its own status, or use a non-boolean `verified`
- reports with fabricated identifiers, or with no citations, are not verified, both in the graph and again at the API
- the citation parser handles full-width brackets, grouped citations, mixed prefixes and issue annotations
- runbook fallback mode and reason are reported, and fallback is not reported as vector retrieval
- API `status` values: `verified`, `unverified`, `insufficient_evidence`, `conflicting_evidence` and `retrieval_failed`
- provider errors map to 502 with a secret-free `error_class`; unexpected bugs are not masked as provider errors
- the stdio tool subprocess does not receive `GROQ_API_KEY` or `INCIDENT_COPILOT_API_KEY`
- prompt-injection evidence (lines and whole runbook chunks) is withheld before any model call, cannot be cited, and never appears in the system message
- `Retry-After` is honoured within the cap and fails fast beyond it
- a report with `finish_reason=length` is never verified, and the output budget reaches the client
- a chunked body without `Content-Length` is limited to 16 KB (413), and a small chunked body is accepted
- trigger grounding: the Production Redis false positive and a borrowed PgBouncer cause are rejected, real triggers are accepted, triggers cited only from issues or unretrieved lines are rejected (`tests/test_grounding_and_conflicts.py`)
- a listed contradiction forces `conflicting`, filler such as "none" is ignored
- log search follows dependencies (`pool=order-db`) but not sibling services, and the expansion is bounded (`tests/test_log_expansion.py`)

Some existing tests were changed to reflect corrected behaviour rather than to hide failures. The "two-retry" fixtures previously passed while only one retry ran; they now assert three planning passes. `sources` now asserts validated report citations only.

## Historical results

Earlier reports recorded 55 tests (2026-12-14, before the Groq migration) and 61–62 tests (Groq migration and serverless retrieval changes). The 62-test result was reproduced at the start of this work on `5e5b8b8`.
