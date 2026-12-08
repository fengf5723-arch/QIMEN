"""Public resume entries must reuse evidence and expose incomplete work honestly."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.qimen_cli import main
from cumcm_lab.paper_agent.pipeline import build_paper
from cumcm_lab.paper_agent.capabilities import HANDLERS
from cumcm_lab.paper_agent.io import sha256_file
from tests.test_paper_fidelity_closeout import fixture

ROOT = Path(__file__).resolve().parents[1]


class PaperResumeCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="qimen-resume-cli-")
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.pack, _ = fixture()
        self.pack["system"] = "qimen"
        self.write("materials.json", self.pack)
        self.write("qimen-project.json", {"schema_version": 1, "system": "qimen",
                   "mode": "training", "pack": "materials.json"})
        environment = patch.dict(os.environ, {"QIMEN_BUNDLE_ROOT": str(ROOT)})
        environment.start()
        self.addCleanup(environment.stop)

    def write(self, name, value):
        (self.project / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def invoke(self, entry, *options, action="build", project=None):
        output, errors = io.StringIO(), io.StringIO()
        command = ["qimen", entry, action, "--project", str(project or self.project), *options]
        with patch.object(sys, "argv", command), redirect_stdout(output), redirect_stderr(errors):
            try:
                code = main()
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue() + errors.getvalue()

    def interrupt(self, run_id, *, approvals=None):
        def stop(request):
            raise KeyboardInterrupt("test interruption inside experiment")
        with patch.dict(HANDLERS, {"experiment.evidence": stop}):
            with self.assertRaises(KeyboardInterrupt):
                build_paper(project=self.project, pack=self.pack, run_id=run_id, approvals=approvals)
        return self.project / "paper-run" / run_id

    @staticmethod
    def snapshot(root):
        return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in root.rglob("*") if p.is_file()}

    def test_both_entries_restart_interrupted_step_without_repeating_completed_work(self):
        for entry in ("project", "paper"):
            with self.subTest(entry=entry):
                run = self.interrupt(entry)
                from cumcm_lab.agent.memory import RunMemory
                memory = RunMemory.resume(run / "checkpoints/checkpoint.json")
                completed = memory.plan_passed_step_ids()
                self.assertIn("model.formalize", completed)
                def forbidden(request):
                    self.fail("Completed capability executed again: " + request.capability)
                with patch.dict(HANDLERS, {name: forbidden for name in completed}):
                    code, text = self.invoke(entry, "--resume", "--run-id", entry)
                result = json.loads(text)
                self.assertEqual(code, 1, text)
                self.assertEqual(result["state"], "NEEDS_HUMAN", text)
                self.assertIn("experiment.evidence", result["completed_steps"])
                self.assertIn("resume_note", result)
                self.assertFalse((run / "final/MANIFEST.json").exists())
                if entry == "project":
                    latest = json.loads((self.project / "qimen-latest.json").read_text(encoding="utf-8"))
                    self.assertEqual(latest["run_dir"], str(run))
                    code, text = self.invoke(entry, action="status")
                    self.assertEqual(code, 0)
                    self.assertEqual(json.loads(text)["最近运行"]["state"], "NEEDS_HUMAN")

    def test_both_entries_accept_real_gate_reference_and_keep_saved_approvals(self):
        for entry in ("project", "paper"):
            for inherited in (False, True):
                with self.subTest(entry=entry, inherited=inherited):
                    run_id = entry + ("-inherited" if inherited else "-new")
                    self.interrupt(run_id, approvals={"delivery.staging": "test-original-decision"} if inherited else None)
                    extra = [] if inherited else ["--approve", "delivery.staging=test-new-decision"]
                    code, text = self.invoke(entry, "--resume", "--run-id", run_id, *extra)
                    self.assertEqual(code, 0, text)
                    self.assertEqual(json.loads(text)["state"], "COMPLETED")

    def test_changed_data_rejected_without_modifying_prior_run(self):
        data = self.project / "data.csv"
        data.write_text("x,y\n1,2\n", encoding="utf-8")
        self.pack["data_files"] = [str(data)]
        self.write("materials.json", self.pack)
        run = self.interrupt("changed-data")
        before = self.snapshot(run)
        data.write_text("x,y\n1,9\n", encoding="utf-8")
        for entry in ("project", "paper"):
            code, text = self.invoke(entry, "--resume", "--run-id", run.name)
            self.assertEqual(code, 2, text)
            self.assertIn("SOURCE_CHANGED_REAUDIT_DATA", text)
            self.assertEqual(self.snapshot(run), before)
        self.assertFalse((self.project / "logs/cli-internal-error.log").exists())

    def test_changed_pack_rejected_by_project_and_explicit_paper_pack(self):
        run = self.interrupt("changed-pack")
        before = self.snapshot(run)
        changed = {**self.pack, "title": "Different scientific material"}
        self.write("materials.json", changed)
        for entry in ("project", "paper"):
            extra = ["--pack", str(self.project / "materials.json")] if entry == "paper" else []
            code, text = self.invoke(entry, "--resume", "--run-id", run.name, *extra)
            self.assertEqual(code, 2, text)
            self.assertIn("RESUME_INPUTS_CHANGED", text)
            self.assertEqual(self.snapshot(run), before)

    def test_unchanged_insight_file_without_final_newline_can_resume(self):
        source = self.project / "insight.txt"
        source.write_bytes(self.pack["user_insight"].encode("utf-8"))
        self.pack["insight_file"] = str(source)
        self.write("materials.json", self.pack)
        run = self.interrupt("insight-source")
        index = json.loads((run / "inputs/INPUT_INDEX.json").read_text(encoding="utf-8"))
        row = next(row for row in index["catalog"] if row.get("source") == str(source))
        self.assertEqual(row["source_sha256"], sha256_file(source))
        self.assertEqual(row["sha256"], sha256_file(Path(row["dest"])))
        code, text = self.invoke("project", "--resume", "--run-id", run.name)
        self.assertEqual(code, 1, text)
        self.assertEqual(json.loads(text)["state"], "NEEDS_HUMAN")
        code, text = self.invoke("project", action="status")
        self.assertNotIn("来源变更", text)
        source.write_text("changed idea", encoding="utf-8")
        before = self.snapshot(run)
        code, text = self.invoke("paper", "--resume", "--run-id", run.name)
        self.assertEqual(code, 2, text)
        self.assertIn("SOURCE_CHANGED_REAUDIT_DATA", text)
        self.assertEqual(before, self.snapshot(run))

    def test_missing_run_id_or_checkpoint_does_not_create_project(self):
        absent = self.project / "absent"
        for entry in ("project", "paper"):
            for options in (("--resume",), ("--resume", "--run-id", "missing")):
                with self.subTest(entry=entry, options=options):
                    code, text = self.invoke(entry, *options, project=absent)
                    self.assertEqual(code, 2, text)
                    self.assertFalse(absent.exists())

    def test_project_init_and_status_reject_build_only_flags(self):
        before = self.snapshot(self.project)
        for action in ("init", "status"):
            for flags in (("--resume", "--run-id", "r1"), ("--approve", "delivery.staging=x")):
                code, text = self.invoke("project", *flags, action=action)
                self.assertEqual(code, 2, text)
                self.assertEqual(before, self.snapshot(self.project))

    def test_empty_approval_tokens_are_rejected_before_execution(self):
        before = self.snapshot(self.project)
        for entry in ("project", "paper"):
            for token in ("delivery.staging=", "=reference", " = ", "missing-separator"):
                with patch("cumcm_lab.paper_agent.pipeline.build_paper", side_effect=AssertionError("must not run")):
                    code, text = self.invoke(entry, "--approve", token)
                self.assertEqual(code, 2, text)
                self.assertIn("APPROVE_TOKEN_MUST_BE_STEP_EQUALS_REF", text)
                self.assertEqual(before, self.snapshot(self.project))

    def test_conflicting_resume_inputs_fail_before_loading_checkpoint(self):
        source = self.project / "idea.txt"
        source.write_text("idea", encoding="utf-8")
        before = self.snapshot(self.project)
        for extra, reason in ((["--insight", str(source), "--insight-text", "idea"], "RESUME_AMBIGUOUS"),
                              (["--insight", str(self.project / "missing.txt")], "RESUME_INSIGHT_FILE_MISSING"),
                              (["--insight-text", ""], "RESUME_INSIGHT_TEXT_EMPTY"),
                              (["--existing-paper", "new.docx"], "RESUME_EXISTING_PAPER")):
            code, text = self.invoke("paper", "--resume", "--run-id", "r1", *extra)
            self.assertEqual(code, 2, text)
            self.assertIn(reason, text)
            self.assertEqual(before, self.snapshot(self.project))


if __name__ == "__main__":
    unittest.main()
