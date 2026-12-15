"""Wires the LangGraph StateGraph for Incident Copilot."""

import os
from typing import Literal

from langgraph.graph import StateGraph, START, END

from graph.nodes import (
    aggregator_node,
    docs_node,
    github_node,
    logs_node,
    planner_node,
    report_node,
    verifier_node,
)
from graph.state import AgentState


def _route_after_verifier(state: AgentState) -> Literal["planner", "report"]:
    verified = state.get("verified", False)
    retry_count = state.get("retry_count", 0)
    # Live provider calls are comparatively expensive. One evidence-refinement
    # retry is sufficient in live mode; deterministic mock tests retain the
    # historical two-retry behavior.
    max_retries = max(0, min(int(os.getenv("LLM_MAX_VERIFICATION_RETRIES", "1")), 2))
    if not verified and retry_count < max_retries:
        # Loop back to planner for a refined attempt. Retry count is already
        # incremented in verifier_node; this branch will re-enter planning.
        # To avoid an infinite retry loop without progress, the verifier
        # increments before returning, so the second pass has retry_count==1 or 2.
        # When retry_count reaches 2 we fall through to report even if unverified.
        # Check that we actually incremented (retry_count is now previous+1).
        # If the verifier incremented, retry_count >=1 and <2 means one more try.
        return "planner"
    return "report"


def build_graph(checkpointer=None):
    graph = StateGraph(AgentState)

    graph.add_node("planner", planner_node)
    graph.add_node("logs", logs_node)
    graph.add_node("github", github_node)
    graph.add_node("docs", docs_node)
    graph.add_node("aggregator", aggregator_node)
    graph.add_node("verifier", verifier_node)
    graph.add_node("report", report_node)

    graph.add_edge(START, "planner")

    # Fan-out: planner -> three parallel retrieval nodes
    graph.add_edge("planner", "logs")
    graph.add_edge("planner", "github")
    graph.add_edge("planner", "docs")

    # Fan-in: all three must complete before aggregator
    graph.add_edge("logs", "aggregator")
    graph.add_edge("github", "aggregator")
    graph.add_edge("docs", "aggregator")

    graph.add_edge("aggregator", "verifier")

    graph.add_conditional_edges("verifier", _route_after_verifier, {"planner": "planner", "report": "report"})

    graph.add_edge("report", END)

    return graph.compile(checkpointer=checkpointer)
