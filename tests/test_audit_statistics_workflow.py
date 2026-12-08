from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "audit_statistics_workflow.py"
SPEC = importlib.util.spec_from_file_location("audit_statistics_workflow", MODULE_PATH)
assert SPEC is not None
assert SPEC.loader is not None
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class SourceTests(unittest.TestCase):
    def test_returns_git_source_when_command_succeeds(self) -> None:
        result = subprocess.CompletedProcess(
            args=["git", "show"], returncode=0, stdout="source = 'git'\n", stderr=""
        )
        with patch.object(AUDIT.subprocess, "run", return_value=result):
            self.assertEqual(AUDIT._source("main"), "source = 'git'\n")

    def test_reports_actionable_git_unavailable_error(self) -> None:
        unavailable = FileNotFoundError(2, "No such file or directory", "git")
        with patch.object(AUDIT.subprocess, "run", side_effect=unavailable):
            with self.assertRaisesRegex(RuntimeError, "git executable is not available") as caught:
                AUDIT._source("main")
        self.assertIn("git", str(caught.exception))

    def test_reports_stderr_or_stdout_from_failed_git_command(self) -> None:
        for stderr, stdout, expected in (
            ("fatal: invalid object", "", "fatal: invalid object"),
            ("", "git diagnostic on stdout", "git diagnostic on stdout"),
        ):
            with self.subTest(stderr=stderr, stdout=stdout):
                result = subprocess.CompletedProcess(
                    args=["git", "show"], returncode=128, stdout=stdout, stderr=stderr
                )
                with patch.object(AUDIT.subprocess, "run", return_value=result):
                    with self.assertRaisesRegex(RuntimeError, expected):
                        AUDIT._source("main")

    def test_v051_reads_loose_object_when_git_command_fails(self) -> None:
        content = b"source = 'loose object'\n"
        object_path_parts = (AUDIT.ORIGINAL_BLOB_V051[:2], AUDIT.ORIGINAL_BLOB_V051[2:])
        result = subprocess.CompletedProcess(
            args=["git", "show"], returncode=128, stdout="", stderr="fatal: git unavailable"
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            object_path = temporary_root / ".git" / "objects" / object_path_parts[0] / object_path_parts[1]
            object_path.parent.mkdir(parents=True)
            object_path.write_bytes(
                zlib.compress(f"blob {len(content)}".encode("ascii") + b"\0" + content)
            )
            with (
                patch.object(AUDIT, "ROOT", temporary_root),
                patch.object(AUDIT.subprocess, "run", return_value=result),
            ):
                self.assertEqual(AUDIT._source("v0.5.1"), content.decode("utf-8"))

    def test_v051_missing_loose_object_explains_packed_object_path(self) -> None:
        result = subprocess.CompletedProcess(
            args=["git", "show"], returncode=128, stdout="", stderr="fatal: bad revision"
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch.object(AUDIT, "ROOT", Path(temporary_directory)),
                patch.object(AUDIT.subprocess, "run", return_value=result),
            ):
                with self.assertRaisesRegex(RuntimeError, "may be packed") as caught:
                    AUDIT._source("v0.5.1")
        self.assertIn("fatal: bad revision", str(caught.exception))
        self.assertIn("unpack that object", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
