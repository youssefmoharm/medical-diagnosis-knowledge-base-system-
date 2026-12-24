# MedTriage

[![CI](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml)

Live: https://medtriage-eta.vercel.app

A small rule-based expert system for triage, built for a knowledge-based systems course. You enter symptoms, vitals and history; the engine forward-chains over 22 derivation rules and 33 diagnostic rules, picks one conclusion when several fire, and shows each chaining step and, for every rule, which conditions were met.

![screenshot](docs/screenshot.png)

Not a medical device. The rules and confidence values are hand-written for teaching, not taken from a clinical protocol.

## How it works

- **Working memory** (`working_memory.py`) turns the input into boolean facts. Vitals set facts from fixed thresholds: heart rate >100 `high_heart_rate`, <50 `low_heart_rate`; SpO₂ <94% `low_oxygen_level`; temperature ≥38 °C `fever`, <35 °C `hypothermia`; respiratory rate ≥22 `rapid_breathing`; systolic BP ≤100 `low_blood_pressure`, ≥180 `severe_hypertension`.
- **Derivation rules** (`DERIVATION_RULES` in `knowledge_base.py`) assert intermediate facts such as `qsofa_positive`, `stroke_sign` or `dehydration_signs`. The engine runs them in cycles until nothing new is added, so a fact derived in one cycle can trigger another rule in the next (`systemic_inflammation` + `qsofa_positive` → `sepsis_screen_positive`).
- **Diagnostic rules** (`RULES`) cover infection, cardiac, respiratory, neuro, GI/urinary and allergy cases. A rule fires when all its conditions are true and none of its excluded facts are (for example, uncomplicated UTI is ruled out by fever or flank pain).
- **Inference** (`inference_engine.py`) collects every diagnostic rule that fires, then sorts by urgency (Critical > High > Medium > Low) and breaks ties on confidence. The first one is the answer; the rest come back as alternatives.
- **Explanation** (`explanation.py`) produces the WHY (which facts and derivations fired which rules) and HOW (how the winner was chosen) text.

The tests (`tests/`) have a scenario for every diagnostic rule, check that each condition is actually needed, that every derivation can fire, that excluded facts block what they should, and that each vital threshold flips at the right value.

`server.py` is a Flask app that validates requests and serves the UI from `public/` (plain HTML/CSS/JS, no build step).

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python server.py          # http://127.0.0.1:5000
pytest -q
```

Or with Docker: `docker build -t medtriage . && docker run -p 5000:5000 medtriage`.

## API

`POST /api/triage`

```bash
curl -s https://medtriage-eta.vercel.app/api/triage -H 'Content-Type: application/json' -d '{
  "symptoms": {"chest_pain": true, "sweating": true, "dizziness": true},
  "vitals":   {"heart_rate": 130},
  "history":  {"history_of_heart_disease": true}
}'
```

Returns the selected rule (`diagnosis`, `urgency`, `confidence`, `action`, `rule_id`), the other rules that fired (`alternatives`), the facts in working memory, the WHY/HOW text, and `evaluation`: one entry per rule with `met`, `missing` and `blocked_by` conditions. `derivations` lists each chaining step with its cycle, and `facts_from_vitals` says which facts came from the vitals.

Symptom keys: `fever`, `fatigue`, `body_aches`, `sweating`, `dizziness`, `fainting`, `confusion`, `rash`, `cough`, `shortness_of_breath`, `wheezing`, `sore_throat`, `runny_nose`, `chest_pain`, `palpitations`, `leg_swelling`, `headache`, `light_sensitivity`, `stiff_neck`, `facial_droop`, `arm_weakness`, `speech_difficulty`, `nausea`, `vomiting`, `diarrhea`, `abdominal_pain`, `painful_urination`, `frequent_urination`, `flank_pain`. History keys: `history_of_asthma`, `history_of_copd`, `history_of_heart_disease`, `history_of_diabetes`, `recent_immobility`. Vitals: `heart_rate` 20–300, `spo2` 50–100, `temperature` 30–45, `respiratory_rate` 4–60, `systolic_bp` 50–260; all optional. Bad input gets a `400` with an `error` message.

`GET /api/rules` and `GET /api/derivation-rules` list the knowledge base, `GET /api/inputs` lists the accepted keys and vital ranges, `GET /api/health` is a liveness check.

## Deployment

Vercel serves `public/` from its CDN and runs the Flask app from `app.py` as a Python function; pushes to `main` deploy to production. The `Dockerfile` and `Procfile` (gunicorn) work on any container or Procfile host. CI runs lint and tests on Python 3.11–3.13, then builds the image and smoke-tests it.

## Limitations

- The rule base is broader now but still far from complete; plenty of common presentations have no rule.
- Facts are true/false only; severity, duration and onset aren't modelled.
- Confidence values are fixed per rule, not calibrated probabilities.

## My role

I built this on my own. I used an AI coding assistant (Claude) along the way, as the commit history shows.

## Licence

[MIT](LICENSE)
