"""Working memory: the fact store for one triage session.

Input arrives as reported findings (symptoms, history) and numeric vitals.
Findings become boolean facts directly; vitals are turned into facts by
fixed thresholds. Derivation rules then add further facts on top
(see ``inference_engine.forward_chain``).
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# Reported findings: fact key -> display label.
SYMPTOM_FACTS: Dict[str, str] = {
    # general
    "fever": "Fever",
    "fatigue": "Fatigue",
    "body_aches": "Body Aches",
    "sweating": "Sweating",
    "dizziness": "Dizziness",
    "fainting": "Fainting",
    "confusion": "Confusion",
    "rash": "Rash",
    # respiratory
    "cough": "Cough",
    "shortness_of_breath": "Shortness of Breath",
    "wheezing": "Wheezing",
    "sore_throat": "Sore Throat",
    "runny_nose": "Runny Nose",
    # cardiovascular
    "chest_pain": "Chest Pain",
    "palpitations": "Palpitations",
    "leg_swelling": "Leg Swelling",
    # neurological
    "headache": "Headache",
    "light_sensitivity": "Light Sensitivity",
    "stiff_neck": "Stiff Neck",
    "facial_droop": "Facial Droop",
    "arm_weakness": "Arm Weakness",
    "speech_difficulty": "Speech Difficulty",
    # gastrointestinal / urinary
    "nausea": "Nausea",
    "vomiting": "Vomiting",
    "diarrhea": "Diarrhea",
    "abdominal_pain": "Abdominal Pain",
    "painful_urination": "Painful Urination",
    "frequent_urination": "Frequent Urination",
    "flank_pain": "Flank Pain",
}

HISTORY_FACTS: Dict[str, str] = {
    "history_of_asthma": "History of Asthma",
    "history_of_copd": "History of COPD",
    "history_of_heart_disease": "History of Heart Disease",
    "history_of_diabetes": "History of Diabetes",
    "recent_immobility": "Recent Immobility or Surgery",
}

# Display label -> fact key. Kept for callers that pass labels.
FACT_KEYS: Dict[str, str] = {label: key for key, label in {**SYMPTOM_FACTS, **HISTORY_FACTS}.items()}

# Vital: (min, max, whole_number_only). Values outside the range are rejected as implausible.
VITAL_RANGES: Dict[str, Tuple[float, float, bool]] = {
    "heart_rate": (20, 300, True),        # bpm
    "oxygen_level": (50, 100, True),      # SpO2 %
    "temperature": (30.0, 45.0, False),   # degrees C
    "respiratory_rate": (4, 60, True),    # breaths/min
    "systolic_bp": (50, 260, True),       # mmHg
}

# Thresholds that turn vitals into facts.
HEART_RATE_HIGH_THRESHOLD = 100   # > 100 bpm: high_heart_rate
HEART_RATE_LOW_THRESHOLD = 50     # < 50 bpm: low_heart_rate
OXYGEN_LOW_THRESHOLD = 94         # < 94 %: low_oxygen_level
FEVER_THRESHOLD = 38.0            # >= 38.0 C: fever
HYPOTHERMIA_THRESHOLD = 35.0      # < 35.0 C: hypothermia
RAPID_BREATHING_THRESHOLD = 22    # >= 22 /min: rapid_breathing (qSOFA)
LOW_BP_THRESHOLD = 100            # <= 100 mmHg: low_blood_pressure (qSOFA)
SEVERE_HYPERTENSION_THRESHOLD = 180  # >= 180 mmHg: severe_hypertension


def check_vital(name: str, value: Any) -> Optional[float]:
    """Return ``value`` as a number, ``None`` if absent, or raise ``ValueError``.

    The error message is the reason only ("must be a number"), so callers can
    prefix it with the field name they expose.
    """
    if value is None or value == "":
        return None
    low, high, whole = VITAL_RANGES[name]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("must be a number")
    try:
        number = float(value)
    except ValueError:
        raise ValueError("must be a number") from None
    if number != number:  # NaN
        raise ValueError("must be a number")
    if whole and not number.is_integer():
        raise ValueError("must be a whole number")
    if not low <= number <= high:
        raise ValueError(f"must be between {low:g} and {high:g}")
    return int(number) if whole else round(number, 1)


@dataclass
class WorkingMemory:
    facts: Dict[str, bool] = field(default_factory=dict)
    # How each non-input fact got here, in order: (fact, source) where source is
    # "vitals" or a derivation rule id. Filled by load() and forward_chain().
    provenance: List[Tuple[str, str]] = field(default_factory=list)

    def _set(self, key: str, source: str) -> None:
        if not self.facts.get(key):
            self.facts[key] = True
            self.provenance.append((key, source))

    def load(
        self,
        symptoms: Dict[str, bool],
        heart_rate: Any = None,
        oxygen_level: Any = None,
        background: Optional[Dict[str, bool]] = None,
        temperature: Any = None,
        respiratory_rate: Any = None,
        systolic_bp: Any = None,
    ) -> None:
        """Validate inputs and populate the fact store.

        ``symptoms`` and ``background`` map fact keys (``"chest_pain"``) or
        display labels (``"Chest Pain"``) to booleans. Unknown names are ignored.
        """
        self.facts.clear()
        self.provenance.clear()

        for name, value in {**(symptoms or {}), **(background or {})}.items():
            key = name if name in SYMPTOM_FACTS or name in HISTORY_FACTS else FACT_KEYS.get(name)
            if key and value:
                self.facts[key] = True

        raw = {
            "heart_rate": heart_rate, "oxygen_level": oxygen_level, "temperature": temperature,
            "respiratory_rate": respiratory_rate, "systolic_bp": systolic_bp,
        }
        checked: Dict[str, Any] = {}
        for name, value in raw.items():
            try:
                checked[name] = check_vital(name, value)
            except ValueError as exc:
                raise ValueError(f"Invalid vital sign: {name} {exc}") from None
        hr, spo2, temp = checked["heart_rate"], checked["oxygen_level"], checked["temperature"]
        rr, sbp = checked["respiratory_rate"], checked["systolic_bp"]

        if hr is not None:
            if hr > HEART_RATE_HIGH_THRESHOLD:
                self._set("high_heart_rate", "vitals")
            if hr < HEART_RATE_LOW_THRESHOLD:
                self._set("low_heart_rate", "vitals")
        if spo2 is not None and spo2 < OXYGEN_LOW_THRESHOLD:
            self._set("low_oxygen_level", "vitals")
        if temp is not None:
            if temp >= FEVER_THRESHOLD:
                self._set("fever", "vitals")
            if temp < HYPOTHERMIA_THRESHOLD:
                self._set("hypothermia", "vitals")
        if rr is not None and rr >= RAPID_BREATHING_THRESHOLD:
            self._set("rapid_breathing", "vitals")
        if sbp is not None:
            if sbp <= LOW_BP_THRESHOLD:
                self._set("low_blood_pressure", "vitals")
            if sbp >= SEVERE_HYPERTENSION_THRESHOLD:
                self._set("severe_hypertension", "vitals")

    def get(self, key: str, default: bool = False) -> bool:
        return self.facts.get(key, default)

    def active_facts(self) -> List[str]:
        """Fact keys that are currently true, in the order they were asserted."""
        return [k for k, v in self.facts.items() if v]

    def __repr__(self) -> str:
        return f"WorkingMemory(active={self.active_facts()})"
