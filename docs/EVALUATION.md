# Evaluation

## Evaluation assets

- `eval_questions.json`: 17 hand-labelled incident queries, including three paraphrased near-misses.
- `eval.py --mock`: deterministic end-to-end graph evaluation with the mock LLM.
- `eval_vector.py`: direct Chroma vector retrieval evaluation, separate from the MCP graph path.
- `eval_live_subset.py`: small live-provider subset. It is not statistically large enough to estimate production performance.

## Reported runs

The following are the runs documented in the project README. They are not interchangeable:

| Mode | Sample size | Strict all-expected-source hit rate | Any-expected-source hit rate |
|---|---:|---:|---:|
| Mock graph / keyword MCP retrieval | 17 | 16/17 (94.12%) | 17/17 (100%) |
| Direct Chroma vector retrieval | 17 | 15/17 (88.24%) | Not reported |
| Live provider subset | 5 | 3/5 (60%) | 5/5 (100%) |

The live subset contains only five cases. Do not call these numbers production accuracy.

## Metric definitions

- **Strict retrieval hit:** every expected source label for a question appears in the retrieved findings.
- **Any-source retrieval hit:** at least one expected source label appears in the retrieved findings.
- **Report citation rate:** at least one expected source is cited in the generated report.

These are retrieval and citation checks. They do not establish that the generated root-cause hypothesis is factually correct, that the suggested remediation is safe, or that the agent is ready for production.

## Important limitations

- The evaluation set is small and hand-labelled.
- Several questions use recognizable vocabulary; only three are paraphrased near-misses.
- Mock mode is deterministic and does not measure real model planning variability.
- The live subset is too small for robust statistical conclusions.
- Substring-based source matching is a simple proxy and can produce false positives.
- No human-rated root-cause correctness or remediation safety metric is currently reported.

## Recommended next evaluation steps

1. Expand the golden set with realistic paraphrases, ambiguous incidents, conflicting evidence, and no-answer cases.
2. Measure Recall@K, MRR, and nDCG for retrieval.
3. Score citation precision and citation recall separately.
4. Have domain reviewers label root-cause correctness and remediation safety.
5. Add regression tests for prompt injection, malformed tool output, timeouts, and rate limits.
6. Report confidence intervals and compare changes on the same held-out set.

Run the reproducible mock baseline with:

```bash
python eval.py --mock
```
