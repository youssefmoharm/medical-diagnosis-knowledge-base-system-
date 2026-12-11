"""Unit tests for the knowledge base, working memory and inference engine."""
import pytest

from inference_engine import infer, run_triage
from knowledge_base import RULES, Urgency
from triage_api import triage
from working_memory import WorkingMemory


def test_rule_ids_are_unique():
    ids = [r.rule_id for r in RULES]
    assert len(ids) == len(set(ids)) == 10


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_every_rule_can_fire(rule):
    memory = WorkingMemory(facts={c: True for c in rule.conditions})
    fired = {fr.rule_id for fr in infer(RULES, memory)}
    assert rule.rule_id in fired


def test_excluded_condition_blocks_rule():
    # Migraine (R03) requires headache + nausea and NO fever.
    fired = run_triage({"Headache": True, "Nausea": True, "Fever": True})
    assert "R03" not in {fr.rule_id for fr in fired}


def test_conflict_resolution_prefers_urgency_then_confidence():
    fired = run_triage({"Fever": True, "Cough": True, "Fatigue": True, "Shortness of Breath": True})
    assert fired[0].diagnosis == "COVID-19"  # High beats Medium (Flu)
    assert fired[0].is_primary
    ranks = [(fr.urgency.rank(), fr.confidence) for fr in fired]
    assert ranks == sorted(ranks, reverse=True)


def test_heart_rate_threshold_is_strict():
    assert not run_triage({"Chest Pain": True}, heart_rate=100)
    fired = run_triage({"Chest Pain": True}, heart_rate=101)
    assert fired[0].rule_id == "R04"
    assert fired[0].urgency is Urgency.CRITICAL


def test_low_oxygen_triggers_respiratory_distress():
    fired = run_triage({"Shortness of Breath": True}, oxygen_level=88)
    assert fired[0].rule_id == "R10"


@pytest.mark.parametrize("hr", [10, 400, "abc"])
def test_working_memory_rejects_implausible_heart_rate(hr):
    with pytest.raises(ValueError):
        WorkingMemory().load(symptoms={}, heart_rate=hr)


def test_triage_no_match_shape():
    result = triage(symptoms={})
    assert result["status"] == "no_match"
    assert result["primary"] is None
    assert "No rules matched" in result["explanation"]["why"]
