from __future__ import annotations

import ast
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.benchmark.model import (
    BenchmarkCase,
    BenchmarkRun,
    BenchmarkValidationError,
    FailureRecord,
)
from cumcm_lab.benchmark.runner import BenchmarkRunner, BenchmarkRunnerError
from cumcm_lab.history.archives import extract_archive


REPO_ROOT = Path(__file__).resolve().parents[1]
TYPESETTER_SCRIPTS = REPO_ROOT / ".agents" / "skills" / "qimen-typesetter" / "scripts"


def _load_script_module(name: str, path: Path):
    checks_dir = str(TYPESETTER_SCRIPTS / "checks")
    added = False
    if checks_dir not in sys.path:
        sys.path.insert(0, checks_dir)
        added = True
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        if added and checks_dir in sys.path:
            sys.path.remove(checks_dir)


class MainOuterAuditRegressionTests(unittest.TestCase):
    def test_check_result_consistency_accepts_arbitrary_result_keys(self) -> None:
        script = TYPESETTER_SCRIPTS / "checks" / "check_result_consistency.py"
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "results").mkdir()
            (proj / "results" / "final_results.json").write_text(
                json.dumps({"schema_version": 1, "results": {"q1_objective": 42.5, "q2_rmse": 1.25}}),
                encoding="utf-8",
            )
            (proj / "paper.md").write_text(
                "问题一目标值为 42.50，问题二测试集 RMSE 为 1.25。\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

            (proj / "paper.md").write_text("问题一目标值为 99.0。\n", encoding="utf-8")
            proc_fail = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)

    def test_check_latex_log_detects_fatal_errors_and_passes_clean_log(self) -> None:
        script = TYPESETTER_SCRIPTS / "checks" / "check_latex_log.py"
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            paper = proj / "论文"
            paper.mkdir()
            (paper / "main.log").write_text("This is XeTeX, output written on main.pdf.\n", encoding="utf-8")
            proc_ok = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stdout + proc_ok.stderr)

            (paper / "main.log").write_text("! Undefined control sequence.\n", encoding="utf-8")
            proc_fail = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)

    def test_check_paper_layout_whitespace_flags_disallowed_breaks(self) -> None:
        script = TYPESETTER_SCRIPTS / "checks" / "check_paper_layout_whitespace.py"
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            paper = proj / "论文"
            paper.mkdir()
            (paper / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nClean body.\n\\end{document}\n",
                encoding="utf-8",
            )
            proc_ok = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj), "--frozen-content"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stdout + proc_ok.stderr)

            (paper / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nText\\vfill More.\n\\end{document}\n",
                encoding="utf-8",
            )
            proc_fail = subprocess.run(
                [sys.executable, "-B", str(script), "--project", str(proj), "--frozen-content"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)

    def test_thesis_template_loads_listings_package(self) -> None:
        tex = (REPO_ROOT / "templates" / "thesis" / "main.tex").read_text(encoding="utf-8")
        self.assertIn("listings", tex)
        self.assertIn("\\lstset{", tex)

    def test_history_archives_bsdtar_extracts_bracket_filenames(self) -> None:
        tar = shutil.which("tar") or shutil.which("bsdtar")
        if not tar:
            self.skipTest("bsdtar not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            member_file = root / "data[1].csv"
            member_file.write_text("col1,col2\n10,20\n", encoding="utf-8")
            archive_path = root / "sample.7z"
            created = subprocess.run(
                [tar, "-a", "-cf", str(archive_path), "-C", str(root), "data[1].csv"],
                capture_output=True,
                check=False,
            )
            if created.returncode != 0:
                self.skipTest("system tar cannot create .7z fixture")
            work_dir = root / "work"
            result = extract_archive(archive_path, work_dir)
            self.assertTrue(result.readable)
            extracted = Path(result.extracted_root) / "data[1].csv"
            self.assertTrue(extracted.is_file())
            self.assertIn("10,20", extracted.read_text(encoding="utf-8"))

    def test_benchmark_runner_blocks_path_traversal_and_bool_integers(self) -> None:
        with self.assertRaises(BenchmarkValidationError):
            BenchmarkCase(
                case_id="CASE-01",
                problem_name="Demo",
                problem_source="UnitTest",
                problem_year=True,  # type: ignore[arg-type]
                problem_category="OPTIMIZATION",
                is_unseen=True,
                input_artifacts=(),
                expected_outputs=(),
                human_intervention_allowed=False,
                time_budget=None,
                compute_budget=None,
                model_budget=None,
            ).validate()

        with self.assertRaises(BenchmarkValidationError):
            BenchmarkCase(
                case_id="CASE-01",
                problem_name="Demo",
                problem_source="UnitTest",
                problem_year=2025,
                problem_category="OPTIMIZATION",
                is_unseen=True,
                input_artifacts=(),
                expected_outputs=(),
                human_intervention_allowed=False,
                time_budget=True,  # type: ignore[arg-type]
                compute_budget=None,
                model_budget=None,
            ).validate()

        with self.assertRaises(BenchmarkValidationError):
            BenchmarkRun(run_id="RUN-01", case_id="CASE-01", experiment_count=True).validate()  # type: ignore[arg-type]

        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(Path(tmp) / "bench")
            case = BenchmarkCase(
                case_id="CASE-01",
                problem_name="Demo",
                problem_source="UnitTest",
                problem_year=2025,
                problem_category="OPTIMIZATION",
                is_unseen=True,
                input_artifacts=(),
                expected_outputs=(),
                human_intervention_allowed=False,
                time_budget=None,
                compute_budget=None,
                model_budget=None,
            )
            runner.init_run(case, "RUN-01")
            with self.assertRaises(BenchmarkRunnerError):
                runner.load_run("../../outside")
            with self.assertRaises(BenchmarkRunnerError):
                runner.record_failure(
                    "../../outside",
                    FailureRecord(
                        failure_type="SOLVER_FAILURE",
                        stage="SOLVER",
                        message="err",
                        recoverable=True,
                    ),
                )
            with self.assertRaises(BenchmarkRunnerError):
                runner.record_human_intervention("../../outside", "manual check")
            with self.assertRaises(BenchmarkRunnerError):
                runner.record_experiments("RUN-01", successful=True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
