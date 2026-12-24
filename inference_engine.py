"""Forward-chaining inference and conflict resolution."""
from dataclasses import dataclass
from typing import Dict, List, Optional

from knowledge_base import DERIVATION_RULES, RULES, DerivationRule, Rule, Urgency
from working_memory import WorkingMemory


@dataclass
class FiredRule:
    """A diagnostic rule that matched the final facts."""
    rule: Rule
    is_primary: bool = False

    @property
    def rule_id(self) -> str: return self.rule.rule_id
    @property
    def diagnosis(self) -> str: return self.rule.diagnosis
    @property
    def urgency(self) -> Urgency: return self.rule.urgency
    @property
    def action(self) -> str: return self.rule.action
    @property
    def confidence(self) -> float: return self.rule.confidence
    @property
    def conditions(self) -> list: return self.rule.conditions


@dataclass
class Derivation:
    """One derived fact: which rule asserted it, in which cycle."""
    rule_id: str
    asserts: str
    conditions: List[str]
    cycle: int


def forward_chain(
    memory: WorkingMemory,
    derivations: Optional[List[DerivationRule]] = None,
    max_cycles: int = 20,
) -> List[Derivation]:
    """Fire derivation rules until no rule adds a new fact.

    Each cycle matches every rule against the facts as they stood at the start
    of that cycle, then asserts all new conclusions together, so the cycle
    number is the length of the longest reasoning chain behind a fact.
    A rule whose conclusion is already true does not fire again.
    """
    rules = DERIVATION_RULES if derivations is None else derivations
    trace: List[Derivation] = []
    for cycle in range(1, max_cycles + 1):
        snapshot = dict(memory.facts)
        new: Dict[str, DerivationRule] = {}
        for rule in rules:
            if not snapshot.get(rule.asserts) and rule.asserts not in new and rule.matches(snapshot):
                new[rule.asserts] = rule
        if not new:
            return trace
        for fact, rule in new.items():
            memory._set(fact, rule.rule_id)
            trace.append(Derivation(rule.rule_id, fact, list(rule.conditions), cycle))
    raise RuntimeError(f"forward chaining did not settle after {max_cycles} cycles")


def infer(
    rules: List[Rule],
    memory: WorkingMemory,
    derivations: Optional[List[DerivationRule]] = None,
) -> List[FiredRule]:
    """Derive facts, match diagnostic ``rules`` and rank the ones that fire.

    Conflict resolution: higher urgency first, then higher confidence.
    The first element is the primary result; an empty list means no rule fired.
    """
    forward_chain(memory, derivations)
    conflict_set = [FiredRule(rule=r) for r in rules if r.matches(memory.facts)]
    conflict_set.sort(key=lambda fr: (fr.urgency.rank(), fr.confidence), reverse=True)
    if conflict_set:
        conflict_set[0].is_primary = True
    return conflict_set


def run_triage(
    symptoms: dict,
    heart_rate: int = None,
    oxygen_level: int = None,
    background: dict = None,
    **vitals,
) -> List[FiredRule]:
    """Convenience wrapper: build working memory, run inference, return ranked rules."""
    memory = WorkingMemory()
    memory.load(
        symptoms=symptoms or {},
        heart_rate=heart_rate,
        oxygen_level=oxygen_level,
        background=background or {},
        **vitals,
    )
    return infer(RULES, memory)
