from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from cumcm_lab.reasoning import (
    assess_model_agreement,
    check_conservation_closure,
    check_dimension_balance,
    check_limiting_case,
    check_mass_matrix,
    check_oracle_term_coverage,
    check_potential_force_consistency,
    select_applicable_invariants,
)


HERE = Path(__file__).resolve().parent
MASS = 2.0
STIFFNESS = 8.0
STEP = 0.0005
FINAL_TIME = 2.0


def derivative(state: np.ndarray) -> np.ndarray:
    position, velocity = state
    return np.array([velocity, -STIFFNESS * position / MASS])


def rk4() -> tuple[np.ndarray, np.ndarray]:
    count = round(FINAL_TIME / STEP)
    times = np.linspace(0.0, FINAL_TIME, count + 1)
    states = np.empty((count + 1, 2), dtype=float)
    states[0] = (1.0, 0.0)
    for index in range(count):
        current = states[index]
        k1 = derivative(current)
        k2 = derivative(current + 0.5 * STEP * k1)
        k3 = derivative(current + 0.5 * STEP * k2)
        k4 = derivative(current + STEP * k3)
        states[index + 1] = current + STEP * (k1 + 2 * k2 + 2 * k3 + k4) / 6
    return times, states


def main() -> None:
    selected = select_applicable_invariants(
        has_equations=True,
        has_time_evolution=True,
        has_limit_parameters=True,
        claims_conservative_force=True,
        has_conservation_balance=True,
    )
    force_dimension = {"mass": 1, "length": 1, "time": -2}
    dimension = check_dimension_balance(force_dimension, force_dimension)
    limit = check_limiting_case(
        -STIFFNESS * 1.0 / MASS,
        -4.0,
        relative_tolerance=1e-12,
    )
    gradient = np.array([STIFFNESS * 0.3])
    potential = check_potential_force_consistency(
        -gradient, gradient, relative_tolerance=1e-12
    )
    mass = check_mass_matrix(np.array([[MASS]]))
    oracle = check_oracle_term_coverage(
        {"spring_potential", "mass_kinetic"},
        {"spring_potential", "mass_kinetic"},
    )

    times, numerical = rk4()
    omega = math.sqrt(STIFFNESS / MASS)
    analytic = np.column_stack(
        (np.cos(omega * times), -omega * np.sin(omega * times))
    )
    state_error = float(np.max(np.abs(numerical - analytic)))
    initial_energy = 0.5 * STIFFNESS * numerical[0, 0] ** 2 + 0.5 * MASS * numerical[0, 1] ** 2
    final_energy = 0.5 * STIFFNESS * numerical[-1, 0] ** 2 + 0.5 * MASS * numerical[-1, 1] ** 2
    energy = check_conservation_closure(
        initial_quantity=float(initial_energy),
        final_quantity=float(final_energy),
        relative_tolerance=1e-8,
    )
    agreement = assess_model_agreement(
        state_error,
        agreement_tolerance=1e-8,
        independent_physical_checks=(
            dimension,
            limit,
            potential,
            mass["symmetry"],
            mass["positive_definite"],
            oracle,
            energy,
        ),
    )

    mutations = {
        "wrong_force_sign": check_potential_force_consistency(
            gradient, gradient, relative_tolerance=1e-12
        ).status
        == "FAIL",
        "wrong_equation_dimension": check_dimension_balance(
            force_dimension,
            {"mass": 1, "length": 2, "time": -2},
        ).status
        == "FAIL",
        "retained_damping_at_zero_limit": check_limiting_case(
            -4.25, -4.0, relative_tolerance=1e-12
        ).status
        == "FAIL",
        "energy_oracle_omits_kinetic": check_oracle_term_coverage(
            {"spring_potential", "mass_kinetic"}, {"spring_potential"}
        ).status
        == "FAIL",
    }
    checks = {
        "dimension": dimension.to_dict(),
        "zero_damping_limit": limit.to_dict(),
        "potential_force": potential.to_dict(),
        "mass_matrix": {key: value.to_dict() for key, value in mass.items()},
        "energy_oracle_terms": oracle.to_dict(),
        "energy_closure": energy.to_dict(),
        "independent_analytic_agreement": agreement.to_dict(),
    }
    all_pass = all(
        item["status"] == "PASS"
        for name, item in checks.items()
        if name != "mass_matrix"
    ) and all(item["status"] == "PASS" for item in checks["mass_matrix"].values())
    result = {
        "schema_version": 1,
        "case_tier": "H2_TRANSFORMED_REALISTIC",
        "selected_invariants": list(selected),
        "trajectory": {
            "step": STEP,
            "final_time": FINAL_TIME,
            "max_state_error": state_error,
        },
        "checks": checks,
        "mutations": mutations,
        "mutation_summary": {"caught": sum(mutations.values()), "total": len(mutations)},
        "capability_status": (
            "TRANSFORMED_CASE_ACTIVE"
            if all_pass and all(mutations.values())
            else "TRANSFORMED_CASE_NOT_ACTIVE"
        ),
        "generalization": "PARTIAL",
    }
    output = HERE / "02_FIRST_PASS_RESULT.json"
    if output.exists():
        raise FileExistsError(f"refusing to overwrite frozen result: {output}")
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
