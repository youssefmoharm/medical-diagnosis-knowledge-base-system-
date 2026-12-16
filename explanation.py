"""WHY / HOW explanations for a triage result, as plain text."""
from typing import Dict, List

from inference_engine import FiredRule


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def full_explanation(fired_rules: List[FiredRule], active_facts: List[str]) -> Dict[str, str]:
    """Return ``{"why": ..., "how": ...}`` for the ranked ``fired_rules``.

    WHY lists the facts in working memory and, for each rule that fired, the
    conditions it needed. HOW describes the match and conflict-resolution steps.
    """
    facts = ", ".join(active_facts) if active_facts else "none"
    why = [f"Facts in working memory: {facts}."]
    if not fired_rules:
        why.append("No rules matched: none has all of its conditions satisfied.")
    for fr in fired_rules:
        line = f"{fr.rule_id} ({fr.diagnosis}) fired: {' AND '.join(fr.conditions)} are all true"
        if fr.rule.excluded_conditions:
            line += f", and {', '.join(fr.rule.excluded_conditions)} is absent"
        why.append(line + ".")

    how = [f"Matched {len(active_facts)} fact(s) against every rule; {len(fired_rules)} rule(s) fired."]
    if fired_rules:
        how.append("Conflict resolution: highest urgency wins, ties broken by rule confidence.")
        primary = fired_rules[0]
        how.append(
            f"Selected {primary.rule_id} {primary.diagnosis} "
            f"({primary.urgency.value}, {_pct(primary.confidence)})."
        )
        for alt in fired_rules[1:]:
            how.append(f"Ranked below: {alt.rule_id} {alt.diagnosis} ({alt.urgency.value}, {_pct(alt.confidence)}).")

    return {"why": "\n".join(why), "how": "\n".join(how)}
