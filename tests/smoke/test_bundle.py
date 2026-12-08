"""Minimal checks shipped with, but not imported by, the runtime."""

from __future__ import annotations

import unittest
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.runtime.resources import bundle_resource, locate_bundle_root
from cumcm_lab.runtime.origin import inspect_runtime_origin


class PortableBundleSmoke(unittest.TestCase):
    def test_router_and_schema_are_inside_bundle(self) -> None:
        root = locate_bundle_root()
        self.assertTrue(bundle_resource(".agents", "skills", "qimen-router", "SKILL.md").is_file())
        self.assertTrue(bundle_resource("schemas", "project-state.schema.json").is_file())
        self.assertTrue(str(bundle_resource("schemas")).startswith(str(root)))

    def test_loaded_bundle_takes_precedence_over_stale_environment(self) -> None:
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder).resolve()
            (other / ".agents/skills/qimen-router").mkdir(parents=True)
            (other / ".agents/skills/qimen-router/SKILL.md").write_text("test", encoding="utf-8")
            (other / "pyproject.toml").write_text("[project]", encoding="utf-8")
            with patch.dict(os.environ, {"QIMEN_BUNDLE_ROOT": str(other)}):
                self.assertEqual(locate_bundle_root(), root)
                self.assertEqual(locate_bundle_root(other), other)
                self.assertEqual(inspect_runtime_origin()["status"], "PASS")
                self.assertEqual(inspect_runtime_origin(other)["status"], "ENVIRONMENT_CONTAMINATION")

    def test_script_bootstrap_prefers_its_own_bundle(self) -> None:
        from scripts._bootstrap import bootstrap_bundle
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder).resolve()
            (other / ".agents/skills/qimen-router").mkdir(parents=True)
            (other / ".agents/skills/qimen-router/SKILL.md").write_text("test", encoding="utf-8")
            (other / "pyproject.toml").write_text("[project]", encoding="utf-8")
            old_path = sys.path[:]
            self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
            with patch.dict(os.environ, {"QIMEN_BUNDLE_ROOT": str(other)}):
                self.assertEqual(bootstrap_bundle(root / "scripts/doctor.py"), root)
                self.assertEqual(Path(sys.path[0]), root / "src")
                self.assertEqual(os.environ["QIMEN_BUNDLE_ROOT"], str(root))
                self.assertEqual(os.environ["CUMCM_BUNDLE_ROOT"], str(root))

    def test_fast_draft_preview_prefers_its_own_bundle(self) -> None:
        import importlib.util

        root = Path(__file__).resolve().parents[2]
        script = root / ".agents/skills/qimen-typesetter/scripts/preview_fast_draft.py"
        spec = importlib.util.spec_from_file_location("qimen_preview_bootstrap", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        old_path = sys.path[:]
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"QIMEN_BUNDLE_ROOT": folder}):
            module._pin_qimen_src()
            self.assertEqual(Path(sys.path[0]), root / "src")
            self.assertEqual(os.environ["QIMEN_BUNDLE_ROOT"], str(root))


if __name__ == "__main__":
    unittest.main()
