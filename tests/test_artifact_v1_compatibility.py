from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.workflows.artifacts import (
    artifact_index_version,
    verify_artifact_index,
)


class ArtifactV1CompatibilityTests(unittest.TestCase):
    def test_legacy_missing_version_and_mutable_semantics_remain_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            immutable = project / "fixed.txt"
            shared = project / "shared.txt"
            immutable.write_text("fixed", encoding="utf-8")
            shared.write_text("first", encoding="utf-8")
            payload = {
                "experiment_id": "EXP-Q1-001",
                "question_id": "Q1",
                "artifacts": [
                    {
                        "path": "fixed.txt",
                        "kind": "other",
                        "sha256": hashlib.sha256(b"fixed").hexdigest(),
                        "size_bytes": 5,
                    },
                    {
                        "path": "shared.txt",
                        "kind": "other",
                        "sha256": hashlib.sha256(b"first").hexdigest(),
                        "size_bytes": 5,
                        "mutable": True,
                    },
                ],
            }
            self.assertEqual(artifact_index_version(payload), 1)
            shared.write_text("later", encoding="utf-8")
            self.assertEqual(verify_artifact_index(project, payload), [])
            immutable.write_text("changed", encoding="utf-8")
            self.assertTrue(verify_artifact_index(project, payload))

    def test_unknown_version_is_rejected(self) -> None:
        errors = verify_artifact_index(
            Path("."),
            {"artifact_index_version": 99, "artifacts": []},
        )
        self.assertRegex(errors[0], "Unsupported")


if __name__ == "__main__":
    unittest.main()
