"""FastAPI layer: POST /investigate {"incident": str} -> {"report": str, "sources": [...]}."""

import re
from typing import List

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel
from fastapi import HTTPException

from security import validate_incident

load_dotenv()

from graph.build_graph import build_graph

app = FastAPI(title="Incident Copilot", version="0.1.0")


class InvestigateRequest(BaseModel):
    incident: str


class InvestigateResponse(BaseModel):
    report: str
    sources: List[str]


def _extract_sources(report: str, findings_text: str = "") -> List[str]:
    cits = re.findall(r"\[(?:log|issue|runbook):[^\]]+\]", report + "\n" + findings_text)
    seen: set[str] = set()
    uniq: List[str] = []
    for c in cits:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/investigate", response_model=InvestigateResponse)
async def investigate(req: InvestigateRequest):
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
    result = await graph.ainvoke(initial)
    report = result.get("final_report", "")
    # Collect sources from report + raw findings
    findings_blob = "\n".join(
        result.get(k, "") for k in ("log_findings", "issue_findings", "doc_findings")
    )
    sources = _extract_sources(report, findings_blob)
    return InvestigateResponse(report=report, sources=sources)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
