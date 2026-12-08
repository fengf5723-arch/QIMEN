"""First-class mechanistic modeling package: ODE/PDE simulation, calibration, sensitivity, and MC."""

from __future__ import annotations

from .discrete_verification import (
    select_discrete_optimum,
    verify_discrete_optimum_neighborhood,
)
from .ode_calibration import (
    calibrate_nonlinear_parameters,
    solve_nonlinear_least_squares,
    solve_ode_initial_value,
    solve_ode_verified,
)
from .pde_simulation import (
    run_monte_carlo_experiment,
    solve_1d_advection_diffusion_reaction,
)
from .sensitivity import global_sensitivity_analysis

__all__ = [
    "calibrate_nonlinear_parameters",
    "global_sensitivity_analysis",
    "run_monte_carlo_experiment",
    "select_discrete_optimum",
    "solve_1d_advection_diffusion_reaction",
    "solve_nonlinear_least_squares",
    "solve_ode_initial_value",
    "solve_ode_verified",
    "verify_discrete_optimum_neighborhood",
]
