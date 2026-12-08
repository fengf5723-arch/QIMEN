"""Real prediction executions: recovery, quota, provenance and scientific checks."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from scripts.init_project import create_workspace
from cumcm_lab.cli import _parser
from cumcm_lab.prediction.agent import (
    PredictionRuntime, run_prediction_agent, verify_prediction_computation,
    verify_registered_prediction,
)


class PredictionAgentTests(unittest.TestCase):
    def _project(self, root: Path, *, invalid_candidate=False, constant=False):
        project = root / "forecast"
        create_workspace(project, "forecast", "learning", "", None)
        values = np.full(48, 7.0) if constant else 11.0 + 0.8 * np.arange(48)
        frame = pd.DataFrame({"date": pd.date_range("2022-01-01", periods=48, freq="D"), "value": values})
        frame.to_csv(project / "data/raw/series.csv", index=False)
        config = {
            "task": {"question_id": "Q1", "type": "time_series", "forecast_horizon": 3, "unit": "units"},
            "data": {"file": "data/raw/series.csv", "time_column": "date", "target_column": "value", "frequency": "D"},
            "split": {"method": "rolling_origin", "folds": 3, "step": 3},
            "models": {"enabled": ["moving_average"] if invalid_candidate else ["linear_trend"],
                       "parameters": {"moving_average": {"window": 0}} if invalid_candidate else {}},
            "selection": {"primary_metric": "rmse"},
            "output": {"render_paper": False, "update_state": False},
        }
        config_path = project / "project-prediction.yaml"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        return project, config_path

    def test_real_forecast_has_baseline_independent_check_and_unseen_future_accuracy(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            raw_before = (project / "data/raw/series.csv").read_bytes()
            source_before = config.read_bytes()
            result = run_prediction_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(result["selected_model"], "linear_trend")
            report = verify_registered_prediction(project, result["experiment_id"])
            self.assertLess(report["metrics"]["linear_trend"]["rmse"], report["metrics"]["last_value"]["rmse"])
            predictions = pd.read_csv(project / "outputs/tables" / f"{result['experiment_id']}-Q1-future-predictions.csv")
            # Future observations never enter the raw file or any selection folds.
            expected_future = 11.0 + 0.8 * np.arange(48, 51)
            np.testing.assert_allclose(predictions["prediction"], expected_future, atol=1e-9)
            self.assertEqual((project / "data/raw/series.csv").read_bytes(), raw_before)
            self.assertEqual(config.read_bytes(), source_before)
            self.assertEqual(result["paper_paths"], [])
            self.assertEqual(list((project / "paper/generated").iterdir()), [])
            self.assertEqual(report["evaluation_scope"], "model_selection_backtest_not_final_holdout")

    def test_constant_task_retains_baseline_without_inventing_improvement(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), constant=True)
            result = run_prediction_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["selected_model"], "last_value")
            self.assertEqual(verify_registered_prediction(project, result["experiment_id"])["metrics"]["last_value"]["rmse"], 0.0)

    def test_real_candidate_failure_changes_request_and_reuses_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), invalid_candidate=True)
            result = run_prediction_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["selected_model"], "last_value")
            self.assertEqual(result["plan"]["revision"], 2)
            action = result["plan"]["steps"]["experiment.evidence"]["input_overrides"]
            self.assertEqual(action["mode"], "reuse_baseline")
            self.assertTrue(action["config_path"].endswith("baseline.json"))
            runs = sorted((project / "experiments/runs").glob("EXP-*/experiment.json"))
            self.assertEqual(len(runs), 2)  # one success, one real failed run; no redundant rerun
            self.assertEqual(sorted(json.loads(path.read_text(encoding="utf-8"))["status"] for path in runs), ["failed", "succeeded"])
            self.assertEqual(result["cost_report"]["totals"]["invocations"], 3)
            self.assertTrue(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_budget_preserves_valid_baseline_and_resume_uses_remaining_quota(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            first = run_prediction_agent(project=project, config_path=config, run_id="budget", max_invocations=1)
            self.assertEqual(first["state"], "BLOCKED")
            self.assertTrue(first["baseline_available"])
            self.assertEqual(first["selected_model"], "last_value")
            second = run_prediction_agent(project=project, config_path=config, run_id="budget", resume=True, max_invocations=2)
            self.assertEqual(second["state"], "COMPLETED")
            self.assertEqual(second["cost_report"]["totals"]["invocations"], 2)
            self.assertEqual(len(list((project / "experiments/runs").glob("EXP-*"))), 2)

    def test_resume_completed_run_after_later_run_does_not_rerun_or_read_wrong_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            first = run_prediction_agent(project=project, config_path=config, run_id="first")
            later = run_prediction_agent(project=project, config_path=config, run_id="later")
            self.assertNotEqual(first["experiment_id"], later["experiment_id"])
            before = sorted((project / "experiments/runs").iterdir())
            resumed = run_prediction_agent(project=project, config_path=config, run_id="first", resume=True)
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(resumed["experiment_id"], first["experiment_id"])
            self.assertEqual(before, sorted((project / "experiments/runs").iterdir()))
            current = json.loads((project / "outputs/results-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(current["questions"]["Q1"]["source_experiment"], later["experiment_id"])

    def test_actual_interruption_resumes_checkpoint_without_repeating_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = PredictionRuntime._checkpoint
            calls = []
            def interrupt(runtime):
                original(runtime)
                calls.append(1)
                if len(calls) == 1:
                    raise KeyboardInterrupt("simulated process interruption after completed baseline")
            with patch.object(PredictionRuntime, "_checkpoint", interrupt), self.assertRaises(KeyboardInterrupt):
                run_prediction_agent(project=project, config_path=config, run_id="interrupt")
            self.assertEqual(len(list((project / "experiments/runs").glob("EXP-*"))), 1)
            resumed = run_prediction_agent(project=project, config_path=config, run_id="interrupt", resume=True)
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(len(list((project / "experiments/runs").glob("EXP-*"))), 2)
            self.assertEqual(resumed["cost_report"]["totals"]["invocations"], 2)

    def test_independent_check_rejects_metric_and_observation_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            result = run_prediction_agent(project=project, config_path=config)
            path = project / "experiments/runs" / result["experiment_id"] / "experiment.json"
            original = path.read_text(encoding="utf-8")
            detail = json.loads(original)
            detail["model_results"][0]["metrics"]["rmse"] += 3
            path.write_text(json.dumps(detail), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "METRIC_MISMATCH"):
                verify_prediction_computation(project, result["experiment_id"])
            path.write_text(original, encoding="utf-8")
            table = project / "outputs/tables" / f"{result['experiment_id']}-Q1-backtest-predictions.csv"
            frame = pd.read_csv(table)
            frame.loc[0, "actual"] += 10
            table.write_text(frame.to_csv(index=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "OBSERVATION_MISMATCH"):
                verify_prediction_computation(project, result["experiment_id"])

    def test_config_change_between_steps_is_not_a_scientific_replan(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            checkpoint = PredictionRuntime._checkpoint
            modified = []
            def change_config(runtime):
                checkpoint(runtime)
                if not modified:
                    path = runtime.checkpoint_path.parent / "candidate.json"
                    supplied = json.loads(path.read_text(encoding="utf-8"))
                    supplied["split"]["folds"] = 1
                    path.write_text(json.dumps(supplied), encoding="utf-8")
                    modified.append(True)
            with patch.object(PredictionRuntime, "_checkpoint", change_config):
                result = run_prediction_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(len(list((project / "experiments/runs").glob("EXP-*"))), 1)
            self.assertIn("CONFIG_CHANGED", result["observations"][-1]["error"])

    def test_invalid_independent_check_does_not_publish_candidate_numbers(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            from cumcm_lab.prediction import agent
            validator = agent._validate_before_adoption
            calls = []
            def refuse_candidate(project, experiment_id):
                calls.append(experiment_id)
                if len(calls) == 2:
                    raise ValueError("INDEPENDENT_VALIDATION_METRIC_MISMATCH")
                return validator(project, experiment_id)
            with patch.object(agent, "_validate_before_adoption", refuse_candidate):
                result = run_prediction_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            manifest = json.loads((project / "outputs/results-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["questions"]["Q1"]["source_experiment"], calls[0])
            self.assertEqual(result["experiment_id"], calls[0])
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_future_baseline_answer_and_forecast_times_are_independently_checked(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), constant=True)
            result = run_prediction_agent(project=project, config_path=config)
            path = project / "outputs/tables" / f"{result['experiment_id']}-Q1-future-predictions.csv"
            original = path.read_text(encoding="utf-8")
            frame = pd.read_csv(path)
            frame.loc[0, "prediction"] += 1
            path.write_text(frame.to_csv(index=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "BASELINE_FUTURE_MISMATCH"):
                verify_prediction_computation(project, result["experiment_id"])
            path.write_text(original, encoding="utf-8")
            frame = pd.read_csv(path)
            frame["time"] = (pd.to_datetime(frame["time"]) + pd.Timedelta(days=1)).astype(str)
            path.write_text(frame.to_csv(index=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "FORECAST_TIMES_MISMATCH"):
                verify_prediction_computation(project, result["experiment_id"])

    def test_changed_raw_data_blocks_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            run_prediction_agent(project=project, config_path=config, run_id="bound", max_invocations=1)
            data = project / "data/raw/series.csv"
            frame = pd.read_csv(data)
            frame.loc[0, "value"] += 1
            frame.to_csv(data, index=False)
            with self.assertRaisesRegex(ValueError, "INPUT_OR_EVIDENCE_CHANGED"):
                run_prediction_agent(project=project, config_path=config, run_id="bound", resume=True)

    def test_no_exogenous_or_implicit_horizon_and_cli_exposes_budget(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            supplied = json.loads(config.read_text(encoding="utf-8"))
            supplied["data"]["feature_columns"] = ["future_information"]
            config.write_text(json.dumps(supplied), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "UNIVARIATE"):
                run_prediction_agent(project=project, config_path=config)
            supplied["data"]["feature_columns"] = []
            supplied["task"].pop("forecast_horizon")
            config.write_text(json.dumps(supplied), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "EXPLICIT_FORECAST_HORIZON"):
                run_prediction_agent(project=project, config_path=config)
            args = _parser().parse_args(["prediction", "run", "--agent", "--project", str(project), "--config", str(config), "--max-invocations", "2"])
            self.assertTrue(args.agent)
            self.assertEqual(args.max_invocations, 2)


if __name__ == "__main__":
    unittest.main()
