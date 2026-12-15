"""Wires the LangGraph StateGraph for Incident Copilot."""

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
    # The verifier owns the retry budget (LLM_MAX_VERIFICATION_RETRIES). It sets
    # retry_scheduled only when it has counted a new refinement pass, so
    # retry_count always equals the number of retries that actually ran.
    if state.get("retry_scheduled") and not state.get("verified", False):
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
