"""Small, dependency-free input and evidence-safety helpers.

These helpers are defense-in-depth. They do not replace authentication,
authorization, tool-level permissions, or human approval.
"""

import json
import re

MAX_INCIDENT_CHARS = 4000

_BEARER_RE = re.compile(r"(?i)(\bBearer\s+)[A-Za-z0-9._~+/=-]+")
_API_KEY_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[^\s,'\"]+"
)
_SOURCE_CITATIONS = {
    "logs": re.compile(r"\[log:[^\]]+\]", re.IGNORECASE),
    "issues": re.compile(r"\[issue:\s*#?[^\]]+\]", re.IGNORECASE),
    "runbooks": re.compile(r"\[runbook:[^\]]+\]", re.IGNORECASE),
}


def validate_incident(value: str) -> str:
    """Return a normalized incident description or raise ValueError."""
    if not isinstance(value, str):
        raise ValueError("Incident description must be a string.")
    incident = value.strip()
    if not incident:
        raise ValueError("Incident description cannot be empty.")
    if len(incident) > MAX_INCIDENT_CHARS:
        raise ValueError(
            f"Incident description exceeds the {MAX_INCIDENT_CHARS}-character limit."
        )
    return incident


def redact_sensitive_data(value: str) -> str:
    """Redact common credential patterns before emitting text to logs."""
    value = _BEARER_RE.sub(r"\1[REDACTED]", value)
    return _API_KEY_RE.sub(r"\1=[REDACTED]", value)


def format_untrusted_evidence(source: str, content: str) -> str:
    """Serialize retrieved content as explicitly untrusted data."""
    return json.dumps(
        {"source": str(source), "content": str(content)},
        ensure_ascii=False,
    )


def corroborating_source_types(
    log_findings: str, issue_findings: str, doc_findings: str
) -> list[str]:
    """Return source types with explicit provenance citations."""
    findings = {
        "logs": str(log_findings or ""),
        "issues": str(issue_findings or ""),
        "runbooks": str(doc_findings or ""),
    }
    return [
        source
        for source, pattern in _SOURCE_CITATIONS.items()
        if pattern.search(findings[source])
    ]
