from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from db.seed import seed_database
from schemas.models import OBDCode


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "db" / "obd_codes.db"
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"

load_dotenv(PROJECT_ROOT / ".env")


class ToolInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OBDLookupInput(ToolInputModel):
    query: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(default=7, ge=1, le=15)


class WebSearchFallbackInput(ToolInputModel):
    query: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


class ConfidenceScorerInput(ToolInputModel):
    fault_description: str = Field(..., min_length=1, max_length=1000)
    matched_codes_json: str = Field(..., min_length=2, max_length=8000)
    local_result_count: int = Field(default=0, ge=0, le=25)
    used_fallback: bool = False
    reflection_iteration: int = Field(default=0, ge=0, le=3)


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "be",
    "but",
    "car",
    "code",
    "codes",
    "check",
    "diagnostic",
    "does",
    "engine",
    "for",
    "from",
    "has",
    "have",
    "i",
    "in",
    "is",
    "it",
    "light",
    "my",
    "of",
    "on",
    "or",
    "the",
    "to",
    "truck",
    "vehicle",
    "warning",
    "with",
}


SYMPTOM_EXPANSIONS: dict[str, list[str]] = {
    "abs": ["abs light", "wheel speed sensor", "traction control", "anti-lock"],
    "airbag": ["srs warning light", "deployment control", "occupancy sensor", "seat belt"],
    "battery": ["low battery voltage", "communication fault", "no communication"],
    "black smoke": ["system too rich", "rich", "fuel pressure", "leaking injector"],
    "brake": ["abs", "wheel speed sensor", "brake pressure", "pump motor"],
    "can": ["can bus", "communication bus", "network communication", "lost communication"],
    "check engine": ["powertrain"],
    "crank": ["extended crank", "crankshaft sensor", "camshaft sensor", "no start"],
    "fuel smell": ["evap leak", "gross leak", "small leak", "rich"],
    "hard shift": ["transmission", "limp mode", "speed sensor", "torque converter"],
    "idle": ["rough idle", "idle air control", "vacuum leak", "misfire"],
    "limp": ["transmission", "tcm", "limp mode", "communication"],
    "misfire": ["random misfire", "cylinder misfire", "spark plug", "ignition coil"],
    "no start": ["crankshaft sensor", "lost communication", "ecm", "pcm"],
    "overheat": ["coolant", "thermostat", "temperature"],
    "rich": ["system too rich", "fuel smell", "black exhaust smoke"],
    "rough": ["rough idle", "misfire", "shaking engine", "vacuum leak"],
    "shake": ["shaking engine", "misfire", "rough idle", "ignition coil"],
    "shaking": ["shaking engine", "misfire", "rough idle", "ignition coil"],
    "stall": ["stalls", "crankshaft sensor", "camshaft sensor", "idle air control"],
    "transmission": ["transmission", "tcm", "limp mode", "torque converter", "harsh shifting"],
    "traction": ["traction control", "wheel speed sensor", "abs", "stability"],
    "vacuum": ["vacuum leak", "system too lean", "rough idle"],
}


SEVERITY_WEIGHT = {"low": 0.0, "medium": 0.02, "high": 0.04, "critical": 0.06}
GENERIC_WARNING_TERMS = {"check engine", "check engine light", "mil", "engine warning", "powertrain"}


def resolve_db_path() -> Path:
    configured = os.getenv("DB_PATH")
    if not configured:
        return DEFAULT_DB_PATH
    candidate = Path(configured)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate


def ensure_database() -> Path:
    db_path = resolve_db_path()
    if not db_path.exists():
        seed_database(db_path)
    return db_path


def _connect() -> sqlite3.Connection:
    db_path = ensure_database()
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def split_causes(value: str) -> list[str]:
    return [part.strip() for part in value.split(";") if part.strip()]


def _normalize_text(value: str) -> str:
    lowered = value.lower()
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()


def _query_terms(query: str) -> list[str]:
    normalized = _normalize_text(query)
    raw_terms = [term for term in normalized.split() if len(term) > 2 and term not in STOPWORDS]
    expanded: list[str] = []
    for trigger, additions in SYMPTOM_EXPANSIONS.items():
        if trigger in normalized:
            expanded.extend(additions)

    code_terms = re.findall(r"\b[pbcu][0-3][0-9a-f]{3}\b", normalized, flags=re.IGNORECASE)
    phrases = re.findall(r"(check engine|abs light|traction control|rough idle|no start|fuel smell|black smoke)", normalized)
    ordered_terms = raw_terms + expanded + phrases + [code.upper() for code in code_terms]

    seen: set[str] = set()
    result: list[str] = []
    for term in ordered_terms:
        key = term.lower()
        if key not in seen:
            seen.add(key)
            result.append(term)
    return result


def _fetch_rows() -> list[sqlite3.Row]:
    with _connect() as connection:
        return connection.execute(
            """
            SELECT code, category, description, common_causes, severity
            FROM codes
            ORDER BY code
            """
        ).fetchall()


def _score_row(row: sqlite3.Row, query: str, terms: list[str]) -> float:
    normalized_query = _normalize_text(query)
    code = row["code"].upper()
    code_lower = code.lower()
    description = _normalize_text(row["description"])
    causes = _normalize_text(row["common_causes"])
    category = row["category"].lower()
    severity = row["severity"].lower()

    if code_lower in normalized_query:
        return 1.0

    score = 0.0
    for term in terms:
        term_normalized = _normalize_text(term)
        if not term_normalized:
            continue
        is_generic_warning = term_normalized in GENERIC_WARNING_TERMS
        if term_normalized == code_lower:
            score += 0.8
        if term_normalized in description:
            score += 0.04 if is_generic_warning else (0.18 if " " in term_normalized else 0.11)
        if term_normalized in causes:
            score += 0.05 if is_generic_warning else (0.2 if " " in term_normalized else 0.12)
        if term_normalized in category:
            score += 0.02 if is_generic_warning else 0.04
        if term_normalized in severity:
            score += 0.02

    if "check engine" in normalized_query and row["category"] == "Powertrain":
        score += 0.06
    if "engine" in normalized_query and row["category"] == "Powertrain":
        score += 0.03
    if ("abs" in normalized_query or "traction" in normalized_query) and row["category"] == "Chassis":
        score += 0.08
    if ("airbag" in normalized_query or "srs" in normalized_query) and row["category"] == "Body":
        score += 0.08
    if ("communication" in normalized_query or "can bus" in normalized_query) and row["category"] == "Network":
        score += 0.08
    score += SEVERITY_WEIGHT.get(row["severity"].lower(), 0.0)
    return min(round(score, 3), 1.0)


def _category_priority(query: str, category: str) -> int:
    normalized = _normalize_text(query)
    if category == "Network" and any(term in normalized for term in ["can", "communication", "communicate", "network", "lost"]):
        return 4
    if category == "Chassis" and any(term in normalized for term in ["abs", "traction", "brake", "wheel", "stability"]):
        return 3
    if category == "Body" and any(term in normalized for term in ["airbag", "srs", "seat belt", "passenger"]):
        return 3
    if category == "Powertrain" and any(
        term in normalized
        for term in ["engine", "misfire", "idle", "fuel", "exhaust", "transmission", "shift", "coolant"]
    ):
        return 3
    return 0


def search_codes(query: str, limit: int = 7, min_score: float = 0.12) -> list[dict[str, Any]]:
    terms = _query_terms(query)
    if not terms:
        return []

    scored_rows: list[dict[str, Any]] = []
    for row in _fetch_rows():
        score = _score_row(row, query, terms)
        if score >= min_score:
            scored_rows.append(
                {
                    "code": row["code"],
                    "category": row["category"],
                    "description": row["description"],
                    "common_causes": split_causes(row["common_causes"]),
                    "severity": row["severity"],
                    "source": "local_db",
                    "source_detail": "SQLite codes table",
                    "match_score": score,
                }
            )

    scored_rows.sort(
        key=lambda item: (
            item["match_score"],
            _category_priority(query, item["category"]),
            {"critical": 4, "high": 3, "medium": 2, "low": 1}.get(item["severity"], 0),
            item["code"],
        ),
        reverse=True,
    )
    if scored_rows and scored_rows[0]["match_score"] >= 0.6:
        scored_rows = [row for row in scored_rows if row["match_score"] >= max(min_score, 0.35)]
    return scored_rows[:limit]


def rows_to_obd_codes(rows: list[dict[str, Any]], limit: int = 7) -> list[OBDCode]:
    validated: list[OBDCode] = []
    for row in rows[:limit]:
        validated.append(
            OBDCode(
                code=row["code"],
                category=row["category"],
                description=row["description"],
                common_causes=row["common_causes"],
                severity=row["severity"],
                source=row["source"],
                source_detail=row["source_detail"],
            )
        )
    return validated


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=True, sort_keys=True)


def obd_lookup_tool_func(query: str, limit: int = 7) -> str:
    matches = search_codes(query=query, limit=limit)
    return _json_response(
        {
            "source": "local_db",
            "query": query,
            "matches": matches,
            "result_count": len(matches),
        }
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?", "", stripped, flags=re.IGNORECASE).strip()
        stripped = re.sub(r"```$", "", stripped).strip()
    first = stripped.find("{")
    last = stripped.rfind("}")
    if first >= 0 and last > first:
        stripped = stripped[first : last + 1]
    parsed = json.loads(stripped)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object from Groq fallback")
    return parsed


def web_search_fallback_tool_func(query: str, limit: int = 5) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return _json_response(
            {
                "source": "web_search_fallback",
                "query": query,
                "matches": [],
                "result_count": 0,
                "error": "GROQ_API_KEY is not configured",
            }
        )

    try:
        from langchain_groq import ChatGroq

        llm = ChatGroq(model=DEFAULT_GROQ_MODEL, temperature=0.0, api_key=api_key)
        prompt = f"""
You are an automotive diagnostic data retriever. Return only compact JSON.
Task: infer likely SAE OBD-II DTCs for this vehicle symptom when the local SQLite database had no confident match.
Use only automotive DTC knowledge. Prefer P0, B0, C0, and U0 codes.
For every candidate include: code, category, description, common_causes as an array, severity.
Allowed categories: Powertrain, Body, Chassis, Network.
Allowed severities: low, medium, high, critical.
Return this shape exactly: {{"matches": [{{"code": "P0300", "category": "Powertrain", "description": "...", "common_causes": ["..."], "severity": "high"}}]}}
Symptom: {query}
Maximum candidates: {limit}
""".strip()
        response = llm.invoke(prompt)
        content = getattr(response, "content", str(response))
        parsed = _extract_json_object(content)
        matches: list[dict[str, Any]] = []
        for candidate in parsed.get("matches", [])[:limit]:
            code = OBDCode(
                code=candidate["code"],
                category=candidate["category"],
                description=candidate["description"],
                common_causes=candidate["common_causes"],
                severity=candidate["severity"],
                source="web_search_fallback",
                source_detail=f"Groq {DEFAULT_GROQ_MODEL} fallback",
            )
            matches.append({**code.model_dump(), "match_score": 0.55})
        return _json_response(
            {
                "source": "web_search_fallback",
                "query": query,
                "matches": matches,
                "result_count": len(matches),
            }
        )
    except Exception as exc:
        return _json_response(
            {
                "source": "web_search_fallback",
                "query": query,
                "matches": [],
                "result_count": 0,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )


def _parse_matches(matched_codes_json: str) -> list[dict[str, Any]]:
    parsed = json.loads(matched_codes_json)
    if isinstance(parsed, dict):
        matches = parsed.get("matches", [])
    elif isinstance(parsed, list):
        matches = parsed
    else:
        matches = []
    return [item for item in matches if isinstance(item, dict)]


def confidence_scorer_tool_func(
    fault_description: str,
    matched_codes_json: str,
    local_result_count: int = 0,
    used_fallback: bool = False,
    reflection_iteration: int = 0,
) -> str:
    matches = _parse_matches(matched_codes_json)
    normalized_fault = _normalize_text(fault_description)
    if not matches:
        confidence = 0.05 if reflection_iteration >= 2 else 0.12
        return _json_response(
            {
                "confidence": confidence,
                "rationale": "No validated DTC candidates were returned by the available tools.",
            }
        )

    best_score = max(float(item.get("match_score", 0.45 if item.get("source") == "web_search_fallback" else 0.0)) for item in matches)
    category_count = len({item.get("category") for item in matches if item.get("category")})
    direct_code_bonus = 0.0
    for item in matches:
        if str(item.get("code", "")).lower() in normalized_fault:
            direct_code_bonus = 0.18
            break

    confidence = 0.28 + (0.58 * best_score)
    if len(matches) >= 2:
        confidence += 0.04
    if local_result_count > 0:
        confidence += 0.08
    if category_count > 2:
        confidence -= 0.08
    if used_fallback:
        confidence -= 0.12
    confidence += direct_code_bonus
    confidence -= max(reflection_iteration - 1, 0) * 0.03
    confidence = round(max(0.0, min(confidence, 0.98)), 3)

    return _json_response(
        {
            "confidence": confidence,
            "rationale": (
                f"Best match score {best_score:.2f}, {len(matches)} candidate(s), "
                f"{local_result_count} local result(s), fallback used: {used_fallback}."
            ),
        }
    )


def build_langchain_tools() -> list[StructuredTool]:
    return [
        StructuredTool.from_function(
            name="obd_lookup_tool",
            description=(
                "Query the local SQLite OBD-II database by DTC, keyword, or symptom. "
                "Use this before any fallback for automotive diagnostic requests."
            ),
            func=obd_lookup_tool_func,
            args_schema=OBDLookupInput,
        ),
        StructuredTool.from_function(
            name="web_search_fallback_tool",
            description=(
                "Groq-powered fallback for likely OBD-II code candidates when the local database "
                "has no confident match. Use only after obd_lookup_tool is weak or empty."
            ),
            func=web_search_fallback_tool_func,
            args_schema=WebSearchFallbackInput,
        ),
        StructuredTool.from_function(
            name="confidence_scorer_tool",
            description=(
                "Score the diagnosis confidence from 0.0 to 1.0 based on match quality, "
                "local database evidence, fallback use, and reflection iteration."
            ),
            func=confidence_scorer_tool_func,
            args_schema=ConfidenceScorerInput,
        ),
    ]
