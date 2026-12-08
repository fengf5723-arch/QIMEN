"""Goal → Plan (DAG) planning for the Agent Runtime.

The planner is rule-based and deterministic on purpose: it turns a Goal plus the
capabilities that providers actually declare into a validated DAG, and it can
revise that DAG from *observations* (a provider went unavailable, evidence turned
out invalid, an experiment failed, an ambiguity is open).  It is a planner only:
it cannot mark evidence verified, cannot approve a human gate and owns no Trust
or Delivery authority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .types import AgentContractError, Goal, Plan, PlanStep, RetryPolicy


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    capability: str
    requires: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    verification: str = "PROVIDER_STATUS"
    human_gate: bool = False
    retry_attempts: int = 1
    optional: bool = False
    fallback_capability: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "requires": list(self.requires),
            "produces": list(self.produces),
            "verification": self.verification,
            "human_gate": self.human_gate,
            "retry_attempts": self.retry_attempts,
            "optional": self.optional,
            "fallback_capability": self.fallback_capability,
        }


#: Literature is the natural first step; modeling and parameter evidence may run
#: in parallel once literature is in; the experiment joins them; review and
#: delivery follow.  Delivery carries a human gate.
LITERATURE_ENHANCED_MODELING = (
    CapabilitySpec("literature.search", produces=("literature-record",),
                   verification="EVIDENCE_PRESENT", retry_attempts=2,
                   fallback_capability="paper.content"),
    CapabilitySpec("paper.content", requires=("literature.search",),
                   produces=("draft-section",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("experiment.evidence", requires=("literature.search",),
                   produces=("artifact-index",), verification="EXPERIMENT_THRESHOLD",
                   retry_attempts=2),
    CapabilitySpec("review.findings", requires=("paper.content", "experiment.evidence"),
                   produces=("review-report",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("delivery.staging", requires=("review.findings",),
                   produces=("delivery-candidate",), verification="HUMAN_APPROVAL",
                   human_gate=True),
)

#: A goal that only needs a literature sweep (used by recovery paths).
LITERATURE_ONLY = (
    CapabilitySpec("literature.search", produces=("literature-record",),
                   verification="EVIDENCE_PRESENT", retry_attempts=2,
                   fallback_capability="paper.content"),
)

TEMPLATES: dict[str, tuple[CapabilitySpec, ...]] = {
    "literature-enhanced-modeling": LITERATURE_ENHANCED_MODELING,
    "literature-only": LITERATURE_ONLY,
}

#: Capability carried only by a human decision (used for open ambiguities).  It is
#: part of the planner vocabulary but never served by a machine provider.
HUMAN_CAPABILITY = "human.decision"


def template_capabilities(templates: Mapping[str, tuple[CapabilitySpec, ...]]) -> set[str]:
    """Every capability a plan may legitimately reference."""

    known = {HUMAN_CAPABILITY}
    for specs in templates.values():
        known.update(spec.capability for spec in specs)
        known.update(spec.fallback_capability for spec in specs if spec.fallback_capability)
    return known


def capability_catalog(registry: Any) -> dict[str, tuple[str, ...]]:
    """Map each declared capability to the providers that can serve it."""

    catalog: dict[str, list[str]] = {}
    try:
        descriptors = registry.descriptors.values()
    except AttributeError:
        return {}
    for description in descriptors:
        for capability in description.capabilities:
            catalog.setdefault(capability, []).append(description.provider_id)
    return {key: tuple(sorted(value)) for key, value in sorted(catalog.items())}


@dataclass
class Planner:
    """Deterministic planner over a provider registry."""

    registry: Any
    templates: Mapping[str, tuple[CapabilitySpec, ...]] = field(
        default_factory=lambda: dict(TEMPLATES))
    rules: tuple[str, ...] = ("literature-then-model", "experiment-join", "review-before-delivery")

    # --- planning -----------------------------------------------------------
    def plan(
        self,
        goal: Goal,
        *,
        template: str = "literature-enhanced-modeling",
        knowledge: Mapping[str, Any] | None = None,
        previous: Plan | None = None,
        reason: str = "initial plan",
    ) -> Plan:
        specs = self.templates.get(template)
        if specs is None:
            raise AgentContractError("UNKNOWN_TEMPLATE:" + template)
        facts = dict(knowledge or {})
        catalog = capability_catalog(self.registry)
        steps = self._steps_from_specs(specs, goal, facts, catalog)
        revision = 1 if previous is None else previous.revision + 1
        plan = Plan(
            plan_id=f"{goal.goal_id}-plan-r{revision}",
            goal_id=goal.goal_id,
            steps=steps,
            revision=revision,
            parent_revision=None if previous is None else previous.revision,
            created_reason=reason,
        )
        # A capability that is part of the planner vocabulary but that no provider
        # currently declares is a legitimate BLOCKED step; a capability outside the
        # vocabulary is a typo and must be refused.
        plan.validate(capabilities=set(catalog) | template_capabilities(self.templates))
        self._require_goal_coverage(goal, steps, catalog)
        return plan

    def replan(
        self,
        goal: Goal,
        plan: Plan,
        *,
        knowledge: Mapping[str, Any],
        reason: str,
        template: str = "literature-enhanced-modeling",
    ) -> Plan:
        """Produce a new revision: history is preserved, never rewritten."""

        revised = self.plan(goal, template=template, knowledge=knowledge,
                            previous=plan, reason=reason)
        for step_id, step in revised.steps.items():
            prior = plan.steps.get(step_id)
            if prior is not None:
                # a replan may not resurrect finished work or rewrite its outcome
                if prior.status in {"PASSED", "FAILED", "CANCELLED", "BLOCKED", "NEEDS_HUMAN"}:
                    step.status = prior.status
                step.attempts = prior.attempts
                # merge, never replace: the new rationale explains this revision and
                # the prior one is the audit trail of how the plan got here
                step.decision_rationale = list(prior.decision_rationale) + [
                    item for item in step.decision_rationale
                    if item not in prior.decision_rationale
                ]
                step.evidence = list(prior.evidence)
                step.artifacts = list(prior.artifacts)
                step.original_capability = prior.original_capability or step.original_capability
        return revised

    # --- internals ----------------------------------------------------------
    def _steps_from_specs(
        self,
        specs: Iterable[CapabilitySpec],
        goal: Goal,
        facts: Mapping[str, Any],
        catalog: Mapping[str, tuple[str, ...]],
    ) -> dict[str, PlanStep]:
        steps: dict[str, PlanStep] = {}
        for spec in specs:
            providers = catalog.get(spec.capability, ())
            preferred = None
            rationale: list[str] = []
            if providers:
                preferred = self._prefer(spec.capability, providers, facts)
                if len(providers) > 1:
                    rationale.append(
                        f"{len(providers)} providers declare {spec.capability}; preferred {preferred}"
                    )
            status = "PENDING"
            steps[spec.capability] = PlanStep(
                step_id=spec.capability,
                objective=self._objective(spec),
                capability=spec.capability,
                preferred_provider=preferred,
                dependencies=tuple(dep for dep in spec.requires if dep in
                                   {item.capability for item in specs}),
                required_inputs=self._required_inputs(spec, goal),
                expected_outputs=tuple(spec.produces),
                verification=spec.verification,
                retry_policy=RetryPolicy(max_attempts=max(1, spec.retry_attempts)),
                human_gate=spec.human_gate,
                status=status,
                decision_rationale=rationale,
            )
            if not providers:
                # Nothing declares the capability.  That is the same condition as
                # "every provider that declares it is unavailable", so it takes the
                # same route -- otherwise an absent optional provider would block a
                # run that only the unusable-but-installed one survives.
                self._substitute_or_block(
                    steps[spec.capability], spec, catalog,
                    f"no provider declares {spec.capability}")
        self._apply_knowledge(steps, specs, facts)
        return steps

    def _substitute_or_block(
        self,
        step: PlanStep,
        spec: CapabilitySpec,
        catalog: Mapping[str, tuple[str, ...]],
        reason: str,
    ) -> None:
        """Serve the step another way, or mark it blocked, always with a rationale."""

        if spec.fallback_capability and catalog.get(spec.fallback_capability):
            step.original_capability = step.original_capability or step.capability
            step.capability = spec.fallback_capability
            step.preferred_provider = sorted(catalog[spec.fallback_capability])[0]
            step.status = "PENDING"
            step.decision_rationale.append(
                f"{reason}; capability substituted with {spec.fallback_capability} "
                f"served by {step.preferred_provider}")
            return
        step.status = "BLOCKED"
        step.decision_rationale.append(f"{reason} and no fallback capability is available")

    @staticmethod
    def _objective(spec: CapabilitySpec) -> str:
        return {
            "literature.search": "obtain external literature evidence for the modelling decisions",
            "paper.content": "turn registered evidence into paper content",
            "experiment.evidence": "produce registered experimental evidence meeting the threshold",
            "review.findings": "review the evidence and content for errors and gaps",
            "delivery.staging": "stage a delivery candidate behind the human gate",
        }.get(spec.capability, f"execute {spec.capability}")

    @staticmethod
    def _required_inputs(spec: CapabilitySpec, goal: Goal) -> tuple[str, ...]:
        if spec.capability == "literature.search":
            return (f"question:{goal.question_id}",)
        if spec.capability == "experiment.evidence":
            return (f"model:{goal.question_id}", "evidence:literature")
        return (f"goal:{goal.goal_id}",)

    @staticmethod
    def _prefer(capability: str, providers: tuple[str, ...], facts: Mapping[str, Any]) -> str:
        """Nature first for literature, QIMEN otherwise; facts may override."""

        override = facts.get(f"preferred_provider:{capability}")
        if isinstance(override, str) and override in providers:
            return override
        unavailable = {str(item) for item in facts.get("unavailable_providers", ())}
        usable = [item for item in providers if item not in unavailable]
        if not usable:
            usable = list(providers)
        if capability.startswith("literature."):
            external = [item for item in usable if item not in {"qimen-argument", "qimen-review"}]
            if external:
                return sorted(external)[0]
        return sorted(usable)[0]

    def _apply_knowledge(
        self,
        steps: dict[str, PlanStep],
        specs: Iterable[CapabilitySpec],
        facts: Mapping[str, Any],
    ) -> None:
        """Observation-driven adjustments.  Every change carries a rationale."""

        spec_by_capability = {spec.capability: spec for spec in specs}
        unavailable = {str(item) for item in facts.get("unavailable_providers", ())}

        literature = steps.get("literature.search")
        if literature is not None and unavailable:
            catalog = capability_catalog(self.registry)
            providers = catalog.get("literature.search", ())
            natural = self._prefer("literature.search", providers, {}) if providers else None
            if natural in unavailable or literature.preferred_provider in unavailable:
                spec = spec_by_capability["literature.search"]
                usable = [item for item in providers if item not in unavailable]
                if usable:
                    literature.preferred_provider = sorted(usable)[0]
                    literature.decision_rationale.append(
                        f"preferred provider unavailable ({sorted(unavailable)}); "
                        f"switched to {literature.preferred_provider}")
                    literature.retry_policy = RetryPolicy(max_attempts=1)
                else:
                    self._substitute_or_block(
                        literature, spec, catalog,
                        f"no usable provider for literature.search ({sorted(unavailable)})")
            return

        if facts.get("literature_evidence_invalid"):
            if literature is not None:
                literature.status = "PENDING"
                literature.preferred_provider = self._prefer(
                    "literature.search",
                    capability_catalog(self.registry).get("literature.search", ()),
                    {**facts, "unavailable_providers": unavailable
                     | {str(literature.preferred_provider)}},
                )
                literature.decision_rationale.append(
                    "previous literature evidence was invalid; re-acquire from an alternative provider"
                )
                literature.evidence = []

        if facts.get("experiment_failed"):
            experiment = steps.get("experiment.evidence")
            attempts = int(facts.get("experiment_attempts", 0))
            if experiment is not None:
                experiment.status = "PENDING"
                experiment.decision_rationale.append(
                    f"experiment did not meet the verification threshold (attempt {attempts}); "
                    "revise model parameters and retry"
                )

        if facts.get("ambiguity_open"):
            # an open ambiguity must reach a human: model a blocking gate step
            gate = PlanStep(
                step_id="ambiguity.resolution",
                objective="resolve the registered interpretation ambiguity with the author",
                capability="human.decision",
                preferred_provider="human",
                dependencies=(),
                required_inputs=("ambiguity-registry",),
                expected_outputs=("author-decision",),
                verification="HUMAN_APPROVAL",
                human_gate=True,
                status="PENDING",
                decision_rationale=["registered ambiguity is open; QIMEN must not choose silently"],
            )
            steps[gate.step_id] = gate
            for capability in ("paper.content", "experiment.evidence"):
                step = steps.get(capability)
                if step is not None and gate.step_id not in step.dependencies:
                    step.dependencies = (*step.dependencies, gate.step_id)

    @staticmethod
    def _require_goal_coverage(
        goal: Goal, steps: Mapping[str, PlanStep], catalog: Mapping[str, tuple[str, ...]]
    ) -> None:
        for capability in goal.required_capabilities:
            if capability not in steps and capability not in catalog:
                raise AgentContractError("GOAL_CAPABILITY_UNSUPPORTED:" + capability)
