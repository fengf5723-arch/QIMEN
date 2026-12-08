"""Tests for portable LibreOffice soffice resolution."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.cumcm_lab.history.documents import find_soffice


class FindSofficeTest(unittest.TestCase):
    def test_env_var_wins_when_file_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "soffice"
            fake.write_text("#!/bin/sh\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"CUMCM_SOFFICE": str(fake)}):
                self.assertEqual(find_soffice(), fake)

    def test_missing_env_var_file_falls_through(self):
        with mock.patch.dict(os.environ, {"CUMCM_SOFFICE": "Z:/nonexistent/soffice"}):
            with mock.patch("shutil.which", return_value="/usr/bin/soffice"):
                with mock.patch.object(Path, "is_file", return_value=False):
                    self.assertEqual(find_soffice(), Path("/usr/bin/soffice"))

    def test_path_lookup_used(self):
        env = {k: v for k, v in os.environ.items() if k != "CUMCM_SOFFICE"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("shutil.which", return_value="C:/Tools/soffice.exe"):
                self.assertEqual(find_soffice(), Path("C:/Tools/soffice.exe"))

    def test_returns_none_when_unavailable(self):
        env = {k: v for k, v in os.environ.items() if k != "CUMCM_SOFFICE"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("shutil.which", return_value=None):
                with mock.patch.object(Path, "is_file", return_value=False):
                    self.assertIsNone(find_soffice())


if __name__ == "__main__":
    unittest.main()
