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
from typing import Any, Dict

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from knowledge_base import DERIVATION_RULES, RULES
from triage_api import triage
from working_memory import HISTORY_FACTS, SYMPTOM_FACTS, VITAL_RANGES, check_vital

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

# API vital name -> (triage() keyword, working_memory.VITAL_RANGES key)
VITAL_FIELDS: Dict[str, str] = {
    "heart_rate": "heart_rate",
    "spo2": "oxygen_level",
    "temperature": "temperature",
    "respiratory_rate": "respiratory_rate",
    "systolic_bp": "systolic_bp",
}


class ValidationError(ValueError):
    """Raised when a triage request body is malformed."""


def _error(message: str, status: int):
    return jsonify({"error": message}), status


def _parse_flags(raw: Any, fields: Dict[str, str], section: str) -> Dict[str, bool]:
    """Keep the true flags from ``{"fever": true, ...}``. Unknown keys are ignored."""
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
            parsed[key] = True
    return parsed


def _parse_vital(raw: Any, api_name: str) -> Any:
    try:
        return check_vital(VITAL_FIELDS[api_name], raw)
    except ValueError as exc:
        raise ValidationError(f"'vitals.{api_name}' {exc}") from None


def parse_triage_request(body: Any) -> Dict[str, Any]:
    """Validate a triage request body and return keyword arguments for ``triage``."""
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object")

    vitals = body.get("vitals") or {}
    if not isinstance(vitals, dict):
        raise ValidationError("'vitals' must be an object")
    vitals = dict(vitals)
    # The UI sends "spo2"; older clients sent "oxygen_level". Accept both.
    if "spo2" not in vitals and "oxygen_level" in vitals:
        vitals["spo2"] = vitals["oxygen_level"]

    kwargs: Dict[str, Any] = {
        "symptoms": _parse_flags(body.get("symptoms"), SYMPTOM_FACTS, "symptoms"),
        "background": _parse_flags(body.get("history"), HISTORY_FACTS, "history"),
    }
    for api_name, kwarg in VITAL_FIELDS.items():
        kwargs[kwarg] = _parse_vital(vitals.get(api_name), api_name)
    return kwargs


@app.get("/")
def index():
    return send_from_directory(PUBLIC_DIR, "index.html")


# On Vercel, public/ is served by the CDN; this route covers local runs and Docker.
@app.get("/assets/<path:name>")
def assets(name: str):
    return send_from_directory(PUBLIC_DIR / "assets", name)


@app.get("/api/health")
def health():
    return jsonify(
        {"status": "healthy", "service": "medtriage", "rules": len(RULES), "derivation_rules": len(DERIVATION_RULES)}
    )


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
                "category": rule.category,
            }
            for rule in RULES
        ]
    )


@app.get("/api/derivation-rules")
def get_derivation_rules():
    return jsonify(
        [
            {
                "id": rule.rule_id,
                "conditions": rule.conditions,
                "excluded_conditions": rule.excluded_conditions,
                "asserts": rule.asserts,
                "note": rule.note,
            }
            for rule in DERIVATION_RULES
        ]
    )


@app.get("/api/inputs")
def get_inputs():
    """The findings and vitals the engine understands, for building a client form."""
    return jsonify(
        {
            "symptoms": SYMPTOM_FACTS,
            "history": HISTORY_FACTS,
            "vitals": {
                name: {"min": VITAL_RANGES[key][0], "max": VITAL_RANGES[key][1], "whole_number": VITAL_RANGES[key][2]}
                for name, key in VITAL_FIELDS.items()
            },
        }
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
            "facts_from_vitals": result["facts_from_vitals"],
            "derivations": result["derivations"],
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
