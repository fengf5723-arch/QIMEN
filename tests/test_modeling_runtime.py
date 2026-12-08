from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.research_agent.runtime import figure_runtime_blocker
from cumcm_lab.runtime.base_style import BASE_STYLE_PROFILE, style_profile
from cumcm_lab.runtime.discovery import load_runtime_readiness, resolve_modeling_python
from scripts.check_modeling_runtime import run_doctor


class ModelingRuntimeTests(unittest.TestCase):
    def test_project_venv_has_highest_priority(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            python = project / ".venv" / "Scripts" / "python.exe"
            python.parent.mkdir(parents=True)
            python.write_bytes(b"fixture")
            resolved = resolve_modeling_python(project)
            self.assertEqual("project_venv", resolved.source)
            self.assertEqual(python.resolve(), resolved.executable)

    def test_unknown_config_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            config = project / "config"
            config.mkdir()
            (config / "modeling-runtime.json").write_text(
                json.dumps({"schema_version": 99, "python_command": None}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "schema_version"):
                resolve_modeling_python(project)

    def test_style_profile_is_injection_only(self) -> None:
        with style_profile(overrides={"lines.linewidth": 2.75}) as selected:
            import matplotlib as mpl

            self.assertEqual(BASE_STYLE_PROFILE, selected)
            self.assertEqual(2.75, mpl.rcParams["lines.linewidth"])
        with self.assertRaisesRegex(ValueError, "Unknown"):
            with style_profile("future-paper-style"):
                pass

    def test_doctor_generates_runtime_status(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            report = run_doctor(project / "unused-smoke", smoke=False, project_root=project)
            status_path = project / ".runtime" / "modeling-runtime-status.json"
            self.assertTrue(status_path.is_file())
            self.assertEqual(report, json.loads(status_path.read_text(encoding="utf-8")))
            readiness = load_runtime_readiness(project)
            self.assertEqual(report["MODELING_RUNTIME_READY"], readiness.modeling_runtime_ready)
            self.assertEqual(report["FIGURE_RUNTIME_READY"], readiness.figure_runtime_ready)
            self.assertEqual(report["DOCUMENT_RUNTIME_READY"], readiness.document_runtime_ready)

    def test_research_agent_reports_runtime_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            status = load_runtime_readiness(project)
            self.assertFalse(status.figure_runtime_ready)
            self.assertEqual(
                "RUNTIME_BLOCKER: FIGURE_RUNTIME_READY = FALSE",
                figure_runtime_blocker(project),
            )


if __name__ == "__main__":
    unittest.main()
