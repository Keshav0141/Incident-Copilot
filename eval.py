"""End-to-end retrieval, citation, and root-cause proxy evaluation.

Run with: python eval.py --mock

Root-cause matching is a transparent keyword proxy, not human-graded correctness.
The labels are grouped by expected issue ID, so paraphrase variants that share
an issue label are not statistically independent examples.
"""

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from graph.build_graph import build_graph


ROOT = Path(__file__).resolve().parent
CITATION_RE = re.compile(r"\[(log|issue|runbook):\s*([^\]]+)\]", re.IGNORECASE)


def _norm(value: str) -> str:
    return value.lower()


def _expected_source_in_citation(expected: str, kind: str, value: str) -> bool:
    expected = expected.lower().strip()
    value = value.lower().strip()
    if expected.startswith("#"):
        return kind.lower() == "issue" and re.search(
            rf"#?{re.escape(expected[1:])}\\b", value
        ) is not None
    return expected in value


def _root_cause_match(report: str, label: dict | None) -> bool | None:
    if not label:
        return None
    normalized = _norm(report)
    return any(term.lower() in normalized for term in label.get("terms", []))


def _score_case(expected_sources: list[str], findings: str, report: str, label: dict | None):
    retrieved = [source for source in expected_sources if source.lower() in findings.lower()]
    retrieved_any = bool(retrieved)
    retrieved_all = len(retrieved) == len(expected_sources)

    citations = [(kind, value.strip()) for kind, value in CITATION_RE.findall(report)]
    correct_citations = [
        (kind, value)
        for kind, value in citations
        if any(_expected_source_in_citation(source, kind, value) for source in expected_sources)
    ]
    expected_cited = [
        source
        for source in expected_sources
        if any(_expected_source_in_citation(source, kind, value) for kind, value in citations)
    ]

    citation_precision = len(correct_citations) / len(citations) if citations else 0.0
    citation_recall = len(expected_cited) / len(expected_sources) if expected_sources else 0.0
    cause_match = _root_cause_match(report, label)

    return {
        "retrieval_all": retrieved_all,
        "retrieval_any": retrieved_any,
        "citation_precision": citation_precision,
        "citation_recall": citation_recall,
        "cause_match": cause_match,
        "citation_count": len(citations),
    }


async def evaluate(use_mock: bool = False):
    if use_mock:
        os.environ["LLM_MODE"] = "mock"

    questions = json.loads((ROOT / "eval_questions.json").read_text(encoding="utf-8"))
    labels = json.loads((ROOT / "eval_root_cause_labels.json").read_text(encoding="utf-8"))
    graph = build_graph()

    totals = {
        "retrieval_all": 0,
        "retrieval_any": 0,
        "citation_precision_sum": 0.0,
        "citation_recall_sum": 0.0,
        "cause_correct": 0,
        "cause_scored": 0,
    }
    rows = []

    for question in questions:
        expected = question.get("expected_sources", [])
        issue_id = next(
            (source[1:] for source in expected if source.startswith("#")),
            None,
        )
        label = labels.get(issue_id) if issue_id else None
        initial = {
            "incident_description": question["incident"],
            "retry_count": 0,
            "verified": False,
            "verifier_reasoning": "",
        }

        try:
            result = await graph.ainvoke(initial)
        except Exception as exc:
            print(f"[{question.get('id', '?')}] GRAPH ERROR: {exc}")
            continue

        findings = "\n".join(
            result.get(key, "")
            for key in ("log_findings", "issue_findings", "doc_findings")
        )
        report = result.get("final_report", "")
        score = _score_case(expected, findings, report, label)

        totals["retrieval_all"] += int(score["retrieval_all"])
        totals["retrieval_any"] += int(score["retrieval_any"])
        totals["citation_precision_sum"] += score["citation_precision"]
        totals["citation_recall_sum"] += score["citation_recall"]
        if score["cause_match"] is not None:
            totals["cause_scored"] += 1
            totals["cause_correct"] += int(score["cause_match"])

        rows.append((question.get("id"), label.get("label") if label else "unlabelled", score))
        print(
            f"[{question.get('id', '?'):>2}] retrieval_all={score['retrieval_all']} "
            f"retrieval_any={score['retrieval_any']} "
            f"citation_P={score['citation_precision']:.2f} "
            f"citation_R={score['citation_recall']:.2f} "
            f"cause_proxy={score['cause_match']}"
        )

    n = len(rows)
    print("\n" + "=" * 76)
    print(f"EVALUATION SUMMARY (n={n})")
    print(f"Strict retrieval success: {totals['retrieval_all']}/{n} = {totals['retrieval_all']/n:.2%}" if n else "Strict retrieval success: n/a")
    print(f"Any-source retrieval success: {totals['retrieval_any']}/{n} = {totals['retrieval_any']/n:.2%}" if n else "Any-source retrieval success: n/a")
    print(f"Mean citation precision: {totals['citation_precision_sum']/n:.2%}" if n else "Mean citation precision: n/a")
    print(f"Mean citation recall: {totals['citation_recall_sum']/n:.2%}" if n else "Mean citation recall: n/a")
    if totals["cause_scored"]:
        print(
            "Root-cause keyword proxy: "
            f"{totals['cause_correct']}/{totals['cause_scored']} = "
            f"{totals['cause_correct']/totals['cause_scored']:.2%}"
        )
    print("\n" + "=" * 76)
    print("WARNING: root-cause score is keyword matching, not semantic or human-graded correctness.")
    print("Paraphrases sharing an issue label are correlated; do not treat rows as independent samples.")

    return totals


def main():
    parser = argparse.ArgumentParser(description="Evaluate Incident Copilot")
    parser.add_argument("--mock", action="store_true", help="Use deterministic mock LLM")
    args = parser.parse_args()
    totals = asyncio.run(evaluate(use_mock=args.mock))
    if not totals["retrieval_any"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
