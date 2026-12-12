from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.init_project import create_workspace
from scripts.validate_results import (
    load_experiments,
    load_json_object,
    validate_manifest,
)
from scripts.validate_state import load_state, validate_state
from src.cumcm_lab.prediction.config import load_prediction_config
from src.cumcm_lab.prediction.pipeline import run_prediction_pipeline


ROOT = Path(__file__).resolve().parents[1]


class PredictionPipelineTests(unittest.TestCase):
    def _create_project(self, root: Path) -> tuple[Path, Path]:
        project = root / "pipeline-project"
        create_workspace(project, "pipeline-project", "learning", "", None)
        dates = pd.date_range("2020-01-01", periods=48, freq="MS")
        values = 20 + 0.7 * np.arange(48) + np.sin(np.arange(48) / 3)
        data_path = project / "data/raw/series.csv"
        pd.DataFrame({"date": dates, "value": values}).to_csv(data_path, index=False)
        config = {
            "task": {
                "question_id": "Q1",
                "type": "time_series",
                "forecast_horizon": 3,
                "unit": "synthetic_units",
            },
            "data": {
                "file": "data/raw/series.csv",
                "time_column": "date",
                "target_column": "value",
                "feature_columns": [],
                "future_feature_file": None,
                "frequency": "MS",
                "seasonal_period": None,
            },
            "split": {
                "method": "rolling_origin",
                "initial_train_size": None,
                "test_size": 3,
                "folds": 3,
                "step": 1,
                "window_size": None,
            },
            "preprocessing": {
                "missing_strategy": "report",
                "outlier_strategy": "report",
                "scaling": "none",
                "transform": "none",
            },
            "models": {
                "enabled": [
                    "last_value",
                    "historical_mean",
                    "drift",
                    "moving_average",
                    "linear_trend",
                ],
                "optional": [],
                "parameters": {"moving_average": {"window": 3}},
            },
            "selection": {
                "primary_metric": "rmse",
                "secondary_metrics": ["mae", "smape"],
                "complexity_penalty": False,
                "minimum_improvement": 0.01,
            },
            "output": {
                "save_predictions": True,
                "save_figures": True,
                "save_tables": True,
                "update_manifest": True,
                "render_paper": True,
                "update_state": True,
            },
        }
        config_path = project / "project-prediction.yaml"
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        return project, config_path

    def test_sliding_final_fit_and_evidence_per_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, path = self._create_project(Path(tmp))
            dates = pd.date_range("2024-01-01", periods=60)
            pd.DataFrame({"date": dates, "value": [100]*36 + [9, 11]*12}).to_csv(
                project / "data/raw/series.csv", index=False)
            config, _ = load_prediction_config(path)
            config["data"]["frequency"] = "D"
            config["split"].update(method="sliding_window", window_size=12)
            for qid, model in (("Q1", "historical_mean"), ("Q2", "last_value")):
                config["task"]["question_id"] = qid
                config["models"]["enabled"] = [model]
                path.write_text(json.dumps(config), encoding="utf-8")
                result = run_prediction_pipeline(project=project, config=config, config_path=path)
            manifest = load_json_object(result.manifest_path)
            q1, q2 = manifest["questions"].values()
            self.assertEqual(q1["key_results"]["first_future_prediction"], 10)
            self.assertNotEqual(q1["validation"][2], q2["validation"][2])
            experiments = load_experiments(project / "experiments/experiment-registry.csv")
            self.assertFalse(validate_manifest(manifest, experiments, project)[0])
            q1["validation"][2] = q2["validation"][2]
            self.assertTrue(validate_manifest(manifest, experiments, project)[0])

    def test_date_alignment_and_target_leakage(self):
        from src.cumcm_lab.prediction.pipeline import _future_exog
        from src.cumcm_lab.audit.time_series import parse_timestamps
        with tempfile.TemporaryDirectory() as tmp:
            project, path = self._create_project(Path(tmp))
            config, _ = load_prediction_config(path)
            config["data"].update(feature_columns=["value"])
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "leakage"):
                load_prediction_config(path)
            config["data"].update(feature_columns=["price"], future_feature_file="future.csv")
            dates = pd.DatetimeIndex(parse_timestamps(pd.Series([2025, 2026])))
            self.assertEqual(dates[0].year, 2025)
            for years in ([2026, 2025], [2025, 2025], [2023, 2024]):
                pd.DataFrame({"date": years, "price": [30, 20]}).to_csv(project / "future.csv", index=False)
                if years[0] == 2026:
                    array, _ = _future_exog(project, config, dates)
                    self.assertEqual(array[:, 0].tolist(), [20, 30])
                else:
                    with self.assertRaisesRegex(ValueError, "timestamp"):
                        _future_exog(project, config, dates)

    def test_pipeline_generates_traceable_files_and_valid_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path = self._create_project(Path(temporary))
            config, _ = load_prediction_config(
                config_path,
                ROOT / "schemas/prediction-config.schema.json",
            )
            summary = run_prediction_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            self.assertEqual(summary.experiment_id, "EXP-Q1-001")
            self.assertEqual(summary.project_state, "VALIDATED")
            self.assertEqual(len(summary.paper_paths), 5)
            manifest = load_json_object(summary.manifest_path)
            experiments = load_experiments(
                project / "experiments/experiment-registry.csv"
            )
            errors, _ = validate_manifest(manifest, experiments, project)
            self.assertEqual(errors, [])
            state_path = project / "state/project-state.yaml"
            state_errors, _ = validate_state(load_state(state_path), state_path, True)
            self.assertEqual(state_errors, [])
            self.assertEqual(len(manifest["questions"]["Q1"]["figures"]), 6)
            try:
                import jsonschema
            except ImportError:
                pass
            else:
                schema_pairs = [
                    (
                        config,
                        ROOT / "schemas/prediction-config.schema.json",
                    ),
                    (
                        json.loads(
                            (
                                project
                                / "experiments/runs/EXP-Q1-001/experiment.json"
                            ).read_text(encoding="utf-8")
                        ),
                        ROOT / "schemas/experiment.schema.json",
                    ),
                    (
                        manifest,
                        ROOT / "schemas/result-manifest.schema.json",
                    ),
                    (
                        load_state(state_path),
                        ROOT / "schemas/project-state.schema.json",
                    ),
                ]
                for instance, schema_path in schema_pairs:
                    schema = json.loads(schema_path.read_text(encoding="utf-8"))
                    jsonschema.validate(instance, schema)

    def test_repeat_run_creates_new_experiment_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path = self._create_project(Path(temporary))
            config, _ = load_prediction_config(
                config_path,
                ROOT / "schemas/prediction-config.schema.json",
            )
            first = run_prediction_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            cross_domain_evidence = project / "analysis/cross-domain-evidence.json"
            cross_domain_evidence.write_text("{}\n", encoding="utf-8")
            state_path = project / "state/project-state.yaml"
            state = load_state(state_path)
            state["evidence"].append("analysis/cross-domain-evidence.json")
            state_path.write_text(
                json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            second = run_prediction_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            self.assertEqual(first.experiment_id, "EXP-Q1-001")
            self.assertEqual(second.experiment_id, "EXP-Q1-002")
            with (project / "experiments/experiment-registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual([row["status"] for row in rows], ["succeeded", "succeeded"])
            self.assertTrue((project / "experiments/runs/EXP-Q1-001").is_dir())
            self.assertTrue((project / "experiments/runs/EXP-Q1-002").is_dir())
            self.assertTrue(any((project / "outputs/history").glob("*.json")))
            refreshed_state = load_state(state_path)
            self.assertIn(
                "analysis/cross-domain-evidence.json",
                refreshed_state["evidence"],
            )

    def test_validated_state_without_evidence_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, _ = self._create_project(Path(temporary))
            state_path = project / "state/project-state.yaml"
            state = load_state(state_path)
            state["current_state"] = "VALIDATED"
            state["evidence"] = []
            state["history"] = []
            state["completion"] = {
                key: True for key in state["completion"]
            }
            errors, _ = validate_state(state, state_path, check_files=True)
            self.assertTrue(
                any("requires at least one current evidence" in item for item in errors)
            )
            self.assertTrue(
                any("advanced state must have transition history" in item for item in errors)
            )

    def test_config_rejects_seasonal_model_without_period(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path = self._create_project(Path(temporary))
            del project
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["models"]["enabled"].append("seasonal_naive")
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "seasonal"):
                load_prediction_config(
                    config_path,
                    ROOT / "schemas/prediction-config.schema.json",
                )

    def test_config_rejects_r2_as_primary_metric(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, config_path = self._create_project(Path(temporary))
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["selection"]["primary_metric"] = "r2"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "supplementary"):
                load_prediction_config(
                    config_path,
                    ROOT / "schemas/prediction-config.schema.json",
                )

    def test_config_requires_backtest_horizon_to_match_forecast(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, config_path = self._create_project(Path(temporary))
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["split"]["test_size"] = 2
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "forecast_horizon"):
                load_prediction_config(
                    config_path,
                    ROOT / "schemas/prediction-config.schema.json",
                )

    def test_failed_pipeline_is_registered_without_state_advance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path = self._create_project(Path(temporary))
            config, _ = load_prediction_config(
                config_path,
                ROOT / "schemas/prediction-config.schema.json",
            )
            config["data"]["file"] = "data/raw/does-not-exist.csv"
            with self.assertRaises(FileNotFoundError):
                run_prediction_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            with (project / "experiments/experiment-registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["status"], "failed")
            detail = json.loads(
                (
                    project / "experiments/runs/EXP-Q1-001/experiment.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(detail["status"], "failed")
            self.assertEqual(detail["project_state"], "INTAKE")
            self.assertTrue(
                (project / "experiments/runs/EXP-Q1-001/error.log").is_file()
            )
            state = load_state(project / "state/project-state.yaml")
            self.assertEqual(state["current_state"], "INTAKE")
            manifest = load_json_object(project / "outputs/results-manifest.json")
            self.assertEqual(manifest["questions"], {})
            try:
                import jsonschema
            except ImportError:
                pass
            else:
                schema = json.loads(
                    (ROOT / "schemas/experiment.schema.json").read_text(
                        encoding="utf-8"
                    )
                )
                jsonschema.validate(detail, schema)

    def test_unsorted_audit_seasonality_gating_and_within_fold_lag1(self) -> None:
        from src.cumcm_lab.audit.time_series import audit_time_series
        from src.cumcm_lab.prediction.pipeline import _eligible_model_names, _validation_report

        dates = pd.date_range("2020-01-01", periods=36, freq="MS").strftime("%Y-%m-%d")
        values = [10.0 + 1.5 * idx for idx in range(36)]
        df_sorted = pd.DataFrame({"date": dates, "value": values})
        df_reversed = df_sorted.iloc[::-1].reset_index(drop=True)
        rep_sorted = audit_time_series(
            df_sorted,
            source_path=Path("sorted.csv"),
            encoding="utf-8",
            time_column="date",
            target_column="value",
            seasonal_period=12,
        )
        rep_reversed = audit_time_series(
            df_reversed,
            source_path=Path("reversed.csv"),
            encoding="utf-8",
            time_column="date",
            target_column="value",
            seasonal_period=12,
        )
        self.assertTrue(rep_sorted["time"]["ordered"])
        self.assertFalse(rep_reversed["time"]["ordered"])
        self.assertAlmostEqual(
            rep_sorted["structure"]["trend"]["slope_per_step"],
            rep_reversed["structure"]["trend"]["slope_per_step"],
        )
        self.assertIsNone(rep_sorted["structure"]["seasonality"]["candidate_period"])

        cfg = {
            "models": {"enabled": ["last_value"], "optional": ["seasonal_naive", "holt_winters"]},
            "data": {"seasonal_period": 12},
        }
        names, skipped = _eligible_model_names(cfg, len(values), audit=rep_sorted)
        self.assertEqual(names, ["last_value"])
        self.assertEqual({item["model"] for item in skipped}, {"seasonal_naive", "holt_winters"})

        with tempfile.TemporaryDirectory() as temporary:
            json_out = Path(temporary) / "val.json"
            md_out = Path(temporary) / "val.md"
            _validation_report(
                selected_result={
                    "model": "linear_trend",
                    "folds": [{"fold": 1}, {"fold": 2}],
                    "metrics": {"rmse": 1.0},
                    "stability": {"rmse_std": 0.1},
                    "predictions": [
                        {"fold": 1, "horizon_step": 1, "residual": 1.0},
                        {"fold": 1, "horizon_step": 2, "residual": 2.0},
                        {"fold": 1, "horizon_step": 3, "residual": 3.0},
                        {"fold": 2, "horizon_step": 1, "residual": -3.0},
                        {"fold": 2, "horizon_step": 2, "residual": -2.0},
                        {"fold": 2, "horizon_step": 3, "residual": -1.0},
                    ],
                },
                selection={"baseline_model": "last_value", "relative_improvement": 0.5},
                path_json=json_out,
                path_markdown=md_out,
            )
            payload = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertAlmostEqual(payload["residual_lag1_autocorrelation"], 1.0, places=6)

    def test_seasonality_eligibility_and_audit_use_training_split_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "pred-seasonality-train-only", "learning", "", None)
            dates = pd.date_range("2020-01-01", periods=36, freq="MS")
            wave = np.array([-20.0, 20.0, -40.0, 40.0, -20.0, 20.0, -10.0, 10.0, -30.0, 30.0, -16.0, 16.0])
            train_part = 100.0 + 0.5 * np.arange(24)
            train_part[0:12] += np.array([1, 0, -1, 0, 1, 0, -1, 0, 1, 0, -1, 0], dtype=float) * 0.1
            train_part[12:24] += wave
            test_part = 100.0 + 0.5 * np.arange(24, 36) + wave
            full_vals = np.concatenate([train_part, test_part])
            data_path = project / "data" / "processed" / "series.csv"
            pd.DataFrame({"ds": dates.strftime("%Y-%m-%d"), "y": full_vals}).to_csv(data_path, index=False)
            cfg_dict = {
                "task": {"question_id": "Q1", "type": "time_series", "forecast_horizon": 12},
                "data": {
                    "file": "data/processed/series.csv",
                    "time_column": "ds",
                    "target_column": "y",
                    "seasonal_period": 12,
                },
                "split": {
                    "method": "holdout",
                    "initial_train_size": 24,
                    "test_size": 12,
                    "folds": 1,
                    "step": 12,
                },
                "models": {
                    "enabled": ["last_value", "historical_mean", "drift"],
                    "optional": ["seasonal_naive", "holt_winters"],
                },
                "output": {"render_paper": False},
            }
            cfg_path = project / "data" / "processed" / "config.json"
            cfg_path.write_text(json.dumps(cfg_dict, indent=2), encoding="utf-8")
            cfg, _ = load_prediction_config(cfg_path, ROOT / "schemas" / "prediction-config.schema.json")
            summary = run_prediction_pipeline(project=project, config=cfg, config_path=cfg_path)
            audit_json = json.loads((project / "analysis" / "data-audit.json").read_text(encoding="utf-8"))
            self.assertIsNone(audit_json["structure"]["seasonality"]["candidate_period"])
            comp_df = pd.read_csv(
                project / "outputs" / "tables" / f"{summary.experiment_id}-Q1-model-comparison.csv"
            )
            evaluated = set(comp_df["model"].tolist())
            self.assertNotIn("seasonal_naive", evaluated)
            self.assertNotIn("holt_winters", evaluated)


if __name__ == "__main__":
    unittest.main()
