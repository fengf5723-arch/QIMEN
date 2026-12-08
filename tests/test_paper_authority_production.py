"""Production Delivery -> realization -> qimen-typesetter authority boundaries."""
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

from cumcm_lab.paper_strategy.authority import validate_delivery_candidate
from cumcm_lab.reporting.paper_renderer import realize_approved_content

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/qimen-typesetter"
CHECKS = SKILL / "scripts/checks"
STAGER = ROOT / ".agents/skills/qimen-delivery/scripts/stage_frozen_delivery.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PaperAuthorityProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stager = load_module("authority_stager", STAGER)
        sys.path.insert(0, str(CHECKS))
        cls.runner = __import__("run_stage_gate")

    @classmethod
    def tearDownClass(cls) -> None:
        sys.path.remove(str(CHECKS))

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.candidate = self.root / "candidate"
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
        self.approval_path = self.root / "approval.json"
        self.write_approval()
        self.args = [
            str(STAGER), "--repo-root", str(self.root), "--candidate", "candidate",
            "--math-paper-skill", str(SKILL), "--paper-strategy-approval", "approval.json",
            "--paper-content", "approved.tex", "--result", "result.json",
            "--claim-ledger", "ledger.json", "--manifest", "manifest.json",
            "--source-fact", "Q1.json", "--model-file", "model.md",
            "--assumption-file", "assumptions.md", "--key-result", "result_value=/results/objective",
        ]

    def write_approval(self) -> None:
        self.approval_path.write_text(json.dumps(self.approval), encoding="utf-8")

    def stage(self) -> None:
        # Exercise the real script and child checker entrypoints against CURRENT DISK.
        with patch.object(sys, "argv", self.args), redirect_stdout(StringIO()):
            self.assertEqual(0, self.stager.main())

    def test_delivery_cli_binds_all_inputs_and_realizes_exact_approved_content(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-B", *self.args], capture_output=True, text=True,
            encoding="utf-8", timeout=60,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        handoff = validate_delivery_candidate(self.candidate)
        self.assertEqual("paper_realization", handoff["realization"]["backend"])
        self.assertFalse(handoff["realization"]["canonical_content_written"])
        self.assertEqual(
            (self.root / "approved.tex").read_bytes(),
            (self.candidate / "论文/main.tex").read_bytes(),
        )
        self.assertEqual(self.approval["approved_artifacts"], {
            row["source"]: row["sha256"] for row in handoff["artifacts"]
        })
        proof = json.loads((self.candidate / "delivery/integrity-proof.json").read_text(encoding="utf-8"))
        self.assertTrue(proof["paper_strategy_approval_bound"])
        self.assertTrue(proof["delivery_candidate_ready"])
        self.assertFalse(proof["submission_ready"])
        self.assertFalse(self.runner.verify_delivery(self.candidate)[0])
        for relative, digest in self.approval["approved_artifacts"].items():
            self.assertEqual(digest, self.stager.sha256(self.root / relative))

    def test_missing_or_unapproved_input_fails_before_candidate_creation(self) -> None:
        self.approval["paper_strategy_audit_passed"] = False
        self.write_approval()
        with self.assertRaisesRegex(ValueError, "PAPER_DELIVERY_NOT_APPROVED"):
            self.stage()
        self.assertFalse(self.candidate.exists())
        self.approval["paper_strategy_audit_passed"] = True
        del self.approval["approved_artifacts"]["approved.tex"]
        self.write_approval()
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.stage()
        self.assertFalse(self.candidate.exists())

    def test_changed_source_fails_before_candidate_creation(self) -> None:
        (self.root / "result.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.stage()
        self.assertFalse(self.candidate.exists())

    def test_delivery_rejects_realization_authority_override(self) -> None:
        config = self.root / "backend.json"
        config.write_text(json.dumps({"final_content_authority": "paper_realization"}))
        self.args += ["--realization-config", "backend.json"]
        with self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
            self.stage()
        self.assertFalse(self.candidate.exists())

    def test_direct_realization_entry_rejects_authority_and_hash_overrides(self) -> None:
        output = self.root / "new/main.tex"
        for config in ({"can_create_claims": True}, {"submission_ready": True}):
            with self.subTest(config=config), self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
                realize_approved_content(
                    source=self.root / "approved.tex", source_key="approved.tex", output=output,
                    approval=self.approval, config=config,
                )
        self.approval["approved_artifacts"]["approved.tex"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            realize_approved_content(
                source=self.root / "approved.tex", source_key="approved.tex", output=output,
                approval=self.approval, config={},
            )
        self.assertFalse(output.parent.exists())

    def test_frozen_hash_tamper_blocks_actual_backend_entry(self) -> None:
        self.stage()
        handoff = validate_delivery_candidate(self.candidate)
        snapshot = self.candidate / handoff["artifacts"][0]["snapshot"]
        snapshot.write_bytes(b"changed")
        with patch.object(self.runner, "compile_paper") as compile_call:
            with self.assertRaisesRegex(ValueError, "snapshot hash mismatch"):
                self.runner.run_through(self.candidate, "step5")
            compile_call.assert_not_called()

    def test_content_tamper_and_lost_handoff_cannot_enter_standalone_workflow(self) -> None:
        self.stage()
        (self.candidate / "论文/main.tex").write_text("Changed scientific conclusion")
        with patch.object(self.runner, "run_one_stage") as standalone:
            with self.assertRaisesRegex(ValueError, "realized content changed"):
                self.runner.run_through(self.candidate, "step5")
            (self.candidate / "delivery/handoff-manifest.json").unlink()
            with self.assertRaisesRegex(ValueError, "invalid candidate file"):
                self.runner.run_through(self.candidate, "step5")
            standalone.assert_not_called()

    def test_backend_runs_only_compile_and_layout_and_never_submission_authority(self) -> None:
        self.stage()

        def compiler(project: Path, output: Path, *, frozen: bool = False) -> dict:
            self.assertTrue(frozen)
            # External compiler substitute; all authority and layout checks run for real.
            for suffix in ("pdf", "log", "aux"):
                (project / f"论文/main.{suffix}").write_bytes(b"synthetic compiler output")
            return {"check": "compile_paper", "ok": True, "errors": []}

        with (
            patch.object(self.runner, "compile_paper", side_effect=compiler),
            patch.object(self.runner, "run_one_stage") as standalone,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(0, self.runner.run_through(self.candidate, "step5"))
            standalone.assert_not_called()
        report = json.loads((self.candidate / "检查结果/cumcm_rendering.json").read_text(encoding="utf-8"))
        self.assertEqual(["compile_paper", "check_latex_log", "check_paper_layout_whitespace"],
                         [row["check"] for row in report["checks"]])
        self.assertEqual((True, []), self.runner.verify_delivery(self.candidate))
        state = self.runner.load_state(self.candidate)
        self.assertEqual("rendered", state["status"])
        self.assertFalse(state["submission_ready"])
        (self.candidate / "论文/main.pdf").write_bytes(b"modified output")
        self.assertFalse(self.runner.verify_delivery(self.candidate)[0])

    def test_incomplete_staging_and_changed_projection_block_rendering(self) -> None:
        self.stage()
        proof_path = self.candidate / "delivery/integrity-proof.json"
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
        proof["delivery_candidate_ready"] = False
        proof_path.write_text(json.dumps(proof), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "staging integrity is incomplete"):
            self.runner.run_through(self.candidate, "step4")
        proof["delivery_candidate_ready"] = True
        proof_path.write_text(json.dumps(proof), encoding="utf-8")
        projection_path = self.candidate / "results/final_results.json"
        projection = json.loads(projection_path.read_text(encoding="utf-8"))
        projection["results"]["result_value"] = 9.9
        projection_path.write_text(json.dumps(projection), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "result projection changed"):
            self.runner.run_through(self.candidate, "step4")

    def test_frozen_compile_does_not_bootstrap_missing_runtime(self) -> None:
        runtime_dir = SKILL / "scripts/latex"
        sys.path.insert(0, str(runtime_dir))
        try:
            runtime = __import__("latex_runtime")
            with (
                patch.object(runtime, "discover", return_value=None),
                patch.object(runtime, "bootstrap") as bootstrap,
                patch.object(sys, "argv", ["latex_runtime.py", "compile", "--no-bootstrap",
                                           "--project", str(self.root)]),
                redirect_stdout(StringIO()),
            ):
                self.assertEqual(1, runtime.main())
                bootstrap.assert_not_called()
        finally:
            sys.path.remove(str(runtime_dir))

    def test_missing_compiler_is_a_rendering_failure(self) -> None:
        self.stage()
        with (
            patch.object(self.runner, "compile_paper", return_value={
                "check": "compile_paper", "ok": False, "errors": ["No existing LaTeX runtime"],
            }), redirect_stdout(StringIO()),
        ):
            self.assertEqual(1, self.runner.run_through(self.candidate, "step4"))
        self.assertFalse(self.runner.verify_delivery(self.candidate)[0])


if __name__ == "__main__":
    unittest.main()
