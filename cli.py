"""CLI entrypoint: python cli.py "incident description" -> prints report + sources."""

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from graph.build_graph import build_graph


def _extract_sources(report: str) -> list[str]:
    cits = re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", report)
    # dedupe preserving order
    seen = set()
    uniq = []
    for c in cits:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


async def investigate(incident: str) -> dict:
    graph = build_graph()
    initial: dict = {
        "incident_description": incident,
        "retry_count": 0,
        "verified": False,
        "verifier_reasoning": "",
    }
    result = await graph.ainvoke(initial)
    report = result.get("final_report", "")
    sources = _extract_sources(report)
    # Also collect raw citations from findings for completeness
    for key in ("log_findings", "issue_findings", "doc_findings"):
        raw = result.get(key, "")
        for c in re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", raw):
            if c not in sources:
                sources.append(c)
    return {
        "report": report,
        "sources": sources,
        "state": result,
    }


def main():
    parser = argparse.ArgumentParser(description="Incident Copilot — investigate an incident")
    parser.add_argument("incident", nargs="?", help="Incident description (or pass via --incident)")
    parser.add_argument("--incident", dest="incident_opt", help="Incident description")
    parser.add_argument("--mock", action="store_true", help="Force mock LLM (LLM_MODE=mock)")
    args = parser.parse_args()

    if args.mock:
        os.environ["LLM_MODE"] = "mock"

    incident = args.incident_opt or args.incident
    if not incident:
        parser.print_help()
        sys.exit(1)

    result = asyncio.run(investigate(incident))
    print("\n" + "=" * 72)
    print(result["report"])
    print("=" * 72)
    if result["sources"]:
        print("\nSources:")
        for s in result["sources"]:
            print(f"  - {s}")
    else:
        print("\n(no sources cited)")
    # Also print verifier outcome
    state = result.get("state", {})
    if state:
        print(f"\nVerified: {state.get('verified')}  retries: {state.get('retry_count')}")
        if state.get("verifier_reasoning"):
            print(f"Reasoning: {state.get('verifier_reasoning')}")


if __name__ == "__main__":
    main()
