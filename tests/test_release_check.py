from __future__ import annotations

import sys
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import release_check


class ReleaseCheckTests(unittest.TestCase):
    def test_version_and_syntax_checks_pass(self) -> None:
        self.assertTrue(release_check.check_versions().passed)
        self.assertTrue(release_check.check_syntax().passed)

    def test_all_formal_skills_use_repository_local_validation(self) -> None:
        result = release_check.check_formal_skills()
        self.assertTrue(result.passed, result.detail)
        self.assertEqual("validated=13", result.detail)
        source = Path(release_check.__file__).read_text(encoding="utf-8")
        self.assertNotIn("quick_validate.py", source)

    def test_child_exit_code_is_preserved(self) -> None:
        result = release_check.run_command(
            [sys.executable, "-c", "raise SystemExit(7)"]
        )
        self.assertEqual(result.returncode, 7)

    def test_tree_hash_detects_content_change(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "a.txt"
            path.write_text("one", encoding="utf-8")
            first = release_check._tree_hash(root)
            path.write_text("two", encoding="utf-8")
            second = release_check._tree_hash(root)
            self.assertNotEqual(first, second)

    def test_git_index_fallback_reads_tracked_files_and_clean_tree(self) -> None:
        index_path = release_check._git_index_path(Path(release_check.ROOT))
        if index_path.is_file():
            indexed = release_check._read_git_index()
            self.assertIn("pyproject.toml", indexed)
            self.assertRegex(indexed["pyproject.toml"], r"^[0-9a-f]{40}$")
        else:
            with self.assertRaisesRegex(RuntimeError, "GIT_INDEX_UNAVAILABLE"):
                release_check._read_git_index()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "tracked.txt"
            content = b"tracked\n"
            path.write_bytes(content)
            object_id = hashlib.sha1(
                f"blob {len(content)}\0".encode("ascii") + content
            ).hexdigest()
            with patch.object(
                release_check,
                "_read_git_index",
                return_value={"tracked.txt": object_id},
            ):
                self.assertEqual(release_check._pure_worktree_status(root), [])
                path.write_text("changed\n", encoding="utf-8")
                self.assertEqual(
                    release_check._pure_worktree_status(root),
                    ["M tracked.txt"],
                )

    def test_git_index_fallback_rejects_unknown_version_and_corrupt_header(
        self,
    ) -> None:
        """Unknown index versions and bad headers must fail closed."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_dir = root / ".git"
            git_dir.mkdir()
            (git_dir / "index").write_bytes(b"DIRC" + struct.pack(">II", 4, 0))
            with self.assertRaisesRegex(RuntimeError, "supports v2/v3"):
                release_check._read_git_index(root)
            (git_dir / "index").write_bytes(b"NOTA")
            with self.assertRaisesRegex(RuntimeError, "Unsupported or corrupt"):
                release_check._read_git_index(root)

    def test_statistics_complexity_ignores_tmp_node_modules(self) -> None:
        """Ignore repository-local temp files, not a temp-named parent of the repo."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "tmp" / "project"
            workflows = (
                root / "src" / "cumcm_lab" / "statistics" / "workflows"
            )
            workflows.mkdir(parents=True)
            (root / "src" / "cumcm_lab" / "statistics" / "_workflow_methods.py").write_text(
                "x = 1\n",
                encoding="utf-8",
            )
            (workflows / "dispatcher.py").write_text("x = 1\n", encoding="utf-8")
            vendored = root / "tmp" / "node_modules" / "pkg" / "input.py"
            vendored.parent.mkdir(parents=True)
            vendored.write_text(
                "\n".join(f"x{i} = {i}" for i in range(3100)),
                encoding="utf-8",
            )
            with patch.object(release_check, "ROOT", root):
                self.assertTrue(release_check.check_statistics_complexity().passed)
            huge = root / "src" / "cumcm_lab" / "huge.py"
            huge.write_text(
                "\n".join(f"x{i} = {i}" for i in range(3100)),
                encoding="utf-8",
            )
            with patch.object(release_check, "ROOT", root):
                self.assertFalse(release_check.check_statistics_complexity().passed)


if __name__ == "__main__":
    unittest.main()
