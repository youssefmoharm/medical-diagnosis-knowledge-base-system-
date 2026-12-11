# MedTriage: Rule-Based Medical Triage Expert System

[![CI](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml)

**Live demo:** _added after the first production deployment_

MedTriage is a knowledge-based expert system that takes a patient's symptoms, vital signs and medical history, reasons over a set of clinical production rules with **forward chaining**, resolves conflicts between competing conclusions, and explains its answer in plain language (**WHY** a rule fired and **HOW** the final decision was reached). It is inspired by classic systems such as MYCIN.

> **Disclaimer.** This is an educational project that demonstrates expert-system techniques. It is not a medical device, it is not medical advice, and it must not be used to make real clinical decisions.

## The problem and the approach

Triage means deciding how urgently someone needs care. Many triage protocols are written as explicit IF-THEN guidance, which makes them a natural fit for a rule-based system. Unlike a black-box model, every conclusion MedTriage reaches can be traced back to the exact facts and rule that produced it.

## Features

- **10 production rules** covering flu, COVID-19, migraine, cardiac events, common cold, asthma complications, meningitis, appendicitis/GI infection and respiratory distress.
- **Negated conditions**: rules can require a fact to be absent (for example, migraine and common cold are ruled out when fever is present).
- **Derived facts from vitals**: heart rate above 100 bpm asserts `high_heart_rate`; SpO₂ below 94% asserts `low_oxygen_level`.
- **Conflict resolution**: when several rules fire, the most urgent wins, then the most confident. The others are returned as alternatives.
- **WHY / HOW explanations** for every result.
- **Validated REST API**: malformed requests get a clear `400` message instead of a server error.
- **Web UI** with an animated inference trace, the full rule base, and an evaluation section with test scenarios.

## Architecture

```mermaid
flowchart LR
  UI[Web UI<br/>public/index.html] -- JSON --> API[Flask API<br/>server.py]
  API -- validated input --> T[triage_api.py]
  T --> WM[Working memory<br/>working_memory.py]
  WM -- facts --> IE[Inference engine<br/>inference_engine.py]
  KB[(Knowledge base<br/>knowledge_base.py)] -- rules --> IE
  IE -- ranked conclusions --> EX[Explanation<br/>explanation.py]
  EX --> T --> API --> UI
```

| Module | Responsibility |
|---|---|
| `knowledge_base.py` | `Rule` dataclass, `Urgency` enum and the 10 rules |
| `working_memory.py` | Converts UI labels and vitals into boolean facts, with range checks |
| `inference_engine.py` | Builds the conflict set and ranks it (urgency, then confidence) |
| `explanation.py` | Generates the WHY and HOW traces |
| `triage_api.py` | One-call `triage()` function returning a structured result |
| `server.py` | Flask app: request validation, JSON errors, security headers, UI |
| `app.py` | Entry point for Vercel's Python runtime |

## Tech stack

Python 3.11+, Flask 3, vanilla HTML/CSS/JS, pytest, Ruff, Docker, GitHub Actions, Vercel.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server.py                 # http://127.0.0.1:5000
```

`start.sh` and `start.bat` do the same in one step.

### Configuration

All settings are optional environment variables (see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `5000` | Port for `python server.py` and Docker |
| `HOST` | `127.0.0.1` | Bind address for `python server.py` |
| `DEBUG` | `false` | Flask debug mode. Never enable in production |
| `ALLOWED_ORIGINS` | _(empty)_ | Comma-separated origins allowed to call the API cross-origin. Not needed when the UI is served by this app |
| `LOG_LEVEL` | `INFO` | Python logging level |

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The suite (42 tests) covers every rule firing, negated conditions, conflict resolution order, vital-sign thresholds, the API response contract used by the UI, and rejection of malformed input. CI runs it on Python 3.11, 3.12 and 3.13, then builds the Docker image and smoke-tests the running container.

## API

### `POST /api/triage`

```json
{
  "symptoms": { "chest_pain": true, "sweating": true, "dizziness": true },
  "vitals":   { "heart_rate": 130, "spo2": 97 },
  "history":  { "history_of_heart_disease": true }
}
```

All three sections are optional. Symptom keys: `fever`, `cough`, `fatigue`, `shortness_of_breath`, `headache`, `nausea`, `chest_pain`, `sore_throat`, `sweating`, `dizziness`, `light_sensitivity`, `abdominal_pain`. History keys: `history_of_asthma`, `history_of_heart_disease`. Values must be booleans. `heart_rate` must be a whole number from 20 to 300 and `spo2` from 50 to 100 (`oxygen_level` is accepted as an alias).

Response (abridged):

```json
{
  "diagnosis": "Possible Heart Attack",
  "urgency": "Critical",
  "confidence": 0.97,
  "action": "Call emergency services (911 / 123) immediately.",
  "rule_id": "R07",
  "alternatives": [{ "rule_id": "R04", "diagnosis": "Possible Heart Issue", "urgency": "Critical", "confidence": 0.95 }],
  "status": "match",
  "active_facts": ["chest_pain", "sweating", "dizziness", "high_heart_rate", "history_of_heart_disease"],
  "why_explanation": "...",
  "how_explanation": "...",
  "disclaimer": "..."
}
```

Invalid input returns `400` with `{"error": "..."}`.

### `GET /api/rules`

Returns every rule with its conditions, excluded conditions, urgency, confidence and recommended action.

### `GET /api/health`

Liveness probe: `{"status": "healthy", "service": "medtriage", "rules": 10}`.

## Deployment

**Vercel (current).** The repository deploys as-is: Vercel serves `public/` from its CDN and runs the Flask `app` from `app.py` as a serverless function. Pushes to `main` deploy to production; pull requests get preview deployments.

**Docker.**

```bash
docker build -t medtriage .
docker run -p 5000:5000 medtriage
```

The image runs gunicorn as a non-root user and includes a health check.

**Any Procfile host** (Render, Railway, Heroku): the `Procfile` starts gunicorn on `$PORT`.

## Limitations

- Ten rules are a teaching-sized knowledge base, not a clinical protocol.
- Confidence values are fixed per rule and were chosen by hand; they are not calibrated probabilities.
- Facts are boolean. Severity, duration and onset of symptoms are not modelled.
