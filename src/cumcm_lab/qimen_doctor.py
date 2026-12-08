"""Read-only readiness doctor for source checkouts, portable bundles, and wheel installs."""

from __future__ import annotations

import argparse
import importlib
import importlib.util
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
from .core.io import file_hash as _sha256
from .runtime.discovery import ensure_perl_on_process_path, locate_perl
from .runtime.origin import inspect_runtime_origin
from .runtime.resources import (
    ResourceLocationError,
    locate_bundle_root,
    packaged_data_root,
)

CORE_SKILLS = (
    "qimen-router",
    "qimen-selection",
    "qimen-analysis",
    "qimen-insight",
    "qimen-modeling",
    "qimen-experiment",
    "qimen-figure",
    "qimen-review",
    "qimen-argument",
    "qimen-trust",
    "qimen-coach",
    "qimen-delivery",
    "qimen-typesetter",
)
RUNTIME_SCRIPTS = (
    "init_project.py",
    "validate_state.py",
    "validate_results.py",
    "validate_artifacts.py",
    "plan_figures.py",
    "validate_figure_spec.py",
    "render_figure_template.py",
)
FORBIDDEN_PATHS: tuple[str, ...] = ()

BUNDLE_REF = re.compile(r"<BUNDLE_ROOT>/([A-Za-z0-9_.\-/]+)")
MARKDOWN_LINK = re.compile(r"\]\(([^)]+)\)")
OPTIONAL_RESOURCE_PREFIXES = ("knowledge/cumcm-history/index",)
INSTALLER_GENERATED_RESOURCES = {"qimen-local.cmd", "runtime-local.json", ".venv/Scripts/python.exe"}

_ACCESS_MARKERS = (
    "access is denied",
    "permission denied",
    "operation not permitted",
    "winerror 5",
    "errno 13",
    "sandbox denied",
    "sandbox",
)


def _finding(
    finding_id: str,
    severity: str,
    component: str,
    evidence: str,
    remedy: str,
) -> dict[str, str]:
    return {
        "id": finding_id,
        "severity": severity,
        "component": component,
        "evidence": evidence,
        "remedy": remedy,
    }


def _probe_status_from_failure(payload: object) -> str:
    text = str(payload).lower()
    winerror = getattr(payload, "winerror", None)
    errno = getattr(payload, "errno", None)
    if winerror == 5 or errno in {5, 13}:
        return "ACCESS_DENIED"
    if "sandbox" in text:
        return "PROBE_BLOCKED"
    if any(marker in text for marker in _ACCESS_MARKERS):
        return "ACCESS_DENIED"
    if isinstance(payload, subprocess.TimeoutExpired) or "timed out" in text:
        return "PROBE_BLOCKED"
    if isinstance(payload, FileNotFoundError) or "the system cannot find" in text:
        return "NOT_FOUND"
    if "no module named" in text or "modulenotfounderror" in text:
        return "NOT_FOUND"
    return "EXECUTION_FAILED"


def _probe_import(name: str) -> dict[str, str | bool]:
    distribution = {"sklearn": "scikit-learn", "PIL": "Pillow", "docx": "python-docx"}.get(name, name)
    module = {
        "statsmodels": "statsmodels.api",
        "scipy": "scipy.optimize",
        "matplotlib": "matplotlib.pyplot",
        "PIL": "PIL.Image",
    }.get(name, name)
    code = (
        f"import importlib, importlib.metadata; "
        f"importlib.import_module({module!r}); "
        f"print(importlib.metadata.version({distribution!r}))"
    )
    try:
        probe = subprocess.run(
            [sys.executable, "-I", "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        status = _probe_status_from_failure(exc)
        return {"available": False, "status": status, "detail": str(exc)}
    if probe.returncode:
        blob = ((probe.stderr or "") + "\n" + (probe.stdout or "")).strip()
        status = _probe_status_from_failure(blob)
        return {
            "available": False,
            "status": status,
            "detail": f"Import failed (exit {probe.returncode}): {blob[-700:]}",
        }
    return {"available": True, "status": "FOUND", "detail": probe.stdout.strip()}


def _probe_tool(name: str) -> dict[str, Any]:
    located = shutil.which(name)
    path = Path(located).resolve() if located else None
    if name == "perl" and path is None:
        resolution = locate_perl()
        path = resolution.executable
        if path is not None:
            ensure_perl_on_process_path()
    if path is None:
        return {
            "available": False,
            "status": "NOT_FOUND",
            "path": None,
            "detail": f"{name} not found on PATH or known locations",
        }
    try:
        probe = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        status = _probe_status_from_failure(exc)
        return {
            "available": False,
            "status": status,
            "path": str(path),
            "detail": str(exc),
        }
    output = ((probe.stdout or "") + "\n" + (probe.stderr or "")).strip()
    if probe.returncode == 0 or (name == "latexmk" and "Latexmk" in output):
        return {
            "available": True,
            "status": "FOUND",
            "path": str(path),
            "detail": output[:400],
        }
    status = _probe_status_from_failure(output)
    if status == "NOT_FOUND":
        status = "EXECUTION_FAILED"
    return {
        "available": False,
        "status": status,
        "path": str(path),
        "detail": output[-700:],
    }


def _skill_findings(root: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for skill in CORE_SKILLS:
        skill_root = root / ".agents" / "skills" / skill
        skill_file = skill_root / "SKILL.md"
        if not skill_file.is_file():
            findings.append(_finding("CORE_SKILL_MISSING", "BLOCK", "core", skill, "restore allowlisted Skill"))
            continue
        text = skill_file.read_text(encoding="utf-8")
        if not text.startswith("---\n") or f"name: {skill}" not in text.split("---", 2)[1]:
            findings.append(_finding("SKILL_FRONTMATTER_INVALID", "BLOCK", "core", skill, "repair Skill metadata"))
        if "../../../" in text or "python scripts/" in text:
            findings.append(_finding("SKILL_PATH_NOT_PORTABLE", "BLOCK", "core", skill, "use explicit BUNDLE_ROOT"))
        for relative in BUNDLE_REF.findall(text):
            normalized = relative.rstrip(".,;:)")
            if normalized in INSTALLER_GENERATED_RESOURCES or any(
                normalized.startswith(prefix) for prefix in OPTIONAL_RESOURCE_PREFIXES
            ):
                continue
            if not (root / Path(normalized)).exists():
                findings.append(
                    _finding(
                        "BUNDLE_REFERENCE_MISSING",
                        "BLOCK",
                        "core",
                        f"{skill}:{normalized}",
                        "add target to profile or correct reference",
                    )
                )
        for target in MARKDOWN_LINK.findall(text):
            if target.startswith(("http://", "https://", "#", "<")):
                continue
            target_path = target.split("#", 1)[0]
            if target_path and not (skill_root / target_path).resolve().is_file():
                findings.append(
                    _finding(
                        "LOCAL_SKILL_REFERENCE_MISSING",
                        "BLOCK",
                        "core",
                        f"{skill}:{target_path}",
                        "restore local Skill reference",
                    )
                )
    return findings


def _validate_schemas_dir(schemas_dir: Path, base: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if not schemas_dir.is_dir():
        findings.append(_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "core", "schemas", "restore schemas"))
        return findings
    json_files = sorted(schemas_dir.glob("*.json"))
    if not json_files:
        findings.append(_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "validation", "schemas/*.json", "restore schemas"))
        return findings
    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            findings.append(_finding("SCHEMA_UNREADABLE", "BLOCK", "validation", path.relative_to(base).as_posix(), str(exc)))
    return findings


def _resource_findings(root: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for required in ("AGENTS.md", "pyproject.toml", "config", "references", "schemas", "templates", "src/cumcm_lab"):
        if not (root / required).exists():
            findings.append(_finding("REQUIRED_RESOURCE_MISSING", "BLOCK", "core", required, "restore allowlisted resource"))
    findings.extend(_validate_schemas_dir(root / "schemas", root))
    for script in RUNTIME_SCRIPTS:
        if not (root / "scripts" / script).is_file():
            findings.append(_finding("RUNTIME_SCRIPT_MISSING", "BLOCK", "validation", script, "restore runtime script"))
    return findings


def _load_audit_source(root: Path):
    audit_path = root / "scripts" / "public_audit.py"
    if not audit_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_qimen_doctor_public_audit", audit_path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, "audit_source", None)


def _boundary_findings(root: Path) -> tuple[list[dict[str, str]], int]:
    findings: list[dict[str, str]] = []
    for relative in FORBIDDEN_PATHS:
        if (root / relative).exists():
            findings.append(
                _finding("FORBIDDEN_CONTENT_PRESENT", "BLOCK", "boundary", relative, "remove from allowlist and rebuild")
            )
    leakage_count = 0
    audit_fn = _load_audit_source(root)
    if audit_fn is None:
        return findings, leakage_count
    installer_local_files = {"runtime-local.json", "qimen-local.cmd", "thesis-local.cmd"}
    for issue in audit_fn(root):
        if issue["id"] == "PERSONAL_PATH" and issue["path"] in installer_local_files:
            continue
        findings.append(
            _finding(issue["id"], "BLOCK", "boundary", issue["path"], "repair the source or rebuild the archive")
        )
        if issue["id"] == "PERSONAL_PATH":
            leakage_count += 1
    return findings, leakage_count


def _manifest_findings(root: Path) -> list[dict[str, str]]:
    manifest_path = root / "MANIFEST.json"
    canonical_path = root / "CANONICAL_MANIFEST.json"
    if not manifest_path.is_file() and not canonical_path.is_file():
        return [_finding("MANIFEST_MISSING", "WARN", "core", "source checkout", "build a portable candidate")]
    findings: list[dict[str, str]] = []
    pkg_version = getattr(sys.modules.get("cumcm_lab"), "__version__", __version__)
    is_git_checkout = (root / ".git").exists()
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return [_finding("MANIFEST_INVALID", "BLOCK", "core", "MANIFEST.json", str(exc))]
        version_path = root / "VERSION"
        version = version_path.read_text(encoding="utf-8").strip() if version_path.is_file() else ""
        if version != str(manifest.get("package_version", "")) or version != pkg_version:
            findings.append(
                _finding(
                    "VERSION_MISMATCH",
                    "BLOCK",
                    "core",
                    f"VERSION={version!r}; package={pkg_version!r}",
                    "rebuild from one version source",
                )
            )
        hash_severity = "BLOCK"
    else:
        try:
            manifest = json.loads(canonical_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return [_finding("MANIFEST_INVALID", "BLOCK", "core", "CANONICAL_MANIFEST.json", str(exc))]
        c_version = str(manifest.get("version", ""))
        if c_version != pkg_version:
            sev = "WARN" if is_git_checkout else "BLOCK"
            findings.append(
                _finding(
                    "VERSION_MISMATCH",
                    sev,
                    "core",
                    f"CANONICAL_MANIFEST={c_version!r}; package={pkg_version!r}",
                    "run scripts/canonical_manifest.py or rebuild candidate",
                )
            )
        hash_severity = "WARN" if is_git_checkout else "BLOCK"
    for record in manifest.get("files", []):
        relative = str(record.get("path", ""))
        path = root / relative
        if not path.is_file() or _sha256(path) != record.get("sha256"):
            findings.append(
                _finding(
                    "MANIFEST_HASH_MISMATCH",
                    hash_severity,
                    "core",
                    relative,
                    "run scripts/canonical_manifest.py or rebuild candidate",
                )
            )
    return findings


def _optional_install_hints(tool_probes: dict[str, dict[str, Any]]) -> dict[str, str]:
    hints: dict[str, str] = {}
    if not tool_probes["typst"]["available"]:
        if sys.platform == "darwin":
            hints["typst"] = "brew install typst"
        elif os.name == "nt":
            hints["typst"] = "winget install Typst.Typst"
        else:
            hints["typst"] = "cargo install --locked typst-cli (or download release binary from typst/typst)"
    if not tool_probes["drawio"]["available"]:
        if sys.platform == "darwin":
            hints["drawio"] = "brew install --cask drawio"
        elif os.name == "nt":
            hints["drawio"] = "winget install JGraph.Draw"
        else:
            hints["drawio"] = "Install draw.io desktop package from https://www.drawio.com"
    return hints


def _probe_default_python_shadow(bundle: Path | None) -> dict[str, Any]:
    """Detect whether the current Python resolves cumcm_lab elsewhere when PYTHONPATH is unset."""
    clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
    cwd = str(bundle) if bundle is not None else None
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import importlib.util; s = importlib.util.find_spec('cumcm_lab'); print(s.origin if s else '')",
            ],
            cwd=cwd,
            env=clean_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        raw = proc.stdout.strip()
    except Exception as exc:
        return {"shadowed": False, "default_module": None, "status": "PROBE_ERROR", "detail": str(exc)}
    if not raw:
        return {"shadowed": False, "default_module": None, "status": "NOT_INSTALLED_GLOBALLY"}
    resolved = Path(raw).resolve()
    if bundle is None:
        return {"shadowed": False, "default_module": str(resolved), "status": "WHEEL_INSTALL"}
    bundle_resolved = bundle.resolve()
    in_bundle = False
    for allowed in (bundle_resolved, bundle_resolved / "src", bundle_resolved / ".venv"):
        try:
            resolved.relative_to(allowed)
            in_bundle = True
            break
        except ValueError:
            continue
    if in_bundle:
        return {"shadowed": False, "default_module": str(resolved), "status": "MATCHES_BUNDLE"}
    hint = (
        "Without PYTHONPATH, this Python imports cumcm_lab from another path; use this bundle's .venv or set PYTHONPATH=<bundle>/src."
    )
    return {
        "shadowed": True,
        "default_module": str(resolved),
        "status": "SHADOWED_BY_OTHER_INSTALL",
        "hint": hint,
    }


def run_doctor(root: Path | None = None) -> dict[str, Any]:
    """Run read-only environment, dependency, schema, and bundle integrity probes."""
    bundle: Path | None
    install_mode = "bundle"
    if root is not None:
        bundle = locate_bundle_root(root)
    else:
        try:
            bundle = locate_bundle_root()
        except ResourceLocationError:
            bundle = None
            install_mode = "wheel"

    import_names = (
        "jsonschema", "numpy", "pandas", "scipy", "sklearn", "statsmodels",
        "matplotlib", "PIL", "sympy", "networkx", "openpyxl", "docx",
    )
    with ThreadPoolExecutor(max_workers=min(8, len(import_names))) as pool:
        import_futures = {name: pool.submit(_probe_import, name) for name in import_names}
        if bundle is not None:
            findings = _skill_findings(bundle)
            findings.extend(_resource_findings(bundle))
            boundary, leakage_count = _boundary_findings(bundle)
            findings.extend(boundary)
            findings.extend(_manifest_findings(bundle))
        else:
            pkg_data = packaged_data_root()
            findings = _validate_schemas_dir(pkg_data / "schemas", pkg_data) if pkg_data.is_dir() else [
                _finding(
                    "PACKAGED_DATA_MISSING",
                    "BLOCK",
                    "core",
                    str(pkg_data),
                    "reinstall the QIMEN wheel or set QIMEN_BUNDLE_ROOT to a source checkout",
                )
            ]
            leakage_count = 0
        imports: dict[str, dict[str, str | bool]] = {name: import_futures[name].result() for name in import_names}

    for name in import_names:
        status = str(imports[name]["status"])
        if status in {"ACCESS_DENIED", "PROBE_BLOCKED"}:
            findings.append(
                _finding(
                    status,
                    "WARN",
                    "runtime",
                    name,
                    "probe was blocked; this is not evidence that the software is missing",
                )
            )
        elif status == "EXECUTION_FAILED":
            findings.append(_finding("EXECUTION_FAILED", "WARN", "runtime", name, str(imports[name]["detail"])))

    core_blocked = any(item["severity"] == "BLOCK" and item["component"] in {"core", "boundary"} for item in findings)
    validation_blocked = core_blocked or any(
        item["severity"] == "BLOCK" and item["component"] == "validation" for item in findings
    )
    modeling_core = ("numpy", "pandas", "scipy", "sklearn", "statsmodels", "sympy", "networkx")
    modeling_ready = all(bool(imports[name]["available"]) for name in modeling_core)
    if not imports["openpyxl"]["available"] and str(imports["openpyxl"]["status"]) == "NOT_FOUND":
        imports["openpyxl"]["status"] = "OPTIONAL_MISSING"
    figure_ready = all(bool(imports[name]["available"]) for name in ("matplotlib", "PIL"))

    ensure_perl_on_process_path()
    tool_executables = {
        "matlab": "matlab",
        "latex": "xelatex",
        "latexmk": "latexmk",
        "perl": "perl",
        "libreoffice": "soffice" if shutil.which("soffice") else "libreoffice",
        "typst": "typst",
        "drawio": "drawio" if shutil.which("drawio") else "draw.io",
    }
    with ThreadPoolExecutor(max_workers=len(tool_executables)) as pool:
        tool_futures = {key: pool.submit(_probe_tool, exe) for key, exe in tool_executables.items()}
        tool_probes = {key: tool_futures[key].result() for key in tool_executables}
    for tool_name, probe in tool_probes.items():
        status = str(probe["status"])
        if status in {"ACCESS_DENIED", "PROBE_BLOCKED"}:
            findings.append(
                _finding(
                    status,
                    "WARN",
                    "runtime",
                    tool_name,
                    "probe was blocked; this is not evidence that the software is missing",
                )
            )

    optional_install_hints = _optional_install_hints(tool_probes)
    publication_python = bool(imports["docx"]["available"])
    if bundle is not None:
        paper_backend = (bundle / ".agents" / "skills" / "qimen-delivery").is_dir()
        has_typesetter = (bundle / ".agents/skills/qimen-typesetter/SKILL.md").is_file()
        core_skill_count = sum((bundle / ".agents" / "skills" / skill / "SKILL.md").is_file() for skill in CORE_SKILLS)
    else:
        pkg_templates = packaged_data_root() / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates"
        paper_backend = True
        has_typesetter = pkg_templates.is_dir()
        core_skill_count = 0

    publication_ready = (
        publication_python
        and bool(tool_probes["latex"]["available"])
        and bool(tool_probes["latexmk"]["available"])
        and bool(tool_probes["perl"]["available"])
        and paper_backend
        and has_typesetter
    )
    result: dict[str, Any] = {
        "CORE_READY": "BLOCKED" if core_blocked or not imports["jsonschema"]["available"] else "PASS",
        "MODELING_READY": "PASS" if modeling_ready else "PARTIAL",
        "VALIDATION_READY": "BLOCKED" if validation_blocked else "PASS",
        "FIGURE_READY": "PASS" if figure_ready else "PARTIAL",
        "PUBLICATION_READY": "PASS" if publication_ready else "PARTIAL",
        "install_mode": install_mode,
        "bundle_root": str(bundle) if bundle is not None else None,
        "package_version": __version__,
        "python_version": sys.version.split()[0],
        "core_skill_count": core_skill_count,
        "absolute_runtime_path_count": leakage_count,
        "forbidden_third_party_file_count": sum(item["id"] == "FORBIDDEN_CONTENT_PRESENT" for item in findings),
        "optional_tools": {
            "matlab": bool(tool_probes["matlab"]["available"]),
            "latex": bool(tool_probes["latex"]["available"]),
            "latexmk": bool(tool_probes["latexmk"]["available"]),
            "perl": bool(tool_probes["perl"]["available"]),
            "libreoffice": bool(tool_probes["libreoffice"]["available"]),
            "typst": bool(tool_probes["typst"]["available"]),
            "drawio": bool(tool_probes["drawio"]["available"]),
            "paper_delivery_adapter": paper_backend,
        },
        "optional_install_hints": optional_install_hints,
        "tool_probes": tool_probes,
        "imports": imports,
        "findings": findings,
    }
    origin = inspect_runtime_origin(bundle)
    origin["default_python_shadow"] = _probe_default_python_shadow(bundle)
    result["QIMEN_RUNTIME_ORIGIN"] = "PASS" if origin["ok"] else "FAIL"
    result["runtime_origin"] = origin
    if origin["contaminated"]:
        findings.append(
            _finding(
                "ENVIRONMENT_CONTAMINATION",
                "BLOCK",
                "runtime",
                str(origin.get("module")),
                origin["detail"],
            )
        )
        result["findings"] = findings
        result["CORE_READY"] = "BLOCKED"
        result["QIMEN_RUNTIME_ORIGIN"] = "FAIL"
    return result


def _is_utf8_encoding(encoding: str | None) -> bool:
    normalized = (encoding or "").strip().lower().replace("_", "-")
    return normalized in {"utf-8", "utf8", "utf-8-sig"}


def _configure_stdio() -> str:
    """Safely configure stdout/stderr to avoid Windows narrow-codepage crashes."""
    original_stdout_encoding = str(getattr(sys.stdout, "encoding", "") or "")
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, TypeError, ValueError):
                pass
    return original_stdout_encoding


def _format_json_output(
    result: dict[str, Any],
    *,
    original_encoding: str | None = None,
) -> str:
    ensure_ascii = not _is_utf8_encoding(original_encoding)
    return json.dumps(result, ensure_ascii=ensure_ascii, indent=2)


def _safe_print(
    text: str,
    *,
    stream: Any | None = None,
    fallback_json: dict[str, Any] | None = None,
) -> None:
    target = sys.stdout if stream is None else stream
    try:
        target.write(text + "\n")
    except UnicodeEncodeError:
        if fallback_json is not None:
            safe_text = json.dumps(fallback_json, ensure_ascii=True, indent=2)
        else:
            enc = getattr(target, "encoding", None) or "ascii"
            safe_text = text.encode(enc, errors="replace").decode(enc, errors="replace")
        target.write(safe_text + "\n")


def main(argv: list[str] | None = None, *, runner: Any | None = None) -> int:
    original_encoding = _configure_stdio()
    parser = argparse.ArgumentParser(prog="qimen doctor", description="Check QIMEN runtime readiness")
    parser.add_argument("--bundle-root", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Require modeling, figures and complete publication tools as well",
    )
    args = parser.parse_args(argv)
    effective_runner = run_doctor if runner is None else runner
    result = effective_runner(args.bundle_root)
    if args.json:
        payload = _format_json_output(result, original_encoding=original_encoding)
        _safe_print(payload, fallback_json=result)
    else:
        for key in (
            "CORE_READY",
            "MODELING_READY",
            "VALIDATION_READY",
            "FIGURE_READY",
            "PUBLICATION_READY",
            "QIMEN_RUNTIME_ORIGIN",
        ):
            _safe_print(f"{key} = {result.get(key)}")
        shadow = (result.get("runtime_origin") or {}).get("default_python_shadow") or {}
        if shadow.get("shadowed"):
            _safe_print(f"DEFAULT_PYTHON_SHADOW = WARN ({shadow.get('default_module')})")
        _safe_print(f"FINDINGS = {len(result['findings'])}")
    core_failed = (
        result["CORE_READY"] != "PASS"
        or result["VALIDATION_READY"] != "PASS"
        or result.get("QIMEN_RUNTIME_ORIGIN") == "FAIL"
    )
    if args.strict:
        required = (
            "CORE_READY",
            "MODELING_READY",
            "VALIDATION_READY",
            "FIGURE_READY",
            "PUBLICATION_READY",
            "QIMEN_RUNTIME_ORIGIN",
        )
        if any(result.get(key) != "PASS" for key in required):
            return 1
        return 0
    return 1 if core_failed else 0
