# Human-labelled incident annotation format

Use one JSON object per line. De-identify before annotation and keep the source records in an access-controlled system. The placeholder example below is a schema template, not a labelled incident.

```json
{
  "case_id": "<stable unique identifier>",
  "incident_family": "<shared outage/root-cause family used for split isolation>",
  "split": "<train|validation|test>",
  "incident": "<de-identified incident description>",
  "expected_runbooks": ["<runbook filename or stable document ID>"],
  "evidence_labels": [
    {
      "source_type": "<log|issue|runbook>",
      "source_id": "<stable de-identified source ID>",
      "relevance": "<relevant|irrelevant|uncertain>",
      "supports_root_cause": "<yes|no|uncertain>",
      "rationale": "<reviewer explanation>"
    }
  ],
  "root_cause": {
    "category": "<reviewer-defined taxonomy label>",
    "rationale": "<evidence-grounded explanation>"
  },
  "expected_abstention": "<true|false>",
  "conflict_ids": ["<source IDs that materially disagree>"],
  "review": {
    "status": "<pending|adjudicated>",
    "reviewer_ids": ["<reviewer pseudonyms>"],
    "adjudication_notes": "<resolution of disagreement>"
  }
}
```

Qualified reviewers must label root cause, source relevance, whether a passage supports the proposed cause, conflicts, and whether the evidence warrants abstention. Use at least two independent reviewers for the held-out test set and record adjudication. Split by `incident_family` before tuning; do not put paraphrases or records from one outage across train, validation, and test. Keep the final test labels hidden until evaluation is frozen.

Retrieval scores use `expected_runbooks` and independently reviewed evidence relevance. Root-cause, citation entailment, unsupported-claim, and abstention scores require human review of generated reports; citation presence alone is not entailment. Do not count pending annotations as gold labels.
