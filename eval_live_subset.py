"""Live Zen subset — 5 items with real LLM (no mock).

Run when Zen 429 clears. Currently expect FreeUsageLimitError; the script
handles it and reports. Use to get one honest non-mock number for the resume.

Usage: python eval_live_subset.py
"""

import asyncio
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from graph.build_graph import build_graph


async def run_one(graph, incident):
    initial = {
        "incident_description": incident,
        "retry_count": 0,
        "verified": False,
        "verifier_reasoning": "",
    }
    result = await graph.ainvoke(initial)
    report = result.get("final_report", "")
    findings = "\n".join(result.get(k, "") for k in ("log_findings", "issue_findings", "doc_findings"))
    return report, findings, result


async def main():
    # 5 diverse items: 2 timeout, 7 OOM, 11 deadlock, 15 para NPE, 17 para pool
    eval_path = Path(__file__).resolve().parent / "eval_questions.json"
    all_q = json.loads(eval_path.read_text(encoding="utf-8"))
    subset_ids = {2, 7, 11, 15, 17}
    questions = [q for q in all_q if q["id"] in subset_ids]

    if os.getenv("LLM_MODE", "").lower() == "mock":
        print("Warning: LLM_MODE=mock is set — live eval needs real Zen. Unset it.")
    if not os.getenv("OPENCODE_ZEN_API_KEY"):
        print("OPENCODE_ZEN_API_KEY not set — cannot run live.")

    graph = build_graph()
    hits_all = 0
    hits_any = 0
    for q in questions:
        print(f"\n--- [{q['id']}] {q['incident'][:70]}")
        try:
            report, findings, state = await run_one(graph, q["incident"])
        except Exception as e:
            msg = str(e)
            if "429" in msg or "FreeUsageLimit" in msg or "rate limit" in msg.lower():
                print(f"  429 rate-limited — stopping live run. Try again later. Error: {msg[:200]}")
                break
            print(f"  ERROR: {e}")
            continue
        expected = q.get("expected_sources", [])
        blob = findings + "\n" + report
        # check expected in findings (retrieval) vs report
        all_hit = all(exp.lower() in blob.lower() for exp in expected)
        any_hit = any(exp.lower() in blob.lower() for exp in expected)
        # also check report citation specifically
        report_hit = any(exp.lower() in report.lower() for exp in expected)
        if all_hit:
            hits_all += 1
        if any_hit:
            hits_any += 1
        cits = re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", report + findings)
        print(f"  verified={state.get('verified')} retry={state.get('retry_count')}")
        print(f"  all_hit={all_hit} any_hit={any_hit} report_hit={report_hit} cits={cits[:3]}")
        print(f"  report snippet: {report[:300].replace(chr(10), ' ')}")

    print("\n" + "=" * 72)
    print(f"LIVE SUBSET  (n={len(questions)}, attempted {hits_all} all-hits, {hits_any} any-hits)")
    print("If 429 persists, re-run after quota resets and paste the result into README.")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(main())
