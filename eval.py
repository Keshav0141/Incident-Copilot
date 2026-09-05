"""Eval: hand-labeled set of 14 incidents -> hit-rate@k + report citation rate.

Metrics:
  retrieval_hit@k  — fraction of eval items where *all* expected_sources are
                     found in the aggregated MCP findings (logs+issues+docs).
  retrieval_hit_any@k — fraction where *at least one* expected source is found.
  report_citation_rate — fraction where the final report cites at least one expected source.

Prints a table to console and exits non-zero if hit-rate is 0 (sanity guard).
"""

import asyncio
import json
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from graph.build_graph import build_graph


def _norm(s: str) -> str:
    return s.lower()


def _check_expected_in_text(expected: str, text: str) -> bool:
    """Case-insensitive substring check; handles '#47' and file names."""
    return _norm(expected) in _norm(text)


async def evaluate(use_mock: bool = False):
    if use_mock:
        import os

        os.environ["LLM_MODE"] = "mock"

    eval_path = Path(__file__).resolve().parent / "eval_questions.json"
    questions = json.loads(eval_path.read_text(encoding="utf-8"))

    graph = build_graph()

    rows = []
    retrieval_all_hits = 0
    retrieval_any_hits = 0
    report_hits = 0

    for q in questions:
        incident = q["incident"]
        expected = q.get("expected_sources", [])
        qid = q.get("id", "?")

        initial: dict = {
            "incident_description": incident,
            "retry_count": 0,
            "verified": False,
            "verifier_reasoning": "",
        }
        try:
            result = await graph.ainvoke(initial)
        except Exception as exc:
            print(f"[{qid}] ERROR invoking graph: {exc}")
            rows.append((qid, incident[:60], expected, False, False, False, f"ERROR: {exc}"))
            continue

        report = result.get("final_report", "")
        findings_blob = "\n".join(
            result.get(k, "") for k in ("log_findings", "issue_findings", "doc_findings")
        )
        full_retrieval = findings_blob + "\n" + report  # for lenient check we also include report
        # Strict retrieval check: expected in findings only
        all_found_in_findings = all(_check_expected_in_text(e, findings_blob) for e in expected)
        any_found_in_findings = any(_check_expected_in_text(e, findings_blob) for e in expected)
        any_found_in_report = any(_check_expected_in_text(e, report) for e in expected)

        if all_found_in_findings:
            retrieval_all_hits += 1
        if any_found_in_findings:
            retrieval_any_hits += 1
        if any_found_in_report:
            report_hits += 1

        # Collect citations for debugging
        cits = re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", report + "\n" + findings_blob)

        rows.append(
            (
                qid,
                incident[:66],
                expected,
                all_found_in_findings,
                any_found_in_findings,
                any_found_in_report,
                "; ".join(cits[:4]),
            )
        )
        status = "OK" if any_found_in_findings else "MISS"
        print(f"[{qid:>2}] {status}  incident: {incident[:68]}")
        print(f"      expected={expected}  all_in_findings={all_found_in_findings}  report_cited={any_found_in_report}  cits={cits[:3]}")

    n = len(questions)
    hit_all = retrieval_all_hits / n if n else 0
    hit_any = retrieval_any_hits / n if n else 0
    report_rate = report_hits / n if n else 0

    print("\n" + "=" * 72)
    print(f"EVAL RESULTS  (n={n}, k=3 default)")
    print(f"  retrieval hit@k (all expected sources in findings): {retrieval_all_hits}/{n} = {hit_all:.2%}")
    print(f"  retrieval hit@k (any expected source in findings) : {retrieval_any_hits}/{n} = {hit_any:.2%}")
    print(f"  report citation rate (>=1 expected cited in report): {report_hits}/{n} = {report_rate:.2%}")
    print("=" * 72)

    # Pretty table
    print(f"\n{'ID':>3}  {'all':>3}  {'any':>3}  {'rpt':>3}  incident")
    for qid, incident_snip, expected, all_f, any_f, rpt, cits in rows:
        print(f"{str(qid):>3}  {str(all_f):>3}  {str(any_f):>3}  {str(rpt):>3}  {incident_snip}  expected={expected}")

    return hit_any


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run Incident Copilot eval")
    parser.add_argument("--mock", action="store_true", help="Force mock LLM")
    args = parser.parse_args()

    hit = asyncio.run(evaluate(use_mock=args.mock))
    if hit == 0:
        print("\nWARNING: hit-rate is 0 — check seed data and tool wiring.")
        sys.exit(1)


if __name__ == "__main__":
    main()
