# Retrieval and Provider Reliability

## Hybrid runbook retrieval

The runbook MCP tool now uses a hybrid retrieval pipeline:

1. **Okapi BM25** ranks heading-aware runbook chunks using lexical term frequency and inverse document frequency.
2. **Chroma vector search** retrieves semantically similar chunks from the persisted `runbooks` collection when it is available.
3. **Reciprocal-rank fusion (RRF)** combines the two rankings. Candidates that rank highly in both lists receive a stronger fused score.

RRF is a deterministic rank-fusion reranker, not a learned cross-encoder. It avoids introducing another large model dependency. If the vector collection or embedding model is unavailable, the tool falls back to BM25. Vector initialization and querying run off the MCP event loop and are bounded by `RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS`.

Run `python ingest_docs.py` after changing runbooks or when the persisted Chroma collection is absent.

## LLM provider reliability

- `LLM_REQUEST_TIMEOUT_SECONDS` sets the per-request timeout passed to ChatOpenAI (default 30 seconds).
- `LLM_MAX_ATTEMPTS` sets the bounded retry count (default 3, maximum 5).
- `LLM_RETRY_BASE_SECONDS` controls exponential backoff (default 1 second, capped at 8 seconds with jitter).
- Retries apply to rate limits, transient server errors, and connection/timeouts. Non-transient client errors fail immediately.
- The API's `INVESTIGATION_TIMEOUT_SECONDS` remains the outer deadline for the complete graph invocation.

## Limitations

- The runbook vector path depends on the persisted Chroma collection and local embedding model. Cold-start model loading may trigger the BM25 fallback.
- BM25 and RRF scores are ranking signals, not calibrated relevance probabilities.
- RRF is not a cross-encoder and does not establish that retrieved evidence entails a root-cause claim.
- Provider retries increase worst-case latency; tune attempts and timeouts to remain within the outer API deadline.
- Cancellation of local embedding work running in a worker thread is best-effort after a retrieval timeout.
