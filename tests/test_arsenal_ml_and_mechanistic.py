"""Comprehensive tests for QIMEN v1.2.0 solver arsenal, mechanistic package, tabular ML, and installer."""

from __future__ import annotations

import builtins
import importlib.util
import math
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

from cumcm_lab.mechanistic import (
    calibrate_nonlinear_parameters,
    global_sensitivity_analysis,
    run_monte_carlo_experiment,
    solve_1d_advection_diffusion_reaction,
    solve_nonlinear_least_squares,
    solve_ode_initial_value,
    solve_ode_verified,
)
from cumcm_lab.optimization import scipy_families
from cumcm_lab.optimization.constraints import LinearConstraint
from cumcm_lab.optimization.expressions import LinearExpression
from cumcm_lab.optimization.objectives import LinearObjective
from cumcm_lab.optimization.problem import OptimizationProblem
from cumcm_lab.optimization.selection import select_solver
from cumcm_lab.optimization.solvers import (
    HighspyAdapter,
    ScipyLinprogAdapter,
    ScipyMilpAdapter,
    capabilities_as_dict,
    detect_solver_capabilities,
    locate_matlab_executable,
    solve,
    solve_with_highspy,
)
from cumcm_lab.optimization.solvers import highs_adapter as highs_adapter_mod
from cumcm_lab.optimization.solvers.optional_commercial import commercial_solver_status
from cumcm_lab.optimization.structures.knapsack import build_knapsack_problem
from cumcm_lab.optimization.types import (
    ConstraintSense,
    ObjectiveSense,
    OptimizationStatus,
    VariableType,
)
from cumcm_lab.optimization.validation import validate_solution
from cumcm_lab.optimization.variables import DecisionVariable
from cumcm_lab.statistics import (
    evaluate_clustering_stability,
    evaluate_tabular_classifiers,
)

HIGHSPY_AVAILABLE = importlib.util.find_spec("highspy") is not None
SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None
SKLEARN_AVAILABLE = importlib.util.find_spec("sklearn") is not None
REPO_ROOT = Path(__file__).resolve().parents[1]


def _block_import(blocked_prefix: str):
    real_import = builtins.__import__

    def _guarded(name, globals=None, locals=None, fromlist=(), level=0):
        if name == blocked_prefix or name.startswith(blocked_prefix + "."):
            raise ImportError(f"Simulated missing package: {blocked_prefix}")
        return real_import(name, globals, locals, fromlist, level)

    return _guarded


def _sample_lp() -> OptimizationProblem:
    return OptimizationProblem(
        name="arsenal_lp",
        question_id="Q1",
        task_type="linear_programming",
        variables=[
            DecisionVariable("x", lower_bound=0.0, unit="u"),
            DecisionVariable("y", lower_bound=0.0, unit="u"),
        ],
        objectives=[
            LinearObjective(
                "cost",
                LinearExpression({"x": 1.0, "y": 1.0}, constant=5.0),
                ObjectiveSense.MINIMIZE,
            )
        ],
        constraints=[
            LinearConstraint("c1", LinearExpression({"x": 1.0, "y": 2.0}), ConstraintSense.GREATER_EQUAL, 4.0),
            LinearConstraint("c2", LinearExpression({"x": 4.0, "y": 2.0}), ConstraintSense.GREATER_EQUAL, 12.0),
        ],
    )


def _sample_max_mip() -> OptimizationProblem:
    return OptimizationProblem(
        name="arsenal_mip",
        question_id="Q2",
        task_type="mixed_integer_linear_programming",
        variables=[
            DecisionVariable("x", variable_type=VariableType.INTEGER, lower_bound=0.0, upper_bound=5.0),
            DecisionVariable("y", variable_type=VariableType.CONTINUOUS, lower_bound=0.0, upper_bound=5.0),
        ],
        objectives=[
            LinearObjective(
                "profit",
                LinearExpression({"x": 3.0, "y": 2.0}, constant=10.0),
                ObjectiveSense.MAXIMIZE,
            )
        ],
        constraints=[
            LinearConstraint("budget", LinearExpression({"x": 2.0, "y": 1.0}), ConstraintSense.LESS_EQUAL, 7.5),
            LinearConstraint("cap_y", LinearExpression({"y": 1.0}), ConstraintSense.LESS_EQUAL, 3.0),
        ],
    )


class HighspyAndMatlabDiscoveryTests(unittest.TestCase):
    def test_backward_compatible_exports_and_Auto_priority(self) -> None:
        self.assertIs(highs_adapter_mod.ScipyLinprogAdapter, ScipyLinprogAdapter)
        self.assertIs(highs_adapter_mod.ScipyMilpAdapter, ScipyMilpAdapter)

        caps = detect_solver_capabilities()
        caps_dict = capabilities_as_dict(caps)
        self.assertTrue(caps["highspy"].adapter_implemented)
        self.assertEqual(caps["highspy"].available, HIGHSPY_AVAILABLE)
        self.assertEqual(caps_dict["highspy"]["adapter_implemented"], True)

        if SCIPY_AVAILABLE:
            self.assertEqual(select_solver(_sample_lp(), {"preferred": "auto"}, caps).selected, "scipy_highs")
            self.assertEqual(select_solver(_sample_max_mip(), {"preferred": "auto"}, caps).selected, "scipy_milp")

    def test_highspy_simulated_import_error_fallback(self) -> None:
        lp = _sample_lp()
        with patch("builtins.__import__", side_effect=_block_import("highspy")):
            res = HighspyAdapter().solve(lp, {})
        self.assertIs(res.status, OptimizationStatus.SOLVER_UNAVAILABLE)
        self.assertFalse(res.has_feasible_solution)
        self.assertFalse(res.proven_optimal)

        if not HIGHSPY_AVAILABLE and SCIPY_AVAILABLE:
            res_fb, meta = solve(lp, {"preferred": "highspy", "allow_fallback": True})
            self.assertEqual(res_fb.solver_name, "scipy_highs")
            self.assertTrue(meta["fallback_used"])

    @unittest.skipUnless(HIGHSPY_AVAILABLE, "highspy is not installed in this environment")
    def test_highspy_lp_milp_infeasible_unbounded_and_gap_honesty(self) -> None:
        lp = _sample_lp()
        res_lp, meta_lp = solve(lp, {"preferred": "highspy", "allow_fallback": False})
        self.assertEqual(meta_lp["selected"], "highspy")
        self.assertIs(res_lp.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(res_lp.proven_optimal)
        self.assertAlmostEqual(res_lp.values["x"], 8.0 / 3.0, places=6)
        self.assertAlmostEqual(res_lp.values["y"], 2.0 / 3.0, places=6)
        self.assertAlmostEqual(res_lp.objective_value or 0.0, 25.0 / 3.0, places=6)
        self.assertAlmostEqual(res_lp.dual_values["c1"], 1.0 / 3.0, places=5)
        self.assertAlmostEqual(res_lp.dual_values["c2"], 1.0 / 6.0, places=5)
        self.assertTrue(validate_solution(lp, res_lp.values, reported_objective=res_lp.objective_value).feasible)

        mip = _sample_max_mip()
        res_mip = solve_with_highspy(mip)
        self.assertIs(res_mip.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(res_mip.proven_optimal)
        self.assertEqual(res_mip.relative_gap, 0.0)
        self.assertAlmostEqual(res_mip.objective_value or 0.0, 22.0, places=6)
        self.assertAlmostEqual(res_mip.best_bound or 0.0, 22.0, places=6)
        self.assertTrue(validate_solution(mip, res_mip.values, reported_objective=res_mip.objective_value).feasible)

        # Infeasible & unbounded disambiguation
        inf_lp = OptimizationProblem(
            name="inf",
            question_id="Q1",
            task_type="linear_programming",
            variables=[DecisionVariable("x", lower_bound=None, upper_bound=None)],
            objectives=[LinearObjective("c", LinearExpression({"x": 1.0}), ObjectiveSense.MINIMIZE)],
            constraints=[
                LinearConstraint("ge", LinearExpression({"x": 1.0}), ConstraintSense.GREATER_EQUAL, 3.0),
                LinearConstraint("le", LinearExpression({"x": 1.0}), ConstraintSense.LESS_EQUAL, 1.0),
            ],
        )
        self.assertIs(solve_with_highspy(inf_lp).status, OptimizationStatus.INFEASIBLE)

        unb_lp = OptimizationProblem(
            name="unb",
            question_id="Q1",
            task_type="linear_programming",
            variables=[DecisionVariable("x", lower_bound=0.0, upper_bound=None)],
            objectives=[LinearObjective("p", LinearExpression({"x": 1.0}), ObjectiveSense.MAXIMIZE)],
            constraints=[],
        )
        self.assertIs(solve_with_highspy(unb_lp).status, OptimizationStatus.UNBOUNDED)

        # Gap honesty: construct multi-item binary knapsack with loose mip_gap=0.50 and node_limit=1
        rng = np.random.default_rng(42)
        vals = [float(v) for v in rng.integers(15, 95, size=28)]
        wts = [float(w) for w in rng.integers(5, 40, size=28)]
        knap = build_knapsack_problem(values=vals, weights=wts, capacity=float(sum(wts) * 0.37))
        res_loose = solve_with_highspy(knap, {"mip_gap": 0.60, "presolve": False, "node_limit": 1})
        if res_loose.relative_gap is not None and res_loose.relative_gap > 1e-6:
            self.assertIs(res_loose.status, OptimizationStatus.FEASIBLE)
            self.assertFalse(res_loose.proven_optimal)
            self.assertTrue(any("gap" in w.lower() for w in res_loose.warnings))

    def test_matlab_off_path_windows_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / "MATLAB" / "R2024a" / "bin"
            fake_root.mkdir(parents=True)
            fake_exe = fake_root / ("matlab.exe" if Path("C:/").anchor else "matlab")
            fake_exe.write_bytes(b"stub")
            with patch("shutil.which", return_value=None), patch.dict(
                "os.environ",
                {"ProgramFiles": tmp, "MATLAB_ROOT": str(Path(tmp) / "MATLAB" / "R2024a")},
                clear=False,
            ):
                exe_path, rel_ver = locate_matlab_executable()
                caps = detect_solver_capabilities()
                comm = commercial_solver_status()
            self.assertIsNotNone(exe_path)
            self.assertEqual(rel_ver, "R2024a")
            self.assertTrue(caps["matlab"].installed)
            self.assertTrue(caps["matlab"].available)
            self.assertFalse(caps["matlab"].adapter_implemented)
            self.assertIn("matlab.exe" if "matlab.exe" in str(exe_path).lower() else "matlab", str(comm["matlab"]["executable"]).lower())


@unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for mechanistic tests")
class MechanisticPackageTests(unittest.TestCase):
    def test_module_line_budgets_and_backward_compatible_reexports(self) -> None:
        sf_path = REPO_ROOT / "src" / "cumcm_lab" / "optimization" / "scipy_families.py"
        sf_lines = len(sf_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(sf_lines, 600, f"scipy_families.py has {sf_lines} lines (>=600)")

        mech_dir = REPO_ROOT / "src" / "cumcm_lab" / "mechanistic"
        for py_file in mech_dir.glob("*.py"):
            n_lines = len(py_file.read_text(encoding="utf-8").splitlines())
            self.assertLess(n_lines, 600, f"{py_file.name} has {n_lines} lines (>=600)")

        self.assertIs(scipy_families.solve_ode_verified, solve_ode_verified)
        self.assertIs(scipy_families.calibrate_nonlinear_parameters, calibrate_nonlinear_parameters)
        self.assertIs(scipy_families.solve_ode_initial_value, solve_ode_initial_value)
        self.assertIs(scipy_families.solve_nonlinear_least_squares, solve_nonlinear_least_squares)

    def test_sobol_ishigami_and_morris_oat_sensitivity(self) -> None:
        a, b = 7.0, 0.1

        def ishigami(x: np.ndarray) -> float:
            return float(math.sin(x[0]) + a * (math.sin(x[1]) ** 2) + b * (x[2] ** 4) * math.sin(x[0]))

        bounds = {"x1": (-math.pi, math.pi), "x2": (-math.pi, math.pi), "x3": (-math.pi, math.pi)}
        res = global_sensitivity_analysis(ishigami, bounds, n_samples=512, seed=20261123, method="saltelli_sobol")

        # Analytical Ishigami indices: V = a^2/8 + b*pi^4/5 + b^2*pi^8/18 + 0.5
        var_exact = (a**2) / 8.0 + b * (math.pi**4) / 5.0 + (b**2) * (math.pi**8) / 18.0 + 0.5
        s1_1_exact = (0.5 * (1.0 + b * (math.pi**4) / 5.0) ** 2) / var_exact
        s1_2_exact = ((a**2) / 8.0) / var_exact
        st_1_exact = s1_1_exact + (b**2) * (math.pi**8) * (8.0 / 225.0) / var_exact
        st_3_exact = (b**2) * (math.pi**8) * (8.0 / 225.0) / var_exact

        self.assertAlmostEqual(res["S1"]["x1"], s1_1_exact, delta=0.05)
        self.assertAlmostEqual(res["S1"]["x2"], s1_2_exact, delta=0.05)
        self.assertAlmostEqual(res["S1"]["x3"], 0.0, delta=0.05)
        self.assertAlmostEqual(res["ST"]["x1"], st_1_exact, delta=0.06)
        self.assertAlmostEqual(res["ST"]["x2"], s1_2_exact, delta=0.06)
        self.assertAlmostEqual(res["ST"]["x3"], st_3_exact, delta=0.06)
        self.assertGreater(res["interaction_index"]["x3"], 0.18)
        self.assertEqual(len(res["tornado_table"]), 3)
        for key in ("x1", "x2", "x3"):
            lo, hi = res["ST_ci"][key]
            self.assertLessEqual(lo, hi)

        # Monotone linear-nonlinear test under Morris OAT
        def monotone_fn(x: np.ndarray) -> float:
            return float(5.0 * x[0] - 2.0 * (x[1] ** 2) + 0.05 * x[2])

        morris = global_sensitivity_analysis(
            monotone_fn,
            [(0.0, 1.0), (0.0, 1.0), (0.0, 1.0)],
            parameter_names=["alpha", "beta", "gamma"],
            n_samples=128,
            seed=20261123,
            method="morris_oat",
        )
        self.assertEqual(morris["ranking"], ["alpha", "beta", "gamma"])
        self.assertGreater(morris["spearman_rho"]["alpha"], 0.7)
        self.assertLess(morris["spearman_rho"]["beta"], -0.2)

    def test_1d_pde_analytical_fourier_decay_insulated_conservation_and_robin(self) -> None:
        # 1. Homogeneous Dirichlet 1D heat equation: exact u(x, T) = exp(-D * pi^2 * T) * sin(pi * x)
        D = 0.1
        T = 0.25
        pde_dir = solve_1d_advection_diffusion_reaction(
            lambda x: np.sin(np.pi * x),
            x_span=(0.0, 1.0),
            t_span=(0.0, T),
            n_grid=61,
            diffusivity=D,
            left_bc={"type": "dirichlet", "value": 0.0},
            right_bc={"type": "dirichlet", "value": 0.0},
        )
        self.assertTrue(pde_dir["verified"])
        exact_dir = np.exp(-D * (np.pi**2) * T) * np.sin(np.pi * pde_dir["x"])
        self.assertLess(float(np.max(np.abs(pde_dir["u"][:, -1] - exact_dir))), 1.5e-3)

        # 2. Insulated Neumann 1D diffusion: exact u(x, T) = 1 + 0.5 * exp(-D * pi^2 * T) * cos(pi * x)
        pde_neu = solve_1d_advection_diffusion_reaction(
            lambda x: 1.0 + 0.5 * np.cos(np.pi * x),
            x_span=(0.0, 1.0),
            t_span=(0.0, T),
            n_grid=61,
            diffusivity=D,
            left_bc={"type": "insulated"},
            right_bc={"type": "neumann", "flux": 0.0},
        )
        self.assertTrue(pde_neu["verified"])
        self.assertTrue(pde_neu["conservation_check"]["insulated_zero_source"])
        self.assertLess(pde_neu["conservation_check"]["max_mass_drift"], 1e-8)
        exact_neu = 1.0 + 0.5 * np.exp(-D * (np.pi**2) * T) * np.cos(np.pi * pde_neu["x"])
        self.assertLess(float(np.max(np.abs(pde_neu["u"][:, -1] - exact_neu))), 1.5e-3)

        # 3. Robin convective cooling + reaction decay: energy balance residual verified
        pde_rob = solve_1d_advection_diffusion_reaction(
            lambda x: np.full_like(x, 100.0, dtype=float),
            x_span=(0.0, 1.0),
            t_span=(0.0, 0.4),
            n_grid=51,
            diffusivity=0.2,
            velocity=0.05,
            reaction=lambda x, t, u: -0.3 * (u - 20.0),
            left_bc={"type": "insulated"},
            right_bc={"type": "robin", "h": 1.5, "u_inf": 20.0},
        )
        self.assertTrue(pde_rob["verified"])
        self.assertLess(pde_rob["conservation_check"]["final_mass"], pde_rob["conservation_check"]["initial_mass"])
        self.assertGreater(float(np.min(pde_rob["u"][:, -1])), 20.0)

    def test_monte_carlo_antithetic_variance_reduction_and_wilson_ci(self) -> None:
        # E[exp(U)] = e - 1, P(exp(U) >= 1.5) = 1 - ln(1.5)
        exact_mean = math.e - 1.0
        exact_prob = 1.0 - math.log(1.5)

        crude = run_monte_carlo_experiment(
            lambda u: float(math.exp(float(u[0]))),
            n_replications=1200,
            dim=1,
            seed=20261123,
            antithetic=False,
            event_threshold=1.5,
        )
        anti = run_monte_carlo_experiment(
            lambda u: float(math.exp(float(u[0]))),
            n_replications=1200,
            dim=1,
            seed=20261123,
            antithetic=True,
            event_threshold=1.5,
        )
        self.assertTrue(crude["converged"])
        self.assertTrue(anti["converged"])
        self.assertLess(anti["se"], 0.4 * crude["se"])
        self.assertGreater(anti["variance_reduction_ratio"], 6.0)
        self.assertLess(anti["pair_correlation"], -0.90)
        self.assertLessEqual(anti["ci_95"][0], exact_mean)
        self.assertGreaterEqual(anti["ci_95"][1], exact_mean)
        w_lo, w_hi = crude["event_wilson_ci"]
        self.assertLessEqual(w_lo, exact_prob)
        self.assertGreaterEqual(w_hi, exact_prob)


@unittest.skipUnless(SKLEARN_AVAILABLE, "scikit-learn is required for tabular ML tests")
class TabularMlAndClusteringTests(unittest.TestCase):
    def test_zero_leakage_and_baseline_retention_on_noise_data(self) -> None:
        rng = np.random.default_rng(20261123)
        X = rng.normal(0.0, 1.0, size=(160, 5))
        # Inject extreme spike in row 0 and missing values so leaked global scaling/imputation is detectable
        X[0, 0] = 500.0
        X[5:15, 0] = np.nan
        y = rng.integers(0, 2, size=160)

        res = evaluate_tabular_classifiers(
            X,
            y,
            feature_names=["f0", "f1", "f2", "f3", "f4"],
            cv_splits=5,
            seed=20261123,
            min_margin_over_baseline=0.02,
        )
        self.assertTrue(res["leakage_audit"]["verified_no_global_fit"])
        fold_means = res["leakage_audit"]["fold_scaler_means_first_feature"]
        self.assertEqual(len(fold_means), 5)
        # Exactly one validation fold excludes row 0 (value 500.0) from training, so fold means MUST differ!
        self.assertGreater(max(fold_means) - min(fold_means), 1.0)
        self.assertTrue(res["baseline_retained"])
        self.assertEqual(res["selected_model"], "logistic_l2")

    def test_nonlinear_xor_gbdt_win_and_permutation_importance(self) -> None:
        rng = np.random.default_rng(77)
        X = rng.uniform(-2.0, 2.0, size=(240, 5))
        # Pure XOR interaction on x0 * x1 > 0: linear logistic_l2 sits near random (~0.50), trees excel!
        signal = X[:, 0] * X[:, 1]
        y = (signal + rng.normal(0.0, 0.15, size=240) > 0.0).astype(int)

        res = evaluate_tabular_classifiers(
            X,
            y,
            feature_names=["sig_a", "sig_b", "noise_1", "noise_2", "noise_3"],
            cv_splits=5,
            seed=20261123,
            min_margin_over_baseline=0.02,
        )
        self.assertFalse(res["baseline_retained"])
        self.assertIn(res["selected_model"], {"gradient_boosting", "random_forest", "extra_trees"})
        sel_metrics = res["models"][res["selected_model"]]
        log_metrics = res["models"]["logistic_l2"]
        self.assertGreater(sel_metrics["macro_f1"] - log_metrics["macro_f1"], 0.20)
        self.assertGreater(sel_metrics["roc_auc"], 0.90)
        self.assertLess(sel_metrics["brier_score"], log_metrics["brier_score"])

        top_two = {item["feature"] for item in res["feature_importance"][:2]}
        self.assertEqual(top_two, {"sig_a", "sig_b"})

        # Multiclass OVR ROC-AUC & Brier check
        X_mc = rng.normal(0.0, 0.6, size=(150, 4))
        y_mc = np.repeat([0, 1, 2], 50)
        X_mc[:50, 0] += 2.5
        X_mc[50:100, 1] += 2.5
        X_mc[100:, 2] += 2.5
        res_mc = evaluate_tabular_classifiers(X_mc, y_mc, cv_splits=5, seed=20261123)
        self.assertEqual(res_mc["n_classes"], 3)
        self.assertGreater(res_mc["models"]["logistic_l2"]["roc_auc"], 0.95)
        self.assertLess(res_mc["models"]["logistic_l2"]["brier_score"], 0.25)

        # Mixed numeric + string categorical object array with None/NaN missingness (scikit-learn >= 1.6 int unknown_value)
        cat_col = np.array(["corp", "ota", None, "agency"] * 30, dtype=object)
        num_col = rng.normal(0.0, 1.0, size=120).astype(object)
        num_col[3] = np.nan
        X_mixed = np.column_stack([num_col, cat_col])
        y_mixed = np.array([0, 1] * 60)
        res_mixed = evaluate_tabular_classifiers(
            X_mixed,
            y_mixed,
            feature_names=["num_lead", "cat_channel"],
            cv_splits=5,
            seed=20261123,
            n_repeats_importance=1,
        )
        self.assertTrue(res_mixed["leakage_audit"]["verified_no_global_fit"])
        self.assertEqual(res_mixed["feature_names"], ["num_lead", "cat_channel"])

    def test_clustering_stability_recovers_true_k3(self) -> None:
        rng = np.random.default_rng(20261123)
        centers = np.array([[0.0, 0.0, 0.0], [8.0, 8.0, 0.0], [0.0, 8.0, 8.0]])
        blobs = [centers[i] + rng.normal(0.0, 0.55, size=(60, 3)) for i in range(3)]
        X = np.vstack(blobs)

        res = evaluate_clustering_stability(X, k_range=(2, 3, 4, 5, 6), n_bootstrap=20, seed=20261123)
        self.assertEqual(res["recommended_k"], 3)
        km_k3 = res["by_k"][3]["algorithms"]["kmeans"]
        self.assertGreater(km_k3["bootstrap_ari_mean"], 0.92)
        self.assertGreater(km_k3["silhouette"], 0.65)
        self.assertLess(km_k3["davies_bouldin"], 0.60)


class PackagingAndInstallerContractTests(unittest.TestCase):
    def test_pyproject_solvers_optional_dependencies_and_install_ps1_syntax(self) -> None:
        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        opt_deps = pyproject["project"]["optional-dependencies"]
        self.assertIn("solvers", opt_deps)
        joined = " ".join(opt_deps["solvers"]).lower()
        for pkg in ("ortools", "pulp", "cvxpy", "highspy"):
            self.assertIn(pkg, joined)

        ml_path = REPO_ROOT / "src" / "cumcm_lab" / "statistics" / "tabular_ml.py"
        self.assertLess(len(ml_path.read_text(encoding="utf-8").splitlines()), 750)

        ps1_path = REPO_ROOT / "install.ps1"
        ps1_text = ps1_path.read_text(encoding="utf-8")
        self.assertIn("[switch]$FullStack", ps1_text)
        self.assertIn("[solvers,figure-workflow]", ps1_text)
        self.assertIn("latex_bin", ps1_text)
        self.assertIn("perl_bin", ps1_text)

        if Path("C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe").is_file():
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    (
                        "$tokens = $null; $errors = $null; "
                        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{ps1_path}', [ref]$tokens, [ref]$errors); "
                        "if ($errors.Count -gt 0) { Write-Error ($errors | Out-String); exit 1 }"
                    ),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
