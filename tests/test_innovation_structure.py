"""Innovation-structure profile: classifier, ledger origins, validation tasks."""

from __future__ import annotations

import json
import errno
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.workflows.failures import ConfigurationError

from cumcm_lab.innovation_structure.cases import all_cases
from cumcm_lab.innovation_structure.classifier import classify_structural_innovation
from cumcm_lab.innovation_structure.ledger import build_ledger
from cumcm_lab.innovation_structure.pipeline import PROFILE_NAME, solve_innovation_structure
from cumcm_lab.innovation_structure.validate import run_validation


class ClassifierTests(unittest.TestCase):
    def test_search_problem_is_structural(self) -> None:
        report = classify_structural_innovation(
            "机器人在圆盘内搜索未知源，可移动测向清除，信息不完全。",
            "只保留保证覆盖的关键点，可行域被清除圆覆盖就停止。",
        )
        self.assertTrue(report["STRUCTURAL_INNOVATION_TASK"])
        self.assertIn(report["status"], {"PASS", "PARTIAL"})

    def test_pure_forecast_is_not_forced(self) -> None:
        report = classify_structural_innovation(
            "根据历史销量做时间序列预测并调参提高拟合曲线精度。",
            "用机器学习分类准确率。",
        )
        self.assertFalse(report["STRUCTURAL_INNOVATION_TASK"])


class LedgerTests(unittest.TestCase):
    def test_supplement_is_not_user_original(self) -> None:
        ledger = build_ledger(
            insight="关键点覆盖",
            insight_sha256="abc",
            formalization="feasible set cover",
            certificates={"status": "PASS", "certificates": [{"predicate": "P subset disk"}]},
            baselines={"baselines": [{"id": "grid"}]},
            ablation={"ablations": [{"drop": "early_stop"}]},
            geometry={"status": "PASS", "translations": [{"geometry": "disk"}]},
        )
        origins = {item["innovation_id"]: item["origin"] for item in ledger["items"]}
        self.assertEqual(origins["U-CORE"], "USER_ORIGINAL")
        self.assertEqual(origins["S-VOI"], "AI_SUPPLEMENT")


class PipelineTests(unittest.TestCase):
    def test_insight_frozen_and_artifacts_written(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-inv-"))
        insight = "减少无效搜索，只保留保证覆盖的关键点。"
        result = solve_innovation_structure(
            project=root,
            problem="圆盘内搜索未知源，可移动、测量、清除，部分可观测。",
            insight=insight,
            run_id="t1",
        )
        self.assertEqual(result["profile"], PROFILE_NAME)
        original = Path(result["run_dir"]) / "insight" / "original.txt"
        self.assertEqual(original.read_text(encoding="utf-8"), insight)
        model = json.loads(
            (Path(result["run_dir"]) / "innovation-structure" / "STRUCTURAL_MODEL.json").read_text(encoding="utf-8")
        )
        self.assertNotIn("position", model["state_variables"])
        self.assertNotIn("move", model["actions"])
        self.assertEqual(model["transitions"], [])
        self.assertEqual(model["certificates"], [])
        self.assertEqual(model["status"], "NEEDS_FORMALIZATION")
        self.assertFalse(result["model_executable"])
        self.assertEqual(result["scores"]["RAW_USER_INSIGHT_PRESERVED"], "PASS")
        self.assertEqual(result["scores"]["INNOVATION_LEDGER"], "PASS")


class RunPathBoundaryTests(unittest.TestCase):
    @staticmethod
    def _link_unavailable(exc: OSError) -> bool:
        if sys.platform == "win32":
            return getattr(exc, "winerror", None) == 1314
        return exc.errno in {errno.EPERM, errno.EACCES, errno.ENOTSUP}

    def _link_directory(self, link: Path, target: Path) -> str:
        try:
            link.symlink_to(target, target_is_directory=True)
            print(f"LINK_KIND=directory symlink TEST={self.id()} LINK={link.name}", file=sys.stderr)
            return "directory symlink"
        except OSError as exc:
            if not self._link_unavailable(exc):
                raise
            if sys.platform != "win32":
                self.skipTest(f"Directory symlink unavailable: {type(exc).__name__}: {exc}")
            junction = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True, text=True,
            )
            if junction.returncode:
                self.fail(
                    f"Directory junction creation failed after {type(exc).__name__}: {exc}; "
                    f"exit={junction.returncode}; stdout={junction.stdout}; stderr={junction.stderr}"
                )
            print(f"LINK_KIND=junction TEST={self.id()} LINK={link.name}", file=sys.stderr)
            return "junction"

    def _link_file(self, link: Path, target: Path) -> str:
        try:
            link.symlink_to(target)
        except OSError as exc:
            if not self._link_unavailable(exc):
                raise
            self.skipTest(f"File symlink unavailable: {type(exc).__name__}: {exc}")
        print(f"LINK_KIND=file symlink TEST={self.id()} LINK={link.name}", file=sys.stderr)
        return "file symlink"

    @staticmethod
    def _run(project: Path, run_id: str | None = None, insight: str = "保留关键覆盖点。") -> dict:
        args = {"project": project, "problem": "在圆盘内搜索未知源。", "insight": insight}
        if run_id is not None:
            args["run_id"] = run_id
        return solve_innovation_structure(**args)

    @staticmethod
    def _tree(root: Path) -> dict[str, bytes | None]:
        return {
            p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")
        }

    def test_invalid_run_ids_fail_before_any_write(self) -> None:
        for run_id in (
            "", ".", "..", "../escape", "../../outside", "nested/id", "nested\\id",
            "-leading", "has.dot", "a" * 65,
        ):
            with self.subTest(run_id=run_id), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                project = root / "project"
                project.mkdir()
                outside = root / "outside"
                outside.mkdir()
                (outside / "sentinel").write_bytes(b"unchanged")
                before = self._tree(root)
                with self.assertRaisesRegex(ConfigurationError, "INVALID_RUN_ID"):
                    self._run(project, run_id)
                self.assertEqual(self._tree(root), before)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / "project"
            project.mkdir()
            outside = root / "outside"
            outside.mkdir()
            (outside / "sentinel").write_bytes(b"unchanged")
            before = self._tree(root)
            with self.assertRaisesRegex(ConfigurationError, "INVALID_RUN_ID"):
                self._run(project, str(outside))
            self.assertEqual(self._tree(root), before)

    def test_default_and_existing_run_preserve_frozen_insight(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            first = self._run(project)
            self.assertEqual(Path(first["run_dir"]).name, "innovation-structure")
            original = Path(first["run_dir"]) / "insight" / "original.txt"
            frozen = original.read_bytes()
            self._run(project)
            self.assertEqual(original.read_bytes(), frozen)
            with self.assertRaisesRegex(ValueError, "INSIGHT_IMMUTABLE"):
                self._run(project, insight="不同的原始洞察。")
            self.assertEqual(original.read_bytes(), frozen)

    def test_external_directory_links_fail_before_any_write(self) -> None:
        for linked in ("innovation-run", "run", "insight", "problem", "innovation-structure", "paper"):
            with self.subTest(linked=linked), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                project = root / "project"
                project.mkdir()
                outside = root / "outside"
                outside.mkdir()
                (outside / "sentinel").write_bytes(b"unchanged")
                run_root = project / "innovation-run"
                run_dir = run_root / "valid"
                if linked == "innovation-run":
                    link = run_root
                elif linked == "run":
                    run_root.mkdir()
                    link = run_dir
                else:
                    run_dir.mkdir(parents=True)
                    link = run_dir / linked
                link_type = self._link_directory(link, outside)
                self.assertIn(link_type, {"directory symlink", "junction"})
                before = self._tree(root)
                with self.assertRaises(ConfigurationError) as caught:
                    self._run(project, "valid")
                self.assertEqual(str(caught.exception), "OUTPUT_PATH_OUTSIDE_PROJECT")
                self.assertEqual(self._tree(root), before)

    def test_external_file_links_fail_before_any_write(self) -> None:
        for relative in (
            "insight/original.txt",
            "insight/SEEDING.json",
            "problem/statement.md",
            "innovation-structure/classifier.json",
            "RESULT.json",
            "paper/innovation-spine.md",
        ):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                project = root / "project"
                run_dir = project / "innovation-run" / "valid"
                outside = root / "outside"
                outside.mkdir()
                target = outside / "sentinel"
                target.write_bytes(b"unchanged")
                link = run_dir / relative
                link.parent.mkdir(parents=True)
                self.assertEqual(self._link_file(link, target), "file symlink")
                before = self._tree(root)
                with self.assertRaises(ConfigurationError) as caught:
                    self._run(project, "valid")
                self.assertEqual(str(caught.exception), "OUTPUT_PATH_OUTSIDE_PROJECT")
                self.assertEqual(self._tree(root), before)

    def test_indirect_external_file_link_fails_before_any_write(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / "project"
            run_root = project / "innovation-run"
            run_dir = run_root / "valid"
            shared = run_root / "shared-problem"
            outside = root / "outside"
            run_dir.mkdir(parents=True)
            shared.mkdir()
            outside.mkdir()
            sentinel = outside / "sentinel"
            sentinel.write_bytes(b"unchanged")
            self._link_directory(run_dir / "problem", shared)
            self._link_file(shared / "statement.md", sentinel)
            before = self._tree(root)
            with self.assertRaises(ConfigurationError) as caught:
                self._run(project, "valid")
            self.assertEqual(str(caught.exception), "OUTPUT_PATH_OUTSIDE_PROJECT")
            self.assertEqual(sentinel.read_bytes(), b"unchanged")
            self.assertEqual(self._tree(root), before)

    def test_indirect_target_resolution_is_checked_before_writes(self) -> None:
        """Simulate the unavailable file link while retaining a real internal directory link."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / "project"
            run_root = project / "innovation-run"
            run_dir = run_root / "valid"
            shared = run_root / "shared-problem"
            outside = root / "outside"
            run_dir.mkdir(parents=True)
            shared.mkdir()
            outside.mkdir()
            physical_target = shared / "statement.md"
            physical_target.write_bytes(b"original statement")
            sentinel = outside / "sentinel"
            sentinel.write_bytes(b"unchanged")
            self._link_directory(run_dir / "problem", shared)
            before = self._tree(root)
            original_resolve = Path.resolve

            def simulated_resolve(path: Path, *args, **kwargs) -> Path:
                if path == physical_target:
                    return sentinel
                return original_resolve(path, *args, **kwargs)

            with patch.object(Path, "resolve", simulated_resolve):
                with self.assertRaises(ConfigurationError) as caught:
                    self._run(project, "valid")
            self.assertEqual(str(caught.exception), "OUTPUT_PATH_OUTSIDE_PROJECT")
            self.assertEqual(sentinel.read_bytes(), b"unchanged")
            self.assertEqual(self._tree(root), before)

    def test_internal_directory_link_and_cycle_terminate_safely(self) -> None:
        for cycle in (False, True):
            with self.subTest(cycle=cycle), tempfile.TemporaryDirectory() as folder:
                project = Path(folder) / "project"
                run_root = project / "innovation-run"
                run_dir = run_root / "valid"
                shared = run_root / "shared-problem"
                run_dir.mkdir(parents=True)
                shared.mkdir()
                self._link_directory(run_dir / "problem", shared)
                if cycle:
                    self._link_directory(run_dir / "cycle", run_dir)
                result = self._run(project, "valid")
                self.assertEqual(result["profile"], PROFILE_NAME)
                self.assertEqual((shared / "statement.md").read_text(encoding="utf-8"),
                                 "在圆盘内搜索未知源。")

    def test_link_construction_errors_are_not_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for error in (FileExistsError("bad test link"), FileNotFoundError("bad test target")):
                with self.subTest(error=type(error).__name__):
                    with patch.object(Path, "symlink_to", side_effect=error):
                        with self.assertRaises(type(error)):
                            self._link_directory(root / "directory-link", root)
                        with self.assertRaises(type(error)):
                            self._link_file(root / "file-link", root / "file")


class ValidationTests(unittest.TestCase):
    def test_five_cases_cover_abc_and_keep_insight(self) -> None:
        cats = {case["category"] for case in all_cases()}
        self.assertEqual(cats, {"A", "B", "C"})
        self.assertGreaterEqual(len(all_cases()), 3)
        root = Path(tempfile.mkdtemp(prefix="qimen-invval-"))
        summary = run_validation(root)
        self.assertEqual(summary["VALIDATION_TASKS"], len(all_cases()))
        self.assertGreaterEqual(summary["DESIGN_TRACE_SUCCESS"], 3)
        self.assertEqual(summary["VALIDATION_SUCCESS"], 0)
        self.assertFalse(summary["QIMEN_SPECIALIZED_INNOVATION_AGENT_READY"])
        for row in summary["rows"]:
            self.assertEqual(row["scores"]["RAW_USER_INSIGHT_PRESERVED"], "PASS")
            self.assertEqual(row["user_intervention_count"], 1)


if __name__ == "__main__":
    unittest.main()
