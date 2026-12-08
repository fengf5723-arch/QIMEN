"""Whitelist-only execution for ResearchOrchestrator decisions."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable, Mapping

from .experiment_bridge import (
    RegisteredExperimentRequest,
    execute_registered_experiment,
)
from .insight_bridge import (
    ExperimentProposal,
    InsightHandoff,
    ModelingProposal,
    build_modeling_proposal,
)
from .model_closure import MechanismDescription, ModelClosureEngine
from .rival import (
    CandidateExperiment,
    DiscriminationProposal,
    DiscriminationSettings,
    ObservedEvidence,
    RivalDecision,
    RivalDecisionKind,
    RivalHypothesis,
    decide_from_evidence,
    select_discriminating_experiment,
)
from .state_machine import ResearchStateMachine
from .types import (
    ClaimRecord,
    JsonRecord,
    ModelRevisionRequest,
    ModelSpec,
    ReliabilitySignals,
    ResearchState,
    RoutingDecision,
    StateSnapshot,
)
from .validation import ValidationPlanner, assess_model_reliability


class DispatchStatus(str, Enum):
    SUCCESS = "SUCCESS"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NEEDS_HUMAN = "NEEDS_HUMAN"
    NO_OP = "NO_OP"
    UNSUPPORTED = "UNSUPPORTED"


class ExecutionMode(str, Enum):
    ADVISE_ONLY = "ADVISE_ONLY"
    EXECUTE_ALLOWED = "EXECUTE_ALLOWED"
    HUMAN_CONFIRMATION_REQUIRED = "HUMAN_CONFIRMATION_REQUIRED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True, slots=True)
class HandlerResult(JsonRecord):
    status: DispatchStatus
    artifacts: tuple[str, ...] = ()
    completion_flags: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    next_state: ResearchState | None = None
    insight_origin: str | None = None


@dataclass(frozen=True, slots=True)
class DispatchResult(JsonRecord):
    action_id: str
    handler: str | None
    status: DispatchStatus
    execution_mode: ExecutionMode
    artifacts: tuple[str, ...]
    warnings: tuple[str, ...]
    evidence: Mapping[str, Any]
    previous_state: ResearchState
    next_state: ResearchState
    snapshot: StateSnapshot


Handler = Callable[[Mapping[str, Any]], HandlerResult]


@dataclass(frozen=True, slots=True)
class RegisteredAction:
    skill: str
    action: str
    handler: Handler
    mode: ExecutionMode


class ActionRegistry:
    """Exact-key registry; no dynamic imports, reflection, shell, or eval."""

    def __init__(self) -> None:
        self._actions: dict[tuple[str, str], RegisteredAction] = {}

    def register(self, action: RegisteredAction) -> None:
        key = (action.skill, action.action)
        if key in self._actions:
            raise ValueError(f"Duplicate registered action: {key}")
        self._actions[key] = action

    def get(self, skill: str, action: str) -> RegisteredAction | None:
        return self._actions.get((skill, action))

    def keys(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self._actions))


def _formalize_resolved_user_insight(payload: Mapping[str, Any]) -> HandlerResult:
    handoff = payload.get("insight_handoff")
    if not isinstance(handoff, InsightHandoff):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("accepted InsightHandoff is required",),
        )
    proposal = build_modeling_proposal(handoff)
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("insight_handoff", "modeling_proposal"),
        completion_flags=("user_insight_resolved",),
        evidence={
            "insight_handoff": handoff.to_dict(),
            "modeling_proposal": proposal.to_dict(),
        },
        next_state=ResearchState.MODEL_FORMALIZATION,
        insight_origin="USER_FINAL_JUDGMENT",
    )


def _execute_minimal_validation(payload: Mapping[str, Any]) -> HandlerResult:
    proposal = payload.get("experiment_proposal")
    modeling = payload.get("modeling_proposal")
    request = payload.get("experiment_request")
    if not isinstance(proposal, ExperimentProposal):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("ExperimentProposal is required",),
        )
    if not isinstance(modeling, ModelingProposal):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("ModelingProposal acceptance is required",),
        )
    if not isinstance(request, RegisteredExperimentRequest):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("RegisteredExperimentRequest is required",),
        )
    try:
        executed = execute_registered_experiment(
            proposal=proposal,
            modeling_proposal=modeling,
            request=request,
        )
    except Exception as exc:
        experiment_id = getattr(exc, "experiment_id", None)
        return HandlerResult(
            status=DispatchStatus.FAILED,
            evidence={
                "experiment_id": str(experiment_id) if experiment_id else None,
                "failure_registered_by_domain_pipeline": experiment_id is not None,
            },
            warnings=(f"{type(exc).__name__}: {exc}",),
        )
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=(
            "registered_results",
            "validated_claims",
            "result_record",
            "validation_record",
        ),
        completion_flags=("claims_validated",),
        evidence={
            "registered_experiment": executed.to_dict(),
            "result_record": executed.result.to_dict(),
            "validation_record": executed.validation.to_dict(),
        },
        next_state=ResearchState.FIGURE_PLANNING,
    )


def _as_rival_tuple(value: object) -> tuple[RivalHypothesis, ...] | None:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    if not all(isinstance(item, RivalHypothesis) for item in value):
        return None
    return tuple(value)


def _as_candidate_tuple(value: object) -> tuple[CandidateExperiment, ...] | None:
    if not isinstance(value, (tuple, list)):
        return None
    if not all(isinstance(item, CandidateExperiment) for item in value):
        return None
    return tuple(value)


def _as_claim_tuple(value: object) -> tuple[ClaimRecord, ...] | None:
    if not isinstance(value, (tuple, list)) or not value:
        return None
    if not all(isinstance(item, ClaimRecord) for item in value):
        return None
    return tuple(value)


def _as_hard_constraint_tuple(value: object) -> tuple[Mapping[str, Any], ...] | None:
    if value is None:
        return ()
    if not isinstance(value, (tuple, list)):
        return None
    if not all(isinstance(item, Mapping) for item in value):
        return None
    return tuple(value)


_FORMALIZATION_COMPONENTS = frozenset(
    {
        "state_variables",
        "parameters",
        "decision_variables",
        "domain_constraints",
        "physical_constraints",
        "definition_domain",
        "feasible_region",
        "boundary_cases",
        "critical_cases",
        "analytical_hints",
        "source_paths",
    }
)


def _as_formalization_components(
    value: object,
) -> dict[str, tuple[str, ...]] | None:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        return None
    components: dict[str, tuple[str, ...]] = {}
    for key, item in value.items():
        if key not in _FORMALIZATION_COMPONENTS:
            return None
        if not isinstance(item, (tuple, list)) or not all(isinstance(text, str) for text in item):
            return None
        components[key] = tuple(item)
    return components


def _select_discriminating_experiment(payload: Mapping[str, Any]) -> HandlerResult:
    hypotheses = _as_rival_tuple(payload.get("rival_hypotheses"))
    candidates = _as_candidate_tuple(payload.get("candidate_experiments"))
    if hypotheses is None:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("exactly two RivalHypothesis objects are required",),
        )
    if candidates is None:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("CandidateExperiment objects are required",),
        )
    hard_constraints = _as_hard_constraint_tuple(
        payload.get("registered_hard_constraints", payload.get("hard_constraints", ()))
    )
    if hard_constraints is None:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("registered_hard_constraints must contain mappings when supplied",),
        )
    settings = payload.get("settings")
    if settings is not None and not isinstance(settings, DiscriminationSettings):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("settings must be DiscriminationSettings when supplied",),
        )
    proposal = select_discriminating_experiment(
        hypotheses,
        candidates,
        settings,
        hard_constraints=hard_constraints,
    )
    decision = None
    flags: tuple[str, ...] = ("discrimination_proposal_ready",)
    if proposal.unresolved or proposal.constraint_conflicts:
        decision = decide_from_evidence(hypotheses, proposal, None, settings)
        flags = flags + ("rival_decision_recorded",)
    evidence: dict[str, Any] = {"discrimination_proposal": proposal}
    if decision is not None:
        evidence["rival_decision"] = decision
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("discrimination_proposal",) + (("rival_decision",) if decision else ()),
        completion_flags=flags,
        evidence=evidence,
    )


def _execute_rival_discrimination(payload: Mapping[str, Any]) -> HandlerResult:
    hypotheses = _as_rival_tuple(payload.get("rival_hypotheses"))
    proposal = payload.get("discrimination_proposal")
    observed = payload.get("observed_rival_evidence")
    if hypotheses is None:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("exactly two RivalHypothesis objects are required",),
        )
    if not isinstance(proposal, DiscriminationProposal):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("DiscriminationProposal is required",),
        )
    settings = payload.get("settings")
    if settings is not None and not isinstance(settings, DiscriminationSettings):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("settings must be DiscriminationSettings when supplied",),
        )
    if proposal.unresolved or proposal.constraint_conflicts:
        observed_arg = None
    elif not isinstance(observed, ObservedEvidence):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("ObservedEvidence is required",),
        )
    else:
        observed_arg = observed
    try:
        decision = decide_from_evidence(hypotheses, proposal, observed_arg, settings)
    except ValueError as exc:
        return HandlerResult(
            status=DispatchStatus.FAILED,
            warnings=(str(exc),),
        )
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("rival_decision",) + (("rival_evidence",) if observed_arg is not None else ()),
        completion_flags=("rival_decision_recorded",),
        evidence={
            "discrimination_proposal": proposal,
            "observed_rival_evidence": observed_arg,
            "rival_decision": decision,
        },
    )


def _plan_validation(payload: Mapping[str, Any]) -> HandlerResult:
    model = payload.get("model_spec")
    claims = _as_claim_tuple(payload.get("claim_records"))
    if not isinstance(model, ModelSpec) or claims is None:
        return HandlerResult(
            status=DispatchStatus.NEEDS_HUMAN,
            warnings=(
                "ModelSpec and one or more ClaimRecord objects are required to create validation plans.",
            ),
        )
    planner = ValidationPlanner()
    claim_plans = tuple(
        plan for claim in claims for plan in planner.plan(claim, model)
    )
    reliability_signals = payload.get("reliability_signals")
    if reliability_signals is not None and not isinstance(
        reliability_signals, ReliabilitySignals
    ):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("reliability_signals must be a ReliabilitySignals object",),
        )
    reliability_summary = (
        assess_model_reliability(
            replace(
                reliability_signals,
                model_parameters=(
                    reliability_signals.model_parameters or model.parameters
                ),
                proposed_claim_texts=(
                    reliability_signals.proposed_claim_texts
                    or tuple(claim.text for claim in claims)
                ),
            )
        )
        if reliability_signals is not None
        else None
    )
    reliability_plans = (
        planner.plan_reliability(reliability_summary)
        if reliability_summary is not None
        else ()
    )
    plans = claim_plans + reliability_plans
    artifacts = (
        ("validation_plan", "model_reliability_summary")
        if reliability_summary is not None
        else ("validation_plan",)
    )
    evidence: dict[str, Any] = {
        "model_spec": model,
        "claim_records": claims,
        "validation_plans": plans,
    }
    if reliability_summary is not None:
        evidence.update(reliability_summary.to_dict())
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=artifacts,
        completion_flags=("validation_plan_ready",),
        evidence=evidence,
        warnings=(
            "Validation plans were created only; no claim was upgraded or validated.",
        ),
    )


def _formalize_model(payload: Mapping[str, Any]) -> HandlerResult:
    mechanism = payload.get("mechanism")
    if not isinstance(mechanism, MechanismDescription):
        return HandlerResult(
            status=DispatchStatus.NEEDS_HUMAN,
            warnings=(
                "An author-supplied MechanismDescription is required before a candidate model can be formalized.",
            ),
        )
    components = _as_formalization_components(payload.get("formalization_components"))
    if components is None:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("formalization_components must use known fields with string sequences",),
        )
    candidate = ModelClosureEngine.formalize_mechanism(mechanism, **components)
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("model_spec_candidate",),
        completion_flags=("model_formalization_candidate_ready",),
        evidence={"mechanism": mechanism, "model_spec_candidate": candidate},
        warnings=(
            "Candidate model only; closure, validation, and canonical publication remain required.",
        ),
        next_state=ResearchState.MODEL_FORMALIZATION,
    )


def _run_model_closure_engine(payload: Mapping[str, Any]) -> HandlerResult:
    model = payload.get("model_spec")
    claims = _as_claim_tuple(payload.get("claim_records") or payload.get("claims"))
    if not isinstance(model, ModelSpec) or claims is None:
        return HandlerResult(
            status=DispatchStatus.NEEDS_HUMAN,
            warnings=(
                "ModelSpec and one or more ClaimRecord objects are required to run Model Closure.",
            ),
        )
    requirement_records = payload.get("requirement_records", ())
    if requirement_records is None:
        requirement_records = ()
    if not isinstance(requirement_records, (tuple, list)) or not all(
        isinstance(item, Mapping) for item in requirement_records
    ):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("requirement_records must contain mappings when supplied",),
        )
    degeneracy = payload.get("degeneracy_checks", ())
    if degeneracy is None:
        degeneracy = ()
    inheritance = payload.get("inheritance")
    report = ModelClosureEngine().close(
        model,
        claims,
        degeneracy_checks=degeneracy,
        inheritance=inheritance,
        requirement_records=requirement_records,
    )
    warnings = (
        tuple(report.blockers)
        + (
            "Closure is overlay evidence; canonical model requires promote_model_candidate.",
        )
    )
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("closure_report", "model_spec", "claim_records"),
        completion_flags=("model_closed",) if report.complete else (),
        evidence={
            "model_spec": model,
            "claim_records": claims,
            "closure_report": report,
            "authoritative_model_written": False,
        },
        warnings=warnings,
    )


def _run_registered_experiment(payload: Mapping[str, Any]) -> HandlerResult:
    handled = _execute_minimal_validation(payload)
    if handled.status is not DispatchStatus.SUCCESS:
        return handled
    return HandlerResult(
        status=handled.status,
        artifacts=handled.artifacts + ("experiment_record",),
        completion_flags=handled.completion_flags + ("experiment_terminal",),
        evidence=handled.evidence,
        warnings=handled.warnings,
        next_state=ResearchState.VALIDATION_REQUIRED,
        insight_origin=handled.insight_origin,
    )


def _advise_skill_action(payload: Mapping[str, Any]) -> HandlerResult:
    _ = payload
    return HandlerResult(
        status=DispatchStatus.NO_OP,
        warnings=(
            "This action is owned by a specialist Skill or CLI; the dispatcher only advises.",
        ),
    )


_ADVISE_ONLY_ACTIONS: tuple[tuple[str, str], ...] = (
    ("qimen-analysis", "register_problem"),
    ("qimen-analysis", "analyze_problem"),
    ("qimen-insight", "build_mathematical_abstraction"),
    ("qimen-insight", "probe_structure"),
    ("qimen-experiment", "prepare_experiment"),
    ("qimen-modeling", "record_analytical_validation"),
    ("qimen-modeling", "repair_failed_model_validation"),
    ("qimen-experiment", "repair_failed_experiment"),
    ("qimen-figure", "plan_registered_evidence_figure"),
    ("qimen-argument", "prepare_traceable_paper"),
    ("qimen-review", "review_paper"),
    ("qimen-delivery", "run_visual_qa_adapter"),
    ("qimen-delivery", "stage_frozen_delivery"),
    ("qimen-modeling", "repair_or_reject_claim"),
)


def _repair_model_formalization(payload: Mapping[str, Any]) -> HandlerResult:
    decision = payload.get("rival_decision")
    if not isinstance(decision, RivalDecision):
        return HandlerResult(
            status=DispatchStatus.NEEDS_HUMAN,
            warnings=("A RivalDecision is required to create a model revision request.",),
        )
    if decision.kind not in {
        RivalDecisionKind.MODEL_CLASS_REVISION_REQUIRED,
        RivalDecisionKind.REJECT_INSIGHT,
    }:
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("RivalDecision does not require model-class reconsideration.",),
        )
    failed_assumptions = payload.get("failed_assumptions", ())
    if not isinstance(failed_assumptions, (tuple, list)) or not all(
        isinstance(item, str) for item in failed_assumptions
    ):
        return HandlerResult(
            status=DispatchStatus.BLOCKED,
            warnings=("failed_assumptions must be a sequence of strings when supplied",),
        )
    proposal = payload.get("discrimination_proposal")
    constraint_conflicts = (
        proposal.constraint_conflicts if isinstance(proposal, DiscriminationProposal) else ()
    )
    request = ModelRevisionRequest(
        request_id=(
            f"REVISION-{decision.kind.value}-{decision.experiment_id or 'NO_EXPERIMENT'}"
        ),
        decision_kind=decision.kind.value,
        reason=decision.reason,
        experiment_id=decision.experiment_id,
        failed_assumptions=tuple(failed_assumptions),
        constraint_conflicts=constraint_conflicts,
        required_next_action=(
            "Review the failed rival evidence and define revised model mechanics; "
            "do not publish a replacement model automatically."
        ),
    )
    return HandlerResult(
        status=DispatchStatus.SUCCESS,
        artifacts=("model_revision_request",),
        completion_flags=("model_revision_requested",),
        evidence={"rival_decision": decision, "model_revision_request": request},
        warnings=("No replacement model or canonical claim was created.",),
        next_state=ResearchState.MODEL_FORMALIZATION,
    )


def default_action_registry() -> ActionRegistry:
    registry = ActionRegistry()
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="formalize_resolved_user_insight",
            handler=_formalize_resolved_user_insight,
            mode=ExecutionMode.HUMAN_CONFIRMATION_REQUIRED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="plan_validation",
            handler=_plan_validation,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="formalize_model",
            handler=_formalize_model,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="repair_model_formalization",
            handler=_repair_model_formalization,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-experiment",
            action="execute_minimal_validation",
            handler=_execute_minimal_validation,
            mode=ExecutionMode.HUMAN_CONFIRMATION_REQUIRED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="select_discriminating_experiment",
            handler=_select_discriminating_experiment,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-experiment",
            action="execute_rival_discrimination",
            handler=_execute_rival_discrimination,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-modeling",
            action="run_model_closure_engine",
            handler=_run_model_closure_engine,
            mode=ExecutionMode.EXECUTE_ALLOWED,
        )
    )
    registry.register(
        RegisteredAction(
            skill="qimen-experiment",
            action="run_registered_experiment",
            handler=_run_registered_experiment,
            mode=ExecutionMode.HUMAN_CONFIRMATION_REQUIRED,
        )
    )
    for skill, action in _ADVISE_ONLY_ACTIONS:
        registry.register(
            RegisteredAction(
                skill=skill,
                action=action,
                handler=_advise_skill_action,
                mode=ExecutionMode.ADVISE_ONLY,
            )
        )
    return registry


def reachable_execute_allowed_without_handler(
    registry: ActionRegistry | None = None,
) -> tuple[tuple[str, str], ...]:
    """Production EXECUTE_ALLOWED routes must have a real handler."""

    live = registry or default_action_registry()
    execute_allowed = (
        ("qimen-modeling", "formalize_model"),
        ("qimen-modeling", "repair_model_formalization"),
        ("qimen-modeling", "plan_validation"),
        ("qimen-modeling", "select_discriminating_experiment"),
        ("qimen-modeling", "run_model_closure_engine"),
        ("qimen-experiment", "execute_rival_discrimination"),
    )
    missing: list[tuple[str, str]] = []
    for skill, action in execute_allowed:
        registered = live.get(skill, action)
        if (
            registered is None
            or registered.mode is not ExecutionMode.EXECUTE_ALLOWED
            or registered.handler is None
        ):
            missing.append((skill, action))
    return tuple(missing)


class ResearchDispatcher:
    def __init__(self, registry: ActionRegistry | None = None) -> None:
        self.registry = registry or default_action_registry()
        self.state_machine = ResearchStateMachine()

    def dispatch(
        self,
        decision: RoutingDecision,
        snapshot: StateSnapshot,
        *,
        payload: Mapping[str, Any] | None = None,
        human_confirmed: bool = False,
    ) -> DispatchResult:
        action_id = f"{decision.skill or 'none'}:{decision.action}"
        if decision.state is not snapshot.state:
            return self._result(
                action_id, None, DispatchStatus.BLOCKED, ExecutionMode.BLOCKED,
                snapshot,
                warnings=("routing decision state does not match current snapshot",),
            )
        if decision.stop or decision.skill is None:
            status = (
                DispatchStatus.NEEDS_HUMAN
                if decision.action == "wait_for_user_insight"
                else DispatchStatus.NO_OP
            )
            return self._result(
                action_id, None, status, ExecutionMode.ADVISE_ONLY, snapshot,
                warnings=(decision.reason,),
            )
        registered = self.registry.get(decision.skill, decision.action)
        if registered is None:
            return self._result(
                action_id, None, DispatchStatus.UNSUPPORTED,
                ExecutionMode.BLOCKED, snapshot,
                warnings=("action is not in the explicit whitelist",),
            )
        if registered.mode is ExecutionMode.BLOCKED:
            return self._result(
                action_id, registered.handler.__name__, DispatchStatus.BLOCKED,
                registered.mode, snapshot,
            )
        if registered.mode is ExecutionMode.ADVISE_ONLY:
            return self._result(
                action_id, registered.handler.__name__, DispatchStatus.NO_OP,
                registered.mode, snapshot,
            )
        if (
            registered.mode is ExecutionMode.HUMAN_CONFIRMATION_REQUIRED
            and not human_confirmed
        ):
            return self._result(
                action_id, registered.handler.__name__, DispatchStatus.NEEDS_HUMAN,
                registered.mode, snapshot,
                warnings=("explicit human confirmation is required",),
            )
        try:
            handled = registered.handler(payload or {})
            updated = self.state_machine.with_evidence(
                snapshot,
                artifacts=handled.artifacts,
                flags=handled.completion_flags,
                insight_origin=handled.insight_origin,
            )
            if (
                handled.status is DispatchStatus.SUCCESS
                and handled.next_state is not None
                and handled.next_state is not updated.state
            ):
                updated = self.state_machine.transition(
                    updated,
                    handled.next_state,
                    reason=f"registered handler {action_id} succeeded",
                )
            return DispatchResult(
                action_id=action_id,
                handler=registered.handler.__name__,
                status=handled.status,
                execution_mode=registered.mode,
                artifacts=handled.artifacts,
                warnings=handled.warnings,
                evidence=handled.evidence,
                previous_state=snapshot.state,
                next_state=updated.state,
                snapshot=updated,
            )
        except Exception as exc:
            return self._result(
                action_id, registered.handler.__name__, DispatchStatus.FAILED,
                registered.mode, snapshot,
                warnings=(f"{type(exc).__name__}: {exc}",),
            )

    @staticmethod
    def _result(
        action_id: str,
        handler: str | None,
        status: DispatchStatus,
        mode: ExecutionMode,
        snapshot: StateSnapshot,
        *,
        warnings: tuple[str, ...] = (),
    ) -> DispatchResult:
        return DispatchResult(
            action_id=action_id,
            handler=handler,
            status=status,
            execution_mode=mode,
            artifacts=(),
            warnings=warnings,
            evidence={},
            previous_state=snapshot.state,
            next_state=snapshot.state,
            snapshot=snapshot,
        )
