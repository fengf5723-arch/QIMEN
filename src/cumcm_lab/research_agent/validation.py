"""Claim-aware, low-cost-first Validation Planner V1."""

from __future__ import annotations

import math
import re

from .types import (
    ClaimRecord,
    ClaimType,
    CostLevel,
    ModelReliabilitySummary,
    ModelSpec,
    ReliabilitySignals,
    ValidationPlan,
)


_DECISION_RELEVANT_IMPACTS = {
    "PRIMARY_PREDICTION",
    "OPTIMAL_SOLUTION",
    "RANKING",
    "FEASIBILITY",
    "THRESHOLD_CROSSING",
    "PAPER_CONCLUSION",
}
_CORE_CONVERGENCE_CHECKS = {
    "POINT_ESTIMATE_STABILITY",
    "STANDARD_ERROR",
    "CONFIDENCE_INTERVAL",
    "CONFIDENCE_INTERVAL_WIDTH",
}
_HEURISTIC_OPTIMALITY_EVIDENCE = {
    "MULTISTART_AGREEMENT",
    "REPEATED_RANDOM_SEEDS",
    "HEURISTIC_REPEATABILITY",
}
_MATHEMATICAL_OPTIMALITY_EVIDENCE = {
    "ANALYTICAL_PROOF",
    "BRANCH_AND_BOUND_CERTIFICATE",
    "CERTIFIED_PRUNING_COVERAGE",
    "COMPLETE_SEARCH_SPACE",
    "CONVEXITY_PROOF",
    "DYNAMIC_PROGRAMMING_COMPLETENESS",
    "EXHAUSTIVE_ENUMERATION",
    "KKT_SUFFICIENT_CONDITIONS",
    "LOWER_UPPER_BOUND",
    "MONOTONICITY_PROOF",
    "OPTIMALITY_GAP_CERTIFICATE",
    "PROVEN_GLOBAL_OPTIMUM",
    "VALID_BOUND",
}
_NEGATED_OPTIMALITY_RE = re.compile(
    r"(?:未|没有|不能|不应|并非|不是|不足以|\bnot\b|\bcannot\b)"
    r"[^。；;\n]{0,45}(?:最优|最佳|最低成本|global(?:ly)? optimal|optimum)",
    re.IGNORECASE,
)
_STRONG_OPTIMALITY_RE = re.compile(
    r"全局最优|严格最优|绝对最优|最优解|最优方案|最低成本方案|最佳方案|"
    r"\bglobal(?:ly)?\s+optimal\b|\bglobal\s+optimum\b|"
    r"\boptimal\b|\bminimum\b|\bmaximum\b",
    re.IGNORECASE,
)


def _label(value: str) -> str:
    return value.strip().upper().replace("-", "_").replace(" ", "_")


def _strong_optimality_requested(signals: ReliabilitySignals) -> bool:
    if signals.strong_optimality_claim:
        return True
    return any(
        _STRONG_OPTIMALITY_RE.search(_NEGATED_OPTIMALITY_RE.sub("", text))
        for text in signals.proposed_claim_texts
    )


def _threshold_certification(signals: ReliabilitySignals) -> str:
    threshold = signals.probability_threshold
    interval = signals.probability_interval
    if threshold is None and interval is None:
        return "NOT_APPLICABLE"
    if threshold is None or interval is None:
        return "NOT_ESTABLISHED"
    values = (threshold, *interval)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        for value in values
    ):
        raise ValueError("probability threshold and interval must be finite numbers")
    lower, upper = (float(interval[0]), float(interval[1]))
    if lower > upper:
        raise ValueError("probability_interval must be ordered")
    direction = _label(signals.probability_direction)
    if direction == "AT_LEAST":
        return "ESTABLISHED" if lower >= float(threshold) else "NOT_ESTABLISHED"
    if direction == "AT_MOST":
        return "ESTABLISHED" if upper <= float(threshold) else "NOT_ESTABLISHED"
    raise ValueError("probability_direction must be AT_LEAST or AT_MOST")


def assess_model_reliability(signals: ReliabilitySignals) -> ModelReliabilitySummary:
    """Identify needed analysis without choosing or running a mathematical method."""

    parameters = set(signals.model_parameters)
    normalized_impacts = {
        parameter: {_label(impact) for impact in impacts}
        for parameter, impacts in signals.parameter_impacts.items()
    }
    key_parameters = tuple(
        sorted(
            parameter
            for parameter in parameters
            if normalized_impacts.get(parameter, set()) & _DECISION_RELEVANT_IMPACTS
        )
    )
    undeclared_impact_parameters = tuple(
        sorted(set(normalized_impacts).difference(parameters))
    )
    key_parameter_present = bool(key_parameters)
    if key_parameter_present:
        key_parameter_status = "PRESENT"
    elif parameters and not normalized_impacts:
        key_parameter_status = "IMPACT_NOT_ASSESSED"
    else:
        key_parameter_status = "ABSENT"
    sensitivity_status = (
        "CHECKED"
        if key_parameter_present and signals.sensitivity_evidence_present
        else "REQUIRED"
        if key_parameter_present
        else "NOT_REQUIRED"
    )

    stochastic_result = bool(signals.stochastic_sources)
    convergence_checks = {_label(item) for item in signals.convergence_checks}
    required_convergence = set(_CORE_CONVERGENCE_CHECKS)
    impact_union = (
        set().union(*normalized_impacts.values()) if normalized_impacts else set()
    )
    impact_union.update(_label(item) for item in signals.stochastic_output_roles)
    if signals.probability_threshold is not None:
        impact_union.add("THRESHOLD_CROSSING")
    if "RANKING" in impact_union:
        required_convergence.add("RANKING_STABILITY")
    if {"FEASIBILITY", "THRESHOLD_CROSSING"} & impact_union:
        required_convergence.add("FEASIBILITY_STABILITY")
    if "OPTIMAL_SOLUTION" in impact_union:
        required_convergence.add("OPTIMAL_SOLUTION_STABILITY")
    missing_convergence = tuple(sorted(required_convergence - convergence_checks))
    convergence_status = (
        "REQUIRED"
        if stochastic_result and missing_convergence
        else "CHECKED"
        if stochastic_result
        else "NOT_APPLICABLE"
    )
    threshold_certification = _threshold_certification(signals)

    optimality_requested = _strong_optimality_requested(signals)
    evidence_labels = {_label(item) for item in signals.optimality_evidence}
    global_certificate_present = bool(
        signals.global_optimality_certified
        and evidence_labels & _MATHEMATICAL_OPTIMALITY_EVIDENCE
    )
    if not optimality_requested:
        optimality_evidence_level = "NOT_APPLICABLE"
    elif global_certificate_present:
        optimality_evidence_level = "PROVEN_GLOBAL_OPTIMUM"
    elif evidence_labels and evidence_labels.issubset(
        _HEURISTIC_OPTIMALITY_EVIDENCE
    ):
        optimality_evidence_level = "HEURISTIC_ONLY"
    elif evidence_labels & _MATHEMATICAL_OPTIMALITY_EVIDENCE:
        optimality_evidence_level = "PARTIAL_CERTIFICATE"
    elif evidence_labels:
        optimality_evidence_level = "UNRECOGNIZED"
    else:
        optimality_evidence_level = "MISSING"
    optimality_claim_status = (
        "SUPPORTED"
        if optimality_requested and global_certificate_present
        else "UNSUPPORTED"
        if optimality_requested
        else "NOT_REQUESTED"
    )
    partial_scope = _label(signals.search_scope) in {
        "PARTIAL",
        "TRUNCATED",
        "SEARCHED_REGION_ONLY",
    }
    recommended_claim = (
        "GLOBAL_OPTIMUM"
        if optimality_claim_status == "SUPPORTED"
        else "BEST_WITHIN_SEARCHED_REGION"
        if optimality_claim_status == "UNSUPPORTED" and partial_scope
        else "BEST_FOUND_CANDIDATE"
        if optimality_claim_status == "UNSUPPORTED"
        else "NO_OPTIMALITY_CLAIM"
    )
    claim_scope = signals.claim_scope.strip()
    if not claim_scope and recommended_claim == "BEST_WITHIN_SEARCHED_REGION":
        claim_scope = "在已搜索区域内"
    elif not claim_scope and recommended_claim == "BEST_FOUND_CANDIDATE":
        claim_scope = "在当前已评估候选中"
    elif not claim_scope and recommended_claim == "GLOBAL_OPTIMUM":
        claim_scope = "在已认证的模型与决策域内"
    elif not claim_scope:
        claim_scope = "UNSPECIFIED"

    methods = tuple(dict.fromkeys(item for item in signals.primary_methods if item.strip()))
    useful_alternative = bool(
        signals.low_cost_alternative
        and signals.low_cost_alternative.strip()
        and signals.alternative_explanatory_value
    )
    method_comparison_status = (
        "CONSIDER"
        if len(methods) == 1 and useful_alternative
        else "ALREADY_COVERED"
        if len(methods) > 1
        else "NOT_TRIGGERED"
    )

    uncertainty_status = (
        "REQUIRED"
        if stochastic_result
        and not {"STANDARD_ERROR", "CONFIDENCE_INTERVAL"}.issubset(convergence_checks)
        else "CHECKED"
        if stochastic_result
        else "NOT_APPLICABLE"
    )
    robustness_status = (
        "CHECKED"
        if signals.robustness_evidence_present
        or (key_parameter_present and signals.sensitivity_evidence_present)
        else "REQUIRED"
        if key_parameter_present
        else "NOT_ASSESSED"
    )

    break_conditions: list[str] = []
    priorities: list[str] = []
    if optimality_claim_status == "UNSUPPORTED":
        break_conditions.append("GLOBAL_OPTIMALITY_NOT_CERTIFIED")
        priorities.append("OPTIMALITY_EVIDENCE_REQUIRED")
    if sensitivity_status == "REQUIRED":
        break_conditions.append("KEY_PARAMETER_CAN_CHANGE_MAJOR_CONCLUSION")
        priorities.append("SENSITIVITY_REQUIRED")
    if convergence_status == "REQUIRED":
        break_conditions.append("STOCHASTIC_CONCLUSION_LACKS_CONVERGENCE_EVIDENCE")
        priorities.append("CONVERGENCE_CHECK_REQUIRED")
    if threshold_certification == "NOT_ESTABLISHED":
        break_conditions.append("EMPIRICAL_THRESHOLD_CERTIFICATION_NOT_ESTABLISHED")
    if undeclared_impact_parameters:
        break_conditions.append("PARAMETER_IMPACT_NOT_BOUND_TO_MODEL_PARAMETER")
    if method_comparison_status == "CONSIDER":
        priorities.append("METHOD_COMPARISON_CONSIDER")

    return ModelReliabilitySummary(
        key_parameter_present=key_parameter_present,
        key_parameter_status=key_parameter_status,
        sensitivity_status=sensitivity_status,
        stochastic_result=stochastic_result,
        stochastic_status="TRUE" if stochastic_result else "FALSE",
        convergence_status=convergence_status,
        missing_convergence_checks=missing_convergence if stochastic_result else (),
        empirical_threshold_certification=threshold_certification,
        optimality_evidence_required=optimality_requested,
        optimality_claim_status=optimality_claim_status,
        optimality_evidence_level=optimality_evidence_level,
        recommended_claim=recommended_claim,
        method_comparison_status=method_comparison_status,
        uncertainty_status=uncertainty_status,
        robustness_status=robustness_status,
        break_conditions=tuple(break_conditions),
        claim_scope=claim_scope,
        routing_priorities=tuple(priorities),
    )


_PLANS: dict[ClaimType, tuple[tuple[str, str, str, str, str, CostLevel], ...]] = {
    ClaimType.ANALYTICAL_EQUATION: (
        ("dimensional_consistency", "An equation is invalid if its terms have incompatible dimensions.", "Check units for every additive equality and both sides.", "All matched terms have compatible dimensions.", "Return to MODEL_FORMALIZATION; the equation or variable definition is inconsistent.", CostLevel.LOW),
        ("residual_and_boundary_limit", "Substitution and limits test both algebra and declared scope.", "Evaluate one exact substitution and each registered boundary limit.", "Residual is zero within the declared arithmetic tolerance and limits match expectations.", "Reject or narrow the equation Claim; do not continue to paper.", CostLevel.LOW),
        ("existence_uniqueness", "Existence or uniqueness requires an analytical condition, not a numerical solution.", "Check a named theorem's assumptions or provide a direct argument for the stated domain.", "All assumptions are explicitly satisfied or the Claim is downgraded.", "Keep the Claim unproved and route to MODEL_CLOSURE.", CostLevel.MEDIUM),
    ),
    ClaimType.MONOTONIC_CLAIM: (
        ("derivative_or_order_sign", "Monotonicity is a domain-wide sign Claim.", "Derive the sign of the derivative/difference or prove order preservation on the full domain.", "The sign is nonnegative/nonpositive everywhere in scope.", "Narrow the domain, find the turning point, or reject monotonicity.", CostLevel.LOW),
        ("numerical_spot_check", "A few points can expose errors but cannot prove monotonicity.", "Evaluate boundary, interior, and near-critical ordered pairs.", "No counterexample is found in registered probes.", "Treat the Claim as unsupported; numerical success remains only supporting evidence.", CostLevel.LOW),
    ),
    ClaimType.FITTING_MODEL: (
        ("fit_and_baseline_metrics", "Fit quality needs a same-sample baseline and scale-aware error.", "Compute registered R2 when meaningful plus RMSE and baseline RMSE.", "The fitted model improves the declared metric without hidden sample changes.", "Retain the baseline or change the model; do not cherry-pick metrics.", CostLevel.LOW),
        ("residual_diagnostics", "Residual structure reveals model mismatch.", "Inspect residual center, pattern, heteroscedasticity, and influential points without automatic deletion.", "No load-bearing violation is hidden; limitations are recorded.", "Revise the model or downgrade inferential wording.", CostLevel.LOW),
        ("holdout_or_cross_channel", "Generalization cannot be inferred from in-sample fit.", "Use the predeclared holdout/cross-channel split when available; add CI only when justified.", "Performance remains acceptable on untouched evidence.", "Return to model selection or limit the Claim to interpolation/in-sample fit.", CostLevel.MEDIUM),
    ),
    ClaimType.OPTIMIZATION_MODEL: (
        ("independent_hard_constraint_recompute", "Saved actual_* fields are not an independent constraint check.", "Recompute each registered hard constraint from primitive state variables.", "Every registered primitive state satisfies the constraint within tolerance.", "Reject the candidate; do not promote feasibility Claims.", CostLevel.LOW),
        ("independent_feasibility", "A solver status is not an independent constraint check.", "Recompute bounds, integrality, every hard constraint, and the objective from saved variables.", "All hard violations are within registered tolerance and objective agrees.", "Reject the solution from the successful manifest.", CostLevel.LOW),
        ("active_constraints_and_neighbors", "Nearby feasible alternatives expose indexing and local-quality errors.", "Report active constraints and compare declared neighboring feasible solutions.", "The candidate remains feasible and no checked neighbor contradicts the wording.", "Downgrade optimality or return to formulation/search.", CostLevel.LOW),
        ("multistart_or_kkt_when_applicable", "Nonconvex/local methods need scope-appropriate evidence.", "Use multi-start for local search or KKT only when differentiability and constraint qualifications apply.", "Starts agree or local certificates are satisfied within scope.", "Call the result best observed/feasible, not globally optimal.", CostLevel.MEDIUM),
    ),
    ClaimType.PROBABILISTIC_MODEL: (
        ("interval_and_estimand", "A probability Claim needs a defined estimand and uncertainty.", "Compute the predeclared interval for the correct sampling unit.", "The interval supports the stated threshold with required qualifiers.", "Collect independent evidence or report an uncertain boundary.", CostLevel.LOW),
        ("convergence_or_calibration", "Repeated sampling or probability predictions need convergence/calibration evidence.", "Check running estimate stability or a calibration summary when meaningful.", "The registered criterion is met without reusing a tuned holdout.", "Increase evidence within budget or narrow the Claim.", CostLevel.MEDIUM),
        ("independent_validation_sample", "The same sample cannot both tune and certify a probability threshold.", "Evaluate the frozen candidate once on a fresh registered sample.", "The independent result meets the predeclared decision rule.", "Invalidate the certification and return to evidence planning.", CostLevel.MEDIUM),
    ),
    ClaimType.GEOMETRIC_MODEL: (
        ("exact_approximation_relation", "Geometry approximations must state whether they safely accept or reject.", "Compare exact and approximate relations on one analytic case.", "The direction of error matches the declared safe relation.", "Use exact fallback or remove the safety Claim.", CostLevel.LOW),
        ("boundary_cases", "Contact, tangency, and degeneracy often reverse inequalities.", "Check each registered geometric boundary and one just-inside/just-outside case.", "Boundary classification matches the definition.", "Return to geometric formalization.", CostLevel.LOW),
    ),
    ClaimType.DYNAMIC_MODEL: (
        ("initial_boundary_conditions", "A trajectory is undefined without complete conditions.", "Verify every state has the required initial/boundary value and compatible units.", "Conditions are complete and consistent.", "Return to MODEL_FORMALIZATION.", CostLevel.LOW),
        ("limiting_and_trajectory_consistency", "Long-run behavior and conservation can falsify the dynamics.", "Check a short trajectory, equilibrium/limit, and registered invariant.", "Trajectory respects the equation, limits, and invariants.", "Revise the dynamics or restrict its domain.", CostLevel.LOW),
    ),
    ClaimType.NETWORK_MODEL: (
        ("representation_and_path_replay", "Graph conversion can silently change entity or path semantics.", "Reconstruct one path and one disconnected/forbidden negative case from source facts.", "Nodes, edges, costs, and feasibility match the physical problem.", "Return to abstraction and graph construction.", CostLevel.LOW),
    ),
    ClaimType.MECHANISM: (
        ("mechanism_equation_trace", "Every load-bearing mechanism statement must change mathematics.", "Trace each mechanism phrase to an equation, constraint, or declared assumption.", "No mechanism phrase is decorative or unmapped.", "Return to MODEL_FORMALIZATION.", CostLevel.LOW),
        ("independent_hard_constraint_recompute", "Saved actual_* fields are not an independent constraint check.", "Recompute each registered hard constraint from primitive state variables.", "Every registered primitive state satisfies the constraint within tolerance.", "Reject the candidate; do not promote feasibility Claims.", CostLevel.LOW),
    ),
    ClaimType.ALGORITHM: (
        ("toy_oracle_and_termination", "A small oracle exposes semantic and stopping errors cheaply.", "Compare with exhaustive/manual truth on one toy case and check the stop condition.", "Outputs and termination agree with the oracle within scope.", "Fix the algorithm before any large run.", CostLevel.LOW),
    ),
    ClaimType.FEASIBLE_REGION: (
        ("independent_hard_constraint_recompute", "Saved actual_* fields are not an independent constraint check.", "Recompute each registered hard constraint from primitive state variables.", "Every registered primitive state satisfies the constraint within tolerance.", "Reject the candidate; do not promote feasibility Claims.", CostLevel.LOW),
        ("boundary_and_interior_feasibility", "A plotted region must reflect hard constraints rather than sampled labels.", "Check boundary, interior, and exterior points independently.", "Every class matches recomputed constraints.", "Regenerate the region from corrected constraints.", CostLevel.LOW),
    ),
    ClaimType.MULTIVARIATE_RELATION: (
        ("slice_and_projection_consistency", "A surface/contour can hide held-fixed assumptions.", "Recompute two slices with declared held-fixed variables.", "Slices match the plotted relation and units.", "Correct the projection or narrow its interpretation.", CostLevel.LOW),
    ),
    ClaimType.RESIDUAL: (
        ("residual_definition_and_alignment", "Misaligned observations can fabricate diagnostic patterns.", "Recompute residuals from registered observations and fitted values by key.", "Keys, signs, and sample counts agree.", "Reject the diagnostic artifact and rebuild it.", CostLevel.LOW),
    ),
    ClaimType.MONTE_CARLO: (
        ("convergence_and_interval", "Simulation output needs a sampling unit and uncertainty statement.", "Use the fixed seed and inspect a short convergence trace plus registered CI.", "The stopping criterion and interval semantics are satisfied.", "Do not claim convergence; increase evidence only if decision-relevant.", CostLevel.LOW),
    ),
    ClaimType.SENSITIVITY: (
        ("domain_bounded_perturbation", "Sensitivity outside the model domain is meaningless.", "Check all perturbations against definition and feasibility domains.", "All scenarios remain valid and response direction is reproducible.", "Reduce the range or revise the model.", CostLevel.LOW),
    ),
    ClaimType.CROSS_QUESTION: (
        ("inheritance_consistency", "Cross-question reuse must preserve symbols, assumptions, and scope.", "Diff inherited objects/equations and evaluate one shared special case.", "The later model reduces to or consistently extends the earlier model.", "Return to MODEL_CLOSURE and repair inheritance.", CostLevel.LOW),
    ),
}


class ValidationPlanner:
    """Create plans only; it never runs models or upgrades Claim status."""

    def plan(self, claim: ClaimRecord, model: ModelSpec) -> tuple[ValidationPlan, ...]:
        plans = []
        for index, item in enumerate(_PLANS[claim.claim_type], start=1):
            validation_type, why, minimal, expected, failure, cost = item
            plans.append(
                ValidationPlan(
                    claim_id=claim.claim_id,
                    validation_type=validation_type,
                    why_this_validation=f"{why} Model kind: {model.kind.value}.",
                    minimal_test=minimal,
                    expected_signal=expected,
                    failure_meaning=failure,
                    cost_level=cost,
                )
            )
        return tuple(sorted(plans, key=lambda plan: (list(CostLevel).index(plan.cost_level), plan.validation_type)))

    def plan_reliability(
        self, summary: ModelReliabilitySummary
    ) -> tuple[ValidationPlan, ...]:
        """Translate reliability triggers into method-neutral next checks."""

        plans: list[ValidationPlan] = []
        if summary.optimality_claim_status == "UNSUPPORTED":
            plans.append(
                ValidationPlan(
                    claim_id="MODEL_RELIABILITY",
                    validation_type="optimality_evidence_or_claim_downgrade",
                    why_this_validation=(
                        "Strong optimality wording requires domain-wide evidence; "
                        "repeated heuristic agreement is only supporting evidence."
                    ),
                    minimal_test=(
                        "Inspect the available proof/certificate and either close its "
                        "scope or use the recommended scoped Claim."
                    ),
                    expected_signal="A valid global certificate or an explicitly scoped Claim.",
                    failure_meaning=(
                        f"Use {summary.recommended_claim}; do not claim a global optimum."
                    ),
                    cost_level=CostLevel.LOW,
                )
            )
        if summary.sensitivity_status == "REQUIRED":
            plans.append(
                ValidationPlan(
                    claim_id="MODEL_RELIABILITY",
                    validation_type="decision_relevant_sensitivity",
                    why_this_validation=(
                        "A registered parameter can change a load-bearing conclusion."
                    ),
                    minimal_test=(
                        "Choose a problem-appropriate bounded perturbation, scan, "
                        "elasticity, scenario, or global analysis according to structure."
                    ),
                    expected_signal="The conclusion and its break conditions are stable or revised.",
                    failure_meaning="Narrow the Claim and report the parameter-dependent conclusion.",
                    cost_level=CostLevel.LOW,
                )
            )
        if summary.convergence_status == "REQUIRED":
            plans.append(
                ValidationPlan(
                    claim_id="MODEL_RELIABILITY",
                    validation_type="stochastic_convergence",
                    why_this_validation=(
                        "A load-bearing result depends on stochastic or sampling-based computation."
                    ),
                    minimal_test=(
                        "Inspect point estimate, standard error, interval and interval-width "
                        "stability with N; add ranking, feasibility, or solution stability "
                        "when those outputs carry the conclusion."
                    ),
                    expected_signal=(
                        "The problem-specific precision criterion is met without a fixed "
                        "universal sample count."
                    ),
                    failure_meaning=(
                        "Do not claim convergence or threshold certification; increase "
                        "independent evidence only when decision-relevant."
                    ),
                    cost_level=CostLevel.LOW,
                )
            )
        if summary.method_comparison_status == "CONSIDER":
            plans.append(
                ValidationPlan(
                    claim_id="MODEL_RELIABILITY",
                    validation_type="low_cost_method_comparison",
                    why_this_validation=(
                        "One method carries the conclusion and a low-cost explanatory "
                        "alternative is available. This is advisory, not a Gate."
                    ),
                    minimal_test=(
                        "Compare only the registered baseline or analytic/simpler alternative "
                        "that can reveal method dependence."
                    ),
                    expected_signal="Agreement or an explained, decision-relevant discrepancy.",
                    failure_meaning=(
                        "Report dependence on the modeling choice; do not add unrelated algorithms."
                    ),
                    cost_level=CostLevel.LOW,
                )
            )
        return tuple(plans)
