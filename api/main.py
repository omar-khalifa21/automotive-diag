from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from agent.diagnostic_agent import DiagnosticAgent
from agent.tools import ensure_database, resolve_db_path, rows_to_obd_codes, search_codes
from schemas.models import DiagnosticReport, DiagnosticRequest, HealthResponse, SearchResponse


app = FastAPI(
    title="Automotive Diagnostic Assistant",
    version="0.1.0",
    description="POC ReAct agent for mapping vehicle fault descriptions to OBD-II diagnostic reports.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://127.0.0.1:8501"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

diagnostic_agent = DiagnosticAgent()


@app.on_event("startup")
def startup() -> None:
    ensure_database()


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    db_path = resolve_db_path()
    db_ready = Path(db_path).exists()
    return HealthResponse(
        status="ok" if db_ready else "degraded",
        service="automotive-diagnostic-assistant",
        database_path=str(db_path),
        database_ready=db_ready,
    )


@app.get("/codes/search", response_model=SearchResponse)
def search_obd_codes(q: str = Query(..., min_length=1, max_length=500)) -> SearchResponse:
    try:
        rows = search_codes(query=q, limit=15, min_score=0.08)
        return SearchResponse(query=q, results=rows_to_obd_codes(rows, limit=15))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Code search failed: {type(exc).__name__}") from exc


@app.post("/diagnose", response_model=DiagnosticReport)
def diagnose(request: DiagnosticRequest) -> DiagnosticReport:
    try:
        return diagnostic_agent.diagnose(request.fault_description)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Diagnosis failed: {type(exc).__name__}") from exc
