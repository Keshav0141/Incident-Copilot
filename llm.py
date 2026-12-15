"""Shared LLM helper for Groq's OpenAI-compatible API and explicit mock mode."""

import json
import logging
import os
import random
import re
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-20b"
metrics_logger = logging.getLogger("incident_copilot.metrics")


class _MockResponse:
    def __init__(self, content: str):
        self.content = content


class _MockLLM:
    """Deterministic mock LLM keyed off prompt content.

    Used only when LLM_MODE=mock,
    so the pipeline and eval are demoable without network calls.
    """

    def invoke(self, messages):
        # Normalize to a single prompt string
        if isinstance(messages, list):
            parts = []
            for m in messages:
                if hasattr(m, "content"):
                    parts.append(str(m.content))
                elif isinstance(m, dict) and "content" in m:
                    parts.append(str(m["content"]))
                else:
                    parts.append(str(m))
            prompt = "\n".join(parts)
        else:
            prompt = str(messages)
        lower = prompt.lower()

        # Planner — must check before verifier/report since planner prompt also contains incident text
        if "you are the planner" in lower:
            incident = _extract_incident(prompt)
            # Derive sub-queries from incident keywords
            # Use the raw incident as query base for good retrieval hit-rate
            raw = incident.strip()[:160] if incident else "timeout connection refused OOM NullPointer"
            # Build concise keyword queries biased to each source's vocabulary
            logs_q = _keywords_for_source(raw, "logs")
            github_q = _keywords_for_source(raw, "github")
            docs_q = _keywords_for_source(raw, "docs")
            plan_text = "Search logs for error signatures, GitHub for past incidents with similar patterns, and runbooks for remediation guidance."
            payload = {
                "logs": logs_q,
                "github": github_q,
                "docs": docs_q,
                "plan": plan_text,
            }
            return _MockResponse(json.dumps(payload))

        # Report — precise phrase to avoid catching verifier prompts that also contain "root cause"
        if "you are the final report writer" in lower:
            # Only look at the evidence, not at the citation examples in the instructions.
            prompt = prompt.split("Aggregated evidence", 1)[-1]
            log_cites = re.findall(r"\[log:\s*([^\]]+)\]", prompt)
            issue_cites = re.findall(r"\[issue:\s*#?(\d+)\]", prompt)
            rb_cites = re.findall(r"\[runbook:\s*([^\]]+)\]", prompt)
            if not log_cites:
                for tok in re.findall(r"service-[\w-]+\.log:\d+", prompt):
                    log_cites.append(tok)
            if not issue_cites:
                for tok in re.findall(r"#(\d{2})\b", prompt):
                    issue_cites.append(tok)
            if not rb_cites:
                for tok in re.findall(r"([\w-]+\.md(?:#[\w-]+)?)", prompt):
                    rb_cites.append(tok)

            log_part = f"[log: {log_cites[0]}]" if log_cites else "[log: service-payments.log:142]"
            issue_part = f"[issue: #{issue_cites[0]}]" if issue_cites else "[issue: #42]"
            rb_part = f"[runbook: {rb_cites[0]}]" if rb_cites else "[runbook: db-timeout.md#retry-policy]"

            cause = _infer_cause(prompt)
            report = (
                f"## Root Cause Summary\n{cause}\n\n"
                f"## Evidence\n"
                f"- Log evidence shows the error signature in production logs {log_part}.\n"
                f"- Past incident {issue_part} describes the same failure mode and its resolution.\n"
                f"- Runbook guidance {rb_part} documents the recommended fix.\n\n"
                f"## Suggested Fix\n"
                f"Apply the remediation from the cited runbook and past issue: tune connection pools / add retry with backoff, "
                f"or add null guards / increase heap as appropriate. Verify with health checks and monitor for recurrence.\n\n"
                f"## Sources\n- {log_part}\n- {issue_part}\n- {rb_part}\n"
            )
            return _MockResponse(report)

        # Verifier — precise
        if "you are the verifier" in lower:
            prompt = prompt.split("Evidence collected so far", 1)[-1]
            lower = prompt.lower()
            supporting = []
            for pattern in (r"\[log:[^\]]+\]", r"\[issue:[^\]]+\]", r"\[runbook:[^\]]+\]"):
                match = re.search(pattern, prompt, re.IGNORECASE)
                if match:
                    supporting.append(match.group(0))
            no_findings = lower.count("no log") + lower.count("no issue") + lower.count("no runbook")
            first_log = re.search(r"([^\\[\]\"]{0,80})\[log:[^\]]+\]", prompt)
            trigger = first_log.group(1).strip() if first_log else ""
            trigger_citations = [s for s in supporting if s.lower().startswith("[log:")]
            if len(supporting) >= 2 and no_findings < 2:
                return _MockResponse(
                    json.dumps(
                        {
                            "status": "supported",
                            "verified": True,
                            "trigger": trigger,
                            "trigger_citations": trigger_citations,
                            "reasoning": "Evidence is corroborated across at least 2 independent sources (logs + issues/runbooks) with matching error signatures.",
                            "supporting_citations": supporting,
                            "conflicts": [],
                            "missing_evidence": [],
                            "next_diagnostics": [],
                            "missing_angle": "",
                        }
                    )
                )
            return _MockResponse(
                json.dumps(
                    {
                        "status": "insufficient",
                        "verified": False,
                        "reasoning": "Only one source type has matching evidence; need additional corroboration from a second independent source.",
                        "supporting_citations": supporting,
                        "conflicts": [],
                        "missing_evidence": ["A second independent source type that matches the error signature."],
                        "next_diagnostics": ["Search logs and past incidents with alternative error keywords."],
                        "missing_angle": "Try alternative query terms (e.g. timeout -> connection timeout, OOM -> heap space, NPE -> NullPointer) and broaden runbook search.",
                    }
                )
            )

        # Fallback
        return _MockResponse("mock response for unmatched prompt")


def _extract_incident(prompt: str) -> str:
    """Try to pull the incident description out of the prompt."""
    # Look for common markers
    for marker in ["Incident:", "incident_description:", "incident description:", "INCIDENT:"]:
        if marker.lower() in prompt.lower():
            # find the actual marker case-insensitively
            idx = prompt.lower().find(marker.lower())
            snippet = prompt[idx + len(marker) : idx + len(marker) + 800]
            # cut at next section header like \n\n or "Plan" or "Output"
            snippet = re.split(r"\n\s*\n|Output JSON|Return JSON|Respond with", snippet, flags=re.I)[0]
            return snippet.strip().strip('"').strip("'")
    return prompt[:300]


def _keywords_for_source(raw: str, source: str) -> str:
    """Bias the query to each source's vocabulary without losing recall."""
    raw_low = raw.lower()
    # Common keyword expansion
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
    # Pick expansions that match raw
    extra = []
    for k, v in expansions.items():
        if k in raw_low:
            extra.append(v)
    base = raw[:80]
    if extra:
        return f"{base} {' '.join(extra[:2])}".strip()
    return base


def _infer_cause(prompt: str) -> str:
    p = prompt.lower()
    # Check most specific signals first; timeout is generic and appears in many evidence blobs
    if "nullpointer" in p or "null pointer" in p or "npe" in p:
        return "Root cause appears to be a NullPointerException from a missing null guard on a nullable field (e.g. invoice, priceRule, token)."
    if "outofmemory" in p or "out of memory" in p or "heap" in p or "oom" in p:
        return "Root cause appears to be memory pressure / OutOfMemoryError due to undersized heap, unbounded batch, or thread leak."
    if "connection refused" in p:
        return "Root cause appears to be a connection refusal to a downstream dependency (postgres/redis/service), likely due to pool exhaustion, DNS, or the target being down."
    if "deadlock" in p:
        return "Root cause appears to be a database deadlock from inconsistent lock ordering under concurrent updates."
    if "timeout" in p:
        return "Root cause appears to be a downstream timeout (database or external gateway) leading to connection pool exhaustion and cascading failures."
    return "Root cause is corroborated by matching signatures across logs, past issues, and runbook guidance (see evidence)."


_MOCK_INSTANCE = _MockLLM()


def get_llm():
    """Return ChatOpenAI pointed at Groq, or mock only when explicitly requested.

    Priority: LLM_MODE=mock > LLM_PROVIDER (groq, default groq).
    """
    if os.getenv("LLM_MODE", "").lower() == "mock":
        return _MOCK_INSTANCE

    provider = os.getenv("LLM_PROVIDER", "groq").lower()
    if provider != "groq":
        raise RuntimeError(f"Unsupported LLM_PROVIDER={provider!r}; configure LLM_PROVIDER=groq or set LLM_MODE=mock.")

    api_key = os.getenv("GROQ_API_KEY", "")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is required when LLM_PROVIDER=groq; set LLM_MODE=mock explicitly for local mock execution.")

    configured_model = os.getenv("GROQ_MODEL", os.getenv("GROQ_MODEL_ID"))
    if configured_model == "":
        raise RuntimeError("GROQ_MODEL must not be empty.")
    model = configured_model or DEFAULT_MODEL
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as exc:
        raise SystemExit(f"langchain-openai not installed: {exc}") from exc

    return ChatOpenAI(
        base_url=GROQ_BASE_URL,
        api_key=api_key,
        model=model,
        temperature=0,
        timeout=_provider_timeout(),
        max_tokens=_max_output_tokens(),
        max_retries=0,  # retries are handled in invoke_llm
    )


class LLMText(str):
    """Model output text that also records the provider's finish reason."""

    finish_reason: str | None = None


def _max_output_tokens() -> int:
    """Completion budget per call. gpt-oss counts hidden reasoning tokens against it."""
    value = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "4096"))
    if value <= 0:
        raise ValueError("LLM_MAX_OUTPUT_TOKENS must be positive.")
    return value


def _provider_timeout() -> float:
    """Per-request timeout passed to the provider's HTTP client."""
    value = float(os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "30"))
    if value <= 0:
        raise ValueError("LLM_REQUEST_TIMEOUT_SECONDS must be positive.")
    return value


def _is_retryable(exc: Exception) -> bool:
    """Retry only rate limits and transient upstream/network failures."""
    status = getattr(exc, "status_code", None)
    if status is not None and (status == 429 or 500 <= int(status) <= 599):
        return True
    message = str(exc).lower()
    return any(token in message for token in (
        "429", "rate limit", "too many requests", "freeusagelimit",
        "502", "503", "504", "server error", "temporarily unavailable",
        "timed out", "timeout", "connection reset", "connection error",
    ))


def _provider_label() -> str:
    return "mock" if os.getenv("LLM_MODE", "").lower() == "mock" else os.getenv("LLM_PROVIDER", "groq")


def _retry_after_seconds(exc: Exception) -> float | None:
    """Read the provider's Retry-After hint from an HTTP error, if present."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    value = headers.get("retry-after")
    try:
        return max(0.0, float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def classify_provider_error(exc: Exception) -> str:
    """Map a provider exception to a stable, secret-free error class."""
    status = getattr(exc, "status_code", None)
    text = f"{type(exc).__name__} {exc}".lower()
    if status == 401 or "authentication" in text or "unauthorized" in text:
        return "authentication_failure"
    if status == 403 or "permissiondenied" in text or "forbidden" in text:
        return "authorization_failure"
    if status == 429 or "ratelimit" in text or "rate limit" in text or "429" in text:
        return "rate_limit"
    if status == 404 or ("model" in text and ("not found" in text or "unavailable" in text or "decommissioned" in text)):
        return "model_unavailable"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if status is not None and 500 <= int(status) <= 599:
        return "provider_server_error"
    if "connection" in text:
        return "connection_failure"
    return "provider_failure"


def invoke_llm(llm, prompt) -> str:
    """Invoke with bounded exponential backoff for transient provider failures."""
    attempts = max(1, min(int(os.getenv("LLM_MAX_ATTEMPTS", "3")), 5))
    base_delay = max(0.0, float(os.getenv("LLM_RETRY_BASE_SECONDS", "1")))
    started = time.perf_counter()
    for attempt in range(attempts):
        try:
            result = llm.invoke(prompt)
            content = getattr(result, "content", str(result))
            usage = getattr(result, "usage_metadata", None) or {}
            metrics_logger.info(
                "llm_complete provider=%s duration_ms=%.2f attempts=%d failed=false response_chars=%d input_tokens=%s output_tokens=%s",
                _provider_label(),
                (time.perf_counter() - started) * 1000,
                attempt + 1,
                len(content) if isinstance(content, str) else 0,
                usage.get("input_tokens", "na"),
                usage.get("output_tokens", "na"),
            )
            text = LLMText(content if isinstance(content, str) else str(content))
            metadata = getattr(result, "response_metadata", None) or {}
            text.finish_reason = metadata.get("finish_reason")
            if text.finish_reason == "length":
                metrics_logger.warning(
                    "llm_truncated provider=%s output_tokens=%s", _provider_label(),
                    usage.get("output_tokens", "na"),
                )
            return text
        except Exception as exc:
            if not _is_retryable(exc) or attempt == attempts - 1:
                metrics_logger.warning(
                    "llm_complete provider=%s duration_ms=%.2f attempts=%d failed=true error_type=%s error_class=%s",
                    _provider_label(),
                    (time.perf_counter() - started) * 1000,
                    attempt + 1,
                    type(exc).__name__,
                    classify_provider_error(exc),
                )
                raise
            delay = min(base_delay * (2 ** attempt), 8.0) * random.uniform(0.8, 1.2)
            retry_after = _retry_after_seconds(exc)
            if retry_after is not None:
                max_wait = float(os.getenv("LLM_MAX_RETRY_AFTER_SECONDS", "15"))
                if retry_after > max_wait:
                    # Waiting longer than the budget allows only delays the same failure.
                    metrics_logger.warning(
                        "llm_complete provider=%s duration_ms=%.2f attempts=%d failed=true error_type=%s error_class=%s retry_after_s=%.1f",
                        _provider_label(), (time.perf_counter() - started) * 1000, attempt + 1,
                        type(exc).__name__, classify_provider_error(exc), retry_after,
                    )
                    raise
                delay = max(delay, retry_after)
            metrics_logger.warning(
                "llm_retry provider=%s attempt=%d max_attempts=%d delay_s=%.2f error_class=%s",
                _provider_label(), attempt + 1, attempts, delay, classify_provider_error(exc),
            )
            time.sleep(delay)
    raise RuntimeError("LLM invocation exhausted retries without a result.")
