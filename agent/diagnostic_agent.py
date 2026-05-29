from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv
from langchain_core.exceptions import OutputParserException
from langchain_core.prompts import PromptTemplate

from agent.prompts import AUTOMOTIVE_REACT_PROMPT, DOMAIN_REJECTION_MESSAGE
from agent.tools import (
    DEFAULT_GROQ_MODEL,
    build_langchain_tools,
    confidence_scorer_tool_func,
    obd_lookup_tool_func,
    rows_to_obd_codes,
    web_search_fallback_tool_func,
)
from schemas.models import DiagnosticReport, OBDCode, ToolCallRecord


load_dotenv()


AUTOMOTIVE_TERMS = {
    "abs",
    "airbag",
    "battery",
    "brake",
    "camshaft",
    "can",
    "car",
    "catalyst",
    "check engine",
    "clutch",
    "code",
    "coolant",
    "crank",
    "crankshaft",
    "dtc",
    "engine",
    "evap",
    "exhaust",
    "fuel",
    "gear",
    "idle",
    "ignition",
    "injector",
    "misfire",
    "obd",
    "oxygen sensor",
    "pcm",
    "rough idle",
    "scan tool",
    "sensor",
    "shaking",
    "srs",
    "stall",
    "steering",
    "thermostat",
    "traction",
    "transmission",
    "vehicle",
    "wheel speed",
}


@dataclass
class AttemptResult:
    matches: list[dict[str, Any]]
    confidence: float
    local_count: int
    used_fallback: bool


class DiagnosticAgent:
    def __init__(self, max_reflection_iterations: int = 3) -> None:
        self.max_reflection_iterations = max_reflection_iterations
        self.tools = build_langchain_tools()
        self.executor = self._build_react_executor()

    def diagnose(self, fault_description: str) -> DiagnosticReport:
        cleaned_fault = fault_description.strip()
        if not self._is_automotive_query(cleaned_fault):
            return DiagnosticReport(
                fault_description=cleaned_fault,
                matched_codes=[],
                confidence=0.0,
                low_confidence_flag=True,
                recommended_actions=[DOMAIN_REJECTION_MESSAGE],
                reflection_iterations=0,
                tool_calls_used=[],
            )

        all_tool_calls: list[ToolCallRecord] = []
        best_attempt: AttemptResult | None = None
        query = cleaned_fault
        iterations_used = 0

        for iteration in range(self.max_reflection_iterations + 1):
            iterations_used = iteration
            attempt, tool_calls = self._run_attempt(cleaned_fault, query, iteration)
            all_tool_calls.extend(tool_calls)

            if best_attempt is None or attempt.confidence > best_attempt.confidence:
                best_attempt = attempt

            if attempt.confidence >= 0.75:
                best_attempt = attempt
                break

            if iteration < self.max_reflection_iterations:
                query = self._refine_query(cleaned_fault, attempt.matches, iteration)

        final_attempt = best_attempt or AttemptResult(matches=[], confidence=0.0, local_count=0, used_fallback=False)
        matched_codes = rows_to_obd_codes(final_attempt.matches, limit=7)
        confidence = round(final_attempt.confidence, 3)
        return DiagnosticReport(
            fault_description=cleaned_fault,
            matched_codes=matched_codes,
            confidence=confidence,
            low_confidence_flag=confidence < 0.75,
            recommended_actions=self._recommended_actions(matched_codes, confidence),
            reflection_iterations=iterations_used,
            tool_calls_used=all_tool_calls[:20],
        )

    def _build_react_executor(self) -> Any | None:
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            from langchain.agents import AgentExecutor, create_react_agent
            from langchain_groq import ChatGroq

            llm = ChatGroq(model=DEFAULT_GROQ_MODEL, temperature=0.0, api_key=api_key)
            prompt = PromptTemplate.from_template(AUTOMOTIVE_REACT_PROMPT)
            agent = create_react_agent(llm=llm, tools=self.tools, prompt=prompt)
            return AgentExecutor(
                agent=agent,
                tools=self.tools,
                max_iterations=5,
                early_stopping_method="generate",
                handle_parsing_errors=True,
                return_intermediate_steps=True,
                verbose=False,
            )
        except Exception:
            return None

    def _run_attempt(self, fault_description: str, query: str, iteration: int) -> tuple[AttemptResult, list[ToolCallRecord]]:
        tool_calls: list[ToolCallRecord] = []
        react_payload = self._run_react_plan(fault_description, query, iteration)
        matches = react_payload["matches"]
        local_count = react_payload["local_count"]
        used_fallback = react_payload["used_fallback"]
        tool_calls.extend(react_payload["tool_calls"])

        if not matches:
            local_payload = self._invoke_obd_lookup(query)
            tool_calls.append(
                self._tool_record(
                    tool_name="obd_lookup_tool",
                    query=query,
                    payload=local_payload,
                    confidence=None,
                )
            )
            matches = local_payload.get("matches", [])
            local_count = len(matches)

        if not self._has_confident_local_match(matches):
            fallback_payload = self._invoke_web_fallback(query)
            tool_calls.append(
                self._tool_record(
                    tool_name="web_search_fallback_tool",
                    query=query,
                    payload=fallback_payload,
                    confidence=None,
                )
            )
            fallback_matches = fallback_payload.get("matches", [])
            used_fallback = used_fallback or bool(fallback_matches) or "error" in fallback_payload
            matches = self._dedupe_matches(matches + fallback_matches)

        scorer_payload = self._invoke_confidence_scorer(
            fault_description=fault_description,
            matches=matches,
            local_count=local_count,
            used_fallback=used_fallback,
            iteration=iteration,
        )
        confidence = float(scorer_payload.get("confidence", 0.0))
        tool_calls.append(
            ToolCallRecord(
                tool_name="confidence_scorer_tool",
                query=f"iteration={iteration}; local_result_count={local_count}; used_fallback={used_fallback}",
                result_count=1,
                source="local_scorer",
                confidence=confidence,
            )
        )
        return AttemptResult(matches=matches, confidence=confidence, local_count=local_count, used_fallback=used_fallback), tool_calls

    def _run_react_plan(self, fault_description: str, query: str, iteration: int) -> dict[str, Any]:
        empty_payload: dict[str, Any] = {
            "matches": [],
            "local_count": 0,
            "used_fallback": False,
            "tool_calls": [],
        }
        if self.executor is None:
            return empty_payload

        agent_input = (
            f"Diagnose this automotive fault. Fault description: {fault_description}\n"
            f"Current search query: {query}\n"
            f"Reflection iteration: {iteration}\n"
            "Find matching DTCs using tools. Use fallback only if the local database is weak or empty."
        )
        try:
            result = self.executor.invoke({"input": agent_input})
        except OutputParserException:
            return empty_payload
        except Exception:
            return empty_payload

        matches: list[dict[str, Any]] = []
        local_count = 0
        used_fallback = False
        tool_calls: list[ToolCallRecord] = []

        for action, observation in result.get("intermediate_steps", []):
            tool_name = getattr(action, "tool", "unknown_tool")
            tool_query = str(getattr(action, "tool_input", query))
            payload = self._parse_tool_observation(observation)
            tool_calls.append(self._tool_record(tool_name=tool_name, query=tool_query, payload=payload, confidence=None))
            if tool_name == "obd_lookup_tool":
                local_matches = payload.get("matches", [])
                local_count += len(local_matches)
                matches.extend(local_matches)
            elif tool_name == "web_search_fallback_tool":
                used_fallback = True
                matches.extend(payload.get("matches", []))

        return {
            "matches": self._dedupe_matches(matches),
            "local_count": local_count,
            "used_fallback": used_fallback,
            "tool_calls": tool_calls,
        }

    def _invoke_obd_lookup(self, query: str) -> dict[str, Any]:
        return json.loads(obd_lookup_tool_func(query=query, limit=7))

    def _invoke_web_fallback(self, query: str) -> dict[str, Any]:
        return json.loads(web_search_fallback_tool_func(query=query, limit=5))

    def _invoke_confidence_scorer(
        self,
        fault_description: str,
        matches: list[dict[str, Any]],
        local_count: int,
        used_fallback: bool,
        iteration: int,
    ) -> dict[str, Any]:
        return json.loads(
            confidence_scorer_tool_func(
                fault_description=fault_description,
                matched_codes_json=json.dumps({"matches": matches}, ensure_ascii=True),
                local_result_count=local_count,
                used_fallback=used_fallback,
                reflection_iteration=iteration,
            )
        )

    def _tool_record(self, tool_name: str, query: str, payload: dict[str, Any], confidence: float | None) -> ToolCallRecord:
        return ToolCallRecord(
            tool_name=tool_name,
            query=query[:500],
            result_count=int(payload.get("result_count", len(payload.get("matches", [])) if isinstance(payload.get("matches"), list) else 0)),
            source=str(payload.get("source", tool_name)),
            confidence=confidence,
        )

    def _parse_tool_observation(self, observation: Any) -> dict[str, Any]:
        if isinstance(observation, dict):
            return observation
        try:
            parsed = json.loads(str(observation))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {"source": "react_observation", "matches": [], "result_count": 0}

    def _has_confident_local_match(self, matches: list[dict[str, Any]]) -> bool:
        local_scores = [
            float(match.get("match_score", 0.0))
            for match in matches
            if match.get("source") == "local_db"
        ]
        return bool(local_scores and max(local_scores) >= 0.35)

    def _dedupe_matches(self, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_code: dict[str, dict[str, Any]] = {}
        for match in matches:
            code = str(match.get("code", "")).upper()
            if not re.match(r"^[PBCU][0-3][0-9A-F]{3}$", code):
                continue
            current = by_code.get(code)
            if current is None:
                by_code[code] = {**match, "code": code}
                continue
            current_score = float(current.get("match_score", 0.0))
            new_score = float(match.get("match_score", 0.0))
            if current.get("source") != "local_db" and match.get("source") == "local_db":
                by_code[code] = {**match, "code": code}
            elif new_score > current_score:
                by_code[code] = {**match, "code": code}

        deduped = list(by_code.values())
        deduped.sort(key=lambda item: (float(item.get("match_score", 0.0)), item.get("source") == "local_db"), reverse=True)
        return deduped[:10]

    def _refine_query(self, fault_description: str, matches: list[dict[str, Any]], iteration: int) -> str:
        if matches:
            top = matches[0]
            causes = top.get("common_causes", [])
            cause_text = " ".join(causes[:3]) if isinstance(causes, list) else str(causes)
            return (
                f"{fault_description} {top.get('code', '')} {top.get('description', '')} "
                f"{cause_text} automotive OBD-II symptoms"
            ).strip()

        refinement_terms = [
            "OBD-II diagnostic trouble code",
            "warning light symptom",
            "drivability fault",
        ]
        if iteration == 1:
            refinement_terms.append("powertrain body chassis network")
        elif iteration >= 2:
            refinement_terms.append("scan tool stored DTC")
        return f"{fault_description} {' '.join(refinement_terms)}"

    def _recommended_actions(self, matched_codes: list[OBDCode], confidence: float) -> list[str]:
        if not matched_codes:
            return [
                "Connect an OBD-II scan tool and record stored, pending, and permanent DTCs.",
                "Capture freeze-frame data, warning lights, recent repairs, and when the symptom occurs.",
                "Re-run diagnosis with the exact DTC or a more specific vehicle symptom.",
            ]

        actions: list[str] = [
            "Verify the stored DTCs with a scan tool before replacing parts.",
            "Record freeze-frame data and clear codes only after documenting the current fault state.",
        ]
        highest_severity = {code.severity for code in matched_codes}
        if "critical" in highest_severity:
            actions.append("Avoid extended driving until critical misfire, restraint, ABS, or network faults are inspected.")
        if confidence < 0.75:
            actions.append("Treat this as a low-confidence triage result and confirm with live data plus manufacturer service information.")

        for code in matched_codes[:4]:
            lead_cause = code.common_causes[0]
            actions.append(f"For {code.code}, inspect {lead_cause.lower()} and related wiring/connectors first.")

        seen: set[str] = set()
        unique_actions: list[str] = []
        for action in actions:
            if action not in seen:
                seen.add(action)
                unique_actions.append(action)
        return unique_actions[:10]

    def _is_automotive_query(self, text: str) -> bool:
        normalized = text.lower()
        if re.search(r"\b[pbcu][0-3][0-9a-f]{3}\b", normalized, flags=re.IGNORECASE):
            return True
        return any(term in normalized for term in AUTOMOTIVE_TERMS)
