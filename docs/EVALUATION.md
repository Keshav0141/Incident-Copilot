# Evaluation

## Evaluation assets

- eval_questions.json: 17 hand-labelled incident prompts, including three paraphrased variants.
- eval_root_cause_labels.json: expected root-cause categories and transparent keyword sets keyed by expected issue ID.
- eval.py --mock: end-to-end graph evaluation with the deterministic mock LLM.
- eval_vector.py: direct Chroma vector retrieval evaluation, separate from the MCP graph path.
- eval_live_subset.py: small live-provider subset; too small to estimate production performance.
- tests/test_graph_regression.py: graph-level tests for success, retry, insufficient evidence, conflicting evidence, retrieval failure, and prompt injection.
- tests/test_eval_metrics.py: tests for citation precision/recall and the root-cause keyword proxy.

## Metrics reported by eval.py

| Metric | Definition | What it does not prove |
|---|---|---|
| Strict retrieval success | All expected source identifiers appear in retrieved findings | Correct ranking or semantic relevance |
| Any-source retrieval success | At least one expected source identifier appears in findings | Complete evidence retrieval |
| Citation precision | Correct expected citations divided by all report citations | Whether cited evidence actually supports the claim |
| Citation recall | Expected source identifiers cited divided by all expected source identifiers | Whether the report's explanation is factually correct |
| Root-cause keyword proxy | At least one expected label term appears in the report | Semantic correctness, causal reasoning, or remediation safety |

The root-cause measure is intentionally named a **keyword proxy**. It is not a substitute for blinded human review. Keyword matches can be false positives, and a correct explanation using different wording can be counted as a miss.

Issue labels are shared by paraphrase variants. The 17 prompts therefore are not 17 statistically independent incidents. Report per-case results and do not attach confidence intervals as though they were independent samples.

## Previously documented retrieval baselines

These figures are retained from earlier project runs; they are not a new run of the expanded metric script.

| Mode | Sample size | Strict all-expected-source hit rate | Any-expected-source hit rate |
|---|---:|---:|---:|
| Mock graph / keyword MCP retrieval | 17 | 16/17 (94.12%) | 17/17 (100%) |
| Direct Chroma vector retrieval | 17 | 15/17 (88.24%) | Not reported |
| Live provider subset | 5 | 3/5 (60%) | 5/5 (100%) |

The live subset contains only five cases. None of these figures is production accuracy.

## Adversarial and failure-path regression coverage

The graph regression suite uses deterministic LLM and MCP fakes while running the compiled LangGraph workflow. It covers:

1. Corroborated evidence and a successful report.
2. A verifier rejection followed by a successful retry.
3. Missing provenance citations, retry exhaustion, and a fail-closed report.
4. Cited but conflicting source content rejected by the verifier.
5. An MCP retrieval failure while other source types remain available.
6. Retrieved text containing an instruction-injection attempt. The test checks that the text remains inside the explicitly untrusted evidence payload in both verifier and report prompts.

These are regression tests of orchestration and prompt construction. They do not prove that a live model will resist every prompt injection. The mock verifier is scripted and does not provide a measure of model robustness.

## Run locally

    python -m unittest discover -s tests -v
    python eval.py --mock

The graph evaluation launches the configured MCP servers. Install the full requirements.txt before running it locally.

## Remaining evaluation gaps

- Add new independently sourced incidents, not only paraphrases of existing issue IDs.
- Add explicit no-answer and ambiguous golden cases with human-approved expected outcomes.
- Have domain reviewers independently grade root-cause correctness, evidence entailment, and remediation safety.
- Evaluate live-provider variability across repeated runs and model versions.
- Add tool timeout, malformed-output, rate-limit, and multi-document prompt-injection tests.
- Preserve a held-out set that is not used to tune retrieval queries or keyword labels.

Do not present retrieval/citation metrics or keyword proxy scores as root-cause accuracy or production readiness.
