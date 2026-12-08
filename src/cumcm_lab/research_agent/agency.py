"""Closed rival-research step: proposal → evidence → Orchestrator route change.

This is overlay coordination.  It does not create a second results-manifest
or Claim Ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from .dispatcher import DispatchResult, DispatchStatus, ResearchDispatcher
from .orchestrator import ResearchContext, ResearchOrchestrator
from .rival import (
    DiscriminationProposal,
    ObservedEvidence,
    RivalDecision,
)
from .types import JsonRecord, RoutingDecision


@dataclass(frozen=True, slots=True)
class RivalLoopTrace(JsonRecord):
    context: ResearchContext
    routing: RoutingDecision
    dispatch: DispatchResult | None = None
    waiting_for_evidence: bool = False
    steps: tuple[str, ...] = ()


def _live(evidence: Mapping[str, Any], key: str, cls: type) -> Any:
    value = evidence.get(key)
    if isinstance(value, cls):
        return value
    return None


def context_from_dispatch(context: ResearchContext, result: DispatchResult) -> ResearchContext:
    """Copy rival overlay objects from a dispatcher evidence bag onto context."""

    proposal = _live(result.evidence, "discrimination_proposal", DiscriminationProposal)
    observed = _live(result.evidence, "observed_rival_evidence", ObservedEvidence)
    decision = _live(result.evidence, "rival_decision", RivalDecision)
    snapshot = result.snapshot
    return replace(
        context,
        snapshot=snapshot,
        discrimination_proposal=proposal or context.discrimination_proposal,
        observed_rival_evidence=observed or context.observed_rival_evidence,
        rival_decision=decision or context.rival_decision,
        validation_plan_ready=(
            context.validation_plan_ready
            or "validation_plan_ready" in result.snapshot.completion_flags
        ),
    )


def advance_rival_research(
    context: ResearchContext,
    *,
    observed: ObservedEvidence | None = None,
    dispatcher: ResearchDispatcher | None = None,
    human_confirmed: bool = True,
    post_evidence_payload: Mapping[str, Any] | None = None,
) -> RivalLoopTrace:
    """Run one closed rival step and re-route from the resulting evidence.

    TRIGGER: context carries two rivals.
    PRODUCER: select_discriminating_experiment.
    CONSUMER: execute_rival_discrimination.
    EVIDENCE: optional ObservedEvidence supplied by the caller.
    ROUTE CHANGE: Orchestrator.route() after the decision is attached.
    """

    orchestrator = ResearchOrchestrator()
    dispatcher = dispatcher or ResearchDispatcher()
    steps: list[str] = []
    last_dispatch: DispatchResult | None = None

    working = replace(
        context,
        observed_rival_evidence=observed or context.observed_rival_evidence,
    )
    routing = orchestrator.route(working)
    steps.append(routing.action)

    if routing.action == "select_discriminating_experiment":
        last_dispatch = dispatcher.dispatch(
            routing,
            working.snapshot,
            payload={
                "rival_hypotheses": working.rival_hypotheses,
                "candidate_experiments": working.candidate_experiments,
                "settings": working.discrimination_settings,
                "registered_hard_constraints": working.registered_hard_constraints,
            },
            human_confirmed=human_confirmed,
        )
        if last_dispatch.status is not DispatchStatus.SUCCESS:
            return RivalLoopTrace(
                context=working,
                routing=routing,
                dispatch=last_dispatch,
                steps=tuple(steps),
            )
        working = context_from_dispatch(working, last_dispatch)
        routing = orchestrator.route(working)
        steps.append(routing.action)

    if routing.action == "execute_rival_discrimination":
        proposal = working.discrimination_proposal
        conflict_is_decidable = bool(proposal and proposal.constraint_conflicts)
        if (
            working.observed_rival_evidence is None
            and observed is None
            and not conflict_is_decidable
        ):
            return RivalLoopTrace(
                context=working,
                routing=routing,
                dispatch=last_dispatch,
                waiting_for_evidence=True,
                steps=tuple(steps),
            )
        last_dispatch = dispatcher.dispatch(
            routing,
            working.snapshot,
            payload={
                "rival_hypotheses": working.rival_hypotheses,
                "discrimination_proposal": working.discrimination_proposal,
                "observed_rival_evidence": observed or working.observed_rival_evidence,
                "settings": working.discrimination_settings,
            },
            human_confirmed=human_confirmed,
        )
        if last_dispatch.status is not DispatchStatus.SUCCESS:
            return RivalLoopTrace(
                context=working,
                routing=routing,
                dispatch=last_dispatch,
                steps=tuple(steps),
            )
        working = context_from_dispatch(working, last_dispatch)
        routing = orchestrator.route(working)
        steps.append(routing.action)

    if routing.action in {
        "plan_validation",
        "formalize_model",
        "repair_model_formalization",
    }:
        downstream_payload = dict(post_evidence_payload or {})
        downstream_payload["rival_hypotheses"] = working.rival_hypotheses
        downstream_payload["discrimination_proposal"] = working.discrimination_proposal
        downstream_payload["rival_decision"] = working.rival_decision
        last_dispatch = dispatcher.dispatch(
            routing,
            working.snapshot,
            payload=downstream_payload,
            human_confirmed=human_confirmed,
        )
        if last_dispatch.status is DispatchStatus.SUCCESS:
            working = context_from_dispatch(working, last_dispatch)

    return RivalLoopTrace(
        context=working,
        routing=routing,
        dispatch=last_dispatch,
        steps=tuple(steps),
    )
