"""The knowledge base: derivation rules and diagnostic rules.

Two kinds of production rule:

* ``DerivationRule`` (D01, D02, ...) concludes a new *fact*, such as
  ``qsofa_positive`` or ``stroke_sign``. The engine fires these repeatedly
  until no new facts appear, so one derived fact can feed another rule
  (forward chaining).
* ``Rule`` (R01, R02, ...) concludes a triage *outcome* with an urgency,
  a recommended action and a confidence. These are matched against the
  final set of facts and ranked by conflict resolution.

The rules are written for teaching knowledge-based systems. Several follow
well-known red-flag screens (qSOFA for sepsis, FAST for stroke, Wells-style
risk factors for venous thrombosis), simplified to true/false facts. They are
not a clinical protocol.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List


class Urgency(str, Enum):
    LOW      = "Low"
    MEDIUM   = "Medium"
    HIGH     = "High"
    CRITICAL = "Critical"

    def rank(self) -> int:
        return {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}[self.value]

    def __lt__(self, other):  return self.rank() < other.rank()
    def __le__(self, other):  return self.rank() <= other.rank()
    def __gt__(self, other):  return self.rank() > other.rank()
    def __ge__(self, other):  return self.rank() >= other.rank()


def _matches(conditions: List[str], excluded: List[str], facts: dict) -> bool:
    return all(facts.get(c, False) for c in conditions) and not any(facts.get(c, False) for c in excluded)


@dataclass
class DerivationRule:
    """IF all ``conditions`` (and none of ``excluded_conditions``) THEN assert ``asserts``."""
    rule_id    : str
    conditions : List[str]
    asserts    : str
    note       : str
    excluded_conditions: List[str] = field(default_factory=list)

    def matches(self, facts: dict) -> bool:
        return _matches(self.conditions, self.excluded_conditions, facts)


@dataclass
class Rule:
    """IF all ``conditions`` (and none of ``excluded_conditions``) THEN ``diagnosis``."""
    rule_id    : str
    conditions : List[str]
    diagnosis  : str
    urgency    : Urgency
    action     : str
    confidence : float = 1.0
    excluded_conditions: List[str] = field(default_factory=list)
    category   : str = "General"

    def matches(self, facts: dict) -> bool:
        return _matches(self.conditions, self.excluded_conditions, facts)


# ── Derivation rules ─────────────────────────────────────────────────────
# Several rules can assert the same fact; that is how OR is expressed.

DERIVATION_RULES: List[DerivationRule] = [
    # qSOFA: at least two of rapid breathing, low systolic BP, altered mentation.
    DerivationRule("D01", ["rapid_breathing", "low_blood_pressure"], "qsofa_positive", "qSOFA: RR ≥ 22 and SBP ≤ 100"),
    DerivationRule("D02", ["rapid_breathing", "confusion"], "qsofa_positive", "qSOFA: RR ≥ 22 and altered mentation"),
    DerivationRule("D03", ["low_blood_pressure", "confusion"], "qsofa_positive", "qSOFA: SBP ≤ 100 and altered mentation"),
    # Systemic inflammatory response: abnormal temperature with tachycardia.
    DerivationRule("D04", ["fever", "high_heart_rate"], "systemic_inflammation", "fever with tachycardia"),
    DerivationRule("D05", ["hypothermia", "high_heart_rate"], "systemic_inflammation", "low temperature with tachycardia"),
    # Sepsis screen: needs both of the facts above, so it is reached in a later cycle.
    DerivationRule("D22", ["systemic_inflammation", "qsofa_positive"], "sepsis_screen_positive", "inflammatory response plus qSOFA"),
    # FAST stroke screen: any one sign is enough.
    DerivationRule("D06", ["facial_droop"], "stroke_sign", "FAST: face"),
    DerivationRule("D07", ["arm_weakness"], "stroke_sign", "FAST: arm"),
    DerivationRule("D08", ["speech_difficulty"], "stroke_sign", "FAST: speech"),
    # Meningism.
    DerivationRule("D09", ["headache", "stiff_neck"], "meningeal_irritation", "headache with neck stiffness"),
    DerivationRule("D10", ["stiff_neck", "light_sensitivity"], "meningeal_irritation", "neck stiffness with photophobia"),
    # Airways.
    DerivationRule("D11", ["wheezing", "shortness_of_breath"], "bronchospasm", "wheeze with breathlessness"),
    DerivationRule("D12", ["history_of_asthma"], "chronic_lung_disease", "known asthma"),
    DerivationRule("D13", ["history_of_copd"], "chronic_lung_disease", "known COPD"),
    # Urinary tract.
    DerivationRule("D14", ["painful_urination", "frequent_urination"], "urinary_infection_signs", "dysuria with frequency"),
    # Fluid loss.
    DerivationRule("D15", ["vomiting", "diarrhea"], "fluid_loss", "vomiting and diarrhoea"),
    DerivationRule("D16", ["fluid_loss", "dizziness"], "dehydration_signs", "fluid loss with dizziness"),
    DerivationRule("D17", ["fluid_loss", "high_heart_rate"], "dehydration_signs", "fluid loss with tachycardia"),
    # Venous thrombosis risk.
    DerivationRule("D18", ["leg_swelling", "recent_immobility"], "dvt_risk", "unilateral leg swelling after immobility"),
    # Severe hypertension with a symptom suggesting organ involvement.
    DerivationRule("D19", ["severe_hypertension", "headache"], "hypertensive_symptoms", "SBP ≥ 180 with headache"),
    DerivationRule("D20", ["severe_hypertension", "chest_pain"], "hypertensive_symptoms", "SBP ≥ 180 with chest pain"),
    DerivationRule("D21", ["severe_hypertension", "confusion"], "hypertensive_symptoms", "SBP ≥ 180 with confusion"),
]


# ── Diagnostic rules ─────────────────────────────────────────────────────
# R01–R10 are the original rule base and keep their ids and meaning.

RULES: List[Rule] = [
    Rule(
        rule_id    = "R01",
        conditions = ["fever", "cough", "fatigue"],
        diagnosis  = "Flu",
        urgency    = Urgency.MEDIUM,
        action     = "Rest at home, stay hydrated, monitor temperature.",
        confidence = 0.80,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R02",
        conditions = ["fever", "cough", "shortness_of_breath"],
        diagnosis  = "COVID-19",
        urgency    = Urgency.HIGH,
        action     = "Get tested immediately and self-isolate.",
        confidence = 0.90,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R03",
        conditions = ["headache", "nausea"],
        excluded_conditions = ["fever"],
        diagnosis  = "Migraine",
        urgency    = Urgency.LOW,
        action     = "Rest in a quiet, dark room and take over-the-counter pain relief.",
        confidence = 0.70,
        category   = "Neurological",
    ),
    Rule(
        rule_id    = "R04",
        conditions = ["chest_pain", "high_heart_rate"],
        diagnosis  = "Possible Heart Issue",
        urgency    = Urgency.CRITICAL,
        action     = "Seek emergency care immediately.",
        confidence = 0.95,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R05",
        conditions = ["cough", "sore_throat"],
        excluded_conditions = ["fever"],
        diagnosis  = "Common Cold",
        urgency    = Urgency.LOW,
        action     = "Home care - fluids, rest, throat lozenges.",
        confidence = 0.75,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R06",
        conditions = ["fever", "cough", "shortness_of_breath", "history_of_asthma"],
        diagnosis  = "Asthma Complication",
        urgency    = Urgency.HIGH,
        action     = "Seek urgent medical consultation and monitor breathing closely.",
        confidence = 0.88,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R07",
        conditions = ["chest_pain", "sweating", "dizziness", "history_of_heart_disease"],
        diagnosis  = "Possible Heart Attack",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services (911 / 123) immediately.",
        confidence = 0.97,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R08",
        conditions = ["headache", "fever", "light_sensitivity"],
        diagnosis  = "Possible Meningitis",
        urgency    = Urgency.CRITICAL,
        action     = "Go to the emergency department immediately.",
        confidence = 0.92,
        category   = "Neurological",
    ),
    Rule(
        rule_id    = "R09",
        conditions = ["abdominal_pain", "fever", "nausea"],
        diagnosis  = "Appendicitis / GI Infection",
        urgency    = Urgency.HIGH,
        action     = "Visit an urgent care clinic or emergency room promptly.",
        confidence = 0.80,
        category   = "Gastrointestinal",
    ),
    Rule(
        rule_id    = "R10",
        conditions = ["shortness_of_breath", "low_oxygen_level"],
        diagnosis  = "Respiratory Distress",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services and seek immediate care.",
        confidence = 0.95,
        category   = "Respiratory",
    ),
    # ── sepsis ──
    Rule(
        rule_id    = "R11",
        conditions = ["sepsis_screen_positive"],
        diagnosis  = "Possible Sepsis",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services. Say you are worried about sepsis.",
        confidence = 0.93,
        category   = "Infection",
    ),
    Rule(
        rule_id    = "R12",
        conditions = ["fever", "qsofa_positive"],
        excluded_conditions = ["sepsis_screen_positive"],
        diagnosis  = "Infection with Organ Stress",
        urgency    = Urgency.HIGH,
        action     = "Get urgent medical assessment today; go to the emergency department if it worsens.",
        confidence = 0.82,
        category   = "Infection",
    ),
    # ── neurological ──
    Rule(
        rule_id    = "R13",
        conditions = ["stroke_sign"],
        diagnosis  = "Possible Stroke",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services now and note the time the symptoms started.",
        confidence = 0.93,
        category   = "Neurological",
    ),
    Rule(
        rule_id    = "R14",
        conditions = ["fever", "meningeal_irritation"],
        diagnosis  = "Possible Bacterial Meningitis",
        urgency    = Urgency.CRITICAL,
        action     = "Go to the emergency department immediately.",
        confidence = 0.96,
        category   = "Neurological",
    ),
    Rule(
        rule_id    = "R15",
        conditions = ["headache", "confusion"],
        excluded_conditions = ["fever"],
        diagnosis  = "Headache with Altered Mental State",
        urgency    = Urgency.HIGH,
        action     = "Get urgent medical assessment; do not drive.",
        confidence = 0.78,
        category   = "Neurological",
    ),
    # ── respiratory ──
    Rule(
        rule_id    = "R16",
        conditions = ["bronchospasm", "chronic_lung_disease"],
        diagnosis  = "Asthma / COPD Flare-up",
        urgency    = Urgency.HIGH,
        action     = "Use your reliever inhaler as prescribed and contact a clinician today.",
        confidence = 0.86,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R17",
        conditions = ["bronchospasm", "low_oxygen_level"],
        diagnosis  = "Severe Bronchospasm",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services; sit upright and use a reliever inhaler if you have one.",
        confidence = 0.92,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R18",
        conditions = ["runny_nose", "cough"],
        excluded_conditions = ["fever", "shortness_of_breath"],
        diagnosis  = "Viral Upper Respiratory Infection",
        urgency    = Urgency.LOW,
        action     = "Rest and fluids; see a clinician if it lasts more than 10 days.",
        confidence = 0.72,
        category   = "Respiratory",
    ),
    Rule(
        rule_id    = "R19",
        conditions = ["fever", "body_aches", "fatigue"],
        excluded_conditions = ["shortness_of_breath"],
        diagnosis  = "Influenza-like Illness",
        urgency    = Urgency.MEDIUM,
        action     = "Rest, fluids and fever control; seek care if breathing becomes difficult.",
        confidence = 0.78,
        category   = "Respiratory",
    ),
    # ── cardiovascular ──
    Rule(
        rule_id    = "R20",
        conditions = ["dvt_risk"],
        diagnosis  = "Possible Deep Vein Thrombosis",
        urgency    = Urgency.HIGH,
        action     = "Get same-day medical assessment for a scan.",
        confidence = 0.75,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R21",
        conditions = ["dvt_risk", "shortness_of_breath", "high_heart_rate"],
        diagnosis  = "Possible Pulmonary Embolism",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services immediately.",
        confidence = 0.88,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R22",
        conditions = ["hypertensive_symptoms"],
        diagnosis  = "Hypertensive Emergency",
        urgency    = Urgency.CRITICAL,
        action     = "Go to the emergency department now.",
        confidence = 0.87,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R23",
        conditions = ["severe_hypertension"],
        excluded_conditions = ["hypertensive_symptoms"],
        diagnosis  = "Severe High Blood Pressure",
        urgency    = Urgency.HIGH,
        action     = "Recheck after 5 minutes of rest and contact a clinician today.",
        confidence = 0.80,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R24",
        conditions = ["palpitations", "fainting"],
        diagnosis  = "Possible Arrhythmia",
        urgency    = Urgency.HIGH,
        action     = "Get an ECG and urgent medical assessment today.",
        confidence = 0.80,
        category   = "Cardiovascular",
    ),
    Rule(
        rule_id    = "R25",
        conditions = ["low_heart_rate", "dizziness"],
        diagnosis  = "Symptomatic Slow Heart Rate",
        urgency    = Urgency.HIGH,
        action     = "Sit or lie down and get urgent medical assessment.",
        confidence = 0.78,
        category   = "Cardiovascular",
    ),
    # ── gastrointestinal / urinary ──
    Rule(
        rule_id    = "R26",
        conditions = ["fluid_loss"],
        excluded_conditions = ["dehydration_signs"],
        diagnosis  = "Gastroenteritis",
        urgency    = Urgency.LOW,
        action     = "Small, frequent sips of oral rehydration solution; rest.",
        confidence = 0.74,
        category   = "Gastrointestinal",
    ),
    Rule(
        rule_id    = "R27",
        conditions = ["dehydration_signs"],
        diagnosis  = "Gastroenteritis with Dehydration",
        urgency    = Urgency.MEDIUM,
        action     = "Oral rehydration now; seek care if you can't keep fluids down.",
        confidence = 0.80,
        category   = "Gastrointestinal",
    ),
    Rule(
        rule_id    = "R28",
        conditions = ["urinary_infection_signs"],
        excluded_conditions = ["fever", "flank_pain"],
        diagnosis  = "Urinary Tract Infection",
        urgency    = Urgency.MEDIUM,
        action     = "See a GP or pharmacist; antibiotics may be needed.",
        confidence = 0.80,
        category   = "Renal / Urinary",
    ),
    Rule(
        rule_id    = "R29",
        conditions = ["fever", "flank_pain"],
        diagnosis  = "Possible Kidney Infection",
        urgency    = Urgency.HIGH,
        action     = "Get same-day medical assessment.",
        confidence = 0.82,
        category   = "Renal / Urinary",
    ),
    Rule(
        rule_id    = "R30",
        conditions = ["history_of_diabetes", "vomiting", "rapid_breathing"],
        diagnosis  = "Possible Diabetic Ketoacidosis",
        urgency    = Urgency.CRITICAL,
        action     = "Check blood glucose and ketones if you can, and go to the emergency department.",
        confidence = 0.85,
        category   = "Metabolic",
    ),
    # ── other ──
    Rule(
        rule_id    = "R31",
        conditions = ["rash", "wheezing", "low_blood_pressure"],
        diagnosis  = "Possible Anaphylaxis",
        urgency    = Urgency.CRITICAL,
        action     = "Use an adrenaline auto-injector if prescribed and call emergency services.",
        confidence = 0.92,
        category   = "Allergy",
    ),
    Rule(
        rule_id    = "R32",
        conditions = ["rash", "wheezing"],
        excluded_conditions = ["low_blood_pressure"],
        diagnosis  = "Allergic Reaction",
        urgency    = Urgency.HIGH,
        action     = "Take an antihistamine if available and get urgent advice; call emergency services if breathing worsens.",
        confidence = 0.80,
        category   = "Allergy",
    ),
    Rule(
        rule_id    = "R33",
        conditions = ["hypothermia", "confusion"],
        diagnosis  = "Hypothermia",
        urgency    = Urgency.CRITICAL,
        action     = "Call emergency services; move somewhere warm and remove wet clothing.",
        confidence = 0.88,
        category   = "Environmental",
    ),
]

# Facts the engine can derive from numeric vitals (see working_memory.py).
VITAL_FACTS = [
    "high_heart_rate", "low_heart_rate", "low_oxygen_level",
    "fever", "hypothermia", "rapid_breathing",
    "low_blood_pressure", "severe_hypertension",
]
