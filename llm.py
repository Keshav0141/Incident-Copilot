"""Shared LLM helper: ChatOpenAI pointed at OpenCode Zen with 429 retry + optional mock mode."""

import json
import logging
import os
import random
import re
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ZEN_BASE_URL = "https://opencode.ai/zen/v1"
DEFAULT_MODEL = "mimo-v2.5-free"
GO_BASE_URL = "https://opencode.ai/zen/go/v1"
GO_DEFAULT_MODEL = "mimo-v2.5"
metrics_logger = logging.getLogger("incident_copilot.metrics")


class _MockResponse:
    def __init__(self, content: str):
        self.content = content


class _MockLLM:
    """Deterministic mock LLM keyed off prompt content.

    Used when LLM_MODE=mock or when Zen free tier is rate-limited,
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
            has_log = ("[log:" in prompt) or ("service-" in lower and ".log" in lower)
            has_issue = ("[issue:" in prompt) or ("#41" in prompt or "#42" in prompt)
            has_runbook = ("[runbook:" in prompt) or (".md" in lower and "runbook" in lower)
            evidence_markers = sum([has_log, has_issue, has_runbook])
            no_findings = prompt.lower().count("no log") + prompt.lower().count("no issue") + prompt.lower().count("no runbook")
            if evidence_markers >= 2 and no_findings < 2:
                return _MockResponse(
                    json.dumps(
                        {
                            "verified": True,
                            "reasoning": "Evidence is corroborated across at least 2 independent sources (logs + issues/runbooks) with matching error signatures.",
                        }
                    )
                )
            else:
                return _MockResponse(
                    json.dumps(
                        {
                            "verified": False,
                            "reasoning": "Only one source type has matching evidence; need additional corroboration from a second independent source.",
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
    """Return ChatOpenAI pointed at the configured provider, or mock.

    Priority: LLM_MODE=mock > LLM_PROVIDER (go|zen, default zen).
    """
    if os.getenv("LLM_MODE", "").lower() == "mock":
        return _MOCK_INSTANCE

    provider = os.getenv("LLM_PROVIDER", "zen").lower()

    if provider == "go":
        api_key = os.getenv("OPENCODE_GO_API_KEY", "")
        if not api_key:
            raise RuntimeError("OPENCODE_GO_API_KEY is required when LLM_PROVIDER=go; set LLM_MODE=mock explicitly for local mock execution.")
        base_url = os.getenv("OPENCODE_GO_BASE_URL", GO_BASE_URL)
        model = os.getenv("GO_MODEL_ID", GO_DEFAULT_MODEL) or GO_DEFAULT_MODEL
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise SystemExit(f"langchain-openai not installed: {exc}") from exc
        return ChatOpenAI(
            base_url=base_url,
            api_key=api_key,
            model=model,
            temperature=0,
            timeout=_provider_timeout(),
            max_retries=0,
        )

    if provider != "zen":
        raise RuntimeError(f"Unsupported LLM_PROVIDER={provider!r}; configure LLM_PROVIDER=zen or set LLM_MODE=mock.")

    # Zen is the supported live provider.
    api_key = os.getenv("OPENCODE_ZEN_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENCODE_ZEN_API_KEY is required when LLM_PROVIDER=zen; set LLM_MODE=mock explicitly for local mock execution.")

    configured_model = os.getenv("ZEN_MODEL_ID")
    if configured_model == "":
        raise RuntimeError("ZEN_MODEL_ID must not be empty.")
    model = configured_model or DEFAULT_MODEL
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as exc:
        raise SystemExit(f"langchain-openai not installed: {exc}") from exc

    return ChatOpenAI(
        base_url=ZEN_BASE_URL,
        api_key=api_key,
        model=model,
        temperature=0,
        timeout=_provider_timeout(),
        max_retries=0,  # retries are handled in invoke_llm
    )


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


def invoke_llm(llm, prompt) -> str:
    """Invoke with bounded exponential backoff for transient provider failures."""
    attempts = max(1, min(int(os.getenv("LLM_MAX_ATTEMPTS", "3")), 5))
    base_delay = max(0.0, float(os.getenv("LLM_RETRY_BASE_SECONDS", "1")))
    started = time.perf_counter()
    for attempt in range(attempts):
        try:
            result = llm.invoke(prompt)
            content = getattr(result, "content", str(result))
            metrics_logger.info(
                "llm_complete provider=%s duration_ms=%.2f attempts=%d failed=false",
                "mock" if os.getenv("LLM_MODE", "").lower() == "mock" else os.getenv("LLM_PROVIDER", "zen"),
                (time.perf_counter() - started) * 1000,
                attempt + 1,
            )
            return content if isinstance(content, str) else str(content)
        except Exception as exc:
            if not _is_retryable(exc) or attempt == attempts - 1:
                metrics_logger.warning(
                    "llm_complete provider=%s duration_ms=%.2f attempts=%d failed=true error_type=%s",
                    "mock" if os.getenv("LLM_MODE", "").lower() == "mock" else os.getenv("LLM_PROVIDER", "zen"),
                    (time.perf_counter() - started) * 1000,
                    attempt + 1,
                    type(exc).__name__,
                )
                raise
            delay = min(base_delay * (2 ** attempt), 8.0) * random.uniform(0.8, 1.2)
            print(
                f"Transient LLM provider error ({attempt + 1}/{attempts}); "
                f"retrying in {delay:.2f}s."
            )
            time.sleep(delay)
    raise RuntimeError("LLM invocation exhausted retries without a result.")
