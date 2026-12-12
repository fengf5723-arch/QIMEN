"""Sidecar result manifest collector and SHA-256 drift verifier for custom-script projects."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.io import atomic_write_json as _core_atomic_write_json, file_hash as _core_file_hash
from ..schemas.versioning import (
    DocumentKind,
    assert_supported_version,
    stamp_current_version,
)

TABLE_EXTENSIONS: frozenset[str] = frozenset({".csv", ".tsv", ".json"})
FIGURE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".pdf", ".svg"})
SCRIPT_EXTENSIONS: frozenset[str] = frozenset({".py", ".m", ".r", ".jl"})

_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        "history", "delivery", "visual-audit", "__pycache__", ".git", ".hg", ".svn",
        ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "node_modules", ".ipynb_checkpoints",
    }
)
_AUDIT_JSON_NAMES: frozenset[str] = frozenset(
    {
        "results-manifest.json", "visual-audit-report.json", "delivery-manifest.json",
        "figure-audit.json", "paper-qa.json", "paper-fidelity.json", "claim-evidence-ledger.json",
        "review.json", "artifact-index.json", "warnings.json",
        "qimen-project.json", "qimen-latest.json", "conversion-audit.json",
    }
)
_CSV_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-8", "gb18030", "latin-1")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    return _core_file_hash(path, chunk_size=chunk_size)


def _atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON atomically without requiring heavy third-party dependencies."""
    _core_atomic_write_json(path, payload, sort_keys=False, allow_nan=False)


def _hash_files_parallel(paths: list[Path]) -> dict[Path, str]:
    """Compute SHA-256 digests in parallel (hashlib releases the GIL on large chunks)."""
    unique_paths = list(dict.fromkeys(paths))
    if not unique_paths:
        return {}
    if len(unique_paths) < 4:
        return {path: _sha256_file(path) for path in unique_paths}
    max_workers = min(8, max(2, os.cpu_count() or 4), len(unique_paths))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        digests = list(pool.map(_sha256_file, unique_paths))
    return dict(zip(unique_paths, digests))


def _resolve_input_dir(project: Path, explicit: Path | None) -> list[Path] | None:
    if explicit is None:
        return None
    candidate = Path(explicit)
    if candidate.is_absolute():
        return [candidate.resolve()]
    under_project = (project / candidate).resolve()
    if under_project.exists():
        return [under_project]
    return [candidate.resolve()]


def _resolve_manifest_path(project: Path, output: Path | None) -> Path:
    if output is None:
        return (project / "outputs" / "results-manifest.json").resolve()
    candidate = Path(output)
    if candidate.is_absolute():
        return candidate.resolve()
    return (project / candidate).resolve()


def _rel_posix(project: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(project.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def _scan_files(
    project: Path,
    roots: list[Path],
    extensions: frozenset[str],
    *,
    exclude_paths: set[Path] | None = None,
    skip_manifest_names: bool = False,
    allow_outside_project: bool = False,
) -> list[Path]:
    project_root = project.resolve()
    raw_data_root = (project_root / "data").resolve()
    excluded = exclude_paths or set()
    seen: set[Path] = set()
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        root_resolved = root.resolve()
        enforce_project_boundary = not allow_outside_project
        if enforce_project_boundary and (
            not root_resolved.is_relative_to(project_root)
            or root_resolved.is_relative_to(raw_data_root)
        ):
            continue
        for current, dirs, filenames in os.walk(root):
            current_path = Path(current)
            kept_dirs: list[str] = []
            for d in sorted(dirs):
                if (
                    d.lower() in _SKIP_DIR_NAMES
                    or d.startswith(".")
                    or d.lower().endswith("-visual-audit")
                ):
                    continue
                dir_resolved = (current_path / d).resolve()
                if enforce_project_boundary and (
                    not dir_resolved.is_relative_to(project_root)
                    or dir_resolved.is_relative_to(raw_data_root)
                ):
                    continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs
            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                if skip_manifest_names and filename.lower() in _AUDIT_JSON_NAMES:
                    continue
                file_path = (current_path / filename).resolve()
                if enforce_project_boundary and (
                    not file_path.is_relative_to(project_root)
                    or file_path.is_relative_to(raw_data_root)
                ):
                    continue
                if file_path in excluded or file_path in seen:
                    continue
                if file_path.suffix.lower() not in extensions:
                    continue
                if not file_path.is_file():
                    continue
                seen.add(file_path)
                found.append(file_path)
    found.sort(key=lambda item: _rel_posix(project_root, item))
    return found


def is_default_sidecar_entry(rel_posix: str) -> bool:
    """Return True when a project-relative POSIX path matches default sidecar collection rules."""
    if not rel_posix or rel_posix.startswith("/"):
        return False
    norm = rel_posix.replace("\\", "/")
    parts = norm.split("/")
    if not parts or any(not part or part in {".", ".."} for part in parts):
        return False
    low_parts = [part.lower() for part in parts]
    if low_parts[0] == "data":
        return False
    for part in low_parts[:-1]:
        if part in _SKIP_DIR_NAMES or part.startswith(".") or part.endswith("-visual-audit"):
            return False
    low_name = low_parts[-1]
    if low_name.startswith("."):
        return False
    ext = Path(low_name).suffix
    if norm.startswith(("src/", "code/", "scripts/")):
        return ext in SCRIPT_EXTENSIONS
    if norm.startswith(("outputs/", "results/")) and ext in TABLE_EXTENSIONS and low_name not in _AUDIT_JSON_NAMES:
        return True
    if norm.startswith(("figures/", "outputs/figures/", "paper/figures/")) and ext in FIGURE_EXTENSIONS:
        return True
    return False


def _read_bytes_snapshot(path: Path) -> bytes:
    with path.open("rb") as fh:
        raw = fh.read()
    if isinstance(raw, str):
        return raw.encode("utf-8")
    return bytes(raw)


def _summarize_delimited_bytes(raw: bytes, delimiter: str) -> dict[str, Any]:
    last_error: Exception | None = None
    for encoding in _CSV_ENCODINGS:
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
            continue
        try:
            handle = io.StringIO(text, newline="")
            reader = csv.reader(handle, delimiter=delimiter)
            header = next(reader, None)
            if header is None:
                return {
                    "row_count": 0,
                    "columns": [],
                    "numeric_summary": {},
                }
            columns = [cell.strip() for cell in header]
            col_keys: list[str] = []
            seen_cols: dict[str, int] = {}
            for idx, col in enumerate(columns):
                base = col or f"col_{idx}"
                count = seen_cols.get(base, 0)
                seen_cols[base] = count + 1
                col_keys.append(base if count == 0 else f"{base}_{count}")

            stats: dict[str, list[Any]] = {}
            row_count = 0
            non_finite_count = 0
            non_finite_cols: set[str] = set()
            ragged_row_count = 0
            expected_cols = len(col_keys)
            for row in reader:
                if not row or not any(cell.strip() for cell in row):
                    continue
                row_count += 1
                if len(row) != expected_cols:
                    ragged_row_count += 1
                for idx, raw_cell in enumerate(row):
                    if idx >= expected_cols:
                        break
                    cell_text = raw_cell.strip()
                    if not cell_text:
                        continue
                    try:
                        val = float(cell_text)
                    except ValueError:
                        continue
                    if not math.isfinite(val):
                        non_finite_count += 1
                        non_finite_cols.add(col_keys[idx])
                        continue
                    key = col_keys[idx]
                    entry = stats.get(key)
                    if entry is None:
                        stats[key] = [1, val, val]
                    else:
                        entry[0] += 1
                        if val < entry[1]:
                            entry[1] = val
                        if val > entry[2]:
                            entry[2] = val

            numeric_summary = {
                key: {"count": int(vals[0]), "min": vals[1], "max": vals[2]}
                for key, vals in stats.items()
            }
            encoding_fallback = encoding == "latin-1"
            quality_warnings: list[str] = []
            if non_finite_count > 0:
                sorted_nf_cols = sorted(non_finite_cols)
                quality_warnings.append(
                    f"Table contains {non_finite_count} non-finite numeric cell(s) (NaN/Inf) "
                    f"in column(s): {', '.join(sorted_nf_cols)}."
                )
            if ragged_row_count > 0:
                quality_warnings.append(
                    f"Table contains {ragged_row_count} ragged row(s) whose column count "
                    f"differs from header ({expected_cols})."
                )
            if encoding_fallback:
                quality_warnings.append(
                    "Table decoded via lossy latin-1 fallback; non-ASCII text may be garbled."
                )
            summary: dict[str, Any] = {
                "row_count": row_count,
                "columns": columns,
                "numeric_summary": numeric_summary,
                "encoding": encoding,
                "encoding_fallback": encoding_fallback,
                "non_finite_count": non_finite_count,
                "ragged_row_count": ragged_row_count,
            }
            if non_finite_count > 0:
                summary["non_finite_columns"] = sorted(non_finite_cols)
            if quality_warnings:
                summary["data_quality_warnings"] = quality_warnings
            return summary
        except csv.Error as exc:
            return {
                "row_count": 0,
                "columns": [],
                "numeric_summary": {},
                "parse_error": str(exc),
            }
    return {
        "row_count": 0,
        "columns": [],
        "numeric_summary": {},
        "parse_error": str(last_error) if last_error else "unable to decode table",
    }


def _summarize_delimited_table(path: Path, delimiter: str) -> dict[str, Any]:
    return _summarize_delimited_bytes(_read_bytes_snapshot(path), delimiter)


def _summarize_json_table_text(text: str) -> dict[str, Any]:
    non_finite_count = 0

    def _on_non_finite(token: str) -> float:
        nonlocal non_finite_count
        non_finite_count += 1
        return float(token)

    try:
        obj = json.loads(text, parse_constant=_on_non_finite)
    except json.JSONDecodeError as exc:
        return {
            "json_type": "invalid",
            "top_level_keys": [],
            "parse_error": str(exc),
        }
    if isinstance(obj, dict):
        summary: dict[str, Any] = {
            "json_type": "dict",
            "top_level_keys": sorted(str(key) for key in obj.keys()),
            "key_count": len(obj),
        }
    elif isinstance(obj, list):
        summary = {
            "json_type": "list",
            "top_level_keys": [],
            "item_count": len(obj),
        }
    else:
        summary = {
            "json_type": type(obj).__name__,
            "top_level_keys": [],
        }
    if non_finite_count > 0:
        summary["non_finite_count"] = non_finite_count
        summary["data_quality_warnings"] = [
            f"JSON table contains {non_finite_count} non-finite numeric literal(s) (NaN/Infinity)."
        ]
    return summary


def _summarize_json_bytes(raw: bytes) -> dict[str, Any]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return {
            "json_type": "invalid",
            "top_level_keys": [],
            "parse_error": str(exc),
        }
    return _summarize_json_table_text(text)


def _summarize_json_table(path: Path) -> dict[str, Any]:
    try:
        raw = _read_bytes_snapshot(path)
    except OSError as exc:
        return {
            "json_type": "invalid",
            "top_level_keys": [],
            "parse_error": str(exc),
        }
    return _summarize_json_bytes(raw)


def _describe_table(
    project: Path, path: Path, *, precomputed_sha256: str | None = None
) -> dict[str, Any]:
    ext = path.suffix.lower()
    raw = _read_bytes_snapshot(path)
    record: dict[str, Any] = {
        "path": _rel_posix(project, path),
        "format": ext.lstrip("."),
        "size_bytes": len(raw),
        "sha256": precomputed_sha256 if precomputed_sha256 is not None else hashlib.sha256(raw).hexdigest(),
    }
    if ext == ".csv":
        record.update(_summarize_delimited_bytes(raw, ","))
    elif ext == ".tsv":
        record.update(_summarize_delimited_bytes(raw, "\t"))
    elif ext == ".json":
        record.update(_summarize_json_bytes(raw))
    return record


def _describe_artifact(
    project: Path, path: Path, *, precomputed_sha256: str | None = None
) -> dict[str, Any]:
    return {
        "path": _rel_posix(project, path),
        "format": path.suffix.lower().lstrip("."),
        "size_bytes": int(path.stat().st_size),
        "sha256": precomputed_sha256 if precomputed_sha256 is not None else _sha256_file(path),
    }


def _extract_recorded_hashes(manifest: dict[str, Any]) -> dict[str, str]:
    sidecar = manifest.get("sidecar_artifacts")
    if not isinstance(sidecar, dict):
        return {}
    freeze = sidecar.get("freeze_sha256")
    if isinstance(freeze, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in freeze.items()
    ):
        return dict(freeze)
    recorded: dict[str, str] = {}
    for bucket in ("tables", "figures", "scripts"):
        entries = sidecar.get(bucket)
        if not isinstance(entries, list):
            continue
        for item in entries:
            if (
                isinstance(item, dict)
                and isinstance(item.get("path"), str)
                and isinstance(item.get("sha256"), str)
            ):
                recorded[item["path"]] = item["sha256"]
    return recorded


def _verify_against_manifest(
    project: Path,
    manifest_path: Path,
    current_freeze: dict[str, str],
) -> dict[str, Any]:
    if not manifest_path.is_file():
        return {
            "status": "DRIFT",
            "verified": False,
            "drifted": [],
            "missing": [_rel_posix(project, manifest_path)],
            "added": sorted(current_freeze),
            "drift_details": [],
            "tracked_count": 0,
            "manifest_path": str(manifest_path),
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "DRIFT",
            "verified": False,
            "drifted": [],
            "missing": [_rel_posix(project, manifest_path)],
            "added": sorted(current_freeze),
            "drift_details": [],
            "tracked_count": 0,
            "manifest_path": str(manifest_path),
            "error": str(exc),
        }
    if not isinstance(manifest, dict) or not isinstance(manifest.get("sidecar_artifacts"), dict):
        return {
            "status": "DRIFT",
            "verified": False,
            "drifted": [],
            "missing": ["sidecar_artifacts"],
            "added": sorted(current_freeze),
            "drift_details": [],
            "tracked_count": 0,
            "manifest_path": str(manifest_path),
        }

    recorded = _extract_recorded_hashes(manifest)
    drifted: list[str] = []
    missing: list[str] = []
    drift_details: list[dict[str, str]] = []

    project_root = project.resolve()
    for rel_path, expected_hash in sorted(recorded.items()):
        actual_hash = current_freeze.get(rel_path)
        if actual_hash is None:
            candidate = Path(rel_path)
            if candidate.is_absolute():
                missing.append(rel_path)
                continue
            disk_path = (project_root / candidate).resolve()
            if not disk_path.is_relative_to(project_root):
                missing.append(rel_path)
                continue
            if disk_path.is_file():
                actual_hash = _sha256_file(disk_path)
            else:
                missing.append(rel_path)
                continue
        if actual_hash != expected_hash:
            drifted.append(rel_path)
            drift_details.append(
                {
                    "path": rel_path,
                    "expected_sha256": expected_hash,
                    "actual_sha256": actual_hash,
                }
            )

    added = sorted(rel_path for rel_path in current_freeze if rel_path not in recorded)
    empty = not recorded or not any(
        manifest["sidecar_artifacts"].get(k) for k in ("tables", "figures", "scripts")
    )
    verified = not empty and not drifted and not missing and not added
    return {
        "status": "PASS" if verified else "DRIFT",
        **({"error_code": "EMPTY_SIDECAR_MANIFEST"} if empty else {}),
        "verified": verified,
        "drifted": drifted,
        "missing": missing,
        "added": added,
        "drift_details": drift_details,
        "tracked_count": len(recorded),
        "manifest_path": str(manifest_path),
    }


def collect_sidecar_manifest(
    project: Path,
    *,
    tables_dir: Path | None = None,
    figures_dir: Path | None = None,
    scripts_dir: Path | None = None,
    output: Path | None = None,
    verify: bool = False,
) -> dict[str, Any]:
    """Scan custom-script artifacts into results-manifest.json or verify against frozen hashes."""
    project_root = Path(project).resolve()
    if not project_root.is_dir():
        raise FileNotFoundError(f"Project directory does not exist: {project_root}")

    manifest_path = _resolve_manifest_path(project_root, output)
    table_roots = _resolve_input_dir(project_root, tables_dir) or [
        project_root / "outputs" / "tables",
        project_root / "outputs",
        project_root / "results",
    ]
    figure_roots = _resolve_input_dir(project_root, figures_dir) or [
        project_root / "figures",
        project_root / "outputs" / "figures",
        project_root / "paper" / "figures",
    ]
    script_roots = _resolve_input_dir(project_root, scripts_dir) or [
        project_root / "src",
        project_root / "scripts",
        project_root / "code",
    ]

    table_paths = _scan_files(
        project_root,
        table_roots,
        TABLE_EXTENSIONS,
        exclude_paths={manifest_path},
        skip_manifest_names=True,
        allow_outside_project=tables_dir is not None,
    )
    figure_paths = _scan_files(
        project_root,
        figure_roots,
        FIGURE_EXTENSIONS,
        allow_outside_project=figures_dir is not None,
    )
    script_paths = _scan_files(
        project_root,
        script_roots,
        SCRIPT_EXTENSIONS,
        allow_outside_project=scripts_dir is not None,
    )

    if verify:
        all_paths = [*table_paths, *figure_paths, *script_paths]
        precomputed_hashes = _hash_files_parallel(all_paths)
        freeze_map = {
            _rel_posix(project_root, path): precomputed_hashes[path]
            for path in all_paths
        }
        return _verify_against_manifest(project_root, manifest_path, dict(sorted(freeze_map.items())))

    precomputed_hashes = _hash_files_parallel([*figure_paths, *script_paths])
    tables = [_describe_table(project_root, path) for path in table_paths]
    figures = [
        _describe_artifact(project_root, path, precomputed_sha256=precomputed_hashes[path])
        for path in figure_paths
    ]
    scripts = [
        _describe_artifact(project_root, path, precomputed_sha256=precomputed_hashes[path])
        for path in script_paths
    ]

    freeze_map = {}
    for entry in (*tables, *figures, *scripts):
        freeze_map[entry["path"]] = entry["sha256"]
    freeze_sha256 = dict(sorted(freeze_map.items()))

    now_iso = _utc_now_iso()
    if manifest_path.is_file():
        loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Existing manifest must be a JSON object: {manifest_path}")
        if "manifest_version" in loaded:
            assert_supported_version(loaded, DocumentKind.RESULTS_MANIFEST)
            manifest = dict(loaded)
        else:
            manifest = stamp_current_version(loaded, DocumentKind.RESULTS_MANIFEST)
        proj_meta = manifest.get("project")
        if not isinstance(proj_meta, dict):
            proj_meta = {"name": project_root.name, "updated_at": now_iso}
        else:
            proj_meta = dict(proj_meta)
            if not str(proj_meta.get("name") or "").strip():
                proj_meta["name"] = project_root.name
            proj_meta["updated_at"] = now_iso
        manifest["project"] = proj_meta
        if not isinstance(manifest.get("questions"), dict):
            manifest["questions"] = {}
        if not isinstance(manifest.get("change_log"), list):
            manifest["change_log"] = []
    else:
        manifest = stamp_current_version(
            {
                "project": {
                    "name": project_root.name,
                    "updated_at": now_iso,
                },
                "questions": {},
                "change_log": [],
            },
            DocumentKind.RESULTS_MANIFEST,
        )

    manifest["sidecar_artifacts"] = {
        "mode": "custom_sidecar",
        "collected_at": now_iso,
        "tables": tables,
        "figures": figures,
        "scripts": scripts,
        "freeze_sha256": freeze_sha256,
    }
    _atomic_write_json(manifest_path, manifest)

    data_quality_warnings: list[dict[str, str]] = []
    for table in tables:
        for msg in table.get("data_quality_warnings", ()):
            data_quality_warnings.append({"path": table["path"], "message": msg})
        if table.get("parse_error"):
            data_quality_warnings.append(
                {"path": table["path"], "message": f"Parse error: {table['parse_error']}"}
            )

    return {
        "status": "COLLECTED",
        "manifest_path": str(manifest_path),
        "table_count": len(tables),
        "figure_count": len(figures),
        "script_count": len(scripts),
        "freeze_sha256": freeze_sha256,
        "data_quality_warnings": data_quality_warnings,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qimen manifest",
        description="Collect custom-script artifacts into outputs/results-manifest.json and verify SHA-256 hashes.",
    )
    subparsers = parser.add_subparsers(dest="action", required=True)
    collect_parser = subparsers.add_parser(
        "collect",
        help="Scan tables, figures, and scripts into results-manifest.json (or verify with --verify).",
    )
    collect_parser.add_argument(
        "project_pos",
        nargs="?",
        type=Path,
        default=None,
        metavar="PROJECT",
        help="Project directory (positional alias for --project)",
    )
    collect_parser.add_argument(
        "--project",
        dest="project_opt",
        type=Path,
        default=None,
        help="Project directory",
    )
    collect_parser.add_argument("--tables-dir", type=Path, default=None, help="Override tables directory")
    collect_parser.add_argument("--figures-dir", type=Path, default=None, help="Override figures directory")
    collect_parser.add_argument("--scripts-dir", type=Path, default=None, help="Override scripts directory")
    collect_parser.add_argument("--output", type=Path, default=None, help="Override results-manifest.json path")
    collect_parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify current artifact SHA-256 hashes against existing manifest without modifying it",
    )
    collect_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    return parser


def _print_utf8(text: str) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass
    print(text)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.project_pos is not None and args.project_opt is not None:
        if args.project_pos.resolve() != args.project_opt.resolve():
            print(
                "Conflicting project arguments: specify either positional PROJECT or --project.",
                file=sys.stderr,
            )
            return 2
    project = args.project_opt if args.project_opt is not None else args.project_pos
    if project is None:
        print("Missing required argument: --project <dir>", file=sys.stderr)
        return 2
    if not project.is_dir():
        print(f"Project directory does not exist: {project}", file=sys.stderr)
        return 2

    try:
        result = collect_sidecar_manifest(
            project,
            tables_dir=args.tables_dir,
            figures_dir=args.figures_dir,
            scripts_dir=args.scripts_dir,
            output=args.output,
            verify=bool(args.verify),
        )
    except Exception as exc:
        print(f"Manifest collection failed: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        _print_utf8(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.verify:
        _print_utf8(
            f"[{result['status']}] manifest={result['manifest_path']} "
            f"tracked={result.get('tracked_count', 0)} "
            f"drifted={len(result['drifted'])} missing={len(result['missing'])} added={len(result['added'])}"
        )
    else:
        _print_utf8(
            f"[{result['status']}] manifest={result['manifest_path']} "
            f"tables={result['table_count']} figures={result['figure_count']} scripts={result['script_count']}"
        )
        for warning in result.get("data_quality_warnings", ()):
            _print_utf8(f"[WARN] {warning['path']}: {warning['message']}")

    if args.verify:
        return 0 if result["verified"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
