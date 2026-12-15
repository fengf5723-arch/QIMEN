"""QIMEN v2.0 mechanistic simulation engine: 1D FVM PDE, verified ODE, Owen Sobol GSA, Monte Carlo (API + CLI)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from ..core.io import atomic_write_json, read_json, write_text
from .ode import calibrate_nonlinear_parameters, calibrate_ode_parameters, solve_ode_verified
from .pde import solve_1d_advection_diffusion_reaction, solve_1d_fvm_pde
from .sensitivity import global_sensitivity_analysis, sobol_sensitivity
from .simulation import run_monte_carlo, run_monte_carlo_experiment, select_discrete_optimum, verify_discrete_optimum_neighborhood

__all__ = [
    "calibrate_nonlinear_parameters", "calibrate_ode_parameters", "global_sensitivity_analysis", "main",
    "run_monte_carlo", "run_monte_carlo_experiment", "select_discrete_optimum", "sobol_sensitivity",
    "solve_1d_advection_diffusion_reaction", "solve_1d_fvm_pde", "solve_ode_verified", "verify_discrete_optimum_neighborhood",
]


def _clean(v: Any) -> Any:
    if hasattr(v, "tolist"): v = v.tolist()
    if isinstance(v, dict): return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return None if (isinstance(v, float) and not math.isfinite(v)) else v


def _run_cli_task(cfg: dict[str, Any]) -> tuple[dict[str, Any], pd.DataFrame]:
    task = str(cfg.get("task", "ode")).strip().lower()
    if task == "ode":
        model = str(cfg.get("model", "harmonic")).strip().lower()
        ts = tuple(float(v) for v in cfg.get("t_span", [0.0, 2.0 * math.pi]))
        y0 = [float(v) for v in cfg.get("y0", [1.0, 0.0] if model == "harmonic" else [1.0])]
        if model == "harmonic":
            w = float(cfg.get("omega", 1.0))
            res = solve_ode_verified(lambda t, y: [y[1], -(w ** 2) * y[0]], ts, y0, invariant={"energy": lambda t, y: 0.5 * (y[1] ** 2 + (w * y[0]) ** 2)}, rtol=float(cfg.get("rtol", 1e-8)), atol=float(cfg.get("atol", 1e-10)))
        else:
            k = float(cfg.get("k", 1.0))
            res = solve_ode_verified(lambda t, y: [-k * y[0]], ts, y0, check_stiffness=bool(cfg.get("check_stiffness", False)))
        df = pd.DataFrame({"t": res["t"], **{f"y{i}": res["y"][i] for i in range(res["y"].shape[0])}})
        return {"task": "ode", **_clean(res)}, df
    if task == "pde":
        res = solve_1d_fvm_pde(lambda x: np.sin(math.pi * x), x_span=(0.0, 1.0), t_span=(0.0, float(cfg.get("t_end", 0.2))), n_grid=int(cfg.get("n_grid", 21)), diffusivity=float(cfg.get("diffusivity", 0.1)), left_bc={"type": "dirichlet", "value": 0.0}, right_bc={"type": "dirichlet", "value": 0.0})
        return {"task": "pde", **_clean(res)}, pd.DataFrame({"x": res["x"], "u_final": res["u"][:, -1]})
    if task == "sobol":
        ws = [float(w) for w in cfg.get("weights", [3.0, 1.0, 0.2])]
        res = sobol_sensitivity(lambda x: float(np.dot(ws, x)), cfg.get("bounds", [[0.0, 1.0]] * len(ws)), parameter_names=cfg.get("parameter_names"), n_samples=int(cfg.get("n_samples", 128)))
        return {"task": "sobol", **res}, pd.DataFrame(res["parameters"])
    if task == "monte_carlo":
        res = run_monte_carlo(lambda u: float(np.exp(u[0])), n_replications=int(cfg.get("n_replications", 1000)), antithetic=bool(cfg.get("antithetic", True)), seed=int(cfg.get("seed", 20261123)))
        return {"task": "monte_carlo", **res}, pd.DataFrame([res])
    raise ValueError(f"Unsupported mechanistic task: {task!r}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen mechanistic", description="1D FVM PDE, verified ODE, Owen Sobol GSA, and antithetic Monte Carlo.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="Run mechanistic task from JSON --config or --task.")
    p.add_argument("--config", "--data", dest="config", type=Path); p.add_argument("--task", default=None)
    p.add_argument("--out", "--output", dest="out", type=Path, default=Path("mechanistic-output"))
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    if args.cmd != "run":
        parser.print_help(); return 0
    try:
        cfg: dict[str, Any] = dict(read_json(args.config)) if args.config else {}
        if args.task: cfg["task"] = args.task
        res, sdf = _run_cli_task(cfg)
    except (ValueError, KeyError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr); return 1
    args.out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out / "result.json", _clean(res), allow_nan=False)
    sdf.to_csv(args.out / "summary.csv", index=False)
    write_text(args.out / "summary.md", f"# Mechanistic Summary (`{res['task']}`)\n\n" + sdf.head(20).to_string(index=False) + "\n")
    print(json.dumps({"task": res["task"], "verified": res.get("verified", res.get("converged", True)), "out": str(args.out)}, ensure_ascii=False))
    return 0
