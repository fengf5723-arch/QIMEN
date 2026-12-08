from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.history.queue import HistoryTask, TaskLedger


class HistoryCheckpointResumeTests(unittest.TestCase):
    def test_unchanged_completed_task_is_skipped_and_changed_input_reruns(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls: list[str] = []

            def operation() -> list[str]:
                calls.append("run")
                (root / "out.txt").write_text(str(len(calls)), encoding="utf-8")
                return ["out.txt"]

            ledger = TaskLedger(root / "progress", root)
            first = ledger.run(HistoryTask("T1", "document_parse", input_sha256="one"), operation)
            second = ledger.run(HistoryTask("T1", "document_parse", input_sha256="one"), operation)
            third = ledger.run(HistoryTask("T1", "document_parse", input_sha256="two"), operation)
            self.assertEqual(first["status"], "completed")
            self.assertEqual(second["finished_at"], first["finished_at"])
            self.assertEqual(third["status"], "completed")
            self.assertEqual(calls, ["run", "run"])


if __name__ == "__main__":
    unittest.main()
