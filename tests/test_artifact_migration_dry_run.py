from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.workflows.artifact_migrations import (
    plan_v1_to_v2_migration,
)


class ArtifactMigrationDryRunTests(unittest.TestCase):
    def test_dry_run_never_modifies_and_refuses_lost_historical_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run = project / "experiments" / "runs" / "EXP-Q1-001"
            run.mkdir(parents=True)
            shared = project / "shared.txt"
            shared.write_text("runtime", encoding="utf-8")
            payload = {
                "schema_version": 1,
                "experiment_id": "EXP-Q1-001",
                "question_id": "Q1",
                "artifacts": [
                    {
                        "path": "shared.txt",
                        "kind": "other",
                        "sha256": hashlib.sha256(b"runtime").hexdigest(),
                        "size_bytes": 7,
                        "mutable": True,
                    }
                ],
            }
            index = run / "artifact-index.json"
            index.write_text(json.dumps(payload), encoding="utf-8")
            before = index.read_bytes()
            plan = plan_v1_to_v2_migration(
                project=project,
                experiment_id="EXP-Q1-001",
            )
            self.assertTrue(plan["eligible"])
            self.assertFalse(plan["will_modify"])
            self.assertEqual(index.read_bytes(), before)
            shared.write_text("changed", encoding="utf-8")
            refused = plan_v1_to_v2_migration(
                project=project,
                experiment_id="EXP-Q1-001",
            )
            self.assertFalse(refused["eligible"])
            self.assertTrue(
                any("unrecoverable" in reason for reason in refused["reasons"])
            )
            self.assertEqual(index.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
