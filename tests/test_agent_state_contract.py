"""Agent Runtime — guarded state machine tests (Phase 3).

The run state machine is the audit backbone: transitions come from an explicit
allow-list and the history is append-only, so a run cannot jump from CREATED,
FAILED or NEEDS_HUMAN straight to COMPLETED.
"""

from __future__ import annotations

import unittest

from cumcm_lab.agent.state import RunStateMachine
from cumcm_lab.agent.types import (
    ALLOWED_RUN_TRANSITIONS,
    RUN_STATES,
    AgentContractError,
    StateRecord,
)


class RunStateMachineTests(unittest.TestCase):
    def setUp(self):
        self.machine = RunStateMachine("run-1", clock=lambda: "2026-09-19T00:00:00+00:00")

    def test_happy_path_records_an_append_only_history(self):
        for state in ("PLANNING", "READY", "RUNNING", "VERIFYING", "COMPLETED"):
            self.machine.transition(state, f"into {state}")
        self.assertEqual(self.machine.state, "COMPLETED")
        self.assertEqual(self.machine.states_visited(),
                         ["PLANNING", "READY", "RUNNING", "VERIFYING", "COMPLETED"])
        self.assertEqual([r.seq for r in self.machine.history], [1, 2, 3, 4, 5])
        self.machine.assert_history_consistent()

    def test_created_failed_and_needs_human_cannot_jump_to_completed(self):
        for illegal in ("COMPLETED",):
            machine = RunStateMachine("run-x")
            with self.assertRaisesRegex(AgentContractError, "ILLEGAL_STATE_TRANSITION:CREATED->COMPLETED"):
                machine.transition(illegal, "shortcut")
        failed = RunStateMachine("run-f")
        for state in ("PLANNING", "READY", "RUNNING", "VERIFYING", "FAILED"):
            failed.transition(state, "walk")
        with self.assertRaisesRegex(AgentContractError, "ILLEGAL_STATE_TRANSITION:FAILED->COMPLETED"):
            failed.transition("COMPLETED", "cover up the failure")
        human = RunStateMachine("run-h")
        for state in ("PLANNING", "READY", "RUNNING", "NEEDS_HUMAN"):
            human.transition(state, "walk")
        with self.assertRaisesRegex(AgentContractError, "ILLEGAL_STATE_TRANSITION:NEEDS_HUMAN->COMPLETED"):
            human.transition("COMPLETED", "skip the human")

    def test_failed_run_may_only_replan_or_cancel(self):
        self.assertEqual(ALLOWED_RUN_TRANSITIONS["FAILED"], ("REPLANNING", "CANCELLED"))
        self.assertEqual(ALLOWED_RUN_TRANSITIONS["COMPLETED"], ())
        self.assertEqual(ALLOWED_RUN_TRANSITIONS["CANCELLED"], ())

    def test_every_state_is_a_transition_source_and_target_is_known(self):
        self.assertEqual(set(ALLOWED_RUN_TRANSITIONS), set(RUN_STATES))
        for source, targets in ALLOWED_RUN_TRANSITIONS.items():
            for target in targets:
                self.assertIn(target, RUN_STATES, f"{source}->{target}")

    def test_recovery_path_is_reachable_from_needs_human_and_failed(self):
        human = RunStateMachine("run-h2")
        for state in ("PLANNING", "READY", "RUNNING", "NEEDS_HUMAN"):
            human.transition(state, "walk")
        human.transition("REPLANNING", "author decided")
        human.transition("READY", "revised plan")
        human.transition("RUNNING", "resume")
        human.transition("VERIFYING", "verify")
        human.transition("COMPLETED", "done after the human gate")
        self.assertEqual(human.state, "COMPLETED")

    def test_unknown_state_is_refused(self):
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_RUN_STATE"):
            self.machine.transition("DONE", "typo")

    def test_machine_refuses_inconsistent_history(self):
        with self.assertRaisesRegex(AgentContractError, "STATE_HISTORY_MISMATCH"):
            RunStateMachine("run-bad", state="RUNNING",
                            history=[StateRecord(1, "PLANNING", "walk", "t")])
        with self.assertRaisesRegex(AgentContractError, "STATE_WITHOUT_HISTORY"):
            RunStateMachine("run-bad2", state="COMPLETED")

    def test_serialization_round_trip_keeps_the_walk_legal(self):
        for state in ("PLANNING", "READY", "RUNNING", "VERIFYING", "REPLANNING", "READY"):
            self.machine.transition(state, "walk")
        restored = RunStateMachine.from_dict(self.machine.to_dict())
        self.assertEqual(restored.to_dict(), self.machine.to_dict())
        self.assertEqual(restored.state, self.machine.state)

    def test_tampered_history_is_detected_on_restore(self):
        for state in ("PLANNING", "READY", "RUNNING", "VERIFYING", "COMPLETED"):
            self.machine.transition(state, "walk")
        payload = self.machine.to_dict()
        payload["history"][1]["state"] = "COMPLETED"   # PLANNING -> COMPLETED is illegal
        with self.assertRaisesRegex(AgentContractError, "ILLEGAL_STATE_TRANSITION"):
            RunStateMachine.from_dict(payload)


if __name__ == "__main__":
    unittest.main()
