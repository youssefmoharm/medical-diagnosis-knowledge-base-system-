# MedTriage

[![CI](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/medical-diagnosis-knowledge-base-system-/actions/workflows/ci.yml)

Live: https://medtriage-eta.vercel.app

A small rule-based expert system for triage, built for a knowledge-based systems course. You enter symptoms, vitals and history; the engine forward-chains over 10 IF-THEN rules, picks one conclusion when several fire, and shows for every rule which conditions were met.

![screenshot](docs/screenshot.png)

Not a medical device. The rules and confidence values are hand-written for teaching, not taken from a clinical protocol.

## How it works

- **Working memory** (`working_memory.py`) turns the input into boolean facts. Two facts are derived from vitals: heart rate above 100 bpm sets `high_heart_rate`, SpO₂ below 94% sets `low_oxygen_level`.
- **Knowledge base** (`knowledge_base.py`) holds the rules. A rule fires when all its conditions are true and none of its excluded facts are (migraine and common cold are ruled out by fever).
- **Inference** (`inference_engine.py`) collects every rule that fires, then sorts by urgency (Critical > High > Medium > Low) and breaks ties on confidence. The first one is the answer; the rest come back as alternatives.
- **Explanation** (`explanation.py`) produces the WHY (which facts fired which rules) and HOW (how the winner was chosen) text.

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

Returns the selected rule (`diagnosis`, `urgency`, `confidence`, `action`, `rule_id`), the other rules that fired (`alternatives`), the facts in working memory, the WHY/HOW text, and `evaluation`: one entry per rule with `met`, `missing` and `blocked_by` conditions.

Symptom keys: `fever`, `cough`, `fatigue`, `shortness_of_breath`, `headache`, `nausea`, `chest_pain`, `sore_throat`, `sweating`, `dizziness`, `light_sensitivity`, `abdominal_pain`. History keys: `history_of_asthma`, `history_of_heart_disease`. `heart_rate` must be 20–300, `spo2` 50–100. Bad input gets a `400` with an `error` message.

`GET /api/rules` lists the rules, `GET /api/health` is a liveness check.

## Deployment

Vercel serves `public/` from its CDN and runs the Flask app from `app.py` as a Python function; pushes to `main` deploy to production. The `Dockerfile` and `Procfile` (gunicorn) work on any container or Procfile host. CI runs lint and tests on Python 3.11–3.13, then builds the image and smoke-tests it.

## Limitations

- 10 rules is a teaching-sized knowledge base.
- Facts are true/false only; severity, duration and onset aren't modelled.
- Confidence values are fixed per rule, not calibrated probabilities.

## My role

I built this on my own. I used an AI coding assistant (Claude) along the way, as the commit history shows.

## Licence

[MIT](LICENSE)
