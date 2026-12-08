"""Translate a domain problem into a reversible mathematical skeleton."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping


class MathematicalRole(str, Enum):
    KNOWN = "KNOWN"
    PARAMETER = "PARAMETER"
    DECISION_VARIABLE = "DECISION_VARIABLE"
    STATE_VARIABLE = "STATE_VARIABLE"
    GEOMETRIC_OBJECT = "GEOMETRIC_OBJECT"
    PHYSICAL_ENTITY = "PHYSICAL_ENTITY"
    OBSERVED_FRAGMENT = "OBSERVED_FRAGMENT"
    LATENT_ENTITY = "LATENT_ENTITY"
    RANDOM_OBJECT = "RANDOM_OBJECT"
    RANDOM_VARIABLE = "RANDOM_VARIABLE"
    EVENT = "EVENT"
    NESTED_EVENT = "NESTED_EVENT"
    STATE = "STATE"
    TRANSITION = "TRANSITION"
    THRESHOLD = "THRESHOLD"
    FIRST_PASSAGE_VARIABLE = "FIRST_PASSAGE_VARIABLE"
    FEASIBLE_SET = "FEASIBLE_SET"
    FRONTIER = "FRONTIER"
    BOUND = "BOUND"
    CERTIFICATE = "CERTIFICATE"
    OBJECTIVE = "OBJECTIVE"
    CONSTRAINT = "CONSTRAINT"
    STATE_TRANSITION = "STATE_TRANSITION"
    OUTPUT_METRIC = "OUTPUT_METRIC"


@dataclass(frozen=True, slots=True)
class MathematicalObject:
    """One mathematical object with a trace back to the problem statement."""

    symbol: str
    role: MathematicalRole
    meaning: str
    domain: str = ""
    unit: str = ""
    source_term: str = ""
    depends_on: tuple[str, ...] = ()
    represents: str = ""
    set_definition: str = ""
    identity_assumption: str = ""


@dataclass(frozen=True, slots=True)
class MathematicalAbstraction:
    question_id: str
    stripped_problem: str
    objects: tuple[MathematicalObject, ...]
    domain_to_math: tuple[tuple[str, str], ...]
    assumptions: tuple[str, ...]
    ambiguities: tuple[str, ...]

    def objects_for(self, role: MathematicalRole) -> tuple[MathematicalObject, ...]:
        return tuple(item for item in self.objects if item.role is role)


def build_mathematical_abstraction(
    *,
    question_id: str,
    stripped_problem: str,
    objects: Iterable[MathematicalObject],
    domain_to_math: Mapping[str, str] | Iterable[tuple[str, str]] = (),
    assumptions: Iterable[str] = (),
    ambiguities: Iterable[str] = (),
) -> MathematicalAbstraction:
    """Build a compact abstraction without pretending missing domain facts are known."""

    if not question_id.strip():
        raise ValueError("question_id is required")
    if not stripped_problem.strip():
        raise ValueError("stripped_problem must state the problem without domain terminology")

    values = tuple(objects)
    seen: dict[str, MathematicalRole] = {}
    for item in values:
        if not item.symbol.strip() or not item.meaning.strip():
            raise ValueError("every mathematical object needs a symbol and meaning")
        previous = seen.get(item.symbol)
        if previous is not None and previous is not item.role:
            raise ValueError(
                f"symbol {item.symbol!r} has conflicting roles: {previous.value}, {item.role.value}"
            )
        seen[item.symbol] = item.role

    mappings = domain_to_math.items() if isinstance(domain_to_math, Mapping) else domain_to_math
    normalized_mapping = tuple(
        (domain.strip(), mathematical.strip())
        for domain, mathematical in mappings
        if domain.strip() and mathematical.strip()
    )
    return MathematicalAbstraction(
        question_id=question_id.strip(),
        stripped_problem=stripped_problem.strip(),
        objects=values,
        domain_to_math=normalized_mapping,
        assumptions=tuple(value.strip() for value in assumptions if value.strip()),
        ambiguities=tuple(value.strip() for value in ambiguities if value.strip()),
    )
