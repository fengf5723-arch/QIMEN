from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class HistorySourceAuditTests(unittest.TestCase):
    def test_manifest_and_source_integrity_are_closed(self) -> None:
        audit = json.loads((ROOT / "knowledge/cumcm-history/source-audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["manifest_entry_count"], 66)
        self.assertEqual(audit["manifest_missing_files"], [])
        self.assertEqual(audit["manifest_hash_mismatches"], [])
        self.assertEqual(audit["independent_archive_failures"], [])
        self.assertEqual(audit["unreadable_file_count"], 0)
        self.assertEqual(audit["damaged_file_count"], 0)
        self.assertEqual(audit["missing_attachment_count"], 0)

    def test_all_official_problem_codes_are_present(self) -> None:
        metadata = list((ROOT / "knowledge/cumcm-history/problems").glob("*/*/problem-metadata.json"))
        self.assertEqual(len(metadata), 129)
        self.assertFalse(list((ROOT / "knowledge/cumcm-history/problems").glob("*/F")))


if __name__ == "__main__":
    unittest.main()
