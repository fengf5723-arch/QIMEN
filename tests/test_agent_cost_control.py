"""Phase 3 cost-control tests: CostLedger accounting, LOW_VALUE_LOOP, budgets.

Everything here is deterministic by construction: durations are supplied by the
fixtures instead of being measured, so no test depends on machine speed and no
test needs a sleep.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from cumcm_lab.agent import cost as cost_module
from cumcm_lab.agent.cost import (
    BUDGET_DIMENSIONS,
    BUDGET_OK,
    DEFAULT_LOW_VALUE_LOOP_THRESHOLD,
    LOW_VALUE_LOOP,
    REPORT_SCHEMA_VERSION,
    REQUIRED_REPORT_FIELDS,
    BudgetVerdict,
    CostLedger,
)
from cumcm_lab.agent.types import (
    AgentContractError,
    Budget,
    InvocationResult,
    Observation,
    StepCost,
    read_json,
    write_json,
)

STEP_COST_FIELDS = {
    "invocations",
    "providers",
    "tool_calls",
    "retries",
    "wall_seconds",
    "artifacts",
    "evidence",
    "estimated",
    "low_value_loops",
}

REPORT_FIELDS = {
    "schema_version",
    "estimated",
    "low_value_loop_threshold",
    "totals",
    "providers",
    "steps",
    "low_value_loops",
    "low_value_loop_steps",
    "budget",
}

TOTAL_FIELDS = {
    "steps",
    "invocations",
    "tool_calls",
    "retries",
    "wall_seconds",
    "artifacts",
    "evidence",
    "cost_without_gain",
    "low_value_loops",
}


def invocation(
    provider: str = "internal.fast",
    *,
    status: str = "SUCCESS",
    tool_calls: int = 0,
    wall_seconds: float = 0.0,
    evidence: tuple[dict[str, Any], ...] = (),
    artifacts: tuple[str, ...] = (),
    provenance: dict[str, Any] | None = None,
) -> InvocationResult:
    """A provider result with explicit, caller-supplied cost metadata."""

    return InvocationResult(
        invocation_id=f"inv-{provider}-{tool_calls}-{wall_seconds}",
        provider=provider,
        capability="cap.test",
        status=status,
        evidence=evidence,
        artifacts=artifacts,
        tool_calls=tool_calls,
        wall_seconds=wall_seconds,
        provenance=provenance or {},
    )


def observation(provider: str = "internal.fast", *, status: str = "SUCCESS") -> Observation:
    return Observation(
        observation_id="obs-1",
        step_id="step-a",
        invocation_id="inv-1",
        provider=provider,
        capability="cap.test",
        status=status,
        verified=True,
        decision="CONTINUE",
        rationale="fixture",
        attempt=1,
        created_at="",
    )


def populated_ledger() -> CostLedger:
    """2 steps, 3 invocations, 5 tool calls, 2 retries, 12.5 s, 2 evidence, 1 artifact."""

    ledger = CostLedger()
    ledger.record(
        "step-a",
        invocation(tool_calls=2, wall_seconds=4.0),
        new_evidence=1,
        retries=1,
    )
    ledger.record("step-a", invocation(tool_calls=1, wall_seconds=2.5), new_artifacts=1)
    ledger.record(
        "step-b",
        invocation(
            provider="external.slow",
            status="TIMEOUT",
            tool_calls=2,
            wall_seconds=6.0,
            provenance={"retries": 1},
        ),
        new_evidence=1,
    )
    return ledger


class CostAccountingTests(unittest.TestCase):
    def test_record_accumulates_step_and_run_cost(self) -> None:
        ledger = CostLedger()
        ledger.record(
            "step-a",
            invocation("internal.fast", tool_calls=2, wall_seconds=1.5),
            new_evidence=2,
            new_artifacts=1,
        )
        ledger.record(
            "step-a",
            invocation("internal.fast", tool_calls=3, wall_seconds=2.25),
            new_evidence=1,
        )
        ledger.record(
            "step-b",
            invocation("external.slow", tool_calls=1, wall_seconds=0.25),
            new_evidence=1,
        )

        step_a = ledger.step_cost("step-a")
        self.assertEqual(2, step_a.invocations)
        self.assertEqual(["internal.fast"], step_a.providers)
        self.assertEqual(5, step_a.tool_calls)
        self.assertEqual(3.75, step_a.wall_seconds)
        self.assertEqual(3, step_a.evidence)
        self.assertEqual(1, step_a.artifacts)
        self.assertTrue(step_a.estimated)
        self.assertEqual(0, step_a.low_value_loops)

        self.assertEqual(("step-a", "step-b"), ledger.step_ids())
        total = ledger.total_cost()
        self.assertEqual(3, total.invocations)
        self.assertEqual(6, total.tool_calls)
        self.assertEqual(4.0, total.wall_seconds)
        self.assertEqual(4, total.evidence)
        self.assertEqual(1, total.artifacts)
        self.assertEqual(["external.slow", "internal.fast"], total.providers)
        self.assertEqual(0, ledger.cost_without_gain())

    def test_run_counters_equal_the_sum_of_the_steps(self) -> None:
        ledger = populated_ledger()
        total = ledger.total_cost()
        self.assertEqual(
            sum(cost.invocations for cost in (ledger.step_cost(s) for s in ledger.step_ids())),
            total.invocations,
        )
        self.assertEqual(2, len(ledger.step_ids()))
        self.assertEqual(3, total.invocations)
        self.assertEqual(5, total.tool_calls)
        self.assertEqual(2, total.retries)
        self.assertEqual(12.5, round(total.wall_seconds, 6))
        self.assertEqual(2, total.evidence)
        self.assertEqual(1, total.artifacts)

    def test_wall_seconds_come_from_the_source_and_never_from_the_clock(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(wall_seconds=0.1))
        ledger.record("step-a", invocation(wall_seconds=0.2))
        first = ledger.report()
        second = ledger.report()
        self.assertEqual(first, second)
        self.assertEqual(0.3, round(ledger.total_cost().wall_seconds, 6))

    def test_cost_module_never_reads_the_system_clock(self) -> None:
        source_path = Path(cost_module.__file__)
        source = source_path.read_text(encoding="utf-8")
        for token in (
            "import time",
            "import datetime",
            "time.time(",
            "time.monotonic(",
            "time.perf_counter(",
            "datetime.now(",
            "utcnow(",
        ):
            with self.subTest(token=token):
                self.assertNotIn(token, source)

    def test_retries_come_from_the_argument_or_the_provenance(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(), retries=2, new_evidence=1)
        ledger.record("step-a", invocation(provenance={"retries": 3}), new_evidence=1)
        ledger.record("step-a", invocation(provenance={}), new_evidence=1)
        self.assertEqual(5, ledger.step_cost("step-a").retries)
        self.assertEqual(5, ledger.total_cost().retries)

    def test_observation_source_uses_explicit_counts(self) -> None:
        ledger = CostLedger()
        cost = ledger.record(
            "step-a",
            observation(provider="human.gate"),
            tool_calls=4,
            wall_seconds=7.5,
            retries=1,
            new_artifacts=2,
        )
        self.assertEqual(1, cost.invocations)
        self.assertEqual(["human.gate"], cost.providers)
        self.assertEqual(4, cost.tool_calls)
        self.assertEqual(7.5, cost.wall_seconds)
        self.assertEqual(1, cost.retries)
        self.assertEqual(2, cost.artifacts)
        self.assertEqual(0, ledger.cost_without_gain())

    def test_mapping_source_is_accepted(self) -> None:
        ledger = CostLedger()
        ledger.record(
            "step-a",
            {"provider": "internal.fast", "status": "PARTIAL", "tool_calls": 2, "wall_seconds": 1.0},
            new_evidence=1,
        )
        cost = ledger.step_cost("step-a")
        self.assertEqual(1, cost.invocations)
        self.assertEqual(2, cost.tool_calls)
        self.assertEqual(0, ledger.cost_without_gain())

    def test_unrecorded_step_is_refused_but_is_not_a_loop(self) -> None:
        ledger = CostLedger()
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_STEP_COST:step-x"):
            ledger.step_cost("step-x")
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_STEP_COST:step-x"):
            ledger.cost_without_gain("step-x")
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_STEP_COST:step-x"):
            ledger.no_gain_streak("step-x")
        self.assertFalse(ledger.is_low_value_loop("step-x"))
        self.assertEqual({}, ledger.low_value_loops())
        self.assertEqual(0, ledger.cost_without_gain())

    def test_bad_inputs_are_rejected_not_swallowed(self) -> None:
        ledger = CostLedger()
        with self.assertRaisesRegex(AgentContractError, "INVALID_STEP_ID"):
            ledger.record("   ", invocation())
        with self.assertRaisesRegex(AgentContractError, "UNKNOWN_INVOCATION_STATUS:MYSTERY"):
            ledger.record("step-a", {"provider": "internal.fast", "status": "MYSTERY"})
        with self.assertRaisesRegex(AgentContractError, "MISSING_INVOCATION_STATUS"):
            ledger.record("step-a", {"provider": "internal.fast"})
        with self.assertRaisesRegex(AgentContractError, "MISSING_INVOCATION_PROVIDER"):
            ledger.record("step-a", {"status": "SUCCESS", "provider": "  "})
        with self.assertRaisesRegex(AgentContractError, "NEGATIVE_COST_VALUE:new_evidence"):
            ledger.record("step-a", invocation(), new_evidence=-1)
        with self.assertRaisesRegex(AgentContractError, "NEGATIVE_COST_VALUE:wall_seconds"):
            ledger.record("step-a", invocation(), wall_seconds=-0.5)
        with self.assertRaisesRegex(AgentContractError, "INVALID_COST_VALUE:tool_calls"):
            ledger.record("step-a", invocation(), tool_calls="two")
        self.assertEqual((), ledger.step_ids())

    def test_invalid_threshold_is_rejected(self) -> None:
        for bad in (0, -1, "2"):
            with self.subTest(threshold=bad):
                with self.assertRaises(AgentContractError):
                    CostLedger(low_value_loop_threshold=bad)
        self.assertEqual(2, DEFAULT_LOW_VALUE_LOOP_THRESHOLD)
        self.assertEqual(DEFAULT_LOW_VALUE_LOOP_THRESHOLD, CostLedger().low_value_loop_threshold)


class LowValueLoopTests(unittest.TestCase):
    def test_single_no_gain_execution_is_cost_without_gain_not_a_loop(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        self.assertEqual(1, ledger.cost_without_gain("step-a"))
        self.assertEqual(1, ledger.no_gain_streak("step-a"))
        self.assertFalse(ledger.is_low_value_loop("step-a"))
        self.assertEqual({}, ledger.low_value_loops())
        self.assertEqual((), ledger.low_value_loop_steps())
        self.assertEqual(0, ledger.step_cost("step-a").low_value_loops)

    def test_two_consecutive_no_gain_executions_mark_low_value_loop(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        ledger.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        self.assertEqual(2, ledger.cost_without_gain("step-a"))
        self.assertEqual(2, ledger.cost_without_gain())
        self.assertEqual({"step-a": 1}, ledger.low_value_loops())
        self.assertTrue(ledger.is_low_value_loop("step-a"))
        self.assertEqual(("step-a",), ledger.low_value_loop_steps())
        self.assertEqual(1, ledger.step_cost("step-a").low_value_loops)
        self.assertEqual(LOW_VALUE_LOOP, "LOW_VALUE_LOOP")

    def test_every_extra_no_gain_execution_records_another_loop_event(self) -> None:
        ledger = CostLedger()
        for _ in range(4):
            ledger.record("step-a", invocation(status="ERROR", tool_calls=1))
        self.assertEqual({"step-a": 3}, ledger.low_value_loops())
        self.assertEqual(4, ledger.cost_without_gain("step-a"))
        self.assertEqual(3, ledger.total_cost().low_value_loops)
        self.assertTrue(ledger.is_low_value_loop("step-a"))

    def test_evidence_artifact_state_and_ambiguity_are_all_gains(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(), new_evidence=1)
        ledger.record("step-a", invocation(), new_artifacts=1)
        ledger.record("step-a", invocation(), state_advanced=True)
        ledger.record("step-a", invocation(), ambiguity_reduced=True)
        self.assertEqual(0, ledger.cost_without_gain("step-a"))
        self.assertEqual({}, ledger.low_value_loops())
        self.assertFalse(ledger.is_low_value_loop("step-a"))

    def test_gain_between_no_gain_runs_prevents_a_false_loop(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation())
        ledger.record("step-a", invocation(), new_evidence=1)
        ledger.record("step-a", invocation())
        self.assertEqual(2, ledger.cost_without_gain("step-a"))
        self.assertEqual({}, ledger.low_value_loops())
        self.assertFalse(ledger.is_low_value_loop("step-a"))
        self.assertEqual(1, ledger.no_gain_streak("step-a"))

    def test_recovery_clears_the_predicate_and_keeps_the_history(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation())
        ledger.record("step-a", invocation())
        self.assertTrue(ledger.is_low_value_loop("step-a"))
        ledger.record("step-a", invocation(), new_evidence=1)
        self.assertFalse(ledger.is_low_value_loop("step-a"))
        self.assertEqual((), ledger.low_value_loop_steps())
        self.assertEqual({"step-a": 1}, ledger.low_value_loops())
        self.assertEqual(2, ledger.cost_without_gain("step-a"))

    def test_loops_are_tracked_per_step(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation())
        ledger.record("step-a", invocation())
        ledger.record("step-b", invocation())
        self.assertEqual({"step-a": 1}, ledger.low_value_loops())
        self.assertTrue(ledger.is_low_value_loop("step-a"))
        self.assertFalse(ledger.is_low_value_loop("step-b"))
        self.assertEqual(("step-a",), ledger.low_value_loop_steps())

    def test_threshold_is_configurable(self) -> None:
        strict = CostLedger(low_value_loop_threshold=1)
        strict.record("step-a", invocation())
        self.assertTrue(strict.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1}, strict.low_value_loops())

        patient = CostLedger(low_value_loop_threshold=3)
        patient.record("step-a", invocation())
        patient.record("step-a", invocation())
        self.assertFalse(patient.is_low_value_loop("step-a"))
        self.assertEqual({}, patient.low_value_loops())
        self.assertEqual(2, patient.cost_without_gain("step-a"))
        patient.record("step-a", invocation())
        self.assertTrue(patient.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1}, patient.low_value_loops())


class ExecutorCallShapeTests(unittest.TestCase):
    """Pin the keyword contract the executor already calls the ledger with.

    ``runtime.AgentRuntime._execute_step`` records like this:

        ledger.record(
            step.step_id, result,
            new_evidence=len(result.evidence) if verified else 0,
            new_artifacts=len(result.artifacts) if verified else 0,
            state_advanced=decision == "CONTINUE",
        )

    An attempt the verifier rejects contributes no evidence and no artifact, so
    two rejected attempts in a row are a LOW_VALUE_LOOP even though the provider
    did return evidence it was not allowed to bank.
    """

    def test_rejected_attempts_are_a_low_value_loop(self) -> None:
        ledger = CostLedger()
        rejected = invocation(
            status="PARTIAL",
            tool_calls=3,
            wall_seconds=2.0,
            evidence=({"id": "ev-1"},),
            artifacts=("out/x.json",),
        )
        for _ in range(2):
            ledger.record(
                "step-a",
                rejected,
                new_evidence=0,
                new_artifacts=0,
                state_advanced=False,
            )
        step = ledger.step_cost("step-a")
        self.assertEqual(2, step.invocations)
        self.assertEqual(6, step.tool_calls)
        self.assertEqual(4.0, step.wall_seconds)
        self.assertEqual(0, step.evidence)
        self.assertEqual(0, step.artifacts)
        self.assertTrue(ledger.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1}, ledger.low_value_loops())

    def test_verified_attempt_clears_the_loop(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(), new_evidence=0, new_artifacts=0, state_advanced=False)
        ledger.record("step-a", invocation(), new_evidence=0, new_artifacts=0, state_advanced=False)
        self.assertTrue(ledger.is_low_value_loop("step-a"))
        ledger.record(
            "step-a",
            invocation(evidence=({"id": "ev-2"},), artifacts=("out/y.json",)),
            new_evidence=1,
            new_artifacts=1,
            state_advanced=True,
        )
        self.assertFalse(ledger.is_low_value_loop("step-a"))
        step = ledger.step_cost("step-a")
        self.assertEqual(1, step.evidence)
        self.assertEqual(1, step.artifacts)
        self.assertEqual(2, ledger.cost_without_gain("step-a"))


class BudgetVerdictTests(unittest.TestCase):
    def test_budget_within_limits_is_allowed(self) -> None:
        ledger = populated_ledger()
        # every ceiling is one unit above what the ledger spent (2 steps, 3
        # invocations, 5 tool calls, 2 retries, 12.5 s), so this is genuinely
        # "within limits" and still guards the boundary from the other side
        verdict = ledger.check_budget(
            Budget(
                max_steps=3,
                max_invocations=4,
                max_tool_calls=6,
                max_total_retries=3,
                max_wall_seconds=12.6,
            )
        )
        self.assertIsInstance(verdict, BudgetVerdict)
        self.assertTrue(verdict.allowed)
        self.assertEqual(BUDGET_OK, verdict.reason)
        self.assertEqual((), verdict.exceeded)
        self.assertEqual(
            {"allowed": True, "reason": "BUDGET_OK", "exceeded": []}, verdict.to_dict()
        )

    def test_unconstrained_budget_is_allowed(self) -> None:
        verdict = populated_ledger().check_budget(Budget())
        self.assertTrue(verdict.allowed)
        self.assertEqual((), verdict.exceeded)

    def test_reaching_a_ceiling_spends_it_and_blocks_the_next_action(self) -> None:
        """A ceiling of ``N`` may not buy ``N + 1`` actions.

        Regression: a breach was declared only when usage was *strictly above* the
        ceiling, so ``max_invocations=1`` let the runtime make two provider calls,
        while ``max_steps`` (checked by the runtime itself) was exact.  The same
        word meant two different things depending on the dimension.
        """

        ledger = populated_ledger()
        self.assertEqual(3, ledger.total_cost().invocations)
        self.assertFalse(ledger.check_budget(Budget(max_invocations=3)).allowed)
        self.assertEqual(("max_invocations",),
                         ledger.check_budget(Budget(max_invocations=3)).exceeded)
        self.assertTrue(ledger.check_budget(Budget(max_invocations=4)).allowed)
        self.assertFalse(ledger.check_budget(Budget(max_steps=2)).allowed)
        self.assertTrue(ledger.check_budget(Budget(max_steps=3)).allowed)

    def test_a_zero_ceiling_allows_nothing(self) -> None:
        ledger = CostLedger()
        verdict = ledger.check_budget(Budget(max_invocations=0))
        self.assertFalse(verdict.allowed)
        self.assertEqual("BUDGET_EXCEEDED:max_invocations", verdict.reason)

    def test_float_wall_seconds_at_the_ceiling_is_a_breach(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(wall_seconds=0.1))
        ledger.record("step-a", invocation(wall_seconds=0.2))
        self.assertFalse(ledger.check_budget(Budget(max_wall_seconds=0.3)).allowed)
        self.assertTrue(ledger.check_budget(Budget(max_wall_seconds=0.3000001)).allowed)

    def test_each_dimension_reports_its_own_reason_code(self) -> None:
        cases: dict[str, float] = {
            "max_steps": 1,
            "max_invocations": 2,
            "max_tool_calls": 4,
            "max_total_retries": 1,
            "max_wall_seconds": 12.0,
        }
        for dimension, limit in cases.items():
            with self.subTest(dimension=dimension):
                verdict = populated_ledger().check_budget(Budget(**{dimension: limit}))
                self.assertFalse(verdict.allowed)
                self.assertEqual(f"BUDGET_EXCEEDED:{dimension}", verdict.reason)
                self.assertEqual((dimension,), verdict.exceeded)

    def test_all_dimensions_report_in_fixed_order(self) -> None:
        verdict = populated_ledger().check_budget(
            Budget(
                max_steps=1,
                max_invocations=1,
                max_tool_calls=1,
                max_total_retries=0,
                max_wall_seconds=1.0,
            )
        )
        self.assertFalse(verdict.allowed)
        self.assertEqual(BUDGET_DIMENSIONS, verdict.exceeded)
        self.assertEqual("BUDGET_EXCEEDED:max_steps", verdict.reason)

    def test_mapping_budget_is_accepted_and_bad_budget_is_refused(self) -> None:
        ledger = populated_ledger()
        verdict = ledger.check_budget({"max_invocations": 2})
        self.assertEqual("BUDGET_EXCEEDED:max_invocations", verdict.reason)
        with self.assertRaisesRegex(AgentContractError, "INVALID_BUDGET:str"):
            ledger.check_budget("max_invocations=2")  # type: ignore[arg-type]
        with self.assertRaisesRegex(AgentContractError, "INVALID_BUDGET_LIMIT:max_steps"):
            ledger.check_budget(Budget(max_steps="3"))  # type: ignore[arg-type]
        with self.assertRaisesRegex(AgentContractError, "NEGATIVE_BUDGET_LIMIT:max_tool_calls"):
            ledger.check_budget(Budget(max_tool_calls=-1))
        with self.assertRaisesRegex(AgentContractError, "INVALID_BUDGET_LIMIT:max_wall_seconds"):
            ledger.check_budget(Budget(max_wall_seconds=float("inf")))


class ReportContractTests(unittest.TestCase):
    def test_report_has_a_stable_json_serializable_shape(self) -> None:
        ledger = populated_ledger()
        report = ledger.report(budget=Budget(max_invocations=100))
        self.assertEqual(REPORT_FIELDS, set(report))
        self.assertEqual(cost_module.REPORT_SCHEMA_VERSION, report["schema_version"])
        self.assertIs(True, report["estimated"])
        self.assertEqual(DEFAULT_LOW_VALUE_LOOP_THRESHOLD, report["low_value_loop_threshold"])

        self.assertEqual(TOTAL_FIELDS, set(report["totals"]))
        self.assertEqual(
            {
                "steps": 2,
                "invocations": 3,
                "tool_calls": 5,
                "retries": 2,
                "wall_seconds": 12.5,
                "artifacts": 1,
                "evidence": 2,
                "cost_without_gain": 0,
                "low_value_loops": 0,
            },
            report["totals"],
        )
        self.assertEqual(["external.slow", "internal.fast"], report["providers"])
        self.assertEqual(["step-a", "step-b"], sorted(report["steps"]))
        for step_id, step in report["steps"].items():
            with self.subTest(step=step_id):
                self.assertEqual(
                    STEP_COST_FIELDS
                    | {"cost_without_gain", "no_gain_streak", "low_value_loop"},
                    set(step),
                )
                self.assertIs(True, step["estimated"])
        self.assertEqual({}, report["low_value_loops"])
        self.assertEqual([], report["low_value_loop_steps"])
        self.assertEqual(
            {"allowed": True, "reason": "BUDGET_OK", "exceeded": []}, report["budget"]
        )

        encoded = json.dumps(report, ensure_ascii=False, sort_keys=True)
        self.assertEqual(report, json.loads(encoded))

    def test_report_without_a_budget_keeps_the_same_shape(self) -> None:
        report = populated_ledger().report()
        self.assertEqual(REPORT_FIELDS, set(report))
        self.assertIsNone(report["budget"])
        self.assertEqual(report, json.loads(json.dumps(report)))

    def test_report_without_a_budget_reports_a_breach_verdict_when_asked(self) -> None:
        ledger = populated_ledger()
        report = ledger.report(Budget(max_total_retries=1))
        assert report["budget"] is not None
        self.assertFalse(report["budget"]["allowed"])
        self.assertEqual("BUDGET_EXCEEDED:max_total_retries", report["budget"]["reason"])
        self.assertEqual(["max_total_retries"], report["budget"]["exceeded"])

    def test_report_exposes_loop_state_per_step(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(tool_calls=2, wall_seconds=1.0))
        ledger.record("step-a", invocation(tool_calls=2, wall_seconds=1.0))
        ledger.record("step-b", invocation(), new_evidence=1)
        report = ledger.report()
        self.assertEqual({"step-a": 1}, report["low_value_loops"])
        self.assertEqual(["step-a"], report["low_value_loop_steps"])
        self.assertEqual(2, report["totals"]["cost_without_gain"])
        self.assertEqual(1, report["totals"]["low_value_loops"])
        step_a = report["steps"]["step-a"]
        self.assertEqual(2, step_a["cost_without_gain"])
        self.assertEqual(2, step_a["no_gain_streak"])
        self.assertIs(True, step_a["low_value_loop"])
        self.assertEqual(1, step_a["low_value_loops"])
        step_b = report["steps"]["step-b"]
        self.assertIs(False, step_b["low_value_loop"])
        self.assertEqual(0, step_b["cost_without_gain"])
        self.assertEqual(report, json.loads(json.dumps(report, sort_keys=True)))

    def test_step_rows_extend_the_step_cost_contract(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(tool_calls=1, wall_seconds=0.5), new_evidence=1)
        row = ledger.report()["steps"]["step-a"]
        extra = {"cost_without_gain", "no_gain_streak", "low_value_loop"}
        self.assertEqual(set(StepCost().to_dict()), set(row) - extra)
        self.assertEqual(1, row["tool_calls"])
        self.assertEqual(0.5, row["wall_seconds"])
        self.assertEqual(1, row["evidence"])
        self.assertEqual(1, row["invocations"])


def resumed_fixture() -> CostLedger:
    """A ledger covering every state a resume has to restore.

    ``step-a`` burned two no-gain attempts (a LOW_VALUE_LOOP), recovered by
    producing an artifact, and switched provider; ``step-b`` is healthy;
    ``step-c`` is still looping.
    """

    ledger = CostLedger()
    ledger.record("step-a", invocation(tool_calls=2, wall_seconds=1.5), new_evidence=1, retries=1)
    ledger.record("step-a", invocation(status="ERROR", tool_calls=1, wall_seconds=0.25))
    ledger.record("step-a", invocation(status="ERROR", tool_calls=1, wall_seconds=0.25))
    ledger.record(
        "step-a",
        invocation("external.slow", tool_calls=3, wall_seconds=2.0),
        new_artifacts=1,
        state_advanced=True,
    )
    ledger.record("step-b", invocation(), new_evidence=2)
    ledger.record("step-c", invocation(status="TIMEOUT", tool_calls=4, wall_seconds=0.5))
    ledger.record("step-c", invocation(status="TIMEOUT", tool_calls=4, wall_seconds=0.5))
    return ledger


def json_copy(payload: Any) -> Any:
    """A deep copy through JSON, i.e. exactly what a checkpoint round trip does."""

    return json.loads(json.dumps(payload, sort_keys=True))


class ResumeFromReportTests(unittest.TestCase):
    def test_report_round_trip_restores_every_field(self) -> None:
        ledger = resumed_fixture()
        budget = Budget(max_invocations=50, max_wall_seconds=100.0)
        report = ledger.report(budget=budget)
        restored = CostLedger.from_report(json_copy(report))

        self.assertEqual(report, restored.report(budget=budget))
        self.assertEqual(ledger.report(), restored.report())
        self.assertEqual(ledger.low_value_loop_threshold, restored.low_value_loop_threshold)
        self.assertEqual(ledger.step_ids(), restored.step_ids())
        self.assertEqual(ledger.total_cost().to_dict(), restored.total_cost().to_dict())
        self.assertEqual(ledger.cost_without_gain(), restored.cost_without_gain())
        self.assertEqual(ledger.low_value_loops(), restored.low_value_loops())
        self.assertEqual(ledger.low_value_loop_steps(), restored.low_value_loop_steps())
        for step in ledger.step_ids():
            with self.subTest(step=step):
                self.assertEqual(
                    ledger.step_cost(step).to_dict(), restored.step_cost(step).to_dict()
                )
                self.assertEqual(
                    ledger.cost_without_gain(step), restored.cost_without_gain(step)
                )
                self.assertEqual(ledger.no_gain_streak(step), restored.no_gain_streak(step))
                self.assertEqual(
                    ledger.is_low_value_loop(step), restored.is_low_value_loop(step)
                )

    def test_round_trip_survives_a_json_checkpoint_file(self) -> None:
        ledger = resumed_fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cost-report.json"
            write_json(path, ledger.report())
            restored = CostLedger.from_report(read_json(path))
        self.assertEqual(ledger.report(), restored.report())
        self.assertEqual({"step-a": 1, "step-c": 1}, restored.low_value_loops())
        self.assertEqual(("step-c",), restored.low_value_loop_steps())

    def test_resumed_ledger_keeps_counting_instead_of_restarting(self) -> None:
        ledger = CostLedger()
        ledger.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        self.assertEqual(1, ledger.no_gain_streak("step-a"))
        resumed = CostLedger.from_report(json_copy(ledger.report()))

        resumed.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        self.assertTrue(resumed.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1}, resumed.low_value_loops())
        self.assertEqual(2, resumed.cost_without_gain())
        self.assertEqual(2, resumed.cost_without_gain("step-a"))
        self.assertEqual(2, resumed.no_gain_streak("step-a"))
        self.assertEqual(2, resumed.step_cost("step-a").invocations)
        self.assertEqual(2.0, resumed.step_cost("step-a").wall_seconds)
        self.assertEqual(2, resumed.total_cost().invocations)
        self.assertEqual((), resumed.check_budget(Budget(max_invocations=3)).exceeded)
        self.assertEqual(
            "BUDGET_EXCEEDED:max_invocations",
            resumed.check_budget(Budget(max_invocations=2)).reason,
        )

        fresh = CostLedger()  # the same single execution, without the checkpoint
        fresh.record("step-a", invocation(tool_calls=1, wall_seconds=1.0))
        self.assertFalse(fresh.is_low_value_loop("step-a"))
        self.assertEqual(1, fresh.no_gain_streak("step-a"))

    def test_resumed_loop_history_and_recovery_are_preserved(self) -> None:
        resumed = CostLedger.from_report(json_copy(resumed_fixture().report()))
        step_a = resumed.step_cost("step-a")
        self.assertEqual(4, step_a.invocations)
        self.assertEqual(1, step_a.low_value_loops)
        self.assertEqual(1, step_a.evidence)
        self.assertEqual(1, step_a.artifacts)
        self.assertEqual(0, resumed.no_gain_streak("step-a"))
        self.assertFalse(resumed.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1, "step-c": 1}, resumed.low_value_loops())
        self.assertEqual(2, resumed.cost_without_gain("step-a"))
        self.assertEqual(2, resumed.cost_without_gain("step-c"))
        self.assertEqual(4, resumed.cost_without_gain())
        self.assertEqual(("step-c",), resumed.low_value_loop_steps())
        # one more no-gain execution on the recovered step starts a fresh streak
        resumed.record("step-a", invocation(tool_calls=1))
        self.assertFalse(resumed.is_low_value_loop("step-a"))
        resumed.record("step-a", invocation(tool_calls=1))
        self.assertTrue(resumed.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 2, "step-c": 1}, resumed.low_value_loops())
        self.assertEqual(6, resumed.cost_without_gain())

    def test_empty_report_round_trips(self) -> None:
        ledger = CostLedger()
        restored = CostLedger.from_report(ledger.report())
        self.assertEqual(ledger.report(), restored.report())
        self.assertEqual((), restored.step_ids())

    def test_non_mapping_payloads_are_refused(self) -> None:
        for bad in ([], "cost", 3, None, ("steps",)):
            with self.subTest(payload=bad):
                with self.assertRaisesRegex(AgentContractError, "INVALID_COST_REPORT:"):
                    CostLedger.from_report(bad)  # type: ignore[arg-type]

    def test_missing_fields_are_refused(self) -> None:
        report = resumed_fixture().report()
        for field in REQUIRED_REPORT_FIELDS:
            with self.subTest(field=field):
                payload = json_copy(report)
                payload.pop(field)
                with self.assertRaisesRegex(
                    AgentContractError, f"MISSING_COST_REPORT_FIELD:{field}"
                ):
                    CostLedger.from_report(payload)

    def test_missing_step_row_field_is_refused(self) -> None:
        for field in ("invocations", "providers", "tool_calls", "retries", "wall_seconds",
                      "artifacts", "evidence", "estimated", "low_value_loops",
                      "cost_without_gain", "no_gain_streak", "low_value_loop"):
            with self.subTest(field=field):
                payload = json_copy(resumed_fixture().report())
                payload["steps"]["step-c"].pop(field)
                with self.assertRaisesRegex(
                    AgentContractError, f"MISSING_COST_REPORT_FIELD:steps.step-c.{field}"
                ):
                    CostLedger.from_report(payload)

    def test_unknown_schema_version_is_refused(self) -> None:
        for version in (0, 2, 99, "1", None, True):
            with self.subTest(version=version):
                payload = json_copy(resumed_fixture().report())
                payload["schema_version"] = version
                with self.assertRaisesRegex(
                    AgentContractError, "UNSUPPORTED_COST_REPORT_VERSION:"
                ):
                    CostLedger.from_report(payload)
        self.assertEqual(REPORT_SCHEMA_VERSION, resumed_fixture().report()["schema_version"])

    def test_wrongly_typed_sections_are_refused(self) -> None:
        payload = json_copy(resumed_fixture().report())
        payload["totals"] = []
        with self.assertRaisesRegex(AgentContractError, "INVALID_COST_REPORT:totals"):
            CostLedger.from_report(payload)
        payload = json_copy(resumed_fixture().report())
        payload["steps"] = "step-c"
        with self.assertRaisesRegex(AgentContractError, "INVALID_COST_REPORT:steps"):
            CostLedger.from_report(payload)
        payload = json_copy(resumed_fixture().report())
        payload["providers"] = "internal.fast"
        with self.assertRaisesRegex(AgentContractError, "INVALID_COST_REPORT:providers"):
            CostLedger.from_report(payload)
        payload = json_copy(resumed_fixture().report())
        payload["low_value_loop_steps"] = {"step-c": 1}
        with self.assertRaisesRegex(AgentContractError, "INVALID_COST_REPORT:low_value_loop_steps"):
            CostLedger.from_report(payload)

    def test_threshold_is_restored_so_resumed_detection_keeps_its_sensitivity(self) -> None:
        patient = CostLedger(low_value_loop_threshold=3)
        patient.record("step-a", invocation())
        patient.record("step-a", invocation())
        restored = CostLedger.from_report(json_copy(patient.report()))
        self.assertEqual(3, restored.low_value_loop_threshold)
        self.assertFalse(restored.is_low_value_loop("step-a"))
        restored.record("step-a", invocation())
        self.assertTrue(restored.is_low_value_loop("step-a"))
        self.assertEqual({"step-a": 1}, restored.low_value_loops())
        for bad in (0, -1, "3", None):
            with self.subTest(threshold=bad):
                payload = json_copy(patient.report())
                payload["low_value_loop_threshold"] = bad
                with self.assertRaises(AgentContractError):
                    CostLedger.from_report(payload)

    def test_inconsistent_payloads_are_refused(self) -> None:
        def bump_totals(field: str, value: Any) -> Any:
            return lambda payload: payload["totals"].__setitem__(field, value)

        cases: list[tuple[str, Any, str]] = [
            ("totals.invocations", bump_totals("invocations", 8), "totals.invocations"),
            ("totals.tool_calls", bump_totals("tool_calls", 0), "totals.tool_calls"),
            ("totals.retries", bump_totals("retries", 7), "totals.retries"),
            ("totals.artifacts", bump_totals("artifacts", 0), "totals.artifacts"),
            ("totals.evidence", bump_totals("evidence", 0), "totals.evidence"),
            ("totals.low_value_loops", bump_totals("low_value_loops", 0), "totals.low_value_loops"),
            ("totals.cost_without_gain",
             bump_totals("cost_without_gain", 0), "totals.cost_without_gain"),
            ("totals.steps", bump_totals("steps", 1), "totals.steps"),
            ("totals.wall_seconds", bump_totals("wall_seconds", 999.0), "totals.wall_seconds"),
            ("providers",
             lambda payload: payload.__setitem__("providers", ["ghost.provider"]), "providers"),
            ("low_value_loops",
             lambda payload: payload.__setitem__("low_value_loops", {}), "low_value_loops"),
            ("low_value_loop_steps",
             lambda payload: payload.__setitem__("low_value_loop_steps", ["step-a"]),
             "low_value_loop_steps"),
            ("steps.step-a.providers",
             lambda payload: payload["steps"]["step-a"].__setitem__("providers", []),
             "steps.step-a.providers"),
            ("steps.step-a.low_value_loop",
             lambda payload: payload["steps"]["step-a"].__setitem__("low_value_loop", True),
             "steps.step-a.low_value_loop"),
            ("steps.step-a.no_gain_streak",
             lambda payload: payload["steps"]["step-a"].__setitem__("no_gain_streak", 9),
             "steps.step-a.low_value_loop"),
            ("steps.step-c.cost_without_gain",
             lambda payload: payload["steps"]["step-c"].__setitem__("cost_without_gain", 1),
             "steps.step-c.cost_without_gain"),
            ("steps.step-c.low_value_loops",
             lambda payload: payload["steps"]["step-c"].__setitem__("low_value_loops", 0),
             "steps.step-c.low_value_loops"),
            ("steps.step-a.cost_without_gain",
             lambda payload: payload["steps"]["step-a"].__setitem__("cost_without_gain", 99),
             "totals.cost_without_gain"),
            ("steps.step-a.low_value_loops",
             lambda payload: payload["steps"]["step-a"].__setitem__("low_value_loops", 0),
             "totals.low_value_loops"),
        ]
        for label, damage, expected in cases:
            with self.subTest(damage=label, expected=expected):
                payload = json_copy(resumed_fixture().report())
                damage(payload)
                with self.assertRaisesRegex(
                    AgentContractError, f"INCONSISTENT_COST_REPORT:{expected}"
                ):
                    CostLedger.from_report(payload)

    def test_zeroed_payload_is_never_silently_accepted(self) -> None:
        """The failure mode this API exists for: a resume that restarts at zero."""

        report = json_copy(resumed_fixture().report())
        for field in ("invocations", "tool_calls", "retries", "artifacts", "evidence",
                      "cost_without_gain", "low_value_loops", "wall_seconds"):
            with self.subTest(field=field):
                payload = json_copy(report)
                payload["totals"][field] = 0
                with self.assertRaises(AgentContractError):
                    CostLedger.from_report(payload)
        payload = json_copy(report)
        payload["steps"] = {}
        with self.assertRaises(AgentContractError):
            CostLedger.from_report(payload)


if __name__ == "__main__":
    unittest.main()
