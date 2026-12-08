from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.evaluation.config import load_evaluation_config
from src.cumcm_lab.optimization.config import load_optimization_config
from src.cumcm_lab.prediction.config import load_prediction_config
from src.cumcm_lab.schemas.versioning import (
    DocumentKind,
    assert_supported_version,
    detect_version,
    migration_target,
    stamp_current_version,
)
from src.cumcm_lab.statistics.config import load_statistics_config


ROOT = Path(__file__).resolve().parents[1]


class SchemaVersioningTests(unittest.TestCase):
    def test_current_legacy_and_future_contracts_are_explicit(self) -> None:
        self.assertEqual(
            detect_version({}, DocumentKind.EXPERIMENT),
            1,
        )
        self.assertEqual(
            assert_supported_version(
                {"manifest_version": 1},
                DocumentKind.RESULTS_MANIFEST,
            ),
            1,
        )
        with self.assertRaisesRegex(ValueError, "missing required"):
            detect_version({}, DocumentKind.PROJECT_STATE)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            assert_supported_version(
                {"manifest_version": 2},
                DocumentKind.RESULTS_MANIFEST,
            )
        self.assertIsNone(migration_target(DocumentKind.EXPERIMENT, 1))
        self.assertEqual(
            assert_supported_version({}, DocumentKind.ARTIFACT_INDEX),
            1,
        )
        self.assertEqual(
            assert_supported_version(
                {"artifact_index_version": 2},
                DocumentKind.ARTIFACT_INDEX,
            ),
            2,
        )
        self.assertEqual(migration_target(DocumentKind.ARTIFACT_INDEX, 1), 2)

    def test_stamping_does_not_mutate_input(self) -> None:
        source = {"task": {}}
        stamped = stamp_current_version(source, DocumentKind.PREDICTION_CONFIG)
        self.assertNotIn("schema_version", source)
        self.assertEqual(stamped["schema_version"], 1)

    def test_all_domain_loaders_accept_legacy_and_reject_future(self) -> None:
        cases = (
            (
                load_prediction_config,
                ROOT / "templates" / "prediction-config.yaml",
            ),
            (
                load_optimization_config,
                ROOT / "templates" / "optimization-config.yaml",
            ),
            (
                load_evaluation_config,
                ROOT / "templates" / "evaluation-config.yaml",
            ),
            (
                load_statistics_config,
                ROOT / "templates" / "statistics-config.yaml",
            ),
        )
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for index, (loader, template) in enumerate(cases):
                payload = json.loads(template.read_text(encoding="utf-8"))
                payload.pop("schema_version", None)
                legacy = directory / f"legacy-{index}.yaml"
                legacy.write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
                loaded, _ = loader(legacy)
                self.assertEqual(loaded["schema_version"], 1)

                payload["schema_version"] = 2
                future = directory / f"future-{index}.yaml"
                future.write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "Unsupported"):
                    loader(future)


if __name__ == "__main__":
    unittest.main()
