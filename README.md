# Automotive Diagnostic Assistant

Production-ready POC for an LLM-assisted automotive diagnostic workflow. The backend accepts natural-language vehicle symptoms, maps them to likely OBD-II DTCs with a LangChain ReAct agent and local SQLite tools, validates every response through Pydantic, and serves a Streamlit dashboard.

## Stack

- Python 3.11+
- FastAPI backend
- Streamlit frontend
- LangChain ReAct agent
- Groq `llama-3.3-70b-versatile`
- SQLite local OBD-II database
- Pydantic response validation

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Edit `.env` and add your Groq key:

```env
GROQ_API_KEY=your_key_here
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=automotive-diagnostic
DB_PATH=./db/obd_codes.db
```

Seed the local database:

```bash
python db/seed.py
```

Run the API:

```bash
uvicorn api.main:app --reload
```

Run the dashboard in a second terminal:

```bash
streamlit run dashboard/app.py
```

## API

### Health

```bash
curl http://localhost:8000/health
```

### Direct Code Search

```bash
curl "http://localhost:8000/codes/search?q=rough%20idle"
```

### Diagnosis

```bash
curl -X POST http://localhost:8000/diagnose ^
  -H "Content-Type: application/json" ^
  -d "{\"fault_description\":\"my engine is shaking and the check engine light is on\"}"
```

## Example Queries

- `my engine is shaking and the check engine light is on`
- `ABS and traction control lights are on after replacing a wheel bearing`
- `airbag light is on and passenger airbag says off`
- `transmission is stuck in limp mode and shifts harshly`
- `scan tool shows U0100 and the engine will not start`

## Sample API Response

```json
{
  "fault_description": "my engine is shaking and the check engine light is on",
  "matched_codes": [
    {
      "code": "P0300",
      "category": "Powertrain",
      "description": "Random or multiple cylinder misfire detected",
      "common_causes": [
        "worn spark plugs",
        "ignition coil failure",
        "vacuum leak",
        "low fuel pressure",
        "shaking engine",
        "rough idle",
        "flashing check engine light"
      ],
      "severity": "critical",
      "source": "local_db",
      "source_detail": "SQLite codes table"
    }
  ],
  "confidence": 0.89,
  "low_confidence_flag": false,
  "recommended_actions": [
    "Verify the stored DTCs with a scan tool before replacing parts.",
    "Record freeze-frame data and clear codes only after documenting the current fault state.",
    "Avoid extended driving until critical misfire, restraint, ABS, or network faults are inspected.",
    "For P0300, inspect worn spark plugs and related wiring/connectors first."
  ],
  "reflection_iterations": 0,
  "tool_calls_used": [
    {
      "tool_name": "obd_lookup_tool",
      "query": "my engine is shaking and the check engine light is on",
      "result_count": 2,
      "source": "local_db",
      "confidence": null
    },
    {
      "tool_name": "confidence_scorer_tool",
      "query": "iteration=0; local_result_count=2; used_fallback=false",
      "result_count": 1,
      "source": "local_scorer",
      "confidence": 0.89
    }
  ]
}
```

## Notes

- Every returned DTC includes a `source` and `source_detail`.
- The agent rejects off-topic requests with a validated low-confidence diagnostic response.
- If local SQLite matching is weak, the fallback tool asks Groq for DTC candidates and still validates them through the `OBDCode` schema.
- The self-reflection loop performs up to three query refinements before returning the best available report.
