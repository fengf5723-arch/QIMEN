"""Commercial solver detection without license probing or implicit execution."""

from __future__ import annotations

from .registry import detect_solver_capabilities, locate_matlab_executable


def commercial_solver_status() -> dict[str, dict[str, object]]:
    """Return conservative Gurobi, CPLEX, and MATLAB detection records."""
    capabilities = detect_solver_capabilities()
    matlab_path, _ = locate_matlab_executable()
    records: dict[str, dict[str, object]] = {}
    for name in ("gurobi", "cplex", "matlab", "matlab_intlinprog"):
        payload = capabilities[name].to_dict()
        if name in {"matlab", "matlab_intlinprog"}:
            payload["executable"] = matlab_path
        records[name] = payload
    return records


__all__ = ["commercial_solver_status", "locate_matlab_executable"]
