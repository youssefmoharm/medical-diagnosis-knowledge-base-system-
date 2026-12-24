"""WHY / HOW explanations for a triage result, as plain text."""
from typing import Dict, List, Optional

from inference_engine import Derivation, FiredRule


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def full_explanation(
    fired_rules: List[FiredRule],
    active_facts: List[str],
    derivations: Optional[List[Derivation]] = None,
) -> Dict[str, str]:
    """Return ``{"why": ..., "how": ...}`` for the ranked ``fired_rules``.

    WHY lists the facts in working memory, how any derived facts were reached,
    and the conditions each fired rule needed. HOW describes the chaining,
    match and conflict-resolution steps.
    """
    derivations = derivations or []
    facts = ", ".join(active_facts) if active_facts else "none"
    why = [f"Facts in working memory: {facts}."]
    for d in derivations:
        why.append(f"{d.rule_id} derived {d.asserts} from {' AND '.join(d.conditions)} (cycle {d.cycle}).")
    if not fired_rules:
        why.append("No rules matched: none has all of its conditions satisfied.")
    for fr in fired_rules:
        verb = "is true" if len(fr.conditions) == 1 else "are all true"
        line = f"{fr.rule_id} ({fr.diagnosis}) fired: {' AND '.join(fr.conditions)} {verb}"
        if fr.rule.excluded_conditions:
            line += f", and {', '.join(fr.rule.excluded_conditions)} is absent"
        why.append(line + ".")

    how = []
    if derivations:
        cycles = max(d.cycle for d in derivations)
        how.append(f"Forward chaining added {len(derivations)} derived fact(s) in {cycles} cycle(s), then stopped when no rule added anything new.")
    else:
        how.append("Forward chaining: no derivation rule applied.")
    how.append(f"Matched {len(active_facts)} fact(s) against every diagnostic rule; {len(fired_rules)} rule(s) fired.")
    if fired_rules:
        how.append("Conflict resolution: highest urgency wins, ties broken by rule confidence.")
        primary = fired_rules[0]
        how.append(f"Selected {primary.rule_id} {primary.diagnosis} ({primary.urgency.value}, {_pct(primary.confidence)}).")
        for alt in fired_rules[1:]:
            how.append(f"Ranked below: {alt.rule_id} {alt.diagnosis} ({alt.urgency.value}, {_pct(alt.confidence)}).")

    return {"why": "\n".join(why), "how": "\n".join(how)}
