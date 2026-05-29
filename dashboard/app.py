from __future__ import annotations

import os
from typing import Any

import requests
import streamlit as st


API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")


def confidence_color(confidence: float) -> str:
    if confidence >= 0.75:
        return "#12805c"
    if confidence >= 0.45:
        return "#a16207"
    return "#b42318"


def confidence_label(confidence: float) -> str:
    if confidence >= 0.75:
        return "High"
    if confidence >= 0.45:
        return "Moderate"
    return "Low"


def post_diagnosis(fault_description: str) -> dict[str, Any]:
    response = requests.post(
        f"{API_BASE_URL}/diagnose",
        json={"fault_description": fault_description},
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Diagnostic API returned an invalid response")
    return payload


def search_codes(query: str) -> dict[str, Any]:
    response = requests.get(f"{API_BASE_URL}/codes/search", params={"q": query}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Code search API returned an invalid response")
    return payload


def render_confidence(confidence: float, low_confidence: bool) -> None:
    color = confidence_color(confidence)
    st.progress(confidence)
    flag = "Low confidence flag active" if low_confidence else "Confidence threshold met"
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:0.75rem;margin-top:-0.35rem;">
            <span style="background:{color};color:white;border-radius:4px;padding:0.2rem 0.55rem;font-weight:700;">
                {confidence_label(confidence)} {confidence:.0%}
            </span>
            <span style="color:#475467;">{flag}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_report(report: dict[str, Any]) -> None:
    st.subheader("Diagnostic Report")
    render_confidence(float(report["confidence"]), bool(report["low_confidence_flag"]))

    metric_columns = st.columns(3)
    metric_columns[0].metric("Matched DTCs", len(report.get("matched_codes", [])))
    metric_columns[1].metric("Reflection Iterations", report.get("reflection_iterations", 0))
    metric_columns[2].metric("Tool Calls", len(report.get("tool_calls_used", [])))

    matched_codes = report.get("matched_codes", [])
    if matched_codes:
        st.markdown("#### Matched Codes")
        for item in matched_codes:
            header = f"{item['code']} | {item['category']} | {item['severity'].title()} | {item['source']}"
            with st.expander(header, expanded=True):
                st.write(item["description"])
                st.markdown("Common causes")
                st.write(", ".join(item["common_causes"]))
                st.caption(f"Source: {item['source_detail']}")
    else:
        st.info("No validated DTC match was returned.")

    actions = report.get("recommended_actions", [])
    if actions:
        st.markdown("#### Recommended Actions")
        for action in actions:
            st.write(f"- {action}")

    tool_calls = report.get("tool_calls_used", [])
    if tool_calls:
        st.markdown("#### Tool Calls Used")
        st.dataframe(tool_calls, use_container_width=True, hide_index=True)

    with st.expander("Raw API Response"):
        st.json(report)


def render_code_search() -> None:
    query = st.text_input("Code or symptom search", value="")
    if st.button("Search codes", type="secondary", use_container_width=False) and query.strip():
        try:
            payload = search_codes(query.strip())
            results = payload.get("results", [])
            if not results:
                st.info("No matching local codes found.")
                return
            st.dataframe(
                [
                    {
                        "code": item["code"],
                        "category": item["category"],
                        "severity": item["severity"],
                        "description": item["description"],
                        "source": item["source"],
                    }
                    for item in results
                ],
                use_container_width=True,
                hide_index=True,
            )
        except requests.RequestException as exc:
            st.error(f"Code search request failed: {exc}")
        except Exception as exc:
            st.error(f"Code search failed: {exc}")


def main() -> None:
    st.set_page_config(page_title="Automotive Diagnostic Assistant", layout="wide")
    st.title("Automotive Diagnostic Assistant")

    with st.sidebar:
        st.text_input("API base URL", value=API_BASE_URL, disabled=True)
        try:
            health = requests.get(f"{API_BASE_URL}/health", timeout=10).json()
            st.status("Backend connected", state="complete" if health.get("database_ready") else "error")
            st.caption(health.get("database_path", ""))
        except Exception:
            st.status("Backend unavailable", state="error")

    diagnosis_tab, search_tab = st.tabs(["Diagnosis", "Code Search"])

    with diagnosis_tab:
        fault_description = st.text_area(
            "Fault description",
            value="my engine is shaking and the check engine light is on",
            height=130,
        )
        submitted = st.button("Run diagnosis", type="primary")
        if submitted:
            if not fault_description.strip():
                st.warning("Enter a vehicle fault description.")
                return
            try:
                with st.spinner("Running diagnostic agent..."):
                    report = post_diagnosis(fault_description.strip())
                render_report(report)
            except requests.RequestException as exc:
                st.error(f"Diagnostic request failed: {exc}")
            except Exception as exc:
                st.error(f"Diagnosis failed: {exc}")

    with search_tab:
        render_code_search()


if __name__ == "__main__":
    main()
