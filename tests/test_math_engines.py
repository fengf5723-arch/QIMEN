"""Comprehensive verification tests for QIMEN 2.0.0 math & mechanistic engines."""

from __future__ import annotations

import ast
import contextlib
from decimal import Decimal
from fractions import Fraction
import io
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

import cumcm_lab.audit as audit_pkg
from cumcm_lab.audit import time_series as audit_ts
import cumcm_lab.evaluation as evaluation
import cumcm_lab.mechanistic as mechanistic
import cumcm_lab.optimization as optimization
import cumcm_lab.prediction as prediction
import cumcm_lab.statistics as statistics


SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "cumcm_lab"
OWNED_PACKAGES = ("prediction", "optimization", "evaluation", "statistics", "mechanistic", "audit")


class PackageBudgetAndContractTests(unittest.TestCase):
    def test_line_budget_zero_dead_deps_and_acyclic_imports(self) -> None:
        allowed_external = {
            "__future__", "argparse", "collections", "dataclasses", "decimal", "enum", "fractions",
            "hashlib", "heapq", "importlib", "inspect", "itertools", "json", "math", "numbers",
            "operator", "pathlib", "re", "statistics", "sys", "time", "typing", "warnings",
            "numpy", "pandas", "scipy", "sklearn", "statsmodels", "sympy",
            "highspy", "ortools", "pulp", "cvxpy",
        }
        total_lines = 0
        file_edges: dict[str, set[str]] = {}
        for pkg in OWNED_PACKAGES:
            for py_file in sorted((SRC_ROOT / pkg).rglob("*.py")):
                text = py_file.read_text(encoding="utf-8")
                total_lines += len(text.splitlines())
                tree = ast.parse(text, filename=str(py_file))
                rel_key = py_file.relative_to(SRC_ROOT).as_posix()
                file_edges.setdefault(rel_key, set())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            self.assertIn(alias.name.split(".")[0], allowed_external, f"{alias.name} in {rel_key}")
                    elif isinstance(node, ast.ImportFrom):
                        if node.level == 0:
                            self.assertIn((node.module or "").split(".")[0], allowed_external, f"{node.module} in {rel_key}")
                        elif node.level == 1:
                            mod = node.module or ""
                            target = py_file.parent / f"{mod.replace('.', '/')}.py"
                            self.assertTrue(target.exists(), f"Missing {target} imported from {rel_key}")
                            file_edges[rel_key].add(target.relative_to(SRC_ROOT).as_posix())
                        elif node.level == 2:
                            mod = node.module or ""
                            self.assertIn(mod, {"core.io", "prediction.engine"}, f"Forbidden ..{mod} in {rel_key}")
                            target = SRC_ROOT / f"{mod.replace('.', '/')}.py"
                            self.assertTrue(target.exists(), f"Missing {target} imported from {rel_key}")
                            file_edges[rel_key].add(target.relative_to(SRC_ROOT).as_posix())
                        else:
                            self.fail(f"Unexpected relative import level {node.level} in {rel_key}")

        self.assertLessEqual(total_lines, 3500, f"6 math/audit packages exceeded 3,500 lines: {total_lines}")

        state: dict[str, int] = {}

        def visit(node: str) -> None:
            state[node] = 1
            for nxt in file_edges.get(node, ()):
                self.assertNotEqual(state.get(nxt, 0), 1, f"Import cycle involving {node} -> {nxt}")
                if state.get(nxt, 0) == 0:
                    visit(nxt)
            state[node] = 2

        for key in list(file_edges):
            if state.get(key, 0) == 0:
                visit(key)

    def test_audit_time_series_forwarder_and_top_level_exports(self) -> None:
        self.assertIs(audit_ts.audit_time_series, prediction.audit_time_series)
        self.assertIs(audit_pkg.audit_time_series, prediction.audit_time_series)
        self.assertIs(audit_ts.parse_timestamps, prediction.parse_timestamps)
        self.assertTrue(callable(optimization.solve_lp_milp))
        self.assertTrue(callable(optimization.verify_solution))
        for engine in (prediction, optimization, evaluation, statistics, mechanistic):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(engine.main(["--help"]), 0)


class PredictionEngineTests(unittest.TestCase):
    def test_four_digit_years_leakage_guards_and_audit_forwarder(self) -> None:
        years = list(range(2000, 2025))
        parsed_int = prediction.parse_timestamps(years)
        parsed_obj = prediction.parse_timestamps(pd.Series(years, dtype=object))
        parsed_str = prediction.parse_timestamps([str(y) for y in years])
        for s in (parsed_int, parsed_obj, parsed_str):
            self.assertEqual(s.iloc[0].year, 2000)
            self.assertEqual(s.iloc[-1].year, 2024)
            self.assertNotEqual(s.iloc[0].year, 1970)
        self.assertEqual(prediction.parse_timestamps([202401, 202402]).iloc[1].month, 2)
        self.assertEqual(prediction.parse_timestamps([20240115, 20240116]).iloc[0].day, 15)
        with self.assertRaises(ValueError):
            prediction.parse_timestamps([1, 2, 3, 4])

        df = pd.DataFrame({
            "year": years[:12],
            "y": [10.0 + 2.0 * i + (i % 3) for i in range(12)],
            "dup_y": [10.0 + 2.0 * i + (i % 3) for i in range(12)],
        })
        df["lead_y"] = df["y"].shift(-1).fillna(0.0)
        with self.assertRaises(ValueError):
            prediction.audit_time_series(df, time_column="year", target_column="y", feature_columns=["y"])
        with self.assertRaises(ValueError):
            prediction.audit_time_series(df, time_column="year", target_column="y", feature_columns=["dup_y"])
        with self.assertRaises(ValueError):
            prediction.audit_time_series(df, time_column="year", target_column="y", feature_columns=["lead_y"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rep = audit_ts.audit_time_series(df[["year", "y"]], time_column="year", target_column="y")
            audit_ts.write_audit(rep, tdir / "audit.json", tdir / "audit.md")
            self.assertTrue((tdir / "audit.json").exists())
            self.assertTrue((tdir / "audit.md").exists())

    def test_future_exog_alignment_consistent_windows_and_baseline_retention(self) -> None:
        years = list(range(2005, 2025))
        # Pure linear drift series: simple 'drift' baseline achieves zero error and must be retained
        df_drift = pd.DataFrame({"year": years, "y": [100.0 + 5.0 * i for i in range(len(years))]})
        res_base = prediction.run_forecast(
            df_drift, time_column="year", target_column="y", horizon=3,
            split_method="sliding_window", window_size=10, folds=3, models=["ridge", "holt"],
        )
        self.assertTrue(res_base["baseline_retained"])
        self.assertEqual(res_base["selected_model"], "drift")
        self.assertEqual(res_base["final_fit_window_size"], 10)
        for m in res_base["backtest_models"]:
            if m["status"] == "succeeded":
                for fold in m["folds"]:
                    self.assertEqual(fold["train_size"], 10)
        self.assertEqual([row["time"][:4] for row in res_base["forecast"]], ["2025", "2026", "2027"])

        # Exogenous-driven series where ridge beats all univariate baselines + strict date alignment checks
        x_hist = np.array([math.sin(i * 1.3) * 20.0 + (i % 2) * 15.0 for i in range(len(years))])
        df_exog = pd.DataFrame({"year": years, "y": 50.0 + 3.0 * x_hist, "x": x_hist})
        fut_ok = pd.DataFrame({"year": [2027, 2025, 2026], "x": [12.0, -8.0, 5.0]})
        res_exog = prediction.run_forecast(
            df_exog, time_column="year", target_column="y", horizon=3,
            feature_columns=["x"], future_features=fut_ok, models=["ridge"], seasonal_period=4,
        )
        self.assertFalse(res_exog["baseline_retained"])
        self.assertEqual(res_exog["selected_model"], "ridge")
        # Out-of-order rejected when strict_future_order=True
        with self.assertRaises(ValueError):
            prediction.run_forecast(
                df_exog, time_column="year", target_column="y", horizon=3,
                feature_columns=["x"], future_features=fut_ok, models=["ridge"], strict_future_order=True,
            )
        # Missing, duplicate, and misaligned future dates rejected
        for bad_years in ([2025, 2026], [2025, 2025, 2026], [2025, 2026, 2028]):
            with self.assertRaises(ValueError):
                prediction.run_forecast(
                    df_exog, time_column="year", target_column="y", horizon=3,
                    feature_columns=["x"], future_features=pd.DataFrame({"year": bad_years, "x": [1.0] * len(bad_years)}),
                    models=["ridge"],
                )

        # CLI run test
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            csv_p, out_p = tdir / "ts.csv", tdir / "out"
            df_drift.to_csv(csv_p, index=False)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = prediction.main(["run", "--data", str(csv_p), "--out", str(out_p), "--horizon", "2"])
            self.assertEqual(rc, 0)
            payload = json.loads((out_p / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(len(payload["forecast"]), 2)
            self.assertTrue((out_p / "summary.csv").exists())
            self.assertTrue((out_p / "summary.md").exists())


class OptimizationEngineTests(unittest.TestCase):
    def test_lp_milp_soft_constraints_and_independent_verifier(self) -> None:
        spec = {
            "name": "prod_mix",
            "variables": [
                {"name": "x", "type": "integer", "lower": 0, "upper": 10},
                {"name": "y", "type": "continuous", "lower": 0, "upper": 10},
            ],
            "objective": {"name": "profit", "sense": "maximize", "coefficients": {"x": 5.0, "y": 3.0}, "constant": 2.0},
            "constraints": [
                {"name": "cap", "coefficients": {"x": 2.0, "y": 1.0}, "sense": "<=", "rhs": 9.0},
                {"name": "stretch_goal", "coefficients": {"x": 1.0}, "sense": ">=", "rhs": 6.0, "hard": False, "penalty": 0.5},
            ],
        }
        res = optimization.solve_lp_milp(spec)
        self.assertEqual(res.status, optimization.OptimizationStatus.OPTIMAL)
        self.assertTrue(res.feasible)
        self.assertTrue(res.proven_optimal)
        assert res.verification is not None
        self.assertIn("soft_constraint:stretch_goal", res.verification.soft_violations)

        # Independent verifier catches fractional integer, bound breach, constraint breach, objective mismatch
        bad_int = optimization.verify_solution(spec, {"x": 2.5, "y": 1.0})
        self.assertFalse(bad_int.feasible)
        self.assertIn("variable:x", bad_int.hard_violations)
        bad_con = optimization.verify_solution(spec, {"x": 4.0, "y": 3.0})
        self.assertFalse(bad_con.feasible)
        self.assertIn("constraint:cap", bad_con.hard_violations)
        bad_obj = optimization.verify_solution(spec, res.values, reported_objective=(res.objective_value or 0.0) + 5.0)
        self.assertFalse(bad_obj.feasible)
        self.assertIn("objective_mismatch", bad_obj.hard_violations)

        unavail = optimization.solve_lp_milp(spec, solver="nonexistent_solver_xyz")
        self.assertEqual(unavail.status, optimization.OptimizationStatus.UNAVAILABLE)

    def test_or_structures_event_ordering_exact_ties_and_farkas_proof(self) -> None:
        knap = optimization.solve_knapsack([10, 13, 18, 31], [2, 3, 4, 7], capacity=10, verify_exact=True)
        self.assertTrue(knap["exact_verification"]["matches_exact"])
        self.assertAlmostEqual(knap["solution"]["objective_value"], 44.0)

        asg = optimization.solve_assignment([[4, 1, 3], [2, 0, 5], [3, 2, 2]])
        self.assertTrue(asg["feasible"])
        self.assertAlmostEqual(asg["objective_value"], 5.0)

        tr = optimization.solve_transportation([20, 30], [15, 25, 10], [[2, 3, 1], [5, 4, 8]], integer=True)
        self.assertTrue(tr["feasible"])
        self.assertAlmostEqual(tr["objective_value"], 155.0)

        fac = optimization.solve_facility_location([10, 12], [[2, 5, 3], [4, 1, 2]], demands=[1, 1, 1], capacities=[2, 2])
        self.assertTrue(fac["feasible"])

        cov = optimization.solve_set_cover([[1, 1, 0], [0, 1, 1], [1, 0, 1]], [3.0, 4.0, 2.0])
        self.assertTrue(cov["feasible"])
        self.assertAlmostEqual(cov["objective_value"], 5.0)

        sp_d = optimization.shortest_path(["S", "A", "B", "T"], [("S", "A", 2.0), ("A", "B", 2.0), ("S", "B", 5.0), ("B", "T", 1.0)], "S", "T")
        self.assertEqual(sp_d["algorithm"], "dijkstra")
        self.assertEqual(sp_d["path"], ["S", "A", "B", "T"])
        sp_bf = optimization.shortest_path(["S", "A", "T"], [("S", "A", 4.0), ("S", "T", 3.0), ("A", "T", -2.0)], "S", "T")
        self.assertEqual(sp_bf["algorithm"], "bellman_ford")
        self.assertAlmostEqual(sp_bf["cost"], 2.0)
        with self.assertRaises(ValueError):
            optimization.shortest_path(["S", "A", "B"], [("S", "A", 1.0), ("A", "B", -3.0), ("B", "A", 1.0)], "S", "B")

        mf = optimization.max_flow(["S", "A", "B", "T"], [("S", "A", 10), ("S", "B", 5), ("A", "B", 15), ("A", "T", 5), ("B", "T", 10)], "S", "T")
        self.assertTrue(mf["certified_optimal"])
        self.assertAlmostEqual(mf["max_flow"], 15.0)

        # Intra-day ship-before-produce inventory stockout masked by aggregate end-of-day balance
        ev_bad = optimization.check_event_ordering(5.0, [{"period": 1, "kind": "ship", "qty": 8.0}, {"period": 1, "kind": "produce", "qty": 6.0}])
        self.assertFalse(ev_bad["feasible"])
        self.assertTrue(ev_bad["aggregate_end_feasible"])
        self.assertTrue(ev_bad["masked_by_aggregate"])
        self.assertAlmostEqual(ev_bad["max_shortfall"], 3.0)
        ev_ok = optimization.check_event_ordering(5.0, [{"period": 1, "kind": "produce", "qty": 6.0}, {"period": 1, "kind": "ship", "qty": 8.0}])
        self.assertTrue(ev_ok["feasible"])

        # Exact Fraction / Decimal tie resolution
        scores_exact = {"plan_b": Fraction(1, 3) + Fraction(1, 6), "plan_a": Decimal("0.5"), "plan_c": Fraction(4999999999999, 10000000000000)}
        ties = optimization.resolve_exact_ties(["plan_b", "plan_a", "plan_c"], lambda k: scores_exact[k], sense="maximize", tie_break="smallest")
        self.assertEqual(ties["best_candidate"], "plan_a")
        self.assertEqual(set(ties["tied_winners"]), {"plan_a", "plan_b"})
        with self.assertRaises(TypeError):
            optimization.resolve_exact_ties(["a", "b"], lambda _: 0.5)  # type: ignore[arg-type,return-value]

        # Farkas rational infeasibility proof + tamper rejection + CLI run
        infeas_spec = {
            "name": "infeas_lp",
            "variables": [{"name": "x", "lower": 0}, {"name": "y", "lower": 0}],
            "objective": {"name": "cost", "sense": "minimize", "coefficients": {"x": 1.0, "y": 1.0}},
            "constraints": [
                {"name": "upper", "coefficients": {"x": 1.0, "y": 1.0}, "sense": "<=", "rhs": 2.0},
                {"name": "lower", "coefficients": {"x": 1.0, "y": 1.0}, "sense": ">=", "rhs": 5.0},
            ],
        }
        farkas = optimization.certify_linear_infeasibility(infeas_spec)
        self.assertTrue(farkas["certified"])
        self.assertTrue(farkas["verification"]["passed"])
        tampered = dict(farkas["certificate"])
        tampered["weighted_rhs"] = "-1/100"
        with self.assertRaises(ValueError):
            optimization.verify_farkas_certificate(infeas_spec, tampered)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cfg_p, out_p = tdir / "infeas.json", tdir / "out"
            cfg_p.write_text(json.dumps(infeas_spec), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(optimization.main(["run", "--config", str(cfg_p), "--out", str(out_p)]), 0)
            res_json = json.loads((out_p / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res_json["status"], "infeasible")
            self.assertTrue(res_json["farkas"]["certified"])


class EvaluationEngineTests(unittest.TestCase):
    def test_directions_entropy_constant_guard_ahp_fuzzy_pca_dea(self) -> None:
        mat = np.array([[80.0, 10.0, 5.0], [90.0, 20.0, 5.0], [70.0, 8.0, 5.0], [85.0, 12.0, 5.0]])
        with self.assertRaises(ValueError):
            evaluation.transform_indicators(mat, None)
        with self.assertRaises(ValueError):
            evaluation.transform_indicators(mat, ["positive", "unknown_dir", "positive"])

        # Midpoint + interval + qualitative transformations
        mixed = np.array([[7.0, 36.5, "A"], [8.5, 37.0, "B"], [6.0, 38.5, "C"]], dtype=object)
        tr = evaluation.transform_indicators(
            mixed, ["midpoint", "interval", "qualitative"],
            targets={0: 7.0}, intervals={1: (36.3, 37.2)}, qualitative_mappings={2: {"A": 1.0, "B": 0.7, "C": 0.3}},
        )
        self.assertAlmostEqual(float(tr["matrix"][0, 0]), 1.0)
        self.assertAlmostEqual(float(tr["matrix"][1, 1]), 1.0)

        # Entropy weights assigns exact 0 weight to constant column 2 & works end-to-end with TOPSIS
        ew = evaluation.entropy_weights(mat)
        self.assertIn(2, ew["constant_columns"])
        self.assertAlmostEqual(float(ew["weights"][2]), 0.0)
        ev = evaluation.run_evaluation(mat, directions=["positive", "negative", "positive"], method="entropy_topsis", stability_iterations=100)
        self.assertEqual(len(ev["ranking_table"]), 4)
        self.assertIn("vs_equal_baseline", ev)

        cw = evaluation.critic_weights(mat)
        self.assertAlmostEqual(float(cw["weights"][2]), 0.0)

        # AHP fail-closed on missing matrix & CR >= 0.10
        with self.assertRaises(ValueError):
            evaluation.ahp_weights(None)
        ahp_ok = evaluation.ahp_weights([[1.0, 2.0, 4.0], [0.5, 1.0, 2.0], [0.25, 0.5, 1.0]])
        self.assertTrue(ahp_ok["consistent"])
        self.assertLess(ahp_ok["cr"], 0.10)
        inconsistent = [[1.0, 9.0, 1.0 / 9.0], [1.0 / 9.0, 1.0, 9.0], [9.0, 1.0 / 9.0, 1.0]]
        with self.assertRaises(evaluation.AHPConsistencyError):
            evaluation.ahp_weights(inconsistent)

        # Fuzzy evaluation, PCA, and DEA CCR
        self.assertAlmostEqual(evaluation.triangular_membership(0.5, 0.0, 0.5, 1.0), 1.0)
        fz = evaluation.fuzzy_evaluate([[0.7, 0.2, 0.1], [0.1, 0.6, 0.3]], [0.6, 0.4], ["excellent", "good", "fair"], grade_scores=[95, 80, 60])
        self.assertEqual(fz["grade"], "excellent")
        self.assertIsNotNone(fz["score"])

        pca = evaluation.pca_score([[1.0, 2.0, 1.5], [2.5, 3.8, 3.1], [4.0, 6.1, 4.9], [5.2, 7.9, 6.5]])
        self.assertEqual(int(pca["ranks"][3]), 1)

        dea = evaluation.dea_ccr([[2.0, 3.0], [2.0, 3.0], [4.0, 6.0]], [[10.0], [5.0], [10.0]], orientation="input")
        self.assertAlmostEqual(float(dea["efficiency"][0]), 1.0, places=5)
        self.assertAlmostEqual(float(dea["efficiency"][1]), 0.5, places=5)
        dea_out = evaluation.dea_ccr([[2.0, 3.0], [2.0, 3.0], [4.0, 6.0]], [[10.0], [5.0], [10.0]], orientation="output")
        self.assertAlmostEqual(float(dea_out["efficiency"][0]), 1.0, places=5)
        self.assertAlmostEqual(float(dea_out["efficiency"][1]), 0.5, places=5)

    def test_tied_winners_row_order_invariance_and_cli(self) -> None:
        # Symmetric tied winners A=[1,0] and B=[0,1] under equal base weights [0.5, 0.5]
        rows_abc = np.array([[1.0, 0.0], [0.0, 1.0], [0.2, 0.2]])
        names_abc = ["PlanA", "PlanB", "PlanC"]
        perm = [2, 1, 0]
        s1 = evaluation.weight_perturbation_stability(rows_abc, [0.5, 0.5], object_names=names_abc, iterations=250, seed=2026)
        s2 = evaluation.weight_perturbation_stability(rows_abc[perm], [0.5, 0.5], object_names=[names_abc[i] for i in perm], iterations=250, seed=2026)
        self.assertEqual(s1["tied_first_names"], ["PlanA", "PlanB"])
        self.assertEqual(s2["tied_first_names"], ["PlanA", "PlanB"])
        for key in ("first_place_retention", "any_first_place_retention", "mean_spearman", "mean_kendall", "mean_top_k_consistency"):
            self.assertAlmostEqual(s1[key], s2[key], places=12)
        self.assertEqual(s1["first_place_frequency"], s2["first_place_frequency"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            csv_p, out_p = tdir / "eval.csv", tdir / "out"
            pd.DataFrame({"city": ["C1", "C2", "C3"], "gdp": [90, 80, 95], "emission": [12, 8, 15]}).to_csv(csv_p, index=False)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = evaluation.main(["run", "--data", str(csv_p), "--directions", "positive,negative", "--out", str(out_p)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_p / "result.json").exists())


class StatisticsEngineTests(unittest.TestCase):
    def test_fold_isolated_tabular_missing_labels_and_honest_single_class_auc(self) -> None:
        rng = np.random.default_rng(2026)
        n = 48
        # Shifted feature distribution across rows so per-fold medians/means differ strictly from global fit
        x_num = np.concatenate([rng.normal(0.0, 1.0, n // 2), rng.normal(10.0, 1.0, n // 2)])
        x_num[0] = np.nan
        df_x = pd.DataFrame({
            "x1": x_num,
            "x2": rng.normal(0.0, 1.0, n),
            "cat": np.where(rng.random(n) < 0.1, None, rng.choice(["L", "M", "H"], n)),
        })
        y = np.array([i % 2 for i in range(n)], dtype=int)
        groups = np.array([f"G{i % 6}" for i in range(n)])

        for strat in ("stratified", "group", "time"):
            rep = statistics.evaluate_tabular_classifiers(
                df_x, y, cv_splits=4, split_strategy=strat, groups=(groups if strat == "group" else None),
            )
            self.assertTrue(rep["leakage_audit"]["verified_no_global_fit"])
            self.assertEqual(rep["leakage_audit"]["preprocessing_fit_scope"], "train_fold_only")

        # Missing labels intercepted before splitting (including NumPy stringified 'nan'!)
        y_nan_str = np.array(["pos" if v == 1 else "neg" for v in y] + [np.nan])  # dtype '<U32' with 'nan'
        df_plus = pd.concat([df_x, df_x.iloc[[0]]], ignore_index=True)
        with self.assertRaises(ValueError):
            statistics.evaluate_tabular_classifiers(df_plus, y_nan_str)
        dropped_rep = statistics.evaluate_tabular_classifiers(df_plus, y_nan_str, missing_label_policy="drop", cv_splits=4)
        self.assertEqual(dropped_rep["dropped_missing_label_rows"], 1)
        self.assertEqual(len(dropped_rep["classes"]), 2)

        # Single-class validation fold under TimeSeriesSplit: late tail is purely class 0
        y_tail_zero = np.array([0, 1] * 10 + [0] * 10, dtype=int)
        x_tail = rng.normal(0.0, 1.0, (30, 2))
        with self.assertRaises(ValueError):
            statistics.evaluate_tabular_classifiers(x_tail, y_tail_zero, split_strategy="time", cv_splits=3, selection_metric="roc_auc", allow_metric_fallback=False)
        fb = statistics.evaluate_tabular_classifiers(x_tail, y_tail_zero, split_strategy="time", cv_splits=3, selection_metric="roc_auc", allow_metric_fallback=True)
        self.assertTrue(fb["metric_fallback_used"])
        self.assertEqual(fb["requested_selection_metric"], "roc_auc")
        self.assertEqual(fb["effective_selection_metric"], "macro_f1")
        for m_stats in fb["models"].values():
            self.assertIsNone(m_stats["roc_auc"])

        # Majority baseline retained on uninformative pure-noise imbalanced classification
        x_noise = rng.normal(0.0, 1.0, (60, 3))
        y_imb = np.array([0] * 54 + [1] * 6, dtype=int)
        noise_rep = statistics.evaluate_tabular_classifiers(x_noise, y_imb, selection_metric="accuracy", min_margin_over_baseline=0.05)
        self.assertTrue(noise_rep["baseline_retained"])

    def test_hypothesis_tests_ols_vif_heteroskedasticity_logistic_separation_and_cli(self) -> None:
        rng = np.random.default_rng(7)
        a, b = rng.normal(5.0, 1.0, 25), rng.normal(3.5, 1.0, 25)
        desc = statistics.descriptive_stats(pd.DataFrame({"a": a, "b": b}))
        self.assertEqual(len(desc), 2)
        self.assertLess(statistics.t_test(a, b)["p_value"], 0.01)
        self.assertGreater(statistics.t_test(a, b, paired=True)["difference"], 0.0)
        self.assertLess(statistics.mann_whitney_test(a, b)["p_value"], 0.01)
        self.assertLess(statistics.wilcoxon_paired_test(b, a)["p_value"], 0.01)
        g3 = rng.normal(7.0, 1.0, 25)
        self.assertLess(statistics.one_way_anova([a, b, g3])["p_value"], 0.001)
        self.assertLess(statistics.kruskal_wallis_test([a, b, g3])["p_value"], 0.001)
        padj = statistics.adjust_pvalues([0.001, 0.02, 0.50], method="fdr_bh")
        self.assertEqual(padj["rejected"], [True, True, False])
        pbonf = statistics.adjust_pvalues([0.001, 0.02, 0.50], method="bonferroni")
        self.assertAlmostEqual(pbonf["adjusted_p_values"][1], 0.06)

        # OLS with high VIF + heteroskedasticity
        x1 = np.linspace(1.0, 10.0, 60)
        x2 = x1 + rng.normal(0.0, 0.05, 60)
        y_ols = 2.0 + 3.0 * x1 + rng.normal(0.0, 0.4 * x1)
        ols = statistics.fit_ols(np.column_stack([x1, x2]), y_ols, feature_names=["x1", "x2"])
        self.assertGreater(ols["rmse_improvement_vs_mean_baseline"], 0.5)
        self.assertEqual(set(ols["diagnostics"]["vif"]["high_vif_features"]), {"x1", "x2"})
        self.assertTrue(ols["diagnostics"]["heteroskedasticity_detected"])

        # Logistic OR/CI + complete separation rejection
        xl = rng.normal(0.0, 1.0, (120, 2))
        probs = 1.0 / (1.0 + np.exp(-(0.3 + 1.4 * xl[:, 0] - 0.8 * xl[:, 1])))
        yl = (rng.random(120) < probs).astype(int)
        logit = statistics.fit_logistic(xl, yl, feature_names=["f1", "f2"])
        self.assertGreater(logit["coefficients"][1]["odds_ratio"], 1.0)
        self.assertEqual(len(logit["coefficients"][1]["odds_ratio_ci"]), 2)
        x_sep = np.array([-3.0, -2.0, -1.0, 1.0, 2.0, 3.0])
        y_sep = np.array([0, 0, 0, 1, 1, 1])
        with self.assertRaises(ValueError):
            statistics.fit_logistic(x_sep, y_sep)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            csv_p, out_p = tdir / "stat.csv", tdir / "out"
            pd.DataFrame({"x1": x1, "y": y_ols}).to_csv(csv_p, index=False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(statistics.main(["run", "--data", str(csv_p), "--task", "ols", "--target", "y", "--out", str(out_p)]), 0)
            self.assertTrue((out_p / "result.json").exists())


class MechanisticEngineTests(unittest.TestCase):
    def test_fvm_pde_convergence_ode_invariants_calibration_sobol_and_mc(self) -> None:
        # 1. 1D FVM PDE second-order convergence + insulated mass conservation
        pde_dir = mechanistic.solve_1d_fvm_pde(
            lambda x: np.sin(math.pi * x), x_span=(0.0, 1.0), t_span=(0.0, 0.1), n_grid=21, diffusivity=0.1,
            left_bc={"type": "dirichlet", "value": 0.0}, right_bc={"type": "dirichlet", "value": 0.0},
        )
        self.assertTrue(pde_dir["verified"])
        self.assertAlmostEqual(float(pde_dir["grid_convergence"]["observed_order"]), 2.0, delta=0.15)
        exact = np.exp(-0.1 * (math.pi ** 2) * 0.1) * np.sin(math.pi * pde_dir["x"])
        self.assertLess(float(np.max(np.abs(pde_dir["u"][:, -1] - exact))), 5e-4)

        pde_ins = mechanistic.solve_1d_fvm_pde(lambda x: 1.0 + 0.5 * np.cos(math.pi * x), n_grid=25, diffusivity=0.05, velocity=0.02, t_span=(0.0, 0.2))
        self.assertTrue(pde_ins["conservation_passed"])
        self.assertLess(abs(pde_ins["conservation_check"]["final_mass"] - pde_ins["conservation_check"]["initial_mass"]), 1e-9)

        # 2. ODE invariant residual check + nonlinear ODE parameter calibration
        ode_ok = mechanistic.solve_ode_verified(
            lambda t, y: [y[1], -4.0 * y[0]], (0.0, 2.0 * math.pi), [1.0, 0.0],
            invariant={"energy": lambda t, y: 0.5 * (y[1] ** 2 + 4.0 * y[0] ** 2)}, rtol=1e-8, atol=1e-10,
        )
        self.assertTrue(ode_ok["verified"])
        self.assertTrue(ode_ok["invariant_check"]["passed"])
        ode_bad_inv = mechanistic.solve_ode_verified(
            lambda t, y: [-0.5 * y[0]], (0.0, 2.0), [1.0], invariant=lambda t, y: y[0], invariant_tolerance=1e-3,
        )
        self.assertFalse(ode_bad_inv["verified"])
        self.assertFalse(ode_bad_inv["invariant_check"]["passed"])
        ode_stiff = mechanistic.solve_ode_verified(lambda t, y: [-500.0 * (y[0] - math.cos(t))], (0.0, 1.0), [1.0], check_stiffness=True)
        self.assertTrue(ode_stiff["verified"])
        self.assertTrue(ode_stiff["stiffness_check"]["checked"])

        ts = np.linspace(0.0, 3.0, 25)
        y_obs = 2.5 * np.exp(-0.8 * ts)
        cal = mechanistic.calibrate_ode_parameters(
            lambda th: th[0] * np.exp(-th[1] * ts) - y_obs, [1.5, 0.3], bounds=([0.0, 0.0], [10.0, 5.0]), parameter_names=["A", "k"],
        )
        self.assertTrue(cal["success"])
        self.assertTrue(cal["identifiable"])
        self.assertAlmostEqual(cal["parameters"]["A"], 2.5, places=6)
        self.assertAlmostEqual(cal["parameters"]["k"], 0.8, places=6)

        # 3. Owen-scrambled Sobol sensitivity on Ishigami benchmark
        sob = mechanistic.sobol_sensitivity(
            lambda x: math.sin(x[0]) + 7.0 * (math.sin(x[1]) ** 2) + 0.1 * (x[2] ** 4) * math.sin(x[0]),
            [(-math.pi, math.pi)] * 3, parameter_names=["x1", "x2", "x3"], n_samples=512, seed=2026,
        )
        self.assertEqual(sob["sampler"], "owen_scrambled_sobol")
        self.assertLess(abs(sob["S1"]["x3"]), 0.08)
        self.assertGreater(sob["ST"]["x3"], 0.15)
        self.assertEqual(sob["ranking"][0], "x1")

        # 4. Antithetic Monte Carlo variance reduction + exact discrete optimum neighborhood check + CLI
        mc = mechanistic.run_monte_carlo(lambda u: float(np.exp(u[0])), n_replications=1000, antithetic=True, event_threshold=1.5, seed=2026)
        self.assertTrue(mc["converged"])
        self.assertLess(mc["pair_correlation"], -0.9)
        self.assertGreater(mc["variance_reduction_ratio"], 5.0)
        self.assertAlmostEqual(mc["mean"], math.e - 1.0, delta=0.02)
        self.assertIsNotNone(mc["event_wilson_ci"])

        nb = mechanistic.verify_discrete_optimum_neighborhood(
            3, lambda k: float(-(k - 3) ** 2), exact_score_fn=lambda k: Fraction(-((k - 3) ** 2)),
        )
        self.assertTrue(nb["verified"])

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "mech-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mechanistic.main(["run", "--task", "pde", "--out", str(out_p)]), 0)
            self.assertTrue((out_p / "result.json").exists())


if __name__ == "__main__":
    unittest.main()
