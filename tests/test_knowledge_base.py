"""Knowledge-base integrity, one case per rule, forward chaining and vital thresholds."""
import re

import pytest

from inference_engine import forward_chain, infer
from knowledge_base import DERIVATION_RULES, RULES, VITAL_FACTS, DerivationRule
from scenarios import SCENARIOS
from triage_api import triage
from working_memory import HISTORY_FACTS, SYMPTOM_FACTS, WorkingMemory

INPUT_FACTS = set(SYMPTOM_FACTS) | set(HISTORY_FACTS)
DERIVED_FACTS = {r.asserts for r in DERIVATION_RULES}
KNOWN_FACTS = INPUT_FACTS | set(VITAL_FACTS) | DERIVED_FACTS


def _all_conditions(rule):
    return list(rule.conditions) + list(rule.excluded_conditions)


# ── integrity ──────────────────────────────────────────────────────────

def test_rule_ids_are_unique_and_sequential():
    assert [r.rule_id for r in RULES] == [f"R{i:02d}" for i in range(1, len(RULES) + 1)]
    d_ids = sorted(r.rule_id for r in DERIVATION_RULES)
    assert d_ids == [f"D{i:02d}" for i in range(1, len(DERIVATION_RULES) + 1)]


@pytest.mark.parametrize("rule", RULES + DERIVATION_RULES, ids=lambda r: r.rule_id)
def test_every_condition_is_a_known_fact(rule):
    # Catches typos such as "shortness_of_breathe" that would make a rule unreachable.
    unknown = [c for c in _all_conditions(rule) if c not in KNOWN_FACTS]
    assert not unknown, f"{rule.rule_id} uses unknown facts {unknown}"


def test_every_input_and_derived_fact_is_used_by_some_rule():
    used = {c for r in RULES + DERIVATION_RULES for c in _all_conditions(r)}
    assert INPUT_FACTS - used == set(), "inputs no rule looks at"
    assert DERIVED_FACTS - used == set(), "derived facts no rule looks at"
    assert set(VITAL_FACTS) - used == set(), "vital facts no rule looks at"


def test_derivations_never_assert_an_input_fact():
    # Input facts come from the user; rules only add new, derived facts.
    assert not DERIVED_FACTS & INPUT_FACTS


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_rule_fields_are_sane(rule):
    assert 0 < rule.confidence <= 1
    assert rule.conditions, "a rule with no conditions would always fire"
    assert not set(rule.conditions) & set(rule.excluded_conditions)
    assert rule.action.strip() and rule.diagnosis.strip()


# ── one realistic case per rule ────────────────────────────────────────

def test_every_rule_has_a_scenario():
    assert sorted(s[0] for s in SCENARIOS) == sorted(r.rule_id for r in RULES)


@pytest.mark.parametrize("rule_id, inputs, vitals, primary", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_scenario_fires_rule_and_ranks_as_expected(rule_id, inputs, vitals, primary):
    result = triage({k: True for k in inputs}, **vitals)
    fired = [result["primary"]["rule_id"]] + [a["rule_id"] for a in result["alternatives"]]
    assert rule_id in fired
    assert fired[0] == primary


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_each_reported_condition_is_necessary(rule):
    # Dropping any one of the rule's own input conditions from its scenario
    # must stop it firing, so no condition is dead weight.
    _, inputs, vitals, _ = next(s for s in SCENARIOS if s[0] == rule.rule_id)
    for dropped in [c for c in rule.conditions if c in inputs]:
        result = triage({k: True for k in inputs if k != dropped}, **vitals)
        row = next(e for e in result["evaluation"] if e["rule_id"] == rule.rule_id)
        assert not row["fired"], f"{rule.rule_id} still fires without {dropped}"


# ── forward chaining ───────────────────────────────────────────────────

@pytest.mark.parametrize("rule", DERIVATION_RULES, ids=lambda r: r.rule_id)
def test_every_derivation_rule_fires(rule):
    memory = WorkingMemory(facts={c: True for c in rule.conditions})
    trace = forward_chain(memory)
    assert memory.facts[rule.asserts]
    assert any(d.asserts == rule.asserts for d in trace)


def test_sepsis_needs_two_cycles():
    result = triage({"confusion": True}, temperature=39.2, heart_rate=118, respiratory_rate=26, systolic_bp=92)
    cycles = {d["asserts"]: d["cycle"] for d in result["derivations"]}
    assert cycles["qsofa_positive"] == 1
    assert cycles["systemic_inflammation"] == 1
    assert cycles["sepsis_screen_positive"] == 2
    assert result["facts_from_vitals"] == ["high_heart_rate", "fever", "rapid_breathing", "low_blood_pressure"]
    assert "cycle 2" in result["explanation"]["why"]


def test_each_derived_fact_is_asserted_once():
    # D01, D02 and D03 all conclude qsofa_positive; it should be recorded once.
    result = triage({"confusion": True}, respiratory_rate=26, systolic_bp=90)
    assert [d["asserts"] for d in result["derivations"]].count("qsofa_positive") == 1


def test_no_derivations_when_nothing_applies():
    result = triage({"cough": True, "sore_throat": True})
    assert result["derivations"] == []
    assert "no derivation rule applied" in result["explanation"]["how"]


def test_chaining_stops_on_a_cycle_of_rules():
    loop = [DerivationRule("X1", ["a"], "b", ""), DerivationRule("X2", ["b"], "a", "")]
    memory = WorkingMemory(facts={"a": True})
    trace = forward_chain(memory, loop)
    assert [d.asserts for d in trace] == ["b"]


def test_infer_runs_chaining_itself():
    memory = WorkingMemory(facts={"facial_droop": True})
    fired = infer(RULES, memory)
    assert fired[0].rule_id == "R13"


# ── excluded conditions ────────────────────────────────────────────────

@pytest.mark.parametrize(
    "inputs, vitals, blocked, by",
    [
        (["confusion"], {"temperature": 39.2, "heart_rate": 118, "respiratory_rate": 26, "systolic_bp": 92}, "R12", "sepsis_screen_positive"),
        (["headache"], {"systolic_bp": 200}, "R23", "hypertensive_symptoms"),
        (["vomiting", "diarrhea", "dizziness"], {}, "R26", "dehydration_signs"),
        (["painful_urination", "frequent_urination", "fever"], {}, "R28", "fever"),
        (["rash", "wheezing"], {"systolic_bp": 85}, "R32", "low_blood_pressure"),
        (["runny_nose", "cough", "fever"], {}, "R18", "fever"),
        (["headache", "confusion"], {"temperature": 38.4}, "R15", "fever"),
    ],
)
def test_excluded_condition_blocks(inputs, vitals, blocked, by):
    result = triage({k: True for k in inputs}, **vitals)
    row = next(e for e in result["evaluation"] if e["rule_id"] == blocked)
    assert not row["fired"]
    assert by in row["blocked_by"]


# ── vital-sign thresholds ──────────────────────────────────────────────

@pytest.mark.parametrize(
    "vital, value, fact, expected",
    [
        ("heart_rate", 100, "high_heart_rate", False),
        ("heart_rate", 101, "high_heart_rate", True),
        ("heart_rate", 50, "low_heart_rate", False),
        ("heart_rate", 49, "low_heart_rate", True),
        ("oxygen_level", 94, "low_oxygen_level", False),
        ("oxygen_level", 93, "low_oxygen_level", True),
        ("temperature", 37.9, "fever", False),
        ("temperature", 38.0, "fever", True),
        ("temperature", 35.0, "hypothermia", False),
        ("temperature", 34.9, "hypothermia", True),
        ("respiratory_rate", 21, "rapid_breathing", False),
        ("respiratory_rate", 22, "rapid_breathing", True),
        ("systolic_bp", 101, "low_blood_pressure", False),
        ("systolic_bp", 100, "low_blood_pressure", True),
        ("systolic_bp", 179, "severe_hypertension", False),
        ("systolic_bp", 180, "severe_hypertension", True),
    ],
)
def test_vital_thresholds(vital, value, fact, expected):
    memory = WorkingMemory()
    memory.load(symptoms={}, **{vital: value})
    assert memory.get(fact) is expected


def test_reported_fever_is_kept_when_temperature_is_normal():
    memory = WorkingMemory()
    memory.load(symptoms={"fever": True}, temperature=37.0)
    assert memory.get("fever")


@pytest.mark.parametrize(
    "vital, value",
    [("temperature", 29.9), ("temperature", 45.1), ("respiratory_rate", 3), ("respiratory_rate", 20.5),
     ("systolic_bp", 49), ("systolic_bp", 261), ("temperature", "warm"), ("systolic_bp", True)],
)
def test_implausible_vitals_rejected(vital, value):
    with pytest.raises(ValueError, match=re.escape(vital)):
        WorkingMemory().load(symptoms={}, **{vital: value})


def test_labels_and_keys_both_accepted():
    by_label = WorkingMemory(); by_label.load(symptoms={"Chest Pain": True}, background={"History of COPD": True})
    by_key = WorkingMemory(); by_key.load(symptoms={"chest_pain": True}, background={"history_of_copd": True})
    assert by_label.facts == by_key.facts == {"chest_pain": True, "history_of_copd": True}
