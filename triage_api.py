"""One-call triage: load facts, chain, match, rank, explain."""
from typing import Any, Dict, List, Optional

from explanation import full_explanation
from inference_engine import FiredRule, forward_chain, infer
from knowledge_base import RULES
from working_memory import WorkingMemory


def _fired_to_dict(fr: FiredRule) -> Dict[str, Any]:
    return {
        "rule_id": fr.rule_id,
        "diagnosis": fr.diagnosis,
        "urgency": fr.urgency.value,
        "action": fr.action,
        "confidence": round(fr.confidence, 2),
        "conditions": fr.conditions,
        "is_primary": fr.is_primary,
    }


def _evaluate(facts: Dict[str, bool]) -> List[Dict[str, Any]]:
    """Per-rule match detail: which conditions held, which were missing, what blocked it."""
    rows = []
    for rule in RULES:
        met = [c for c in rule.conditions if facts.get(c, False)]
        rows.append({
            "rule_id": rule.rule_id,
            "met": met,
            "missing": [c for c in rule.conditions if c not in met],
            "blocked_by": [c for c in rule.excluded_conditions if facts.get(c, False)],
            "fired": rule.matches(facts),
        })
    return rows


def triage(
    symptoms: Dict[str, bool],
    heart_rate: Optional[int] = None,
    oxygen_level: Optional[int] = None,
    background: Optional[Dict[str, bool]] = None,
    temperature: Optional[float] = None,
    respiratory_rate: Optional[int] = None,
    systolic_bp: Optional[int] = None,
) -> Dict[str, Any]:
    """Run a full triage cycle and return a JSON-ready result.

    ``symptoms`` and ``background`` map fact keys or display labels to booleans
    (see ``working_memory.SYMPTOM_FACTS`` / ``HISTORY_FACTS``).
    Raises ``ValueError`` for implausible vitals.
    """
    mem = WorkingMemory()
    mem.load(
        symptoms=symptoms or {},
        heart_rate=heart_rate,
        oxygen_level=oxygen_level,
        background=background or {},
        temperature=temperature,
        respiratory_rate=respiratory_rate,
        systolic_bp=systolic_bp,
    )
    derivations = forward_chain(mem)
    fired = infer(RULES, mem, derivations=[])  # facts are already chained
    active = mem.active_facts()
    from_vitals = [fact for fact, source in mem.provenance if source == "vitals"]

    return {
        "status": "match" if fired else "no_match",
        "primary": _fired_to_dict(fired[0]) if fired else None,
        "alternatives": [_fired_to_dict(fr) for fr in fired[1:]],
        "active_facts": active,
        "facts_from_vitals": from_vitals,
        "derivations": [
            {"rule_id": d.rule_id, "asserts": d.asserts, "conditions": d.conditions, "cycle": d.cycle}
            for d in derivations
        ],
        "evaluation": _evaluate(mem.facts),
        "explanation": full_explanation(fired, active, derivations),
    }
