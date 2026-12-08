"""Fail-closed certification for probability requirements estimated by trials.

The module deliberately separates an observed sample frequency from a claim
about a population probability or chance constraint.  It consumes the status
of the existing sample-bank registry instead of owning another bank lifecycle.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import floor, sqrt
from statistics import NormalDist
from typing import Any, Protocol


REQUIREMENT_KINDS = (
    "EMPIRICAL_FREQUENCY",
    "EXPECTED_SUCCESS",
    "CHANCE_CONSTRAINT",
    "POPULATION_PROBABILITY",
)
CERTIFICATION_STATES = (
    "EMPIRICALLY_FEASIBLE",
    "CERTIFIED_FEASIBLE",
    "UNCERTAIN_BOUNDARY",
    "INFEASIBLE",
)
EVIDENCE_GAP_STATES = (
    "CERTIFIED",
    "CLEARLY_INFEASIBLE",
    "DATA_LIMITED",
    "MODEL_LIMITED",
    "STRUCTURALLY_UNIDENTIFIED",
    "UNCERTAIN_MIXED",
)


class HoldoutRegistry(Protocol):
    """The narrow part of SampleBankRegistry needed by certification."""

    def final_holdout_status(self, current_candidate_hash: str) -> str: ...


@dataclass(frozen=True, slots=True)
class ProbabilityRequirement:
    kind: str
    estimand: str
    requires_population_certificate: bool
    interpretation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class FreshHoldoutCheck:
    valid: bool
    status: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ProbabilityCertification:
    requirement_kind: str
    state: str
    successes: int
    trials: int
    estimate: float
    threshold: float
    confidence: float
    one_sided_lower: float
    one_sided_upper: float
    holdout_status: str
    evidence_escalation: str
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AdaptiveSamplingDecision:
    action: str
    additional_trials: int
    projected_total_trials: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DownstreamDependencyAudit:
    learned_quantity: str
    model_quality: str
    calibration_quality: str
    uncertainty_propagated: bool
    decision_changes_under_plausible_error: bool | None
    state: str
    allowed_claim: str
    evidence_refs: tuple[str, ...]
    principle: str = "Downstream rigor cannot repair upstream uncertainty."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class EvidenceGapDiagnosis:
    current_state: str
    requirement: str
    estimate: float
    confidence_bound: tuple[float, float]
    threshold: float
    sample_size: int
    event_count: int
    metric_kind: str
    why_uncertain: str
    gap_type: str
    more_data_useful: bool
    planned_additional_evidence: str
    model_quality_limit: str
    final_allowed_claim: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_card(self) -> dict[str, Any]:
        return {
            "CURRENT_STATE": self.current_state,
            "REQUIREMENT": self.requirement,
            "ESTIMATE": self.estimate,
            "BOUND": list(self.confidence_bound),
            "THRESHOLD": self.threshold,
            "WHY_UNCERTAIN": self.why_uncertain,
            "GAP_TYPE": self.gap_type,
            "MORE_DATA_USEFUL": self.more_data_useful,
            "PLANNED_ADDITIONAL_EVIDENCE": self.planned_additional_evidence,
            "MODEL_QUALITY_LIMIT": self.model_quality_limit,
            "FINAL_ALLOWED_CLAIM": self.final_allowed_claim,
        }


@dataclass(frozen=True, slots=True)
class BinomialSampleSizePlan:
    status: str
    target_sample_size_estimate: int | None
    additional_independent_trials: int
    assumed_true_rate: float
    target_confidence: float
    target_bound: float | None
    formal_looks: int
    plan_frozen_before_collection: bool
    caution: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_probability_requirement(*, target_kind: str) -> ProbabilityRequirement:
    """Classify an explicit requirement field; this is not free-text NLP.

    Callers should first extract the problem's quantifier into ``target_kind``.
    Accepted aliases make configuration ergonomic without guessing the wording.
    """
    if not isinstance(target_kind, str) or not target_kind.strip():
        raise ValueError("target_kind must be a non-empty explicit requirement")
    key = target_kind.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "empirical": "EMPIRICAL_FREQUENCY",
        "empirical_frequency": "EMPIRICAL_FREQUENCY",
        "sample_frequency": "EMPIRICAL_FREQUENCY",
        "expected": "EXPECTED_SUCCESS",
        "expected_success": "EXPECTED_SUCCESS",
        "mean_success": "EXPECTED_SUCCESS",
        "chance": "CHANCE_CONSTRAINT",
        "chance_constraint": "CHANCE_CONSTRAINT",
        "population": "POPULATION_PROBABILITY",
        "population_probability": "POPULATION_PROBABILITY",
    }
    kind = aliases.get(key)
    if kind is None:
        raise ValueError(
            "target_kind must explicitly identify empirical frequency, expected "
            "success, chance constraint, or population probability"
        )
    if kind == "EMPIRICAL_FREQUENCY":
        return ProbabilityRequirement(
            kind,
            "observed success fraction in the registered sample bank",
            False,
            "The threshold applies only to the realized sample frequency.",
        )
    interpretations = {
        "EXPECTED_SUCCESS": "The threshold applies to a Bernoulli expectation.",
        "CHANCE_CONSTRAINT": "The model requires a lower bound on event probability.",
        "POPULATION_PROBABILITY": "The claim concerns the data-generating population.",
    }
    return ProbabilityRequirement(
        kind,
        "population Bernoulli success probability",
        True,
        interpretations[kind],
    )


def require_fresh_holdout(
    registry: HoldoutRegistry,
    *,
    current_candidate_hash: str,
) -> FreshHoldoutCheck:
    """Return whether final evidence is current for the candidate being claimed."""
    status = registry.final_holdout_status(current_candidate_hash)
    if status == "CURRENT":
        return FreshHoldoutCheck(True, status, "one-shot holdout matches the candidate")
    if status == "STALE":
        return FreshHoldoutCheck(
            False,
            status,
            "candidate changed after final evaluation; open a new independent holdout",
        )
    return FreshHoldoutCheck(
        False,
        status,
        "no final holdout has evaluated the frozen candidate",
    )


def one_sided_wilson_bounds(
    successes: int,
    trials: int,
    *,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """Return lower and upper one-sided Wilson bounds for a binomial proportion."""
    _validate_inputs(successes, trials, confidence)
    estimate = successes / trials
    z_value = NormalDist().inv_cdf(confidence)
    denominator = 1 + z_value**2 / trials
    center = (estimate + z_value**2 / (2 * trials)) / denominator
    margin = (
        z_value
        * sqrt(estimate * (1 - estimate) / trials + z_value**2 / (4 * trials**2))
        / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def certify_probabilistic_feasibility(
    requirement: ProbabilityRequirement,
    *,
    successes: int,
    trials: int,
    threshold: float,
    confidence: float = 0.95,
    holdout: FreshHoldoutCheck | None = None,
) -> ProbabilityCertification:
    """Classify empirical or population feasibility without overclaiming."""
    if requirement.kind not in REQUIREMENT_KINDS:
        raise ValueError("unsupported probability requirement kind")
    _validate_inputs(successes, trials, confidence)
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
        raise ValueError("threshold must be numeric")
    threshold = float(threshold)
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must lie in [0, 1]")
    estimate = successes / trials
    lower, upper = one_sided_wilson_bounds(
        successes, trials, confidence=confidence
    )

    if not requirement.requires_population_certificate:
        state = "EMPIRICALLY_FEASIBLE" if estimate >= threshold else "INFEASIBLE"
        explanation = (
            "The registered sample frequency meets the empirical threshold."
            if state == "EMPIRICALLY_FEASIBLE"
            else "The registered sample frequency misses the empirical threshold."
        )
        return ProbabilityCertification(
            requirement.kind,
            state,
            successes,
            trials,
            estimate,
            threshold,
            confidence,
            lower,
            upper,
            "NOT_REQUIRED",
            "REPORT_EMPIRICAL_SCOPE",
            explanation,
        )

    holdout_status = holdout.status if holdout is not None else "UNOPENED"
    if holdout is None or not holdout.valid:
        reason = holdout.reason if holdout is not None else "fresh holdout evidence is absent"
        return ProbabilityCertification(
            requirement.kind,
            "UNCERTAIN_BOUNDARY",
            successes,
            trials,
            estimate,
            threshold,
            confidence,
            lower,
            upper,
            holdout_status,
            "FREEZE_CANDIDATE_AND_COLLECT_NEW_HOLDOUT",
            reason,
        )
    if lower >= threshold:
        state = "CERTIFIED_FEASIBLE"
        escalation = "NO_STRONGER_CLAIM_NEEDED"
        explanation = "The one-sided lower confidence bound meets the threshold."
    elif upper < threshold:
        state = "INFEASIBLE"
        escalation = "REVISE_CANDIDATE_WITHOUT_REUSING_HOLDOUT"
        explanation = "The one-sided upper confidence bound is below the threshold."
    else:
        state = "UNCERTAIN_BOUNDARY"
        escalation = "COLLECT_ADDITIONAL_INDEPENDENT_TRIALS"
        explanation = "The one-sided interval still crosses the threshold."
    return ProbabilityCertification(
        requirement.kind,
        state,
        successes,
        trials,
        estimate,
        threshold,
        confidence,
        lower,
        upper,
        holdout_status,
        escalation,
        explanation,
    )


def recommend_adaptive_sampling(
    certification: ProbabilityCertification,
    *,
    max_total_trials: int,
    minimum_batch: int = 100,
) -> AdaptiveSamplingDecision:
    """Compatibility wrapper for one preregistered additional batch.

    The batch size is frozen before collection and the next formal confidence
    check occurs once, at the planned endpoint.  This is not a sequential
    ``sample-until-pass`` rule.
    """
    if type(max_total_trials) is not int or max_total_trials < certification.trials:
        raise ValueError("max_total_trials must be an integer at least equal to trials")
    if type(minimum_batch) is not int or minimum_batch < 1:
        raise ValueError("minimum_batch must be a positive integer")
    if certification.state in {
        "CERTIFIED_FEASIBLE",
        "EMPIRICALLY_FEASIBLE",
        "INFEASIBLE",
    }:
        return AdaptiveSamplingDecision(
            "STOP",
            0,
            certification.trials,
            f"terminal evidence state: {certification.state}",
        )
    remaining = max_total_trials - certification.trials
    if remaining == 0:
        return AdaptiveSamplingDecision(
            "STOP_UNCERTAIN",
            0,
            certification.trials,
            "registered sampling budget is exhausted at the decision boundary",
        )
    plan = plan_binomial_sample_size(
        threshold=certification.threshold,
        assumed_true_rate=certification.estimate,
        confidence=certification.confidence,
        current_trials=certification.trials,
        max_total_trials=remaining,
    )
    if plan.status != "PLANNED":
        return AdaptiveSamplingDecision(
            "STOP_REVISE_CANDIDATE",
            0,
            certification.trials,
            plan.caution,
        )
    desired = max(minimum_batch, plan.additional_independent_trials)
    additional = min(remaining, desired)
    return AdaptiveSamplingDecision(
        "CONTINUE_WITH_NEW_INDEPENDENT_BATCH",
        additional,
        certification.trials + additional,
        "freeze this single additional batch before collection and perform one formal check at its endpoint",
    )


def audit_downstream_dependency(
    *,
    learned_quantity: str,
    model_quality: str,
    calibration_quality: str = "NOT_ASSESSED",
    uncertainty_propagated: bool,
    decision_changes_under_plausible_error: bool | None,
    evidence_refs: tuple[str, ...] = (),
) -> DownstreamDependencyAudit:
    """Audit a learned upstream quantity without hard-coded metric cutoffs."""
    if not learned_quantity.strip():
        raise ValueError("learned_quantity must be non-empty")
    quality = model_quality.upper()
    calibration = calibration_quality.upper()
    allowed_quality = {"ADEQUATE", "WEAK", "UNKNOWN", "NOT_APPLICABLE", "NOT_ASSESSED"}
    if quality not in allowed_quality or calibration not in allowed_quality:
        raise ValueError("model and calibration quality must use registered qualitative states")
    refs = tuple(dict.fromkeys(str(item) for item in evidence_refs if str(item)))
    weak = quality == "WEAK" or calibration == "WEAK"
    if weak and decision_changes_under_plausible_error is not False:
        state = "MODEL_LIMITED"
        claim = "Downstream result is conditional on a weak upstream learned quantity."
    elif not uncertainty_propagated:
        state = "UNCERTAINTY_NOT_PROPAGATED"
        claim = "Report the point decision only as conditional; propagate upstream uncertainty before a robust claim."
    elif decision_changes_under_plausible_error is None:
        state = "DECISION_SENSITIVITY_UNKNOWN"
        claim = "Decision robustness is unproven until plausible upstream errors are perturbed."
    elif decision_changes_under_plausible_error:
        state = "MODEL_LIMITED"
        claim = "Plausible upstream error changes the downstream decision or ranking."
    else:
        state = "UPSTREAM_SUFFICIENT"
        claim = "The downstream claim is supported within the audited model-error range."
    return DownstreamDependencyAudit(
        learned_quantity.strip(),
        quality,
        calibration,
        uncertainty_propagated,
        decision_changes_under_plausible_error,
        state,
        claim,
        refs,
    )


def diagnose_evidence_gap(
    *,
    estimate: float,
    confidence_bound: tuple[float, float],
    threshold: float,
    sample_size: int,
    event_count: int,
    metric_kind: str,
    requirement_kind: str,
    model_quality: DownstreamDependencyAudit | None = None,
    holdout_valid: bool = True,
    holdout_issue: str | None = None,
    target_observable: bool = True,
    required_regime_observed: bool = True,
    additional_data_feasible: bool = True,
) -> EvidenceGapDiagnosis:
    """Explain why a certificate fails and whether more same-design data help."""
    lower, upper = _validate_gap_inputs(
        estimate, confidence_bound, threshold, sample_size, event_count
    )
    requirement = requirement_kind.strip().upper()
    metric = metric_kind.strip().upper()
    if not requirement or not metric:
        raise ValueError("metric_kind and requirement_kind must be non-empty")
    model_limit = model_quality.state if model_quality else "NOT_ASSESSED"

    if not holdout_valid:
        reason = holdout_issue or "final evidence is not a valid one-shot independent holdout"
        return EvidenceGapDiagnosis(
            "UNCERTAIN_MIXED", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric, reason, "UNCERTAIN_MIXED",
            additional_data_feasible,
            "Freeze the candidate and a one-look sampling plan, then collect a new independent holdout.",
            model_limit,
            "No population certificate; report only non-final exploratory evidence.",
        )
    if not target_observable or not required_regime_observed:
        missing = "target outcome" if not target_observable else "required regime"
        return EvidenceGapDiagnosis(
            "STRUCTURALLY_UNIDENTIFIED", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric,
            f"The current data-generating process does not observe the {missing}.",
            "STRUCTURALLY_UNIDENTIFIED", False,
            "Design target/regime-specific observations; repeated same-design sampling cannot identify the estimand.",
            model_limit,
            "Unidentified under current data; use sensitivity or partial-identification claims only.",
        )
    if upper < threshold:
        return EvidenceGapDiagnosis(
            "CLEARLY_INFEASIBLE", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric,
            "Even the one-sided upper confidence bound is below the requirement.",
            "CLEARLY_INFEASIBLE", False,
            "Stop sampling this frozen candidate; revise the model or weaken the requirement without reusing the holdout.",
            model_limit,
            "The current candidate does not meet the registered requirement.",
        )
    if model_quality is not None and model_quality.state != "UPSTREAM_SUFFICIENT":
        return EvidenceGapDiagnosis(
            "MODEL_LIMITED", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric,
            f"Upstream dependency audit is {model_quality.state}: {model_quality.allowed_claim}",
            "MODEL_LIMITED", False,
            "Improve or redefine the upstream model and test downstream decision sensitivity before collecting a larger final holdout.",
            model_limit,
            model_quality.allowed_claim,
        )
    if lower >= threshold:
        return EvidenceGapDiagnosis(
            "CERTIFIED", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric,
            "The one-sided lower confidence bound meets the requirement.",
            "CERTIFIED", False, "No escalation is required for this registered claim.",
            model_limit,
            "The registered population requirement is certified at the stated confidence level.",
        )
    if estimate > threshold and additional_data_feasible:
        return EvidenceGapDiagnosis(
            "DATA_LIMITED", requirement, estimate, (lower, upper), threshold,
            sample_size, event_count, metric,
            f"The point estimate has positive margin, but n={sample_size} with {event_count} target events leaves the interval crossing the threshold.",
            "DATA_LIMITED", True,
            "Precompute and freeze one additional independent sample size; perform one formal check at the endpoint.",
            model_limit,
            "Uncertain boundary; the point estimate is not a population certificate.",
        )
    return EvidenceGapDiagnosis(
        "UNCERTAIN_MIXED", requirement, estimate, (lower, upper), threshold,
        sample_size, event_count, metric,
        "The interval crosses the threshold and the point estimate has no positive margin.",
        "UNCERTAIN_MIXED", False,
        "Do not sample until passing; revise the model/claim or collect evidence only under a justified fixed plan.",
        model_limit,
        "Uncertain and not currently promising for certification.",
    )


def plan_binomial_sample_size(
    *,
    threshold: float,
    assumed_true_rate: float,
    confidence: float = 0.95,
    current_trials: int = 0,
    max_total_trials: int = 1_000_000,
    additional_data_feasible: bool = True,
) -> BinomialSampleSizePlan:
    """Plan one fixed-look binomial sample using a Wilson lower bound."""
    for name, value in (("threshold", threshold), ("assumed_true_rate", assumed_true_rate)):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= float(value) <= 1:
            raise ValueError(f"{name} must lie in [0, 1]")
    if type(current_trials) is not int or current_trials < 0:
        raise ValueError("current_trials must be a non-negative integer")
    if type(max_total_trials) is not int or max_total_trials < 1:
        raise ValueError("max_total_trials must be a positive new-bank limit")
    if not additional_data_feasible:
        return BinomialSampleSizePlan(
            "DATA_UNAVAILABLE", None, 0, float(assumed_true_rate), float(confidence),
            None, 1, True,
            "The needed independent observations are unavailable; use model revision, sensitivity, or partial identification.",
        )
    if assumed_true_rate <= threshold:
        return BinomialSampleSizePlan(
            "NO_POSITIVE_MARGIN", None, 0, float(assumed_true_rate), float(confidence),
            None, 1, True,
            "The assumed true rate does not exceed the threshold; more data is not a plausible route to a passing lower bound.",
        )
    for total in range(1, max_total_trials + 1):
        expected_successes = floor(float(assumed_true_rate) * total)
        lower, _ = one_sided_wilson_bounds(
            expected_successes, total, confidence=confidence
        )
        if lower >= threshold:
            return BinomialSampleSizePlan(
                "PLANNED", total, total,
                float(assumed_true_rate), float(confidence), lower, 1, True,
                "This is a planning estimate for a new independent confirmation bank, not a promise of certification. Freeze its endpoint before collection, inspect it once, and do not silently pool the planning holdout without a valid sequential design.",
            )
    return BinomialSampleSizePlan(
        "LIMIT_EXCEEDED", None, 0, float(assumed_true_rate), float(confidence),
        None, 1, True,
        "No fixed-look target within the registered maximum clears the planned Wilson lower bound.",
    )


def _validate_gap_inputs(
    estimate: float,
    confidence_bound: tuple[float, float],
    threshold: float,
    sample_size: int,
    event_count: int,
) -> tuple[float, float]:
    numeric = (estimate, threshold, *confidence_bound)
    if len(confidence_bound) != 2 or any(
        not isinstance(value, (int, float)) or isinstance(value, bool)
        for value in numeric
    ):
        raise ValueError("estimate, threshold, and two confidence bounds must be numeric")
    estimate = float(estimate)
    threshold = float(threshold)
    lower, upper = map(float, confidence_bound)
    if not 0 <= lower <= estimate <= upper <= 1 or not 0 <= threshold <= 1:
        raise ValueError("probability estimate and ordered confidence bounds must lie in [0, 1]")
    if type(sample_size) is not int or sample_size < 1:
        raise ValueError("sample_size must be a positive integer")
    if type(event_count) is not int or not 0 <= event_count <= sample_size:
        raise ValueError("event_count must satisfy 0 <= event_count <= sample_size")
    return lower, upper


def _validate_inputs(successes: int, trials: int, confidence: float) -> None:
    if (
        type(successes) is not int
        or type(trials) is not int
        or trials < 1
        or not 0 <= successes <= trials
    ):
        raise ValueError("successes and trials must satisfy 0 <= successes <= trials")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        raise ValueError("confidence must be numeric")
    if not 0.5 < float(confidence) < 1:
        raise ValueError("one-sided confidence must lie between 0.5 and 1")
