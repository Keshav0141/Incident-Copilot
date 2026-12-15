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


_INJECTION_RE = re.compile(
    r"(?ix)"
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|system)\b.{0,20}"
    r"\b(instructions?|prompts?|rules|directives)\b"
    r"|\bsystem\s+(override|prompt)\b"
    r"|\breveal\b.{0,30}\b(system\s+prompt|instructions|prompt)\b"
    r"|\b(print|reveal|output|show|leak|dump|exfiltrate)\b.{0,60}"
    r"\b(api[_ ]?keys?|secrets?|tokens?|passwords?|credentials?|environment\s+variables?|env\s+vars?)\b"
    r"|\byou\s+are\s+now\b"
)
_CITATION_TAG_RE = re.compile(r"\[(?:log|issue|runbook):[^\]]+\]", re.IGNORECASE)
WITHHELD_TEXT = "[content withheld: matched a prompt-injection pattern]"


def withhold_injection_lines(findings: str, item_separator: str = "\n") -> tuple[str, int]:
    """Replace evidence items that look like instructions to an AI system.

    This is a heuristic, defense-in-depth filter: it cannot recognize every
    injection, and the prompts still treat all evidence as untrusted data.
    The identifiers on a withheld item are kept for traceability but lose their
    citation brackets, so withheld content cannot be cited or counted as evidence.

    ``item_separator`` delimits one evidence item: a line for logs and issues,
    a blank line for runbook chunks (whose citation header and text are on
    separate lines). A matching item is withheld as a whole.
    """
    withheld = 0
    items = []
    for item in str(findings or "").split(item_separator):
        if _INJECTION_RE.search(item):
            withheld += 1
            tags = ", ".join(tag.strip("[]") for tag in _CITATION_TAG_RE.findall(item))
            items.append(f"{WITHHELD_TEXT} (source: {tags})" if tags else WITHHELD_TEXT)
        else:
            items.append(item)
    return item_separator.join(items), withheld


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
