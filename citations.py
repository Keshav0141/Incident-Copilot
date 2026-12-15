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
# Some models (gpt-oss among them) emit full-width brackets: 【log: a.log:1】.
_CITATION_RE = re.compile(r"[\[【]\s*(log|issue|runbook)\s*:\s*([^\]】]+?)\s*[\]】]", re.IGNORECASE)
_FULLWIDTH_RE = re.compile(r"【\s*(log|issue|runbook)\s*:\s*([^】]+?)\s*】", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s*[,;]\s*")
_PART_PREFIX_RE = re.compile(r"^\s*(log|issue|runbook)\s*:\s*(.+)$", re.IGNORECASE)


def normalize_brackets(text: str) -> str:
    """Rewrite full-width citation brackets to the standard [kind: id] form."""
    return _FULLWIDTH_RE.sub(lambda m: f"[{m.group(1).lower()}: {m.group(2)}]", text or "")


def _normalize(kind: str, identifier: str) -> tuple[str, str]:
    kind = kind.lower()
    identifier = re.sub(r"\s+", "", identifier).lower()
    if kind == "issue":
        # The identifier of an issue is its number; trailing words such as
        # "#301 resolution" are annotation. A non-numeric id is kept as-is and fails.
        number = re.match(r"#?(\d+)", identifier)
        identifier = number.group(1) if number else identifier.lstrip("#")
    return kind, identifier


def _display(kind: str, identifier: str) -> str:
    return f"[issue: #{identifier}]" if kind == "issue" else f"[{kind}: {identifier}]"


def extract_citations(text: str) -> list[tuple[str, str]]:
    """Return normalized ``(kind, identifier)`` pairs in first-seen order.

    A bracket that lists several identifiers, such as ``[issue: #41, #42]`` or
    ``[log: a.log:1, log: a.log:2; issue: #7]``, is split into separate citations;
    a part that repeats or changes the source-type prefix uses that prefix.
    """
    seen: set[tuple[str, str]] = set()
    ordered: list[tuple[str, str]] = []
    for kind, raw in _CITATION_RE.findall(text or ""):
        for part in _SPLIT_RE.split(raw):
            if not part:
                continue
            part_kind = kind
            prefixed = _PART_PREFIX_RE.match(part)
            if prefixed:
                part_kind, part = prefixed.group(1), prefixed.group(2)
            key = _normalize(part_kind, part)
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
