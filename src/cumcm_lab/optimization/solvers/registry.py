"""Side-effect-minimal detection of exact and optional optimization solvers."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
from importlib import metadata
from pathlib import Path
from typing import Iterable

from .base import SolverCapability

_MATLAB_RELEASE_RE = re.compile(r"(R20\d{2}[ab])", re.IGNORECASE)


def locate_matlab_executable() -> tuple[str | None, str | None]:
    """Locate a MATLAB executable on PATH or standard install roots without launching it."""
    candidates: list[Path] = []
    which_hit = shutil.which("matlab")
    if which_hit:
        which_path = Path(which_hit)
        if which_path.is_file():
            resolved = which_path.resolve()
            match = _MATLAB_RELEASE_RE.search(str(resolved))
            return str(resolved), (match.group(1) if match else None)

    exe_name = "matlab.exe" if os.name == "nt" else "matlab"
    for env_key in ("MATLAB_ROOT", "MATLABROOT"):
        raw_root = os.environ.get(env_key, "").strip()
        if raw_root:
            direct = Path(raw_root) / "bin" / exe_name
            if direct.is_file():
                candidates.append(direct.resolve())

    if os.name == "nt":
        program_roots: list[Path] = []
        for env_key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            val = os.environ.get(env_key, "").strip()
            if val:
                program_roots.append(Path(val))
        for drive in ("C", "D", "E", "F"):
            program_roots.append(Path(f"{drive}:\\Program Files"))
            program_roots.append(Path(f"{drive}:\\"))
        seen_roots: set[str] = set()
        for base in program_roots:
            key = str(base).casefold()
            if key in seen_roots:
                continue
            seen_roots.add(key)
            matlab_dir = base / "MATLAB"
            try:
                if matlab_dir.is_dir():
                    for child in sorted(matlab_dir.iterdir(), reverse=True):
                        exe = child / "bin" / "matlab.exe"
                        if exe.is_file():
                            candidates.append(exe.resolve())
            except OSError:
                continue
    else:
        for pattern_root, sub in (
            (Path("/usr/local/MATLAB"), "bin/matlab"),
            (Path("/Applications"), "bin/matlab"),
        ):
            try:
                if pattern_root.is_dir():
                    for child in sorted(pattern_root.iterdir(), reverse=True):
                        if pattern_root.name == "Applications" and not child.name.startswith("MATLAB_"):
                            continue
                        exe = child / sub
                        if exe.is_file():
                            candidates.append(exe.resolve())
            except OSError:
                continue

    if not candidates:
        return None, None
    chosen = candidates[0]
    match = _MATLAB_RELEASE_RE.search(str(chosen))
    return str(chosen), (match.group(1) if match else None)


def _package_version(*names: str) -> str | None:
    for name in names:
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return None


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _pulp_backends() -> tuple[str, ...]:
    if not _module_present("pulp"):
        return ()
    try:
        import pulp

        return tuple(sorted(str(item) for item in pulp.listSolvers(onlyAvailable=True)))
    except Exception:
        return ()


def _ortools_backends() -> tuple[str, ...]:
    if not _module_present("ortools"):
        return ()
    found: list[str] = []
    try:
        from ortools.linear_solver import pywraplp

        for backend_id in ("GLOP", "SCIP", "CBC", "HIGHS", "SAT"):
            try:
                if pywraplp.Solver.CreateSolver(backend_id) is not None:
                    found.append(backend_id)
            except Exception:
                continue
    except Exception:
        pass
    try:
        from ortools.sat.python import cp_model  # noqa: F401

        found.append("CP-SAT")
    except Exception:
        pass
    return tuple(sorted(found))


def _cvxpy_backends() -> tuple[str, ...]:
    if not _module_present("cvxpy"):
        return ()
    try:
        import cvxpy as cp

        return tuple(sorted(str(item) for item in cp.installed_solvers()))
    except Exception:
        return ()


def detect_solver_capabilities() -> dict[str, SolverCapability]:
    """Detect every supported solver family without launching commercial tools."""
    scipy_installed = _module_present("scipy")
    scipy_version = _package_version("scipy") if scipy_installed else None
    scipy_milp = False
    if scipy_installed:
        try:
            from scipy import optimize

            scipy_milp = callable(getattr(optimize, "milp", None))
        except Exception:
            scipy_installed = False

    highspy = _module_present("highspy")
    pulp_installed = _module_present("pulp")
    pulp_backends = _pulp_backends()
    ortools_installed = _module_present("ortools")
    ortools_backends = _ortools_backends()
    cvxpy_installed = _module_present("cvxpy")
    cvxpy_backends = _cvxpy_backends()
    pyscipopt = _module_present("pyscipopt")
    gurobi = _module_present("gurobipy")
    cplex = _module_present("cplex")
    matlab_engine = _module_present("matlab.engine")
    matlab_path, matlab_release = locate_matlab_executable()
    matlab_executable = matlab_path is not None
    matlab_detected = bool(matlab_engine or matlab_executable)
    matlab_version = matlab_release or (
        _package_version("matlabengine") if matlab_engine else None
    )

    capabilities = {
        "scipy_highs": SolverCapability(
            name="scipy_highs",
            available=scipy_installed,
            installed=scipy_installed,
            version=scipy_version,
            supports_lp=True,
            supports_mip=False,
            supports_duals=True,
            supports_native_sensitivity=True,
            adapter_implemented=True,
            reason="" if scipy_installed else "SciPy is not installed or importable.",
            backends=("HiGHS",) if scipy_installed else (),
        ),
        "scipy_milp": SolverCapability(
            name="scipy_milp",
            available=scipy_installed and scipy_milp,
            installed=scipy_installed,
            version=scipy_version,
            supports_lp=False,
            supports_mip=True,
            adapter_implemented=True,
            reason=(
                ""
                if scipy_installed and scipy_milp
                else "scipy.optimize.milp is unavailable in this SciPy installation."
            ),
            backends=("HiGHS MIP",) if scipy_installed and scipy_milp else (),
        ),
        "highspy": SolverCapability(
            name="highspy",
            available=highspy,
            installed=highspy,
            version=_package_version("highspy") if highspy else None,
            supports_lp=True,
            supports_mip=True,
            supports_duals=True,
            supports_native_sensitivity=True,
            adapter_implemented=True,
            reason="" if highspy else "highspy is not installed.",
            backends=("HiGHS",) if highspy else (),
        ),
        "pulp": SolverCapability(
            name="pulp",
            available=bool(pulp_backends),
            installed=pulp_installed,
            version=_package_version("PuLP", "pulp") if pulp_installed else None,
            supports_lp=True,
            supports_mip=True,
            supports_duals=True,
            adapter_implemented=True,
            reason=(
                ""
                if pulp_backends
                else "PuLP or an executable PuLP backend is unavailable."
            ),
            backends=pulp_backends,
        ),
        "ortools": SolverCapability(
            name="ortools",
            available=bool(ortools_backends),
            installed=ortools_installed,
            version=_package_version("ortools") if ortools_installed else None,
            supports_lp=True,
            supports_mip=True,
            supports_duals=True,
            adapter_implemented=True,
            reason=(
                ""
                if ortools_backends
                else (
                    "OR-Tools is installed, but no linear/CP-SAT backend loaded."
                    if ortools_installed
                    else "OR-Tools is not installed."
                )
            ),
            backends=ortools_backends,
        ),
        "cvxpy": SolverCapability(
            name="cvxpy",
            available=bool(cvxpy_backends),
            installed=cvxpy_installed,
            version=_package_version("cvxpy") if cvxpy_installed else None,
            supports_lp=False,
            supports_mip=False,
            supports_duals=True,
            adapter_implemented=True,
            reason=(
                ""
                if cvxpy_backends
                else (
                    "CVXPY is installed, but no convex solver backend is available."
                    if cvxpy_installed
                    else "CVXPY is not installed."
                )
            ),
            backends=cvxpy_backends,
        ),
        "scip": SolverCapability(
            name="scip",
            available=pyscipopt,
            installed=pyscipopt,
            version=_package_version("pyscipopt"),
            supports_lp=True,
            supports_mip=True,
            adapter_implemented=False,
            reason=(
                "Detected PySCIPOpt; no direct SCIP adapter is enabled in this release."
                if pyscipopt
                else "PySCIPOpt/SCIP is not installed."
            ),
        ),
        "gurobi": SolverCapability(
            name="gurobi",
            available=gurobi,
            installed=gurobi,
            version=_package_version("gurobipy"),
            supports_lp=True,
            supports_mip=True,
            supports_duals=True,
            supports_native_sensitivity=True,
            commercial=True,
            adapter_implemented=False,
            reason=(
                "Python package detected; license is not probed and no adapter is enabled."
                if gurobi
                else "gurobipy is not installed."
            ),
        ),
        "cplex": SolverCapability(
            name="cplex",
            available=cplex,
            installed=cplex,
            version=_package_version("cplex"),
            supports_lp=True,
            supports_mip=True,
            supports_duals=True,
            supports_native_sensitivity=True,
            commercial=True,
            adapter_implemented=False,
            reason=(
                "Python package detected; license is not probed and no adapter is enabled."
                if cplex
                else "CPLEX Python API is not installed."
            ),
        ),
        "matlab": SolverCapability(
            name="matlab",
            available=matlab_detected,
            installed=matlab_detected,
            version=matlab_version,
            supports_lp=True,
            supports_mip=True,
            commercial=True,
            adapter_implemented=False,
            reason=(
                "MATLAB was detected, but Optimization Toolbox/licensing "
                "was not launched or assumed."
                if matlab_detected
                else "MATLAB is not detected."
            ),
            backends=("linprog", "intlinprog") if matlab_detected else (),
        ),
        "matlab_intlinprog": SolverCapability(
            name="matlab_intlinprog",
            available=matlab_detected,
            installed=matlab_detected,
            version=matlab_version,
            supports_lp=False,
            supports_mip=True,
            commercial=True,
            adapter_implemented=False,
            reason=(
                "MATLAB was detected, but intlinprog availability/licensing was not assumed."
                if matlab_detected
                else "MATLAB is not detected."
            ),
            backends=("intlinprog",) if matlab_detected else (),
        ),
        "enumeration": SolverCapability(
            name="enumeration",
            available=True,
            installed=True,
            version="stdlib",
            supports_lp=False,
            supports_mip=True,
            adapter_implemented=True,
            reason="Available only for finite small all-integer domains.",
        ),
        "baseline": SolverCapability(
            name="baseline",
            available=True,
            installed=True,
            version="stdlib",
            supports_lp=True,
            supports_mip=True,
            adapter_implemented=True,
            reason="Heuristic fallback; does not prove optimality.",
        ),
    }
    return capabilities


def capabilities_as_dict(
    capabilities: dict[str, SolverCapability] | None = None,
) -> dict[str, dict[str, object]]:
    """Return all detection records in JSON-safe form."""
    records = capabilities or detect_solver_capabilities()
    return {name: capability.to_dict() for name, capability in records.items()}


def detected_solver_names(
    capabilities: dict[str, SolverCapability] | None = None,
    *,
    runnable_only: bool = False,
) -> list[str]:
    """Return deterministic names for installed or currently runnable solvers."""
    records = capabilities or detect_solver_capabilities()
    return sorted(
        name
        for name, capability in records.items()
        if (
            capability.available and capability.adapter_implemented
            if runnable_only
            else capability.installed
        )
    )


def supports_problem(
    capability: SolverCapability,
    *,
    requires_mip: bool,
) -> bool:
    """Return whether a capability record covers the model domain."""
    return capability.supports_mip if requires_mip else capability.supports_lp


def summarize_unavailable(
    names: Iterable[str],
    capabilities: dict[str, SolverCapability],
) -> list[str]:
    """Render transparent rejection reasons for a selection trail."""
    messages: list[str] = []
    for name in names:
        capability = capabilities.get(name)
        if capability is None:
            messages.append(f"{name}: unknown solver name")
        elif not capability.installed:
            messages.append(f"{name}: {capability.reason}")
        elif not capability.adapter_implemented:
            messages.append(f"{name}: detected but adapter is not enabled")
        elif not capability.available:
            messages.append(f"{name}: {capability.reason}")
    return messages


class SolverRegistry:
    """Snapshot solver detection so one run reports a consistent environment."""

    def __init__(self) -> None:
        self.capabilities = detect_solver_capabilities()

    def detect(self) -> dict[str, dict[str, object]]:
        """Return JSON-safe detection records."""
        return capabilities_as_dict(self.capabilities)

    def available_names(self, *, runnable_only: bool = True) -> list[str]:
        """Return names available in this immutable detection snapshot."""
        return detected_solver_names(
            self.capabilities,
            runnable_only=runnable_only,
        )

    def get(self, name: str) -> SolverCapability | None:
        """Return one capability record."""
        return self.capabilities.get(name)


detect_solvers = capabilities_as_dict
