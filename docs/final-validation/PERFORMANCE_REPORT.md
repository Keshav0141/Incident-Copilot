# Performance report

## Measured local retrieval

Benchmark: 17 query fixtures, persisted local Chroma, single process on the user's Windows laptop. BM25 averaged **2.506 ms/query**. Chroma averaged **334.477 ms/query** including its cold first query (**3,385.531 ms**); steady-state vector queries averaged **143.786 ms**. Hybrid retrieval averaged **337.207 ms/query**. Chroma/embedding initialization took **166.636 seconds** in the cold run. No query failed when the collection was available.

RRF fused retrieval did not improve Recall@3 or MRR over BM25 in this small benchmark. The local `docs_server` caches the collection in its MCP process; separate processes still pay initialization cost. API-only Docker omits Chroma and uses BM25 fallback.

## Runtime instrumentation

The implementation now emits aggregate investigation duration and verified/retry/citation/source counts, per-source retrieval duration and citation count, and provider duration/attempt/error type. Incident descriptions, prompts, findings, and credentials are omitted from these metrics. No live provider latency could be measured because the Zen credential was rejected before inference.

## Limits

These measurements are not a production load test. No percentile latency, throughput ceiling, sustained concurrency, memory profile, or GPU measurement was collected. The local Docker integration completed two simultaneous synthetic authenticated requests successfully. The embeddings are CPU-loaded in the benchmark and impose a large cold start; deployment should either provision the index/model or explicitly accept BM25-only operation.
