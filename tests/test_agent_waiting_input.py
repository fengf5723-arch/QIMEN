"""External input pauses are resumable work, not failed or human-approved work."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.agent.cost import CostLedger
from cumcm_lab.agent.invocation import InternalCapabilityInvoker, ProviderInvocationLayer
from cumcm_lab.agent.memory import RunMemory
from cumcm_lab.agent.runtime import AgentRuntime
from cumcm_lab.agent.state import RunStateMachine
from cumcm_lab.agent.types import AgentContractError, Budget, Goal, Plan, PlanStep, RetryPolicy
from cumcm_lab.contracts import InternalProvider, ProviderRegistry


class WaitingInputTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.checkpoint = Path(self.temporary.name) / "checkpoint.json"
        self.goal = Goal("input-run", "execute a source-bound external candidate", "Q1",
                         ("source.capture", "model.propose", "model.execute"))
        self.registry = ProviderRegistry()
        self.registry.register(InternalProvider("external-adapter", self.goal.required_capabilities))
        self.layer = ProviderInvocationLayer(self.registry)
        self.invoker = InternalCapabilityInvoker("external-adapter")
        self.layer.register_invoker(self.invoker)
        self.calls = []
        self.response_ready = False

        def invoke(request):
            self.calls.append(request.capability)
            if request.capability == "model.propose" and not self.response_ready:
                return {"status": "WAITING_INPUT", "outputs": ["model-request.json"]}
            return {"status": "SUCCESS"}

        for capability in self.goal.required_capabilities:
            self.invoker.register(capability, invoke)
        self.memory = RunMemory(self.goal, run_id=self.goal.goal_id)
        self.ledger = CostLedger()

    def plan(self, *, human_gate=False):
        return Plan("input-plan", self.goal.goal_id, {
            "source": PlanStep("source", "capture sources", "source.capture"),
            "proposal": PlanStep("proposal", "obtain external model", "model.propose",
                                 dependencies=("source",)),
            "execute": PlanStep("execute", "execute validated model", "model.execute",
                                dependencies=("proposal",), human_gate=human_gate),
        })

    def runtime(self, *, memory=None, ledger=None, approvals=None, budget=None):
        return AgentRuntime(goal=self.goal, registry=self.registry, invocations=self.layer,
                            memory=self.memory if memory is None else memory,
                            ledger=self.ledger if ledger is None else ledger,
                            run_id=self.goal.goal_id, checkpoint_path=self.checkpoint,
                            human_approvals=approvals or {}, budget=budget or Budget(max_steps=10))

    def reopen_validated_response(self, memory):
        # The owning wrapper performs source/candidate validation before this call.
        self.response_ready = True
        self.assertEqual(memory.current_plan().steps["proposal"].status, "WAITING_INPUT")
        memory.set_step_status("proposal", "PENDING", rationale="external response validated")

    def test_wait_records_checkpoint_without_failure_or_human_approval(self):
        runtime = self.runtime()
        result = runtime.run(plan=self.plan())
        self.assertEqual(result.state, "WAITING_INPUT")
        self.assertEqual(result.stop_reason, "WAITING_INPUT:proposal")
        self.assertEqual(result.waiting_steps, ["proposal"])
        self.assertEqual(result.to_dict()["waiting_steps"], ["proposal"])
        self.assertEqual(result.completed_steps, ["source"])
        self.assertEqual(result.human_required, [])
        self.assertEqual(result.blocked_steps, [])
        self.assertEqual(self.calls, ["source.capture", "model.propose"])
        self.assertEqual(self.memory.failed_attempts, [])
        self.assertEqual(runtime._failure_counts, {})
        self.assertEqual(result.observations[-1].decision, "WAIT")
        self.assertFalse(result.observations[-1].verified)
        self.assertEqual(self.ledger.total_cost().invocations, 2)
        self.assertEqual(self.ledger.cost_without_gain("proposal"), 0)
        restored = RunMemory.resume(self.checkpoint)
        self.assertEqual(restored.current_plan().steps["proposal"].status, "WAITING_INPUT")
        self.assertEqual(restored.failed_attempts, [])
        runtime.machine.assert_history_consistent()

    def test_resume_without_response_does_not_poll_or_consume_budget(self):
        self.runtime().run(plan=self.plan())
        restored = RunMemory.resume(self.checkpoint)
        ledger = CostLedger.from_report(self.ledger.report())
        runtime = self.runtime(memory=restored, ledger=ledger,
                               approvals={"proposal": "irrelevant-human-approval"},
                               budget=Budget(max_invocations=2))
        result = runtime.run()
        self.assertEqual(result.state, "WAITING_INPUT")
        self.assertEqual(result.observations, [])
        self.assertEqual(self.calls, ["source.capture", "model.propose"])
        self.assertEqual(ledger.total_cost().invocations, 2)
        self.assertEqual(runtime._failure_counts, {})
        self.assertEqual(restored.failed_attempts, [])

    def test_validated_response_resumes_without_repeating_passed_step(self):
        self.runtime().run(plan=self.plan())
        restored = RunMemory.resume(self.checkpoint)
        ledger = CostLedger.from_report(self.ledger.report())
        self.reopen_validated_response(restored)
        result = self.runtime(memory=restored, ledger=ledger).run()
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.waiting_steps, [])
        self.assertEqual(self.calls, ["source.capture", "model.propose", "model.propose", "model.execute"])
        self.assertEqual(ledger.total_cost().invocations, 4)
        self.assertEqual(restored.failed_attempts, [])
        identifiers = [item.observation_id for item in restored.observations]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertEqual(restored.passed_step_ids(), {"source", "proposal", "execute"})
        self.assertEqual(RunMemory.resume(self.checkpoint).passed_step_ids(),
                         {"source", "proposal", "execute"})

    def test_repeated_external_wait_is_never_a_repeated_failure(self):
        self.runtime().run(plan=self.plan())
        restored = RunMemory.resume(self.checkpoint)
        restored.set_step_status("proposal", "PENDING", rationale="owning adapter reopened request")
        runtime = self.runtime(memory=restored, ledger=CostLedger.from_report(self.ledger.report()))
        result = runtime.run()
        self.assertEqual(result.state, "WAITING_INPUT")
        self.assertEqual(runtime._failure_counts, {})
        self.assertEqual(restored.failed_attempts, [])
        self.assertEqual(result.replans, 0)
        self.assertEqual(runtime.ledger.cost_without_gain("proposal"), 0)

    def test_wait_does_not_spend_retry_allowance_after_checkpoint_resume(self):
        plan = self.plan()
        plan.steps["proposal"].retry_policy = RetryPolicy(max_attempts=2)
        self.runtime().run(plan=plan)
        restored = RunMemory.resume(self.checkpoint)
        self.reopen_validated_response(restored)
        outcomes = iter(("ERROR", "SUCCESS"))

        def respond(request):
            self.calls.append(request.capability)
            return {"status": next(outcomes)}

        self.invoker.register("model.propose", respond)
        runtime = self.runtime(memory=restored,
                               ledger=CostLedger.from_report(self.ledger.report()))
        runtime.max_replans = 0
        result = runtime.run()
        self.assertEqual(result.state, "COMPLETED")
        proposal = restored.observations_for("proposal")
        self.assertEqual([item.status for item in proposal],
                         ["WAITING_INPUT", "ERROR", "SUCCESS"])
        self.assertEqual([item.decision for item in proposal], ["WAIT", "RETRY", "CONTINUE"])
        self.assertEqual([item.attempt for item in proposal], [1, 2, 3])
        self.assertEqual(result.plan.steps["proposal"].attempts, 3)
        self.assertEqual(len(restored.failed_attempts), 1)
        self.assertEqual(len(runtime._failure_counts), 1)
        self.assertEqual(runtime.ledger.total_cost().invocations, 5)
        self.assertEqual(self.calls.count("source.capture"), 1)
        identifiers = [item.observation_id for item in restored.observations]
        self.assertEqual(len(identifiers), len(set(identifiers)))

    def test_external_response_does_not_approve_a_human_gate(self):
        self.runtime().run(plan=self.plan(human_gate=True))
        restored = RunMemory.resume(self.checkpoint)
        self.reopen_validated_response(restored)
        runtime = self.runtime(memory=restored, ledger=CostLedger.from_report(self.ledger.report()))
        result = runtime.run()
        self.assertEqual(result.state, "NEEDS_HUMAN")
        self.assertEqual(result.human_required, ["execute"])
        self.assertNotIn("model.execute", self.calls)
        self.assertEqual(runtime.human_approvals, {})
        resumed = self.runtime(memory=restored, ledger=runtime.ledger,
                               approvals={"execute": "author-approved"})
        self.assertEqual(resumed.run().state, "COMPLETED")
        self.assertEqual(self.calls.count("source.capture"), 1)
        self.assertEqual(self.calls.count("model.execute"), 1)

    def test_waiting_cannot_jump_directly_to_completed(self):
        machine = RunStateMachine("waiting")
        for state in ("PLANNING", "READY", "RUNNING", "VERIFYING", "WAITING_INPUT"):
            machine.transition(state, "external request")
        with self.assertRaisesRegex(AgentContractError, "WAITING_INPUT->COMPLETED"):
            machine.transition("COMPLETED", "unverified response")
        restored = RunStateMachine.from_dict(machine.to_dict())
        restored.transition("PLANNING", "external response arrived")
        restored.assert_history_consistent()


if __name__ == "__main__":
    unittest.main()
