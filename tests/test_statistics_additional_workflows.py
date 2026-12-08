from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scripts.init_project import create_workspace
from src.cumcm_lab.statistics.config import load_statistics_config
from src.cumcm_lab.statistics.pipeline import run_statistics_pipeline


ROOT = Path(__file__).resolve().parents[1]


def _spec(
    name: str,
    variable_type: str,
    role: str,
    *,
    levels: list[str] | None = None,
    reference: str | None = None,
    include: bool = True,
) -> dict[str, object]:
    return {
        "name": name,
        "display_name": name,
        "type": variable_type,
        "role": role,
        "unit": "synthetic_unit" if variable_type in {"continuous", "count"} else None,
        "source": "deterministic synthetic branch test",
        "reasonable_range": None,
        "levels": levels or [],
        "reference_level": reference,
        "encoding": (
            "one_hot"
            if variable_type in {"nominal", "ordinal"}
            else "binary"
            if variable_type == "binary"
            else "numeric"
        ),
        "missing_strategy": "report",
        "transformation": "none",
        "include_in_model": include,
        "exclusion_reason": None if include else "identifier only",
    }


class StatisticsAdditionalWorkflowTests(unittest.TestCase):
    def _run(
        self,
        temporary: str,
        *,
        question: str,
        task_type: str,
        frame: pd.DataFrame,
        specs: list[dict[str, object]],
        analysis: dict[str, object],
        baseline: list[str],
        candidates: list[str],
        selected: str,
        primary: str,
        fallback: str | None = None,
        missing: str = "report",
    ):
        project = Path(temporary) / "project"
        create_workspace(project, "statistics-branch-test", "learning", "", None)
        directory = project / "data" / "processed"
        frame.to_csv(directory / "branch.csv", index=False, encoding="utf-8")
        (directory / "variables.json").write_text(
            json.dumps({"version": 1, "variables": specs}, indent=2) + "\n",
            encoding="utf-8",
        )
        (directory / "hypotheses.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "hypotheses": [
                        {
                            "hypothesis_id": f"H-{question}",
                            "null_hypothesis": "Registered null hypothesis.",
                            "alternative_hypothesis": (
                                "Registered alternative hypothesis."
                            ),
                            "alternative": "two_sided",
                            "alpha": 0.05,
                            "primary_test": primary,
                            "fallback_test": fallback,
                            "effect_size": "registered_effect",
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
                "question_id": question,
                "type": task_type,
                "objective": (
                    "description" if task_type == "descriptive" else "difference"
                ),
                "research_question": "Deterministic branch workflow test",
                "sample_unit": "one synthetic observation",
                "causal_claim_supported": False,
            },
            "data": {
                "file": "data/processed/branch.csv",
                "id_column": "sample_id",
                "weight_column": None,
                "pair_id_column": None,
                "synthetic": True,
                "source": "deterministic synthetic branch test",
            },
            "variables": {"metadata_file": "data/processed/variables.json"},
            "analysis": {
                "outcome": analysis.get("outcome"),
                "predictors": analysis.get("predictors", []),
                "controls": [],
                "group": analysis.get("group"),
                "population_mean": None,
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
                "family_id": f"{question.lower()}_primary",
            },
            "models": {
                "baseline": baseline,
                "candidates": candidates,
                "selected": selected,
                "regularization_alphas": [0.1, 1.0],
                "classification_threshold": 0.5,
            },
            "missing": {
                "strategy": missing,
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
        config_path = directory / "config.json"
        config_path.write_text(
            json.dumps(config_payload, indent=2) + "\n",
            encoding="utf-8",
        )
        config, _ = load_statistics_config(
            config_path,
            ROOT / "schemas" / "statistics-config.schema.json",
        )
        return project, run_statistics_pipeline(
            project=project,
            config=config,
            config_path=config_path,
        )

    def test_descriptive_task_allows_no_p_value_and_persists_imputation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            frame = pd.DataFrame(
                {
                    "sample_id": [f"D{index + 1:03d}" for index in range(12)],
                    "score": [
                        1.0,
                        2.0,
                        3.0,
                        None,
                        4.0,
                        5.0,
                        6.0,
                        7.0,
                        8.0,
                        9.0,
                        10.0,
                        11.0,
                    ],
                    "category": ["A", "B"] * 6,
                }
            )
            project, summary = self._run(
                temporary,
                question="QDESC",
                task_type="descriptive",
                frame=frame,
                specs=[
                    _spec(
                        "sample_id",
                        "nominal",
                        "identifier",
                        include=False,
                    ),
                    _spec("score", "continuous", "predictor"),
                    _spec(
                        "category",
                        "nominal",
                        "predictor",
                        levels=["A", "B"],
                        reference="A",
                    ),
                ],
                analysis={
                    "outcome": None,
                    "predictors": ["score", "category"],
                    "group": None,
                },
                baseline=["simple_mean"],
                candidates=["simple_mean"],
                selected="simple_mean",
                primary="simple_mean",
                missing="median",
            )
            self.assertEqual(summary.project_state, "VALIDATED")
            processed = pd.read_csv(
                project
                / "data"
                / "processed"
                / f"{summary.experiment_id}-QDESC-statistics-processed.csv"
            )
            self.assertFalse(processed["score"].isna().any())
            results = (
                project / "paper" / "generated" / "QDESC-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("DESCRIPTIVE_ONLY", results)

    def test_contingency_zero_cell_fisher_is_finite_and_traceable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            frame = pd.DataFrame(
                {
                    "sample_id": [f"C{index + 1:03d}" for index in range(20)],
                    "exposure": ["A"] * 10 + ["B"] * 10,
                    "response": ["yes"] * 10 + ["yes"] * 5 + ["no"] * 5,
                }
            )
            project, summary = self._run(
                temporary,
                question="QCONT",
                task_type="contingency",
                frame=frame,
                specs=[
                    _spec(
                        "sample_id",
                        "nominal",
                        "identifier",
                        include=False,
                    ),
                    _spec(
                        "exposure",
                        "nominal",
                        "predictor",
                        levels=["A", "B"],
                        reference="A",
                    ),
                    _spec(
                        "response",
                        "binary",
                        "outcome",
                        levels=["no", "yes"],
                        reference="no",
                    ),
                ],
                analysis={
                    "outcome": "response",
                    "predictors": ["exposure"],
                    "group": None,
                },
                baseline=["zero_difference"],
                candidates=["chi_square", "fisher_exact"],
                selected="fisher_exact",
                primary="fisher_exact",
                fallback="chi_square",
            )
            prefix = f"{summary.experiment_id}-QCONT"
            effects = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-effect-sizes.csv"
            )
            odds_ratio = effects.loc[
                effects["effect"] == "odds_ratio",
                "estimate",
            ].iloc[0]
            self.assertTrue(pd.notna(odds_ratio))
            self.assertNotEqual(float(odds_ratio), float("inf"))
            self.assertEqual(summary.project_state, "VALIDATED")

    def test_proportion_task_preserves_event_reference_and_fisher_robustness(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            frame = pd.DataFrame(
                {
                    "sample_id": [f"P{index + 1:03d}" for index in range(40)],
                    "arm": ["control"] * 20 + ["treated"] * 20,
                    "response": (
                        ["no"] * 14
                        + ["yes"] * 6
                        + ["no"] * 5
                        + ["yes"] * 15
                    ),
                }
            )
            project, summary = self._run(
                temporary,
                question="QPROP",
                task_type="proportion_comparison",
                frame=frame,
                specs=[
                    _spec(
                        "sample_id",
                        "nominal",
                        "identifier",
                        include=False,
                    ),
                    _spec(
                        "arm",
                        "nominal",
                        "group",
                        levels=["control", "treated"],
                        reference="control",
                    ),
                    _spec(
                        "response",
                        "binary",
                        "outcome",
                        levels=["no", "yes"],
                        reference="no",
                    ),
                ],
                analysis={
                    "outcome": "response",
                    "predictors": [],
                    "group": "arm",
                },
                baseline=["zero_difference"],
                candidates=["two_proportion"],
                selected="two_proportion",
                primary="two_proportion",
            )
            prefix = f"{summary.experiment_id}-QPROP"
            hypotheses = pd.read_csv(
                project
                / "outputs"
                / "tables"
                / f"{prefix}-hypothesis-results.csv"
            )
            self.assertEqual(
                set(hypotheses["test"]),
                {"two_proportion", "fisher_exact"},
            )
            task = json.loads(
                (project / "analysis" / "statistics-task.json").read_text(
                    encoding="utf-8"
                )
            )
            response = next(
                item for item in task["variables"] if item["name"] == "response"
            )
            self.assertEqual(response["reference_level"], "no")
            self.assertEqual(summary.project_state, "VALIDATED")


if __name__ == "__main__":
    unittest.main()
