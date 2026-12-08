from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.experiments.warnings import (
    UnresolvedHighWarningsError,
    WarningRegistry,
    record_warning,
)


def _warning(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "experiment_id": "EXP-Q1-001",
        "question_id": "Q1",
        "stage": "data_audit",
        "category": "data_quality",
        "code": "MISSING_VALUES",
        "message": "Two indicator values are missing.",
        "severity": "warning",
        "source_file": "src/cumcm_lab/evaluation/audit.py",
        "source_function": "audit_indicators",
    }
    values.update(overrides)
    return values


class WarningRegistryTests(unittest.TestCase):
    def test_registry_initializes_and_records_complete_warning(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "analysis" / "warnings.json"
            registry = WarningRegistry(path)
            record = registry.register(**_warning())

            self.assertTrue(path.is_file())
            self.assertTrue(record["warning_id"].startswith("WARN-"))
            self.assertEqual(record["occurrence_count"], 1)
            self.assertFalse(record["resolved"])
            self.assertEqual(record["resolution"], "")
            persisted = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema_version"], 1)
            self.assertEqual(persisted["warnings"], [record])

    def test_semantic_duplicate_is_counted_not_silently_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            registry = WarningRegistry(Path(temporary) / "warnings.json")
            first = registry.register(
                **_warning(created_at="2026-07-26T01:00:00+00:00")
            )
            second = registry.register(
                **_warning(created_at="2026-07-26T02:00:00+00:00")
            )

            self.assertEqual(first["warning_id"], second["warning_id"])
            self.assertEqual(len(registry.records()), 1)
            self.assertEqual(second["occurrence_count"], 2)
            self.assertEqual(second["created_at"], "2026-07-26T01:00:00+00:00")
            self.assertEqual(second["last_seen_at"], "2026-07-26T02:00:00+00:00")
            self.assertEqual(registry.summary()["total_occurrence_count"], 2)

    def test_different_semantic_warning_is_not_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            registry = WarningRegistry(Path(temporary) / "warnings.json")
            first = registry.register(**_warning())
            second = registry.register(
                **_warning(code="OUTLIER", message="One extreme value was detected.")
            )
            self.assertNotEqual(first["warning_id"], second["warning_id"])
            self.assertEqual(len(registry.records()), 2)

    def test_high_warning_blocks_until_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            registry = WarningRegistry(Path(temporary) / "warnings.json")
            record = registry.register(
                **_warning(
                    severity="high",
                    code="UNKNOWN_DIRECTION",
                    message="Indicator direction is unknown.",
                )
            )

            self.assertTrue(registry.has_unresolved_high(question_id="Q1"))
            with self.assertRaisesRegex(
                UnresolvedHighWarningsError,
                "UNKNOWN_DIRECTION",
            ):
                registry.assert_no_unresolved_high(question_id="Q1")

            resolved = registry.resolve(
                record["warning_id"],
                "The indicator owner confirmed a positive direction.",
            )
            self.assertTrue(resolved["resolved"])
            self.assertEqual(len(resolved["resolution_history"]), 1)
            self.assertFalse(registry.has_unresolved_high(question_id="Q1"))
            registry.assert_no_unresolved_high(question_id="Q1")

    def test_repeated_resolved_warning_reopens_and_preserves_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            registry = WarningRegistry(Path(temporary) / "warnings.json")
            created = registry.register(**_warning(severity="information"))
            registry.resolve(created["warning_id"], "Reviewed and accepted.")
            reopened = registry.register(**_warning(severity="high"))

            self.assertFalse(reopened["resolved"])
            self.assertIsNone(reopened["resolved_at"])
            self.assertEqual(reopened["resolution"], "")
            self.assertEqual(reopened["severity"], "high")
            self.assertEqual(reopened["occurrence_count"], 2)
            self.assertEqual(len(reopened["resolution_history"]), 1)

    def test_filters_and_convenience_function(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "warnings.json"
            first = record_warning(path, **_warning())
            record_warning(
                path,
                **_warning(
                    experiment_id="EXP-Q2-001",
                    question_id="Q2",
                    severity="information",
                ),
            )
            registry = WarningRegistry(path)

            self.assertEqual(
                [item["warning_id"] for item in registry.unresolved(question_id="Q1")],
                [first["warning_id"]],
            )
            self.assertEqual(len(registry.query(severity="information")), 1)
            copy_of_records = registry.records()
            copy_of_records[0]["message"] = "mutated"
            self.assertNotEqual(registry.records()[0]["message"], "mutated")

    def test_invalid_inputs_do_not_modify_registry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "warnings.json"
            registry = WarningRegistry(path)
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "severity"):
                registry.register(**_warning(severity="critical"))
            with self.assertRaisesRegex(ValueError, "source_function"):
                registry.register(**_warning(source_function=""))
            self.assertEqual(path.read_bytes(), before)

    def test_schema_and_template_have_matching_contract(self) -> None:
        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "warning.schema.json").read_text(encoding="utf-8")
        )
        template = json.loads(
            (root / "templates" / "warnings.json").read_text(encoding="utf-8")
        )
        required = set(schema["$defs"]["warning"]["required"])
        self.assertTrue(
            {
                "warning_id",
                "experiment_id",
                "question_id",
                "stage",
                "category",
                "code",
                "message",
                "severity",
                "source_file",
                "source_function",
                "created_at",
                "resolved",
                "resolution",
            }.issubset(required)
        )
        self.assertEqual(
            schema["$defs"]["warning"]["properties"]["severity"]["enum"],
            ["information", "warning", "high"],
        )
        self.assertEqual(template, {
            "schema_version": 1,
            "updated_at": None,
            "warnings": [],
        })

    def test_atomic_writes_leave_no_temporary_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "warnings.json"
            registry = WarningRegistry(path)
            registry.register(**_warning())
            registry.resolve(
                registry.records()[0]["warning_id"],
                "Reviewed and accepted.",
            )

            json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(list(path.parent.glob(f".{path.name}.*.tmp")), [])

    def test_experiment_snapshot_is_scoped_schema_valid_and_immutable(self) -> None:
        import jsonschema

        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_directory = project / "experiments" / "runs" / "EXP-Q1-001"
            run_directory.mkdir(parents=True)
            registry = WarningRegistry.for_project(project)
            selected = registry.register(**_warning())
            registry.register(
                **_warning(
                    experiment_id="EXP-Q2-001",
                    question_id="Q2",
                    code="OTHER_QUESTION",
                    message="This warning belongs to another question.",
                )
            )

            snapshot_path = registry.write_experiment_snapshot(
                project,
                experiment_id="EXP-Q1-001",
                question_id="Q1",
            )
            payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
            schema = json.loads(
                (
                    Path(__file__).resolve().parents[1]
                    / "schemas"
                    / "warning.schema.json"
                ).read_text(encoding="utf-8")
            )
            jsonschema.validate(payload, schema)
            self.assertEqual(
                [item["warning_id"] for item in payload["warnings"]],
                [selected["warning_id"]],
            )
            self.assertEqual(
                registry.write_experiment_snapshot(
                    project,
                    experiment_id="EXP-Q1-001",
                    question_id="Q1",
                ),
                snapshot_path,
            )

            registry.register(
                **_warning(
                    code="NEW_WARNING",
                    message="A later warning must not replace the snapshot.",
                )
            )
            with self.assertRaisesRegex(FileExistsError, "immutable"):
                registry.write_experiment_snapshot(
                    project,
                    experiment_id="EXP-Q1-001",
                    question_id="Q1",
                )


if __name__ == "__main__":
    unittest.main()
