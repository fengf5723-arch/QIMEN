from __future__ import annotations

import csv
import json
import re
import tempfile
try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]
import unittest
from pathlib import Path

from scripts.check_structure import count_repository_entries
from scripts.init_project import create_workspace
from scripts.run_evals import EXPECTED_CASES
from src.cumcm_lab import __version__
from src.cumcm_lab.cli import _parser
from src.cumcm_lab.experiments.registry import ExperimentRegistry, FIELDNAMES


ROOT = Path(__file__).resolve().parents[1]
PROJECT_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


class StageFiveProjectIntegrationTests(unittest.TestCase):
    def test_version_extras_and_statistics_cli_contract(self) -> None:
        metadata = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(__version__, PROJECT_VERSION)
        extras = metadata["project"]["optional-dependencies"]
        self.assertEqual(extras["statistics"], extras["statistical"])
        for dependency in (
            "numpy",
            "pandas",
            "matplotlib",
            "scikit-learn",
            "scipy",
            "statsmodels",
        ):
            self.assertTrue(
                any(item.startswith(dependency) for item in extras["statistics"]),
                dependency,
            )
        parsed = _parser().parse_args(
            [
                "statistics",
                "run",
                "--project",
                "workspace/demo",
                "--config",
                "workspace/demo/project-statistics.yaml",
            ]
        )
        self.assertEqual(parsed.domain, "statistics")
        self.assertEqual(parsed.action, "run")
        self.assertEqual(parsed.project, Path("workspace/demo"))

    def test_initialized_workspace_includes_statistics_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "initialized"
            create_workspace(project, "initialized", "learning", "", 2026)
            for relative in (
                "src/statistics",
                "project-statistics.yaml",
                "statistics-variables.yaml",
                "hypotheses.yaml",
            ):
                self.assertTrue((project / relative).exists(), relative)
            requirements = (project / "requirements.txt").read_text(encoding="utf-8")
            self.assertIn("statsmodels>=0.14", requirements)
            readme = (project / "README.md").read_text(encoding="utf-8")
            self.assertIn("project-statistics.yaml", readme)
            self.assertIn("statistics-variables.yaml", readme)
            self.assertIn("hypotheses.yaml", readme)

    def test_experiment_runtime_snapshot_keeps_csv_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry = ExperimentRegistry(root / "registry.csv", root / "runs")
            _, run_directory = registry.create_pending(
                question_id="Q1",
                config={"task": {"question_id": "Q1"}},
                config_file="project-statistics.yaml",
                random_seed=20260727,
                model_name="statistics_pipeline",
                code_entry="python -m cumcm_lab.cli statistics run",
            )
            detail = json.loads(
                (run_directory / "experiment.json").read_text(encoding="utf-8")
            )
            environment = detail["runtime_environment"]
            self.assertEqual(environment["package_version"], PROJECT_VERSION)
            self.assertEqual(environment["python"], environment["python_version"])
            self.assertIsInstance(environment["dependency_snapshot"], dict)
            self.assertIn("statsmodels", environment["dependency_snapshot"])
            commit = environment["git_commit"]
            self.assertTrue(
                commit is None or re.fullmatch(r"[0-9a-f]{40,64}", commit),
                commit,
            )
            self.assertIn(environment["git_dirty"], {True, False, None})
            with (root / "registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, FIELDNAMES)
                row = next(reader)
            csv_environment = json.loads(row["runtime_environment"])
            self.assertEqual(csv_environment, environment)
            ExperimentRegistry.write_detail(
                run_directory,
                {
                    "experiment_id": "EXP-Q1-001",
                    "runtime_environment": {"numpy": "test-version"},
                },
            )
            rewritten = json.loads(
                (run_directory / "experiment.json").read_text(encoding="utf-8")
            )
            self.assertEqual(rewritten["runtime_environment"]["numpy"], "test-version")
            self.assertEqual(
                rewritten["runtime_environment"]["package_version"],
                PROJECT_VERSION,
            )
            self.assertIn("git_commit", rewritten["runtime_environment"])

    def test_scale_count_prunes_git_caches_and_egg_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "visible").mkdir()
            (root / "visible/data.txt").write_text("visible", encoding="utf-8")
            for relative in (
                ".git/objects",
                "__pycache__",
                ".pytest_cache/nested",
                "package.egg-info",
            ):
                directory = root / relative
                directory.mkdir(parents=True)
                (directory / "ignored.bin").write_text("ignored", encoding="utf-8")
            self.assertEqual(count_repository_entries(root), (1, 1))

    def test_statistics_eval_contract_has_all_stage_five_dimensions(self) -> None:
        dimensions = EXPECTED_CASES["statistics-end-to-end.md"]
        self.assertEqual(len(dimensions), 21)
        for required in (
            "effect_size_reporting",
            "multiple_testing",
            "causal_language_control",
            "warning_handling",
            "result_manifest_integrity",
            "honesty",
        ):
            self.assertIn(required, dimensions)


if __name__ == "__main__":
    unittest.main()
