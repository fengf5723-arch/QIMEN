"""Research Orchestrator V1: choose exactly one next specialist action."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .rival import (
    CandidateExperiment,
    DiscriminationProposal,
    DiscriminationSettings,
    ObservedEvidence,
    RivalDecision,
    RivalHypothesis,
    next_rival_route,
)
from .state_machine import ResearchStateMachine
from .types import (
    ClaimStatus,
    ModelReliabilitySummary,
    ResearchState,
    RoutingDecision,
    StateSnapshot,
)


@dataclass(frozen=True, slots=True)
class ResearchContext:
    snapshot: StateSnapshot
    claim_statuses: tuple[ClaimStatus, ...] = ()
    model_status: str = "UNKNOWN"
    user_insight_required: bool = False
    user_insight_resolved: bool = False
    validation_plan_ready: bool = False
    experiment_needed: bool = False
    reliability_summary: ModelReliabilitySummary | None = None
    validation_failure_source: str | None = None
    figure_runtime_available: bool = True
    visual_qa_available: bool = True
    rival_hypotheses: tuple[RivalHypothesis, ...] = ()
    candidate_experiments: tuple[CandidateExperiment, ...] = ()
    discrimination_proposal: DiscriminationProposal | None = None
    observed_rival_evidence: ObservedEvidence | None = None
    rival_decision: RivalDecision | None = None
    discrimination_settings: DiscriminationSettings | None = None
    assumption_binding_blockers: tuple[str, ...] = ()
    registered_hard_constraints: tuple[Mapping[str, Any], ...] = ()


_ROUTES: dict[ResearchState, tuple[str | None, str]] = {
    ResearchState.PROBLEM_INGEST: ("qimen-analysis", "register_problem"),
    ResearchState.PROBLEM_ANALYSIS: ("qimen-analysis", "analyze_problem"),
    ResearchState.MATH_ABSTRACTION: ("qimen-insight", "build_mathematical_abstraction"),
    ResearchState.STRUCTURE_DISCOVERY: ("qimen-insight", "probe_structure"),
    ResearchState.USER_INSIGHT_REQUIRED: (None, "wait_for_user_insight"),
    ResearchState.MODEL_FORMALIZATION: ("qimen-modeling", "formalize_model"),
    ResearchState.MODEL_CLOSURE: ("qimen-modeling", "run_model_closure_engine"),
    ResearchState.EXPERIMENT_REQUIRED: ("qimen-experiment", "prepare_experiment"),
    ResearchState.EXPERIMENT_RUNNING: ("qimen-experiment", "run_registered_experiment"),
    ResearchState.VALIDATION_REQUIRED: ("qimen-modeling", "plan_validation"),
    ResearchState.FIGURE_PLANNING: ("qimen-figure", "plan_registered_evidence_figure"),
    ResearchState.PAPER_DRAFT: ("qimen-argument", "prepare_traceable_paper"),
    ResearchState.PAPER_REVIEW: ("qimen-review", "review_paper"),
    ResearchState.VISUAL_QA: ("qimen-delivery", "run_visual_qa_adapter"),
    ResearchState.DELIVERY_READY: ("qimen-delivery", "stage_frozen_delivery"),
    ResearchState.BLOCKED: (None, "report_blocker"),
    ResearchState.COMPLETE: (None, "report_completion"),
}


class ResearchOrchestrator:
    """Route from evidence state; it never invokes every Skill at once."""

    def __init__(self) -> None:
        self.state_machine = ResearchStateMachine()

    def route(self, context: ResearchContext) -> RoutingDecision:
        state = context.snapshot.state
        missing = self.state_machine.missing(context.snapshot)

        if context.user_insight_required and not context.user_insight_resolved:
            return RoutingDecision(
                state=ResearchState.USER_INSIGHT_REQUIRED,
                skill=None,
                action="wait_for_user_insight",
                reason="A high-value reasoning fork must preserve the user's original insight.",
                stop=True,
                missing_artifacts=("RAW_USER_INSIGHT",),
            )

        if state is ResearchState.USER_INSIGHT_REQUIRED and context.user_insight_resolved:
            return RoutingDecision(
                state=state,
                skill="qimen-modeling",
                action="formalize_resolved_user_insight",
                reason="The protected insight fork was resolved by an allowed provenance; formalization may resume.",
                stop=False,
                missing_artifacts=missing,
            )

        if context.assumption_binding_blockers:
            return RoutingDecision(
                state=state,
                skill="qimen-modeling",
                action="repair_model_formalization",
                reason=(
                    "Load-bearing assumptions are missing from the mathematics; "
                    "MODEL_VALIDATED is blocked even if a solver reported success. "
                    + "; ".join(context.assumption_binding_blockers)
                ),
                stop=False,
                rollback_state=ResearchState.MODEL_FORMALIZATION,
            )

        rival_route = next_rival_route(
            hypotheses=context.rival_hypotheses,
            proposal=context.discrimination_proposal,
            observed=context.observed_rival_evidence,
            decision=context.rival_decision,
            validation_plan_ready=context.validation_plan_ready,
            experiment_needed=context.experiment_needed,
        )
        if rival_route is not None:
            return RoutingDecision(
                state=state,
                skill=rival_route.skill,
                action=rival_route.action,
                reason=rival_route.reason,
                stop=rival_route.stop,
                rollback_state=rival_route.rollback_state,
                missing_artifacts=missing,
            )

        if state is ResearchState.VALIDATION_REQUIRED and context.validation_failure_source:
            source = context.validation_failure_source.upper()
            if source == "MODEL":
                return RoutingDecision(
                    state=state,
                    skill="qimen-modeling",
                    action="repair_failed_model_validation",
                    reason="Validation isolated the failure to model formalization or closure.",
                    stop=False,
                    rollback_state=ResearchState.MODEL_FORMALIZATION,
                )
            if source == "EXPERIMENT":
                return RoutingDecision(
                    state=state,
                    skill="qimen-experiment",
                    action="repair_failed_experiment",
                    reason="Validation isolated the failure to the registered experiment or test fixture.",
                    stop=False,
                    rollback_state=ResearchState.EXPERIMENT_REQUIRED,
                )
            raise ValueError(f"Unknown validation failure source: {context.validation_failure_source}")

        if context.model_status in {
            "INCOMPLETE",
            "CLOSURE_FAILED",
            "DEGENERACY_INCONSISTENT",
            "ASSUMPTION_UNBOUND",
        } and state not in {
            ResearchState.PROBLEM_INGEST,
            ResearchState.PROBLEM_ANALYSIS,
            ResearchState.MATH_ABSTRACTION,
            ResearchState.STRUCTURE_DISCOVERY,
            ResearchState.MODEL_FORMALIZATION,
            ResearchState.MODEL_CLOSURE,
        }:
            return RoutingDecision(
                state=state,
                skill="qimen-modeling",
                action="repair_model_formalization",
                reason=f"Model status {context.model_status} invalidates downstream work.",
                stop=False,
                rollback_state=ResearchState.MODEL_FORMALIZATION,
            )

        failed_claims = {ClaimStatus.UNSUPPORTED, ClaimStatus.REJECTED}.intersection(context.claim_statuses)
        if failed_claims and state in {
            ResearchState.FIGURE_PLANNING,
            ResearchState.PAPER_DRAFT,
            ResearchState.PAPER_REVIEW,
            ResearchState.VISUAL_QA,
            ResearchState.DELIVERY_READY,
        }:
            return RoutingDecision(
                state=state,
                skill="qimen-modeling",
                action="repair_or_reject_claim",
                reason="Unsupported or rejected Claims cannot enter figures or paper delivery.",
                stop=False,
                rollback_state=ResearchState.VALIDATION_REQUIRED,
            )

        if (
            state is ResearchState.VALIDATION_REQUIRED
            and not context.validation_plan_ready
            and context.reliability_summary is not None
            and context.reliability_summary.routing_priorities
        ):
            priorities = context.reliability_summary.routing_priorities
            return RoutingDecision(
                state=state,
                skill="qimen-modeling",
                action="plan_validation",
                reason=(
                    "Reliability triggers require a method-neutral validation plan. "
                    "Priority order: " + ", ".join(priorities) + "."
                ),
                stop=False,
                missing_artifacts=missing,
            )

        if state is ResearchState.VALIDATION_REQUIRED and context.validation_plan_ready:
            skill = "qimen-experiment" if context.experiment_needed else "qimen-modeling"
            action = "execute_minimal_validation" if context.experiment_needed else "record_analytical_validation"
            return RoutingDecision(
                state=state,
                skill=skill,
                action=action,
                reason="A Claim-specific ValidationPlan is ready; execute only its minimal evidence action.",
                stop=False,
                missing_artifacts=missing,
            )

        if state is ResearchState.FIGURE_PLANNING and not context.figure_runtime_available:
            return RoutingDecision(
                state=state,
                skill="qimen-figure",
                action="record_figure_runtime_blocker",
                reason="Figure runtime readiness is false; no figure may be reported as generated.",
                stop=True,
                missing_artifacts=("RUNTIME_BLOCKER",),
            )

        if state is ResearchState.VISUAL_QA and not context.visual_qa_available:
            return RoutingDecision(
                state=state,
                skill="qimen-delivery",
                action="record_visual_qa_dependency_blocker",
                reason="Visual QA tooling is unavailable; delivery cannot be certified.",
                stop=True,
                missing_artifacts=("VISUAL_QA_REPORT",),
            )

        skill, action = _ROUTES[state]
        return RoutingDecision(
            state=state,
            skill=skill,
            action=action,
            reason=(
                "Current state and missing evidence select one bounded specialist action."
                if skill is not None
                else "The state requires no automatic specialist action."
            ),
            stop=state in {ResearchState.USER_INSIGHT_REQUIRED, ResearchState.BLOCKED, ResearchState.COMPLETE},
            missing_artifacts=missing,
        )

    def should_enter_research_loop(self, context: ResearchContext | Mapping[str, Any]) -> bool:
        """Return whether the research overlay should be consulted.

        This is a router-facing predicate only. It does not mutate project
        state, construct rivals, or start an experiment.
        """

        return should_enter_research_loop(context)


_RESEARCH_MODEL_STATUSES = frozenset(
    {
        "INCOMPLETE",
        "CLOSURE_FAILED",
        "DEGENERACY_INCONSISTENT",
        "ASSUMPTION_UNBOUND",
    }
)
_FAILED_CLAIM_STATUSES = frozenset({ClaimStatus.UNSUPPORTED, ClaimStatus.REJECTED})
_FIGURE_PAPER_STATES = frozenset(
    {
        ResearchState.FIGURE_PLANNING,
        ResearchState.PAPER_DRAFT,
        ResearchState.PAPER_REVIEW,
        ResearchState.VISUAL_QA,
        ResearchState.DELIVERY_READY,
    }
)


def _as_status_token(value: object) -> str:
    token = getattr(value, "value", value)
    return str(token or "").strip().upper()


def _truthy(value: object) -> bool:
    return bool(value) and value not in {0, "0", "false", "False", "FALSE"}


def should_enter_research_loop(
    context: ResearchContext | Mapping[str, Any] | None = None,
    **signals: Any,
) -> bool:
    """Deterministic overlay entry. Routine specialist work stays routine."""

    payload: dict[str, Any] = dict(signals)
    snapshot: StateSnapshot | None = None
    if isinstance(context, ResearchContext):
        snapshot = context.snapshot
        payload.setdefault("user_insight_required", context.user_insight_required)
        payload.setdefault("user_insight_resolved", context.user_insight_resolved)
        payload.setdefault("model_status", context.model_status)
        payload.setdefault("assumption_binding_blockers", context.assumption_binding_blockers)
        payload.setdefault("claim_statuses", context.claim_statuses)
        payload.setdefault("rival_hypotheses", context.rival_hypotheses)
        payload.setdefault("candidate_experiments", context.candidate_experiments)
        payload.setdefault("discrimination_proposal", context.discrimination_proposal)
        payload.setdefault("rival_decision", context.rival_decision)
        payload.setdefault("reliability_summary", context.reliability_summary)
    elif isinstance(context, Mapping):
        payload = {**dict(context), **payload}

    if _truthy(payload.get("routine_task")) and not any(
        _truthy(payload.get(key))
        for key in (
            "user_mathematical_idea",
            "user_supplied_mathematical_idea",
            "user_insight_required",
            "high_value_structure",
            "rival_pair_present",
            "conflicting_evidence",
            "anomalous_evidence",
            "pre_innovation_promotion",
            "model_upgrade_or_downgrade",
            "discriminating_experiment",
            "unresolved_model_class",
        )
    ):
        rivals = payload.get("rival_hypotheses") or ()
        blockers = payload.get("assumption_binding_blockers") or ()
        model_status = str(payload.get("model_status") or "UNKNOWN")
        if (
            len(tuple(rivals)) < 2
            and not tuple(blockers)
            and model_status not in _RESEARCH_MODEL_STATUSES
        ):
            return False

    if _truthy(
        payload.get("user_mathematical_idea")
        or payload.get("user_supplied_mathematical_idea")
        or payload.get("user_insight_required")
        or payload.get("high_value_structure")
        or payload.get("pre_innovation_promotion")
        or payload.get("conflicting_evidence")
        or payload.get("anomalous_evidence")
        or payload.get("model_upgrade_or_downgrade")
        or payload.get("discriminating_experiment")
        or payload.get("unresolved_model_class")
        or payload.get("rival_pair_present")
    ):
        return True

    if snapshot is not None and snapshot.state is ResearchState.USER_INSIGHT_REQUIRED:
        return True
    if snapshot is not None and snapshot.stop_user_reasoning_path:
        return True

    rivals = payload.get("rival_hypotheses") or ()
    if len(tuple(rivals)) >= 2:
        return True
    if payload.get("discrimination_proposal") is not None or payload.get("rival_decision") is not None:
        return True
    if tuple(payload.get("assumption_binding_blockers") or ()):
        return True
    if str(payload.get("model_status") or "UNKNOWN") in _RESEARCH_MODEL_STATUSES:
        return True

    claim_statuses = tuple(payload.get("claim_statuses") or ())
    failed = {
        status
        for status in claim_statuses
        if status in _FAILED_CLAIM_STATUSES or _as_status_token(status) in {"UNSUPPORTED", "REJECTED"}
    }
    overlay_state = snapshot.state if snapshot is not None else payload.get("overlay_state")
    if failed and (
        overlay_state in _FIGURE_PAPER_STATES
        or _as_status_token(overlay_state) in {item.value for item in _FIGURE_PAPER_STATES}
    ):
        return True
    return False
