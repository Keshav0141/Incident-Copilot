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
from typing import List

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from security import validate_incident

load_dotenv()

logger = logging.getLogger("incident_copilot.api")
MAX_REQUEST_BODY_BYTES = 16 * 1024
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
app = FastAPI(title="Incident Copilot", version="0.3.0")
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
            "verified", "retry_count", "citation_count", "source_count",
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


class InvestigateResponse(BaseModel):
    report: str
    sources: List[str]
    session_id: str
    verified: bool = False
    retry_count: int = 0
    verifier_reasoning: str = ""


def _extract_sources(report: str, findings_text: str = "") -> List[str]:
    citations = re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", report + "\\n" + findings_text)
    seen: set[str] = set()
    unique: List[str] = []
    for citation in citations:
        if citation not in seen:
            seen.add(citation)
            unique.append(citation)
    return unique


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
async def investigate(req: InvestigateRequest, _scope: str = Depends(require_investigate_access)):
    try:
        incident = validate_incident(req.incident)
        session_id = validate_session_id(req.session_id) if req.session_id else str(uuid.uuid4())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    initial: dict = {
        "incident_description": incident,
        "retry_count": 0,
        "verified": False,
        "verifier_reasoning": "",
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
            extra={"event": "investigation_timeout",
                   "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
        )
        raise HTTPException(
            status_code=504,
            detail="Investigation exceeded the configured time limit.",
        ) from exc
    except RuntimeError as exc:
        logger.exception("investigation_configuration_error")
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    report = result.get("final_report", "")
    findings_blob = "\\n".join(
        result.get(key, "") for key in ("log_findings", "issue_findings", "doc_findings")
    )
    sources = _extract_sources(report, findings_blob)
    logger.info(
        "investigation_complete",
        extra={"event": "investigation_complete",
               "duration_ms": round((time.perf_counter() - started) * 1000, 2),
               "verified": bool(result.get("verified", False)),
               "retry_count": int(result.get("retry_count", 0)),
               "citation_count": len(sources), "source_count": len(set(
                   re.findall(r"\[(log|issue|runbook):", " ".join(sources), re.IGNORECASE)
               ))},
    )
    return InvestigateResponse(
        report=report,
        sources=sources,
        session_id=session_id,
        verified=bool(result.get("verified", False)),
        retry_count=int(result.get("retry_count", 0)),
        verifier_reasoning=str(result.get("verifier_reasoning", "")),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
