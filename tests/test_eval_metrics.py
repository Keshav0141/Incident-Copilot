"""Tests for transparent evaluation metrics."""

import unittest

from eval import _score_case


class EvaluationMetricTests(unittest.TestCase):
    def test_citation_precision_and_recall_are_separate(self):
        score = _score_case(
            ["service-payments.log", "#42", "db-timeout.md"],
            "service-payments.log #42 db-timeout.md",
            (
                "Evidence [log: service-payments.log:142] "
                "[issue: #42] [runbook: db-timeout.md#retry-policy] "
                "[issue: #999]"
            ),
            None,
        )
        self.assertAlmostEqual(score["citation_precision"], 0.75)
        self.assertAlmostEqual(score["citation_recall"], 1.0)

    def test_issue_number_does_not_match_log_line_number(self):
        score = _score_case(
            ["#42"],
            "issue #42",
            "[log: payments.log:142]",
            None,
        )
        self.assertEqual(score["citation_precision"], 0.0)
        self.assertEqual(score["citation_recall"], 0.0)

    def test_root_cause_proxy_requires_a_label_match(self):
        score = _score_case(
            ["#42"],
            "issue #42",
            "Root cause is a downstream timeout in the payment gateway.",
            {"label": "gateway_timeout", "terms": ["downstream timeout", "stripe"]},
        )
        self.assertTrue(score["cause_match"])

    def test_unlabelled_case_does_not_claim_cause_accuracy(self):
        score = _score_case(["#999"], "issue #999", "No definitive cause.", None)
        self.assertIsNone(score["cause_match"])


if __name__ == "__main__":
    unittest.main()
