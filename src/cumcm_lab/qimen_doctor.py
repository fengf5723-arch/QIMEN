"""Read-only readiness doctor for source checkouts, portable bundles, and wheel installs."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import __version__
from .runtime.discovery import ensure_perl_on_process_path, locate_perl
from .runtime.origin import inspect_runtime_origin
from .runtime.resources import ResourceLocationError, locate_bundle_root, packaged_data_root

CORE_SKILLS = (
    "qimen-router", "qimen-selection", "qimen-analysis", "qimen-insight", "qimen-modeling",
    "qimen-experiment", "qimen-figure", "qimen-review", "qimen-argument", "qimen-trust",
    "qimen-coach", "qimen-delivery", "qimen-typesetter",
)
RUNTIME_SCRIPTS: tuple[str, ...] = ()
FORBIDDEN_PATHS: tuple[str, ...] = ()
_ACCESS_MARKERS = ("access is denied", "permission denied", "operation not permitted", "winerror 5", "errno 13", "sandbox")


def _finding(fid: str, severity: str, component: str, evidence: str, remedy: str) -> dict[str, str]:
    return {"id": fid, "severity": severity, "component": component, "evidence": evidence, "remedy": remedy}


def _probe_status(payload: object) -> str:
    txt = str(payload).lower()
    if getattr(payload, "winerror", None) == 5 or getattr(payload, "errno", None) in {5, 13} or any(m in txt for m in _ACCESS_MARKERS):
        return "ACCESS_DENIED" if "sandbox" not in txt else "PROBE_BLOCKED"
    if isinstance(payload, subprocess.TimeoutExpired) or "timed out" in txt:
        return "PROBE_BLOCKED"
    if isinstance(payload, FileNotFoundError) or "no module named" in txt or "the system cannot find" in txt:
        return "NOT_FOUND"
    return "EXECUTION_FAILED"


def _probe_import(name: str) -> dict[str, str | bool]:
    dist = {"sklearn": "scikit-learn", "PIL": "Pillow", "docx": "python-docx", "pymupdf": "PyMuPDF"}.get(name, name)
    mod = {"statsmodels": "statsmodels.api", "scipy": "scipy.optimize", "matplotlib": "matplotlib.pyplot", "PIL": "PIL.Image"}.get(name, name)
    code = f"import importlib, importlib.metadata; importlib.import_module({mod!r}); print(importlib.metadata.version({dist!r}))"
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=15)
    except Exception as exc:
        st = _probe_status(exc)
        return {"available": False, "status": st, "version": "", "detail": str(exc)}
    if p.returncode == 0:
        return {"available": True, "status": "PASS", "version": p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "ok", "detail": ""}
    err = (p.stderr or p.stdout or "").strip()
    return {"available": False, "status": _probe_status(err), "version": "", "detail": err[:240]}


def _probe_tool(name: str) -> dict[str, Any]:
    path = shutil.which(name)
    if not path and name == "perl":
        loc = locate_perl()
        path = str(loc.executable) if loc.executable else None
    if not path:
        return {"available": False, "status": "NOT_FOUND", "path": None, "detail": f"{name} not found on PATH"}
    try:
        r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
        line = (r.stdout or r.stderr or "").strip().splitlines()[:1]
        return {"available": True, "status": "PASS", "path": path, "detail": line[0][:160] if line else "ok"}
    except Exception as exc:
        return {"available": False, "status": _probe_status(exc), "path": path, "detail": str(exc)}


def _probe_default_python_shadow(bundle: Path | None) -> dict[str, Any]:
    default_py = shutil.which("python") or shutil.which("python3")
    if not default_py or Path(default_py).resolve() == Path(sys.executable).resolve():
        return {"checked": False, "status": "SAME_OR_NONE", "default_python": default_py}
    try:
        r = subprocess.run([default_py, "-c", "import cumcm_lab, pathlib; print(pathlib.Path(cumcm_lab.__file__).resolve())"], capture_output=True, text=True, timeout=10)
    except Exception as exc:
        return {"checked": True, "status": _probe_status(exc), "default_python": default_py, "detail": str(exc)}
    if r.returncode != 0 or not r.stdout.strip():
        return {"checked": True, "status": "NOT_INSTALLED_IN_DEFAULT", "default_python": default_py}
    mod_p = Path(r.stdout.strip().splitlines()[-1]).resolve()
    if bundle and mod_p.is_relative_to(bundle.resolve()):
        return {"checked": True, "status": "PASS", "default_python": default_py, "default_module": str(mod_p)}
    return {"checked": True, "status": "SHADOWED_BY_OTHER_INSTALL", "default_python": default_py, "default_module": str(mod_p), "hint": "Use qimen from the current bundle .venv."}


def _validate_schemas(sdir: Path, base: Path) -> list[dict[str, str]]:
    if not sdir.is_dir():
        return [_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "core", "schemas", "restore schemas")]
    jfs = sorted(sdir.glob("*.json"))
    if not jfs:
        return [_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "validation", "schemas/*.json", "restore schemas")]
    fnds = []
    for p in jfs:
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            fnds.append(_finding("SCHEMA_UNREADABLE", "BLOCK", "validation", p.relative_to(base).as_posix(), str(exc)))
    return fnds


def _bundle_findings(root: Path) -> list[dict[str, str]]:
    fnds: list[dict[str, str]] = []
    for req in ("AGENTS.md", "pyproject.toml", "references", "schemas", "src/cumcm_lab"):
        if not (root / req).exists():
            fnds.append(_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "core", req, "restore required resource"))
    fnds.extend(_validate_schemas(root / "schemas", root))
    for sk in CORE_SKILLS:
        sf = root / ".agents" / "skills" / sk / "SKILL.md"
        if not sf.is_file():
            fnds.append(_finding("CORE_SKILL_MISSING", "BLOCK", "core", sk, "restore skill SKILL.md"))
        else:
            txt = sf.read_text(encoding="utf-8")
            if not txt.startswith("---\n") or f"name: {sk}" not in txt.split("---", 2)[1]:
                fnds.append(_finding("SKILL_FRONTMATTER_INVALID", "BLOCK", "core", sk, "repair skill frontmatter"))
    return fnds


def run_doctor(root: Path | None = None) -> dict[str, Any]:
    bundle: Path | None
    mode = "bundle"
    if root is not None:
        bundle = locate_bundle_root(root)
    else:
        try:
            bundle = locate_bundle_root()
        except ResourceLocationError:
            bundle, mode = None, "wheel"
    imp_names = ("jsonschema", "numpy", "pandas", "scipy", "sklearn", "statsmodels", "matplotlib", "PIL", "sympy", "networkx", "openpyxl", "docx", "pymupdf")
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {n: pool.submit(_probe_import, n) for n in imp_names}
        findings = _bundle_findings(bundle) if bundle else (_validate_schemas(packaged_data_root() / "schemas", packaged_data_root()) if packaged_data_root().is_dir() else [_finding("PACKAGED_DATA_MISSING", "BLOCK", "core", str(packaged_data_root()), "reinstall QIMEN wheel or set QIMEN_BUNDLE_ROOT")])
        imports = {n: futs[n].result() for n in imp_names}
    ensure_perl_on_process_path()
    tools = {"matlab": "matlab", "latex": "xelatex", "latexmk": "latexmk", "perl": "perl", "libreoffice": "soffice" if shutil.which("soffice") else "libreoffice", "typst": "typst", "drawio": "drawio" if shutil.which("drawio") else "draw.io"}
    with ThreadPoolExecutor(max_workers=len(tools)) as pool:
        tfuts = {k: pool.submit(_probe_tool, exe) for k, exe in tools.items()}
        tprobes = {k: tfuts[k].result() for k in tools}
    core_blk = any(i["severity"] == "BLOCK" and i["component"] == "core" for i in findings)
    val_blk = core_blk or any(i["severity"] == "BLOCK" and i["component"] == "validation" for i in findings)
    mod_ok = all(bool(imports[n]["available"]) for n in ("numpy", "pandas", "scipy", "sklearn", "statsmodels", "sympy", "networkx"))
    fig_ok = all(bool(imports[n]["available"]) for n in ("matplotlib", "PIL"))
    pub_ok = bool(imports["docx"]["available"] and tprobes["latex"]["available"] and tprobes["latexmk"]["available"] and tprobes["perl"]["available"])
    origin = inspect_runtime_origin(bundle)
    origin["default_python_shadow"] = _probe_default_python_shadow(bundle)
    if origin["contaminated"]:
        findings.append(_finding("ENVIRONMENT_CONTAMINATION", "BLOCK", "runtime", str(origin.get("module")), origin["detail"]))
        core_blk = True
    return {
        "CORE_READY": "BLOCKED" if core_blk or not imports["jsonschema"]["available"] else "PASS",
        "MODELING_READY": "PASS" if mod_ok else "PARTIAL", "VALIDATION_READY": "BLOCKED" if val_blk else "PASS",
        "FIGURE_READY": "PASS" if fig_ok else "PARTIAL", "PUBLICATION_READY": "PASS" if pub_ok else "PARTIAL",
        "QIMEN_RUNTIME_ORIGIN": "PASS" if origin["ok"] else "FAIL", "install_mode": mode,
        "bundle_root": str(bundle) if bundle else None, "package_version": __version__,
        "python_version": sys.version.split()[0],
        "core_skill_count": sum((bundle / ".agents/skills" / s / "SKILL.md").is_file() for s in CORE_SKILLS) if bundle else 0,
        "optional_tools": {k: bool(v["available"]) for k, v in tprobes.items()},
        "tool_probes": tprobes, "imports": imports, "runtime_origin": origin, "findings": findings,
    }


def _format_json_output(report: dict[str, Any], *, encoding: str | None = None) -> str:
    enc = (encoding or getattr(sys.stdout, "encoding", None) or "utf-8").lower()
    return json.dumps(report, indent=2, ensure_ascii=("utf-8" not in enc and "utf8" not in enc))


def _safe_print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", errors="replace").decode("ascii"))


def main(argv: list[str] | None = None, *, runner: Any | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="qimen doctor", description=__doc__)
    p.add_argument("--bundle-root", type=Path, default=None)
    p.add_argument("--output", type=Path, default=None)
    p.add_argument("--json", action="store_true", dest="as_json", help="Emit full readiness report as JSON")
    p.add_argument("--strict", action="store_true", help="Require all readiness gates PASS with zero findings")
    args = p.parse_args(argv)
    report = (runner or run_doctor)(args.bundle_root)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    keys = ("CORE_READY", "MODELING_READY", "VALIDATION_READY", "FIGURE_READY", "PUBLICATION_READY", "QIMEN_RUNTIME_ORIGIN")
    if args.as_json:
        _safe_print(_format_json_output(report))
    else:
        for k in keys:
            _safe_print(f"{k} = {report.get(k)}")
        shadow = (report.get("runtime_origin") or {}).get("default_python_shadow") or {}
        if shadow.get("status") == "SHADOWED_BY_OTHER_INSTALL":
            _safe_print(f"DEFAULT_PYTHON_SHADOW = WARN ({shadow.get('default_module')})")
        _safe_print(f"FINDINGS = {len(report.get('findings') or ())}")
    if args.strict:
        return 0 if (all(report.get(k) == "PASS" for k in keys) and not report.get("findings")) else 1
    core_ok = report["CORE_READY"] == "PASS" and report["VALIDATION_READY"] == "PASS" and report.get("QIMEN_RUNTIME_ORIGIN") != "FAIL"
    return 0 if core_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
