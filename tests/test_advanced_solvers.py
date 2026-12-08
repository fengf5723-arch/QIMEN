from __future__ import annotations

import builtins
import importlib.util
import math
import unittest
from unittest.mock import patch

import numpy as np

from src.cumcm_lab.optimization.constraints import LinearConstraint
from src.cumcm_lab.optimization.expressions import LinearExpression
from src.cumcm_lab.optimization.objectives import LinearObjective
from src.cumcm_lab.optimization.problem import OptimizationProblem
from src.cumcm_lab.optimization.scipy_families import (
    calibrate_nonlinear_parameters,
    solve_nonlinear_multistart,
    solve_ode_verified,
)
from src.cumcm_lab.optimization.selection import (
    ProblemCharacteristics,
    SolverFamily,
    select_solver,
    select_solver_family,
)
from src.cumcm_lab.optimization.solvers import (
    OrToolsAdapter,
    PulpAdapter,
    detect_solver_capabilities,
    solve,
    solve_convex_problem,
    solve_cpsat_model,
    solve_qp,
    solve_socp,
    solve_with_ortools,
    solve_with_pulp,
)
from src.cumcm_lab.optimization.structures.knapsack import build_knapsack_problem
from src.cumcm_lab.optimization.types import (
    ConstraintSense,
    ObjectiveSense,
    OptimizationStatus,
    VariableType,
)
from src.cumcm_lab.optimization.validation import validate_solution
from src.cumcm_lab.optimization.variables import DecisionVariable


ORTOOLS_AVAILABLE = importlib.util.find_spec("ortools") is not None
PULP_AVAILABLE = importlib.util.find_spec("pulp") is not None
CVXPY_AVAILABLE = importlib.util.find_spec("cvxpy") is not None
SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None


def _known_lp() -> OptimizationProblem:
    return OptimizationProblem(
        name="known_lp",
        question_id="Q1",
        task_type="linear_programming",
        variables=[
            DecisionVariable("x", lower_bound=0.0, unit="unit"),
            DecisionVariable("y", lower_bound=0.0, unit="unit"),
        ],
        objectives=[
            LinearObjective(
                "cost",
                LinearExpression({"x": 1.0, "y": 1.0}, constant=5.0),
                ObjectiveSense.MINIMIZE,
                unit="currency",
            )
        ],
        constraints=[
            LinearConstraint(
                "demand_a",
                LinearExpression({"x": 1.0, "y": 2.0}),
                ConstraintSense.GREATER_EQUAL,
                4.0,
            ),
            LinearConstraint(
                "demand_b",
                LinearExpression({"x": 4.0, "y": 2.0}),
                ConstraintSense.GREATER_EQUAL,
                12.0,
            ),
        ],
    )


def _known_max_mip() -> OptimizationProblem:
    return OptimizationProblem(
        name="known_max_mip",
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
            LinearConstraint(
                "budget",
                LinearExpression({"x": 2.0, "y": 1.0}),
                ConstraintSense.LESS_EQUAL,
                7.5,
            ),
            LinearConstraint(
                "cap_y",
                LinearExpression({"y": 1.0}),
                ConstraintSense.LESS_EQUAL,
                3.0,
            ),
        ],
    )


def _infeasible_lp() -> OptimizationProblem:
    return OptimizationProblem(
        name="infeasible_lp",
        question_id="Q1",
        task_type="linear_programming",
        variables=[DecisionVariable("x", lower_bound=None, upper_bound=None)],
        objectives=[
            LinearObjective("cost", LinearExpression({"x": 1.0}), ObjectiveSense.MINIMIZE)
        ],
        constraints=[
            LinearConstraint("c_low", LinearExpression({"x": 1.0}), ConstraintSense.GREATER_EQUAL, 2.0),
            LinearConstraint("c_high", LinearExpression({"x": 1.0}), ConstraintSense.LESS_EQUAL, 1.0),
        ],
    )


def _unbounded_lp() -> OptimizationProblem:
    return OptimizationProblem(
        name="unbounded_lp",
        question_id="Q1",
        task_type="linear_programming",
        variables=[DecisionVariable("x", lower_bound=0.0, upper_bound=None)],
        objectives=[
            LinearObjective("profit", LinearExpression({"x": 1.0}), ObjectiveSense.MAXIMIZE)
        ],
        constraints=[],
    )


def _block_import(blocked_prefix: str):
    real_import = builtins.__import__

    def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == blocked_prefix or name.startswith(blocked_prefix + "."):
            raise ImportError(f"Simulated missing optional package: {blocked_prefix}")
        return real_import(name, globals, locals, fromlist, level)

    return _guarded_import


class AdvancedSolverAdapterTests(unittest.TestCase):
    def test_registry_and_default_routing_keep_scipy_default(self) -> None:
        caps = detect_solver_capabilities()
        for name in ("ortools", "pulp", "cvxpy"):
            self.assertIn(name, caps)
            self.assertTrue(caps[name].adapter_implemented)
        self.assertEqual(caps["ortools"].installed, ORTOOLS_AVAILABLE)
        self.assertEqual(caps["pulp"].installed, PULP_AVAILABLE)
        self.assertEqual(caps["cvxpy"].installed, CVXPY_AVAILABLE)

        if SCIPY_AVAILABLE:
            lp_decision = select_solver(_known_lp(), {"preferred": "auto"}, caps)
            self.assertEqual(lp_decision.selected, "scipy_highs")
            mip_decision = select_solver(_known_max_mip(), {"preferred": "auto"}, caps)
            self.assertEqual(mip_decision.selected, "scipy_milp")

        convex_family = select_solver_family(
            ProblemCharacteristics(3, objective_structure="quadratic", discreteness="continuous")
        )
        self.assertIs(convex_family.family, SolverFamily.CONVEX_PROGRAM)

    def test_simulated_import_error_fallbacks_are_graceful(self) -> None:
        lp = _known_lp()
        with patch("builtins.__import__", side_effect=_block_import("ortools")):
            res_ortools = OrToolsAdapter().solve(lp, {})
            res_cpsat = solve_cpsat_model(build_model=lambda cp: (cp.CpModel(), {}))
        self.assertIs(res_ortools.status, OptimizationStatus.SOLVER_UNAVAILABLE)
        self.assertFalse(res_ortools.has_feasible_solution)
        self.assertIs(res_cpsat.status, OptimizationStatus.SOLVER_UNAVAILABLE)

        with patch("builtins.__import__", side_effect=_block_import("pulp")):
            res_pulp = PulpAdapter().solve(lp, {})
        self.assertIs(res_pulp.status, OptimizationStatus.SOLVER_UNAVAILABLE)
        self.assertFalse(res_pulp.has_feasible_solution)

        with patch("builtins.__import__", side_effect=_block_import("cvxpy")):
            res_cvx = solve_convex_problem(build_problem=lambda cp: cp.Problem(cp.Minimize(0)))
            res_qp = solve_qp([[2.0]], [0.0])
            res_socp = solve_socp([1.0])
        for res in (res_cvx, res_qp, res_socp):
            self.assertIs(res.status, OptimizationStatus.SOLVER_UNAVAILABLE)
            self.assertFalse(res.has_feasible_solution)

    def test_missing_optional_solver_routes_cleanly_in_minimal_or_full_env(self) -> None:
        lp = _known_lp()
        res_fallback, meta_fallback = solve(
            lp,
            {"preferred": "ortools", "allow_fallback": True},
        )
        if ORTOOLS_AVAILABLE:
            self.assertEqual(meta_fallback["selected"], "ortools")
            self.assertIs(res_fallback.status, OptimizationStatus.OPTIMAL)
        else:
            self.assertTrue(meta_fallback["fallback_used"])
            self.assertEqual(meta_fallback["selected"], "scipy_highs")
            self.assertIs(res_fallback.status, OptimizationStatus.OPTIMAL)

            res_no_fb, _ = solve(lp, {"preferred": "ortools", "allow_fallback": False})
            self.assertIs(res_no_fb.status, OptimizationStatus.SOLVER_UNAVAILABLE)
            self.assertIs(
                solve_cpsat_model(build_model=lambda cp: (cp.CpModel(), {})).status,
                OptimizationStatus.SOLVER_UNAVAILABLE,
            )

        if not PULP_AVAILABLE:
            self.assertIs(
                solve_with_pulp(lp).status,
                OptimizationStatus.SOLVER_UNAVAILABLE,
            )
        if not CVXPY_AVAILABLE:
            self.assertIs(
                solve_qp([[2.0]], [0.0]).status,
                OptimizationStatus.SOLVER_UNAVAILABLE,
            )

    @unittest.skipUnless(ORTOOLS_AVAILABLE, "OR-Tools is required for live OR-Tools tests")
    def test_ortools_lp_milp_infeasible_unbounded_and_routing(self) -> None:
        lp = _known_lp()
        lp_res = solve_with_ortools(lp)
        self.assertIs(lp_res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(lp_res.proven_optimal)
        self.assertTrue(lp_res.has_feasible_solution)
        self.assertAlmostEqual(lp_res.values["x"], 8.0 / 3.0, places=6)
        self.assertAlmostEqual(lp_res.values["y"], 2.0 / 3.0, places=6)
        self.assertAlmostEqual(lp_res.objective_value or 0.0, 25.0 / 3.0, places=6)
        self.assertAlmostEqual(lp_res.dual_values["demand_a"], 1.0 / 3.0, places=5)
        self.assertAlmostEqual(lp_res.dual_values["demand_b"], 1.0 / 6.0, places=5)
        self.assertTrue(validate_solution(lp, lp_res.values, reported_objective=lp_res.objective_value).feasible)

        knapsack = build_knapsack_problem(values=[6.0, 10.0, 12.0], weights=[1.0, 2.0, 3.0], capacity=5.0)
        for backend in ("SCIP", "CBC"):
            with self.subTest(backend=backend):
                mip_res, meta = solve(knapsack, {"preferred": "ortools", "backend": backend})
                self.assertEqual(meta["selected"], "ortools")
                self.assertIs(mip_res.status, OptimizationStatus.OPTIMAL)
                self.assertTrue(mip_res.proven_optimal)
                self.assertAlmostEqual(mip_res.objective_value or 0.0, 22.0, places=6)
                self.assertAlmostEqual(mip_res.best_bound or 0.0, 22.0, places=6)
                self.assertEqual(mip_res.relative_gap, 0.0)
                self.assertTrue(validate_solution(knapsack, mip_res.values).feasible)

        max_mip = _known_max_mip()
        max_res = solve_with_ortools(max_mip)
        # x=2, y=3 -> 2*2 + 3 = 7 <= 7.5, obj = 3*2 + 2*3 + 10 = 22
        # x=3, y=1.5 -> 2*3 + 1.5 = 7.5, obj = 3*3 + 2*1.5 + 10 = 22 (tied optimum)
        self.assertIs(max_res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(max_res.proven_optimal)
        self.assertAlmostEqual(max_res.objective_value or 0.0, 22.0, places=6)
        self.assertAlmostEqual(max_res.best_bound or 0.0, 22.0, places=6)
        self.assertTrue(validate_solution(max_mip, max_res.values, reported_objective=max_res.objective_value).feasible)

        inf_res = solve_with_ortools(_infeasible_lp())
        self.assertIs(inf_res.status, OptimizationStatus.INFEASIBLE)
        self.assertEqual(inf_res.values, {})
        self.assertIsNone(inf_res.objective_value)

        unb_res = solve_with_ortools(_unbounded_lp())
        self.assertIs(unb_res.status, OptimizationStatus.UNBOUNDED)
        self.assertEqual(unb_res.values, {})
        self.assertIsNone(unb_res.objective_value)

    @unittest.skipUnless(ORTOOLS_AVAILABLE, "OR-Tools is required for live CP-SAT tests")
    def test_ortools_cpsat_scheduling_infeasible_and_validator(self) -> None:
        # 3 workers assigned to 3 distinct shifts minimizing total cost
        cost = [[9, 2, 7], [6, 4, 3], [5, 8, 1]]

        def _build_assignment(cp_model):
            model = cp_model.CpModel()
            x = {}
            for w in range(3):
                for s in range(3):
                    x[f"x_{w}_{s}"] = model.NewBoolVar(f"x_{w}_{s}")
            for w in range(3):
                model.Add(sum(x[f"x_{w}_{s}"] for s in range(3)) == 1)
            for s in range(3):
                model.Add(sum(x[f"x_{w}_{s}"] for w in range(3)) == 1)
            model.Minimize(
                sum(cost[w][s] * x[f"x_{w}_{s}"] for w in range(3) for s in range(3))
            )
            return model, x

        def _check_assignment(vals):
            for w in range(3):
                if sum(vals[f"x_{w}_{s}"] for s in range(3)) != 1:
                    return False
            for s in range(3):
                if sum(vals[f"x_{w}_{s}"] for w in range(3)) != 1:
                    return False
            return True

        res = solve_cpsat_model(
            build_model=_build_assignment,
            time_limit_seconds=5.0,
            random_seed=42,
            validator=_check_assignment,
        )
        # Optimal: w0->s1 (2), w1->s0 (6), w2->s2 (1) => total 9
        # Or w0->s1 (2), w1->s2 (3), w2->s0 (5) => total 10 -> so 9 is unique optimum!
        self.assertIs(res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(res.proven_optimal)
        self.assertTrue(res.has_feasible_solution)
        self.assertEqual(res.objective_value, 9.0)
        self.assertEqual(res.best_bound, 9.0)
        self.assertEqual(res.relative_gap, 0.0)

        # Rejecting validator must block feasibility/optimality
        rejected = solve_cpsat_model(
            build_model=_build_assignment,
            validator=lambda _vals: False,
        )
        self.assertIs(rejected.status, OptimizationStatus.FAILED)
        self.assertFalse(rejected.has_feasible_solution)
        self.assertFalse(rejected.proven_optimal)

        # Infeasible CP-SAT
        def _build_infeasible(cp_model):
            m = cp_model.CpModel()
            a = m.NewBoolVar("a")
            m.Add(a == 1)
            m.Add(a == 0)
            return m, {"a": a}

        inf = solve_cpsat_model(build_model=_build_infeasible)
        self.assertIs(inf.status, OptimizationStatus.INFEASIBLE)
        self.assertFalse(inf.has_feasible_solution)

        # Pure feasibility (no objective) -> honest FEASIBLE, not proven_optimal
        def _build_csp(cp_model):
            m = cp_model.CpModel()
            a = m.NewIntVar(0, 3, "a")
            b = m.NewIntVar(0, 3, "b")
            m.Add(a + b == 4)
            m.Add(a != b)
            return m, {"a": a, "b": b}

        csp = solve_cpsat_model(build_model=_build_csp)
        self.assertIs(csp.status, OptimizationStatus.FEASIBLE)
        self.assertTrue(csp.has_feasible_solution)
        self.assertFalse(csp.proven_optimal)
        self.assertIsNone(csp.objective_value)

    @unittest.skipUnless(PULP_AVAILABLE, "PuLP is required for live PuLP tests")
    def test_pulp_lp_milp_gap_honesty_and_status(self) -> None:
        lp = _known_lp()
        lp_res, meta = solve(lp, {"preferred": "pulp"})
        self.assertEqual(meta["selected"], "pulp")
        self.assertIs(lp_res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(lp_res.proven_optimal)
        self.assertAlmostEqual(lp_res.values["x"], 8.0 / 3.0, places=5)
        self.assertAlmostEqual(lp_res.values["y"], 2.0 / 3.0, places=5)
        self.assertAlmostEqual(lp_res.objective_value or 0.0, 25.0 / 3.0, places=5)
        self.assertTrue(validate_solution(lp, lp_res.values, reported_objective=lp_res.objective_value).feasible)

        import pulp

        knapsack = build_knapsack_problem(values=[6.0, 10.0, 12.0], weights=[1.0, 2.0, 3.0], capacity=5.0)
        avail_pulp = set(pulp.listSolvers(onlyAvailable=True))
        mip_backend = "PULP_CBC_CMD" if "PULP_CBC_CMD" in avail_pulp else "HiGHS"
        exact_mip = solve_with_pulp(knapsack, {"backend": mip_backend, "mip_gap": 0.0})
        self.assertIs(exact_mip.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(exact_mip.proven_optimal)
        self.assertAlmostEqual(exact_mip.objective_value or 0.0, 22.0, places=5)
        self.assertTrue(validate_solution(knapsack, exact_mip.values).feasible)

        # Positive mip_gap must NOT falsely claim proven_optimal without dual bound certificate
        gapped = solve_with_pulp(knapsack, {"mip_gap": 0.1})
        self.assertIs(gapped.status, OptimizationStatus.FEASIBLE)
        self.assertTrue(gapped.has_feasible_solution)
        self.assertFalse(gapped.proven_optimal)
        self.assertTrue(any("mip_gap" in w for w in gapped.warnings))

        self.assertIs(solve_with_pulp(_infeasible_lp()).status, OptimizationStatus.INFEASIBLE)
        self.assertIs(solve_with_pulp(_unbounded_lp()).status, OptimizationStatus.UNBOUNDED)

    @unittest.skipUnless(CVXPY_AVAILABLE, "CVXPY is required for live convex solver tests")
    def test_cvxpy_qp_socp_dcp_and_infeasible(self) -> None:
        # Min 0.5*(2*x0^2 + 2*x1^2) - 2*x0 - 4*x1 = (x0-1)^2 + (x1-2)^2 - 5
        # Subject to x0 + x1 <= 2, x0 >= 0, x1 >= 0 -> optimum at (0.5, 1.5), obj = -4.5
        qp_res = solve_qp(
            P=[[2.0, 0.0], [0.0, 2.0]],
            q=[-2.0, -4.0],
            G=[[1.0, 1.0]],
            h=[2.0],
            lb=[0.0, 0.0],
            variable_names=["u", "v"],
        )
        self.assertIs(qp_res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(qp_res.proven_optimal)
        self.assertTrue(qp_res.has_feasible_solution)
        self.assertAlmostEqual(qp_res.values["u"], 0.5, places=4)
        self.assertAlmostEqual(qp_res.values["v"], 1.5, places=4)
        self.assertAlmostEqual(qp_res.objective_value or 0.0, -4.5, places=4)
        self.assertLessEqual(qp_res.metadata["max_constraint_violation"], 1e-6)
        self.assertTrue(bool(qp_res.dual_values))

        # Indefinite QP must be rejected cleanly
        indef = solve_qp(P=[[1.0, 0.0], [0.0, -2.0]], q=[0.0, 0.0])
        self.assertIs(indef.status, OptimizationStatus.FAILED)
        self.assertFalse(indef.has_feasible_solution)

        # SOCP: minimize x0 + x1 subject to ||[x0 - 3, x1 - 4]||_2 <= 1
        # Exact solution: center (3, 4) shifted along (-1, -1)/sqrt(2) by radius 1
        socp_res = solve_socp(
            c=[1.0, 1.0],
            soc_constraints=[(np.eye(2), np.array([-3.0, -4.0]), np.zeros(2), 1.0)],
            variable_names=["x", "y"],
        )
        self.assertIs(socp_res.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(socp_res.proven_optimal)
        self.assertAlmostEqual(socp_res.values["x"], 3.0 - 1.0 / math.sqrt(2.0), places=4)
        self.assertAlmostEqual(socp_res.values["y"], 4.0 - 1.0 / math.sqrt(2.0), places=4)
        self.assertAlmostEqual(socp_res.objective_value or 0.0, 7.0 - math.sqrt(2.0), places=4)
        self.assertLessEqual(socp_res.metadata["max_constraint_violation"], 1e-6)

        # Infeasible convex problem
        def _build_infeasible(cp):
            z = cp.Variable(name="z")
            return cp.Problem(cp.Minimize(z), [z >= 2.0, z <= 1.0]), {"z": z}

        inf_cvx = solve_convex_problem(build_problem=_build_infeasible)
        self.assertIs(inf_cvx.status, OptimizationStatus.INFEASIBLE)
        self.assertEqual(inf_cvx.values, {})

        # Non-DCP problem rejected honestly
        def _build_nondcp(cp):
            z = cp.Variable(name="z")
            return cp.Problem(cp.Maximize(cp.square(z)), [z >= 0, z <= 2]), {"z": z}

        non_dcp = solve_convex_problem(build_problem=_build_nondcp)
        self.assertIs(non_dcp.status, OptimizationStatus.FAILED)
        self.assertFalse(non_dcp.metadata["dcp_verified"])

        # Independent residual checker rejection prevents claiming optimal/feasible
        def _build_simple(cp):
            z = cp.Variable(name="z")
            return cp.Problem(cp.Minimize(cp.square(z - 1.0)), [z >= 0]), {"z": z}

        rejected_cvx = solve_convex_problem(
            build_problem=_build_simple,
            residual_checker=lambda _vals: {
                "feasible": False,
                "max_constraint_violation": 0.5,
            },
        )
        self.assertFalse(rejected_cvx.has_feasible_solution)
        self.assertFalse(rejected_cvx.proven_optimal)
        self.assertIs(rejected_cvx.status, OptimizationStatus.NUMERICAL_ISSUE)


@unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for scientific family tests")
class SciPyUpgradedFamiliesTests(unittest.TestCase):
    def test_nonlinear_multistart_active_constraints_determinism_and_honesty(self) -> None:
        # Min (x - 3)^2 + (y - 3)^2 subject to x + y <= 4, x >= 0, y <= 1.5
        # Unconstrained is (3, 3); binding constraints are y <= 1.5 and x + y <= 4 => (2.5, 1.5), obj = 2.5
        obj = lambda z: float((z[0] - 3.0) ** 2 + (z[1] - 3.0) ** 2)
        constraints = [{"name": "budget_sum", "type": "ineq", "fun": lambda z: 4.0 - (z[0] + z[1])}]
        bounds = [(0.0, 5.0), (0.0, 1.5)]

        res1 = solve_nonlinear_multistart(
            obj,
            bounds=bounds,
            n_starts=6,
            seed=12345,
            constraints=constraints,
            variable_names=["x", "y"],
        )
        res2 = solve_nonlinear_multistart(
            obj,
            bounds=bounds,
            n_starts=6,
            seed=12345,
            constraints=constraints,
            variable_names=["x", "y"],
        )
        self.assertTrue(res1["success"])
        self.assertTrue(res1["independently_feasible"])
        self.assertFalse(res1["global_optimum_claimed"])
        self.assertFalse(res1["proven_global_optimal"])
        self.assertEqual(res1["x"], res2["x"])
        self.assertAlmostEqual(res1["values"]["x"], 2.5, places=5)
        self.assertAlmostEqual(res1["values"]["y"], 1.5, places=5)
        self.assertAlmostEqual(res1["objective_value"], 2.5, places=5)
        self.assertIn("budget_sum", res1["active_constraint_names"])
        self.assertIn("bound:y:upper", res1["active_constraint_names"])
        self.assertTrue(res1["convergence_diagnostics"]["consistent_across_starts"])
        self.assertGreaterEqual(res1["convergence_diagnostics"]["best_objective_cluster_size"], 2)

        # Multimodal test: sin(3x) + 0.1*(x - 1)^2 on [-4, 4]
        multimodal = solve_nonlinear_multistart(
            lambda z: float(math.sin(3.0 * z[0]) + 0.1 * (z[0] - 1.0) ** 2),
            bounds=[(-4.0, 4.0)],
            n_starts=10,
            seed=99,
            method="L-BFGS-B",
        )
        self.assertTrue(multimodal["success"])
        self.assertFalse(multimodal["global_optimum_claimed"])
        self.assertGreaterEqual(multimodal["convergence_diagnostics"]["distinct_local_minima_count"], 2)

        # trust-constr with NonlinearConstraint
        from scipy.optimize import NonlinearConstraint

        tc = solve_nonlinear_multistart(
            lambda z: float((z[0] - 2.0) ** 2 + (z[1] - 2.0) ** 2),
            bounds=[(0.0, 3.0), (0.0, 3.0)],
            n_starts=3,
            seed=21,
            constraints=NonlinearConstraint(lambda z: z[0] ** 2 + z[1] ** 2, 0.0, 1.0),
            method="trust-constr",
            variable_names=["x", "y"],
        )
        self.assertTrue(tc["success"])
        self.assertTrue(tc["independently_feasible"])
        self.assertFalse(tc["global_optimum_claimed"])
        self.assertAlmostEqual(tc["values"]["x"], 1.0 / math.sqrt(2.0), places=3)
        self.assertAlmostEqual(tc["values"]["y"], 1.0 / math.sqrt(2.0), places=3)

    def test_nonlinear_multistart_rejects_infeasible_and_fake_solver_success(self) -> None:
        # Mutually exclusive constraints: x >= 3 and x <= 1
        infeasible = solve_nonlinear_multistart(
            lambda z: float(z[0] ** 2),
            bounds=[(0.0, 5.0)],
            n_starts=4,
            seed=7,
            constraints=[
                {"name": "min_3", "type": "ineq", "fun": lambda z: z[0] - 3.0},
                {"name": "max_1", "type": "ineq", "fun": lambda z: 1.0 - z[0]},
            ],
        )
        self.assertFalse(infeasible["success"])
        self.assertEqual(infeasible["status"], "infeasible")
        self.assertFalse(infeasible["independently_feasible"])
        self.assertIsNone(infeasible["x"])
        self.assertEqual(infeasible["values"], {})
        self.assertFalse(infeasible["global_optimum_claimed"])

        # Even if scipy.optimize.minimize claims success=True at an infeasible point, reject it!
        from scipy.optimize import OptimizeResult

        fake_result = OptimizeResult(
            x=np.array([0.0]),
            fun=0.0,
            success=True,
            message="fake convergence",
            nit=1,
            nfev=1,
        )
        with patch("scipy.optimize.minimize", return_value=fake_result):
            caught = solve_nonlinear_multistart(
                lambda z: float(z[0] ** 2),
                bounds=[(0.0, 5.0)],
                x0_list=[[0.5]],
                constraints=[{"name": "ge_2", "type": "ineq", "fun": lambda z: z[0] - 2.0}],
            )
        self.assertFalse(caught["success"])
        self.assertFalse(caught["independently_feasible"])
        self.assertEqual(caught["convergence_diagnostics"]["n_rejected_despite_solver_success"], 1)
        self.assertTrue(any("rejected" in w for w in caught["warnings"]))

    def test_ode_verified_exponential_harmonic_events_stiffness_and_invariant_catch(self) -> None:
        # 1) Analytical exponential decay
        exp_res = solve_ode_verified(
            lambda _t, y: [-0.5 * y[0]],
            (0.0, 4.0),
            [2.0],
            t_eval=np.linspace(0.0, 4.0, 41),
        )
        self.assertTrue(exp_res["verified"])
        self.assertTrue(exp_res["tolerance_refinement"]["passed"])
        self.assertAlmostEqual(float(exp_res["y"][0, -1]), 2.0 * math.exp(-2.0), places=6)

        # 2) Harmonic oscillator with exact energy invariant & zero-crossing event at pi/2
        def zero_crossing(_t, y):
            return y[0]

        zero_crossing.terminal = False
        zero_crossing.direction = -1.0

        harm = solve_ode_verified(
            lambda _t, y: [y[1], -y[0]],
            (0.0, 2.0 * math.pi),
            [1.0, 0.0],
            events=zero_crossing,
            invariant={"energy": lambda _t, y: 0.5 * (y[0] ** 2 + y[1] ** 2)},
            invariant_tolerance=1e-5,
            rtol=1e-8,
            atol=1e-10,
        )
        self.assertTrue(harm["verified"])
        self.assertTrue(harm["invariant_check"]["passed"])
        self.assertTrue(harm["event_check"]["passed"])
        self.assertEqual(harm["event_check"]["events"][0]["count"], 1)
        self.assertAlmostEqual(harm["event_check"]["events"][0]["times"][0], 0.5 * math.pi, places=6)

        # 3) Invariant violation catch: damped oscillator does NOT conserve mechanical energy
        damped = solve_ode_verified(
            lambda _t, y: [y[1], -0.4 * y[1] - y[0]],
            (0.0, 5.0),
            [1.0, 0.0],
            invariant={"energy": lambda _t, y: 0.5 * (y[0] ** 2 + y[1] ** 2)},
            invariant_tolerance=1e-3,
        )
        self.assertFalse(damped["invariant_check"]["passed"])
        self.assertFalse(damped["verified"])
        self.assertGreater(damped["invariant_check"]["invariants"]["energy"]["max_abs_drift"], 0.1)
        self.assertTrue(any("invariant" in w.lower() for w in damped["warnings"]))

        # 4) Stiff ODE comparison (RK45 vs Radau)
        stiff = solve_ode_verified(
            lambda t, y: [-500.0 * (y[0] - math.cos(t)) - math.sin(t)],
            (0.0, 2.0),
            [0.0],
            check_stiffness=True,
            rtol=1e-6,
            atol=1e-9,
        )
        self.assertTrue(stiff["stiffness_check"]["checked"])
        self.assertTrue(stiff["stiffness_check"]["stiffness_suspected"])
        self.assertGreater(stiff["stiffness_check"]["nfev_ratio"], 5.0)
        self.assertAlmostEqual(float(stiff["y"][0, -1]), math.cos(2.0), places=4)

    def test_calibrate_nonlinear_parameters_ci_and_identifiability(self) -> None:
        rng = np.random.default_rng(2026)
        t = np.linspace(0.0, 5.0, 60)
        true_a, true_b = 3.2, 0.65
        y_obs = true_a * np.exp(-true_b * t) + rng.normal(0.0, 0.02, size=t.size)

        fit = calibrate_nonlinear_parameters(
            lambda p: p[0] * np.exp(-p[1] * t) - y_obs,
            [1.0, 0.2],
            bounds=([0.0, 0.0], [10.0, 5.0]),
            parameter_names=["amplitude", "decay_rate"],
        )
        self.assertTrue(fit["success"])
        self.assertTrue(fit["identifiable"])
        self.assertEqual(fit["jacobian_rank"], 2)
        self.assertIsNotNone(fit["covariance"])
        self.assertIsNotNone(fit["standard_errors"]["amplitude"])
        self.assertGreater(fit["standard_errors"]["amplitude"], 0.0)
        lo_a, hi_a = fit["confidence_intervals"]["amplitude"]
        lo_b, hi_b = fit["confidence_intervals"]["decay_rate"]
        self.assertLess(lo_a, true_a)
        self.assertGreater(hi_a, true_a)
        self.assertLess(lo_b, true_b)
        self.assertGreater(hi_b, true_b)
        self.assertLess(fit["residual_diagnostics"]["rmse"], 0.05)
        self.assertIsNotNone(fit["residual_diagnostics"]["durbin_watson"])

        # Unidentifiable (rank-deficient) model: y = (p0 + p1) * t
        t_small = np.linspace(1.0, 5.0, 20)
        y_collinear = 4.0 * t_small + 0.01 * np.sin(t_small)
        unid = calibrate_nonlinear_parameters(
            lambda p: (p[0] + p[1]) * t_small - y_collinear,
            [1.0, 1.0],
            parameter_names=["p0", "p1"],
        )
        self.assertFalse(unid["identifiable"])
        self.assertEqual(unid["jacobian_rank"], 1)
        self.assertIsNone(unid["covariance"])
        self.assertIsNone(unid["standard_errors"]["p0"])
        self.assertEqual(unid["confidence_intervals"]["p0"], (None, None))
        self.assertTrue(any("rank-deficient" in w for w in unid["warnings"]))

        # Ill-conditioned (but full-rank) model with analytic Jacobian
        ill = calibrate_nonlinear_parameters(
            lambda p: p[0] * t_small + p[1] * (t_small + 1e-7 * t_small ** 2) - y_collinear,
            [1.0, 1.0],
            jac=lambda _p: np.column_stack([t_small, t_small + 1e-7 * t_small ** 2]),
            parameter_names=["q0", "q1"],
        )
        self.assertFalse(ill["identifiable"])
        self.assertEqual(ill["jacobian_rank"], 2)
        self.assertGreater(ill["condition_number"] or 0.0, 1e6)
        self.assertTrue(any("ill-conditioned" in w for w in ill["warnings"]))

        # Insufficient degrees of freedom (n_obs == n_params) must not fabricate CI
        zero_dof = calibrate_nonlinear_parameters(
            lambda p: np.array([p[0] + p[1] - 3.0, p[0] - p[1] - 1.0]),
            [0.0, 0.0],
            parameter_names=["a", "b"],
        )
        self.assertEqual(zero_dof["degrees_of_freedom"], 0)
        self.assertIsNone(zero_dof["covariance"])
        self.assertEqual(zero_dof["confidence_intervals"]["a"], (None, None))
        self.assertTrue(any("degrees of freedom" in w.lower() for w in zero_dof["warnings"]))


if __name__ == "__main__":
    unittest.main()
