"""Delivery really consumes and verifies an upstream producer handoff.

Every case runs the real entry point against real files on disk: the generic
``verify_handoff`` contract is never mocked, and a refused consumption must be
observable both as a stable failure code and as a non-zero exit status.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.paper_strategy import fast_draft as fd
from cumcm_lab.paper_strategy.authority import (
    validate_approved_artifact_hashes,
    validate_delivery_candidate,
)
from tests.test_fast_draft import REQUEST, resolve, review


ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / ".agents/skills/qimen-delivery/scripts/stage_frozen_delivery.py"
TYPESETTER = ROOT / ".agents/skills/qimen-typesetter"
AI_USE_MODULE = "cumcm_lab.paper_strategy.ai_use_compliance"
AI_USE_DETAIL = Path("delivery/ai-use/人工智能工具使用详情.md")


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class DeliveryHandoffFixture(unittest.TestCase):
    """Synthetic frozen delivery inputs; nothing here is a scientific certificate."""

    def setUp(self) -> None:
        os.environ.setdefault("CUMCM_BUNDLE_ROOT", str(ROOT))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.candidate = self.root / "candidate"
        self.stager = load_module("delivery_handoff_stager", STAGER)
        fact = {"synthetic": True}
        self.files = {
            "result.json": json.dumps({
                "results": {"objective": 2.5},
                "source_fact_documents": {"Q1": self.stager.canonical_hash(fact)},
                "limitations": ["Synthetic test only"],
            }),
            "ledger.json": json.dumps({"schema_version": 1, "question_id": "Q1", "claims": []}),
            "manifest.json": json.dumps({"manifest_version": 1, "questions": {}}),
            "Q1.json": json.dumps(fact),
            "model.md": "Synthetic model", "assumptions.md": "Synthetic assumptions",
            "approved.tex": r"\documentclass{article}\begin{document}Frozen result 2.5.\end{document}",
        }
        for relative, text in self.files.items():
            (self.root / relative).write_text(text, encoding="utf-8")
        self.approval = {
            "canonical_paper_authority": "paper_strategy", "paper_strategy_audit_passed": True,
            "final_candidate_frozen": True, "results_manifest_frozen": True,
            "claim_ledger_frozen": True, "candidate_id": "SYNTHETIC", "approved_by": "TEST_FIXTURE",
            "approved_artifacts": {k: self.stager.sha256(self.root / k) for k in self.files},
        }
        self.approval_path = self.root / "human" / "paper-strategy-approval.json"
        self.write_approval()
        self.args = [
            str(STAGER), "--repo-root", str(self.root), "--candidate", "candidate",
            "--math-paper-skill", str(TYPESETTER), "--paper-strategy-approval",
            str(self.approval_path.relative_to(self.root).as_posix()),
            "--paper-content", "approved.tex", "--result", "result.json",
            "--claim-ledger", "ledger.json", "--manifest", "manifest.json",
            "--source-fact", "Q1.json", "--model-file", "model.md",
            "--assumption-file", "assumptions.md", "--key-result", "result_value=/results/objective",
        ]

    def write_approval(self) -> None:
        self.approval_path.parent.mkdir(parents=True, exist_ok=True)
        self.approval_path.write_text(json.dumps(self.approval), encoding="utf-8")

    def stage(self) -> int:
        """Run the real entry point in-process; no acceptance by skip."""

        with patch.object(sys, "argv", self.args), redirect_stdout(StringIO()):
            return self.stager.main()

    def consume(self, manifest_path: Path) -> None:
        self.args += ["--producer-handoff", manifest_path.relative_to(self.root).as_posix()]

    def proof(self) -> dict:
        return json.loads(
            (self.candidate / "delivery/integrity-proof.json").read_text(encoding="utf-8")
        )

    def create_fast_draft_handoff(self) -> Path:
        """A real qimen-fast-draft handoff, bound to a real approval."""

        index = resolve(self.root, fd.create_draft(self.root, "paper", REQUEST, ["Q1"]))
        review_ref = review(self.root, index)
        revision = fd.draft_root(self.root, "paper") / "revisions" / f"r{index['revision']:04d}"
        content = fd.stamp(self.root, revision / "assembled.tex")
        self.approval["approved_artifacts"][content["path"]] = content["sha256"]
        self.write_approval()
        with patch.object(fd, "_formal_checks", return_value={}):
            result = fd.check_formal_handoff(
                self.root, "paper", index["revision"], review_ref,
                [fd.stamp(self.root, self.approval_path)],
            )
        self.assertTrue(result["ready_for_formal_handoff"], result)
        return fd.safe(self.root, result["manifest"]["path"])

    def run_stager_subprocess(self, *extra: str) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "CUMCM_BUNDLE_ROOT": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
        }
        return subprocess.run(
            [sys.executable, "-B", *self.args, *extra], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=300, env=env,
        )


class ProducerHandoffConsumptionTests(DeliveryHandoffFixture):
    def test_missing_handoff_with_fast_draft_candidate_is_refused(self) -> None:
        fd.create_draft(self.root, "paper", REQUEST, ["Q1"])
        proc = self.run_stager_subprocess()
        self.assertNotEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("DELIVERY_REFUSED = PRODUCER_HANDOFF_REQUIRED", proc.stdout)
        proof = self.proof()
        handoff = proof["producer_handoff"]
        self.assertIs(handoff["required"], True)
        self.assertIs(handoff["passed"], False)
        self.assertEqual("PRODUCER_HANDOFF_REQUIRED", handoff["failure_code"])
        self.assertIn("paper", handoff["fast_draft_candidates"])
        self.assertIsNone(handoff["path"])
        self.assertIsNone(handoff["verification_id"])
        self.assertEqual([], handoff["handoffs"])
        self.assertIs(proof["delivery_candidate_ready"], False)
        self.assertIs(proof["typesetter_handoff"]["attempted"], False)
        # Nothing was handed to the typesetter, so no backend state exists.
        self.assertFalse((self.candidate / "论文/项目状态.json").exists())
        # The refused candidate cannot be consumed even if the exit code is ignored.
        with self.assertRaisesRegex(ValueError, "staging integrity is incomplete"):
            validate_delivery_candidate(self.candidate, require_ready=True)

    def test_handoff_claim_tampering_is_refused(self) -> None:
        manifest_path = self.create_fast_draft_handoff()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["verification_status"] = "VERIFIED"
        manifest["producer_payload"]["assembled_content"]["sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        self.consume(manifest_path)

        self.assertEqual(1, self.stage())
        handoff = self.proof()["producer_handoff"]
        self.assertIs(handoff["passed"], False)
        self.assertEqual("PRODUCER_HANDOFF_NOT_VERIFIED", handoff["failure_code"])
        record = handoff["handoffs"][0]
        self.assertEqual("INVALID_EVIDENCE", record["verification_status"])
        self.assertTrue(record["verification_id"].startswith("verification-"))
        self.assertTrue(any("HASH_MISMATCH" in item for item in record["findings"]))
        self.assertIs(self.proof()["delivery_candidate_ready"], False)

    def test_handoff_evidence_tampering_is_refused(self) -> None:
        manifest_path = self.create_fast_draft_handoff()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        report = fd.safe(
            self.root, manifest["producer_payload"]["candidate_check_report"]["path"]
        )
        report.write_text("{}", encoding="utf-8")
        self.consume(manifest_path)

        self.assertEqual(1, self.stage())
        handoff = self.proof()["producer_handoff"]
        self.assertIs(handoff["passed"], False)
        self.assertEqual("PRODUCER_HANDOFF_NOT_VERIFIED", handoff["failure_code"])
        # The refusal is an immutable consumption record, not a silent failure.
        record = handoff["handoffs"][0]
        verification = json.loads(
            (self.root / record["verification_record"]).read_text(encoding="utf-8")
        )
        self.assertIs(verification["passed"], False)
        self.assertEqual("delivery", verification["purpose"])
        self.assertEqual("qimen-delivery", verification["gate_owner"])

    def test_verified_handoff_reaches_the_typesetter_handoff(self) -> None:
        manifest_path = self.create_fast_draft_handoff()
        relative = manifest_path.relative_to(self.root).as_posix()
        self.consume(manifest_path)
        with patch.object(fd, "_formal_checks", return_value={}):
            exit_code = self.stage()
        self.assertEqual(0, exit_code)
        proof = self.proof()
        handoff = proof["producer_handoff"]
        self.assertIs(handoff["required"], True)
        self.assertIs(handoff["passed"], True)
        self.assertEqual("VERIFIED", handoff["verification_status"])
        self.assertIsNone(handoff["failure_code"])
        self.assertEqual(relative, handoff["handoffs"][0]["path"])
        self.assertEqual("qimen-fast-draft", handoff["handoffs"][0]["producer"])
        self.assertIn("qimen-delivery", handoff["handoffs"][0]["gates_revalidated"])
        # Flat mirror of the consumed handoff, as recorded in the proof.
        self.assertEqual(relative, handoff["path"])
        self.assertEqual("qimen-fast-draft", handoff["producer"])
        self.assertEqual("fast-draft.candidate", handoff["capability"])
        self.assertTrue(handoff["verification_id"].startswith("verification-"))
        self.assertEqual("VERIFIED", handoff["verification_status"])
        self.assertIs(proof["typesetter_handoff"]["attempted"], True)
        self.assertIs(proof["delivery_candidate_ready"], True)
        self.assertIs(proof["paper_strategy_approval_bound"], True)
        delivery_manifest = json.loads(
            (self.candidate / "delivery/handoff-manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual("delivery-staging", delivery_manifest["manifest_kind"])
        self.assertEqual("qimen-delivery", delivery_manifest["adapter"])
        self.assertEqual(
            [relative], [row["path"] for row in delivery_manifest["producer_handoff_verifications"]]
        )


class DeliveryCompletionGateTests(DeliveryHandoffFixture):
    def test_approval_binding_evidence_is_fail_closed(self) -> None:
        evidence = self.stager.approval_binding_evidence(
            {"approved_artifacts": {"a": "0" * 64}},
            validator=validate_approved_artifact_hashes,
            approval_sha256_before="b" * 64, approval_sha256_after="b" * 64,
            before={"a": "1" * 64}, after={"a": "1" * 64}, consumed_paths={"a"},
        )
        self.assertIs(evidence["hash_binding_verified"], False)
        self.assertIn("PAPER_DELIVERY_NOT_APPROVED", evidence["hash_binding_error"])
        self.assertIs(self.stager.derive_paper_strategy_approval_bound(evidence), False)
        satisfied = dict(
            evidence, approval_unchanged=True, hash_binding_verified=True,
            covers_all_consumed_inputs=True, frozen_inputs_unchanged=True,
        )
        self.assertIs(self.stager.derive_paper_strategy_approval_bound(satisfied), True)
        for key in (
            "approval_unchanged", "hash_binding_verified",
            "covers_all_consumed_inputs", "frozen_inputs_unchanged",
        ):
            with self.subTest(condition=key):
                self.assertIs(
                    self.stager.derive_paper_strategy_approval_bound(
                        dict(satisfied, **{key: False})
                    ),
                    False,
                )

    def test_changed_approved_input_is_not_bound(self) -> None:
        original = self.stager.command
        mutated = {"done": False}

        def mutate_then_run(args, *, cwd):
            if not mutated["done"]:
                mutated["done"] = True
                target = self.root / "result.json"
                target.write_text(target.read_text(encoding="utf-8") + " ", encoding="utf-8")
            return original(args, cwd=cwd)

        with patch.object(self.stager, "command", side_effect=mutate_then_run):
            self.assertEqual(1, self.stage())
        proof = self.proof()
        self.assertIs(proof["paper_strategy_approval_bound"], False)
        self.assertIs(proof["paper_strategy_approval_evidence"]["hash_binding_verified"], False)
        self.assertIs(proof["upstream_frozen_files_unchanged"], False)
        self.assertIs(proof["delivery_candidate_ready"], False)

    def test_missing_ai_use_detail_fails_completion(self) -> None:
        from cumcm_lab.paper_strategy import ai_use_compliance as compliance

        real = compliance.generate_ai_use_delivery

        def review_only(*, project, ledger, output_dir, paper_path=None,
                        create_confirmation_template=False):
            outputs, status = real(
                project=project, ledger=ledger, output_dir=output_dir,
                paper_path=paper_path,
                create_confirmation_template=create_confirmation_template,
            )
            detail = output_dir / "人工智能工具使用详情.md"
            if detail.is_file():
                detail.unlink()
            return tuple(path for path in outputs if path != detail), status

        with patch.object(compliance, "generate_ai_use_delivery", side_effect=review_only):
            self.assertEqual(1, self.stage())
        proof = self.proof()
        self.assertIs(proof["ai_use_detail_present"], False)
        self.assertIs(proof["delivery_candidate_ready"], False)
        rows = {row["path"]: row for row in proof["ai_use_requirements"]["artifacts"]}
        self.assertIs(rows[AI_USE_DETAIL.as_posix()]["present"], False)
        self.assertIs(rows["delivery/ai-use/ai-use-review.json"]["present"], True)
        self.assertFalse((self.candidate / AI_USE_DETAIL).exists())

    def test_generated_ai_use_detail_is_gated_but_not_delivered(self) -> None:
        self.assertEqual(0, self.stage())
        proof = self.proof()
        self.assertIs(proof["ai_use_detail_present"], True)
        self.assertEqual("HUMAN_CONFIRMATION_REQUIRED", proof["ai_use_status"])
        self.assertIs(proof["ai_use_human_confirmed"], False)
        self.assertIs(proof["ai_use_delivery_complete"], False)
        self.assertIs(proof["delivery_candidate_ready"], True)
        self.assertIs(proof["submission_ready"], False)
        detail = self.candidate / AI_USE_DETAIL
        self.assertTrue(detail.is_file())
        self.assertTrue(
            detail.read_text(encoding="utf-8").startswith("# 人工智能工具使用详情")
        )

    def test_classic_project_without_producer_handoff_is_unchanged(self) -> None:
        self.assertEqual(0, self.stage())
        handoff = self.proof()["producer_handoff"]
        self.assertIs(handoff["required"], False)
        self.assertIsNone(handoff["passed"])
        self.assertEqual("NOT_REQUIRED", handoff["verification_status"])
        self.assertEqual([], handoff["handoffs"])
        self.assertIs(self.proof()["delivery_candidate_ready"], True)


class RealProjectHandoffConsumptionTests(unittest.TestCase):
    """No mocks at all: a genuine project, genuine formal gates, purpose=delivery.

    The synthetic fixtures above patch the producer's ``_formal_checks`` because
    a fixture carries no formal paper evidence.  This case instead builds a real
    prediction project, so ``verify_handoff`` reaches the unpatched QIMEN gates
    and must still conclude ``VERIFIED`` before Delivery may consume anything.
    """

    def test_real_handoff_is_reverified_for_delivery_without_mocks(self) -> None:
        from cumcm_lab.paper_strategy.pipeline import enhance_paper
        from tests.paper_strategy_helpers import complete_human_inputs
        from tests.test_fast_draft_integration import real_project

        with tempfile.TemporaryDirectory() as folder:
            project, _, _, _ = real_project(Path(folder))
            index = resolve(project, fd.create_draft(project, "paper", REQUEST, ["Q1"]))
            review_ref = review(project, index)
            complete_human_inputs(project)
            enhance_paper(project=project, question_id="Q1")
            (project / "paper/strategy/Q1-result-interpretation.md").write_bytes(
                (project / "paper/drafts/Q1-technical.md").read_bytes()
            )
            revision = (
                fd.draft_root(project, "paper") / "revisions" / f"r{index['revision']:04d}"
            )
            content = fd.stamp(project, revision / "assembled.tex")
            approval_path = project / "human" / "delivery-approval.json"
            approval_path.write_text(
                json.dumps({
                    "canonical_paper_authority": "paper_strategy",
                    "paper_strategy_audit_passed": True,
                    "final_candidate_frozen": True,
                    "results_manifest_frozen": True,
                    "claim_ledger_frozen": True,
                    "candidate_id": "SYNTHETIC-REAL-GATES",
                    "approved_by": "TEST_FIXTURE",
                    "approved_artifacts": {content["path"]: content["sha256"]},
                }),
                encoding="utf-8",
            )
            result = fd.check_formal_handoff(
                project, "paper", index["revision"], review_ref,
                [fd.stamp(project, approval_path)],
            )
            self.assertTrue(result["ready_for_formal_handoff"], result)

            stager = load_module("delivery_real_stager", STAGER)
            outcome = stager.verify_producer_handoffs(
                project, [result["manifest"]["path"]],
                stager.fast_draft_candidates(project),
            )
            self.assertEqual([], outcome["findings"])
            self.assertIs(outcome["passed"], True)
            self.assertEqual("VERIFIED", outcome["verification_status"])
            self.assertEqual("qimen-fast-draft", outcome["producer"])
            self.assertEqual("fast-draft.candidate", outcome["capability"])
            self.assertIn("qimen-delivery", outcome["handoffs"][0]["gates_revalidated"])
            self.assertEqual([content["path"]], outcome["handoffs"][0]["consumed_inputs"])
            record = project / outcome["handoffs"][0]["verification_record"]
            self.assertTrue(record.is_file())
            self.assertIs(
                json.loads(record.read_text(encoding="utf-8"))["passed"], True
            )


def load_completion_gate():
    return load_module("completion_gate_check", ROOT / "scripts/check_completion_artifacts.py")


class CompletionArtifactGateTests(unittest.TestCase):
    """The new gate must actually discriminate, not merely exist."""

    def setUp(self) -> None:
        self.gate = load_completion_gate()
        self.gates = [
            gate for gate in self.gate.ARTIFACT_GATES
            if gate.skill == "qimen-delivery"
            and gate.artifact == AI_USE_DETAIL.as_posix()
        ]
        self.assertEqual(1, len(self.gates))

    def test_ai_use_detail_is_declared_and_gated(self) -> None:
        findings: list = []
        report = self.gate.check_skill(ROOT, "qimen-delivery", findings)
        self.assertEqual([], [item.as_dict() for item in findings])
        self.assertIn(AI_USE_DETAIL.as_posix(), report.declared_outputs)

    def test_ungated_completion_condition_is_detected(self) -> None:
        findings: list = []
        body = self.gate.skill_body(ROOT, "qimen-delivery")
        row = self.gate.check_artifact(
            ROOT, body, "", self.gates[0], findings
        )
        self.assertIs(row["passed"], False)
        self.assertIn(
            "COMPLETION_CONDITION_MISSING",
            [item.kind for item in findings],
        )

    def test_unregistered_required_output_is_detected(self) -> None:
        body = self.gate.skill_body(ROOT, "qimen-delivery") + (
            "\n交付候选必须生成 `delivery/ungated/工件.md`。\n"
        )
        self.assertIn("delivery/ungated/工件.md", self.gate.declared_outputs(body))
        with patch.object(self.gate, "skill_body", return_value=body):
            findings: list = []
            self.gate.check_skill(ROOT, "qimen-delivery", findings)
        unregistered = [item for item in findings if item.kind == "UNGATED_REQUIRED_OUTPUT"]
        self.assertEqual(
            ["delivery/ungated/工件.md"], [item.artifact for item in unregistered]
        )


if __name__ == "__main__":
    unittest.main()
