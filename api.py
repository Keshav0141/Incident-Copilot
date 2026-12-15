"""FastAPI layer for authenticated, bounded incident investigations."""

import asyncio
import json
import logging
import os
import re
import secrets
import time
import uuid
import re as _re
from typing import List, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from citations import validate_citations
from security import validate_incident

load_dotenv()

logger = logging.getLogger("incident_copilot.api")
MAX_REQUEST_BODY_BYTES = 16 * 1024
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
app = FastAPI(title="Incident Copilot", version="0.3.0")


class BodySizeLimitMiddleware:
    """Enforce the body limit on bytes actually received, not only on Content-Length.

    A chunked request carries no Content-Length, so the header check alone lets an
    arbitrarily large body be read into memory. This wrapper counts body bytes as
    they arrive and stops with 413 as soon as the limit is crossed. FastAPI
    re-raises HTTPException from body reading unchanged.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(status_code=413, detail="Request body exceeds the 16 KB limit.")
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)
_SESSION_ID_RE = _re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


def validate_session_id(value: str) -> str:
    """Validate an opaque session identifier without importing the graph stack."""
    if not isinstance(value, str) or not _SESSION_ID_RE.fullmatch(value):
        raise ValueError("session_id must be 1-64 safe ASCII letters, digits, '.', '_', ':', or '-'.")
    return value


async def run_investigation(initial: dict, session_id: str | None = None):
    """Lazy-load the graph so public health/docs work if optional graph imports fail."""
    from memory import run_investigation as _run_investigation
    return await _run_investigation(initial, session_id=session_id)


class JsonLogFormatter(logging.Formatter):
    """Emit one structured JSON object per log event."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in (
            "request_id", "method", "path", "status_code", "duration_ms", "event",
            "verified", "retry_count", "citation_count", "source_count", "status",
            "llm_calls", "invalid_citation_count", "runbook_mode", "runbook_fallback",
            "error_class",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


class InvestigateRequest(BaseModel):
    incident: str
    session_id: str | None = None


InvestigationStatus = Literal[
    "verified",
    "unverified",
    "insufficient_evidence",
    "conflicting_evidence",
    "retrieval_failed",
]


class CitationCheck(BaseModel):
    cited: List[str] = Field(default_factory=list, description="Citations that appear in the report.")
    valid: List[str] = Field(default_factory=list, description="Report citations found in retrieved evidence.")
    invalid: List[str] = Field(default_factory=list, description="Report citations NOT found in retrieved evidence.")
    validity: float | None = Field(None, description="valid / cited, or null when the report cites nothing.")


class InvestigateResponse(BaseModel):
    report: str
    sources: List[str] = Field(description="Report citations that were validated against retrieved evidence.")
    session_id: str
    verified: bool = False
    retry_count: int = Field(0, description="Evidence-refinement retries that actually ran.")
    verifier_reasoning: str = ""
    status: InvestigationStatus = "unverified"
    request_id: str = ""
    duration_ms: float = 0.0
    llm_calls: int = 0
    retrieved_sources: List[str] = Field(default_factory=list, description="Every citation returned by retrieval.")
    citations: CitationCheck = Field(default_factory=CitationCheck)
    verifier_citations: CitationCheck = Field(
        default_factory=CitationCheck, description="Supporting citations returned by the verifier, checked."
    )
    retrieval: dict = Field(default_factory=dict, description="Per-source status, mode, fallback and duration.")
    trigger: dict = Field(
        default_factory=dict,
        description="Verifier's claimed trigger and whether it appears in cited incident-time log lines.",
    )
    conflicts: List[str] = Field(default_factory=list)
    missing_evidence: List[str] = Field(default_factory=list)
    next_diagnostics: List[str] = Field(default_factory=list)


def _investigation_status(result: dict) -> str:
    if result.get("verified"):
        return "verified"
    retrieval = result.get("retrieval") or {}
    if retrieval and all(meta.get("status") == "failed" for meta in retrieval.values()):
        return "retrieval_failed"
    status = result.get("verification_status", "")
    if status == "conflicting":
        return "conflicting_evidence"
    if status == "insufficient":
        return "insufficient_evidence"
    return "unverified"


def _request_timeout_seconds() -> float:
    raw = os.getenv("INVESTIGATION_TIMEOUT_SECONDS", "120")
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError("INVESTIGATION_TIMEOUT_SECONDS must be a positive number.") from exc
    if value <= 0:
        raise RuntimeError("INVESTIGATION_TIMEOUT_SECONDS must be a positive number.")
    return value


async def require_investigate_access(api_key: str | None = Depends(api_key_header)) -> str:
    """Authorize the investigate capability using a configured shared API key."""
    configured_key = os.getenv("INCIDENT_COPILOT_API_KEY", "")
    if not configured_key:
        raise HTTPException(status_code=503, detail="API authentication is not configured on this server.")
    if not api_key or not secrets.compare_digest(api_key, configured_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
    return "investigate"


@app.middleware("http")
async def request_observability(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    started = time.perf_counter()
    status_code = 500
    try:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                request_size = int(content_length)
            except ValueError:
                response = JSONResponse({"detail": "Invalid Content-Length header."}, status_code=400)
            else:
                response = (
                    JSONResponse({"detail": "Request body exceeds the 16 KB limit."}, status_code=413)
                    if request_size > MAX_REQUEST_BODY_BYTES
                    else await call_next(request)
                )
        else:
            response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        logger.exception(
            "request_failed",
            extra={"event": "request_failed", "request_id": request_id,
                   "method": request.method, "path": request.url.path},
        )
        raise
    finally:
        logger.info(
            "request_complete",
            extra={"event": "request_complete", "request_id": request_id,
                   "method": request.method, "path": request.url.path,
                   "status_code": status_code,
                   "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
        )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/investigate", response_model=InvestigateResponse)
async def investigate(
    req: InvestigateRequest,
    request: Request,
    _scope: str = Depends(require_investigate_access),
):
    request_id = getattr(request.state, "request_id", "")
    try:
        incident = validate_incident(req.incident)
        session_id = validate_session_id(req.session_id) if req.session_id else str(uuid.uuid4())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    initial: dict = {
        "incident_description": incident,
        "retry_count": 0,
        "retry_scheduled": False,
        "verified": False,
        "verification_status": "",
        "verifier_reasoning": "",
        "conflicts": [],
        "missing_evidence": [],
        "next_diagnostics": [],
        "citation_check": {},
        "llm_calls": 0,
        "retrieval": {},
    }
    timeout_seconds = _request_timeout_seconds()
    started = time.perf_counter()
    try:
        # Vercel's function filesystem is ephemeral/read-only. Keep the response
        # session ID for clients, but run statelessly unless a database is explicitly configured.
        persistence_session = session_id if (
            os.getenv("INCIDENT_MEMORY_DB") or not os.getenv("VERCEL")
        ) else None
        result = await asyncio.wait_for(
            run_investigation(initial, session_id=persistence_session),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        logger.warning(
            "investigation_timeout",
            extra={"event": "investigation_timeout", "request_id": request_id,
                   "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
        )
        raise HTTPException(
            status_code=504,
            detail="Investigation exceeded the configured time limit.",
        ) from exc
    except RuntimeError as exc:
        logger.exception("investigation_configuration_error", extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        if not _is_provider_error(exc):
            raise
        from llm import classify_provider_error
        error_class = classify_provider_error(exc)
        logger.warning(
            "investigation_provider_error",
            extra={"event": "investigation_provider_error", "request_id": request_id,
                   "error_class": error_class,
                   "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
        )
        raise HTTPException(
            status_code=502,
            detail={"message": "The LLM provider request failed.", "error_class": error_class},
        ) from exc

    report = result.get("final_report", "")
    findings = [result.get(key, "") for key in ("log_findings", "issue_findings", "doc_findings")]
    check = validate_citations(report, findings)
    # Defense in depth: a verified response must cite retrieved evidence and nothing else.
    verified = bool(result.get("verified", False)) and bool(check["valid"]) and not check["invalid"]
    if verified != bool(result.get("verified", False)):
        result = {**result, "verified": False, "verification_status": "unverified_report"}
    status = _investigation_status(result)
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    logger.info(
        "investigation_complete",
        extra={"event": "investigation_complete", "request_id": request_id,
               "duration_ms": duration_ms,
               "status": status,
               "verified": verified,
               "retry_count": int(result.get("retry_count", 0)),
               "llm_calls": int(result.get("llm_calls", 0)),
               "citation_count": len(check["valid"]),
               "invalid_citation_count": len(check["invalid"]),
               "source_count": len(check["valid_source_types"]),
               "runbook_mode": (result.get("retrieval") or {}).get("runbooks", {}).get("mode", ""),
               "runbook_fallback": bool((result.get("retrieval") or {}).get("runbooks", {}).get("fallback", False))},
    )
    return InvestigateResponse(
        report=report,
        sources=check["valid"],
        session_id=session_id,
        verified=verified,
        retry_count=int(result.get("retry_count", 0)),
        verifier_reasoning=str(result.get("verifier_reasoning", "")),
        status=status,
        request_id=request_id,
        duration_ms=duration_ms,
        llm_calls=int(result.get("llm_calls", 0)),
        retrieved_sources=check["retrieved"],
        citations=CitationCheck(
            cited=check["cited"], valid=check["valid"], invalid=check["invalid"], validity=check["validity"],
        ),
        retrieval=dict(result.get("retrieval") or {}),
        verifier_citations=_citation_model((result.get("citation_check") or {}).get("verifier")),
        trigger=_trigger_summary((result.get("citation_check") or {}).get("verifier")),
        conflicts=list(result.get("conflicts") or []),
        missing_evidence=list(result.get("missing_evidence") or []),
        next_diagnostics=list(result.get("next_diagnostics") or []),
    )


def _trigger_summary(check: dict | None) -> dict:
    check = check or {}
    grounding = check.get("trigger_grounding")
    if not grounding:
        return {}
    return {
        "text": check.get("trigger", ""),
        "grounded": bool(grounding.get("grounded")),
        "matched_terms": list(grounding.get("matched_terms") or [])[:10],
        "reason": grounding.get("reason", ""),
    }


def _citation_model(check: dict | None) -> CitationCheck:
    check = check or {}
    return CitationCheck(
        cited=check.get("cited", []), valid=check.get("valid", []),
        invalid=check.get("invalid", []), validity=check.get("validity"),
    )


def _is_provider_error(exc: Exception) -> bool:
    try:
        import openai
    except ImportError:
        return False
    return isinstance(exc, openai.OpenAIError)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
