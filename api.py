"""FastAPI layer for authenticated, bounded incident investigations."""

import asyncio
import json
import logging
import os
import re
import secrets
import time
import uuid
from typing import List

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from security import validate_incident

load_dotenv()

from graph.build_graph import build_graph

logger = logging.getLogger("incident_copilot.api")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

app = FastAPI(title="Incident Copilot", version="0.2.0")


class JsonLogFormatter(logging.Formatter):
    """Emit one structured JSON object per log event."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("request_id", "method", "path", "status_code", "duration_ms", "event"):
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


class InvestigateResponse(BaseModel):
    report: str
    sources: List[str]


def _extract_sources(report: str, findings_text: str = "") -> List[str]:
    cits = re.findall(r"\\[(?:log|issue|runbook):[^\\]]+\\]", report + "\\n" + findings_text)
    seen: set[str] = set()
    uniq: List[str] = []
    for citation in cits:
        if citation not in seen:
            seen.add(citation)
            uniq.append(citation)
    return uniq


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
        raise HTTPException(
            status_code=503,
            detail="API authentication is not configured on this server.",
        )
    if not api_key or not secrets.compare_digest(api_key, configured_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
    # The configured key grants only the investigate capability exposed by this API.
    return "investigate"


@app.middleware("http")
async def request_observability(request: Request, call_next):
    request_id = str(uuid.uuid4())
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        logger.exception(
            "request_failed",
            extra={
                "event": "request_failed",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
            },
        )
        raise
    finally:
        logger.info(
            "request_complete",
            extra={
                "event": "request_complete",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )


@app.get("/health")
def health():
    # Deliberately reveals process health only, not secrets or provider configuration.
    return {"status": "ok"}


@app.post("/investigate", response_model=InvestigateResponse)
async def investigate(
    req: InvestigateRequest,
    _scope: str = Depends(require_investigate_access),
):
    try:
        incident = validate_incident(req.incident)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    graph = build_graph()
    initial: dict = {
        "incident_description": incident,
        "retry_count": 0,
        "verified": False,
        "verifier_reasoning": "",
    }
    timeout_seconds = _request_timeout_seconds()
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            graph.ainvoke(initial),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        logger.warning(
            "investigation_timeout",
            extra={"event": "investigation_timeout", "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
        )
        raise HTTPException(
            status_code=504,
            detail="Investigation exceeded the configured time limit.",
        ) from exc

    report = result.get("final_report", "")
    findings_blob = "\\n".join(
        result.get(key, "") for key in ("log_findings", "issue_findings", "doc_findings")
    )
    sources = _extract_sources(report, findings_blob)
    logger.info(
        "investigation_complete",
        extra={
            "event": "investigation_complete",
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        },
    )
    return InvestigateResponse(report=report, sources=sources)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
