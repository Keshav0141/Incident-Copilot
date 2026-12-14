# Remaining validation and honest project status

## Retrieval benchmark

Run `python benchmarks/retrieval_benchmark.py --k 3`. The script compares
BM25 and, when a persisted Chroma runbook collection is available, vector and
BM25+vector RRF rankings. It reports runbook-file Recall@k, MRR and nDCG@k and
writes per-case rankings to `benchmarks/retrieval_results.json`.

The benchmark reuses the project's 17 existing prompts. They include
paraphrases and are correlated; results are a development diagnostic, not a
statistically independent test set or production performance claim. The
benchmark does not measure root-cause correctness.

## Persistent memory

`tests/test_memory_checkpoint.py` exercises the actual SQLite checkpointer
with two thread IDs and a resumed thread. This validates checkpoint mechanics
and thread-key separation in a controlled graph. It does not establish
multi-tenant authorization. The API's shared key still cannot bind a session
to a distinct authenticated user or tenant.

## LoRA

The LoRA script is an implementation template requiring human-labelled data.
The bundled seed issues are synthetic project fixtures, small and not
representative of operational incidents. They are not suitable evidence for a
credible generalization claim. Do not report a fine-tuning score trained on
these fixtures as a project benchmark. A genuine result requires a
representative labelled corpus, issue-family/grouped split, base-model
baseline, held-out test set and documented compute/model versions.

## Cloud deployment

The Dockerfile and Render Blueprint provide a deployment path. A live
deployment and public endpoint health check require hosting credentials and
provider secrets, which are not stored in the repository. Therefore this
repository can validate image build and configuration but cannot claim a
live hosted service from CI alone.
