"""Agent Runtime — execution loop, recovery, replan and stop conditions.

These tests drive the real runtime against stub providers whose behaviour is
scripted, so every branch (retry, provider switch, replan, human gate, budget)
is exercised deterministically.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.agent.cost import CostLedger
from cumcm_lab.agent.invocation import InternalCapabilityInvoker, ProviderInvocationLayer
from cumcm_lab.agent.memory import RunMemory
from cumcm_lab.agent.planner import Planner
from cumcm_lab.agent.runtime import AgentRuntime
from cumcm_lab.agent.types import Budget, Goal, InvocationResult, Observation, PlanStep, RetryPolicy
from cumcm_lab.contracts.capability import (
    Capability,
    ProviderAvailability,
    ProviderDescription,
    ProviderRegistry,
)


class StubProvider:
    def __init__(self, provider_id: str, capabilities: tuple[str, ...]) -> None:
        self._description = ProviderDescription(
            provider_id=provider_id, kind="internal", capabilities=capabilities, optional=False)

    def describe(self) -> ProviderDescription:
        return self._description

    def availability(self) -> ProviderAvailability:
        return ProviderAvailability(provider_id=self._description.provider_id, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        if name in self._description.capabilities:
            return Capability(name=name, version="1", description="stub")
        return None


NATURE = "nature-skills"
ARGUMENT = "qimen-argument"
EXPERIMENT = "qimen-experiment"
REVIEW = "qimen-review"
DELIVERY = "qimen-delivery"


def registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register(StubProvider(NATURE, ("literature.search",)))
    registry.register(StubProvider(ARGUMENT, ("paper.content",)))
    registry.register(StubProvider(EXPERIMENT, ("experiment.evidence",)))
    registry.register(StubProvider(REVIEW, ("review.findings",)))
    registry.register(StubProvider(DELIVERY, ("delivery.staging",)))
    return registry


def evidence(step_id: str) -> dict:
    return {"id": f"ev-{step_id}", "path": f"evidence/{step_id}.json",
            "sha256": "a" * 64, "size_bytes": 10}


class ScriptedInvoker(InternalCapabilityInvoker):
    """Internal invoker with a per-capability script of results."""

    def __init__(self, provider_id: str, script: dict[str, list[dict]]) -> None:
        super().__init__(provider_id)
        self.script = {key: list(value) for key, value in script.items()}
        self.calls: list[str] = []
        for capability in self.script:
            self.register(capability, self._handler(capability))

    def _handler(self, capability: str):
        def handler(request) -> InvocationResult:
            self.calls.append(capability)
            queue = self.script[capability]
            outcome = queue.pop(0) if len(queue) > 1 else queue[0]
            return InvocationResult(
                invocation_id=f"{self.provider_id}-{capability}-{len(self.calls)}",
                provider=self.provider_id,
                capability=capability,
                status=outcome["status"],
                evidence=tuple(outcome.get("evidence", ())),
                artifacts=tuple(outcome.get("artifacts", ())),
                error=outcome.get("error"),
                tool_calls=1,
                wall_seconds=0.1,
                provenance={"scripted": True},
            )
        return handler


def success(step_id: str, capability: str, **extra) -> dict:
    payload = {"status": "SUCCESS", "evidence": [evidence(step_id)]}
    payload.update(extra)
    return payload


def goal() -> Goal:
    return Goal(goal_id="G1", statement="literature-supported model with review",
                question_id="Q1",
                required_capabilities=("literature.search", "experiment.evidence"),
                success_criteria=("evidence registered",))


def runtime(script_literature: list[dict] | None = None,
            script_experiment: list[dict] | None = None,
            *, budget: Budget | None = None, approvals: dict[str, str] | None = None,
            project: Path | None = None, checkpoint: Path | None = None,
            invocations: ProviderInvocationLayer | None = None,
            step_inputs: dict[str, dict] | None = None,
            memory: RunMemory | None = None) -> AgentRuntime:
    registry_ = registry()
    layer = invocations or ProviderInvocationLayer(registry_)
    layer.register_invoker(ScriptedInvoker(
        NATURE, {"literature.search": script_literature or [success("literature.search", "")]}))
    layer.register_invoker(ScriptedInvoker(
        ARGUMENT, {"paper.content": [success("paper.content", "")]}))
    layer.register_invoker(ScriptedInvoker(
        EXPERIMENT, {"experiment.evidence":
                     script_experiment or [success("experiment.evidence", "")]}))
    layer.register_invoker(ScriptedInvoker(REVIEW, {"review.findings": [success("review.findings", "")]}))
    layer.register_invoker(ScriptedInvoker(DELIVERY, {"delivery.staging": [success("delivery.staging", "")]}))
    runtime_ = AgentRuntime(
        goal=goal(),
        registry=registry_,
        invocations=layer,
        planner=Planner(registry_),
        memory=memory if memory is not None else RunMemory(),
        ledger=CostLedger(),
        budget=budget or Budget(max_steps=20),
        human_approvals=dict(approvals if approvals is not None else {"delivery.staging": "approval-ref-1"}),
        step_inputs=step_inputs if step_inputs is not None
        else {"experiment.evidence": {"metric": 0.9, "threshold": 0.8}},
        checkpoint_path=checkpoint,
    )
    return runtime_


class ExecutionLoopTests(unittest.TestCase):
    def test_happy_path_completes_and_passes_every_step(self):
        result = runtime().run()
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.stop_reason, "all steps passed")
        self.assertEqual(result.completed_steps,
                         ["delivery.staging", "experiment.evidence", "literature.search",
                          "paper.content", "review.findings"])
        self.assertEqual(result.blocked_steps, [])
        self.assertEqual(result.human_required, [])
        self.assertEqual(result.plan.steps["delivery.staging"].status, "PASSED")
        self.assertTrue(result.cost_report)

    def test_every_step_produced_a_verified_observation(self):
        result = runtime().run()
        self.assertEqual(len(result.observations), 5)
        for observation in result.observations:
            self.assertTrue(observation.verified)
            self.assertEqual(observation.decision, "CONTINUE")
            self.assertTrue(observation.evidence_ids)
        self.assertEqual(result.decisions[0]["decision"], "CONTINUE")

    def test_human_gate_blocks_the_run_without_an_approval(self):
        result = runtime(approvals={}).run()
        self.assertEqual(result.state, "NEEDS_HUMAN")
        self.assertIn("delivery.staging", result.stop_reason)
        self.assertEqual(result.human_required, ["delivery.staging"])
        self.assertNotIn("delivery.staging", result.completed_steps)
        self.assertEqual(result.plan.steps["delivery.staging"].status, "NEEDS_HUMAN")

    def test_runtime_never_approves_a_human_gate_itself(self):
        result = runtime(approvals={}).run()
        # the gate step was never invoked: approval is not the runtime's to give
        invocations = [item.capability for item in result.observations]
        self.assertNotIn("delivery.staging", invocations)

    def test_transient_error_is_retried_within_the_budget(self):
        result = runtime(script_literature=[
            {"status": "ERROR", "error": "TRANSIENT"},
            success("literature.search", ""),
        ]).run()
        self.assertEqual(result.state, "COMPLETED")
        decisions = [item["decision"] for item in result.decisions
                     if item["step_id"] == "literature.search"]
        self.assertEqual(decisions, ["RETRY", "CONTINUE"])
        self.assertEqual(result.plan.steps["literature.search"].attempts, 2)

    def test_repeated_identical_failure_escalates_instead_of_retrying_forever(self):
        result = runtime(script_literature=[
            {"status": "ERROR", "error": "SAME_FAILURE"},
        ]).run()
        self.assertNotEqual(result.state, "COMPLETED")
        literature_decisions = [item["decision"] for item in result.decisions
                                if item["step_id"] == "literature.search"]
        self.assertLessEqual(literature_decisions.count("RETRY"), 1,
                             "the same failure twice must not produce a third identical attempt")
        self.assertTrue(any(item in ("SWITCH_PROVIDER", "REPLAN", "NEEDS_HUMAN", "STOP")
                            for item in literature_decisions), literature_decisions)

    def test_unavailable_provider_switches_provider_or_substitutes_capability(self):
        result = runtime(script_literature=[
            {"status": "UNAVAILABLE", "error": "PROVIDER_UNAVAILABLE"},
        ]).run()
        self.assertNotEqual(result.state, "FAILED")
        literature_decisions = [item["decision"] for item in result.decisions
                                if item["step_id"] == "literature.search"]
        self.assertTrue(any(item in ("SWITCH_PROVIDER", "REPLAN") for item in literature_decisions),
                        literature_decisions)

    def test_observation_changes_the_plan_and_the_revision_is_recorded(self):
        """A failed experiment must produce a *different* plan, not a retry loop."""

        engine = runtime(step_inputs={"experiment.evidence": {"metric": 0.5, "threshold": 0.9}},
                         budget=Budget(max_steps=6))
        result = engine.run()
        self.assertGreaterEqual(result.replans, 1)
        self.assertGreater(result.plan.revision, 1)
        self.assertEqual(result.plan.parent_revision, result.plan.revision - 1)
        experiment = result.plan.steps["experiment.evidence"]
        self.assertTrue(any("threshold" in item for item in experiment.decision_rationale))

    def test_experiment_below_threshold_fails_verification_and_replans(self):
        result = runtime(step_inputs={"experiment.evidence": {"metric": 0.5, "threshold": 0.9}}).run()
        self.assertNotEqual(result.state, "COMPLETED")
        failed_observations = [item for item in result.observations
                               if item.step_id == "experiment.evidence"]
        self.assertTrue(failed_observations)
        self.assertFalse(failed_observations[0].verified)
        self.assertIn("threshold", failed_observations[0].rationale)
        self.assertIn("experiment.evidence", [item["step_id"] for item in result.decisions])
        self.assertGreaterEqual(result.replans, 1)
        self.assertGreater(result.plan.revision, 1)

    def test_success_without_evidence_is_not_verified(self):
        result = runtime(script_literature=[
            {"status": "SUCCESS", "evidence": []},
        ]).run()
        literature = [item for item in result.observations if item.step_id == "literature.search"]
        self.assertTrue(literature)
        self.assertFalse(literature[0].verified)
        self.assertIn("no evidence reference", literature[0].rationale)

    def test_budget_exhaustion_blocks_instead_of_looping(self):
        result = runtime(budget=Budget(max_steps=2)).run()
        self.assertEqual(result.state, "BLOCKED")
        self.assertIn("BUDGET_EXCEEDED", result.stop_reason)
        self.assertLessEqual(len(result.observations), 2)

    def test_invocation_budget_blocks_the_run(self):
        result = runtime(budget=Budget(max_steps=50, max_invocations=3)).run()
        self.assertEqual(result.state, "BLOCKED")
        self.assertIn("max_invocations", result.stop_reason)

    def test_state_history_stays_legal_for_the_whole_run(self):
        engine = runtime()
        result = engine.run()
        self.assertEqual(result.state, "COMPLETED")
        engine.machine.assert_history_consistent()
        visited = engine.machine.states_visited()
        self.assertEqual(visited[0], "PLANNING")
        self.assertIn("VERIFYING", visited)
        self.assertEqual(visited.count("COMPLETED"), 1)
        self.assertEqual(engine.machine.state, "COMPLETED")

    def test_the_result_describes_the_plan_the_run_ended_on(self):
        """Regression: a replan replaces ``self.plan``, and the returned result
        reported a superseded revision -- so ``RunResult.plan`` (and every step
        list derived from it) described a plan the run had already moved past.
        """

        engine = runtime(script_literature=[{"status": "UNAVAILABLE"}, {"status": "UNAVAILABLE"}])
        result = engine.run()

        self.assertGreaterEqual(result.replans, 1)
        self.assertEqual(result.plan.revision, engine.plan.revision)
        self.assertEqual(result.plan.revision, engine.memory.current_plan().revision)
        recorded = [entry["revision"] for entry in engine.memory.plans]
        self.assertEqual(result.plan.revision, max(recorded))
        self.assertEqual(result.plan.to_dict(), engine.plan.to_dict())


class CheckpointedRuntimeTests(unittest.TestCase):
    def test_run_writes_a_checkpoint_that_records_the_finished_steps(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            checkpoint = project / "run-checkpoint.json"
            memory = RunMemory()
            result = runtime(checkpoint=checkpoint, memory=memory).run()
            self.assertEqual(result.state, "COMPLETED")
            self.assertTrue(checkpoint.is_file())
            self.assertEqual(sorted(memory.passed_step_ids()), result.completed_steps)

    def test_resume_skips_the_steps_the_first_attempt_already_passed(self):
        """The whole point of a checkpoint: work already proven is not redone."""

        interrupted = runtime(budget=Budget(max_steps=2), memory=RunMemory())
        first = interrupted.run()
        self.assertEqual(first.state, "BLOCKED")
        self.assertEqual(len(first.completed_steps), 2)

        # a resumed run reads the same working memory the checkpoint was written from
        resumed_layer = ProviderInvocationLayer(registry())
        resumed_ledger = CostLedger()
        resumed = runtime(invocations=resumed_layer, memory=interrupted.memory,
                          budget=Budget(max_steps=20))
        resumed.ledger = resumed_ledger
        second = resumed.run()

        self.assertEqual(second.state, "COMPLETED")
        self.assertEqual(second.completed_steps, sorted(first.plan.steps))
        # the resumed attempt invoked exactly the capabilities that had not passed yet
        invoked = {entry["capability"] for entry in resumed_layer.provenance()}
        self.assertEqual(invoked, set(second.completed_steps) - set(first.completed_steps))
        self.assertEqual(invoked & set(first.completed_steps), set())

    def test_resume_after_a_human_approval_completes_instead_of_blocking(self):
        """A parked human gate must reopen once the human has actually answered."""

        memory = RunMemory()
        waiting = runtime(memory=memory, approvals={}).run()
        self.assertEqual(waiting.state, "NEEDS_HUMAN")
        self.assertIn("delivery.staging", waiting.human_required)

        answered = runtime(memory=memory, approvals={"delivery.staging": "approval-ref-2"})
        result = answered.run()
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.human_required, [])
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))

    def test_resuming_with_the_recorded_plan_supplied_explicitly_continues_the_run(self):
        """Handing back the recorded plan is a legitimate resume, not a duplicate."""

        memory = RunMemory()
        interrupted = runtime(budget=Budget(max_steps=2), memory=memory).run()
        self.assertEqual(interrupted.state, "BLOCKED")
        revision = memory.current_plan().revision

        resumed = runtime(memory=memory, budget=Budget(max_steps=20))
        result = resumed.run(plan=memory.current_plan())

        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(memory.current_plan().revision, revision)
        self.assertEqual([entry["revision"] for entry in memory.plans], [revision])
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))


class AdaptiveInputTests(unittest.TestCase):
    def test_exact_invocation_budget_can_complete_verified_work(self):
        result = runtime(budget=Budget(max_steps=5, max_invocations=5)).run()
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(len(result.observations), 5)
        self.assertEqual(result.cost_report["totals"]["invocations"], 5)

    def test_budget_still_refuses_an_additional_invocation(self):
        result = runtime(budget=Budget(max_steps=4, max_invocations=4)).run()
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(len(result.observations), 4)
        self.assertNotIn("delivery.staging", result.completed_steps)

    def test_old_payload_shapes_remain_unchanged(self):
        step = PlanStep(step_id="experiment.evidence", objective="run", capability="experiment.evidence")
        payload = step.to_dict()
        self.assertNotIn("input_overrides", payload)
        self.assertEqual(PlanStep.from_dict(payload).to_dict(), payload)
        observation = Observation("obs-old", step.step_id, "call", EXPERIMENT,
                                  step.capability, "ERROR", False, "RETRY", "transient", 1)
        old = observation.to_dict()
        self.assertNotIn("inputs_digest", old)
        self.assertEqual(Observation.from_dict(old).to_dict(), old)

    def test_planned_inputs_reach_invoker_without_mutating_base_inputs(self):
        base = {"experiment.evidence": {"metric": 0.9, "threshold": 0.8,
                                        "parameters": {"alpha": 1}}}
        engine = runtime(step_inputs=base)
        plan = engine.planner.plan(goal())
        step = plan.steps["experiment.evidence"]
        step.input_overrides = {"parameters": {"alpha": 2}}
        seen = []
        invoker = InternalCapabilityInvoker(EXPERIMENT)

        def handler(request):
            seen.append(request.inputs["parameters"]["alpha"])
            request.inputs["parameters"]["alpha"] = 99
            return InvocationResult("input-call", EXPERIMENT, "experiment.evidence", "SUCCESS",
                                    evidence=(evidence("experiment.evidence"),))

        invoker.register("experiment.evidence", handler)
        engine.invocations.register_invoker(invoker)
        result = engine.run(plan=plan)
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(seen, [2])
        self.assertEqual(base["experiment.evidence"]["parameters"]["alpha"], 1)
        self.assertEqual(step.input_overrides["parameters"]["alpha"], 2)
        restored = PlanStep.from_dict(step.to_dict())
        self.assertEqual(engine._request(restored).inputs["parameters"], {"alpha": 2})

    def test_final_allowed_replan_is_executed(self):
        engine = runtime(script_experiment=[{"status": "ERROR"}, {"status": "ERROR"},
                                             success("experiment.evidence", "")])
        engine.max_replans = 1
        result = engine.run()
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.replans, 1)
        decisions = [o.decision for o in result.observations if o.step_id == "experiment.evidence"]
        self.assertEqual(decisions, ["RETRY", "REPLAN", "CONTINUE"])

    def test_replan_exhaustion_stops_after_executing_last_revision(self):
        engine = runtime(script_experiment=[{"status": "ERROR"}])
        engine.max_replans = 1
        result = engine.run()
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")
        self.assertEqual(result.replans, 1)
        failed = [o for o in result.observations if o.step_id == "experiment.evidence"]
        self.assertEqual([o.decision for o in failed], ["RETRY", "REPLAN", "STOP"])

    def test_real_input_change_has_its_own_failure_streak(self):
        engine = runtime()
        step = PlanStep("experiment.evidence", "run", "experiment.evidence",
                        preferred_provider=EXPERIMENT,
                        retry_policy=RetryPolicy(max_attempts=4), attempts=1)
        plan = engine.planner.plan(goal())
        failure = InvocationResult("failure-call", EXPERIMENT, step.capability, "ERROR")
        step.input_overrides = {"parameters": {"alpha": 1}}
        self.assertEqual(engine._decide(step, failure, False, plan), "RETRY")
        step.input_overrides = {"parameters": {"alpha": 2}}
        step.attempts = 2
        self.assertEqual(engine._decide(step, failure, False, plan), "RETRY")
        self.assertEqual(engine._decide(step, failure, False, plan), "REPLAN")

    def test_checkpoint_restores_input_choice_and_failure_streak(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "checkpoint.json"
            first = runtime(script_experiment=[{"status": "ERROR"}],
                            budget=Budget(max_steps=2), checkpoint=path)
            plan = first.planner.plan(goal())
            plan.steps["experiment.evidence"].input_overrides = {"parameters": {"alpha": 2}}
            plan.steps["experiment.evidence"].retry_policy = RetryPolicy(max_attempts=4)
            interrupted = first.run(plan=plan)
            self.assertEqual(interrupted.state, "BLOCKED")
            saved = RunMemory.resume(path)
            resumed = runtime(script_experiment=[{"status": "ERROR"}], memory=saved)
            restored = saved.current_plan().steps["experiment.evidence"]
            self.assertEqual(resumed._request(restored).inputs["parameters"], {"alpha": 2})
            result = resumed.run()
            failed = [o for o in result.observations if o.step_id == "experiment.evidence"]
            self.assertEqual(failed[0].decision, "REPLAN")

    def test_completed_checkpoint_resumes_without_another_invocation(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "completed-checkpoint.json"
            first = runtime(checkpoint=path)
            self.assertEqual(first.run().state, "COMPLETED")
            resumed = runtime(memory=RunMemory.resume(path),
                              budget=Budget(max_steps=0, max_invocations=0))
            result = resumed.run()
            self.assertEqual(result.state, "COMPLETED")
            self.assertEqual(result.stop_reason, "all steps passed")
            self.assertEqual(len(result.completed_steps), 5)
            self.assertEqual(result.observations, [])
            self.assertEqual(resumed.invocations.provenance(), ())
            resumed.machine.assert_history_consistent()

    def test_checkpoint_keeps_consumed_replan_budget(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "checkpoint.json"
            first = runtime(script_experiment=[{"status": "ERROR"}],
                            budget=Budget(max_steps=3), checkpoint=path)
            first.max_replans = 1
            interrupted = first.run()
            self.assertEqual(interrupted.replans, 1)
            self.assertEqual(interrupted.stop_reason, "BUDGET_EXCEEDED:max_steps")
            resumed = runtime(script_experiment=[{"status": "ERROR"}],
                              memory=RunMemory.resume(path))
            resumed.max_replans = 1
            result = resumed.run()
            self.assertEqual(result.replans, 1)
            self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")


if __name__ == "__main__":
    unittest.main()
