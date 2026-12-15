"""TypedDict for Incident Copilot agent state."""

from typing import Annotated, TypedDict


def merge_dicts(left: dict | None, right: dict | None) -> dict:
    """Reducer for keys written by the parallel retrieval nodes."""
    return {**(left or {}), **(right or {})}


class AgentState(TypedDict, total=False):
    incident_description: str
    plan: dict
    log_findings: str
    issue_findings: str
    doc_findings: str
    verified: bool
    verifier_reasoning: str
    final_report: str
    # Number of evidence-refinement retries that actually ran.
    retry_count: int
    # Set by the verifier when it schedules another planning pass.
    retry_scheduled: bool
    # supported | insufficient | conflicting | unverified_report
    verification_status: str
    conflicts: list
    missing_evidence: list
    next_diagnostics: list
    citation_check: dict
    llm_calls: int
    # Per-source retrieval metadata: status, mode, fallback, duration, citations.
    retrieval: Annotated[dict, merge_dicts]
