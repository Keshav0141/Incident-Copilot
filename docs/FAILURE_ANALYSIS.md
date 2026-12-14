# Failure Analysis and Engineering Trade-offs

This document records observed limitations rather than presenting the prototype as production-ready.

## 1. MCP stdio and embedding-model initialization

**Observed:** Loading the sentence-transformer embedding function inside the runbook MCP stdio process caused the transport to hang on the Windows development environment.

**Decision:** Keep the MCP server's runbook search path keyword-based for liveness, while retaining a separate direct-Chroma evaluation script.

**Trade-off:** The graph can continue to use the MCP tool reliably in the tested environment, but it does not receive dense-vector retrieval from that MCP path. Direct vector evaluation is not evidence that the graph itself uses vector retrieval.

**Next step:** Reproduce on Linux and evaluate a separately hosted embedding/retrieval service before changing the production path.

## 2. Keyword retrieval versus vector retrieval

**Observed:** On the documented 17-question evaluation, keyword retrieval achieved 16/17 strict all-source hits in mock graph mode; direct Chroma vector retrieval achieved 15/17. On the three paraphrased cases, the README reports 1/3 for keyword and 2/3 for vector.

**Interpretation:** Dense retrieval helped one paraphrased case, but did not dominate on this small dataset. These results do not establish a general ranking between retrieval methods.

**Next step:** Compare keyword, dense, and hybrid retrieval on a larger held-out set using Recall@K, MRR, and nDCG.

## 3. Mock versus live model behavior

**Observed:** The documented mock run achieved 16/17 strict all-source hits. The live five-question subset achieved 3/5.

**Interpretation:** The mock model is useful for deterministic CI and graph wiring, but it does not reproduce real model planning variability. The live subset is too small for a stable estimate.

**Next step:** Keep mock tests for regression, add a larger live evaluation when provider limits permit, and report the sample size and mode next to every metric.

## 4. Evidence verification is not ground-truth validation

The verifier checks for corroboration across source types. Two sources can still repeat the same incorrect assumption or refer to correlated symptoms. A production evaluation must score root-cause correctness and remediation safety with human-reviewed labels.

## 5. Bounded retries

The graph has a finite retry budget. This prevents an unbounded loop but can still end with unverified evidence. The report must clearly preserve that uncertainty and avoid presenting an unsupported hypothesis as confirmed.

## Interview explanation

A useful engineering explanation follows four steps: state the observed failure, explain how it was reproduced, describe the mitigation and its trade-off, and identify the next experiment. Do not claim that a workaround solved the underlying root cause unless it was verified.
