"""Deterministic citation extraction and validation.

Every evidence item returned by the retrieval tools carries a provenance tag such
as ``[log: service-auth.log:101]``, ``[issue: #41]`` or
``[runbook: db-timeout.md#pool-tuning]``. A citation in a model-written report
or verifier response is only trusted when the same identifier was actually
retrieved during the investigation. This module performs that check without an
LLM, so a fabricated or mistyped identifier cannot pass as evidence.
"""

import re

SOURCE_TYPES = ("log", "issue", "runbook")
_CITATION_RE = re.compile(r"\[\s*(log|issue|runbook)\s*:\s*([^\]]+?)\s*\]", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s*[,;]\s*")


def _normalize(kind: str, identifier: str) -> tuple[str, str]:
    kind = kind.lower()
    identifier = re.sub(r"\s+", "", identifier).lower()
    if kind == "issue":
        identifier = identifier.lstrip("#")
    return kind, identifier


def _display(kind: str, identifier: str) -> str:
    return f"[issue: #{identifier}]" if kind == "issue" else f"[{kind}: {identifier}]"


def extract_citations(text: str) -> list[tuple[str, str]]:
    """Return normalized ``(kind, identifier)`` pairs in first-seen order.

    A bracket that lists several identifiers, such as ``[issue: #41, #42]``, is
    split into separate citations.
    """
    seen: set[tuple[str, str]] = set()
    ordered: list[tuple[str, str]] = []
    for kind, raw in _CITATION_RE.findall(text or ""):
        for part in _SPLIT_RE.split(raw):
            if not part:
                continue
            key = _normalize(kind, part)
            if key not in seen:
                seen.add(key)
                ordered.append(key)
    return ordered


def format_citations(pairs: list[tuple[str, str]]) -> list[str]:
    return [_display(kind, identifier) for kind, identifier in pairs]


def _matches(citation: tuple[str, str], retrieved: set[tuple[str, str]]) -> bool:
    if citation in retrieved:
        return True
    kind, identifier = citation
    if kind == "runbook" and "#" not in identifier:
        # A file-level runbook citation refers to a retrieved document, even
        # though it is less precise than a heading-level citation.
        return any(k == "runbook" and r.split("#", 1)[0] == identifier for k, r in retrieved)
    return False


def validate_citations(text: str, evidence_texts: list[str]) -> dict:
    """Check every citation in ``text`` against identifiers present in evidence."""
    retrieved_pairs = extract_citations("\n".join(evidence_texts))
    retrieved = set(retrieved_pairs)
    cited = extract_citations(text)
    valid = [c for c in cited if _matches(c, retrieved)]
    invalid = [c for c in cited if not _matches(c, retrieved)]
    return {
        "cited": format_citations(cited),
        "valid": format_citations(valid),
        "invalid": format_citations(invalid),
        "retrieved": format_citations(retrieved_pairs),
        "valid_source_types": sorted({kind for kind, _ in valid}),
        "validity": round(len(valid) / len(cited), 4) if cited else None,
    }
