"""Read-only progress over existing QIMEN records and real files."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.qimen_project import main
from cumcm_lab.paper_agent.evidence_freshness import review_subject
from cumcm_lab.paper_agent.project_pack import normalize_pack
from cumcm_lab.paper_agent.io import sha256_file


class ProjectStatusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="qimen-status-")
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.run = self.project / "paper-run/r1"
        self.write("qimen-project.json", {"schema_version": 1, "system": "qimen", "mode": "training", "pack": "materials.json"})
        self.write("materials.json", {"system": "qimen", "title": "隔离项目", "data_files": ["data.csv"]})
        (self.project / "data.csv").write_text("x,y\n1,2\n", encoding="utf-8")

    def write(self, rel, value):
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def ready(self):
        self.write("qimen-latest.json", {"run_dir": str(self.run), "state": "COMPLETED", "completed_steps": ["paper.content"], "pdf": str(self.run / "paper/candidate.pdf")})
        self.write("paper-run/r1/state/run.json", {"status": "COMPLETED", "completed_steps": ["paper.content"], "interventions": [{"gate": "delivery.staging", "token": "keep"}]})
        self.write("paper-run/r1/inputs/project-pack.json", normalize_pack(json.loads((self.project / "materials.json").read_text(encoding="utf-8")), base=self.project))
        self.write("paper-run/r1/inputs/INPUT_INDEX.json", {"catalog": [{"source": str(self.project / "data.csv"), "sha256": sha256_file(self.project / "data.csv"), "present": True}]})
        for rel, content in (("tables/results.csv", "method,value\nbaseline,2\n"), ("paper/candidate.md", "# 候选稿\n实际结果"), ("paper/candidate.pdf", "%PDF-test")):
            path = self.run / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self.write("paper-run/r1/paper/sections.json", {"abstract": "实际结果"})
        self.write("paper-run/r1/reviews/review.json", {"passed": True, "math_ok": True, "numeric_ok": True, "evidence_ok": True, "findings": [], "subject_snapshot": review_subject(self.run)})

    def invoke(self, project=None):
        output = io.StringIO()
        with redirect_stdout(output), patch("cumcm_lab.paper_agent.pipeline.build_paper", side_effect=AssertionError("status must not build")):
            code = main(["status", "--project", str(project or self.project)])
        return code, json.loads(output.getvalue())

    def test_normal_project(self):
        self.ready()
        code, result = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(set(result), {"当前项目", "最近运行", "已完成", "现有成果", "尚未核验或已失效", "下一步"})
        self.assertEqual(result["当前项目"]["path"], str(self.project.resolve()))
        self.assertEqual(result["最近运行"]["scientific_review"], "当前审查通过")
        self.assertIn("paper.content", result["已完成"])
        self.assertIn(str(self.run / "tables/results.csv"), result["现有成果"]["结果表"])
        self.assertIn(str(self.run / "paper/candidate.md"), result["现有成果"]["可修改稿"])

    def test_no_run(self):
        code, result = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(result["最近运行"], "尚无运行")
        self.assertEqual(result["已完成"], [])
        self.assertIn("未知", str(result["尚未核验或已失效"]))

    def test_missing_artifact_does_not_count_as_available(self):
        self.ready()
        (self.run / "paper/candidate.pdf").unlink()
        _, result = self.invoke()
        self.assertEqual(result["现有成果"]["导出文件"], [])
        self.assertIn("产物缺失", str(result["尚未核验或已失效"]))

    def test_changed_sources_invalidate_review(self):
        self.ready()
        (self.project / "data.csv").write_text("x,y\n1,9\n", encoding="utf-8")
        _, result = self.invoke()
        self.assertEqual(result["最近运行"]["scientific_review"], "已失效")
        self.assertIn("来源变更", str(result["尚未核验或已失效"]))
        self.assertTrue((self.run / "paper/candidate.md").is_file())

    def test_changed_materials_invalidate_review(self):
        self.ready()
        self.write("materials.json", {"system": "qimen", "title": "新材料"})
        _, result = self.invoke()
        self.assertEqual(result["最近运行"]["scientific_review"], "已失效")

    def test_corrupt_records_are_unknown_not_passed(self):
        for rel, text in (("qimen-latest.json", "{"), ("qimen-latest.json", "[]"), ("paper-run/r1/reviews/review.json", "null"), ("paper-run/r1/state/run.json", "{")):
            with self.subTest(rel=rel, text=text):
                self.ready()
                (self.project / rel).write_text(text, encoding="utf-8")
                code, result = self.invoke()
                self.assertEqual(code, 0)
                self.assertIn("记录损坏", str(result["尚未核验或已失效"]))
                self.assertIn("未知", str(result))

    def test_wrong_project_path(self):
        code, result = self.invoke(self.project / "absent")
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse((self.project / "absent").exists())

    def test_interrupted_newer_run_reads_completed_checkpoint_steps(self):
        from cumcm_lab.paper_agent.pipeline import build_paper
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        from tests.test_paper_fidelity_closeout import fixture
        self.ready()
        pack, _ = fixture()
        pack["system"] = "qimen"
        self.write("materials.json", pack)
        def stop(request):
            raise KeyboardInterrupt("interrupted experiment")
        with patch.dict(HANDLERS, {"experiment.evidence": stop}):
            with self.assertRaises(KeyboardInterrupt):
                build_paper(project=self.project, pack=pack, run_id="newer")
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        code, result = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(result["最近运行"]["path"], str(self.project / "paper-run/newer"))
        self.assertIn("model.formalize", result["已完成"])
        self.assertNotIn("experiment.evidence", result["已完成"])
        self.assertEqual(result["现有成果"]["导出文件"], [])
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_real_cli_reads_artifacts_without_changing_any_project_file(self):
        self.ready()
        def snapshot():
            return {p.relative_to(self.project).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) for p in self.project.rglob("*") if p.is_file()}
        before = snapshot()
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, "-B", "-m", "cumcm_lab.qimen_cli", "project", "status", "--project", str(self.project)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        result = json.loads(proc.stdout)
        self.assertIn(str(self.run / "tables/results.csv"), result["现有成果"]["结果表"])
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
