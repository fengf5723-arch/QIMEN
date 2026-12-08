"""Record mathematical structure and perform small deterministic checks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping, Sequence


class StructureType(str, Enum):
    MONOTONICITY = "MONOTONICITY"
    THRESHOLD = "THRESHOLD"
    BOUNDS = "BOUNDS"
    SYMMETRY = "SYMMETRY"
    CONSERVATION = "CONSERVATION"
    DIMENSION_REDUCTION = "DIMENSION_REDUCTION"
    DECOMPOSITION = "DECOMPOSITION"
    EVENT_ORDERING = "EVENT_ORDERING"
    CONVEXITY = "CONVEXITY"
    PIECEWISE = "PIECEWISE"
    ORDERING = "ORDERING"
    GRAPH = "GRAPH"
    SPARSITY = "SPARSITY"
    PERIODICITY = "PERIODICITY"
    RECURRENCE = "RECURRENCE"
    NESTED_EVENTS = "NESTED_EVENTS"
    FIRST_PASSAGE = "FIRST_PASSAGE"
    FRONTIER = "FRONTIER"
    STATE_COMPRESSION = "STATE_COMPRESSION"
    GEOMETRIC_EQUIVALENCE = "GEOMETRIC_EQUIVALENCE"
    SAFE_BOUND = "SAFE_BOUND"


class StructureStatus(str, Enum):
    GUESSED = "GUESSED"
    CONDITIONALLY_SUPPORTED = "CONDITIONALLY_SUPPORTED"
    SUPPORTED = "SUPPORTED"
    REJECTED = "REJECTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ApproximationDirection(str, Enum):
    APPROXIMATION_LEQ_TRUTH = "APPROXIMATION_LEQ_TRUTH"
    APPROXIMATION_GEQ_TRUTH = "APPROXIMATION_GEQ_TRUTH"
    NEITHER = "NEITHER"
    EQUIVALENT_UNDER_ASSUMPTIONS = "EQUIVALENT_UNDER_ASSUMPTIONS"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class StructureProbe:
    probe_id: str
    structure: StructureType
    status: StructureStatus
    statement: str
    conditions: tuple[str, ...] = ()
    modeling_implication: str = ""
    cheapest_falsifier: str = ""
    evidence_refs: tuple[str, ...] = ()
    intuition: str = ""
    value: str = ""
    counterexample: str = ""
    verification: str = ""


@dataclass(frozen=True, slots=True)
class StructureProbeAssessment:
    status: str
    missing_parts: tuple[str, ...]
    advisory_only: bool = True


@dataclass(frozen=True, slots=True)
class StructureConsequence:
    consequence_id: str
    observed_pattern: str
    candidate_structure: StructureType
    assumptions: tuple[str, ...]
    mathematical_statement: str
    proof_obligations: tuple[str, ...]
    counterexample_search: str
    mathematical_consequences: tuple[str, ...]
    algorithmic_implication: str
    paper_implication: str


@dataclass(frozen=True, slots=True)
class StructureDepthAssessment:
    status: str
    missing_parts: tuple[str, ...]
    advisory_only: bool = True


@dataclass(frozen=True, slots=True)
class ApproximationRelation:
    approximation_object: str
    truth_object: str
    direction: ApproximationDirection
    assumptions: tuple[str, ...] = ()
    counterexample: str = ""
    safe_rejection: str = ""
    safe_acceptance: str = ""
    exact_fallback: str = ""


@dataclass(frozen=True, slots=True)
class StructureDiscovery:
    question_id: str
    status: str
    attempted: tuple[StructureType, ...]
    useful_findings: tuple[StructureProbe, ...]
    rejected_findings: tuple[StructureProbe, ...]
    no_useful_reason: str | None


@dataclass(frozen=True, slots=True)
class MonotonicityCheck:
    direction: str
    holds_on_samples: bool
    violations: tuple[int, ...]
    empirical_only: bool = True


@dataclass(frozen=True, slots=True)
class StateEvent:
    name: str
    requires: Mapping[str, float]
    changes: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class TemporalViolation:
    event_index: int
    event_name: str
    resource: str
    available: float
    required: float


@dataclass(frozen=True, slots=True)
class TemporalAudit:
    valid: bool
    final_state: tuple[tuple[str, float], ...]
    violations: tuple[TemporalViolation, ...]


def assess_structure_probe(probe: StructureProbe) -> StructureProbeAssessment:
    """Report missing four-part reasoning as advice, not a project-level gate."""

    parts = {
        "intuition": probe.intuition,
        "value": probe.value,
        "counterexample": probe.counterexample,
        "verification": probe.verification,
    }
    missing = tuple(name for name, value in parts.items() if not value.strip())
    return StructureProbeAssessment(
        status="STRUCTURE_PROBE_INCOMPLETE" if missing else "STRUCTURE_PROBE_COMPLETE",
        missing_parts=missing,
    )


def build_structure_consequence(
    *,
    consequence_id: str,
    observed_pattern: str,
    candidate_structure: StructureType,
    assumptions: Iterable[str] = (),
    mathematical_statement: str = "",
    proof_obligations: Iterable[str] = (),
    counterexample_search: str = "",
    mathematical_consequences: Iterable[str] = (),
    algorithmic_implication: str = "",
    paper_implication: str = "",
) -> StructureConsequence:
    """Create the complete structure-to-consequence chain without inventing proof status."""

    if not consequence_id.strip() or not observed_pattern.strip():
        raise ValueError("consequence_id and observed_pattern are required")
    return StructureConsequence(
        consequence_id=consequence_id.strip(),
        observed_pattern=observed_pattern.strip(),
        candidate_structure=candidate_structure,
        assumptions=tuple(value.strip() for value in assumptions if value.strip()),
        mathematical_statement=mathematical_statement.strip(),
        proof_obligations=tuple(value.strip() for value in proof_obligations if value.strip()),
        counterexample_search=counterexample_search.strip(),
        mathematical_consequences=tuple(
            value.strip() for value in mathematical_consequences if value.strip()
        ),
        algorithmic_implication=algorithmic_implication.strip(),
        paper_implication=paper_implication.strip(),
    )


def assess_structure_depth(chain: StructureConsequence) -> StructureDepthAssessment:
    """Keep an incomplete derivation visible instead of rejecting exploratory work."""

    parts: dict[str, object] = {
        "assumptions": chain.assumptions,
        "mathematical_statement": chain.mathematical_statement,
        "proof_obligations": chain.proof_obligations,
        "counterexample_search": chain.counterexample_search,
        "mathematical_consequences": chain.mathematical_consequences,
        "algorithmic_implication": chain.algorithmic_implication,
        "paper_implication": chain.paper_implication,
    }
    missing = tuple(name for name, value in parts.items() if not value)
    return StructureDepthAssessment(
        status="STRUCTURE_DEPTH_INSUFFICIENT" if missing else "STRUCTURE_DEPTH_COMPLETE",
        missing_parts=missing,
    )


def build_approximation_relation(
    *,
    approximation_object: str,
    truth_object: str,
    direction: ApproximationDirection,
    assumptions: Iterable[str] = (),
    counterexample: str = "",
    safe_rejection: str = "",
    safe_acceptance: str = "",
    exact_fallback: str = "",
) -> ApproximationRelation:
    """Record whether a geometric surrogate is exact, one-sided, or neither."""

    normalized_assumptions = tuple(value.strip() for value in assumptions if value.strip())
    if not approximation_object.strip() or not truth_object.strip():
        raise ValueError("approximation_object and truth_object are required")
    if (
        direction is ApproximationDirection.EQUIVALENT_UNDER_ASSUMPTIONS
        and not normalized_assumptions
    ):
        raise ValueError("conditional equivalence requires explicit assumptions")
    return ApproximationRelation(
        approximation_object=approximation_object.strip(),
        truth_object=truth_object.strip(),
        direction=direction,
        assumptions=normalized_assumptions,
        counterexample=counterexample.strip(),
        safe_rejection=safe_rejection.strip(),
        safe_acceptance=safe_acceptance.strip(),
        exact_fallback=exact_fallback.strip(),
    )


def discover_structures(
    *, question_id: str, probes: Iterable[StructureProbe], no_useful_reason: str = ""
) -> StructureDiscovery:
    """Summarize reasoned probes; absence of useful structure is a valid outcome."""

    if not question_id.strip():
        raise ValueError("question_id is required")
    values = tuple(probes)
    if any(not item.probe_id.strip() or not item.statement.strip() for item in values):
        raise ValueError("every structure probe needs an id and recorded outcome")
    useful = tuple(
        item
        for item in values
        if item.status
        in {
            StructureStatus.GUESSED,
            StructureStatus.CONDITIONALLY_SUPPORTED,
            StructureStatus.SUPPORTED,
        }
    )
    rejected = tuple(item for item in values if item.status is StructureStatus.REJECTED)
    if not useful and not no_useful_reason.strip():
        raise ValueError("NO_USEFUL_STRUCTURE_FOUND requires a concise reason")
    return StructureDiscovery(
        question_id=question_id.strip(),
        status="USEFUL_STRUCTURE_FOUND" if useful else "NO_USEFUL_STRUCTURE_FOUND",
        attempted=tuple(dict.fromkeys(item.structure for item in values)),
        useful_findings=useful,
        rejected_findings=rejected,
        no_useful_reason=no_useful_reason.strip() or None,
    )


def check_monotonic_samples(
    values: Sequence[float], *, direction: str, tolerance: float = 0.0
) -> MonotonicityCheck:
    """Falsify sample monotonicity without promoting it to a theorem."""

    normalized = direction.upper()
    if normalized not in {"NONDECREASING", "NONINCREASING"}:
        raise ValueError("direction must be NONDECREASING or NONINCREASING")
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    violations: list[int] = []
    for index, (left, right) in enumerate(zip(values, values[1:])):
        if normalized == "NONDECREASING" and right + tolerance < left:
            violations.append(index)
        if normalized == "NONINCREASING" and right - tolerance > left:
            violations.append(index)
    return MonotonicityCheck(normalized, not violations, tuple(violations))


def first_threshold_crossing(
    values: Sequence[float], *, threshold: float, direction: str = "ABOVE"
) -> int | None:
    """Return the first observed crossing; this does not assert global monotonicity."""

    normalized = direction.upper()
    if normalized not in {"ABOVE", "BELOW"}:
        raise ValueError("direction must be ABOVE or BELOW")
    for index, value in enumerate(values):
        if (normalized == "ABOVE" and value >= threshold) or (
            normalized == "BELOW" and value <= threshold
        ):
            return index
    return None


def check_event_ordering(
    initial_state: Mapping[str, float], events: Iterable[StateEvent], *, tolerance: float = 1e-12
) -> TemporalAudit:
    """Check preconditions before each action, then apply its state change."""

    state = {key: float(value) for key, value in initial_state.items()}
    violations: list[TemporalViolation] = []
    for index, event in enumerate(events):
        failed_preconditions: set[str] = set()
        for resource, required in event.requires.items():
            available = state.get(resource, 0.0)
            if available + tolerance < required:
                violations.append(
                    TemporalViolation(index, event.name, resource, available, float(required))
                )
                failed_preconditions.add(resource)
        for resource, change in event.changes.items():
            before = state.get(resource, 0.0)
            state[resource] = before + float(change)
            if state[resource] < -tolerance and resource not in failed_preconditions:
                violations.append(
                    TemporalViolation(
                        index,
                        event.name,
                        resource,
                        before,
                        -float(change),
                    )
                )
    return TemporalAudit(not violations, tuple(sorted(state.items())), tuple(violations))
