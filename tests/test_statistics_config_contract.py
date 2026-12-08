from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.init_project import create_workspace
from src.cumcm_lab.statistics.config import (
    load_hypothesis_specs,
    load_statistics_config,
)
from src.cumcm_lab.statistics.pipeline import run_statistics_pipeline
from src.cumcm_lab.statistics._workflow_context import StatisticsPipelineError


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures" / "statistics"


class StatisticsHypothesisContractTests(unittest.TestCase):
    def test_repository_templates_share_one_hypothesis_family_contract(self) -> None:
        config, _ = load_statistics_config(
            ROOT / "templates" / "statistics-config.yaml",
            ROOT / "schemas" / "statistics-config.schema.json",
        )

        hypotheses = load_hypothesis_specs(
            ROOT / "templates" / "hypotheses.yaml",
            family_config=config["hypotheses"],
        )

        self.assertEqual(len(hypotheses), 1)
        self.assertEqual(hypotheses[0].alpha, config["hypotheses"]["alpha"])
        self.assertEqual(
            hypotheses[0].multiple_testing,
            config["hypotheses"]["multiple_testing"],
        )

    def test_family_contract_rejects_alpha_and_correction_conflicts(self) -> None:
        template = json.loads(
            (ROOT / "templates" / "hypotheses.yaml").read_text(encoding="utf-8")
        )
        family = {
            "family_id": "primary_relationships",
            "alpha": 0.05,
            "multiple_testing": "benjamini_hochberg",
        }
        conflicts = {
            "alpha": 0.01,
            "multiple_testing": "holm",
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "hypotheses.json"
            for field, value in conflicts.items():
                with self.subTest(field=field):
                    payload = json.loads(json.dumps(template))
                    payload["hypotheses"][0][field] = value
                    path.write_text(
                        json.dumps(payload, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    with self.assertRaisesRegex(
                        ValueError,
                        r"family 'primary_relationships' contract conflict",
                    ):
                        load_hypothesis_specs(path, family_config=family)

    def test_family_fields_must_be_explicit_and_config_complete(self) -> None:
        template = json.loads(
            (ROOT / "templates" / "hypotheses.yaml").read_text(encoding="utf-8")
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "hypotheses.json"
            del template["hypotheses"][0]["multiple_testing"]
            path.write_text(json.dumps(template), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError,
                "must explicitly declare family contract",
            ):
                load_hypothesis_specs(path)

            template["hypotheses"][0]["multiple_testing"] = (
                "benjamini_hochberg"
            )
            path.write_text(json.dumps(template), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError,
                "missing required field",
            ):
                load_hypothesis_specs(
                    path,
                    family_config={
                        "family_id": "primary_relationships",
                        "alpha": 0.05,
                    },
                )

    def test_pipeline_preparation_fails_closed_on_family_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "contract-test", "learning", "", None)
            target = project / "data" / "processed"
            for suffix in ("data.csv", "variables.json", "hypotheses.json"):
                shutil.copy2(
                    FIXTURES / f"fixture-a-{suffix}",
                    target / f"fixture-a-{suffix}",
                )
            config_payload = json.loads(
                (FIXTURES / "fixture-a-config.json").read_text(encoding="utf-8")
            )
            config_payload["hypotheses"]["multiple_testing"] = (
                "benjamini_hochberg"
            )
            config_path = target / "fixture-a-conflict-config.json"
            config_path.write_text(
                json.dumps(config_payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            config, _ = load_statistics_config(
                config_path,
                ROOT / "schemas" / "statistics-config.schema.json",
            )

            with self.assertRaisesRegex(
                StatisticsPipelineError,
                r"family 'fixture_a_prespecified' contract conflict",
            ):
                run_statistics_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )


if __name__ == "__main__":
    unittest.main()
