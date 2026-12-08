from __future__ import annotations

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd


class AuditAlgorithmsRegressionTests(unittest.TestCase):
    def test_prediction_forward_fill_no_future_or_test_target_leakage(self) -> None:
        from cumcm_lab.audit.time_series import audit_time_series
        from cumcm_lab.prediction.backtesting import backtest_models, make_folds
        from cumcm_lab.prediction.baselines import LastValueForecaster
        from cumcm_lab.prediction.config import DEFAULT_CONFIG as PRED_DEFAULT, _manual_validate as pred_validate
        from cumcm_lab.prediction.pipeline import _prepare_data

        with tempfile.TemporaryDirectory() as tmp:
            pred_tmp = Path(tmp)
            dates = pd.date_range("2024-01-01", periods=16, freq="D")
            df_ts = pd.DataFrame(
                {
                    "ds": dates.strftime("%Y-%m-%d"),
                    "y": [float(i) for i in range(14)] + [float("nan"), 100.0],
                }
            )
            cfg_pred = copy.deepcopy(PRED_DEFAULT)
            cfg_pred["task"]["forecast_horizon"] = 2
            cfg_pred["data"]["file"] = "data/ts.csv"
            cfg_pred["data"]["time_column"] = "ds"
            cfg_pred["data"]["target_column"] = "y"
            cfg_pred["data"]["frequency"] = "D"
            cfg_pred["preprocessing"]["missing_strategy"] = "forward_fill"
            cfg_pred["split"] = {
                "method": "rolling_origin",
                "initial_train_size": 12,
                "test_size": 2,
                "folds": 2,
                "step": 2,
                "window_size": None,
            }
            pred_validate(cfg_pred)
            aud_ts = audit_time_series(
                df_ts, time_column="ds", target_column="y", feature_columns=[], source_path="data/ts.csv", encoding="utf-8"
            )
            _, times1, y1, _, _ = _prepare_data(
                df_ts, config=cfg_pred, audit=aud_ts, project=pred_tmp, experiment_id="EXP1"
            )
            self.assertTrue(math.isnan(float(y1[14])))
            folds1 = make_folds(len(y1), method="rolling_origin", forecast_horizon=2, folds=2, step=2, initial_train_size=12)
            bt1 = backtest_models(
                [LastValueForecaster],
                y=y1,
                times=times1,
                folds=folds1,
                seasonal_period=None,
                missing_strategy="forward_fill",
            )
            row14 = next(row for row in bt1[0]["predictions"] if row["row_index"] == 14)
            row15 = next(row for row in bt1[0]["predictions"] if row["row_index"] == 15)
            self.assertIsNone(row14["actual"])
            self.assertIsNone(row14["residual"])
            self.assertEqual(row15["actual"], 100.0)
            self.assertNotEqual(row15["residual"], 0.0)

            df_ts2 = pd.DataFrame(
                {
                    "ds": dates.strftime("%Y-%m-%d"),
                    "y": [float(i) for i in range(14)] + [50.0, float("nan")],
                    "x1": [1.0] * 14 + [500.0, float("nan")],
                }
            )
            cfg_pred2 = copy.deepcopy(cfg_pred)
            cfg_pred2["data"]["feature_columns"] = ["x1"]
            aud_ts2 = audit_time_series(
                df_ts2, time_column="ds", target_column="y", feature_columns=["x1"], source_path="data/ts2.csv", encoding="utf-8"
            )
            _, _, y2, exog2, _ = _prepare_data(
                df_ts2, config=cfg_pred2, audit=aud_ts2, project=pred_tmp, experiment_id="EXP2"
            )
            self.assertTrue(math.isnan(float(y2[15])))
            self.assertTrue(math.isnan(float(exog2[15, 0])))

    def test_arima_sarima_do_not_consume_exogenous_covariates(self) -> None:
        from cumcm_lab.prediction.statistical import ArimaForecaster

        f_arima = ArimaForecaster(name="arima", order=(1, 0, 0))
        f_sarima = ArimaForecaster(name="sarima", order=(1, 0, 0), seasonal_order=(0, 0, 0, 0))
        f_sarimax = ArimaForecaster(name="sarimax", order=(1, 0, 0), seasonal_order=(0, 0, 0, 0))
        self.assertFalse(f_arima.supports_exogenous)
        self.assertFalse(f_sarima.supports_exogenous)
        self.assertTrue(f_sarimax.supports_exogenous)

        x_tr = np.arange(24, dtype=float).reshape(-1, 1)
        y_tr = 2.5 * x_tr[:, 0] + np.sin(np.arange(24, dtype=float))
        x_te = np.array([[24.0], [25.0]])
        p_arima_with_arg = f_arima.fit(y_tr, x_tr).predict(2, x_te)
        p_arima_pure = ArimaForecaster(name="arima", order=(1, 0, 0)).fit(y_tr, None).predict(2, None)
        np.testing.assert_allclose(p_arima_with_arg, p_arima_pure, rtol=1e-9, atol=1e-9)

    def test_prediction_mase_aggregated_and_worse_baseline_not_selected(self) -> None:
        from cumcm_lab.prediction.backtesting import backtest_models, make_folds
        from cumcm_lab.prediction.baselines import LastValueForecaster, MovingAverageForecaster
        from cumcm_lab.prediction.selection import select_model

        dates = pd.date_range("2024-01-01", periods=16, freq="D")
        y_series = np.array([5.0] * 12 + [6.0, 8.0, 7.0, 10.0], dtype=float)
        folds = make_folds(len(y_series), method="rolling_origin", forecast_horizon=2, folds=2, step=2, initial_train_size=12)
        bt = backtest_models([LastValueForecaster, MovingAverageForecaster], y=y_series, times=dates, folds=folds, seasonal_period=None)
        self.assertIsNotNone(bt[0]["metrics"]["mase"])
        self.assertTrue(math.isfinite(float(bt[0]["metrics"]["mase"])))
        sel_mase = select_model(
            bt,
            primary_metric="mase",
            secondary_metrics=["mae", "smape"],
            minimum_improvement=0.01,
            complexity_penalty=False,
        )
        self.assertIn(sel_mase["selected_model"], {"last_value", "moving_average"})

        fake_results = [
            {
                "model": "last_value",
                "status": "succeeded",
                "complexity": 0,
                "parameter_count": 0,
                "requires_extra_dependency": False,
                "metrics": {"rmse": 10.0, "mae": 8.0, "smape": 10.0},
                "stability": {"fold_rmse_mean": 10.0, "fold_rmse_std": 20.0},
                "predictions": [{"residual": 10.0}, {"residual": 10.0}],
                "warnings": [],
            },
            {
                "model": "historical_mean",
                "status": "succeeded",
                "complexity": 0,
                "parameter_count": 1,
                "requires_extra_dependency": False,
                "metrics": {"rmse": 10.5, "mae": 8.5, "smape": 10.5},
                "stability": {"fold_rmse_mean": 10.5, "fold_rmse_std": 0.0},
                "predictions": [{"residual": 10.5}, {"residual": -10.5}],
                "warnings": [],
            },
        ]
        sel_worse = select_model(
            fake_results,
            primary_metric="rmse",
            secondary_metrics=["mae", "smape"],
            minimum_improvement=0.01,
            complexity_penalty=False,
        )
        self.assertEqual(sel_worse["selected_model"], "last_value")

    def test_min_cost_flow_negative_cycle_circulation(self) -> None:
        from cumcm_lab.optimization.solvers.scipy_adapter import ScipyLinprogAdapter
        from cumcm_lab.optimization.structures.network import build_min_cost_flow_problem, min_cost_flow

        res_circ = min_cost_flow(
            ["A", "B"],
            [("A", "B", -3.0, 5.0), ("B", "A", 1.0, 5.0)],
            {"A": 0.0, "B": 0.0},
        )
        prob_circ = build_min_cost_flow_problem(
            ["A", "B"],
            [("A", "B", -3.0, 5.0), ("B", "A", 1.0, 5.0)],
            {"A": 0.0, "B": 0.0},
        )
        lp_circ = ScipyLinprogAdapter().solve(prob_circ, {})
        self.assertTrue(res_circ["feasible"])
        self.assertAlmostEqual(float(res_circ["total_cost"]), float(lp_circ.objective_value), places=6)
        self.assertAlmostEqual(float(res_circ["total_cost"]), -10.0, places=6)

    def test_optimization_objective_weight_scaling_and_negative_weight_rejected(self) -> None:
        from cumcm_lab.optimization.expressions import LinearExpression
        from cumcm_lab.optimization.objectives import LinearObjective
        from cumcm_lab.optimization.problem import OptimizationProblem
        from cumcm_lab.optimization.solvers.scipy_adapter import ScipyMilpAdapter
        from cumcm_lab.optimization.types import ObjectiveSense, VariableType
        from cumcm_lab.optimization.variables import DecisionVariable

        prob_weighted = OptimizationProblem(
            name="PW",
            question_id="Q1",
            task_type="integer_programming",
            variables=[DecisionVariable("x", variable_type=VariableType.INTEGER, lower_bound=4.0, upper_bound=10.0)],
            objectives=[LinearObjective("obj", LinearExpression({"x": 3.0}), sense=ObjectiveSense.MINIMIZE, weight=2.0)],
            constraints=[],
        )
        sol_weighted = ScipyMilpAdapter().solve(prob_weighted, {})
        self.assertAlmostEqual(float(sol_weighted.objective_value), 12.0, places=6)
        self.assertAlmostEqual(float(sol_weighted.best_bound), 12.0, places=6)
        self.assertAlmostEqual(float(sol_weighted.absolute_gap), 0.0, places=6)
        self.assertTrue(sol_weighted.proven_optimal)

        with self.assertRaises(ValueError):
            LinearObjective("neg", LinearExpression({"x": 1.0}), sense=ObjectiveSense.MINIMIZE, weight=-1.0)

    def test_structure_validators_enforce_bounds_integrality_and_capacities(self) -> None:
        from cumcm_lab.optimization.structures.assignment import build_assignment_problem, validate_assignment
        from cumcm_lab.optimization.structures.covering import build_set_cover_problem, validate_set_cover
        from cumcm_lab.optimization.structures.facility import build_facility_location_problem, validate_facility_location
        from cumcm_lab.optimization.structures.transportation import build_transportation_problem, validate_transportation

        p_assign = build_assignment_problem([[1.0, 2.0], [3.0, 4.0]])
        self.assertFalse(validate_assignment(p_assign, {"x_a0_t0": 2.0, "x_a0_t1": -1.0, "x_a1_t0": -1.0, "x_a1_t1": 2.0})["feasible"])

        p_trans = build_transportation_problem([10.0], [10.0], [[1.0]], route_capacities={(0, 0): 5.0})
        self.assertFalse(validate_transportation(p_trans, {"x_o0_d0": 10.0})["feasible"])

        p_fac = build_facility_location_problem(
            fixed_costs=[10.0, 10.0],
            assignment_costs=[[1.0, 2.0], [2.0, 1.0]],
            demands=[6.0, 6.0],
            capacities=[10.0, 10.0],
            max_open=1,
        )
        self.assertFalse(
            validate_facility_location(
                p_fac,
                {"y_f0": 1.0, "y_f1": 1.0, "x_f0_c0": 6.0, "x_f0_c1": 0.0, "x_f1_c0": 0.0, "x_f1_c1": 6.0},
            )["feasible"]
        )

        p_cov = build_set_cover_problem([[1]], [1.0])
        self.assertFalse(validate_set_cover(p_cov, {"x_f0": 5.0})["feasible"])

    def test_optimization_parallel_shortest_path_enumeration_and_unbounded_recovery(self) -> None:
        from cumcm_lab.optimization.baselines import run_baseline
        from cumcm_lab.optimization.constraints import LinearConstraint
        from cumcm_lab.optimization.expressions import LinearExpression
        from cumcm_lab.optimization.objectives import LinearObjective
        from cumcm_lab.optimization.problem import OptimizationProblem
        from cumcm_lab.optimization.recovery import recover_feasible_initialization
        from cumcm_lab.optimization.structures.network import build_shortest_path_problem
        from cumcm_lab.optimization.types import ConstraintSense, ObjectiveSense, VariableType
        from cumcm_lab.optimization.validation import validate_solution
        from cumcm_lab.optimization.variables import DecisionVariable

        prob_sp = build_shortest_path_problem(["S", "T"], [("S", "T", 10.0), ("S", "T", 2.0)], source="S", target="T")
        base_sp = run_baseline(prob_sp, {"method": "structure"})
        self.assertTrue(validate_solution(prob_sp, base_sp.values).feasible)
        self.assertAlmostEqual(float(base_sp.objective_value), 2.0, places=6)

        prob_bin = OptimizationProblem(
            name="P1",
            question_id="Q1",
            task_type="binary_programming",
            variables=[DecisionVariable("x", variable_type=VariableType.BINARY)],
            objectives=[LinearObjective("obj", LinearExpression({"x": 1.0}), sense=ObjectiveSense.MINIMIZE)],
            constraints=[],
        )
        base_enum = run_baseline(prob_bin, {"method": "enumeration"})
        self.assertTrue(validate_solution(prob_bin, base_enum.values).feasible)
        self.assertAlmostEqual(float(base_enum.values["x"]), 0.0, places=6)

        prob_free = OptimizationProblem(
            name="PF",
            question_id="Q1",
            task_type="linear_programming",
            variables=[DecisionVariable("x", variable_type=VariableType.CONTINUOUS, lower_bound=None, upper_bound=10.0)],
            objectives=[LinearObjective("obj", LinearExpression({"x": 1.0}), sense=ObjectiveSense.MINIMIZE)],
            constraints=[LinearConstraint("c1", LinearExpression({"x": 1.0}), ConstraintSense.GREATER_EQUAL, 2.0)],
        )
        base_free = run_baseline(prob_free, {"method": "greedy"})
        self.assertTrue(all(math.isfinite(float(v)) for v in base_free.values.values()))
        rec = recover_feasible_initialization(prob_free, base_free, {})
        self.assertIsNotNone(rec)

    def test_evaluation_nan_missing_and_default_equal_weighted_score_pipeline(self) -> None:
        from cumcm_lab.evaluation.audit import audit_indicator_data
        from cumcm_lab.evaluation.config import load_evaluation_config
        from cumcm_lab.evaluation.pipeline import run_evaluation_pipeline
        from cumcm_lab.evaluation.types import IndicatorSpec

        specs = [
            IndicatorSpec(indicator_id="c1", name="c1", direction="positive", unit="u"),
            IndicatorSpec(indicator_id="c2", name="c2", direction="positive", unit="u"),
        ]
        rep = audit_indicator_data([[1.0, 4.0], [float("nan"), 5.0], [3.0, 6.0]], specs, object_ids=["O1", "O2", "O3"])
        self.assertTrue(any(issue.code == "missing_value" and issue.severity == "error" for issue in rep.issues))

        with tempfile.TemporaryDirectory() as tmp:
            base_tmp = Path(tmp)
            for sub in ("data/raw", "config", "outputs", "state", "provenance"):
                (base_tmp / sub).mkdir(parents=True)
            pd.DataFrame(
                {
                    "object_id": ["O1", "O2", "O3", "O4"],
                    "object_name": ["O1", "O2", "O3", "O4"],
                    "c1": [10.0, 20.0, 30.0, 40.0],
                    "c2": [15.0, 10.0, 25.0, 35.0],
                }
            ).to_csv(base_tmp / "data/raw/evaluation.csv", index=False)
            (base_tmp / "config/evaluation-indicators.yaml").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "indicators": [
                            {"indicator_id": "c1", "name": "c1", "column": "c1", "direction": "positive", "unit": "u", "source": "raw"},
                            {"indicator_id": "c2", "name": "c2", "column": "c2", "direction": "positive", "unit": "u", "source": "raw"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (base_tmp / "outputs/results-manifest.json").write_text(
                json.dumps({"schema_version": 1, "manifest_version": 1, "project": {"name": "p", "updated_at": ""}, "questions": {}, "change_log": []}),
                encoding="utf-8",
            )
            (base_tmp / "state/project-state.yaml").write_text(
                json.dumps({"schema_version": 1, "state_version": 1, "project_name": "p", "current_state": "DATA_AUDITED", "completion": {}, "history": []}),
                encoding="utf-8",
            )
            cfg_file = base_tmp / "config/eval.json"
            cfg_file.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "task": {"question_id": "Q1", "type": "comprehensive_ranking", "output": "ranking", "purpose": "rank"},
                        "indicators": {"metadata_file": "config/evaluation-indicators.yaml"},
                    }
                ),
                encoding="utf-8",
            )
            cfg_loaded, _ = load_evaluation_config(cfg_file)
            res_ev = run_evaluation_pipeline(project=base_tmp, config=cfg_loaded, config_path=cfg_file)
            self.assertEqual(res_ev.selected_weight_method, "equal")
            self.assertEqual(res_ev.selected_evaluation_method, "weighted_score")

    def test_evaluation_object_bootstrap_pca_threshold_one_and_small_scale_entropy(self) -> None:
        from cumcm_lab.evaluation.entropy import entropy_weights
        from cumcm_lab.evaluation.pca_score import pca_composite_score
        from cumcm_lab.evaluation.stability import bootstrap_rank_stability
        from cumcm_lab.evaluation.topsis import topsis
        from cumcm_lab.evaluation.weighted_score import weighted_score

        mat_dom = np.array([[1.0, 1.0], [0.1, 0.1], [0.05, 0.05], [0.0, 0.0]])
        weights_dom = np.array([0.5, 0.5])
        boot_ws = bootstrap_rank_stability(
            mat_dom,
            weights_dom,
            evaluator=lambda m, w: weighted_score(m, w).scores,
            iterations=200,
            random_seed=42,
            resample_unit="objects",
        )
        self.assertGreater(boot_ws.first_place_retention, 0.99)
        self.assertEqual(boot_ws.rank_std[0], 0.0)

        boot_topsis = bootstrap_rank_stability(
            mat_dom,
            weights_dom,
            evaluator=lambda m, w: topsis(m, w, normalization="none").closeness,
            iterations=200,
            random_seed=42,
            resample_unit="objects",
        )
        self.assertGreater(boot_topsis.first_place_retention, 0.99)

        pca_mat = np.array(
            [[1.0, 2.0, 1.5], [2.0, 1.0, 2.5], [3.0, 4.0, 0.5], [4.0, 3.0, 3.5], [5.0, 6.0, 2.0]],
            dtype=float,
        )
        pca_res = pca_composite_score(pca_mat, cumulative_threshold=1.0)
        self.assertEqual(pca_res.selected_component_count, 3)

        ent_res = entropy_weights([[1e-13, 0.1], [5e-13, 0.5], [9e-13, 0.9]], indicator_ids=["small", "unit"])
        np.testing.assert_allclose(ent_res.weights, np.array([0.5, 0.5]), rtol=1e-6, atol=1e-6)

    def test_statistics_pearson_small_n_bootstrap_no_intercept_diagnostics_and_contingency(self) -> None:
        from cumcm_lab.statistics.audit import audit_statistics_frame
        from cumcm_lab.statistics.config import DEFAULT_CONFIG, validate_statistics_config
        from cumcm_lab.statistics.correlations import correlation_test
        from cumcm_lab.statistics.diagnostics import diagnose_linear_model
        from cumcm_lab.statistics.hypotheses import two_proportion_test, wilcoxon_test
        from cumcm_lab.statistics.linear_regression import fit_ols
        from cumcm_lab.statistics.types import VariableSpec, VariableType

        x_c = pd.Series([1.0, 2.0, 5.0])
        y_c = pd.Series([1.0, 2.0, 3.0])
        res_pearson = correlation_test(x_c, y_c, method="pearson", random_seed=42, bootstrap_iterations=200)
        res_kendall = correlation_test(x_c, y_c, method="kendall", random_seed=42, bootstrap_iterations=200)
        self.assertNotAlmostEqual(float(res_pearson.coefficient), float(res_kendall.coefficient), places=3)
        self.assertIsNotNone(res_pearson.confidence_interval)
        self.assertLessEqual(float(res_pearson.confidence_interval.lower), float(res_pearson.coefficient) + 1e-9)

        df_ols = pd.DataFrame({"y": [2.1, 3.9, 6.2, 8.0, 9.9, 12.1], "x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})
        fitted_no_const = fit_ols(df_ols[["x"]], df_ols["y"], feature_names=["x"], add_intercept=False)
        diag = diagnose_linear_model(fitted_no_const)
        self.assertTrue(math.isfinite(float(diag.breusch_pagan_p_value)))

        tp_zero = two_proportion_test([0, 0], [20, 20])
        self.assertEqual(float(tp_zero.p_value), 1.0)
        wt_small = wilcoxon_test(pd.Series([1e-9, 2e-9, 3e-9, 4e-9, 5e-9, 6e-9]), pd.Series(np.zeros(6)))
        self.assertLess(float(wt_small.p_value), 0.1)

        cfg_cont = copy.deepcopy(DEFAULT_CONFIG)
        cfg_cont["task"]["type"] = "contingency"
        cfg_cont["task"]["objective"] = "association"
        cfg_cont["task"]["research_question"] = "Does treatment arm associate with cure?"
        cfg_cont["task"]["sample_unit"] = "patient"
        cfg_cont["analysis"]["outcome"] = "cured"
        cfg_cont["analysis"]["group"] = "arm"
        cfg_cont["models"]["baseline"] = ["zero_difference"]
        cfg_cont["models"]["candidates"] = ["chi_square", "fisher_exact"]
        cfg_cont["validation"]["holdout"] = False
        validate_statistics_config(cfg_cont)
        df_cont = pd.DataFrame({"arm": ["A"] * 10 + ["B"] * 10, "cured": [1] * 8 + [0] * 2 + [1] * 3 + [0] * 7})
        specs_cont = [
            VariableSpec(name="arm", display_name="arm", variable_type=VariableType.NOMINAL, role="group", levels=("A", "B")),
            VariableSpec(name="cured", display_name="cured", variable_type=VariableType.BINARY, role="outcome", levels=(0, 1)),
        ]
        aud_cont = audit_statistics_frame(df_cont, specs=specs_cont, config=cfg_cont)
        self.assertTrue(aud_cont.passed)

    def test_symbolic_verifier_domains_poles_and_monotonicity(self) -> None:
        from cumcm_lab.reasoning.symbolic_verifier import (
            support_monotonicity,
            verify_equivalence,
            verify_equation_solution,
        )

        self.assertNotEqual(support_monotonicity("tan(x)", "x", (0, 2), direction="nondecreasing").status, "SUPPORTED")
        self.assertNotEqual(support_monotonicity("-x", "x", (2, 1), direction="nondecreasing").status, "SUPPORTED")
        self.assertNotEqual(support_monotonicity("sqrt(x)", "x", (-2, 2), direction="nondecreasing").status, "SUPPORTED")
        self.assertEqual(support_monotonicity("exp(x) + x", "x", (0, 1), direction="nondecreasing").status, "SUPPORTED")

        self.assertTrue(len(verify_equivalence("x * x**(-1)", "1").details["domain_exclusions"]) > 0)
        self.assertTrue(len(verify_equivalence("(x*y)/(x*y)", "1").details["domain_exclusions"]) >= 2)
        self.assertTrue(len(verify_equivalence("log(x) - log(x)", "0").details["domain_exclusions"]) > 0)
        self.assertTrue(len(verify_equivalence("tan(x) - tan(x)", "0").details["domain_exclusions"]) > 0)

        self.assertEqual(verify_equation_solution(["(x - 1)**(-1) * (x - 1) - 1"], {"x": 1}).status, "DISPROVED")
        self.assertEqual(verify_equation_solution(["log(x) - log(x)"], {"x": 0}).status, "DISPROVED")

    def test_reasoning_ambiguity_wildcard_priority_and_flip_block(self) -> None:
        from cumcm_lab.reasoning.contracts import build_minimal_reasoning_contract, registered_ambiguity_interpretation
        from cumcm_lab.reasoning.evaluator import evaluate_reasoning_contract
        from cumcm_lab.semantics.ambiguity import bind_ambiguity_registry

        amb_reg = bind_ambiguity_registry(
            {
                "schema_version": 1,
                "registry_id": "AMB-REG-1",
                "entries": [
                    {
                        "ambiguity_id": "AMB-LOW",
                        "question": "Minor rounding note",
                        "why_ambiguous": "Two display conventions",
                        "severity": "P3",
                        "impact": "LOW",
                        "status": "OPEN",
                        "allowed_interpretations": ["round 2 decimals", "round 3 decimals"],
                        "resolution_rule": "NONE",
                        "outcome_invariant_across_interpretations": True,
                        "evidence_refs": [],
                        "affected_artifact_ids": ["result:Q1"],
                    },
                    {
                        "ambiguity_id": "AMB-P0-FLIP",
                        "question": "Does cost include return trip?",
                        "why_ambiguous": "Problem text omits return leg rule",
                        "severity": "P0",
                        "impact": "HIGH",
                        "status": "OPEN",
                        "allowed_interpretations": ["one-way", "round-trip"],
                        "resolution_rule": "Require human confirmation before freeze",
                        "outcome_invariant_across_interpretations": False,
                        "evidence_refs": [],
                        "affected_artifact_ids": ["*"],
                    },
                ],
            }
        )
        interp = registered_ambiguity_interpretation(amb_reg, "Q1")
        self.assertIsNotNone(interp)
        self.assertFalse(interp["outcome_invariant_across_interpretations"])
        contract = build_minimal_reasoning_contract(
            question_id="Q1",
            source_experiment="EXP-Q1-001",
            problem_type="PREDICTION",
            required_capability="TIME_SERIES_FORECASTING",
            objective_statement="Forecast y",
            objective_source_ref="problem.md",
            objective_model_mapping="y_hat",
            selected_model_id="arima",
            model_class="PREDICTIVE",
            candidate_model_ids=["arima", "last_value"],
            baseline_model_id="last_value",
            selection_evidence_refs=["comparison.csv"],
            validation_methods=["EXPANDING_WINDOW"],
            validation_evidence_refs=["backtest.csv"],
            interpretation_statement="Default",
            interpretation_evidence_refs=["problem.md"],
            ambiguity_registry=amb_reg,
        )
        eval_res = evaluate_reasoning_contract(contract)
        self.assertFalse(eval_res["can_publish"])
        self.assertTrue(any(f["code"] == "MR_UNRESOLVED_INTERPRETATION_FLIP" for f in eval_res["findings"]))

    def test_event_ordering_catches_negative_post_change_on_required_resource(self) -> None:
        from cumcm_lab.math_intuition.structure import StateEvent, check_event_ordering

        ev_res = check_event_ordering(
            {"fuel": 5.0},
            [StateEvent(name="burn_10", requires={"fuel": 3.0}, changes={"fuel": -10.0})],
        )
        self.assertFalse(ev_res.valid)
        self.assertGreater(len(ev_res.violations), 0)


if __name__ == "__main__":
    unittest.main()
