# Architecture

## Goal

Incident Copilot investigates a software incident by gathering evidence from three independent source types: application logs, historical GitHub issues, and runbooks. It produces a cited hypothesis and should state when the available evidence is insufficient.

## Execution flow

```mermaid
flowchart TD
    A[Incident description] --> B[Planner]
    B --> C[Logs MCP]
    B --> D[GitHub Issues MCP]
    B --> E[Runbooks MCP]
    C --> F[Aggregator]
    D --> F
    E --> F
    F --> G[Verifier]
    G -->|Not verified and retry budget remains| B
    G -->|Verified or retry budget exhausted| H[Report]
    H --> I[Cited investigation report]
```

## Components

- **API / CLI:** accept an incident description and invoke the compiled graph.
- **Planner:** converts the incident into source-specific search queries.
- **MCP servers:** expose narrowly scoped search tools for logs, issue records, and runbooks.
- **Aggregator:** provides a synchronization point after the parallel retrieval nodes. The current implementation keeps findings in separate state fields rather than merging them into a new data structure.
- **Verifier:** checks whether at least two source types contain compatible evidence. If evidence is insufficient, it can refine the search plan within a bounded retry budget.
- **Report node:** produces a human-readable report with citations and a suggested next step.

## State

The LangGraph state carries the incident description, plan, findings from each source, verification result, verifier reasoning, retry count, and final report. The state is shared across graph nodes; each node returns only the fields it updates.

## Why LangGraph?

A simple sequential chain would make the three retrieval calls one after another and make conditional retry logic less explicit. StateGraph provides explicit state, parallel fan-out/fan-in, conditional routing, and a bounded investigation loop. The current project uses one orchestrated graph with parallel retrieval workers; it should not be described as multiple autonomous agents.

## Retrieval note

The runbook MCP server uses BM25 plus Chroma vector retrieval with reciprocal-rank fusion when the persisted `runbooks` collection and embedding model are available. Missing, corrupt, or slow vector retrieval falls back to BM25. The API-only Docker image intentionally omits Chroma and the embedding model, so it uses the fallback unless those dependencies and the index are provisioned separately. The benchmark measures the standalone retriever over the checked-out seed runbooks; it does not establish independent production performance.

## Reliability boundaries

The verifier first requires explicit citations from at least two source types, then asks the LLM to assess whether their contents corroborate one another. If the minimum citation gate fails, the graph retries within its budget and the report node returns an insufficient-evidence response without asking the LLM to invent a cause. Citations do not prove source independence or factual correctness. A production system would also need calibrated evaluation, authorization, prompt-injection defenses, timeouts, observability, and human approval for consequential actions.
