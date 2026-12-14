"""Shared LLM helper with provider timeouts, bounded retries, and mock mode."""

import json
import os
import random
import re
import time

from dotenv import load_dotenv

load_dotenv()

ZEN_BASE_URL = "https://opencode.ai/zen/v1"
DEFAULT_MODEL = "mimo-v2.5-free"
GO_BASE_URL = "https://opencode.ai/zen/go/v1"
GO_DEFAULT_MODEL = "mimo-v2.5"


class _MockResponse:
    def __init__(self, content: str):
        self.content = content


class _MockLLM:
    """Deterministic mock LLM keyed off prompt content."""

    def invoke(self, messages):
        if isinstance(messages, list):
            parts = []
            for message in messages:
                if hasattr(message, "content"):
                    parts.append(str(message.content))
                elif isinstance(message, dict) and "content" in message:
                    parts.append(str(message["content"]))
                else:
                    parts.append(str(message))
            prompt = "\n".join(parts)
        else:
            prompt = str(messages)
        lower = prompt.lower()

        if "you are the planner" in lower:
            incident = _extract_incident(prompt)
            raw = incident.strip()[:160] if incident else "timeout connection refused OOM NullPointer"
            payload = {
                "logs": _keywords_for_source(raw, "logs"),
                "github": _keywords_for_source(raw, "github"),
                "docs": _keywords_for_source(raw, "docs"),
                "plan": "Search logs for error signatures, GitHub for past incidents, and runbooks for remediation.",
            }
            return _MockResponse(json.dumps(payload))

        if "you are the final report writer" in lower:
            log_cites = re.findall(r"\[log:\s*([^\]]+)\]", prompt)
            issue_cites = re.findall(r"\[issue:\s*#?(\d+)\]", prompt)
            rb_cites = re.findall(r"\[runbook:\s*([^\]]+)\]", prompt)
            log_part = f"[log: {log_cites[0]}]" if log_cites else "[log: service-payments.log:142]"
            issue_part = f"[issue: #{issue_cites[0]}]" if issue_cites else "[issue: #42]"
            rb_part = f"[runbook: {rb_cites[0]}]" if rb_cites else "[runbook: db-timeout.md#retry-policy]"
            cause = _infer_cause(prompt)
            report = (
                f"## Root Cause Summary\n{cause}\n\n## Evidence\n"
                f"- Log evidence {log_part}.\n- Past incident {issue_part}.\n"
                f"- Runbook guidance {rb_part}.\n\n## Suggested Fix\n"
                "Apply the remediation from the cited runbook and past issue. "
                "Verify with health checks and monitor for recurrence.\n\n"
                f"## Sources\n- {log_part}\n- {issue_part}\n- {rb_part}\n"
            )
            return _MockResponse(report)

        if "you are the verifier" in lower:
            has_log = "[log:" in prompt or ("service-" in lower and ".log" in lower)
            has_issue = "[issue:" in prompt or "#41" in prompt or "#42" in prompt
            has_runbook = "[runbook:" in prompt or (".md" in lower and "runbook" in lower)
            evidence_markers = sum((has_log, has_issue, has_runbook))
            no_findings = sum(prompt.lower().count(term) for term in ("no log", "no issue", "no runbook"))
            if evidence_markers >= 2 and no_findings < 2:
                return _MockResponse(json.dumps({
                    "verified": True,
                    "reasoning": "Evidence is corroborated across at least 2 source types.",
                }))
            return _MockResponse(json.dumps({
                "verified": False,
                "reasoning": "Evidence needs corroboration from another source type.",
                "missing_angle": "Try connection timeout, heap space, or NullPointer terms.",
            }))

        return _MockResponse("mock response for unmatched prompt")


def _extract_incident(prompt: str) -> str:
    for marker in ("Incident:", "incident_description:", "incident description:", "INCIDENT:"):
        if marker.lower() in prompt.lower():
            index = prompt.lower().find(marker.lower())
            snippet = prompt[index + len(marker): index + len(marker) + 800]
            snippet = re.split(r"\n\s*\n|Output JSON|Return JSON|Respond with", snippet, flags=re.I)[0]
            return snippet.strip().strip('"').strip("'")
    return prompt[:300]


def _keywords_for_source(raw: str, source: str) -> str:
    raw_low = raw.lower()
    expansions = {
        "timeout": "timeout connection timed out",
        "oom": "OutOfMemory heap space GC overhead",
        "memory": "OutOfMemory heap GC overhead memory",
        "connection refused": "connection refused could not translate host",
        "null": "NullPointer NPE null pointer",
        "auth": "auth login token session redis",
        "payment": "payment stripe gateway charge",
        "order": "order inventory postgres",
        "email": "email smtp notification SES",
        "deadlock": "deadlock lock transaction",
        "postgres": "postgres connection pool HikariPool",
        "redis": "redis connection refused Sentinel session",
    }
    extra = [value for key, value in expansions.items() if key in raw_low]
    return f"{raw[:80]} {' '.join(extra[:2])}".strip() if extra else raw[:80]


def _infer_cause(prompt: str) -> str:
    lower = prompt.lower()
    if "nullpointer" in lower or "null pointer" in lower or "npe" in lower:
        return "Root cause appears to be a NullPointerException from a missing null guard."
    if "outofmemory" in lower or "out of memory" in lower or "heap" in lower or "oom" in lower:
        return "Root cause appears to be memory pressure / OutOfMemoryError."
    if "connection refused" in lower:
        return "Root cause appears to be a connection refusal to a downstream dependency."
    if "deadlock" in lower:
        return "Root cause appears to be a database deadlock from concurrent updates."
    if "timeout" in lower:
        return "Root cause appears to be a downstream timeout leading to cascading failures."
    return "Root cause is corroborated by matching signatures across the cited evidence."


_MOCK_INSTANCE = _MockLLM()


def _provider_timeout() -> float:
    value = float(os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "30"))
    if value <= 0:
        raise ValueError("LLM_REQUEST_TIMEOUT_SECONDS must be positive.")
    return value


def _make_chat_model(base_url: str, api_key: str, model: str):
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0,
        timeout=_provider_timeout(),
        max_retries=0,
    )


def get_llm():
    """Return the configured provider client or the deterministic mock."""
    if os.getenv("LLM_MODE", "").lower() == "mock":
        return _MOCK_INSTANCE

    provider = os.getenv("LLM_PROVIDER", "zen").lower()
    if provider == "go":
        api_key = os.getenv("OPENCODE_GO_API_KEY", "")
        if not api_key:
            print("Warning: OPENCODE_GO_API_KEY not set; using mock LLM.")
            return _MOCK_INSTANCE
        return _make_chat_model(
            os.getenv("OPENCODE_GO_BASE_URL", GO_BASE_URL),
            api_key,
            os.getenv("GO_MODEL_ID", GO_DEFAULT_MODEL) or GO_DEFAULT_MODEL,
        )

    api_key = os.getenv("OPENCODE_ZEN_API_KEY", "")
    if not api_key:
        print("Warning: OPENCODE_ZEN_API_KEY not set; using mock LLM.")
        return _MOCK_INSTANCE
    return _make_chat_model(ZEN_BASE_URL, api_key, os.getenv("ZEN_MODEL_ID", DEFAULT_MODEL))


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is not None and (status == 429 or 500 <= int(status) <= 599):
        return True
    message = str(exc).lower()
    return any(token in message for token in (
        "429", "rate limit", "too many requests", "freeusagelimit",
        "502", "503", "504", "server error", "temporarily unavailable",
        "timed out", "timeout", "connection reset", "connection error",
    ))


def invoke_llm(llm, prompt) -> str:
    """Invoke with bounded exponential backoff for transient provider failures."""
    attempts = max(1, min(int(os.getenv("LLM_MAX_ATTEMPTS", "3")), 5))
    base_delay = max(0.0, float(os.getenv("LLM_RETRY_BASE_SECONDS", "1")))
    for attempt in range(attempts):
        try:
            result = llm.invoke(prompt)
            content = getattr(result, "content", str(result))
            return content if isinstance(content, str) else str(content)
        except Exception as exc:
            if not _is_retryable(exc) or attempt == attempts - 1:
                raise
            delay = min(base_delay * (2 ** attempt), 8.0) * random.uniform(0.8, 1.2)
            print(
                f"Transient LLM provider error ({attempt + 1}/{attempts}); "
                f"retrying in {delay:.2f}s."
            )
            time.sleep(delay)
    raise RuntimeError("LLM invocation exhausted retries without a result.")
