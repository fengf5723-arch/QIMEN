"""Phase 5: one-click paper DAG, CLI entry, and artefact provenance."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_agent.extract import EXISTING_PAPER, USER_INSIGHT, snapshot_btask_inputs
from cumcm_lab.paper_agent.pipeline import TEMPLATE_NAME, build_paper


INSIGHT = (
    "我最想把固定密集扫点改成“少量保证覆盖的骨架点 + 根据信息自适应加点”，"
    "并且某频道的定位区域一旦能被 20 m 清除圆完全覆盖，就立即停止继续测向。"
)


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="qimen-paper-")
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)

    def test_build_completes_with_delivery_approval(self) -> None:
        from tests.test_paper_fidelity_closeout import fixture
        from docx import Document
        pack, _ = fixture()
        old = self.project / "comparison.docx"
        doc = Document()
        doc.add_paragraph("COMPARISON_ONLY_DO_NOT_COPY")
        doc.save(old)
        pack["existing_paper"] = str(old)
        result = build_paper(
            pack=pack,
            project=self.project,
            insight_text=pack["user_insight"],
            approvals={"delivery.staging": "test-experiment-copy"},
            run_id="test1",
        )
        self.assertEqual(next(iter(result)), "artifacts")
        self.assertEqual(list(result["artifacts"]), ["结果表", "关键图", "可修改稿", "导出文件"])
        for paths in result["artifacts"].values():
            self.assertTrue(all(Path(path).is_file() for path in paths))
        self.assertIn(str(Path(result["run_dir"]) / "paper/candidate.md"), result["artifacts"]["可修改稿"])
        self.assertIn("不代表", result["completion_note"])
        self.assertEqual(result["state"], "COMPLETED", result)
        run_dir = Path(result["run_dir"])
        original = (run_dir / "insight" / "original.txt").read_text(encoding="utf-8")
        self.assertEqual(pack["user_insight"], original.strip())
        markdown = (run_dir / "paper" / "candidate.md").read_text(encoding="utf-8")
        self.assertIn(pack["idea_argument_trace"][0]["claim"], markdown)
        self.assertNotIn("COMPARISON_ONLY_DO_NOT_COPY", markdown)
        self.assertIn("摘要", markdown)
        index = json.loads((run_dir / "inputs" / "INPUT_INDEX.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index["existing_paper"]), 1)
        self.assertFalse(index["existing_paper"][0].get("copied_into_output"))
        self.assertTrue((run_dir / "final" / "MANIFEST.json").is_file())
        self.assertTrue((run_dir / "final" / "AI使用详情.md").is_file())
        docx = run_dir / "final" / "paper" / "final.docx"
        pdf = run_dir / "final" / "paper" / "final.pdf"
        self.assertTrue(docx.is_file() or pdf.is_file(), "need at least one rendered artefact")
        compare = json.loads((run_dir / "reviews" / "existing-paper-compare.json").read_text(encoding="utf-8"))
        self.assertFalse(compare.get("copied_existing_paper"))

    def test_missing_delivery_approval_stops_at_human_gate(self) -> None:
        from tests.test_paper_fidelity_closeout import fixture
        pack, _ = fixture()
        result = build_paper(pack=pack, project=self.project, run_id="test2")
        self.assertEqual(result["state"], "NEEDS_HUMAN", result)
        self.assertIn("delivery.staging", result.get("stop_reason", "") + "".join(result.get("human_required") or []))
        from unittest.mock import patch
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        forbidden = {key: lambda request: self.fail("Completed capability executed again")
                     for key in result["completed_steps"]}
        with patch.dict(HANDLERS, forbidden):
            resumed = build_paper(project=self.project, run_id="test2", resume=True,
                                  approvals={"delivery.staging": "test-resume-approval"})
        self.assertEqual(resumed["state"], "COMPLETED", resumed)

    def test_input_index_classifies_existing_paper_as_comparison_only(self) -> None:
        run_dir = self.project / "paper-run" / "class"
        run_dir.mkdir(parents=True)
        (run_dir / "inputs").mkdir()
        index = snapshot_btask_inputs(run_dir, user_insight=INSIGHT)
        self.assertGreaterEqual(index["counts"][USER_INSIGHT], 1)
        for row in index["catalog"]:
            if row["classification"] == EXISTING_PAPER:
                self.assertFalse(row.get("copied_into_output"))

    def test_existing_results_lists_only_files_without_copying_internal_logs(self):
        from cumcm_lab.paper_agent.pipeline import existing_results
        run = self.project / "paper-run/outputs"
        for rel in ("tables/result.csv", "tables/sensitivity.json", "figures/png/key.png",
                    "paper/candidate.md", "paper/main.tex", "paper/candidate.docx",
                    "paper/preview.pdf", "reviews/review.json", "cost/cost.json",
                    "paper/section-plan.md", "final/package.zip"):
            path = run / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test", encoding="utf-8")
        before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
        outputs = existing_results(run)
        self.assertEqual(len(outputs["结果表"]), 2)
        self.assertEqual(outputs["关键图"], [str(run / "figures/png/key.png")])
        self.assertEqual(len(outputs["可修改稿"]), 3)
        self.assertEqual(len(outputs["导出文件"]), 3)
        self.assertNotIn("review.json", str(outputs))
        self.assertNotIn("section-plan.md", str(outputs))
        self.assertEqual(before, {p: p.read_bytes() for p in run.rglob("*") if p.is_file()})


    def test_resume_skips_completed_steps_and_restarts_only_interrupted_step(self):
        from unittest.mock import patch
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        from tests.test_paper_fidelity_closeout import fixture
        pack, _ = fixture()
        calls = []
        real = dict(HANDLERS)
        interrupted = False
        def track(name):
            def invoke(request):
                nonlocal interrupted
                calls.append(name)
                if name == "experiment.evidence" and not interrupted:
                    interrupted = True
                    raise KeyboardInterrupt("simulated stop inside solver")
                return real[name](request)
            return invoke
        with patch.dict(HANDLERS, {name: track(name) for name in real}):
            with self.assertRaises(KeyboardInterrupt):
                build_paper(project=self.project, pack=pack, run_id="resume")
            before = list(calls)
            result = build_paper(project=self.project, run_id="resume", resume=True)
        self.assertEqual(result["state"], "NEEDS_HUMAN", result)
        for name in before:
            self.assertEqual(calls.count(name), 2 if name == "experiment.evidence" else 1, name)
        self.assertIn("不支持任意", result["resume_note"])
        self.assertEqual(calls.count("experiment.evidence"), 2)
        self.assertFalse((Path(result["run_dir"]) / "final/MANIFEST.json").exists())

    def test_resume_changed_data_requires_reaudit_and_keeps_old_files(self):
        from unittest.mock import patch
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        from tests.test_paper_fidelity_closeout import fixture
        pack, _ = fixture()
        data = self.project / "data.csv"
        data.write_text("x,y\n1,2", encoding="utf-8")
        pack["data_files"] = [str(data)]
        with patch.dict(HANDLERS, {"experiment.evidence": lambda request: (_ for _ in ()).throw(KeyboardInterrupt())}):
            with self.assertRaises(KeyboardInterrupt):
                build_paper(project=self.project, pack=pack, run_id="changed")
        root = self.project / "paper-run/changed"
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        data.write_text("x,y\n1,9", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SOURCE_CHANGED_REAUDIT_DATA"):
            build_paper(project=self.project, run_id="changed", resume=True)
        self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})



class TemplateTests(unittest.TestCase):
    def test_template_name_is_additive(self) -> None:
        from cumcm_lab.agent.planner import TEMPLATES

        self.assertIn("literature-enhanced-modeling", TEMPLATES)
        self.assertNotIn(TEMPLATE_NAME, TEMPLATES)


if __name__ == "__main__":
    unittest.main()
