from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import jsonschema
import numpy as np
import pandas as pd

from scripts.init_project import create_workspace
from src.cumcm_lab.statistics.config import load_statistics_config
from src.cumcm_lab.statistics.pipeline import run_statistics_pipeline


ROOT = Path(__file__).resolve().parents[1]


def _variable(
    name: str,
    variable_type: str,
    role: str,
    *,
    levels: list[str] | None = None,
    reference_level: str | None = None,
    include: bool = True,
) -> dict[str, object]:
    return {
        "name": name,
        "display_name": name,
        "type": variable_type,
        "role": role,
        "unit": "synthetic_unit" if variable_type in {"continuous", "count"} else None,
        "source": "deterministic synthetic workflow test",
        "reasonable_range": None,
        "levels": levels or [],
        "reference_level": reference_level,
        "encoding": (
            "one_hot"
            if variable_type in {"nominal", "ordinal"}
            else "numeric"
        ),
        "missing_strategy": "report",
        "transformation": "none",
        "include_in_model": include,
        "exclusion_reason": None if include else "identifier only",
    }


class StatisticsComparisonWorkflowTests(unittest.TestCase):
    def _run(
        self,
        temporary: str,
        *,
        question_id: str,
        task_type: str,
        frame: pd.DataFrame,
        variables: list[dict[str, object]],
        analysis: dict[str, object],
        candidates: list[str],
        selected: str,
        primary_test: str,
        fallback_test: str | None,
    ):
        project = Path(temporary) / "project"
        create_workspace(project, "statistics-comparison-test", "learning", "", None)
        data_directory = project / "data" / "processed"
        data_path = data_directory / "comparison.csv"
        variables_path = data_directory / "variables.json"
        hypotheses_path = data_directory / "hypotheses.json"
        config_path = data_directory / "config.json"
        frame.to_csv(data_path, index=False, encoding="utf-8")
        variables_path.write_text(
            json.dumps({"version": 1, "variables": variables}, indent=2) + "\n",
            encoding="utf-8",
        )
        hypotheses_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "hypotheses": [
                        {
                            "hypothesis_id": f"H-{question_id}",
                            "null_hypothesis": "The registered difference is zero.",
                            "alternative_hypothesis": (
                                "The registered difference is non-zero."
                            ),
                            "alternative": "two_sided",
                            "alpha": 0.05,
                            "primary_test": primary_test,
                            "fallback_test": fallback_test,
                            "effect_size": "standardized_difference",
                            "multiple_testing": "holm",
                            "prespecified": True,
                            "term": None,
                            "variables": [],
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        config_payload = {
            "task": {
                "question_id": question_id,
                "type": task_type,
                "objective": "difference",
                "research_question": "Deterministic comparison workflow test",
                "sample_unit": "one synthetic observation",
                "causal_claim_supported": False,
            },
            "data": {
                "file": "data/processed/comparison.csv",
                "id_column": "sample_id",
                "weight_column": None,
                "pair_id_column": None,
                "synthetic": True,
                "source": "deterministic synthetic workflow test",
            },
            "variables": {
                "metadata_file": "data/processed/variables.json",
            },
            "analysis": {
                "outcome": analysis.get("outcome"),
                "predictors": [],
                "controls": [],
                "group": analysis.get("group"),
                "population_mean": analysis.get("population_mean"),
                "paired_columns": [],
                "interactions": [],
                "polynomial_terms": [],
                "transformations": {},
            },
            "hypotheses": {
                "file": "data/processed/hypotheses.json",
                "alpha": 0.05,
                "alternative": "two_sided",
                "multiple_testing": "holm",
                "family_id": f"{question_id.lower()}_primary",
            },
            "models": {
                "baseline": ["zero_difference"],
                "candidates": candidates,
                "selected": selected,
                "regularization_alphas": [0.1, 1.0],
                "classification_threshold": 0.5,
            },
            "missing": {
                "strategy": "report",
                "group_column": None,
                "user_values": {},
            },
            "validation": {
                "holdout": False,
                "test_size": 0.25,
                "cross_validation_folds": 3,
                "bootstrap_iterations": 24,
                "robust_standard_errors": "hc3",
                "random_seed": 20260730,
            },
            "output": {
                "save_tables": True,
                "save_figures": True,
                "update_manifest": True,
                "render_paper": True,
                "update_state": True,
            },
        }
        config_path.write_text(
            json.dumps(config_payload, indent=2) + "\n",
            encoding="utf-8",
        )
        config, _ = load_statistics_config(
            config_path,
            ROOT / "schemas" / "statistics-config.schema.json",
        )
        summary = run_statistics_pipeline(
            project=project,
            config=config,
            config_path=config_path,
        )
        detail = json.loads(
            (
                project
                / "experiments"
                / "runs"
                / summary.experiment_id
                / "experiment.json"
            ).read_text(encoding="utf-8")
        )
        jsonschema.validate(
            detail,
            json.loads(
                (ROOT / "schemas" / "experiment.schema.json").read_text(
                    encoding="utf-8"
                )
            ),
        )
        return project, summary

    def test_one_sample_t_runs_through_manifest_paper_and_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            index = np.arange(48, dtype=float)
            frame = pd.DataFrame(
                {
                    "sample_id": [f"S{item + 1:03d}" for item in range(48)],
                    "score": 5.8 + 0.35 * np.sin(index / 3) + index / 400,
                }
            )
            project, summary = self._run(
                temporary,
                question_id="QONE",
                task_type="one_sample_comparison",
                frame=frame,
                variables=[
                    _variable(
                        "sample_id",
                        "nominal",
                        "identifier",
                        include=False,
                    ),
                    _variable("score", "continuous", "outcome"),
                ],
                analysis={
                    "outcome": "score",
                    "group": None,
                    "population_mean": 5.0,
                },
                candidates=["one_sample_t"],
                selected="one_sample_t",
                primary_test="one_sample_t",
                fallback_test=None,
            )
            self.assertEqual(summary.selected_model, "one_sample_t")
            self.assertEqual(summary.project_state, "VALIDATED")
            prefix = f"{summary.experiment_id}-QONE"
            hypothesis = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-hypothesis-results.csv"
            )
            effects = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-effect-sizes.csv"
            )
            self.assertEqual(hypothesis["test"].tolist(), ["one_sample_t"])
            self.assertTrue(hypothesis["adjusted_p_value"].notna().all())
            self.assertEqual(effects["effect"].tolist(), ["cohens_d_one_sample"])
            paper = (
                project / "paper" / "generated" / "QONE-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("one_sample_t", paper)
            self.assertIn("cohens_d_one_sample", paper)

    def test_two_independent_groups_bind_primary_fallback_and_robustness(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rng = np.random.default_rng(20260730)
            first = rng.normal(1.0, 0.55, size=42)
            second = rng.normal(2.0, 1.35, size=38)
            frame = pd.DataFrame(
                {
                    "sample_id": [f"G{item + 1:03d}" for item in range(80)],
                    "group": ["A"] * first.size + ["B"] * second.size,
                    "score": np.concatenate([first, second]),
                }
            )
            project, summary = self._run(
                temporary,
                question_id="QTWO",
                task_type="group_comparison",
                frame=frame,
                variables=[
                    _variable(
                        "sample_id",
                        "nominal",
                        "identifier",
                        include=False,
                    ),
                    _variable(
                        "group",
                        "nominal",
                        "group",
                        levels=["A", "B"],
                        reference_level="A",
                    ),
                    _variable("score", "continuous", "outcome"),
                ],
                analysis={
                    "outcome": "score",
                    "group": "group",
                    "population_mean": None,
                },
                candidates=["independent_t", "welch_t", "mann_whitney"],
                selected="welch_t",
                primary_test="welch_t",
                fallback_test="mann_whitney",
            )
            self.assertEqual(summary.selected_model, "welch_t")
            self.assertEqual(summary.project_state, "VALIDATED")
            prefix = f"{summary.experiment_id}-QTWO"
            hypothesis = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-hypothesis-results.csv"
            )
            self.assertEqual(
                set(hypothesis["test"]),
                {"independent_t", "welch_t", "mann_whitney"},
            )
            self.assertEqual(
                hypothesis.set_index("test").loc["welch_t", "method_role"],
                "primary",
            )
            self.assertEqual(
                hypothesis.set_index("test").loc[
                    "mann_whitney",
                    "method_role",
                ],
                "fallback",
            )
            self.assertEqual(
                hypothesis.set_index("test").loc[
                    "independent_t",
                    "method_role",
                ],
                "robustness",
            )
            bootstrap = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-bootstrap.csv"
            )
            self.assertEqual(len(bootstrap), 2)
            self.assertTrue(bootstrap[["ci_lower", "ci_upper"]].notna().all().all())
            paper = (
                project / "paper" / "generated" / "QTWO-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("welch_t", paper)
            self.assertIn("mann_whitney", paper)


if __name__ == "__main__":
    unittest.main()
