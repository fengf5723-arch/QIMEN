"""Read-only release gate for QIMEN."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 uses the existing project dependency.
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SCRIPTS))

from check_structure import check_skill, discover_skills  # noqa: E402
from cumcm_lab import __version__  # noqa: E402
from cumcm_lab.schemas.versioning import (  # noqa: E402
    DocumentKind,
    assert_supported_version,
)
from cumcm_lab.workflows.artifacts import verify_artifact_index  # noqa: E402


EXPECTED_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
TRACKED_GENERATED_PATTERNS = (
    re.compile(r"(^|/)(work|outputs|reports|dist|build|__pycache__|\.pytest_cache|"
               r"\.mypy_cache|\.ruff_cache|[^/]+\.egg-info)(/|$)"),
    re.compile(r"\.(pyc|pyo|log|png|jpg|jpeg|gif)$", re.IGNORECASE),
)
TRACKED_REFERENCE_BINARY_PREFIXES = (
    "benchmarks/",
    "docs/assets/showcase/",
)
TRACKED_HISTORY_PREFIXES = ("work/",)
CACHE_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
OLD_SMOKES = (
    "prediction-phase2-smoke",
    "optimization-phase3-smoke",
    "evaluation-phase4-smoke",
    "statistics-phase5-smoke",
    "stabilization-v0.5.1-smoke",
)
PHASE6_SMOKE = "phase6-artifact-v2-smoke"
PAPER_SMOKE = "paper-quality-v0.6.0-smoke"


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


def run_command(
    command: Sequence[str],
    *,
    cwd: Path = ROOT,
    timeout: int = 240,
) -> subprocess.CompletedProcess[str]:
    """Run one child check without allowing Python cache writes."""
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONUTF8"] = "1"
    return subprocess.run(
        list(command),
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=environment,
    )


def git_files(root: Path = ROOT) -> list[str]:
    try:
        result = run_command(
            ["git", "-c", f"safe.directory={root.as_posix()}", "ls-files"],
            cwd=root,
        )
    except OSError:
        result = None
    if result is not None and result.returncode == 0:
        return [line for line in result.stdout.splitlines() if line]
    index_path = _git_index_path(root)
    if index_path.is_file():
        return sorted(_read_git_index(root))
    manifest_path = root / "MANIFEST.json"
    if manifest_path.is_file():
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = [
            str(item.get("path"))
            for item in payload.get("files", [])
            if isinstance(item, dict) and item.get("path")
        ]
        if files:
            return files
    raise RuntimeError(
        "GIT_INDEX_UNAVAILABLE: portable tree has no Git checkout, Git index, or MANIFEST.json"
    )


def is_tracked_generated(relative: str) -> bool:
    """Classify generated files while preserving declared reference evidence."""

    if relative.startswith(TRACKED_HISTORY_PREFIXES):
        return False
    if relative.lower().endswith((".png", ".jpg", ".jpeg", ".gif")) and relative.startswith(
        TRACKED_REFERENCE_BINARY_PREFIXES
    ):
        return False
    return any(pattern.search(relative) for pattern in TRACKED_GENERATED_PATTERNS)


def _git_index_path(root: Path) -> Path:
    dot_git = root / ".git"
    if dot_git.is_dir():
        return dot_git / "index"
    if dot_git.is_file():
        marker = dot_git.read_text(encoding="utf-8").strip()
        if marker.startswith("gitdir: "):
            git_directory = Path(marker.removeprefix("gitdir: "))
            if not git_directory.is_absolute():
                git_directory = (root / git_directory).resolve()
            return git_directory / "index"
    return dot_git / "index"


def _read_git_index(root: Path = ROOT) -> dict[str, str]:
    """Read stage-zero paths and blob IDs from a SHA-1 Git index v2/v3."""
    path = _git_index_path(root)
    if not path.is_file():
        raise RuntimeError(f"GIT_INDEX_UNAVAILABLE: {path}")
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"DIRC":
        raise RuntimeError("Unsupported or corrupt Git index header.")
    version, entry_count = struct.unpack(">II", data[4:12])
    if version not in {2, 3}:
        raise RuntimeError(
            f"Git index fallback supports v2/v3, found v{version}."
        )
    offset = 12
    entries: dict[str, str] = {}
    for _ in range(entry_count):
        start = offset
        if offset + 62 > len(data):
            raise RuntimeError("Git index entry is truncated.")
        object_id = data[offset + 40:offset + 60].hex()
        flags = struct.unpack(">H", data[offset + 60:offset + 62])[0]
        offset += 62
        if version == 3 and flags & 0x4000:
            offset += 2
        try:
            path_end = data.index(b"\0", offset)
        except ValueError as exc:
            raise RuntimeError("Git index path lacks a terminator.") from exc
        relative = data[offset:path_end].decode("utf-8", errors="surrogateescape")
        stage = (flags >> 12) & 0x3
        if stage == 0:
            entries[relative.replace("\\", "/")] = object_id
        consumed = path_end + 1 - start
        offset = start + ((consumed + 7) // 8) * 8
    return entries


def _ignored_untracked(relative: str) -> bool:
    path = Path(relative)
    parts = set(path.parts)
    ignored_directories = {
        ".git",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "work",
        "outputs",
        "reports",
        "tmp",
        "temp",
        "build",
        "dist",
    }
    if parts & ignored_directories:
        return True
    if any(part.endswith(".egg-info") for part in path.parts):
        return True
    if path.parts and path.parts[0] == "workspace" and relative != "workspace/README.md":
        return True
    if path.name in {".coverage", ".DS_Store", "Thumbs.db"}:
        return True
    if path.name.startswith((".coverage.", ".env")):
        return True
    return path.suffix.lower() in {".pyc", ".pyo", ".log"}


def _pure_worktree_status(root: Path = ROOT) -> list[str]:
    """Return a conservative status without launching Git."""
    indexed = _read_git_index(root)
    changes: list[str] = []
    for relative, object_id in indexed.items():
        path = root / relative
        if not path.is_file():
            changes.append(f"D {relative}")
            continue
        content = path.read_bytes()
        header = f"blob {len(content)}\0".encode("ascii")
        digest = hashlib.sha1(header + content).hexdigest()
        if digest != object_id and b"\r\n" in content:
            normalized = content.replace(b"\r\n", b"\n")
            normalized_header = f"blob {len(normalized)}\0".encode("ascii")
            digest = hashlib.sha1(normalized_header + normalized).hexdigest()
        if digest != object_id:
            changes.append(f"M {relative}")
    tracked = set(indexed)
    for directory, names, filenames in os.walk(root):
        current = Path(directory)
        names[:] = [
            name
            for name in names
            if not _ignored_untracked(
                (current / name).relative_to(root).as_posix()
            )
        ]
        for filename in filenames:
            relative = (current / filename).relative_to(root).as_posix()
            if relative not in tracked and not _ignored_untracked(relative):
                changes.append(f"?? {relative}")
    return sorted(changes)


def cache_files(root: Path = ROOT) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and ".git" not in path.parts
        and (
            path.suffix == ".pyc"
            or any(part in CACHE_PARTS for part in path.parts)
        )
    )


def repository_counts(root: Path = ROOT) -> dict[str, int]:
    """Return explicit, non-interchangeable repository count metrics."""
    tracked = git_files(root)
    python_source = [
        path
        for path in tracked
        if path.endswith(".py") and not path.startswith("tests/")
    ]
    test_files = [
        path for path in tracked if path.startswith("tests/") and path.endswith(".py")
    ]
    docs = [
        path
        for path in tracked
        if (
            path.startswith(("docs/", "references/", ".agents/skills/"))
            and path.endswith((".md", ".yaml", ".json"))
        )
        or path in {"README.md", "CHANGELOG.md", "AGENTS.md"}
    ]
    source_config_roots = (
        "src/",
        "scripts/",
        "schemas/",
        "templates/",
        "config/",
        ".agents/skills/",
        "evals/",
    )
    source_config = [
        path for path in tracked if path.startswith(source_config_roots)
    ]
    generated_roots = ("work", "outputs", "reports", "dist", "build")
    generated = sum(
        sum(1 for path in (root / name).rglob("*") if path.is_file())
        for name in generated_roots
        if (root / name).is_dir()
    )
    git_internal = (
        sum(1 for path in (root / ".git").rglob("*") if path.is_file())
        if (root / ".git").is_dir()
        else 0
    )
    total = sum(1 for path in root.rglob("*") if path.is_file())
    return {
        "git_tracked": len(tracked),
        "source_and_config": len(source_config),
        "python_source": len(python_source),
        "test_files": len(test_files),
        "docs_and_knowledge": len(docs),
        "generated_artifacts": generated,
        "git_internal": git_internal,
        "cache_files": len(cache_files(root)),
        "total_filesystem": total,
    }


def _tree_hash(root: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        content_digest = hashlib.sha256(path.read_bytes()).digest()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(content_digest)
        count += 1
    return count, digest.hexdigest()


def check_worktree() -> CheckResult:
    try:
        result = run_command(
            [
                "git",
                "-c",
                f"safe.directory={ROOT.as_posix()}",
                "status",
                "--porcelain=v1",
            ]
        )
    except OSError:
        fallback = _pure_worktree_status()
        return CheckResult(
            "worktree",
            not fallback,
            "\n".join(fallback) or "clean (index fallback)",
        )
    return CheckResult(
        "worktree",
        result.returncode == 0 and not result.stdout.strip(),
        result.stdout.strip() or "clean",
    )


def check_versions() -> CheckResult:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(
        r'(?ms)^\[project\]\s*.*?^version\s*=\s*"([^"]+)"',
        pyproject,
    )
    project_version = match.group(1) if match else "<missing>"
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    passed = (
        project_version == EXPECTED_VERSION
        and __version__ == EXPECTED_VERSION
        and f"## {EXPECTED_VERSION} " in changelog
    )
    return CheckResult(
        "versions",
        passed,
        f"pyproject={project_version}, package={__version__}, changelog={f'## {EXPECTED_VERSION} ' in changelog}",
    )


def check_syntax() -> CheckResult:
    checked = 0
    try:
        for root_name in ("src", "scripts", "tests"):
            for path in sorted((ROOT / root_name).rglob("*.py")):
                if "__pycache__" in path.parts:
                    continue
                source = path.read_text(encoding="utf-8")
                compile(source, str(path), "exec", flags=ast.PyCF_ONLY_AST)
                checked += 1
    except (OSError, SyntaxError, ValueError) as exc:
        return CheckResult("syntax", False, str(exc))
    return CheckResult("syntax", True, f"{checked} Python files")


def check_repository_hygiene() -> CheckResult:
    tracked = git_files()
    suspects = [
        path
        for path in tracked
        if is_tracked_generated(path)
    ]
    caches = cache_files()
    detail = f"tracked_generated={len(suspects)}, caches={len(caches)}"
    if suspects:
        detail += "; " + ", ".join(suspects[:5])
    return CheckResult("repository_hygiene", not suspects and not caches, detail)


def check_path_residue() -> CheckResult:
    home = Path.home()
    forbidden = (
        "statistics-phase5-" + "debug",
        str(home),
        home.as_posix(),
    )
    hits: list[str] = []
    for relative in git_files():
        if relative.startswith(TRACKED_HISTORY_PREFIXES):
            continue
        path = ROOT / relative
        if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for marker in forbidden:
            if marker in text:
                hits.append(f"{relative}:{marker}")
    return CheckResult("path_residue", not hits, ", ".join(hits[:5]) or "none")


def check_tracked_generated() -> CheckResult:
    tracked = git_files()
    suspects = [
        path
        for path in tracked
        if is_tracked_generated(path)
    ]
    return CheckResult(
        "tracked_generated",
        not suspects,
        ", ".join(suspects[:10]) or "none",
    )


def _validate_experiment_tree(project: Path) -> list[str]:
    errors: list[str] = []
    schema_path = ROOT / "schemas" / "experiment.schema.json"
    try:
        from jsonschema import Draft202012Validator

        schema_validator = Draft202012Validator(
            json.loads(schema_path.read_text(encoding="utf-8"))
        )
    except (ImportError, OSError, ValueError, json.JSONDecodeError) as exc:
        return [f"experiment schema validator unavailable: {exc}"]
    runs = project / "experiments" / "runs"
    if not runs.is_dir():
        return ["missing experiments/runs"]
    paper_directory = project / "paper" / "generated"
    if not paper_directory.is_dir() or not any(
        path.is_file() for path in paper_directory.rglob("*")
    ):
        errors.append("missing generated paper fragments")
    manifest_path = project / "outputs" / "results-manifest.json"
    selected_experiments: set[str] = set()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        questions = manifest.get("questions", {})
        if isinstance(questions, dict):
            selected_experiments = {
                str(value["source_experiment"])
                for value in questions.values()
                if isinstance(value, dict) and value.get("source_experiment")
            }
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"result-manifest:{exc}")
    for run in sorted(path for path in runs.iterdir() if path.is_dir()):
        detail_path = run / "experiment.json"
        if not detail_path.is_file():
            errors.append(f"{run.name}:missing experiment.json")
            continue
        try:
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
            assert_supported_version(detail, DocumentKind.EXPERIMENT)
            schema_validator.validate(detail)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{run.name}:experiment:{exc}")
            continue
        except Exception as exc:
            errors.append(f"{run.name}:experiment-schema:{exc}")
            continue
        if detail.get("status") in {"failed", "rejected"}:
            if detail.get("selected_for_paper") is True:
                errors.append(f"{run.name}:failed experiment selected for paper")
            if run.name in selected_experiments:
                errors.append(f"{run.name}:failed experiment entered manifest")
        for item in detail.get("output_files", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                if not (project / item["path"]).is_file():
                    errors.append(f"{run.name}:missing:{item['path']}")
        index_path = run / "artifact-index.json"
        if index_path.is_file():
            try:
                index = json.loads(index_path.read_text(encoding="utf-8"))
                errors.extend(
                    f"{run.name}:{message}"
                    for message in verify_artifact_index(project, index)
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"{run.name}:artifact-index:{exc}")
    return errors


def check_old_smokes() -> CheckResult:
    base = (ROOT / ".." / "work").resolve()
    messages: list[str] = []
    for name in OLD_SMOKES:
        project = base / name
        if not project.is_dir():
            return CheckResult("old_smokes", False, f"missing {project}")
        before = _tree_hash(project)
        for script in ("validate_state.py", "validate_results.py"):
            result = run_command(
                [sys.executable, str(ROOT / "scripts" / script), "--project", str(project)],
                timeout=120,
            )
            if result.returncode != 0:
                return CheckResult(
                    "old_smokes",
                    False,
                    f"{name}:{script}:{result.stdout}{result.stderr}",
                )
        artifact_result = run_command(
            [
                sys.executable,
                str(ROOT / "scripts" / "validate_artifacts.py"),
                "--project",
                str(project),
            ],
            timeout=120,
        )
        if artifact_result.returncode != 0:
            return CheckResult(
                "old_smokes",
                False,
                f"{name}:validate_artifacts:{artifact_result.stdout}"
                f"{artifact_result.stderr}",
            )
        errors = _validate_experiment_tree(project)
        after = _tree_hash(project)
        if before != after:
            return CheckResult("old_smokes", False, f"{name}:tree changed")
        if errors:
            return CheckResult("old_smokes", False, f"{name}:{errors[0]}")
        messages.append(f"{name}:{before[0]}:{before[1][:12]}")
    return CheckResult("old_smokes", True, ", ".join(messages))


def check_statistics_complexity() -> CheckResult:
    workflows = ROOT / "src" / "cumcm_lab" / "statistics" / "workflows"
    facade = ROOT / "src" / "cumcm_lab" / "statistics" / "_workflow_methods.py"
    dispatcher = workflows / "dispatcher.py"
    limits = {
        facade: 300,
        dispatcher: 300,
        **{
            path: 700
            for path in workflows.glob("*.py")
            if path.name != "dispatcher.py"
        },
        **{
            path: 700
            for path in (ROOT / "src" / "cumcm_lab" / "paper_strategy").glob("*.py")
        },
    }
    violations: list[str] = []
    maximum = (0, "")
    ignored_directory_names = {
        ".git",
        "work",
        "workspace",
        "reports",
        "tmp",
        "temp",
        "build",
        "dist",
        "node_modules",
    }
    for path in ROOT.rglob("*.py"):
        relative_path = path.relative_to(ROOT)
        if any(
            part.casefold() in ignored_directory_names
            for part in relative_path.parts[:-1]
        ):
            continue
        lines = len(path.read_text(encoding="utf-8").splitlines())
        maximum = max(maximum, (lines, relative_path.as_posix()))
        if lines >= 3000:
            violations.append(f"{path.relative_to(ROOT)}:{lines}>=3000")
    for path, limit in limits.items():
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines >= limit:
            violations.append(f"{path.relative_to(ROOT)}:{lines}>={limit}")
    return CheckResult(
        "statistics_complexity",
        not violations,
        violations[0] if violations else f"largest={maximum[1]}:{maximum[0]}",
    )


def check_phase6_smoke() -> CheckResult:
    project = (ROOT / ".." / "work" / PHASE6_SMOKE).resolve()
    if not project.is_dir():
        return CheckResult("phase6_v2_smoke", False, f"missing {project}")
    before = _tree_hash(project)
    messages: list[str] = []
    for script in ("validate_state.py", "validate_results.py", "validate_artifacts.py"):
        result = run_command(
            [
                sys.executable,
                str(ROOT / "scripts" / script),
                "--project",
                str(project),
            ],
            timeout=180,
        )
        if result.returncode != 0:
            return CheckResult(
                "phase6_v2_smoke",
                False,
                f"{script}:{result.stdout}{result.stderr}",
            )
    runs = project / "experiments" / "runs"
    domain_success: set[str] = set()
    v2_count = 0
    for run in sorted(path for path in runs.iterdir() if path.is_dir()):
        detail_path = run / "experiment.json"
        index_path = run / "artifact-index.json"
        if not detail_path.is_file() or not index_path.is_file():
            return CheckResult(
                "phase6_v2_smoke",
                False,
                f"{run.name}:missing terminal documents",
            )
        detail = json.loads(detail_path.read_text(encoding="utf-8"))
        index = json.loads(index_path.read_text(encoding="utf-8"))
        if index.get("artifact_index_version") != 2:
            return CheckResult(
                "phase6_v2_smoke",
                False,
                f"{run.name}:not v2",
            )
        v2_count += 1
        if detail.get("status") == "succeeded":
            workflow = str(detail.get("workflow", ""))
            entry = str(detail.get("code_entry", ""))
            for domain in ("prediction", "optimization", "evaluation", "statistics"):
                if domain == workflow or f" {domain} " in f" {entry} ":
                    domain_success.add(domain)
            roles = {item.get("role") for item in index.get("artifacts", [])}
            if not {"results_manifest", "project_state"}.issubset(roles):
                return CheckResult(
                    "phase6_v2_smoke",
                    False,
                    f"{run.name}:missing terminal snapshots",
                )
    after = _tree_hash(project)
    if before != after:
        return CheckResult("phase6_v2_smoke", False, "tree changed during validation")
    expected = {"prediction", "optimization", "evaluation", "statistics"}
    if domain_success != expected:
        return CheckResult(
            "phase6_v2_smoke",
            False,
            f"domain successes={sorted(domain_success)}",
        )
    messages.append(f"v2={v2_count}")
    messages.append(f"tree={before[1][:12]}")
    return CheckResult("phase6_v2_smoke", True, ", ".join(messages))


def command_check(name: str, command: Sequence[str], timeout: int = 240) -> CheckResult:
    result = run_command(command, timeout=timeout)
    detail = (result.stdout + result.stderr).strip()
    return CheckResult(name, result.returncode == 0, detail[-1000:] or "ok")


def check_formal_skills() -> CheckResult:
    """Validate every repository-local formal Skill without external tooling."""

    names = discover_skills(ROOT)
    errors = [error for name in names for error in check_skill(ROOT, name)]
    return CheckResult(
        "formal_skills",
        bool(names) and not errors,
        errors[0] if errors else f"validated={len(names)}",
    )


def checks(mode: str) -> list[CheckResult]:
    results = [
        check_worktree(),
        check_versions(),
        check_syntax(),
        check_repository_hygiene(),
        check_path_residue(),
        check_tracked_generated(),
        command_check(
            "structure",
            [sys.executable, str(ROOT / "scripts" / "check_structure.py")],
        ),
        check_formal_skills(),
        command_check(
            "eval_contracts",
            [sys.executable, str(ROOT / "scripts" / "run_evals.py")],
        ),
        command_check(
            "dependencies",
            [sys.executable, str(ROOT / "scripts" / "check_dependencies.py")],
        ),
        command_check(
            "artifact_v2_contracts",
            [
                sys.executable,
                "-m",
                "unittest",
                "tests.test_artifact_index_v2",
                "tests.test_artifact_snapshot_integrity",
                "tests.test_artifact_v1_compatibility",
                "tests.test_artifact_path_security",
                "tests.test_artifact_migration_dry_run",
                "tests.test_statistics_dispatcher",
                "tests.test_statistics_executor_contract",
            ],
        ),
        check_statistics_complexity(),
    ]
    if mode == "full":
        results.append(
            command_check(
                "unit_tests",
                [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                timeout=600,
            )
        )
        results.append(
            command_check(
                "statistics_equivalence",
                [
                    sys.executable,
                    str(ROOT / "scripts" / "check_statistics_equivalence.py"),
                ],
                timeout=300,
            )
        )
        for domain in ("prediction", "optimization", "evaluation", "statistics"):
            results.append(
                command_check(
                    f"cli:{domain}",
                    [sys.executable, "-m", "cumcm_lab.cli", domain, "--help"],
                )
            )
        results.append(
            command_check(
                "cli:paper",
                [sys.executable, "-m", "cumcm_lab.cli", "paper", "--help"],
            )
        )
        results.append(
            command_check(
                "cli:competition",
                [sys.executable, "-m", "cumcm_lab.cli", "competition", "--help"],
            )
        )
        results.append(
            command_check(
                "paper_quality_smoke",
                [sys.executable, str(ROOT / "scripts" / "check_paper_smoke.py")],
                timeout=600,
            )
        )
        results.append(check_phase6_smoke())
        results.append(check_old_smokes())
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--fast", action="store_true")
    group.add_argument("--full", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    mode = "full" if args.full else "fast"
    print(f"[INFO] release_check mode={mode} version={EXPECTED_VERSION}")
    results = checks(mode)
    for index, result in enumerate(results, start=1):
        label = "OK" if result.passed else "FAIL"
        print(f"[{label}] {index:02d} {result.name}: {result.detail}")
    counts = repository_counts()
    print("[INFO] repository_counts=" + json.dumps(counts, sort_keys=True))
    failures = [result for result in results if not result.passed]
    if failures:
        print(f"[FAIL] Release gate failed at {len(failures)} stage(s).")
        return 1
    print(f"[OK] Release gate passed: {len(results)} stage(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
