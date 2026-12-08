"""Lightweight, rollback-aware Research Agent state machine."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .types import ResearchState, StateSnapshot


@dataclass(frozen=True, slots=True)
class StatePolicy:
    required_inputs: frozenset[str]
    allowed_actions: tuple[str, ...]
    completion_flags: frozenset[str]
    next_states: tuple[ResearchState, ...]
    rollback_states: tuple[ResearchState, ...]


POLICIES: dict[ResearchState, StatePolicy] = {
    ResearchState.PROBLEM_INGEST: StatePolicy(
        frozenset({"problem_materials"}), ("register_problem", "check_privacy"),
        frozenset({"problem_registered"}), (ResearchState.PROBLEM_ANALYSIS,), (),
    ),
    ResearchState.PROBLEM_ANALYSIS: StatePolicy(
        frozenset({"problem_materials"}), ("map_questions", "register_source_facts", "define_baseline"),
        frozenset({"problem_parsed"}), (ResearchState.MATH_ABSTRACTION,), (ResearchState.PROBLEM_INGEST,),
    ),
    ResearchState.MATH_ABSTRACTION: StatePolicy(
        frozenset({"problem_map"}), ("map_objects", "map_variables", "record_ambiguities"),
        frozenset({"abstraction_complete"}), (ResearchState.STRUCTURE_DISCOVERY,), (ResearchState.PROBLEM_ANALYSIS,),
    ),
    ResearchState.STRUCTURE_DISCOVERY: StatePolicy(
        frozenset({"mathematical_abstraction"}), ("probe_structure", "search_counterexample", "expose_thinking_opportunity"),
        frozenset({"structure_probe_recorded"}),
        (ResearchState.USER_INSIGHT_REQUIRED, ResearchState.MODEL_FORMALIZATION),
        (ResearchState.MATH_ABSTRACTION,),
    ),
    ResearchState.USER_INSIGHT_REQUIRED: StatePolicy(
        frozenset({"thinking_opportunity"}), ("wait_for_user", "capture_raw_user_insight"),
        frozenset({"user_insight_resolved"}), (ResearchState.MODEL_FORMALIZATION,),
        (ResearchState.STRUCTURE_DISCOVERY,),
    ),
    ResearchState.MODEL_FORMALIZATION: StatePolicy(
        frozenset({"mathematical_abstraction"}), ("write_model_spec", "separate_equations_and_domains"),
        frozenset({"model_formalized"}), (ResearchState.MODEL_CLOSURE,),
        (ResearchState.MATH_ABSTRACTION, ResearchState.STRUCTURE_DISCOVERY),
    ),
    ResearchState.MODEL_CLOSURE: StatePolicy(
        frozenset({"model_spec", "claim_records"}), ("check_domain", "plan_proof", "check_degeneracy", "record_inheritance"),
        frozenset({"model_closed"}), (ResearchState.EXPERIMENT_REQUIRED, ResearchState.VALIDATION_REQUIRED),
        (ResearchState.MODEL_FORMALIZATION,),
    ),
    ResearchState.EXPERIMENT_REQUIRED: StatePolicy(
        frozenset({"model_spec", "validation_plan"}), ("register_pending_experiment", "select_runner"),
        frozenset({"experiment_registered"}), (ResearchState.EXPERIMENT_RUNNING,),
        (ResearchState.MODEL_CLOSURE,),
    ),
    ResearchState.EXPERIMENT_RUNNING: StatePolicy(
        frozenset({"experiment_record"}), ("run_experiment", "freeze_warnings", "register_results"),
        frozenset({"experiment_terminal"}), (ResearchState.VALIDATION_REQUIRED,),
        (ResearchState.EXPERIMENT_REQUIRED, ResearchState.MODEL_FORMALIZATION),
    ),
    ResearchState.VALIDATION_REQUIRED: StatePolicy(
        frozenset({"claim_records", "validation_plan"}), ("run_minimal_validation", "record_validation"),
        frozenset({"claims_validated"}), (ResearchState.FIGURE_PLANNING,),
        (ResearchState.MODEL_FORMALIZATION, ResearchState.EXPERIMENT_REQUIRED),
    ),
    ResearchState.FIGURE_PLANNING: StatePolicy(
        frozenset({"validated_claims", "registered_results"}), ("plan_figure", "validate_source_hash", "render_registered_evidence"),
        frozenset({"figure_registry_ready"}), (ResearchState.PAPER_DRAFT,),
        (ResearchState.VALIDATION_REQUIRED,),
    ),
    ResearchState.PAPER_DRAFT: StatePolicy(
        frozenset({"model_summary", "claim_ledger", "result_registry", "validation_summary"}),
        ("prepare_paper_handoff", "compose_traceable_draft"),
        frozenset({"paper_draft_traceable"}), (ResearchState.PAPER_REVIEW,),
        (ResearchState.FIGURE_PLANNING, ResearchState.VALIDATION_REQUIRED),
    ),
    ResearchState.PAPER_REVIEW: StatePolicy(
        frozenset({"paper_draft", "claim_ledger"}), ("review_claims", "review_numbers", "review_boundaries"),
        frozenset({"paper_review_passed"}), (ResearchState.VISUAL_QA,),
        (ResearchState.PAPER_DRAFT, ResearchState.VALIDATION_REQUIRED),
    ),
    ResearchState.VISUAL_QA: StatePolicy(
        frozenset({"paper_pdf"}), ("inspect_pages", "write_visual_qa_report"),
        frozenset({"visual_qa_passed"}), (ResearchState.DELIVERY_READY,),
        (ResearchState.PAPER_DRAFT, ResearchState.FIGURE_PLANNING),
    ),
    ResearchState.DELIVERY_READY: StatePolicy(
        frozenset({"paper_artifacts", "final_handoff"}), ("verify_delivery", "freeze_delivery"),
        frozenset({"delivery_verified"}), (ResearchState.COMPLETE,),
        (ResearchState.PAPER_DRAFT, ResearchState.VISUAL_QA),
    ),
    ResearchState.BLOCKED: StatePolicy(
        frozenset(), ("record_blocker", "wait_for_external_change"), frozenset(), (),
        (ResearchState.PROBLEM_ANALYSIS, ResearchState.MODEL_FORMALIZATION, ResearchState.EXPERIMENT_REQUIRED),
    ),
    ResearchState.COMPLETE: StatePolicy(
        frozenset({"final_handoff"}), ("report_completion",), frozenset({"complete"}), (),
        (ResearchState.PAPER_DRAFT, ResearchState.VISUAL_QA),
    ),
}


class ResearchStateMachine:
    """Enforce local progress and explicit rollback without replacing project state."""

    @staticmethod
    def policy(state: ResearchState) -> StatePolicy:
        return POLICIES[state]

    @staticmethod
    def missing(snapshot: StateSnapshot) -> tuple[str, ...]:
        policy = POLICIES[snapshot.state]
        missing_inputs = policy.required_inputs - snapshot.available_artifacts
        missing_flags = policy.completion_flags - snapshot.completion_flags
        return tuple(sorted((*missing_inputs, *missing_flags)))

    def transition(
        self,
        snapshot: StateSnapshot,
        target: ResearchState,
        *,
        reason: str,
    ) -> StateSnapshot:
        policy = POLICIES[snapshot.state]
        rollback = target in policy.rollback_states
        if target not in policy.next_states and not rollback:
            raise ValueError(f"Illegal Research Agent transition {snapshot.state.value} -> {target.value}")
        if not rollback:
            missing = self.missing(snapshot)
            if missing:
                raise ValueError("Cannot leave state with missing evidence: " + ", ".join(missing))
        if snapshot.state is ResearchState.USER_INSIGHT_REQUIRED and not rollback:
            if snapshot.insight_origin not in {"USER_ORIGINATED", "USER_FINAL_JUDGMENT", "TEST_FIXTURE"}:
                raise ValueError("Human Insight cannot be resolved by an Agent-originated fixture")
        event = {
            "from_state": snapshot.state.value,
            "to_state": target.value,
            "reason": reason,
        }
        return StateSnapshot(
            state=target,
            available_artifacts=snapshot.available_artifacts,
            completion_flags=snapshot.completion_flags,
            history=(*snapshot.history, event),
            stop_user_reasoning_path=target is ResearchState.USER_INSIGHT_REQUIRED,
            insight_origin=snapshot.insight_origin,
        )

    @staticmethod
    def with_evidence(
        snapshot: StateSnapshot,
        *,
        artifacts: tuple[str, ...] = (),
        flags: tuple[str, ...] = (),
        insight_origin: str | None = None,
    ) -> StateSnapshot:
        return replace(
            snapshot,
            available_artifacts=snapshot.available_artifacts.union(artifacts),
            completion_flags=snapshot.completion_flags.union(flags),
            insight_origin=insight_origin if insight_origin is not None else snapshot.insight_origin,
        )
