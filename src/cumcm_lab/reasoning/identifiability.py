"""Minimal source-identification boundary and evidence-escalation planner."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Any, Iterable, Mapping


RANGE_KINDS = (
    "DATA_IDENTIFIED_BOUND",
    "ASSUMPTION_DEFINED_BOUND",
    "SCENARIO_RANGE",
    "ROBUSTNESS_RANGE",
)
IDENTIFICATION_CLASSES = (
    "POINT_IDENTIFIED",
    "SET_IDENTIFIED",
    "UNIDENTIFIED",
)


@dataclass(frozen=True, slots=True)
class SourceIdentifiabilityAssessment:
    observational_association: str
    structural_identifiability: str
    causal_identifiability: str
    source_uniqueness: str
    alternative_mechanism_equivalence: str
    identifiable_now: tuple[str, ...]
    conditionally_identifiable: tuple[str, ...]
    additional_data_required: tuple[str, ...]
    discriminating_observation_or_experiment: tuple[str, ...]
    claim_ceiling: str
    evidence_refs: tuple[str, ...]
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_contract_fragment(self) -> dict[str, Any]:
        return {
            "observational_association": self.observational_association,
            "structural_identifiability": self.structural_identifiability,
            "causal_identifiability": self.causal_identifiability,
            "source_uniqueness": self.source_uniqueness,
            "alternative_mechanism_equivalence": self.alternative_mechanism_equivalence,
            "claim_ceiling": self.claim_ceiling,
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass(frozen=True, slots=True)
class ParameterRange:
    lower: float
    upper: float
    kind: str
    basis: str
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.lower, (int, float)) or isinstance(self.lower, bool):
            raise ValueError("range lower bound must be numeric")
        if not isinstance(self.upper, (int, float)) or isinstance(self.upper, bool):
            raise ValueError("range upper bound must be numeric")
        if not isfinite(float(self.lower)) or not isfinite(float(self.upper)):
            raise ValueError("range bounds must be finite")
        if float(self.lower) > float(self.upper):
            raise ValueError("range lower bound cannot exceed upper bound")
        if self.kind not in RANGE_KINDS[:-1]:
            raise ValueError("parameter range must be data-identified, assumption-defined, or scenario")
        if not self.basis.strip():
            raise ValueError("parameter range requires an explicit basis")
        if self.kind == "DATA_IDENTIFIED_BOUND" and not self.evidence_refs:
            raise ValueError("a data-identified bound requires evidence_refs")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class IdentificationAssessment:
    target: str
    observed_information: tuple[str, ...]
    unobserved_information: tuple[str, ...]
    identification_class: str
    identified_set: tuple[float, float] | None
    declared_range: tuple[float, float] | None
    range_kind: str | None
    alternative_mechanisms: tuple[str, ...]
    assumption_dependence: str
    robust_conclusion: str
    most_valuable_additional_data: str
    allowed_claim: str
    evidence_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_card(self) -> dict[str, Any]:
        return {
            "TARGET": self.target,
            "OBSERVED_INFORMATION": list(self.observed_information),
            "UNOBSERVED_INFORMATION": list(self.unobserved_information),
            "IDENTIFICATION_CLASS": self.identification_class,
            "IDENTIFIED_SET": list(self.identified_set) if self.identified_set else None,
            "DECLARED_RANGE": list(self.declared_range) if self.declared_range else None,
            "RANGE_KIND": self.range_kind,
            "ALTERNATIVE_MECHANISMS": list(self.alternative_mechanisms),
            "ASSUMPTION_DEPENDENCE": self.assumption_dependence,
            "ROBUST_CONCLUSION": self.robust_conclusion,
            "MOST_VALUABLE_ADDITIONAL_DATA": self.most_valuable_additional_data,
            "ALLOWED_CLAIM": self.allowed_claim,
        }


@dataclass(frozen=True, slots=True)
class OutcomeBound:
    lower: float
    upper: float
    range_kind: str
    coverage_certified: bool
    evaluated_states: tuple[str, ...]
    allowed_claim: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DecisionRobustness:
    decision_invariant: bool
    common_decisions: tuple[str, ...]
    ranking_invariant: bool | None
    evaluated_states: tuple[str, ...]
    conditioning_range_kind: str
    claim_kind: str
    conclusion: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AdditionalEvidenceCandidate:
    observation_type: str
    ambiguity_resolved: str
    breaks_mechanism_equivalence: bool = False
    directly_observes_target: bool = False
    adds_directionality: bool = False
    adds_temporal_order: bool = False
    covers_missing_regime: bool = False
    feasible: bool = True
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.observation_type.strip() or not self.ambiguity_resolved.strip():
            raise ValueError("evidence candidates need an observation type and ambiguity")


@dataclass(frozen=True, slots=True)
class EvidenceDesignRecommendation:
    most_valuable_additional_evidence: str
    score: int
    why: str
    what_ambiguity_it_resolves: str
    ranked_candidates: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def assess_source_identifiability(
    *,
    observation_design: str,
    association_estimable: bool,
    structural_rank_status: str,
    alternative_mechanism_count: int,
    directional_data: bool,
    temporal_data: bool,
    source_process_data: bool,
    intervention_design: str = "NONE",
    evidence_refs: Iterable[str] = (),
    mechanism_distinguishing_evidence_refs: Iterable[str] = (),
) -> SourceIdentifiabilityAssessment:
    """Separate estimable association from a unique physical/causal source claim."""
    design = observation_design.upper()
    if design not in {
        "CROSS_SECTIONAL",
        "SPATIAL_CROSS_SECTION",
        "TIME_SERIES",
        "PANEL",
        "INTERVENTIONAL",
    }:
        raise ValueError("unsupported observation_design")
    rank = structural_rank_status.upper()
    structural_states = {
        "FULL_RANK": "GLOBALLY_IDENTIFIABLE",
        "LOCAL_ONLY": "LOCALLY_IDENTIFIABLE",
        "RANK_DEFICIENT": "NON_IDENTIFIABLE",
        "NOT_TESTED": "NOT_ASSESSED",
    }
    if rank not in structural_states:
        raise ValueError("unsupported structural_rank_status")
    if type(alternative_mechanism_count) is not int or alternative_mechanism_count < 1:
        raise ValueError("alternative_mechanism_count must be a positive integer")
    intervention = intervention_design.upper()
    if intervention not in {
        "NONE",
        "RANDOMIZED_INTERVENTION",
        "VALID_NATURAL_EXPERIMENT",
        "CONTROLLED_SOURCE_PERTURBATION",
    }:
        raise ValueError("unsupported intervention_design")

    evidence = tuple(str(item) for item in evidence_refs if str(item))
    distinguishing = tuple(
        str(item) for item in mechanism_distinguishing_evidence_refs if str(item)
    )
    association = "ESTIMABLE" if association_estimable else "NOT_ESTIMABLE"
    structural = structural_states[rank]
    causal = (
        "CAUSAL_SUPPORTED"
        if intervention != "NONE" and bool(evidence)
        else "ASSOCIATIONAL_ONLY"
    )
    alternatives = (
        "EXCLUDED"
        if alternative_mechanism_count == 1 or bool(distinguishing)
        else "EQUIVALENT_MECHANISMS_REMAIN"
    )
    modalities_complete = directional_data and temporal_data and source_process_data
    unique = (
        structural == "GLOBALLY_IDENTIFIABLE"
        and alternatives == "EXCLUDED"
        and modalities_complete
        and bool(evidence)
    )
    source_uniqueness = "UNIQUE_SUPPORTED" if unique else "NOT_IDENTIFIED"

    identifiable_now: list[str] = []
    if association_estimable:
        identifiable_now.append("observational association on the registered support")
    if structural == "GLOBALLY_IDENTIFIABLE":
        identifiable_now.append("structural parameters under the registered mechanism")
    if unique:
        identifiable_now.append("unique source under the registered mechanism and data modalities")

    conditional: list[str] = []
    if association_estimable and not unique:
        conditional.append("candidate source regions conditional on the fitted mechanism")
    if structural == "LOCALLY_IDENTIFIABLE":
        conditional.append("local parameter branch near the registered initialization")
    if alternatives != "EXCLUDED":
        conditional.append("mechanism-specific source estimates, not a unique physical source")

    additional: list[str] = []
    experiments: list[str] = []
    if not directional_data:
        additional.append("directional transport measurements")
        experiments.append("sample paired upwind/downwind transects under recorded flow direction")
    if not temporal_data:
        additional.append("time-resolved observations")
        experiments.append("repeat measurements before, during, and after source activity changes")
    if not source_process_data:
        additional.append("source-process or emission-signature data")
        experiments.append("measure source inventories or discriminating tracer signatures")
    if structural != "GLOBALLY_IDENTIFIABLE":
        additional.append("structural excitation sufficient for a rank/identifiability test")
        experiments.append("design observations that separate currently collinear parameter effects")
    if alternatives != "EXCLUDED":
        additional.append("mechanism-discriminating evidence")
        experiments.append("compare rival mechanisms on preregistered out-of-sample directional/time signatures")
    if causal != "CAUSAL_SUPPORTED":
        additional.append("intervention or defensible quasi-experimental variation")
        experiments.append("use a controlled source perturbation or independently justified natural experiment")

    if unique and causal == "CAUSAL_SUPPORTED":
        ceiling = "CAUSAL_UNIQUE_SOURCE_SUPPORTED"
    elif unique:
        ceiling = "STRUCTURAL_UNIQUE_SOURCE_SUPPORTED"
    elif association_estimable:
        ceiling = "MODEL_CONDITIONAL_ASSOCIATION"
    else:
        ceiling = "DESCRIPTIVE_ONLY"
    explanation = (
        "A unique source is supported under the registered mechanism and modalities."
        if unique
        else "Fit or association evidence does not exclude observationally equivalent source mechanisms."
    )
    return SourceIdentifiabilityAssessment(
        association,
        structural,
        causal,
        source_uniqueness,
        alternatives,
        tuple(identifiable_now),
        tuple(conditional),
        tuple(dict.fromkeys(additional)),
        tuple(dict.fromkeys(experiments)),
        ceiling,
        tuple(dict.fromkeys(evidence + distinguishing)),
        explanation,
    )


def assess_partial_identifiability(
    *,
    target: str,
    observed_information: Iterable[str],
    unobserved_information: Iterable[str],
    point_estimate: float | None = None,
    unique_recovery_supported: bool = False,
    parameter_range: ParameterRange | None = None,
    alternative_mechanisms: Iterable[str] = (),
    robust_conclusion: str = "NOT_ASSESSED",
    most_valuable_additional_data: str = "NOT_ASSESSED",
    evidence_refs: Iterable[str] = (),
) -> IdentificationAssessment:
    """Classify point, set, and non-identification without laundering scenarios."""
    if not target.strip():
        raise ValueError("target must be non-empty")
    observed = tuple(dict.fromkeys(str(item) for item in observed_information if str(item)))
    unobserved = tuple(dict.fromkeys(str(item) for item in unobserved_information if str(item)))
    alternatives = tuple(dict.fromkeys(str(item) for item in alternative_mechanisms if str(item)))
    refs = tuple(dict.fromkeys(str(item) for item in evidence_refs if str(item)))
    if unique_recovery_supported:
        if point_estimate is None:
            raise ValueError("point identification requires a recovered point estimate")
        if not refs:
            raise ValueError("point identification requires evidence_refs")
        identification_class = "POINT_IDENTIFIED"
        identified_set = (float(point_estimate), float(point_estimate))
        declared_range = None
        range_kind = None
        dependence = "Registered identifying design and model conditions."
        allowed = "Report the point estimate within the registered identifying scope."
    elif parameter_range is not None and parameter_range.kind in {
        "DATA_IDENTIFIED_BOUND", "ASSUMPTION_DEFINED_BOUND"
    }:
        identification_class = "SET_IDENTIFIED"
        identified_set = (float(parameter_range.lower), float(parameter_range.upper))
        declared_range = identified_set
        range_kind = parameter_range.kind
        if range_kind == "DATA_IDENTIFIED_BOUND":
            dependence = parameter_range.basis
            allowed = "Report the data-identified set; do not select an arbitrary point within it."
        else:
            dependence = f"Conditional on assumption: {parameter_range.basis}"
            allowed = "Report the set only as assumption-defined, not as a data-identified interval."
        refs = tuple(dict.fromkeys(refs + parameter_range.evidence_refs))
    elif parameter_range is not None:
        identification_class = "UNIDENTIFIED"
        identified_set = None
        declared_range = (float(parameter_range.lower), float(parameter_range.upper))
        range_kind = "SCENARIO_RANGE"
        dependence = f"User/model scenario only: {parameter_range.basis}"
        allowed = "Report sensitivity within the declared scenario range; do not call it an identified interval."
        refs = tuple(dict.fromkeys(refs + parameter_range.evidence_refs))
    else:
        identification_class = "UNIDENTIFIED"
        identified_set = None
        declared_range = None
        range_kind = None
        dependence = "No evidence-supported parameter bound is available."
        allowed = "Do not choose one mechanism or parameter value; report non-identification and design additional evidence."
    return IdentificationAssessment(
        target.strip(), observed, unobserved, identification_class,
        identified_set, declared_range, range_kind, alternatives,
        dependence, robust_conclusion, most_valuable_additional_data,
        allowed, refs,
    )


def bound_outcomes(
    outcomes_by_state: Mapping[str, float],
    *,
    parameter_range_kind: str,
    coverage_certified: bool,
) -> OutcomeBound:
    """Bound outcomes over an explicitly evaluated parameter support."""
    if parameter_range_kind not in RANGE_KINDS[:-1]:
        raise ValueError("unsupported parameter_range_kind")
    if not outcomes_by_state:
        raise ValueError("outcomes_by_state must be non-empty")
    values: list[float] = []
    for value in outcomes_by_state.values():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("outcomes must be numeric")
        numeric = float(value)
        if not isfinite(numeric):
            raise ValueError("outcomes must be finite")
        values.append(numeric)
    if coverage_certified and parameter_range_kind == "DATA_IDENTIFIED_BOUND":
        result_kind = "DATA_IDENTIFIED_BOUND"
        claim = "Outcome bound covers the registered data-identified parameter set."
    elif coverage_certified and parameter_range_kind == "ASSUMPTION_DEFINED_BOUND":
        result_kind = "ASSUMPTION_DEFINED_BOUND"
        claim = "Outcome bound is conditional on the registered assumption-defined set."
    else:
        result_kind = "SCENARIO_RANGE"
        claim = "Observed extrema cover only the evaluated scenarios, not all possible true mechanisms."
    return OutcomeBound(
        min(values), max(values), result_kind, coverage_certified,
        tuple(str(key) for key in outcomes_by_state), claim,
    )


def assess_decision_robustness(
    decisions_by_state: Mapping[str, Iterable[str]],
    *,
    parameter_range_kind: str,
    rankings_by_state: Mapping[str, Iterable[str]] | None = None,
    top_k: int | None = None,
) -> DecisionRobustness:
    """Check whether selections/rankings are invariant on a declared set."""
    if parameter_range_kind not in RANGE_KINDS[:-1]:
        raise ValueError("unsupported parameter_range_kind")
    if not decisions_by_state:
        raise ValueError("decisions_by_state must be non-empty")
    decision_sets = [set(str(item) for item in items) for items in decisions_by_state.values()]
    invariant = all(items == decision_sets[0] for items in decision_sets[1:])
    common = tuple(sorted(set.intersection(*decision_sets)))
    ranking_invariant: bool | None = None
    if rankings_by_state is not None:
        if set(rankings_by_state) != set(decisions_by_state):
            raise ValueError("ranking states must match decision states")
        rankings = [tuple(str(item) for item in items) for items in rankings_by_state.values()]
        if top_k is not None:
            if type(top_k) is not int or top_k < 1:
                raise ValueError("top_k must be a positive integer")
            ranking_invariant = all(
                set(items[:top_k]) == set(rankings[0][:top_k]) for items in rankings[1:]
            )
        else:
            ranking_invariant = all(items == rankings[0] for items in rankings[1:])
    scope = {
        "DATA_IDENTIFIED_BOUND": "data-identified set",
        "ASSUMPTION_DEFINED_BOUND": "assumption-defined set",
        "SCENARIO_RANGE": "scenario range",
    }[parameter_range_kind]
    conclusion = (
        f"The decision is invariant across the evaluated {scope}."
        if invariant
        else f"The decision changes within the evaluated {scope}; report conditional alternatives."
    )
    return DecisionRobustness(
        invariant, common, ranking_invariant,
        tuple(str(key) for key in decisions_by_state), parameter_range_kind,
        "ROBUSTNESS_RANGE", conclusion,
    )


def recommend_additional_evidence(
    candidates: Iterable[AdditionalEvidenceCandidate],
) -> EvidenceDesignRecommendation:
    """Rank lightweight evidence designs by their ability to break ambiguity."""
    scored: list[tuple[AdditionalEvidenceCandidate, int, tuple[str, ...]]] = []
    for candidate in candidates:
        reasons: list[str] = []
        score = 0
        for active, points, reason in (
            (candidate.breaks_mechanism_equivalence, 4, "breaks mechanism equivalence"),
            (candidate.directly_observes_target, 4, "directly observes the target"),
            (candidate.covers_missing_regime, 3, "covers the missing regime"),
            (candidate.adds_directionality, 2, "adds directionality"),
            (candidate.adds_temporal_order, 2, "adds temporal order"),
        ):
            if active:
                score += points
                reasons.append(reason)
        if not candidate.feasible:
            score -= 100
            reasons.append("not currently feasible")
        scored.append((candidate, score, tuple(reasons)))
    if not scored:
        raise ValueError("at least one evidence candidate is required")
    scored.sort(key=lambda item: (-item[1], item[0].observation_type))
    winner, score, reasons = scored[0]
    return EvidenceDesignRecommendation(
        winner.observation_type,
        score,
        "; ".join(reasons) or "no registered information-gain feature",
        winner.ambiguity_resolved,
        tuple((candidate.observation_type, value) for candidate, value, _ in scored),
    )
