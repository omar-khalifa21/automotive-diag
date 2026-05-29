from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


CodeCategory = Literal["Powertrain", "Body", "Chassis", "Network"]
CodeSource = Literal["local_db", "web_search_fallback"]
Severity = Literal["low", "medium", "high", "critical"]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
        use_enum_values=True,
    )


class OBDCode(StrictModel):
    code: str = Field(
        ...,
        pattern=r"^[PBCU][0-3][0-9A-F]{3}$",
        description="SAE diagnostic trouble code.",
    )
    category: CodeCategory
    description: str = Field(..., min_length=3, max_length=240)
    common_causes: list[str] = Field(..., min_length=1, max_length=12)
    severity: Severity
    source: CodeSource
    source_detail: str = Field(..., min_length=3, max_length=180)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.upper()


class ToolCallRecord(StrictModel):
    tool_name: str = Field(..., min_length=3, max_length=80)
    query: str = Field(..., min_length=1, max_length=500)
    result_count: int = Field(..., ge=0, le=25)
    source: str = Field(..., min_length=2, max_length=80)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class DiagnosticRequest(StrictModel):
    fault_description: str = Field(..., min_length=3, max_length=1000)


class DiagnosticReport(StrictModel):
    fault_description: str = Field(..., min_length=3, max_length=1000)
    matched_codes: list[OBDCode] = Field(default_factory=list, max_length=10)
    confidence: float = Field(..., ge=0.0, le=1.0)
    low_confidence_flag: bool
    recommended_actions: list[str] = Field(default_factory=list, max_length=12)
    reflection_iterations: int = Field(..., ge=0, le=3)
    tool_calls_used: list[ToolCallRecord] = Field(default_factory=list, max_length=20)


class SearchResponse(StrictModel):
    query: str = Field(..., min_length=1, max_length=500)
    results: list[OBDCode] = Field(default_factory=list, max_length=25)


class HealthResponse(StrictModel):
    status: Literal["ok", "degraded"]
    service: Literal["automotive-diagnostic-assistant"]
    database_path: str
    database_ready: bool
