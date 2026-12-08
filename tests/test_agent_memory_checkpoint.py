"""Phase 3 working-memory and checkpoint/resume contract.

These tests exercise :mod:`cumcm_lab.agent.memory` as the runtime uses it:
append-only history, "do not repeat what already failed", and a checkpoint that a
*new* memory object can be rebuilt from without any state drifting.

New-process semantics are simulated the way the task requires: the checkpoint is
written to disk, the bytes are read back by ``RunMemory.resume`` into a brand-new
object, and the two objects are then compared item by item (no fork, no reload of
the Python process).  Corruption cases assert a stable failure code — a broken or
incomplete checkpoint is never silently accepted.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any, Iterable, Mapping

from cumcm_lab.agent.memory import (
    ARTIFACT_REFERENCE_DRIFT,
    ARTIFACT_SET_DRIFT,
    ARTIFACT_UNREADABLE,
    CHECKPOINT_ID_DRIFT,
    CHECKPOINT_INVALID,
    CHECKPOINT_REQUIRED_KEYS,
    DUPLICATE_RECORD,
    EVIDENCE_FILE_MISSING,
    EVIDENCE_FINGERPRINT_MISMATCH,
    EVIDENCE_HASH_DRIFT,
    EVIDENCE_SET_DRIFT,
    EVIDENCE_SIZE_DRIFT,
    EVIDENCE_UNREADABLE,
    FAILED_ATTEMPT_DRIFT,
    GOAL_ALREADY_SET,
    GOAL_MISMATCH,
    INDEX_OUT_OF_RANGE,
    MEMORY_SCHEMA_VERSION,
    MemoryContractError,
    PLAN_STATE_DRIFT,
    REVISION_OUT_OF_ORDER,
    UNKNOWN_DECISION,
    UNKNOWN_INVOCATION_STATUS,
    UNKNOWN_RUN_STATE,
    UNKNOWN_STEP,
    UNKNOWN_STEP_STATUS,
    UNRESOLVED_ISSUE_DRIFT,
    RunMemory,
    load_checkpoint,
)
from cumcm_lab.agent.types import Goal, InvocationResult, Observation, Plan, PlanStep

GOAL_STATEMENT = "explain the observed imbalance and deliver a verified figure"
EVIDENCE_BYTES = b'{"value": 1}\n'
ARTIFACT_BYTES = b"figure-bytes\n"


def _scratch_directory() -> tempfile.TemporaryDirectory:
    """A temporary directory, under ``CUMCM_PHASE3_TMP_DIR`` when it is set."""

    root = Path(os.environ.get("CUMCM_PHASE3_TMP_DIR") or tempfile.gettempdir())
    root.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=root, prefix="phase3-memory-")


def _goal() -> Goal:
    return Goal(
        goal_id="G1",
        statement=GOAL_STATEMENT,
        question_id="Q1",
        required_capabilities=("solve", "figure"),
        success_criteria=("verified figure",),
    )


def _plan(
    revision: int = 1,
    *,
    statuses: Mapping[str, str] | None = None,
    with_replacement_step: bool = False,
    created_reason: str | None = None,
) -> Plan:
    marks = dict(statuses or {})
    steps = {
        "S1": PlanStep(
            step_id="S1",
            objective="solve the model",
            capability="solve",
            status=marks.get("S1", "PENDING"),
        ),
        "S2": PlanStep(
            step_id="S2",
            objective="render the figure",
            capability="figure",
            dependencies=("S1",),
            status=marks.get("S2", "PENDING"),
        ),
    }
    if with_replacement_step:
        steps["S3"] = PlanStep(
            step_id="S3",
            objective="render the figure with the fallback renderer",
            capability="figure",
            dependencies=("S1",),
            status=marks.get("S3", "PENDING"),
        )
    return Plan(
        plan_id="P1",
        goal_id="G1",
        steps=steps,
        revision=revision,
        parent_revision=None if revision == 1 else revision - 1,
        created_reason=created_reason
        or ("initial plan" if revision == 1 else "replan after provider failure"),
    )


def _observation(
    observation_id: str,
    step_id: str = "S1",
    *,
    status: str = "SUCCESS",
    verified: bool = True,
    decision: str = "CONTINUE",
    capability: str = "solve",
    provider: str = "local",
    attempt: int = 1,
    evidence_ids: Iterable[str] = (),
    error: str | None = None,
) -> Observation:
    return Observation(
        observation_id=observation_id,
        step_id=step_id,
        invocation_id=f"INV-{observation_id}",
        provider=provider,
        capability=capability,
        status=status,
        verified=verified,
        decision=decision,
        rationale=f"{capability} returned {status}",
        attempt=attempt,
        evidence_ids=tuple(evidence_ids),
        error=error,
        created_at="2026-01-01T00:00:00+00:00",
    )


def _step_statuses(plan: Plan | None) -> dict[str, str]:
    assert plan is not None
    return {step_id: step.status for step_id, step in plan.steps.items()}


class MemoryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = _scratch_directory()
        self.root = Path(self._temporary.name)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def write_file(self, relative: str, content: bytes) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def write_payload(self, name: str, payload: Any) -> Path:
        path = self.root / name
        path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return path

    def populated_memory(self) -> RunMemory:
        """One run that planned, produced evidence, passed S1 and failed S2."""

        memory = RunMemory(_goal(), run_id="run-0001")
        memory.record_run_state("PLANNING", "goal accepted")
        memory.record_run_state("READY", "plan ready")
        memory.add_plan_revision(_plan())

        evidence = self.write_file("evidence/result.json", EVIDENCE_BYTES)
        memory.index_evidence("EV-1", evidence, source="solver", verified=True)
        memory.add_observation(_observation("OBS-1", evidence_ids=("EV-1",)))
        memory.add_decision("S1", "CONTINUE", "solver returned verified output")
        memory.set_step_status(
            "S1", "PASSED", rationale="verified by provider status", attempts=1
        )
        memory.record_provider_result(
            InvocationResult(
                invocation_id="INV-OBS-1",
                provider="local",
                capability="solve",
                status="SUCCESS",
                evidence=({"evidence_id": "EV-1"},),
                artifacts=(),
            ),
            step_id="S1",
        )

        artifact = self.write_file("artifacts/figure.png", ARTIFACT_BYTES)
        memory.add_artifact(artifact, artifact_id="ART-1", step_id="S2", kind="figure")
        memory.add_assumption(
            "measurement error is independent across samples", step_id="S1", source="statement"
        )
        memory.add_unresolved_issue("figure style is not frozen yet", step_id="S2")

        memory.record_failure("S2", "figure", "remote", "TIMEOUT", error="provider timeout")
        memory.add_decision("S2", "SWITCH_PROVIDER", "remote figure provider timed out")
        memory.record_run_state("RUNNING", "executing S2 with the local renderer")
        return memory


class AppendOnlyTests(MemoryTestCase):
    def test_duplicate_record_keys_are_refused(self) -> None:
        memory = self.populated_memory()

        with self.assertRaises(MemoryContractError) as context:
            memory.add_observation(_observation("OBS-1", evidence_ids=("EV-1",)))
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_decision("S1", "CONTINUE", "replayed", decision_id="D-0001")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.record_failure(
                "S2", "figure", "remote", "TIMEOUT", error="provider timeout", attempt=1
            )
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.index_evidence("EV-1", self.root / "evidence" / "result.json")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_artifact(
                self.root / "artifacts" / "figure.png", artifact_id="ART-1", kind="figure"
            )
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_plan_revision(_plan())
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_assumption("x", assumption_id="A-0001")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_unresolved_issue("y", issue_id="U-0001")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        # Nothing was appended by any of the refused calls.
        self.assertEqual(len(memory.observations), 1)
        self.assertEqual(len(memory.decisions), 2)
        self.assertEqual(len(memory.failed_attempts), 1)
        self.assertEqual(list(memory.evidence_index), ["EV-1"])
        self.assertEqual(len(memory.artifacts), 1)
        self.assertEqual(len(memory.plans), 1)

    def test_replan_keeps_earlier_revisions_and_refuses_going_backwards(self) -> None:
        memory = self.populated_memory()

        # Revision 1 is already recorded: writing it again is a duplicate, and an
        # unseen-but-lower revision is out of order.  Neither may replace history.
        with self.assertRaises(MemoryContractError) as context:
            memory.add_plan_revision(_plan())
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_plan_revision(_plan(revision=0))
        self.assertEqual(context.exception.code, REVISION_OUT_OF_ORDER)
        self.assertEqual([entry["revision"] for entry in memory.plans], [1])

        memory.add_plan_revision(
            _plan(revision=2, statuses={"S1": "PASSED"}, with_replacement_step=True),
            reason="figure provider unavailable, added fallback step",
        )

        self.assertEqual([entry["revision"] for entry in memory.plans], [1, 2])
        self.assertEqual(memory.plans[0]["created_reason"], "initial plan")
        self.assertEqual(
            memory.plans[1]["created_reason"],
            "figure provider unavailable, added fallback step",
        )
        self.assertEqual(memory.current_plan().revision, 2)
        self.assertIn("S3", memory.current_plan().steps)

        older = memory.plan_revision(1)
        self.assertEqual(_step_statuses(older), {"S1": "PENDING", "S2": "PENDING"})
        self.assertNotIn("S3", older.steps)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_plan_revision(_plan(revision=2, with_replacement_step=True))
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        self.assertEqual([entry["revision"] for entry in memory.plans], [1, 2])

    def test_written_records_cannot_be_overwritten_through_accessors(self) -> None:
        memory = self.populated_memory()

        decisions = memory.decisions
        decisions[0]["rationale"] = "rewritten by a caller"
        self.assertNotEqual(memory.decisions[0]["rationale"], "rewritten by a caller")

        evidence = memory.evidence_index
        evidence["EV-1"]["sha256"] = "0" * 64
        self.assertNotEqual(memory.evidence_index["EV-1"]["sha256"], "0" * 64)

        failures = memory.failed_attempts
        failures[0]["status"] = "SUCCESS"
        self.assertEqual(memory.failed_attempts[0]["status"], "TIMEOUT")

        artifacts = memory.artifacts
        artifacts[0]["path"] = "elsewhere.png"
        self.assertNotEqual(memory.artifacts[0]["path"], "elsewhere.png")

        plans = memory.plans
        plans[0]["steps"]["S1"]["status"] = "CANCELLED"
        self.assertEqual(memory.plans[0]["steps"]["S1"]["status"], "PENDING")

        with self.assertRaises(dataclasses.FrozenInstanceError):
            memory.observations[0].status = "FAILED"  # type: ignore[misc]

    def test_no_method_edits_or_removes_history(self) -> None:
        forbidden_prefixes = ("update", "remove", "delete", "overwrite", "replace", "clear", "pop")
        offenders = sorted(
            name
            for name in dir(RunMemory)
            if not name.startswith("_") and name.split("_")[0] in forbidden_prefixes
        )
        self.assertEqual(offenders, [])
        self.assertTrue(inspect.isfunction(RunMemory.add_observation))
        # The current plan is the only mutable state, and it moves one step at a time.
        self.assertTrue(inspect.isfunction(RunMemory.set_step_status))


class FailureAndQueryTests(MemoryTestCase):
    def test_has_failed_before_matches_capability_and_provider(self) -> None:
        memory = self.populated_memory()

        self.assertTrue(memory.has_failed_before("figure", "remote"))
        self.assertTrue(memory.has_failed_before("figure"))
        self.assertFalse(memory.has_failed_before("figure", "local"))
        self.assertFalse(memory.has_failed_before("solve", "local"))

        memory.record_failure("S2", "figure", "local", "ERROR", error="renderer crashed")
        self.assertTrue(memory.has_failed_before("figure", "local"))
        self.assertEqual([item["attempt"] for item in memory.failed_attempts_for("S2")], [1, 2])
        self.assertEqual(memory.failed_attempts_for("S1"), [])

    def test_a_new_outcome_on_a_reused_attempt_slot_is_appended_not_refused(self) -> None:
        """A replan restarts a step's attempt counter; the second failure is real."""

        memory = self.populated_memory()
        memory.add_plan_revision(_plan(revision=2, statuses={"S1": "PASSED"}), reason="replan")
        appended = memory.record_failure(
            "S2", "figure", "remote", "ERROR", error="renderer crashed", attempt=1
        )
        self.assertEqual(appended["attempt"], 1)
        outcomes = [
            (item["attempt"], item["status"], item["error"])
            for item in memory.failed_attempts_for("S2")
        ]
        self.assertEqual(
            outcomes, [(1, "TIMEOUT", "provider timeout"), (1, "ERROR", "renderer crashed")]
        )
        self.assertTrue(memory.has_failed_before("figure", "remote"))

        with self.assertRaises(MemoryContractError) as context:
            memory.record_failure(
                "S2", "figure", "remote", "ERROR", error="renderer crashed", attempt=1
            )
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)
        self.assertEqual(len(memory.failed_attempts_for("S2")), 2)

    def test_passed_step_requires_a_verified_success_observation(self) -> None:
        memory = RunMemory(_goal(), run_id="run-pass")
        memory.add_plan_revision(_plan())
        memory.set_step_status("S1", "PASSED")

        self.assertEqual(memory.plan_passed_step_ids(), {"S1"})
        self.assertEqual(memory.passed_step_ids(), set())

        memory.add_observation(_observation("OBS-1", verified=False))
        self.assertEqual(memory.passed_step_ids(), set())

        memory.add_observation(_observation("OBS-2", status="PARTIAL", verified=True))
        self.assertEqual(memory.passed_step_ids(), set())

        memory.add_observation(_observation("OBS-3", verified=True))
        self.assertEqual(memory.passed_step_ids(), {"S1"})

    def test_verified_evidence_and_evidence_gain_since_cursor(self) -> None:
        memory = self.populated_memory()
        second = self.write_file("evidence/extra.json", b'{"value": 2}\n')
        memory.index_evidence("EV-2", second, source="solver")

        self.assertEqual(list(memory.verified_evidence()), ["EV-1"])
        self.assertEqual(memory.evidence_gain_since(0), 1)
        self.assertEqual(memory.evidence_gain_since(1), 0)

        memory.add_observation(_observation("OBS-2", step_id="S2", evidence_ids=("EV-1", "EV-2")))
        self.assertEqual(memory.evidence_gain_since(1), 1)
        self.assertEqual(memory.evidence_gain_since(2), 0)

        with self.assertRaises(MemoryContractError) as context:
            memory.evidence_gain_since(9)
        self.assertEqual(context.exception.code, INDEX_OUT_OF_RANGE)
        with self.assertRaises(MemoryContractError):
            memory.evidence_gain_since(-1)

    def test_check_evidence_files_reports_disk_drift(self) -> None:
        memory = self.populated_memory()
        self.assertEqual(memory.check_evidence_files(), [])

        target = self.root / "evidence" / "result.json"
        target.write_bytes(b'{"value": 2}\n')  # same length, different bytes
        findings = memory.check_evidence_files()
        self.assertEqual([item["code"] for item in findings], [EVIDENCE_HASH_DRIFT])
        self.assertEqual(findings[0]["evidence_id"], "EV-1")

        target.write_bytes(EVIDENCE_BYTES + b" ")
        findings = memory.check_evidence_files()
        self.assertEqual(
            [item["code"] for item in findings], [EVIDENCE_HASH_DRIFT, EVIDENCE_SIZE_DRIFT]
        )

        target.unlink()
        findings = memory.check_evidence_files()
        self.assertEqual([item["code"] for item in findings], [EVIDENCE_FILE_MISSING])

    def test_index_evidence_refuses_a_declared_digest_that_does_not_match(self) -> None:
        memory = RunMemory(_goal(), run_id="run-evidence")
        evidence = self.write_file("evidence/result.json", EVIDENCE_BYTES)
        with self.assertRaises(MemoryContractError) as context:
            memory.index_evidence("EV-1", evidence, sha256="0" * 64)
        self.assertEqual(context.exception.code, EVIDENCE_FINGERPRINT_MISMATCH)
        self.assertEqual(memory.evidence_index, {})

        record = memory.index_evidence(
            "EV-1",
            evidence,
            sha256=hashlib.sha256(EVIDENCE_BYTES).hexdigest(),
            size_bytes=len(EVIDENCE_BYTES),
        )
        self.assertEqual(record["size_bytes"], len(EVIDENCE_BYTES))


class CheckpointStructureTests(MemoryTestCase):
    def test_checkpoint_document_carries_the_whole_memory(self) -> None:
        memory = self.populated_memory()
        path = self.root / "checkpoints" / "run.json"
        written = memory.checkpoint(path)

        self.assertEqual(written, path)
        self.assertFalse((self.root / "checkpoints" / "run.json.tmp").exists())
        raw = path.read_bytes()
        self.assertNotIn(b"\r\n", raw)

        payload = json.loads(raw.decode("utf-8"))
        for key in CHECKPOINT_REQUIRED_KEYS:
            self.assertIn(key, payload)
        self.assertEqual(payload["schema_version"], MEMORY_SCHEMA_VERSION)
        self.assertTrue(str(payload["checkpoint_id"]).startswith("ckpt-"))
        self.assertEqual(payload["checkpoint_id"], memory.checkpoint_id)
        self.assertEqual(payload["run_id"], "run-0001")
        self.assertEqual(payload["goal"]["goal_id"], "G1")
        self.assertEqual(payload["seq"], 3)
        self.assertEqual(payload["run_state"]["state"], "RUNNING")
        self.assertEqual(len(payload["plans"]), 1)
        self.assertEqual(len(payload["observations"]), 1)
        self.assertEqual(len(payload["decisions"]), 2)
        self.assertEqual(len(payload["failed_attempts"]), 1)
        self.assertEqual(len(payload["assumptions"]), 1)
        self.assertEqual(len(payload["unresolved_issues"]), 1)
        self.assertEqual(len(payload["artifacts"]), 1)
        self.assertEqual(
            payload["evidence_index"]["EV-1"]["sha256"],
            hashlib.sha256(EVIDENCE_BYTES).hexdigest(),
        )

        self.assertEqual(load_checkpoint(path), payload)


class CheckpointResumeTests(MemoryTestCase):
    def test_resume_reproduces_history_without_any_drift(self) -> None:
        memory = self.populated_memory()
        path = self.root / "checkpoints" / "run.json"
        memory.checkpoint(path)

        resumed = RunMemory.resume(path)

        self.assertIsNot(resumed, memory)
        self.assertEqual(resumed.run_id, memory.run_id)
        self.assertEqual(resumed.goal, memory.goal)
        self.assertEqual(
            [item.to_dict() for item in resumed.observations],
            [item.to_dict() for item in memory.observations],
        )
        self.assertEqual(resumed.decisions, memory.decisions)
        self.assertEqual(resumed.failed_attempts, memory.failed_attempts)
        self.assertEqual(resumed.provider_results, memory.provider_results)
        self.assertEqual(resumed.assumptions, memory.assumptions)
        self.assertEqual(resumed.unresolved_issues, memory.unresolved_issues)
        self.assertEqual(resumed.artifacts, memory.artifacts)
        self.assertEqual(resumed.evidence_index, memory.evidence_index)
        self.assertEqual(resumed.plans, memory.plans)
        self.assertEqual(resumed.state_history, memory.state_history)
        self.assertEqual(resumed.run_state, memory.run_state)
        self.assertEqual(resumed.seq, memory.seq)
        self.assertEqual(resumed.checkpoint_id, memory.checkpoint_id)

        self.assertEqual(
            _step_statuses(resumed.current_plan()), _step_statuses(memory.current_plan())
        )
        self.assertEqual(_step_statuses(resumed.current_plan()), {"S1": "PASSED", "S2": "PENDING"})

        report = resumed.verify_against_checkpoint(path)
        self.assertTrue(report.ok, report.differences)
        self.assertEqual(report.differences, ())
        self.assertEqual(report.checkpoint_id, memory.checkpoint_id)

    def test_resumed_memory_is_independent_and_still_append_only(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)
        resumed = RunMemory.resume(path)

        # The resumed object owns its own state: advancing the original run does
        # not leak into it, exactly as if a second process had loaded the file.
        memory.set_step_status("S2", "RUNNING")
        memory.add_observation(_observation("OBS-2", step_id="S2", capability="figure"))
        self.assertEqual(_step_statuses(resumed.current_plan())["S2"], "PENDING")
        self.assertEqual(len(resumed.observations), 1)

        # Restored history is protected by the same append-only rules.
        with self.assertRaises(MemoryContractError) as context:
            resumed.add_observation(_observation("OBS-1", evidence_ids=("EV-1",)))
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)
        with self.assertRaises(MemoryContractError) as context:
            resumed.add_decision("S1", "CONTINUE", "replayed", decision_id="D-0001")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)
        with self.assertRaises(MemoryContractError) as context:
            resumed.record_failure(
                "S2", "figure", "remote", "TIMEOUT", error="provider timeout", attempt=1
            )
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)

        # New work still appends on top of the restored cursor.
        appended = resumed.add_observation(
            _observation("OBS-3", step_id="S2", capability="figure", evidence_ids=("EV-1",))
        )
        self.assertEqual(appended.observation_id, "OBS-3")
        self.assertEqual(len(resumed.observations), 2)
        self.assertEqual(resumed.evidence_gain_since(1), 0)

    def test_resumed_passed_steps_are_the_steps_the_runtime_may_skip(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)
        resumed = RunMemory.resume(path)

        self.assertEqual(resumed.passed_step_ids(), {"S1"})
        self.assertEqual(memory.passed_step_ids(), {"S1"})
        # S2 failed, so it is not skippable and the runtime keeps the failure list.
        self.assertNotIn("S2", resumed.passed_step_ids())
        self.assertTrue(resumed.has_failed_before("figure", "remote"))

    def test_replan_revisions_and_failure_history_survive_a_resume(self) -> None:
        memory = self.populated_memory()
        memory.add_plan_revision(
            _plan(revision=2, statuses={"S1": "PASSED"}, with_replacement_step=True),
            reason="replan after the remote figure provider timed out",
        )
        path = self.root / "run.json"
        memory.checkpoint(path)
        resumed = RunMemory.resume(path)

        self.assertEqual([entry["revision"] for entry in resumed.plans], [1, 2])
        self.assertEqual(
            _step_statuses(resumed.plan_revision(1)), {"S1": "PENDING", "S2": "PENDING"}
        )
        self.assertNotIn("S3", resumed.plan_revision(1).steps)
        self.assertEqual(resumed.current_plan().revision, 2)
        self.assertIn("S3", resumed.current_plan().steps)
        self.assertEqual(
            resumed.plans[1]["created_reason"],
            "replan after the remote figure provider timed out",
        )
        self.assertEqual(resumed.failed_attempts, memory.failed_attempts)
        self.assertTrue(resumed.verify_against_checkpoint(path).ok)

    def test_tampered_evidence_hash_is_reported_as_drift(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)
        resumed = RunMemory.resume(path)

        payload = json.loads(path.read_text(encoding="utf-8"))
        original = payload["evidence_index"]["EV-1"]["sha256"]
        tampered = "f" * 64 if original != "f" * 64 else "0" * 64
        payload["evidence_index"]["EV-1"]["sha256"] = tampered
        path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        report = resumed.verify_against_checkpoint(path)
        self.assertFalse(report.ok)
        self.assertIn(EVIDENCE_HASH_DRIFT, report.codes())
        self.assertIn(CHECKPOINT_ID_DRIFT, report.codes())
        detail = next(
            item for item in report.differences if item["code"] == EVIDENCE_HASH_DRIFT
        )
        self.assertEqual(detail["section"], "evidence_index")
        self.assertIn("EV-1", detail["detail"])

        with self.assertRaises(MemoryContractError) as context:
            resumed.verify_against_checkpoint(path, strict=True)
        self.assertEqual(context.exception.code, EVIDENCE_HASH_DRIFT)

        # A memory rebuilt from the tampered file is no longer the memory that
        # was checkpointed, and says so instead of pretending to match.
        reloaded = RunMemory.resume(path)
        reloaded_report = reloaded.verify_against_checkpoint(path)
        self.assertIn(CHECKPOINT_ID_DRIFT, reloaded_report.codes())
        self.assertEqual(payload["checkpoint_id"], memory.checkpoint_id)
        self.assertNotEqual(reloaded.checkpoint_id, payload["checkpoint_id"])
        self.assertEqual(reloaded.evidence_index["EV-1"]["sha256"], tampered)

    def test_advanced_memory_is_not_presented_as_equal_to_an_older_checkpoint(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)
        memory.set_step_status("S2", "BLOCKED", rationale="figure provider unavailable")
        memory.add_unresolved_issue("no verified figure for delivery")

        report = memory.verify_against_checkpoint(path)
        self.assertFalse(report.ok)
        self.assertIn(PLAN_STATE_DRIFT, report.codes())
        self.assertIn(CHECKPOINT_ID_DRIFT, report.codes())
        self.assertIn(UNRESOLVED_ISSUE_DRIFT, report.codes())

    def test_empty_memory_against_a_real_checkpoint_reports_drift(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)

        empty = RunMemory(run_id="run-0001")
        report = empty.verify_against_checkpoint(path)
        self.assertFalse(report.ok)
        self.assertIn(PLAN_STATE_DRIFT, report.codes())
        self.assertIn(EVIDENCE_SET_DRIFT, report.codes())
        self.assertIn(FAILED_ATTEMPT_DRIFT, report.codes())


class CheckpointFailureTests(MemoryTestCase):
    def valid_payload(self) -> dict[str, Any]:
        memory = self.populated_memory()
        path = self.root / "valid.json"
        memory.checkpoint(path)
        return json.loads(path.read_text(encoding="utf-8"))

    def test_truncated_or_non_json_checkpoint_fails_closed(self) -> None:
        broken = self.root / "broken.json"
        broken.write_text('{"schema_version": 1, "goal": ', encoding="utf-8", newline="\n")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(broken)
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        empty = self.root / "empty.json"
        empty.write_bytes(b"")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(empty)
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.root / "does-not-exist.json")
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        with self.assertRaises(MemoryContractError) as context:
            load_checkpoint(self.write_payload("list.json", [1, 2, 3]))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

    def test_missing_section_or_record_field_fails_closed(self) -> None:
        for section in ("observations", "failed_attempts", "evidence_index", "plans", "seq"):
            payload = self.valid_payload()
            payload.pop(section)
            with self.assertRaises(MemoryContractError) as context:
                RunMemory.resume(self.write_payload(f"missing-{section}.json", payload))
            self.assertEqual(context.exception.code, CHECKPOINT_INVALID)
            self.assertIn(section, context.exception.detail)

        payload = self.valid_payload()
        payload.pop("checkpoint_id")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("missing-checkpoint-id.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        payload = self.valid_payload()
        payload["evidence_index"]["EV-1"].pop("sha256")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("missing-evidence-field.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)
        self.assertIn("evidence_index", context.exception.detail)

        payload = self.valid_payload()
        payload["failed_attempts"][0].pop("attempt")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("missing-failure-field.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

    def test_undecodable_record_and_unknown_vocabulary_fail_closed(self) -> None:
        payload = self.valid_payload()
        payload["observations"][0]["status"] = "TOTALLY_FINE"
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("bad-status.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        payload = self.valid_payload()
        payload["state_history"][0]["state"] = "DONE"
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("bad-state.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        payload = self.valid_payload()
        payload["plans"][0]["steps"]["S1"]["status"] = "MOSTLY_DONE"
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("bad-step-status.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

    def test_unsupported_schema_version_fails_closed(self) -> None:
        payload = self.valid_payload()
        payload["schema_version"] = MEMORY_SCHEMA_VERSION + 1
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("future.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)

        payload = self.valid_payload()
        payload.pop("schema_version")
        with self.assertRaises(MemoryContractError) as context:
            RunMemory.resume(self.write_payload("no-version.json", payload))
        self.assertEqual(context.exception.code, CHECKPOINT_INVALID)


class MemoryVocabularyTests(MemoryTestCase):
    def test_write_paths_reject_unknown_vocabulary(self) -> None:
        memory = RunMemory(_goal(), run_id="run-vocabulary")
        memory.add_plan_revision(_plan())

        with self.assertRaises(MemoryContractError) as context:
            memory.add_decision("S1", "SHIP_IT", "not in the decision vocabulary")
        self.assertEqual(context.exception.code, UNKNOWN_DECISION)

        with self.assertRaises(MemoryContractError) as context:
            memory.record_failure("S1", "solve", "local", "MOSTLY_OK")
        self.assertEqual(context.exception.code, UNKNOWN_INVOCATION_STATUS)

        with self.assertRaises(MemoryContractError) as context:
            memory.record_run_state("ALMOST_DONE")
        self.assertEqual(context.exception.code, UNKNOWN_RUN_STATE)

        with self.assertRaises(MemoryContractError) as context:
            memory.set_step_status("S1", "DONE")
        self.assertEqual(context.exception.code, UNKNOWN_STEP_STATUS)

        with self.assertRaises(MemoryContractError) as context:
            memory.set_step_status("S9", "PASSED")
        self.assertEqual(context.exception.code, UNKNOWN_STEP)

        with self.assertRaises(MemoryContractError) as context:
            memory.index_evidence("EV-1", self.root / "missing.json")
        self.assertEqual(context.exception.code, EVIDENCE_UNREADABLE)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_artifact(self.root / "missing.png")
        self.assertEqual(context.exception.code, ARTIFACT_UNREADABLE)

    def test_goal_is_bound_once(self) -> None:
        memory = RunMemory(_goal(), run_id="run-goal")
        self.assertEqual(memory.set_goal(_goal()), memory.goal)

        other = Goal(
            goal_id="G2",
            statement="a different goal",
            question_id="Q1",
            required_capabilities=("solve",),
        )
        with self.assertRaises(MemoryContractError) as context:
            memory.set_goal(other)
        self.assertEqual(context.exception.code, GOAL_ALREADY_SET)

        with self.assertRaises(MemoryContractError) as context:
            memory.add_plan_revision(
                Plan(
                    plan_id="P9",
                    goal_id="G9",
                    steps={"S1": PlanStep(step_id="S1", objective="x", capability="solve")},
                )
            )
        self.assertEqual(context.exception.code, GOAL_MISMATCH)

    def test_artifact_drift_is_reported_against_the_checkpoint(self) -> None:
        memory = self.populated_memory()
        path = self.root / "run.json"
        memory.checkpoint(path)
        resumed = RunMemory.resume(path)

        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["artifacts"][0]["sha256"] = "a" * 64
        stored = self.write_payload("tampered-artifact.json", payload)
        report = resumed.verify_against_checkpoint(stored)
        self.assertIn(ARTIFACT_REFERENCE_DRIFT, report.codes())

        # A genuinely new artifact in the run is a set difference, not a rewrite.
        other = self.write_file("artifacts/other.png", b"different-bytes\n")
        resumed.add_artifact(other, artifact_id="ART-2", step_id="S2", kind="figure")
        report = resumed.verify_against_checkpoint(path)
        self.assertIn(ARTIFACT_SET_DRIFT, report.codes())
        self.assertNotIn(ARTIFACT_REFERENCE_DRIFT, report.codes())
        self.assertTrue(RunMemory.resume(path).verify_against_checkpoint(path).ok)

    def test_provider_results_are_recorded_once_per_invocation(self) -> None:
        memory = self.populated_memory()
        repeated = InvocationResult(
            invocation_id="INV-OBS-1",
            provider="local",
            capability="solve",
            status="SUCCESS",
        )
        with self.assertRaises(MemoryContractError) as context:
            memory.record_provider_result(repeated, step_id="S1")
        self.assertEqual(context.exception.code, DUPLICATE_RECORD)
        self.assertEqual(len(memory.provider_results), 1)

        memory.record_provider_result(
            InvocationResult(
                invocation_id="INV-OBS-2",
                provider="local",
                capability="figure",
                status="ERROR",
                error="renderer crashed",
            ),
            step_id="S2",
        )
        self.assertEqual(len(memory.provider_results), 2)


if __name__ == "__main__":
    unittest.main()
