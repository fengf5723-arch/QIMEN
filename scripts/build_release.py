"""Allowlist-first builder for portable CUMCM Research Agent candidates."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
try:
    import tomllib
except ImportError:
    import tomli as tomllib
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.build_release
    from scripts._bootstrap import bootstrap_bundle


SOURCE_ROOT = bootstrap_bundle(__file__)
BUILDER_VERSION = "1.0.0"
PROFILE_ROOT = SOURCE_ROOT / "release" / "profiles"
SKIP_NAMES = {"__pycache__", ".DS_Store", ".venv", "venv", ".git", ".pytest_cache", ".ruff_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log"}
FORBIDDEN_PREFIXES = (
    "references/external-math-knowledge",
    "work/",
    "workspace/",
    "reports/",
    ".git/",
)
TEXT_SUFFIXES = {".py", ".md", ".json", ".yaml", ".yml", ".toml", ".cff", ".txt", ".csv", ".ps1"}
MACHINE_PATH = re.compile(r"(?i)(?:[a-z]:\\users\\[^\\\s]+\\|/home/[^/\s]+/)")
SECRET_PATTERNS = {
    "PRIVATE_KEY": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "AWS_ACCESS_KEY": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GITHUB_TOKEN": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "OPENAI_KEY": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
}


class BuildError(RuntimeError):
    """Fail-closed release build error."""


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise BuildError(f"Expected JSON object: {path}")
    return value


def _load_profile(name: str, stack: tuple[str, ...] = ()) -> dict[str, Any]:
    if name in stack:
        raise BuildError(f"Profile inheritance cycle: {' -> '.join((*stack, name))}")
    path = PROFILE_ROOT / f"{name}.json"
    if not path.is_file():
        raise BuildError(f"Unknown release profile: {name}")
    profile = _read_json(path)
    if profile.get("schema_version") != 1 or profile.get("profile") != name:
        raise BuildError(f"Invalid profile metadata: {path}")
    parent_name = profile.get("extends")
    if not parent_name:
        return profile
    parent = _load_profile(str(parent_name), (*stack, name))
    merged = dict(parent)
    merged.update({key: value for key, value in profile.items() if key not in {"include", "optional_components"}})
    merged["include"] = [*parent.get("include", []), *profile.get("include", [])]
    merged["optional_components"] = {
        **parent.get("optional_components", {}),
        **profile.get("optional_components", {}),
    }
    return merged


def _safe_relative(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise BuildError(f"Unsafe profile path: {value}")
    return path


def _inside(candidate: Path, parent: Path) -> bool:
    try:
        candidate.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _safe_remove_staging(candidate: Path, staging_root: Path) -> None:
    resolved_candidate = candidate.resolve()
    resolved_root = staging_root.resolve()
    if resolved_candidate == resolved_root or not _inside(resolved_candidate, resolved_root):
        raise BuildError(f"REFUSE_DELETE: {resolved_candidate}")
    if candidate.is_symlink():
        raise BuildError(f"REFUSE_DELETE_SYMLINK: {candidate}")
    if candidate.exists():
        shutil.rmtree(candidate)


def _skip(path: Path) -> bool:
    return any(part in SKIP_NAMES or part.endswith(".egg-info") for part in path.parts) or path.suffix.lower() in SKIP_SUFFIXES


def _source_files(source: Path) -> Iterable[Path]:
    if source.is_symlink():
        raise BuildError(f"Symlink source is forbidden: {source}")
    if source.is_file():
        if not _skip(source):
            yield source
        return
    if not source.is_dir():
        raise BuildError(f"Allowlisted source is missing: {source.relative_to(SOURCE_ROOT)}")
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise BuildError(f"Symlink source is forbidden: {path}")
        if path.is_file() and not _skip(path):
            yield path


def _git_snapshot() -> tuple[str | None, str | None, bool, set[str]]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(SOURCE_ROOT), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    branch = run("branch", "--show-current")
    head = run("rev-parse", "HEAD")
    status = run("status", "--porcelain=v1", "--untracked-files=normal")
    tracked = run("ls-files", "-z")
    tracked_paths = set(tracked.stdout.split("\0")) if tracked.returncode == 0 else set()
    return (
        branch.stdout.strip() or None,
        head.stdout.strip() or None,
        bool(status.stdout) if status.returncode == 0 else True,
        tracked_paths,
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_allowlist(
    profile: dict[str, Any],
    staging: Path,
    tracked: set[str],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    occupied: set[str] = set()
    for entry in profile.get("include", []):
        if not isinstance(entry, dict) or "source" not in entry:
            raise BuildError("Every include entry must be an object with source")
        source_relative = _safe_relative(str(entry["source"]))
        source = (SOURCE_ROOT / source_relative).resolve()
        if not _inside(source, SOURCE_ROOT):
            raise BuildError(f"Source escapes repository: {source_relative}")
        target_base = _safe_relative(str(entry.get("target", source_relative.as_posix())))
        classification = str(entry.get("classification", "unclassified"))
        is_directory = source.is_dir()
        for file_path in _source_files(source):
            nested = file_path.relative_to(source) if is_directory else Path()
            target_relative = target_base / nested if is_directory else target_base
            target_posix = target_relative.as_posix()
            if target_posix in occupied:
                raise BuildError(f"Duplicate release target: {target_posix}")
            if any(target_posix == prefix.rstrip("/") or target_posix.startswith(prefix) for prefix in FORBIDDEN_PREFIXES):
                raise BuildError(f"Forbidden path in allowlist: {target_posix}")
            occupied.add(target_posix)
            target = staging / target_relative
            if not _inside(target, staging):
                raise BuildError(f"Target escapes staging: {target_relative}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, target)
            source_posix = file_path.relative_to(SOURCE_ROOT).as_posix()
            records.append(
                {
                    "path": target_posix,
                    "source_path": source_posix,
                    "source_tracked": source_posix in tracked,
                    "classification": classification,
                    "license_boundary": "REVIEW_REQUIRED_SEE_THIRD_PARTY_NOTICE",
                }
            )
    return records


def _write_generated(staging: Path, project: dict[str, Any]) -> list[dict[str, Any]]:
    version = str(project["project"]["version"])
    dependencies = [str(value) for value in project["project"].get("dependencies", [])]
    optional = project["project"].get("optional-dependencies", {})
    generated = {
        "VERSION": version + "\n",
        "requirements.txt": "\n".join(dependencies) + "\n",
        "requirements-modeling.txt": "\n".join(str(value) for value in optional.get("modeling", [])) + "\n",
        "requirements-publication.txt": "python-docx>=1.1,<2\n",
    }
    records: list[dict[str, Any]] = []
    for relative, content in generated.items():
        path = staging / relative
        path.write_text(content, encoding="utf-8", newline="\n")
        records.append(
            {
                "path": relative,
                "source_path": "GENERATED",
                "source_tracked": None,
                "classification": "generated_metadata",
                "license_boundary": "FIRST_PARTY_GENERATED",
            }
        )
    skills = sorted(
        path.parent.name
        for path in (staging / ".agents" / "skills").glob("*/SKILL.md")
    )
    excluded_generated = {"CANONICAL_MANIFEST.json", "SHA256SUMS.txt", "MANIFEST.json"}
    staged_files = sorted(
        (
            path
            for path in staging.rglob("*")
            if path.is_file()
            and path.relative_to(staging).as_posix() not in excluded_generated
        ),
        key=lambda item: item.relative_to(staging).as_posix(),
    )
    canonical_rows = [
        {
            "path": path.relative_to(staging).as_posix(),
            "size": path.stat().st_size,
            "sha256": _sha256(path),
        }
        for path in staged_files
    ]
    canonical_payload = {
        "schema_version": 1,
        "version": version,
        "reconstruction": True,
        "provenance": "SOURCE_PROVENANCE.md",
        "skills": skills,
        "frontend_skills": [name for name in skills if name != "qimen-typesetter"],
        "backend_skills": [name for name in skills if name == "qimen-typesetter"],
        "files": canonical_rows,
        "self_hash_policy": (
            "Manifest excludes itself and SHA256SUMS; "
            "SHA256SUMS includes the manifest but not itself."
        ),
    }
    canonical_path = staging / "CANONICAL_MANIFEST.json"
    canonical_path.write_text(
        json.dumps(canonical_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    records.append(
        {
            "path": "CANONICAL_MANIFEST.json",
            "source_path": "GENERATED",
            "source_tracked": None,
            "classification": "generated_metadata",
            "license_boundary": "FIRST_PARTY_GENERATED",
        }
    )
    return records


def _available_modules(staging: Path) -> set[str]:
    modules: set[str] = set()
    source = staging / "src"
    for path in source.rglob("*.py"):
        relative = path.relative_to(source)
        if path.name == "__init__.py":
            parts = relative.parts[:-1]
        else:
            parts = (*relative.parts[:-1], path.stem)
        modules.add(".".join(parts))
    return modules


def _validate_internal_imports(staging: Path) -> int:
    modules = _available_modules(staging)
    failures: list[str] = []
    for path in sorted((staging / "src" / "cumcm_lab").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeError) as exc:
            raise BuildError(f"Python parse failed: {path.relative_to(staging)}: {exc}") from exc
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.append(node.module)
            for name in names:
                if not name.startswith("cumcm_lab"):
                    continue
                if name not in modules and not any(module.startswith(name + ".") for module in modules):
                    failures.append(f"{path.relative_to(staging).as_posix()} -> {name}")
    if failures:
        raise BuildError("INTERNAL_IMPORT_MISSING: " + "; ".join(sorted(set(failures))[:12]))
    return len(modules)


def _text_files(staging: Path) -> Iterable[Path]:
    for path in sorted(staging.rglob("*")):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            yield path


def _validate_boundaries(staging: Path) -> tuple[int, int]:
    forbidden = [prefix for prefix in FORBIDDEN_PREFIXES if (staging / prefix.rstrip("/")).exists()]
    if forbidden:
        raise BuildError("FORBIDDEN_THIRD_PARTY_FILES: " + ", ".join(forbidden))
    absolute_hits: list[str] = []
    secret_hits: list[tuple[str, str]] = []
    fixed_parent_hits: list[str] = []  # Relative source-layout anchors are valid.
    detector_files = {"scripts/doctor.py", "scripts/build_release.py", "scripts/public_audit.py"}
    for path in _text_files(staging):
        relative = path.relative_to(staging).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeError:
            continue
        if relative not in detector_files and MACHINE_PATH.search(re.sub(r"https?://[^\s]+", "", text)):
            absolute_hits.append(relative)

        if relative not in detector_files:
            for category, pattern in SECRET_PATTERNS.items():
                if pattern.search(text):
                    secret_hits.append((relative, category))
        if path.name.lower().startswith(".env"):
            secret_hits.append((relative, "ENV_FILE"))
    profile = staging / "human" / "team-profile.yaml"
    if profile.is_file():
        payload = _read_json(profile)
        if payload.get("synthetic_template") is not True:
            secret_hits.append((profile.relative_to(staging).as_posix(), "PRIVATE_PROFILE"))
    if absolute_hits:
        raise BuildError("ABSOLUTE_RUNTIME_PATH: " + ", ".join(absolute_hits))
    if fixed_parent_hits:
        raise BuildError("FIXED_PARENT_OR_CWD_REFERENCE: " + ", ".join(fixed_parent_hits))
    if secret_hits:
        summary = ", ".join(f"{path}:{category}" for path, category in secret_hits)
        raise BuildError("SECRET_OR_PRIVACY_FINDING: " + summary)
    return len(absolute_hits), len(forbidden)


def _finalize_file_records(staging: Path, records: list[dict[str, Any]]) -> None:
    for record in records:
        path = staging / str(record["path"])
        record["size"] = path.stat().st_size
        record["sha256"] = _sha256(path)
    records.sort(key=lambda item: str(item["path"]))


def _clean_child_environment(staging: Path) -> dict[str, str]:
    env = os.environ.copy()
    source_text = str(SOURCE_ROOT.resolve()).casefold()
    path_parts = [part for part in env.get("PATH", "").split(os.pathsep) if source_text not in part.casefold()]
    env["PATH"] = os.pathsep.join(path_parts)
    env["PYTHONPATH"] = str((staging / "src").resolve())
    env["CUMCM_BUNDLE_ROOT"] = str(staging.resolve())
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _run_detached_smoke(staging: Path) -> dict[str, Any]:
    source_text = str(SOURCE_ROOT.resolve()).casefold()
    with tempfile.TemporaryDirectory(prefix="cumcm-portable-smoke-", ignore_cleanup_errors=True) as temporary:
        temp = Path(temporary)
        detached = temp / staging.name
        shutil.copytree(staging, detached)
        env = _clean_child_environment(detached)
        project = temp / "project"
        workspace = temp / "workspace"
        run_directory = temp / "run-from-arbitrary-cwd"
        project.mkdir()
        workspace.mkdir()
        run_directory.mkdir()
        commands = {
            "doctor": [sys.executable, str(detached / "scripts" / "doctor.py"), "--json"],
            "cli_help": [sys.executable, "-m", "cumcm_lab.cli", "--help"],
            "minimal": [sys.executable, str(detached / "examples" / "minimal" / "run_smoke.py"), "--project", str(project), "--workspace", str(workspace)],
        }
        results: dict[str, Any] = {}
        for name, command in commands.items():
            completed = subprocess.run(
                command,
                cwd=run_directory,
                env=env,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            combined = completed.stdout + completed.stderr
            results[name] = {"returncode": completed.returncode}
            if completed.returncode != 0:
                preview = combined[-2000:].replace(str(SOURCE_ROOT), "<SOURCE_ROOT>")
                raise BuildError(f"DETACHED_SMOKE_FAILED[{name}]: {preview}")
            check_text = combined
            if name == "doctor":
                try:
                    doctor_payload = json.loads(completed.stdout)
                except json.JSONDecodeError as exc:
                    raise BuildError(f"DETACHED_SMOKE_INVALID_JSON[doctor]: {exc}") from exc
                origin = doctor_payload.get("runtime_origin") or {}
                if doctor_payload.get("QIMEN_RUNTIME_ORIGIN") != "PASS" or origin.get("contaminated"):
                    raise BuildError(f"PORTABLE_SMOKE_CONTAMINATED[doctor]: {origin.get('detail')}")
                if isinstance(origin, dict):
                    origin.pop("default_python_shadow", None)
                check_text = json.dumps(doctor_payload, ensure_ascii=False) + "\n" + completed.stderr
            if source_text in check_text.casefold():
                raise BuildError(f"PORTABLE_SMOKE_USED_SOURCE_REPO[{name}]")
        output = _read_json(project / "outputs" / "portable-smoke.json")
        if output.get("status") != "PASS" or not output.get("project_root_is_separate"):
            raise BuildError("MINIMAL_SMOKE_OUTPUT_INVALID")
        return {
            "status": "PASS",
            "source_repo_required": False,
            "source_repo_used": False,
            "commands": results,
        }


def _zip_candidate(candidate: Path, zip_path: Path, manifest: dict[str, Any]) -> str:
    if zip_path.exists():
        raise BuildError(f"Refusing to overwrite ZIP: {zip_path}")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(candidate.rglob("*")):
            if not path.is_file():
                continue
            relative = Path(candidate.name) / path.relative_to(candidate)
            info = zipfile.ZipInfo(relative.as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(zip_path, "r") as archive:
        names = set(archive.namelist())
        for record in manifest["files"]:
            name = f"{candidate.name}/{record['path']}"
            if name not in names or hashlib.sha256(archive.read(name)).hexdigest() != record["sha256"]:
                raise BuildError(f"ZIP_HASH_VERIFICATION_FAILED: {record['path']}")
        if f"{candidate.name}/MANIFEST.json" not in names:
            raise BuildError("ZIP_MANIFEST_MISSING")
    return _sha256(zip_path)


def build_release(profile_name: str, output_root: Path, *, create_zip: bool = True) -> dict[str, Any]:
    profile = _load_profile(profile_name)
    project = tomllib.loads((SOURCE_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = str(project["project"]["version"])
    suffix = str(profile.get("package_suffix", ""))
    directory_name = f"{profile['package_name']}-{version}{suffix}"
    output = output_root.resolve()
    staging_root = output / "_staging"
    staging = staging_root / directory_name
    final = output / directory_name
    zip_path = output / f"{directory_name}.zip"
    output.mkdir(parents=True, exist_ok=True)
    staging_root.mkdir(parents=True, exist_ok=True)
    _safe_remove_staging(staging, staging_root)
    if final.exists():
        raise BuildError(f"Refusing to overwrite release directory: {final}")
    if create_zip and zip_path.exists():
        raise BuildError(f"Refusing to overwrite release ZIP: {zip_path}")
    staging.mkdir()

    branch, head, dirty, tracked = _git_snapshot()
    records = _copy_allowlist(profile, staging, tracked)
    records.extend(_write_generated(staging, project))
    python_module_count = _validate_internal_imports(staging)
    absolute_count, forbidden_count = _validate_boundaries(staging)
    from public_audit import audit_source
    issues = audit_source(staging)
    if issues:
        raise BuildError(f"PUBLIC_SOURCE_AUDIT: {issues}")
    _finalize_file_records(staging, records)
    important_paths = ["AGENTS.md", "pyproject.toml", "VERSION", ".agents/skills/qimen-router/SKILL.md"]
    manifest: dict[str, Any] = {
        "manifest_version": 1,
        "package_name": profile["package_name"],
        "package_version": version,
        "source_branch": branch,
        "source_head": head,
        "source_worktree_dirty": dirty,
        "build_profile": profile_name,
        "included_skills": profile.get("included_skills", []),
        "included_file_count": len(records) + 1,
        "included_python_module_count": python_module_count,
        "tracked_file_count": sum(record["source_tracked"] is True for record in records),
        "untracked_file_count": sum(record["source_tracked"] is False for record in records),
        "optional_components": profile.get("optional_components", {}),
        "excluded_third_party": profile.get("excluded_third_party", []),
        "dependencies": {
            "CORE_REQUIRED": project["project"].get("dependencies", []),
            "OPTIONAL_MODELING": project["project"].get("optional-dependencies", {}).get("modeling", []),
            "OPTIONAL_FIGURE": ["matplotlib", "Pillow"],
            "OPTIONAL_PUBLICATION": ["python-docx", "LaTeX", "LibreOffice"],
            "OPTIONAL_MATLAB": ["MATLAB external runtime"],
            "OPTIONAL_EXTERNAL": ["Nature Skills", "paper-delivery backend"],
        },
        "important_hashes": {path: _sha256(staging / path) for path in important_paths},
        "absolute_runtime_path_count": absolute_count,
        "forbidden_third_party_file_count": forbidden_count,
        "build_timestamp": datetime.now(timezone.utc).isoformat(),
        "builder_version": BUILDER_VERSION,
        "release_classification": "UNRELEASED_CANDIDATE",
        "license_status": "LICENSE_PRESENT_REVIEW_REQUIRED" if (staging / "LICENSE").is_file() else "LICENSE_DECISION_REQUIRED",
        "QIMEN_PUBLIC_RELEASE_READY": False,
        "detached_smoke": {"status": "PENDING"},
        "files": records,
    }
    manifest_path = staging / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    smoke = _run_detached_smoke(staging)
    manifest["detached_smoke"] = smoke
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    shutil.move(str(staging), str(final))
    zip_sha256 = _zip_candidate(final, zip_path, manifest) if create_zip else None
    result = {
        "status": "PASS",
        "profile": profile_name,
        "dist_root": str(final),
        "dist_zip": str(zip_path) if create_zip else None,
        "dist_file_count": manifest["included_file_count"],
        "dist_size_bytes": sum(path.stat().st_size for path in final.rglob("*") if path.is_file()),
        "dist_sha256": zip_sha256,
        "untracked_runtime_file_count": manifest["untracked_file_count"],
        "source_repo_required_at_runtime": False,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an allowlist-first portable release")
    parser.add_argument("--profile", choices=("core", "full", "review", "public"), default="public")
    parser.add_argument("--output-root", type=Path, default=SOURCE_ROOT / "dist")
    parser.add_argument("--no-zip", action="store_true")
    args = parser.parse_args()
    try:
        build_release(args.profile, args.output_root, create_zip=not args.no_zip)
    except BuildError as exc:
        print(f"BUILD_RELEASE_BLOCKED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
