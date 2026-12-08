from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.workflows.evidence import (
    EvidenceRecord,
    EvidenceRegistry,
    canonical_json_hash,
    register_input_files,
)
from src.cumcm_lab.workflows.artifacts import (
    build_artifact_index,
    verify_artifact_index,
)


class EvidenceRegistryTests(unittest.TestCase):
    def test_canonical_hash_ignores_mapping_order(self) -> None:
        left = canonical_json_hash({"b": 2, "a": {"y": 1, "x": 0}})
        right = canonical_json_hash({"a": {"x": 0, "y": 1}, "b": 2})
        self.assertEqual(left, right)

    def test_input_registration_is_content_addressed_and_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = project / "data" / "raw" / "input.csv"
            source.parent.mkdir(parents=True)
            source.write_text("x\n1\n", encoding="utf-8")
            combined, manifest, paths, entries = register_input_files(
                project=project,
                inputs=[(source, "raw"), (source, "duplicate-role-is-deduplicated")],
                configuration_hash="a" * 64,
            )
            self.assertRegex(combined, r"^[0-9a-f]{64}$")
            self.assertEqual(paths, (source.resolve(),))
            self.assertEqual(len(entries), 1)
            document = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(len(document["data_sources"]), 1)

            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            registry = EvidenceRegistry(
                [
                    EvidenceRecord(
                        path="data/raw/input.csv",
                        sha256=digest,
                        size_bytes=source.stat().st_size,
                        role="raw",
                    )
                ]
            )
            self.assertEqual(registry.verify(project), [])
            source.write_text("x\n2\n", encoding="utf-8")
            self.assertTrue(registry.verify(project))

    def test_conflicting_duplicate_evidence_is_rejected(self) -> None:
        records = [
            EvidenceRecord("a", "a" * 64, 1, "input"),
            EvidenceRecord("a", "b" * 64, 1, "input"),
        ]
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            EvidenceRegistry(records)

    def test_artifact_index_distinguishes_shared_and_immutable_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            experiment_id = "EXP-Q1-001"
            shared = project / "provenance" / "data-manifest.json"
            immutable = (
                project
                / "experiments"
                / "runs"
                / experiment_id
                / "evidence.json"
            )
            shared.parent.mkdir(parents=True)
            immutable.parent.mkdir(parents=True)
            shared.write_text("first", encoding="utf-8")
            immutable.write_text("fixed", encoding="utf-8")
            destination = immutable.parent / "artifact-index.json"
            index = build_artifact_index(
                project=project,
                experiment_id=experiment_id,
                question_id="Q1",
                outputs=[
                    {"path": "provenance/data-manifest.json", "kind": "data"},
                    {
                        "path": (
                            f"experiments/runs/{experiment_id}/evidence.json"
                        ),
                        "kind": "other",
                    },
                ],
                destination=destination,
            )
            policies = {
                item["original_path"]: item["verification_policy"]
                for item in index["artifacts"]
            }
            self.assertEqual(
                policies["provenance/data-manifest.json"],
                "snapshot_strict",
            )
            self.assertEqual(
                policies[f"experiments/runs/{experiment_id}/evidence.json"],
                "original_strict",
            )
            snapshot = (
                project
                / "experiments"
                / "runs"
                / experiment_id
                / "snapshots"
                / "provenance"
                / "data-manifest.json"
            )
            self.assertEqual(snapshot.read_text(encoding="utf-8"), "first")
            shared.write_text("later append", encoding="utf-8")
            self.assertEqual(verify_artifact_index(project, index), [])
            immutable.write_text("tampered", encoding="utf-8")
            self.assertTrue(verify_artifact_index(project, index))


if __name__ == "__main__":
    unittest.main()
