"""TypedDict for Incident Copilot agent state."""

from typing import TypedDict


class AgentState(TypedDict, total=False):
    incident_description: str
    plan: dict
    log_findings: str
    issue_findings: str
    doc_findings: str
    verified: bool
    verifier_reasoning: str
    final_report: str
    retry_count: int
