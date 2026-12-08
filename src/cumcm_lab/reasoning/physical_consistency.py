"""Small executable checks for mechanistic Modeling Reasoning.

These checks do not select a model or grant publication authority. They make
physical, structural and semantic falsifiers reusable so agreement between two
implementations cannot be mistaken for evidence that their shared physics is
correct.
"""
from __future__ import annotations

import ast
import math
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Literal, Mapping, Sequence

import numpy as np


CheckStatus = Literal["PASS", "FAIL", "DIAGNOSTIC"]
CheckClass = Literal[
    "NUMERICAL_CONSISTENCY",
    "PHYSICAL_CONSISTENCY",
    "STRUCTURAL_CONSISTENCY",
    "SEMANTIC_CONSISTENCY",
]


@dataclass(frozen=True)
class PhysicalCheck:
    status: CheckStatus
    metric: float
    threshold: float
    reason: str
    classification: CheckClass

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def select_applicable_invariants(
    *,
    has_equations: bool,
    has_time_evolution: bool = False,
    has_limit_parameters: bool = False,
    claims_conservative_force: bool = False,
    has_conservation_balance: bool = False,
) -> tuple[str, ...]:
    """Select a minimal invariant set from explicit model features."""
    selected: list[str] = []
    if has_equations:
        selected.append("DIMENSION_BALANCE")
    if has_limit_parameters:
        selected.append("LIMITING_CASE")
    if claims_conservative_force:
        selected.extend(("POTENTIAL_FORCE_CONSISTENCY", "CROSS_PARTIAL_CONSISTENCY"))
    if has_conservation_balance:
        selected.extend(("CONSERVATION_CLOSURE", "ORACLE_TERM_COVERAGE"))
    if has_time_evolution:
        selected.append("INDEPENDENT_INTEGRATOR_OR_ANALYTIC_ORACLE")
    return tuple(selected)


def check_dimension_balance(
    lhs_dimensions: Mapping[str, float],
    rhs_dimensions: Mapping[str, float],
    *,
    tolerance: float = 1e-12,
) -> PhysicalCheck:
    """Compare base-dimension exponent vectors on both sides of an equation."""
    keys = set(lhs_dimensions) | set(rhs_dimensions)
    if not keys:
        raise ValueError("dimension vectors cannot both be empty")
    mismatch = max(
        abs(float(lhs_dimensions.get(key, 0.0)) - float(rhs_dimensions.get(key, 0.0)))
        for key in keys
    )
    return PhysicalCheck(
        "PASS" if mismatch <= tolerance else "FAIL",
        float(mismatch),
        float(tolerance),
        "base-dimension exponents must match on both sides of every equation",
        "PHYSICAL_CONSISTENCY",
    )


def check_limiting_case(
    actual: np.ndarray | Sequence[float] | float,
    expected: np.ndarray | Sequence[float] | float,
    *,
    relative_tolerance: float = 1e-8,
    absolute_scale: float = 1.0,
) -> PhysicalCheck:
    """Check that a declared parameter limit degenerates to a known structure."""
    actual_value = np.asarray(actual, dtype=float)
    expected_value = np.asarray(expected, dtype=float)
    if actual_value.shape != expected_value.shape:
        raise ValueError("limiting-case values must have the same shape")
    absolute_error = float(np.max(np.abs(actual_value - expected_value)))
    scale = max(float(np.max(np.abs(expected_value))), float(absolute_scale))
    relative_error = absolute_error / scale
    return PhysicalCheck(
        "PASS" if relative_error <= relative_tolerance else "FAIL",
        relative_error,
        float(relative_tolerance),
        "the parameter limit must reduce to the registered reference structure",
        "PHYSICAL_CONSISTENCY",
    )


def check_conservation_closure(
    *,
    initial_quantity: float,
    final_quantity: float,
    external_input: float = 0.0,
    dissipated_quantity: float = 0.0,
    relative_tolerance: float = 1e-8,
) -> PhysicalCheck:
    """Check final = initial + external input - dissipated quantity."""
    expected_final = initial_quantity + external_input - dissipated_quantity
    residual = abs(final_quantity - expected_final)
    scale = max(
        abs(initial_quantity),
        abs(final_quantity),
        abs(external_input),
        abs(dissipated_quantity),
        1.0,
    )
    relative_residual = float(residual / scale)
    return PhysicalCheck(
        "PASS" if relative_residual <= relative_tolerance else "FAIL",
        relative_residual,
        float(relative_tolerance),
        "conserved/balanced quantity must close within a registered relative tolerance",
        "PHYSICAL_CONSISTENCY",
    )


def check_potential_force_consistency(
    generalized_force: np.ndarray | Sequence[float],
    potential_gradient: np.ndarray | Sequence[float],
    *,
    relative_tolerance: float = 1e-10,
) -> PhysicalCheck:
    """Check the direct sign convention Q = -grad(V)."""
    force = np.asarray(generalized_force, dtype=float)
    gradient = np.asarray(potential_gradient, dtype=float)
    if force.shape != gradient.shape or force.ndim != 1:
        raise ValueError("force and potential gradient must be equal-length vectors")
    residual = float(np.max(np.abs(force + gradient)))
    scale = max(float(np.max(np.abs(force))), float(np.max(np.abs(gradient))), 1.0)
    relative_residual = residual / scale
    return PhysicalCheck(
        "PASS" if relative_residual <= relative_tolerance else "FAIL",
        relative_residual,
        float(relative_tolerance),
        "a force claimed to derive from potential must satisfy Q = -grad(V)",
        "PHYSICAL_CONSISTENCY",
    )


def check_mass_matrix(
    matrix: np.ndarray,
    *,
    symmetry_tolerance: float = 1e-12,
    eigenvalue_tolerance: float = 0.0,
) -> dict[str, PhysicalCheck]:
    """Check symmetry and positive definiteness of one physical mass matrix."""
    value = np.asarray(matrix, dtype=float)
    if value.ndim != 2 or value.shape[0] != value.shape[1]:
        raise ValueError("mass matrix must be square")
    symmetry_error = float(np.max(np.abs(value - value.T)))
    min_eigenvalue = float(np.min(np.linalg.eigvalsh(0.5 * (value + value.T))))
    return {
        "symmetry": PhysicalCheck(
            "PASS" if symmetry_error <= symmetry_tolerance else "FAIL",
            symmetry_error,
            symmetry_tolerance,
            "mass matrix must equal its transpose",
            "STRUCTURAL_CONSISTENCY",
        ),
        "positive_definite": PhysicalCheck(
            "PASS" if min_eigenvalue > eigenvalue_tolerance else "FAIL",
            min_eigenvalue,
            eigenvalue_tolerance,
            "physical inertia requires a strictly positive minimum eigenvalue",
            "PHYSICAL_CONSISTENCY",
        ),
    }


def check_conservative_force_integrability(
    force_jacobian: np.ndarray,
    *,
    tolerance: float = 1e-10,
) -> PhysicalCheck:
    """Check cross-partial symmetry for a claimed conservative force field.

    ``force_jacobian[i,j]`` means ``d Q_i / d q_j``. A smooth conservative
    generalized force has a symmetric Jacobian (it is minus a Hessian).
    """
    value = np.asarray(force_jacobian, dtype=float)
    if value.ndim != 2 or value.shape[0] != value.shape[1]:
        raise ValueError("force Jacobian must be square")
    mismatch = float(np.max(np.abs(value - value.T)))
    return PhysicalCheck(
        "PASS" if mismatch <= tolerance else "FAIL",
        mismatch,
        tolerance,
        "claimed conservative generalized forces require equal cross partials",
        "PHYSICAL_CONSISTENCY",
    )


def check_coordinate_contract(contract: Mapping[str, object]) -> PhysicalCheck:
    """Require named coordinates, directions, kinematics, and output semantics."""
    missing = 0
    coordinates = contract.get("coordinates")
    if not isinstance(coordinates, Sequence) or isinstance(coordinates, (str, bytes)):
        coordinates = []
        missing += 1
    seen: set[str] = set()
    for coordinate in coordinates:
        if not isinstance(coordinate, Mapping):
            missing += 1
            continue
        name = coordinate.get("name")
        if not isinstance(name, str) or not name or name in seen:
            missing += 1
        else:
            seen.add(name)
        for field in ("meaning", "positive_direction", "unit"):
            if not isinstance(coordinate.get(field), str) or not coordinate.get(field):
                missing += 1
    for field in ("kinematics", "state_semantics", "output_semantics"):
        value = contract.get(field)
        if not isinstance(value, Mapping) or not value:
            missing += 1
    return PhysicalCheck(
        "PASS" if missing == 0 else "FAIL",
        float(missing),
        0.0,
        "coordinate meaning, orientation, kinematics, state and output mappings must be explicit",
        "SEMANTIC_CONSISTENCY",
    )


def semantic_matrix_max_abs(
    expected: np.ndarray,
    expected_fields: Sequence[str],
    actual: np.ndarray,
    actual_fields: Sequence[str],
) -> float:
    """Compare arrays only after aligning columns by physical field name."""
    if len(expected_fields) != len(set(expected_fields)):
        raise ValueError("expected semantic fields must be unique")
    if len(actual_fields) != len(set(actual_fields)):
        raise ValueError("actual semantic fields must be unique")
    expected_value = np.asarray(expected, dtype=float)
    actual_value = np.asarray(actual, dtype=float)
    if expected_value.ndim != 2 or actual_value.ndim != 2:
        raise ValueError("semantic comparison requires two matrices")
    if expected_value.shape[1] != len(expected_fields) or actual_value.shape[1] != len(actual_fields):
        raise ValueError("field count does not match matrix columns")
    if expected_value.shape[0] != actual_value.shape[0]:
        raise ValueError("semantic comparison requires the same row count")
    index = {name: position for position, name in enumerate(actual_fields)}
    missing = [name for name in expected_fields if name not in index]
    if missing:
        raise ValueError(f"actual matrix is missing semantic fields: {missing}")
    aligned = actual_value[:, [index[name] for name in expected_fields]]
    return float(np.max(np.abs(expected_value - aligned)))


def check_oracle_term_coverage(
    model_energy_terms: Iterable[str],
    oracle_energy_terms: Iterable[str],
) -> PhysicalCheck:
    """Detect a validator oracle that omits inertia/energy terms used by the model."""
    model = {str(value) for value in model_energy_terms}
    oracle = {str(value) for value in oracle_energy_terms}
    missing = sorted(model - oracle)
    return PhysicalCheck(
        "PASS" if not missing else "FAIL",
        float(len(missing)),
        0.0,
        "energy oracle must cover every model energy term; missing=" + ",".join(missing),
        "STRUCTURAL_CONSISTENCY",
    )


def assess_model_agreement(
    agreement_metric: float,
    *,
    agreement_tolerance: float,
    independent_physical_checks: Iterable[PhysicalCheck] = (),
) -> PhysicalCheck:
    """Prevent model-to-model agreement from self-certifying physical truth."""
    checks = tuple(independent_physical_checks)
    failed = [check for check in checks if check.status == "FAIL"]
    if failed:
        return PhysicalCheck(
            "FAIL",
            float(agreement_metric),
            float(agreement_tolerance),
            "implementations agree but an independent physical check fails",
            "PHYSICAL_CONSISTENCY",
        )
    if not checks:
        return PhysicalCheck(
            "DIAGNOSTIC",
            float(agreement_metric),
            float(agreement_tolerance),
            "model agreement is numerical evidence only; no independent physical oracle was supplied",
            "NUMERICAL_CONSISTENCY",
        )
    return PhysicalCheck(
        "PASS" if agreement_metric <= agreement_tolerance else "FAIL",
        float(agreement_metric),
        float(agreement_tolerance),
        "model agreement is interpreted only beside independent physical evidence",
        "NUMERICAL_CONSISTENCY",
    )


_ALLOWED_FUNCTIONS = {
    "sin": math.sin,
    "cos": math.cos,
    "sqrt": math.sqrt,
    "abs": abs,
    "max": max,
    "min": min,
}


def evaluate_primitive_expression(expression: str, primitives: Mapping[str, float]) -> float:
    """Evaluate a closed arithmetic expression using only registered primitives."""

    tree = ast.parse(str(expression), mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(
            node.value, bool
        ):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in primitives:
                raise ValueError(f"unknown primitive {node.id!r}")
            return float(primitives[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = _eval(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
        ):
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            return left**right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            function = _ALLOWED_FUNCTIONS.get(node.func.id)
            if function is None or node.keywords:
                raise ValueError(f"disallowed call {ast.dump(node)}")
            return float(function(*(_eval(argument) for argument in node.args)))
        raise ValueError(f"disallowed expression node {type(node).__name__}")

    return float(_eval(tree))


def validate_hard_constraint_from_primitives(
    constraint: Mapping[str, Any],
    primitive_state: Mapping[str, float],
) -> dict[str, Any]:
    """Recompute a registered hard constraint from primitive state only.

    Saved ``actual_*`` fields are ignored. The caller must supply the original
    variables named in ``constraint['primitives']``.
    """

    expression = str(constraint.get("expression", ""))
    relation = str(constraint.get("relation", "eq"))
    rhs = float(constraint.get("rhs", 0.0))
    tolerance = float(constraint.get("tolerance", 1e-8))
    required = constraint.get("primitives")
    if isinstance(required, (list, tuple)):
        missing = [name for name in required if name not in primitive_state]
        if missing:
            return {
                "constraint_id": constraint.get("constraint_id"),
                "passed": False,
                "observed": None,
                "residual": None,
                "reason": "missing primitives: " + ",".join(str(item) for item in missing),
            }
    observed = evaluate_primitive_expression(expression, primitive_state)
    if relation == "eq":
        residual = abs(observed - rhs)
        passed = residual <= tolerance
    elif relation == "le":
        residual = observed - rhs
        passed = residual <= tolerance
    elif relation == "ge":
        residual = rhs - observed
        passed = residual <= tolerance
    else:
        raise ValueError(f"unsupported relation {relation!r}")
    return {
        "constraint_id": constraint.get("constraint_id"),
        "passed": bool(passed),
        "observed": observed,
        "residual": float(residual),
        "rhs": rhs,
        "tolerance": tolerance,
        "relation": relation,
        "information_class": "INDEPENDENT_RECOMPUTATION",
    }


def validate_hard_constraints_from_primitives(
    constraint: Mapping[str, Any],
    primitive_states: Sequence[Mapping[str, float]],
) -> dict[str, Any]:
    """Apply one independent constraint check to every primitive state."""

    checks = [
        validate_hard_constraint_from_primitives(constraint, state)
        for state in primitive_states
    ]
    residuals = [float(item["residual"]) for item in checks if item.get("residual") is not None]
    return {
        "constraint_id": constraint.get("constraint_id"),
        "passed": bool(checks) and all(bool(item["passed"]) for item in checks),
        "state_count": len(checks),
        "maximum_residual": max(residuals) if residuals else None,
        "checks": checks,
        "information_class": "INDEPENDENT_RECOMPUTATION",
    }
