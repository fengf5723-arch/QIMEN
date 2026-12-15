"""Conservative 1D FVM advection-diffusion-reaction PDE solver with N/2N/4N convergence order verification."""

from __future__ import annotations

import inspect
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp


def _ev_t(val: Any, t: float) -> float: return float(val(t)) if callable(val) else float(val)


def _norm_bc(bc: Mapping[str, Any] | None) -> dict[str, Any]:
    if bc is None or str(bc.get("type", "neumann")).strip().lower() == "insulated":
        return {"type": "neumann", "flux": 0.0, "derivative": None}
    kind = str(bc["type"]).strip().lower()
    if kind == "dirichlet":
        if "value" not in bc: raise ValueError("Dirichlet BC requires 'value'.")
        return {"type": "dirichlet", "value": bc["value"]}
    if kind == "neumann":
        if bc.get("derivative") is not None: return {"type": "neumann", "flux": None, "derivative": bc["derivative"]}
        if bc.get("outward_flux") is not None:
            of = bc["outward_flux"]
            return {"type": "neumann", "flux": (lambda t, f=of: -float(f(t))) if callable(of) else -float(of), "derivative": None}
        return {"type": "neumann", "flux": bc.get("flux", bc.get("value", 0.0)), "derivative": None}
    if kind == "robin":
        h = bc.get("h", bc.get("alpha"))
        if h is None: raise ValueError("Robin BC requires 'h'.")
        return {"type": "robin", "h": h, "u_inf": bc.get("u_inf", bc.get("ambient", 0.0))}
    raise ValueError(f"Unsupported BC: {kind!r}")


def _rxn_wrap(reaction: Callable[..., Any] | None) -> Callable[[np.ndarray, float, np.ndarray], np.ndarray] | None:
    if reaction is None: return None
    try: n = len(inspect.signature(reaction).parameters)
    except (TypeError, ValueError): n = 3
    if n == 1: return lambda x, t, u: np.asarray(reaction(u), dtype=float)
    if n == 2: return lambda x, t, u: np.asarray(reaction(t, u), dtype=float)
    return lambda x, t, u: np.asarray(reaction(x, t, u), dtype=float)


def _integrate_fvm(x: np.ndarray, u0: np.ndarray, *, t_span: tuple[float, float], t_eval: np.ndarray, D: float, v: float, rxn: Callable[..., np.ndarray] | None, lbc: Mapping[str, Any], rbc: Mapping[str, Any], method: str, rtol: float, atol: float, upwind_override: bool | None = None) -> tuple[Any, np.ndarray, np.ndarray]:
    m, dx = x.size, float(x[1] - x[0])
    w = np.full(m, dx, dtype=float); w[0] = w[-1] = 0.5 * dx
    upwind = (abs(v) > 0.0 and (abs(v) * dx / max(D, 1e-15)) > 2.0) if upwind_override is None else bool(upwind_override)
    ld, rd = lbc["type"] == "dirichlet", rbc["type"] == "dirichlet"
    ui = u0.copy()
    if ld: ui[0] = _ev_t(lbc["value"], t_span[0])
    if rd: ui[-1] = _ev_t(rbc["value"], t_span[0])
    i0, i1 = (1 if ld else 0), (m - 1 if rd else m)
    y0 = np.concatenate([ui[i0:i1], np.array([0.0])])

    def _dr(spec: Any, t: float) -> float:
        if not callable(spec): return 0.0
        dt = 1e-7 * max(1.0, abs(t))
        return (float(spec(t + dt)) - float(spec(t - dt))) / (2.0 * dt)

    def _rhs(t: float, st: np.ndarray) -> np.ndarray:
        u = np.empty(m, dtype=float); u[i0:i1] = st[:-1]
        if ld: u[0] = _ev_t(lbc["value"], t)
        if rd: u[-1] = _ev_t(rbc["value"], t)
        jf = -D * (u[1:] - u[:-1]) / dx + (0.0 if v == 0.0 else (v * (u[:-1] if v > 0 else u[1:]) if upwind else 0.5 * v * (u[:-1] + u[1:])))
        rv = rxn(x, t, u).reshape(m) if rxn is not None else np.zeros(m)
        du = np.empty(m, dtype=float); du[1:-1] = -(jf[1:] - jf[:-1]) / dx + rv[1:-1]
        if ld:
            du[0] = _dr(lbc["value"], t); pl = w[0] * du[0] + float(jf[0]) - w[0] * float(rv[0])
        elif lbc["type"] == "neumann":
            pl = (v * float(u[0]) - D * _ev_t(lbc["derivative"], t)) if lbc["derivative"] is not None else _ev_t(lbc["flux"], t)
            du[0] = (pl - float(jf[0])) / w[0] + float(rv[0])
        else:
            pl = -_ev_t(lbc["h"], t) * (float(u[0]) - _ev_t(lbc["u_inf"], t)); du[0] = (pl - float(jf[0])) / w[0] + float(rv[0])
        if rd:
            du[-1] = _dr(rbc["value"], t); pr = w[-1] * du[-1] - float(jf[-1]) - w[-1] * float(rv[-1])
        elif rbc["type"] == "neumann":
            pr = (-v * float(u[-1]) + D * _ev_t(rbc["derivative"], t)) if rbc["derivative"] is not None else _ev_t(rbc["flux"], t)
            du[-1] = (float(jf[-1]) + pr) / w[-1] + float(rv[-1])
        else:
            pr = -_ev_t(rbc["h"], t) * (float(u[-1]) - _ev_t(rbc["u_inf"], t)); du[-1] = (float(jf[-1]) + pr) / w[-1] + float(rv[-1])
        return np.concatenate([du[i0:i1], np.array([float(pl + pr + np.dot(w, rv))])])

    sol = solve_ivp(_rhs, t_span, y0, t_eval=t_eval, method=method, rtol=rtol, atol=atol)
    nt = sol.t.size; u_full = np.empty((m, nt), dtype=float)
    if nt > 0:
        u_full[i0:i1, :] = sol.y[:-1, :]
        if ld: u_full[0, :] = [_ev_t(lbc["value"], float(tk)) for tk in sol.t]
        if rd: u_full[-1, :] = [_ev_t(rbc["value"], float(tk)) for tk in sol.t]
    return sol, u_full, (sol.y[-1, :] if nt > 0 else np.zeros(0))


def solve_1d_fvm_pde(
    initial_condition: Callable[[np.ndarray], Any] | Sequence[float], *,
    x_span: tuple[float, float] = (0.0, 1.0), t_span: tuple[float, float] = (0.0, 1.0),
    n_grid: int = 41, t_eval: Sequence[float] | None = None, diffusivity: float = 1.0,
    velocity: float = 0.0, reaction: Callable[..., Any] | None = None,
    left_bc: Mapping[str, Any] | None = None, right_bc: Mapping[str, Any] | None = None,
    method: str = "Radau", rtol: float = 1e-7, atol: float = 1e-9,
    check_grid_convergence: bool = True, estimate_convergence_order: bool = True,
    convergence_tolerance: float = 5e-2, conservation_tolerance: float = 1e-5,
) -> dict[str, Any]:
    """Solve 1D advection-diffusion-reaction PDE via conservative FVM + conservation & N/2N/4N order check."""
    x0, x1, t0, t1 = float(x_span[0]), float(x_span[1]), float(t_span[0]), float(t_span[1])
    if x1 <= x0 or diffusivity < 0.0: raise ValueError("Require x0 < x1 and diffusivity >= 0.")
    if callable(initial_condition):
        if n_grid < 5: raise ValueError("n_grid must be >= 5.")
        xc = np.linspace(x0, x1, int(n_grid)); u0c = np.asarray(initial_condition(xc), dtype=float).reshape(xc.size)
    else:
        u0c = np.asarray(initial_condition, dtype=float).reshape(-1)
        if u0c.size < 5: raise ValueError("initial_condition needs >= 5 points.")
        xc = np.linspace(x0, x1, u0c.size)
    ev_t = np.linspace(t0, t1, 21) if t_eval is None else np.asarray(t_eval, dtype=float)
    lbc, rbc, rxn = _norm_bc(left_bc), _norm_bc(right_bc), _rxn_wrap(reaction)
    dx = float(xc[1] - xc[0]); w = np.full(xc.size, dx); w[0] = w[-1] = 0.5 * dx
    use_upwind = abs(float(velocity)) > 0.0 and (abs(float(velocity)) * dx / max(float(diffusivity), 1e-15)) > 2.0
    sc, uc, qc = _integrate_fvm(xc, u0c, t_span=(t0, t1), t_eval=ev_t, D=float(diffusivity), v=float(velocity), rxn=rxn, lbc=lbc, rbc=rbc, method=method, rtol=rtol, atol=atol, upwind_override=use_upwind)
    u0e = u0c.copy()
    if lbc["type"] == "dirichlet": u0e[0] = _ev_t(lbc["value"], t0)
    if rbc["type"] == "dirichlet": u0e[-1] = _ev_t(rbc["value"], t0)
    m0, ms = float(w @ u0e), ((w @ uc) if uc.shape[1] else np.zeros(0))
    mbal = float(np.max(np.abs((ms - m0) - qc))) if ms.size else math.inf
    c_ok = bool(sc.success and mbal <= conservation_tolerance)
    grep: dict[str, Any] = {"checked": False, "passed": None, "observed_order": None}
    if check_grid_convergence and sc.success:
        nf = 2 * xc.size - 1; xf = np.linspace(x0, x1, nf)
        u0f = np.asarray(initial_condition(xf), dtype=float).reshape(nf) if callable(initial_condition) else np.interp(xf, xc, u0c)
        sf, uf, _ = _integrate_fvm(xf, u0f, t_span=(t0, t1), t_eval=ev_t, D=float(diffusivity), v=float(velocity), rxn=rxn, lbc=lbc, rbc=rbc, method=method, rtol=rtol * 0.5, atol=atol * 0.5, upwind_override=use_upwind)
        e1 = float(math.sqrt(np.mean((uc[:, -1] - uf[::2, -1]) ** 2))) if sf.success else math.inf
        rl2 = e1 / max(1.0, float(math.sqrt(np.mean(uf[::2, -1] ** 2)))) if sf.success else math.inf
        order: float | None = None
        if estimate_convergence_order and sf.success and e1 > 1e-12:
            nff = 2 * nf - 1; xff = np.linspace(x0, x1, nff)
            u0ff = np.asarray(initial_condition(xff), dtype=float).reshape(nff) if callable(initial_condition) else np.interp(xff, xc, u0c)
            sff, uff, _ = _integrate_fvm(xff, u0ff, t_span=(t0, t1), t_eval=ev_t, D=float(diffusivity), v=float(velocity), rxn=rxn, lbc=lbc, rbc=rbc, method=method, rtol=rtol * 0.25, atol=atol * 0.25, upwind_override=use_upwind)
            if sff.success and (e2 := float(math.sqrt(np.mean((uf[::2, -1] - uff[::4, -1]) ** 2)))) > 1e-13:
                order = float(math.log2(e1 / e2))
        grep = {"checked": True, "coarse_points": int(xc.size), "fine_points": int(nf), "l2_error": e1 if math.isfinite(e1) else None, "rel_l2_error": rl2 if math.isfinite(rl2) else None, "observed_order": order, "passed": bool(sf.success and rl2 <= convergence_tolerance)}
    return {"success": bool(sc.success), "verified": bool(sc.success and c_ok and (grep["passed"] is True)), "conservation_passed": c_ok, "conservation_check": {"initial_mass": m0, "final_mass": float(ms[-1]) if ms.size else m0, "max_balance_residual": mbal, "passed": c_ok}, "grid_convergence": grep, "x": xc, "t": sc.t, "u": uc, "method": method}


solve_1d_advection_diffusion_reaction = solve_1d_fvm_pde
