"""Run deterministic, synthetic end-to-end graph demonstrations.

Usage: python examples/run_demonstrations.py
The MCP retrieval and model are scripted so these examples need no provider key.
They validate graph behavior; they are not live-model quality measurements.
"""

import asyncio
import json
import os
from pathlib import Path
import sys

os.environ["LLM_MODE"] = "mock"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graph import nodes
from graph.build_graph import build_graph
from llm import _MOCK_INSTANCE


class ConflictMock:
    def invoke(self, prompt):
        if "you are the verifier" in str(prompt).lower():
            return type("Response", (), {"content": json.dumps({
                "verified": False,
                "reasoning": "The log indicates a timeout, while the issue describes a database deadlock.",
                "missing_angle": "",
            })})()
        return _MOCK_INSTANCE.invoke(prompt)


SCENARIOS = {
    "successful": {
        "incident": "Payment gateway POST /v1/charges times out; investigate the downstream gateway.",
        "evidence": {
            "logs_server.py": "POST /v1/charges timed out [log: payments.log:142]",
            "github_server.py": "Prior gateway timeout incident #42 [issue: #42]",
            "docs_server.py": "Retry gateway calls with bounded backoff [runbook: gateway.md#timeouts]",
        },
    },
    "insufficient": {
        "incident": "A service appears slower than usual, with no matching error details.",
        "evidence": {
            "logs_server.py": "No log lines matched the query.",
            "github_server.py": "No issues matched the query.",
            "docs_server.py": "No runbook chunks matched the query.",
        },
    },
    "conflicting": {
        "incident": "Orders report both payment timeouts and a database lock incident.",
        "evidence": {
            "logs_server.py": "Gateway request timeout [log: payments.log:142]",
            "github_server.py": "Prior incident was a database deadlock [issue: #87]",
            "docs_server.py": "Deadlock remediation requires lock-order review [runbook: db-deadlock.md#locks]",
        },
    },
}


async def run_scenario(name, scenario):
    async def retrieve(server_file, query, extra_kwargs=None):
        return scenario["evidence"][server_file]

    original_retrieve = nodes._call_mcp_tool
    original_llm = nodes.get_llm
    nodes._call_mcp_tool = retrieve
    nodes.get_llm = lambda: ConflictMock() if name == "conflicting" else _MOCK_INSTANCE
    try:
        result = await build_graph().ainvoke({
            "incident_description": scenario["incident"],
            "retry_count": 0,
            "verified": False,
            "verifier_reasoning": "",
        })
    finally:
        nodes._call_mcp_tool = original_retrieve
        nodes.get_llm = original_llm
    return {
        "scenario": name,
        "incident": scenario["incident"],
        "verified": result.get("verified", False),
        "retry_count": result.get("retry_count", 0),
        "findings": {
            "logs": result.get("log_findings", ""),
            "issues": result.get("issue_findings", ""),
            "runbooks": result.get("doc_findings", ""),
        },
        "final_report": result.get("final_report", ""),
    }


async def main():
    outputs = []
    for name, scenario in SCENARIOS.items():
        outputs.append(await run_scenario(name, scenario))
    target = Path(__file__).with_name("demonstration_results.json")
    target.write_text(json.dumps(outputs, indent=2), encoding="utf-8")
    print(f"Wrote {len(outputs)} synthetic demonstrations to {target}")
    for item in outputs:
        print(f"{item['scenario']}: verified={item['verified']} retries={item['retry_count']}")
        print(item["final_report"])


if __name__ == "__main__":
    asyncio.run(main())
