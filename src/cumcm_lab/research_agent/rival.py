"""Generic rival hypotheses and a minimal discriminating-experiment loop.

This overlay never writes the Claim Ledger, results-manifest, or paper
authority.  It only produces research-state information that Orchestrator
can consume to change the next action.

Callers supply semantic objects only: two rivals, candidate experiments,
predicted numbers, costs, and an observation.  This module must not branch
on problem titles, fixture names, or contest letters.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from math import isfinite
from typing import Any, Mapping

from .types import CostLevel, JsonRecord, ResearchState


USER_RAW_INTUITION = "USER_ORIGINATED"
AGENT_TRANSLATION = "AGENT_FORMALIZED_USER_INSIGHT"
AGENT_EXTENSION = "AGENT_ORIGINATED"
AGENT_DISCOVERY = "AGENT_ORIGINATED"
VALIDATED_RESULT = "CODE_EXPERIMENT"

_COST_UNITS = {
    CostLevel.LOW: 1.0,
    CostLevel.MEDIUM: 4.0,
    CostLevel.HIGH: 16.0,
}

# Relative gap below which two predictions are treated as non-discriminating.
_DEFAULT_MIN_RELATIVE_SEPARATION = 0.05
# Expensive experiments must separate more clearly to be auto-recommended.
_HIGH_COST_MIN_RELATIVE_SEPARATION = 0.25


class RivalRole(str, Enum):
    SIMPLE = "SIMPLE"
    COMPLEX = "COMPLEX"


class RivalDecisionKind(str, Enum):
    KEEP_SIMPLE_MODEL = "KEEP_SIMPLE_MODEL"
    MODEL_UPGRADE_REQUIRED = "MODEL_UPGRADE_REQUIRED"
    RIVALS_UNRESOLVED = "RIVALS_UNRESOLVED"
    MODEL_CLASS_REVISION_REQUIRED = "MODEL_CLASS_REVISION_REQUIRED"
    REJECT_INSIGHT = "REJECT_INSIGHT"


@dataclass(frozen=True, slots=True)
class RivalHypothesis(JsonRecord):
    rival_id: str
    statement: str
    role: RivalRole
    predictions: tuple[tuple[str, float], ...] = ()
    prediction_tolerance: float = 0.0
    raw_user_insight: str = ""
    origin: str = AGENT_EXTENSION
    formalization: str = AGENT_TRANSLATION
    violates_hard_constraint: bool = False
    constraint_primitives: tuple[tuple[str, float], ...] = ()

    def prediction_for(self, experiment_id: str) -> float:
        mapping = dict(self.predictions)
        if experiment_id not in mapping:
            raise KeyError(f"rival {self.rival_id} has no prediction for {experiment_id}")
        return float(mapping[experiment_id])


@dataclass(frozen=True, slots=True)
class CandidateExperiment(JsonRecord):
    experiment_id: str
    description: str
    expected_under: tuple[tuple[str, float], ...]
    cost: float = 1.0
    cost_level: CostLevel = CostLevel.LOW
    executable: bool = True
    violates_constraints: bool = False
    observed_quantity: str = ""
    metric: str = ""
    unit: str = ""
    condition_id: str = ""

    def expected_for(self, rival_id: str) -> float:
        mapping = dict(self.expected_under)
        if rival_id not in mapping:
            raise KeyError(f"experiment {self.experiment_id} has no prediction for {rival_id}")
        return float(mapping[rival_id])


@dataclass(frozen=True, slots=True)
class ObservedEvidence(JsonRecord):
    experiment_id: str
    observed: float
    source: str = "research_observation"
    notes: str = ""
    observed_quantity: str = ""
    metric: str = ""
    unit: str = ""
    condition_id: str = ""
    producer: str = ""
    source_experiment: str | None = None
    artifact_path: str | None = None
    artifact_sha256: str | None = None
    payload_pointer: str | None = None
    validation_status: str = ""
    transformation: str = "NONE"

    def __post_init__(self) -> None:
        if not self.experiment_id.strip():
            raise ValueError("ObservedEvidence requires an experiment identity")
        if (
            isinstance(self.observed, bool)
            or not isinstance(self.observed, (int, float))
            or not isfinite(float(self.observed))
        ):
            raise ValueError("ObservedEvidence must contain a finite numeric value")


@dataclass(frozen=True, slots=True)
class DiscriminationProposal(JsonRecord):
    experiment_id: str
    simple_rival_id: str
    complex_rival_id: str
    expected_under_simple: float
    expected_under_complex: float
    separation: float
    cost: float
    discrimination_value: float
    reason: str
    unresolved: bool = False
    rejected: tuple[str, ...] = ()
    constraint_conflicts: tuple[str, ...] = ()
    observed_quantity: str = ""
    metric: str = ""
    unit: str = ""
    condition_id: str = ""


@dataclass(frozen=True, slots=True)
class RivalDecision(JsonRecord):
    kind: RivalDecisionKind
    reason: str
    selected_rival_id: str | None = None
    experiment_id: str | None = None
    observed: float | None = None
    simple_error: float | None = None
    complex_error: float | None = None
    provenance: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class RivalRoute(JsonRecord):
    skill: str | None
    action: str
    reason: str
    stop: bool = False
    rollback_state: ResearchState | None = None


@dataclass(frozen=True, slots=True)
class DiscriminationSettings(JsonRecord):
    min_separation: float = 0.0
    min_relative_separation: float = _DEFAULT_MIN_RELATIVE_SEPARATION
    equivalence_tolerance: float = 0.0
    high_cost_min_relative_separation: float = _HIGH_COST_MIN_RELATIVE_SEPARATION


def split_rivals(hypotheses: tuple[RivalHypothesis, ...]) -> tuple[RivalHypothesis, RivalHypothesis]:
    if len(hypotheses) != 2:
        raise ValueError("exactly two rival hypotheses are required")
    by_role = {item.role: item for item in hypotheses}
    if set(by_role) != {RivalRole.SIMPLE, RivalRole.COMPLEX}:
        raise ValueError("rivals must be labeled SIMPLE and COMPLEX")
    return by_role[RivalRole.SIMPLE], by_role[RivalRole.COMPLEX]


def rivals_from_user_insight(
    *,
    raw_user_insight: str,
    simple: RivalHypothesis,
    complex: RivalHypothesis,
) -> tuple[RivalHypothesis, RivalHypothesis]:
    """Keep the user's wording; mark translation as agent work, not invention."""

    text = raw_user_insight.strip()
    if not text:
        raise ValueError("raw_user_insight is required")
    if simple.role is not RivalRole.SIMPLE or complex.role is not RivalRole.COMPLEX:
        raise ValueError("insight rivals must be SIMPLE then COMPLEX")
    if simple.origin == USER_RAW_INTUITION and not simple.raw_user_insight:
        raise ValueError("SIMPLE rival cannot claim user origin without the raw text")
    return (
        replace(
            simple,
            raw_user_insight=text,
            origin=simple.origin or AGENT_EXTENSION,
            formalization=AGENT_TRANSLATION,
        ),
        replace(
            complex,
            raw_user_insight=text,
            origin=USER_RAW_INTUITION,
            formalization=AGENT_TRANSLATION,
        ),
    )


def _scale(*values: float) -> float:
    magnitudes = [abs(float(value)) for value in values]
    return max(magnitudes) if magnitudes and max(magnitudes) > 0 else 1.0


def prediction_separation(left: float, right: float) -> float:
    return abs(float(left) - float(right))


def _effective_cost(candidate: CandidateExperiment) -> float:
    try:
        numeric_cost = float(candidate.cost)
    except (TypeError, ValueError) as exc:
        raise ValueError("candidate cost must be finite and strictly positive") from exc
    if not isfinite(numeric_cost) or numeric_cost <= 0:
        raise ValueError("candidate cost must be finite and strictly positive")
    units = _COST_UNITS[candidate.cost_level]
    effective_cost = numeric_cost * units
    if not isfinite(effective_cost) or effective_cost <= 0:
        raise ValueError("candidate effective cost must be finite and strictly positive")
    return effective_cost


def _useful_separation(
    separation: float,
    scale: float,
    settings: DiscriminationSettings,
    *,
    cost_level: CostLevel,
) -> bool:
    absolute_floor = max(float(settings.min_separation), 0.0)
    relative_floor = float(settings.min_relative_separation) * scale
    if cost_level is CostLevel.HIGH:
        relative_floor = max(
            relative_floor,
            float(settings.high_cost_min_relative_separation) * scale,
        )
    return separation > max(absolute_floor, relative_floor, 1e-12)


def score_candidate(
    simple: RivalHypothesis,
    complex: RivalHypothesis,
    candidate: CandidateExperiment,
    settings: DiscriminationSettings,
) -> tuple[float | None, str]:
    if not candidate.executable:
        return None, "not executable"
    if candidate.violates_constraints:
        return None, "violates constraints"
    try:
        _effective_cost(candidate)
    except ValueError:
        return None, "cost must be finite and strictly positive"
    expected_simple = candidate.expected_for(simple.rival_id)
    expected_complex = candidate.expected_for(complex.rival_id)
    separation = prediction_separation(expected_simple, expected_complex)
    scale = _scale(expected_simple, expected_complex)
    if not _useful_separation(separation, scale, settings, cost_level=candidate.cost_level):
        if candidate.cost_level is CostLevel.HIGH:
            return None, "high cost with insufficient information gain"
        return 0.0, "predictions are too close to discriminate"
    value = separation / _effective_cost(candidate)
    return value, "usable"


def _registered_hard_constraint_conflicts(
    complex: RivalHypothesis,
    hard_constraints: tuple[Mapping[str, Any], ...],
) -> tuple[str, ...]:
    """Replay registered executable constraints when a rival supplies primitives.

    A missing primitive, malformed constraint, or non-finite primitive is
    deliberately unknown rather than a synthetic conflict.  The evaluator is
    imported lazily so this small overlay does not introduce a package-import
    cycle with the reasoning gate.
    """

    if not hard_constraints or not complex.constraint_primitives:
        return ()
    try:
        primitive_state = {
            str(name): float(value) for name, value in complex.constraint_primitives
        }
    except (TypeError, ValueError):
        return ()
    if not all(isfinite(value) for value in primitive_state.values()):
        return ()

    from ..reasoning.physical_consistency import validate_hard_constraint_from_primitives

    conflicts: list[str] = []
    for constraint in hard_constraints:
        try:
            outcome = validate_hard_constraint_from_primitives(constraint, primitive_state)
        except (ArithmeticError, KeyError, TypeError, ValueError):
            continue
        if outcome.get("observed") is None or outcome.get("passed") is not False:
            continue
        constraint_id = outcome.get("constraint_id") or constraint.get("constraint_id")
        conflicts.append(str(constraint_id or "UNNAMED_REGISTERED_HARD_CONSTRAINT"))
    return tuple(sorted(set(conflicts)))


def select_discriminating_experiment(
    hypotheses: tuple[RivalHypothesis, ...],
    candidates: tuple[CandidateExperiment, ...],
    settings: DiscriminationSettings | None = None,
    *,
    hard_constraints: tuple[Mapping[str, Any], ...] = (),
) -> DiscriminationProposal:
    """Pick the cheapest observation that most clearly splits the two rivals."""

    settings = settings or DiscriminationSettings()
    simple, complex = split_rivals(hypotheses)
    registered_conflicts = _registered_hard_constraint_conflicts(complex, hard_constraints)
    constraint_conflicts = (
        (("CALLER_DECLARED_HARD_CONSTRAINT_CONFLICT",) if complex.violates_hard_constraint else ())
        + registered_conflicts
    )
    if constraint_conflicts:
        return DiscriminationProposal(
            experiment_id="",
            simple_rival_id=simple.rival_id,
            complex_rival_id=complex.rival_id,
            expected_under_simple=0.0,
            expected_under_complex=0.0,
            separation=0.0,
            cost=0.0,
            discrimination_value=0.0,
            reason="COMPLEX rival conflicts with a hard constraint and cannot remain a valid model.",
            unresolved=False,
            rejected=(complex.rival_id,),
            constraint_conflicts=constraint_conflicts,
        )
    if not candidates:
        return DiscriminationProposal(
            experiment_id="",
            simple_rival_id=simple.rival_id,
            complex_rival_id=complex.rival_id,
            expected_under_simple=0.0,
            expected_under_complex=0.0,
            separation=0.0,
            cost=0.0,
            discrimination_value=0.0,
            reason="No candidate experiments were supplied.",
            unresolved=True,
        )

    ranked: list[tuple[float, CandidateExperiment, float, str]] = []
    rejected: list[str] = []
    for candidate in candidates:
        value, why = score_candidate(simple, complex, candidate, settings)
        if value is None:
            rejected.append(f"{candidate.experiment_id}:{why}")
            continue
        if value <= 0:
            rejected.append(f"{candidate.experiment_id}:{why}")
            continue
        separation = prediction_separation(
            candidate.expected_for(simple.rival_id),
            candidate.expected_for(complex.rival_id),
        )
        ranked.append((value, candidate, separation, why))

    if not ranked:
        return DiscriminationProposal(
            experiment_id="",
            simple_rival_id=simple.rival_id,
            complex_rival_id=complex.rival_id,
            expected_under_simple=0.0,
            expected_under_complex=0.0,
            separation=0.0,
            cost=0.0,
            discrimination_value=0.0,
            reason="No candidate yields a clear, affordable discrimination; rivals remain unresolved.",
            unresolved=True,
            rejected=tuple(rejected),
        )

    ranked.sort(key=lambda item: (-item[0], _effective_cost(item[1]), item[1].experiment_id))
    _value, chosen, separation, _why = ranked[0]
    expected_simple = chosen.expected_for(simple.rival_id)
    expected_complex = chosen.expected_for(complex.rival_id)
    return DiscriminationProposal(
        experiment_id=chosen.experiment_id,
        simple_rival_id=simple.rival_id,
        complex_rival_id=complex.rival_id,
        expected_under_simple=expected_simple,
        expected_under_complex=expected_complex,
        separation=separation,
        cost=_effective_cost(chosen),
        discrimination_value=_value,
        reason=(
            f"Choose {chosen.experiment_id}: prediction separation {separation:g} "
            f"at effective cost {_effective_cost(chosen):g} ({chosen.cost_level.value})."
        ),
        unresolved=False,
        rejected=tuple(rejected),
        observed_quantity=chosen.observed_quantity,
        metric=chosen.metric,
        unit=chosen.unit,
        condition_id=chosen.condition_id,
    )


def _fits(error: float, tolerance: float) -> bool:
    return error <= max(float(tolerance), 0.0) + 1e-12


def _provenance_pair(simple: RivalHypothesis, complex: RivalHypothesis) -> tuple[tuple[str, str], ...]:
    return (
        ("raw_user_insight", complex.raw_user_insight or simple.raw_user_insight),
        ("simple_origin", simple.origin),
        ("complex_origin", complex.origin),
        ("simple_formalization", simple.formalization),
        ("complex_formalization", complex.formalization),
    )


def _observation_provenance(observed: ObservedEvidence) -> tuple[tuple[str, str], ...]:
    values = (
        ("evidence_source", observed.source),
        ("evidence_producer", observed.producer),
        ("source_experiment", observed.source_experiment or ""),
        ("artifact_path", observed.artifact_path or ""),
        ("artifact_sha256", observed.artifact_sha256 or ""),
        ("payload_pointer", observed.payload_pointer or ""),
        ("metric", observed.metric),
        ("unit", observed.unit),
        ("condition_id", observed.condition_id),
        ("validation_status", observed.validation_status),
        ("transformation", observed.transformation),
    )
    return tuple((key, value) for key, value in values if value)


def _require_semantic_compatibility(
    proposal: DiscriminationProposal,
    observed: ObservedEvidence,
) -> None:
    comparisons = (
        ("quantity", proposal.observed_quantity, observed.observed_quantity),
        ("metric", proposal.metric, observed.metric),
        ("unit", proposal.unit, observed.unit),
        ("condition", proposal.condition_id, observed.condition_id),
    )
    mismatches = [
        label
        for label, expected, actual in comparisons
        if expected and expected != actual
    ]
    if mismatches:
        raise ValueError(
            "observed evidence semantic mismatch: " + ", ".join(mismatches)
        )


def decide_from_evidence(
    hypotheses: tuple[RivalHypothesis, ...],
    proposal: DiscriminationProposal,
    observed: ObservedEvidence | None,
    settings: DiscriminationSettings | None = None,
) -> RivalDecision:
    """Compare one observation with both predictions.  Never invent a winner."""

    settings = settings or DiscriminationSettings()
    simple, complex = split_rivals(hypotheses)
    provenance = _provenance_pair(simple, complex)

    if proposal.constraint_conflicts:
        return RivalDecision(
            kind=RivalDecisionKind.REJECT_INSIGHT,
            reason="The complex rival conflicts with a registered or caller-declared hard constraint.",
            selected_rival_id=simple.rival_id,
            provenance=(
                *provenance,
                ("constraint_conflicts", ",".join(proposal.constraint_conflicts)),
            ),
        )
    if proposal.unresolved:
        return RivalDecision(
            kind=RivalDecisionKind.RIVALS_UNRESOLVED,
            reason=proposal.reason,
            provenance=provenance,
        )
    if observed is None:
        raise ValueError("observed evidence is required to decide a resolved proposal")
    if observed.experiment_id != proposal.experiment_id:
        raise ValueError("observed evidence does not match the discriminating experiment")
    _require_semantic_compatibility(proposal, observed)
    provenance = (*provenance, *_observation_provenance(observed))

    expected_simple = proposal.expected_under_simple
    expected_complex = proposal.expected_under_complex
    error_simple = abs(float(observed.observed) - expected_simple)
    error_complex = abs(float(observed.observed) - expected_complex)
    tolerance_simple = max(settings.equivalence_tolerance, simple.prediction_tolerance)
    tolerance_complex = max(settings.equivalence_tolerance, complex.prediction_tolerance)
    simple_fits = _fits(error_simple, tolerance_simple)
    complex_fits = _fits(error_complex, tolerance_complex)

    if simple_fits and complex_fits:
        if proposal.separation <= max(tolerance_simple, tolerance_complex, 1e-12) * 2:
            return RivalDecision(
                kind=RivalDecisionKind.RIVALS_UNRESOLVED,
                reason="Observation is compatible with both rivals; current evidence cannot distinguish them.",
                experiment_id=observed.experiment_id,
                observed=float(observed.observed),
                simple_error=error_simple,
                complex_error=error_complex,
                provenance=provenance,
            )
        return RivalDecision(
            kind=RivalDecisionKind.KEEP_SIMPLE_MODEL,
            reason="Both rivals still fit; COMPLEXITY_MUST_EARN_ITSELF so the simple model is retained.",
            selected_rival_id=simple.rival_id,
            experiment_id=observed.experiment_id,
            observed=float(observed.observed),
            simple_error=error_simple,
            complex_error=error_complex,
            provenance=provenance,
        )
    if simple_fits and not complex_fits:
        return RivalDecision(
            kind=RivalDecisionKind.KEEP_SIMPLE_MODEL,
            reason="Discriminating evidence matches the simple model and rejects the complex rival.",
            selected_rival_id=simple.rival_id,
            experiment_id=observed.experiment_id,
            observed=float(observed.observed),
            simple_error=error_simple,
            complex_error=error_complex,
            provenance=provenance,
        )
    if complex_fits and not simple_fits:
        return RivalDecision(
            kind=RivalDecisionKind.MODEL_UPGRADE_REQUIRED,
            reason="Discriminating evidence requires the more structured rival.",
            selected_rival_id=complex.rival_id,
            experiment_id=observed.experiment_id,
            observed=float(observed.observed),
            simple_error=error_simple,
            complex_error=error_complex,
            provenance=provenance,
        )
    return RivalDecision(
        kind=RivalDecisionKind.MODEL_CLASS_REVISION_REQUIRED,
        reason="Observed evidence is incompatible with both rivals; the model class must be revised.",
        experiment_id=observed.experiment_id,
        observed=float(observed.observed),
        simple_error=error_simple,
        complex_error=error_complex,
        provenance=provenance,
    )


def next_rival_route(
    *,
    hypotheses: tuple[RivalHypothesis, ...],
    proposal: DiscriminationProposal | None,
    observed: ObservedEvidence | None,
    decision: RivalDecision | None,
    validation_plan_ready: bool = False,
    experiment_needed: bool = False,
) -> RivalRoute | None:
    """Return the overlay route when rivals are active; otherwise None."""

    if len(hypotheses) != 2:
        return None
    if decision is not None:
        return _route_from_decision(decision, validation_plan_ready, experiment_needed)
    if proposal is None:
        return RivalRoute(
            skill="qimen-modeling",
            action="select_discriminating_experiment",
            reason="Two rivals still explain current evidence; select a minimum discriminator.",
        )
    if proposal.constraint_conflicts:
        return RivalRoute(
            skill="qimen-experiment",
            action="execute_rival_discrimination",
            reason="A registered hard-constraint conflict is ready to record against the complex rival.",
        )
    if proposal.unresolved:
        return RivalRoute(
            skill=None,
            action="report_unresolved_rivals",
            reason=proposal.reason,
            stop=True,
        )
    if observed is None:
        return RivalRoute(
            skill="qimen-experiment",
            action="execute_rival_discrimination",
            reason=(
                f"Execute discriminating experiment {proposal.experiment_id} "
                "instead of sampling a non-informative region."
            ),
        )
    return RivalRoute(
        skill="qimen-experiment",
        action="execute_rival_discrimination",
        reason="Observed discriminating evidence is ready to consume.",
    )


def _route_from_decision(
    decision: RivalDecision,
    validation_plan_ready: bool,
    experiment_needed: bool,
) -> RivalRoute:
    kind = decision.kind
    if kind is RivalDecisionKind.KEEP_SIMPLE_MODEL:
        if validation_plan_ready:
            skill = "qimen-experiment" if experiment_needed else "qimen-modeling"
            action = "execute_minimal_validation" if experiment_needed else "record_analytical_validation"
        else:
            skill = "qimen-modeling"
            action = "plan_validation"
        return RivalRoute(
            skill=skill,
            action=action,
            reason=decision.reason,
        )
    if kind is RivalDecisionKind.MODEL_UPGRADE_REQUIRED:
        return RivalRoute(
            skill="qimen-modeling",
            action="formalize_model",
            reason=decision.reason,
            rollback_state=ResearchState.MODEL_FORMALIZATION,
        )
    if kind is RivalDecisionKind.RIVALS_UNRESOLVED:
        return RivalRoute(
            skill=None,
            action="report_unresolved_rivals",
            reason=decision.reason,
            stop=True,
        )
    if kind is RivalDecisionKind.REJECT_INSIGHT:
        return RivalRoute(
            skill="qimen-modeling",
            action="repair_model_formalization",
            reason=decision.reason,
            rollback_state=ResearchState.MODEL_FORMALIZATION,
        )
    return RivalRoute(
        skill="qimen-modeling",
        action="repair_model_formalization",
        reason=decision.reason,
        rollback_state=ResearchState.MODEL_FORMALIZATION,
    )


def model_may_be_declared_validated(
    *,
    closure_complete: bool,
    assumption_binding_blockers: tuple[str, ...] = (),
    solver_status: str | None = None,
) -> bool:
    """Solver success is never sufficient when load-bearing math is missing."""

    infeasible = str(solver_status or "").strip().lower() == "infeasible"
    return bool(closure_complete) and not assumption_binding_blockers and not infeasible
