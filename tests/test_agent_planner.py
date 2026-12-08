"""Agent Runtime — Planner contract tests (Phase 3).

The planner must produce a validated DAG, refuse unknown capabilities and cycles,
never claim verification authority, and change the plan only in ways it can
justify from observations.
"""

from __future__ import annotations

import unittest

from cumcm_lab.agent.planner import Planner, capability_catalog
from cumcm_lab.agent.types import AgentContractError, Goal, Plan, PlanStep
from cumcm_lab.contracts.capability import (
    Capability,
    ProviderAvailability,
    ProviderDescription,
    ProviderRegistry,
)


class StubProvider:
    """Minimal provider used to give the planner a deterministic catalog."""

    def __init__(self, provider_id: str, capabilities: tuple[str, ...], status: str = "AVAILABLE") -> None:
        self._description = ProviderDescription(
            provider_id=provider_id, kind="external", capabilities=capabilities, optional=True)
        self._status = status

    def describe(self) -> ProviderDescription:
        return self._description

    def availability(self) -> ProviderAvailability:
        return ProviderAvailability(provider_id=self._description.provider_id, status=self._status)

    def capability(self, name: str) -> Capability | None:
        if name in self._description.capabilities:
            return Capability(name=name, version="1", description="stub")
        return None


def registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register(StubProvider("nature-skills", ("literature.search", "literature.verify-citation")))
    registry.register(StubProvider("qimen-argument", ("paper.content",)))
    registry.register(StubProvider("qimen-experiment", ("experiment.evidence",)))
    registry.register(StubProvider("qimen-review", ("review.findings",)))
    registry.register(StubProvider("qimen-delivery", ("delivery.staging",)))
    return registry


def goal() -> Goal:
    return Goal(
        goal_id="G1",
        statement="model the problem with literature support",
        question_id="Q1",
        required_capabilities=("literature.search", "experiment.evidence"),
        success_criteria=("evidence registered", "review passed"),
    )


def step_ids(plan: Plan) -> list[str]:
    return sorted(plan.steps)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry()
        self.planner = Planner(self.registry)

    # --- structure ----------------------------------------------------------
    def test_plan_is_a_validated_dag_with_expected_edges(self):
        plan = self.planner.plan(goal())
        self.assertEqual(step_ids(plan), [
            "delivery.staging", "experiment.evidence", "literature.search",
            "paper.content", "review.findings",
        ])
        self.assertEqual(plan.steps["paper.content"].dependencies, ("literature.search",))
        self.assertEqual(plan.steps["experiment.evidence"].dependencies, ("literature.search",))
        self.assertEqual(sorted(plan.steps["review.findings"].dependencies),
                         ["experiment.evidence", "paper.content"])
        self.assertEqual(plan.steps["delivery.staging"].dependencies, ("review.findings",))
        plan.validate(capabilities=capability_catalog(self.registry))
        # literature is the only root, delivery is the only sink
        roots = [s.step_id for s in plan.steps.values() if not s.dependencies]
        self.assertEqual(roots, ["literature.search"])

    def test_delivery_step_carries_a_human_gate(self):
        plan = self.planner.plan(goal())
        self.assertTrue(plan.steps["delivery.staging"].human_gate)

    def test_unknown_capability_is_refused(self):
        planner = Planner(ProviderRegistry())
        plan = planner.plan(goal())
        # nothing declares the capabilities, so the steps are blocked rather than runnable
        self.assertEqual(plan.steps["literature.search"].status, "BLOCKED")
        self.assertTrue(any("no provider declares" in item
                            for item in plan.steps["literature.search"].decision_rationale))
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_CAPABILITY"):
            plan.validate(capabilities=())

    def test_goal_capability_nobody_declares_is_refused(self):
        bad = Goal(goal_id="G2", statement="x", question_id="Q1",
                   required_capabilities=("nonexistent.capability",))
        with self.assertRaisesRegex(AgentContractError, "GOAL_CAPABILITY_UNSUPPORTED"):
            self.planner.plan(bad)

    def test_cycle_and_dangling_dependency_are_refused(self):
        plan = Plan(plan_id="p", goal_id="G1", steps={
            "a": PlanStep("a", "a", "paper.content", dependencies=("b",)),
            "b": PlanStep("b", "b", "paper.content", dependencies=("a",)),
        })
        with self.assertRaisesRegex(AgentContractError, "CYCLIC_DEPENDENCY"):
            plan.validate(capabilities=("paper.content",))
        dangling = Plan(plan_id="p2", goal_id="G1", steps={
            "a": PlanStep("a", "a", "paper.content", dependencies=("missing",)),
        })
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_DEPENDENCY"):
            dangling.validate(capabilities=("paper.content",))

    def test_ready_steps_respect_dependencies(self):
        plan = self.planner.plan(goal())
        self.assertEqual([s.step_id for s in plan.ready_steps()], ["literature.search"])
        plan.steps["literature.search"].status = "PASSED"
        self.assertEqual([s.step_id for s in plan.ready_steps()],
                         ["experiment.evidence", "paper.content"])
        plan.steps["experiment.evidence"].status = "FAILED"
        self.assertIn("review.findings", plan.blocked_step_ids())
        self.assertIn("delivery.staging", plan.blocked_step_ids())

    def test_downstream_is_transitive(self):
        plan = self.planner.plan(goal())
        self.assertEqual(plan.downstream_of("literature.search"),
                         ["delivery.staging", "experiment.evidence", "paper.content", "review.findings"])

    # --- planner has no authority -------------------------------------------
    def test_planner_never_marks_a_step_passed_or_evidence_verified(self):
        plan = self.planner.plan(goal())
        for step in plan.steps.values():
            self.assertIn(step.status, {"PENDING", "BLOCKED"})
            self.assertEqual(step.evidence, [])
            self.assertEqual(step.artifacts, [])

    # --- observation-driven revision ----------------------------------------
    def test_unavailable_provider_substitutes_the_capability_with_rationale(self):
        plan = self.planner.plan(goal())
        self.assertEqual(plan.steps["literature.search"].preferred_provider, "nature-skills")
        revised = self.planner.replan(
            goal(), plan,
            knowledge={"unavailable_providers": ["nature-skills"]},
            reason="nature went away",
        )
        self.assertGreater(revised.revision, plan.revision)
        self.assertEqual(revised.parent_revision, plan.revision)
        step = revised.steps["literature.search"]
        # literature.search has no other provider, so the planner substitutes the
        # capability (keeping the step and the DAG) instead of silently retrying
        self.assertEqual(step.capability, "paper.content")
        self.assertEqual(step.original_capability, "literature.search")
        self.assertEqual(step.preferred_provider, "qimen-argument")
        self.assertTrue(any("capability substituted" in item for item in step.decision_rationale))

    def test_invalid_evidence_triggers_reacquisition_from_an_alternative(self):
        plan = self.planner.plan(goal())
        revised = self.planner.replan(
            goal(), plan,
            knowledge={"literature_evidence_invalid": True},
            reason="handoff refused",
        )
        step = revised.steps["literature.search"]
        self.assertEqual(step.status, "PENDING")
        self.assertTrue(any("invalid" in item for item in step.decision_rationale))

    def test_open_ambiguity_inserts_a_human_gate_before_modelling(self):
        plan = self.planner.plan(goal(), knowledge={"ambiguity_open": True})
        self.assertIn("ambiguity.resolution", plan.steps)
        gate = plan.steps["ambiguity.resolution"]
        self.assertTrue(gate.human_gate)
        self.assertIn("ambiguity.resolution", plan.steps["paper.content"].dependencies)
        self.assertIn("ambiguity.resolution", plan.steps["experiment.evidence"].dependencies)

    def test_failed_experiment_is_retried_with_a_recorded_reason(self):
        plan = self.planner.plan(goal())
        revised = self.planner.replan(
            goal(), plan,
            knowledge={"experiment_failed": True, "experiment_attempts": 1},
            reason="threshold not met",
        )
        step = revised.steps["experiment.evidence"]
        self.assertEqual(step.status, "PENDING")
        self.assertTrue(any("threshold" in item for item in step.decision_rationale))

    def test_replan_preserves_finished_history_instead_of_rewriting_it(self):
        plan = self.planner.plan(goal())
        plan.steps["literature.search"].status = "PASSED"
        plan.steps["literature.search"].evidence = [{"id": "ev-1", "path": "p", "sha256": "a" * 64}]
        revised = self.planner.replan(goal(), plan, knowledge={}, reason="no-op revision")
        step = revised.steps["literature.search"]
        self.assertEqual(step.status, "PASSED")
        self.assertEqual(step.evidence, [{"id": "ev-1", "path": "p", "sha256": "a" * 64}])

    def test_plan_serialization_round_trip(self):
        plan = self.planner.plan(goal())
        restored = Plan.from_dict(plan.to_dict())
        self.assertEqual(restored.to_dict(), plan.to_dict())

    def test_an_absent_provider_degrades_exactly_like_an_unavailable_one(self):
        """The same real condition must not have two outcomes.

        Regression: with Nature merely *not installed*, nothing declares
        ``literature.search``, and the planner used to mark the step (and every
        dependent step) blocked -- so a run that survives "Nature is down" died on
        "Nature was never here", contradicting the contract's requirement that
        QIMEN stays functional with no external provider installed.
        """

        without_nature = ProviderRegistry()
        for provider_id, capabilities in (
            ("qimen-argument", ("paper.content",)),
            ("qimen-experiment", ("experiment.evidence",)),
            ("qimen-review", ("review.findings",)),
            ("qimen-delivery", ("delivery.staging",)),
        ):
            without_nature.register(StubProvider(provider_id, capabilities))
        absent = Planner(without_nature).plan(goal())

        installed_but_down = self.planner.plan(goal(), knowledge={"unavailable_providers": ["nature-skills"]})

        for label, plan in (("absent", absent), ("unavailable", installed_but_down)):
            step = plan.steps["literature.search"]
            with self.subTest(case=label):
                self.assertEqual(step.status, "PENDING")
                self.assertEqual(step.original_capability, "literature.search")
                self.assertEqual(step.capability, "paper.content")
                self.assertEqual(step.preferred_provider, "qimen-argument")
                self.assertTrue(any("capability substituted" in item
                                    for item in step.decision_rationale))
                self.assertFalse(plan.blocked_step_ids(), "no step may be blocked by this")

    def test_a_capability_with_no_provider_and_no_fallback_is_blocked_with_a_reason(self):
        """Degrading is not the same as pretending: without a fallback, say so."""

        # paper.content itself is unserviceable here, so there is nothing to
        # substitute with and the step must be blocked, with the reason recorded.
        empty = ProviderRegistry()
        empty.register(StubProvider("qimen-figure", ("figure.style",)))
        plan = Planner(empty).plan(goal())
        step = plan.steps["literature.search"]
        self.assertEqual(step.status, "BLOCKED")
        self.assertEqual(step.capability, "literature.search")
        self.assertIsNone(step.original_capability, "a blocked step was not substituted")
        self.assertTrue(any("no fallback capability" in item
                            for item in step.decision_rationale))


if __name__ == "__main__":
    unittest.main()
