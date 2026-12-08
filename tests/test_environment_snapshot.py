from __future__ import annotations

import hashlib
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.cumcm_lab.workflows.environment import git_snapshot


class EnvironmentSnapshotTests(unittest.TestCase):
    @staticmethod
    def _write_index(project: Path, tracked: Path) -> None:
        relative = tracked.relative_to(project).as_posix().encode("utf-8")
        payload = tracked.read_bytes()
        object_hash = hashlib.sha1(
            f"blob {len(payload)}\0".encode("ascii") + payload
        ).digest()
        stat = tracked.stat()
        entry = struct.pack(
            ">10I20sH",
            int(stat.st_ctime),
            0,
            int(stat.st_mtime),
            0,
            int(stat.st_dev) & 0xFFFFFFFF,
            int(stat.st_ino) & 0xFFFFFFFF,
            0o100644,
            int(getattr(stat, "st_uid", 0)) & 0xFFFFFFFF,
            int(getattr(stat, "st_gid", 0)) & 0xFFFFFFFF,
            len(payload),
            object_hash,
            len(relative),
        )
        entry += relative + b"\x00"
        entry += b"\x00" * ((-len(entry)) % 8)
        data = b"DIRC" + struct.pack(">II", 2, 1) + entry
        (project / ".git/index").write_bytes(data + hashlib.sha1(data).digest())

    def test_subprocess_free_git_snapshot_is_conservative_and_dirty_aware(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            (project / ".git/refs/heads").mkdir(parents=True)
            (project / ".git/info").mkdir(parents=True)
            commit = "a" * 40
            (project / ".git/HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )
            (project / ".git/refs/heads/main").write_text(
                f"{commit}\n", encoding="utf-8"
            )
            (project / ".git/info/exclude").write_text(
                "*.log\n", encoding="utf-8"
            )
            tracked = project / "tracked.txt"
            tracked.write_text("baseline\n", encoding="utf-8")
            self._write_index(project, tracked)

            with patch(
                "src.cumcm_lab.workflows.environment.shutil.which",
                return_value=None,
            ):
                self.assertEqual(git_snapshot([project]), (commit, False))
                (project / "ignored.log").write_text("ignored\n", encoding="utf-8")
                self.assertEqual(git_snapshot([project]), (commit, False))
                (project / "untracked.txt").write_text("new\n", encoding="utf-8")
                self.assertEqual(git_snapshot([project]), (commit, True))
                os.unlink(project / "untracked.txt")
                tracked.write_text("changed\n", encoding="utf-8")
                self.assertEqual(git_snapshot([project]), (commit, True))


if __name__ == "__main__":
    unittest.main()
