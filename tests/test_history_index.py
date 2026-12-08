from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class HistoryIndexTests(unittest.TestCase):
    def test_index_metadata_and_jsonl_counts_match(self) -> None:
        index = ROOT / "knowledge/cumcm-history/index"
        metadata = json.loads((index / "index-metadata.json").read_text(encoding="utf-8"))
        for name, expected in metadata["record_counts"].items():
            actual = sum(bool(line.strip()) for line in (index / name).read_text(encoding="utf-8").splitlines())
            self.assertEqual(actual, expected, name)
        self.assertGreater(metadata["token_count"], 0)
        self.assertFalse(metadata["semantic_model_used"])


if __name__ == "__main__":
    unittest.main()
