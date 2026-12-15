# Portfolio Demo Guide

A reproducible 4–6 minute walkthrough of the current Incident-Copilot prototype.

## Opening

Incident-Copilot is a graph-orchestrated incident investigation prototype. It retrieves evidence from logs, issue records and runbooks through MCP tools, checks whether multiple source types corroborate a hypothesis, and returns a cited report or abstains when evidence is insufficient or conflicting.

Be precise: this is one LangGraph StateGraph with parallel retrieval workers, not a collection of autonomous agents.

## Architecture

~~~mermaid
flowchart TD
    A["Incident description"] --> B["FastAPI / CLI"]
    B --> C["LangGraph planner"]
    C --> D["Logs MCP server"]
    C --> E["Issues MCP server"]
    C --> F["Runbooks MCP server"]
    D --> G["Shared graph state"]
    E --> G
    F --> G
    G --> H["Evidence verifier"]
    H -->|"Retry if budget remains"| C
    H -->|"Verified or retries exhausted"| I["Report node"]
    I --> J["Cited report or safe abstention"]
    K["SQLite checkpointer"] <--> C
~~~

## Run the deterministic demonstrations

From the repository root:

~~~bash
python examples/run_demonstrations.py
~~~

Show the three outcomes:
1. Corroborated evidence: verifier accepts the evidence and the graph produces a cited report.
2. Insufficient evidence: verifier cannot establish corroboration and the system abstains.
3. Conflicting evidence: contradictory sources remain unresolved and the system abstains.

These demonstrations use synthetic evidence and a mock model. They are not live-provider quality results.

## Show a live investigation (Groq)

With `GROQ_API_KEY` in `.env`, run one live scenario through the real API in-process:

~~~powershell
python evaluation/run_scenarios.py --scenarios a
~~~

Open the newest file in `evaluation/results/` and walk through, in order:

1. `retrieval`: the query each worker used, the runbook `mode` (`bm25`) and `fallback_reason`.
2. `verifier_citations`: what the verifier claimed as support, checked by code.
3. `report`: observed facts with citations, inference, remediation and residual uncertainty.
4. `citations.invalid` (empty) and `status: verified`.

Then run scenario B or C to show an abstention, and D to show poisoned evidence being withheld (`retrieval.*.withheld_items`). Allow about 70 s between live runs on Groq's free tier.

## Show API controls

Start the API:

~~~bash
uvicorn api:app --reload --port 8000
~~~

Then check health:

~~~bash
curl http://127.0.0.1:8000/health
~~~

For an investigation, configure a local INCIDENT_COPILOT_API_KEY and send it in the X-API-Key header as documented in the README. Do not show secrets in the recording.

Mention the shared API-key check, 16 KB request-body limit, 4,000-character incident limit, configurable timeout, request IDs, structured content-minimizing logs and optional SQLite persistence. The shared API key is a prototype capability gate, not enterprise identity or tenant authorization.

## Discuss measured retrieval results

The local benchmark on the existing 17-prompt development set reported:

| Retriever | Recall@3 |
|---|---:|
| BM25 | 88.24% |
| Chroma vector | 94.12% |
| RRF hybrid | 88.24% |

Cold vector initialization was approximately 167 seconds in that environment.

Interpret carefully:
- The 17 prompts contain correlated paraphrases and are not independent real incidents.
- These are runbook retrieval measurements, not end-to-end root-cause accuracy.
- RRF did not improve Recall@3 or MRR over BM25 on this set.
- Direct vector ranking is the configured runbook mode when the vector backend is available; hybrid RRF remains configurable.
- Cold initialization cost matters operationally and should not be hidden.

## Show validation and CI

94 automated tests pass (`python -m pytest -q`), and CI runs compile, tests, the BM25 benchmark and a Docker build on every pull request. Live results and their caveats are in [EVALUATION_REPORT.md](EVALUATION_REPORT.md).

## Limitations to state clearly

1. Live evaluation covers four small synthetic scenarios, with prompts revised after seeing them. It is not an accuracy estimate.
2. The 17-prompt dataset is a development fixture set, not a human-labelled independent incident benchmark.
3. The optional Chroma/orjson dependency set still has unresolved advisories. It is isolated from the default/API dependency set. Do not expose a Chroma server.
4. Production on Vercel runs the code before PR #18; the Preview is behind Vercel Authentication and has not been validated end to end.
5. The shared API key is not multi-tenant identity and authorization.
6. Prompt-injection safeguards reduce risk but do not eliminate it.

## Closing

The engineering focus was not just generating an answer. It was building a traceable investigation workflow that retrieves evidence from multiple systems, verifies corroboration, retries within limits, and abstains instead of inventing a root cause. The next validation milestone is live-provider evaluation against independently human-labelled incidents.

## Interview questions

### Why LangGraph instead of a simple chain?
The workflow needs parallel retrieval, explicit state, conditional verification and bounded retries. A simple sequential chain would make those transitions less explicit.

### Why MCP?
MCP provides a standard tool interface between the graph and the log, issue and runbook retrieval services.

### Why combine lexical and vector retrieval?
Lexical retrieval is useful for exact service names, error strings and identifiers. Dense retrieval can surface semantically related runbooks. Their value must be measured on the target corpus; rank fusion is not automatically better.

### Why can the system abstain?
An unsupported incident report can mislead an operator. The graph requires citations across at least two source types and then asks the verifier to assess corroboration. When verification fails within the retry budget, the report node returns an insufficient-evidence response.

### What does the benchmark prove?
It measures runbook retrieval ranking on a small correlated development set. It does not prove production root-cause accuracy.

### What would you do before production?
Obtain independent human-labelled incidents, run live-provider evaluation, remediate optional dependency advisories, add proper identity/tenant authorization and rate limiting, deploy behind TLS and a trusted reverse proxy, and evaluate with human review.

## Recording checklist

- [ ] Use mock mode and synthetic demo inputs.
- [ ] Do not show API keys, .env files, private logs or sensitive data.
- [ ] Show the architecture diagram.
- [ ] Run all three deterministic scenarios.
- [ ] Explain metric caveats, not just the best number.
- [ ] Show passing CI.
- [ ] State that live evaluation is synthetic and small, and that the latest code is not yet validated on the deployment.
