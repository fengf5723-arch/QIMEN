"""Transparent solver selection and fallback policy."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping

from .problem import OptimizationProblem
from .solvers.base import SolverCapability
from .solvers.enumeration import estimate_enumeration_size
from .solvers.registry import detect_solver_capabilities, supports_problem


@dataclass
class SolverSelection:
    """A complete, JSON-safe explanation of one solver choice."""

    requested: str
    selected: str
    fallback_used: bool
    reason: str
    requires_mip: bool
    enumeration_size: int | None
    considered: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe selection record."""
        return asdict(self)


class SolverFamily(str, Enum):
    """Mathematical solver families, independent of any configured backend."""

    UNRESOLVED = "UNRESOLVED"
    LINEAR_PROGRAM = "LINEAR_PROGRAM"
    MIXED_INTEGER_LINEAR = "MIXED_INTEGER_LINEAR"
    NONLINEAR_SMOOTH_OPTIMIZATION = "NONLINEAR_SMOOTH_OPTIMIZATION"
    NONLINEAR_LEAST_SQUARES = "NONLINEAR_LEAST_SQUARES"
    ROOT_SYSTEM = "ROOT_SYSTEM"
    ODE_IVP = "ODE_IVP"
    ODE_BVP = "ODE_BVP"
    ASSIGNMENT = "ASSIGNMENT"
    INTERPOLATION = "INTERPOLATION"
    BOUNDED_BLACK_BOX = "BOUNDED_BLACK_BOX"
    CONVEX_PROGRAM = "CONVEX_PROGRAM"


@dataclass(frozen=True)
class ProblemCharacteristics:
    """Small mathematical profile used before choosing a numerical API.

    The fields describe structure rather than words from a problem statement.
    Existing linear ``OptimizationProblem`` selection remains a separate,
    backward-compatible path below.
    """

    decision_variables: int
    objective_structure: str = "none"
    residual_structure: bool = False
    equation_structure: bool = False
    dynamics: bool = False
    constraints: tuple[str, ...] = ()
    discreteness: str = "continuous"
    smoothness: str = "unknown"
    derivative_availability: str = "unknown"
    initial_condition: bool = False
    boundary_condition: bool = False
    objective_count: int = 0
    bounds_available: bool = False
    special_structure: str | None = None
    interpolation_goal: str | None = None


@dataclass(frozen=True)
class SolverFamilyDecision:
    """Explain one problem-characteristics to SciPy-family decision."""

    family: SolverFamily
    scipy_api: str | None
    reasoning: tuple[str, ...]
    claim_limit: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["family"] = self.family.value
        return payload


_FAMILY_APIS: dict[SolverFamily, str] = {
    SolverFamily.LINEAR_PROGRAM: "scipy.optimize.linprog",
    SolverFamily.MIXED_INTEGER_LINEAR: "scipy.optimize.milp",
    SolverFamily.NONLINEAR_SMOOTH_OPTIMIZATION: "scipy.optimize.minimize",
    SolverFamily.NONLINEAR_LEAST_SQUARES: "scipy.optimize.least_squares",
    SolverFamily.ROOT_SYSTEM: "scipy.optimize.root",
    SolverFamily.ODE_IVP: "scipy.integrate.solve_ivp",
    SolverFamily.ODE_BVP: "scipy.integrate.solve_bvp",
    SolverFamily.ASSIGNMENT: "scipy.optimize.linear_sum_assignment",
    SolverFamily.INTERPOLATION: "scipy.interpolate.PchipInterpolator/CubicSpline",
    SolverFamily.BOUNDED_BLACK_BOX: "scipy.optimize.differential_evolution",
    SolverFamily.CONVEX_PROGRAM: "cumcm_lab.optimization.solvers.cvxpy_adapter.solve_convex_problem",
}


def _family_decision(
    family: SolverFamily,
    *reasoning: str,
    claim_limit: str,
) -> SolverFamilyDecision:
    return SolverFamilyDecision(
        family=family,
        scipy_api=_FAMILY_APIS.get(family),
        reasoning=tuple(reasoning),
        claim_limit=claim_limit,
    )


def select_solver_family(characteristics: ProblemCharacteristics) -> SolverFamilyDecision:
    """Choose a numerical family from mathematical characteristics.

    This is intentionally a thin decision tree. It neither parses natural
    language nor wraps SciPy, and it leaves ambiguous profiles unresolved.
    """
    if characteristics.decision_variables < 0:
        raise ValueError("decision_variables cannot be negative")

    if characteristics.dynamics:
        if characteristics.boundary_condition:
            return _family_decision(
                SolverFamily.ODE_BVP,
                "state dynamics are explicit",
                "conditions are specified at more than one boundary",
                claim_limit="numerical boundary-value candidate; residual and boundary checks required",
            )
        if characteristics.initial_condition:
            return _family_decision(
                SolverFamily.ODE_IVP,
                "state dynamics are explicit",
                "an initial state and integration interval are available",
                claim_limit="numerical trajectory; initial state, events, and invariants require replay",
            )
        return _family_decision(
            SolverFamily.UNRESOLVED,
            "dynamics are present but neither initial nor boundary conditions are complete",
            claim_limit="problem definition is incomplete",
        )

    if characteristics.special_structure == "assignment":
        return _family_decision(
            SolverFamily.ASSIGNMENT,
            "the decision is a one-to-one cost-matrix matching",
            claim_limit="optimal for the registered assignment matrix",
        )

    if characteristics.interpolation_goal in {"shape_preserving", "smooth_derivative"}:
        return _family_decision(
            SolverFamily.INTERPOLATION,
            "values must pass through registered knots",
            f"interpolation goal is {characteristics.interpolation_goal}",
            claim_limit="interpolant behavior is conditional on knots and boundary choices",
        )

    if characteristics.residual_structure:
        return _family_decision(
            SolverFamily.NONLINEAR_LEAST_SQUARES,
            "the objective is explicitly a sum of squared residuals",
            "the residual vector is available separately from its scalar norm",
            claim_limit="bounded local parameter estimate; identifiability and residual replay required",
        )

    if characteristics.equation_structure and characteristics.objective_count == 0:
        return _family_decision(
            SolverFamily.ROOT_SYSTEM,
            "the target is F(x)=0 rather than minimization",
            claim_limit="candidate root only until the original equations are back-substituted",
        )

    if characteristics.objective_structure == "linear":
        family = (
            SolverFamily.MIXED_INTEGER_LINEAR
            if characteristics.discreteness in {"integer", "binary", "mixed"}
            else SolverFamily.LINEAR_PROGRAM
        )
        return _family_decision(
            family,
            "the objective and registered constraints are linear",
            f"variable domain is {characteristics.discreteness}",
            claim_limit="optimality is conditional on complete objective and decision-domain coverage",
        )

    if (
        characteristics.objective_structure in {"convex", "quadratic", "socp"}
        and characteristics.discreteness == "continuous"
    ):
        return _family_decision(
            SolverFamily.CONVEX_PROGRAM,
            f"the objective structure is {characteristics.objective_structure}",
            "continuous convex conic/QP structure can be verified via DCP",
            claim_limit="global convex optimum only when DCP compliance and primal feasibility are verified",
        )

    if (
        characteristics.objective_structure == "nonlinear"
        and characteristics.discreteness == "continuous"
        and characteristics.smoothness == "smooth"
    ):
        return _family_decision(
            SolverFamily.NONLINEAR_SMOOTH_OPTIMIZATION,
            "the objective is smooth, nonlinear, and continuous",
            "bounds or nonlinear constraints can be evaluated",
            claim_limit="local candidate unless separate global evidence exists",
        )

    if (
        characteristics.objective_structure == "black_box"
        and characteristics.discreteness == "continuous"
        and characteristics.bounds_available
    ):
        return _family_decision(
            SolverFamily.BOUNDED_BLACK_BOX,
            "the objective is evaluable but derivative structure is unavailable",
            "a finite continuous search box is registered",
            claim_limit="best observed bounded-search candidate, not a global-optimum proof",
        )

    return _family_decision(
        SolverFamily.UNRESOLVED,
        "the supplied characteristics do not identify a safe solver family",
        claim_limit="return to mathematical abstraction",
    )


def _priority(problem: OptimizationProblem, allow_commercial: bool) -> list[str]:
    if problem.has_integer_variables:
        order = [
            "gurobi",
            "cplex",
            "scip",
            "scipy_milp",
            "highspy",
            "ortools",
            "pulp",
            "enumeration",
            "baseline",
        ]
    else:
        order = [
            "scipy_highs",
            "highspy",
            "ortools",
            "pulp",
            "matlab",
            "baseline",
        ]
    if not allow_commercial:
        order = [
            name
            for name in order
            if name not in {"gurobi", "cplex", "matlab", "matlab_intlinprog"}
        ]
    return order


def select_solver(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    capabilities: dict[str, SolverCapability] | None = None,
) -> SolverSelection:
    """Select a runnable adapter while recording every rejection and fallback."""
    config = dict(solver_config or {})
    requested = str(config.get("preferred", "auto"))
    allow_fallback = bool(config.get("allow_fallback", True))
    allow_commercial = bool(config.get("allow_commercial", False))
    limit = int(config.get("enumeration_limit", 200_000))
    records = capabilities or detect_solver_capabilities()
    enumeration_size = estimate_enumeration_size(problem)
    priority = _priority(problem, allow_commercial)
    if requested == "auto":
        candidates = priority
    elif allow_fallback:
        candidates = [requested] + [name for name in priority if name != requested]
    else:
        candidates = [requested]
    considered: list[dict[str, Any]] = []
    selected = requested
    selected_reason = "No runnable solver matched the requested model."
    for name in candidates:
        capability = records.get(name)
        if capability is None:
            considered.append(
                {"name": name, "accepted": False, "reason": "unknown solver name"}
            )
            continue
        reason = ""
        if capability.commercial and not allow_commercial:
            reason = "commercial solver use is not allowed by configuration"
        elif not capability.available:
            reason = capability.reason or "solver is unavailable"
        elif not capability.adapter_implemented:
            reason = "detected but no tested adapter is enabled"
        elif not supports_problem(capability, requires_mip=problem.has_integer_variables):
            reason = "solver capability does not cover this variable domain"
        elif name == "enumeration" and (
            enumeration_size is None or enumeration_size > limit
        ):
            reason = (
                "enumeration requires a finite all-integer domain"
                if enumeration_size is None
                else f"enumeration size {enumeration_size} exceeds limit {limit}"
            )
        if reason:
            considered.append({"name": name, "accepted": False, "reason": reason})
            continue
        selected = name
        selected_reason = (
            "selected requested solver"
            if requested == name
            else "selected first runnable solver in transparent fallback order"
        )
        considered.append({"name": name, "accepted": True, "reason": selected_reason})
        break
    fallback = requested != "auto" and selected != requested
    if requested == "auto":
        fallback = any(not item["accepted"] for item in considered[:-1])
    return SolverSelection(
        requested=requested,
        selected=selected,
        fallback_used=fallback,
        reason=selected_reason,
        requires_mip=problem.has_integer_variables,
        enumeration_size=enumeration_size,
        considered=considered,
    )


choose_solver = select_solver
