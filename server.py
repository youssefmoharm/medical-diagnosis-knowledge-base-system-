"""HTTP API and static frontend for the MedTriage expert system.

Endpoints
---------
GET  /              -> web UI (public/index.html)
GET  /api/health    -> liveness probe
GET  /api/rules     -> the production rules in the knowledge base
POST /api/triage    -> run forward-chaining inference on a patient case

The same ``app`` object is used by ``python server.py`` (development),
gunicorn (Docker / Procfile) and Vercel's Python runtime.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, Tuple

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from knowledge_base import RULES
from triage_api import triage

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("medtriage")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024  # a triage request is a few hundred bytes

# CORS is only needed when the UI is served from a different origin.
# Set ALLOWED_ORIGINS="https://a.example,https://b.example" to enable it.
_allowed_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _allowed_origins:
    from flask_cors import CORS

    CORS(app, resources={r"/api/*": {"origins": _allowed_origins}})

DISCLAIMER = (
    "Educational demonstration of a rule-based expert system. "
    "Not medical advice. In an emergency, contact local emergency services."
)

# Frontend field name -> knowledge-base label (see working_memory.FACT_KEYS)
SYMPTOM_FIELDS: Dict[str, str] = {
    "fever": "Fever",
    "cough": "Cough",
    "fatigue": "Fatigue",
    "shortness_of_breath": "Shortness of Breath",
    "headache": "Headache",
    "nausea": "Nausea",
    "chest_pain": "Chest Pain",
    "sore_throat": "Sore Throat",
    "sweating": "Sweating",
    "dizziness": "Dizziness",
    "light_sensitivity": "Light Sensitivity",
    "abdominal_pain": "Abdominal Pain",
}
HISTORY_FIELDS: Dict[str, str] = {
    "history_of_asthma": "History of Asthma",
    "history_of_heart_disease": "History of Heart Disease",
}
HEART_RATE_RANGE = (20, 300)
SPO2_RANGE = (50, 100)


class ValidationError(ValueError):
    """Raised when a triage request body is malformed."""


def _error(message: str, status: int):
    return jsonify({"error": message}), status


def _parse_flags(raw: Any, fields: Dict[str, str], section: str) -> Dict[str, bool]:
    """Convert ``{"fever": true}`` into ``{"Fever": True}``. Unknown keys are ignored."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError(f"'{section}' must be an object of name -> boolean")
    parsed: Dict[str, bool] = {}
    for key, value in raw.items():
        if key not in fields:
            continue
        if not isinstance(value, bool):
            raise ValidationError(f"'{section}.{key}' must be true or false")
        if value:
            parsed[fields[key]] = True
    return parsed


def _parse_number(raw: Any, name: str, bounds: Tuple[int, int]) -> int | None:
    if raw is None or raw == "":
        return None
    # bool is a subclass of int; reject it explicitly.
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise ValidationError(f"'{name}' must be a number")
    try:
        number = float(raw)
    except ValueError:
        raise ValidationError(f"'{name}' must be a number") from None
    if not number.is_integer():
        raise ValidationError(f"'{name}' must be a whole number")
    low, high = bounds
    if not low <= number <= high:
        raise ValidationError(f"'{name}' must be between {low} and {high}")
    return int(number)


def parse_triage_request(body: Any) -> Dict[str, Any]:
    """Validate a triage request body and return keyword arguments for ``triage``."""
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object")

    vitals = body.get("vitals") or {}
    if not isinstance(vitals, dict):
        raise ValidationError("'vitals' must be an object")

    # The UI sends "spo2"; older clients sent "oxygen_level". Accept both.
    spo2_raw = vitals.get("spo2", vitals.get("oxygen_level"))

    return {
        "symptoms": _parse_flags(body.get("symptoms"), SYMPTOM_FIELDS, "symptoms"),
        "background": _parse_flags(body.get("history"), HISTORY_FIELDS, "history"),
        "heart_rate": _parse_number(vitals.get("heart_rate"), "vitals.heart_rate", HEART_RATE_RANGE),
        "oxygen_level": _parse_number(spo2_raw, "vitals.spo2", SPO2_RANGE),
    }


@app.get("/")
def index():
    return send_from_directory(PUBLIC_DIR, "index.html")


# On Vercel, public/ is served by the CDN; this route covers local runs and Docker.
@app.get("/assets/<path:name>")
def assets(name: str):
    return send_from_directory(PUBLIC_DIR / "assets", name)


@app.get("/api/health")
def health():
    return jsonify({"status": "healthy", "service": "medtriage", "rules": len(RULES)})


@app.get("/api/rules")
def get_rules():
    return jsonify(
        [
            {
                "id": rule.rule_id,
                "diagnosis": rule.diagnosis,
                "urgency": rule.urgency.value,
                "conditions": rule.conditions,
                "excluded_conditions": rule.excluded_conditions,
                "confidence": rule.confidence,
                "action": rule.action,
            }
            for rule in RULES
        ]
    )


@app.post("/api/triage")
def run_triage():
    body = request.get_json(silent=True)
    if body is None:
        return _error("Send a JSON body with Content-Type: application/json", 400)
    try:
        kwargs = parse_triage_request(body)
    except ValidationError as exc:
        return _error(str(exc), 400)

    result = triage(**kwargs)
    primary = result["primary"]
    return jsonify(
        {
            # Flat fields used by the web UI
            "diagnosis": primary["diagnosis"] if primary else "No diagnosis",
            "urgency": primary["urgency"] if primary else "Unknown",
            "confidence": primary["confidence"] if primary else 0.0,
            "action": primary["action"] if primary else "No rule matched. If you feel unwell, consult a clinician.",
            "rule_id": primary["rule_id"] if primary else None,
            "alternatives": result["alternatives"],
            "why_explanation": result["explanation"]["why"],
            "how_explanation": result["explanation"]["how"],
            # Structured fields for API clients
            "status": result["status"],
            "active_facts": result["active_facts"],
            "evaluation": result["evaluation"],
            "disclaimer": DISCLAIMER,
        }
    )


@app.errorhandler(HTTPException)
def handle_http_error(exc: HTTPException):
    if request.path.startswith("/api/"):
        return _error(exc.description or exc.name, exc.code or 500)
    return exc


@app.errorhandler(Exception)
def handle_unexpected_error(exc: Exception):
    logger.exception("Unhandled error on %s", request.path)
    return _error("Internal server error", 500)


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("DEBUG", "false").lower() == "true",
    )
