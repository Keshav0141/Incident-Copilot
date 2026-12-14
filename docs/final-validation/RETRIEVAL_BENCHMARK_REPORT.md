# Retrieval benchmark report

Run on 2026-12-14 using the local persisted Chroma `runbooks` collection, the checked-out runbook corpus, and 17 existing query/expected-runbook pairs. Each query has one expected runbook filename as the relevance label. The prompt set includes correlated paraphrases and is not an independent production dataset.

| Method | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@3 | nDCG@5 | Mean query latency | Failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 82.35% | 88.24% | 88.24% | 0.8431 | 0.8529 | 0.8529 | 2.506 ms | 0/17 |
| Chroma vector | 70.59% | 94.12% | 94.12% | 0.8235 | 0.8543 | 0.8543 | 334.477 ms | 0/17 |
| BM25 + vector RRF | 64.71% | 88.24% | 94.12% | 0.7696 | 0.7878 | 0.8131 | 337.207 ms | 0/17 |

RRF did not improve Recall@3, MRR, or nDCG over BM25 in this run. Its Recall@5 matched vector retrieval. BM25 ranked the expected file above vector for IDs 2, 5, and 16. Vector ranked above BM25 for IDs 15 and 17. At ID 15 BM25 missed the expected file within the five-result list while vector ranked it first; at ID 17 vector improved the expected file from rank 3 to rank 2. RRF moved several BM25 rank-1 results to rank 2 and put ID 15 at rank 4. The MCP runbook path therefore defaults to direct vector ranking when available; set `RUNBOOK_RETRIEVAL_MODE=hybrid` to opt into RRF.

## Initialization and latency

- Chroma/embedding initialization: **166.636 seconds** in the measured run.
- Vector first query: **3,385.531 ms**; vector steady-state mean: **143.786 ms**.
- BM25 mean: **2.506 ms**.
- Fused retrieval mean: **337.207 ms** (includes lexical, vector, and RRF work).
- Query failure rate: **0%** for all three backends when the local index was available.

Initialization and first-query costs are reported separately from mean query latency because cold model loading dominates local startup. Runbook graph calls use a timeout and fall back to BM25. Missing and corrupt persistence were exercised; both produced BM25 results rather than crashing the benchmark.

Detailed local rankings are in ignored `artifacts/retrieval-results-complete.json`; the Chroma data and embedding cache are not committed. Metrics are file-level retrieval diagnostics, not semantic relevance or incident root-cause accuracy. The one-file relevance labels need independent review on a larger, incident-family-separated dataset.
