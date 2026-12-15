"""Deterministic check that a claimed trigger is visible in incident-time logs.

The verifier names a root-cause trigger (for example "deploy v2.14.0 reduced
maximumPoolSize 40 -> 8") and cites the log lines that show it. Past issues and
runbooks describe earlier or generic failures, so they cannot show what
happened in this incident. A trigger is grounded only when at least one
distinctive term from it (a term that does not merely repeat the incident
description) appears in a retrieved log line that the verifier cited.

This catches the failure seen in live runs where a past issue's cause ("Redis
was OOM-killed") was presented as this incident's cause although the incident
logs only showed the symptom ("connection refused"). It cannot prove that the
trigger is correct; it proves that the trigger is at least observed in this
incident's evidence rather than borrowed from precedent.
"""

import re

from citations import extract_citations

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._:/-]*[a-z0-9]|[a-z0-9]", re.IGNORECASE)
_STOPWORDS = {
    "the", "and", "for", "with", "was", "were", "are", "is", "be", "been", "being", "due",
    "caused", "cause", "causes", "causing", "root", "because", "after", "before", "during",
    "which", "that", "this", "these", "those", "from", "into", "onto", "has", "had", "have",
    "its", "led", "leading", "lead", "resulting", "result", "results", "issue", "incident",
    "failure", "failures", "failed", "failing", "error", "errors", "problem", "problems",
    "service", "services", "application", "app", "request", "requests", "likely", "most",
    "high", "low", "medium", "confidence", "trigger", "triggered", "specific", "mechanism",
    "than", "then", "when", "while", "over", "under", "not", "all", "new", "also", "more",
    "less", "via", "per", "our", "their", "there", "here", "some", "any", "can", "could",
    "would", "should", "did", "does", "doing", "made", "make", "making", "between", "within",
    "too", "very", "only", "same", "other", "such", "about", "around", "since", "until",
}


def _terms(text: str) -> set[str]:
    terms = set()
    for token in _TOKEN_RE.findall((text or "").lower()):
        terms.add(token)
        # Hyphenated or dotted words also count by their parts: "oom-killed" -> "oom", "killed".
        for part in re.split(r"[-._:/]", token):
            if part:
                terms.add(part)
    return terms


def distinctive_terms(trigger: str, incident: str) -> list[str]:
    """Terms of the trigger that are informative and not copied from the incident."""
    incident_terms = _terms(incident)
    out = []
    for term in sorted(_terms(trigger)):
        if term in _STOPWORDS or term in incident_terms:
            continue
        has_digit = any(ch.isdigit() for ch in term)
        if not has_digit and len(term) < 3:
            continue
        if term.isdigit() and len(term) < 2:
            # Single digits occur in almost every log line and prove nothing.
            continue
        out.append(term)
    return out


def log_lines_for(citations: list[str], log_findings: str) -> list[str]:
    """Text of the retrieved log lines that carry any of the given citations."""
    wanted = {pair for pair in extract_citations(" ".join(citations)) if pair[0] == "log"}
    lines = []
    for line in (log_findings or "").splitlines():
        if wanted & set(extract_citations(line)):
            lines.append(line)
    return lines


def check_trigger_grounding(trigger: str, trigger_citations: list[str], incident: str, log_findings: str) -> dict:
    """Return {"grounded": bool, "reason": str, "matched_terms": [...]}."""
    if not (trigger or "").strip():
        return {"grounded": False, "reason": "the verifier did not name a specific trigger", "matched_terms": []}
    lines = log_lines_for(trigger_citations or [], log_findings)
    if not lines:
        return {
            "grounded": False,
            "reason": "the trigger is not supported by any cited incident-time log line",
            "matched_terms": [],
        }
    terms = distinctive_terms(trigger, incident)
    if not terms:
        return {
            "grounded": False,
            "reason": "the trigger only restates the reported symptoms",
            "matched_terms": [],
        }
    text = " ".join(lines).lower()
    line_tokens = _terms(text)
    matched = [term for term in terms if _observed(term, text, line_tokens)]
    if not matched:
        return {
            "grounded": False,
            "reason": (
                "no distinctive part of the trigger appears in the cited log lines "
                f"(looked for: {', '.join(terms[:8])})"
            ),
            "matched_terms": [],
        }
    # One shared word is not enough: "Redis cache crashed due to OOM" shares "cache"
    # with a symptom line ("connection refused to redis cache") while its actual
    # claim (crash, OOM) is absent. Most of the trigger must be observed.
    if len(matched) / len(terms) < MIN_TERM_COVERAGE:
        missing = [term for term in terms if term not in matched]
        return {
            "grounded": False,
            "reason": (
                "most of the trigger does not appear in the cited log lines "
                f"(found: {', '.join(matched[:5])}; missing: {', '.join(missing[:5])})"
            ),
            "matched_terms": matched,
        }
    return {"grounded": True, "reason": "", "matched_terms": matched}


MIN_TERM_COVERAGE = 0.5
_STEM_CHARS = 6


def _observed(term: str, text: str, line_tokens: set[str]) -> bool:
    """Whether a trigger term appears in the cited log text."""
    if any(ch.isdigit() for ch in term):
        # Numbers and versions must match a whole token: "40" must not match "1400".
        return term in line_tokens
    if term in text:
        return True
    # A shared stem tolerates inflection ("retransmits" vs "tcp_retransmit_rate").
    return len(term) > _STEM_CHARS and term[:_STEM_CHARS] in text
