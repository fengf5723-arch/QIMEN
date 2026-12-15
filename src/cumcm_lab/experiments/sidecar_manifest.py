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
from pathlib import Path
from typing import Any

from ..core.io import atomic_write_json as _core_atomic_write_json, file_hash as _core_file_hash, utc_now
from ..runtime.resources import ResourceLocationError, bundle_resource

MANIFEST_VERSION = 1
TABLE_EXTENSIONS: frozenset[str] = frozenset({".csv", ".tsv", ".json"})
FIGURE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".pdf", ".svg"})
SCRIPT_EXTENSIONS: frozenset[str] = frozenset({".py", ".m", ".r", ".jl"})
_SKIP_DIR_NAMES: frozenset[str] = frozenset({
    "history", "delivery", "visual-audit", "__pycache__", ".git", ".hg", ".svn",
    ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".ipynb_checkpoints",
})
_AUDIT_JSON_NAMES: frozenset[str] = frozenset({
    "results-manifest.json", "visual-audit-report.json", "delivery-manifest.json", "figure-audit.json",
    "paper-qa.json", "paper-fidelity.json", "claim-evidence-ledger.json", "review.json", "artifact-index.json",
    "warnings.json", "qimen-project.json", "qimen-latest.json", "conversion-audit.json", "contest-profile.json",
})
_CSV_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-8", "gb18030", "latin-1")
_CACHED_SCHEMA: dict[str, Any] | None = None


def _load_manifest_schema() -> dict[str, Any] | None:
    global _CACHED_SCHEMA
    if _CACHED_SCHEMA is None:
        try:
            _CACHED_SCHEMA = json.loads(bundle_resource("schemas", "result-manifest.schema.json", must_exist=True).read_text(encoding="utf-8"))
        except (ResourceLocationError, OSError, json.JSONDecodeError):
            return None
    return _CACHED_SCHEMA


def validate_manifest_against_schema(manifest: dict[str, Any]) -> None:
    if (ver := manifest.get("manifest_version")) != MANIFEST_VERSION:
        raise ValueError(f"Unsupported results-manifest version: {ver!r} (expected {MANIFEST_VERSION})")
    if (schema := _load_manifest_schema()) is None:
        return
    try:
        import jsonschema
    except ImportError:
        return
    qs = manifest.get("questions")
    typed = isinstance(qs, dict) and all(isinstance(v, dict) and "result_type" in v for v in qs.values())
    jsonschema.Draft202012Validator(schema).validate(manifest if typed else {**manifest, "questions": {}})


def _hash_files_parallel(paths: list[Path]) -> dict[Path, str]:
    uniq = list(dict.fromkeys(paths))
    if len(uniq) < 4:
        return {p: _core_file_hash(p) for p in uniq}
    with ThreadPoolExecutor(max_workers=min(8, max(2, os.cpu_count() or 4), len(uniq))) as pool:
        return dict(zip(uniq, pool.map(_core_file_hash, uniq)))


def _resolve_input_dir(project: Path, explicit: Path | None) -> list[Path] | None:
    if explicit is None:
        return None
    cand = Path(explicit)
    if cand.is_absolute():
        return [cand.resolve()]
    under = (project / cand).resolve()
    return [under] if under.exists() else [cand.resolve()]


def _rel_posix(project: Path, path: Path) -> str:
    res = path.resolve()
    try:
        return res.relative_to(project.resolve()).as_posix()
    except ValueError:
        return res.as_posix()


def _scan_files(
    project: Path, roots: list[Path], extensions: frozenset[str], *,
    exclude_paths: set[Path] | None = None, skip_manifest_names: bool = False, allow_outside_project: bool = False,
) -> list[Path]:
    proot, raw_root = project.resolve(), (project.resolve() / "data").resolve()
    excluded, seen, found, enforce = exclude_paths or set(), set(), [], not allow_outside_project
    for root in roots:
        if not root.is_dir():
            continue
        rres = root.resolve()
        if enforce and (not rres.is_relative_to(proot) or rres.is_relative_to(raw_root)):
            continue
        for current, dirs, filenames in os.walk(root):
            cur = Path(current)
            dirs[:] = [
                d for d in sorted(dirs)
                if d.lower() not in _SKIP_DIR_NAMES and not d.startswith(".") and not d.lower().endswith("-visual-audit")
                and (not enforce or ((cur / d).resolve().is_relative_to(proot) and not (cur / d).resolve().is_relative_to(raw_root)))
            ]
            for fn in sorted(filenames):
                if fn.startswith(".") or (skip_manifest_names and fn.lower() in _AUDIT_JSON_NAMES):
                    continue
                fp = (cur / fn).resolve()
                if enforce and (not fp.is_relative_to(proot) or fp.is_relative_to(raw_root)):
                    continue
                if fp not in excluded and fp not in seen and fp.suffix.lower() in extensions and fp.is_file():
                    seen.add(fp)
                    found.append(fp)
    found.sort(key=lambda item: _rel_posix(proot, item))
    return found


def is_default_sidecar_entry(rel_posix: str) -> bool:
    if not rel_posix or rel_posix.startswith("/"):
        return False
    norm = rel_posix.replace("\\", "/")
    parts = norm.split("/")
    if not parts or any(not p or p in {".", ".."} for p in parts):
        return False
    low = [p.lower() for p in parts]
    if low[0] == "data" or low[-1].startswith(".") or any(p in _SKIP_DIR_NAMES or p.startswith(".") or p.endswith("-visual-audit") for p in low[:-1]):
        return False
    ext = Path(low[-1]).suffix
    if norm.startswith(("src/", "code/", "scripts/")):
        return ext in SCRIPT_EXTENSIONS
    if norm.startswith(("outputs/", "results/")) and ext in TABLE_EXTENSIONS and low[-1] not in _AUDIT_JSON_NAMES:
        return True
    return norm.startswith(("figures/", "outputs/figures/", "paper/figures/")) and ext in FIGURE_EXTENSIONS


def _summarize_delimited_bytes(raw: bytes, delimiter: str) -> dict[str, Any]:
    last_err: Exception | None = None
    for enc in _CSV_ENCODINGS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError as exc:
            last_err = exc
            continue
        try:
            reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
            header = next(reader, None)
            if header is None:
                return {"row_count": 0, "columns": [], "numeric_summary": {}}
            columns = [c.strip() for c in header]
            col_keys, seen = [], {}
            for idx, col in enumerate(columns):
                base = col or f"col_{idx}"
                cnt = seen.get(base, 0)
                seen[base] = cnt + 1
                col_keys.append(base if cnt == 0 else f"{base}_{cnt}")
            stats: dict[str, list[Any]] = {}
            rows = nf = ragged = 0
            nf_cols: set[str] = set()
            n_cols = len(col_keys)
            for row in reader:
                if not row or not any(c.strip() for c in row):
                    continue
                rows += 1
                ragged += int(len(row) != n_cols)
                for idx, cell in enumerate(row[:n_cols]):
                    s = cell.strip()
                    if not s:
                        continue
                    try:
                        val = float(s)
                    except ValueError:
                        continue
                    if not math.isfinite(val):
                        nf += 1
                        nf_cols.add(col_keys[idx])
                        continue
                    e = stats.get(col_keys[idx])
                    if e is None:
                        stats[col_keys[idx]] = [1, val, val]
                    else:
                        e[0] += 1
                        e[1], e[2] = min(e[1], val), max(e[2], val)
            warns = []
            if nf:
                warns.append(f"Table contains {nf} non-finite numeric cell(s) (NaN/Inf) in column(s): {', '.join(sorted(nf_cols))}.")
            if ragged:
                warns.append(f"Table contains {ragged} ragged row(s) whose column count differs from header ({n_cols}).")
            if enc == "latin-1":
                warns.append("Table decoded via lossy latin-1 fallback; non-ASCII text may be garbled.")
            out: dict[str, Any] = {
                "row_count": rows, "columns": columns,
                "numeric_summary": {k: {"count": int(v[0]), "min": v[1], "max": v[2]} for k, v in stats.items()},
                "encoding": enc, "encoding_fallback": enc == "latin-1", "non_finite_count": nf, "ragged_row_count": ragged,
            }
            if nf:
                out["non_finite_columns"] = sorted(nf_cols)
            if warns:
                out["data_quality_warnings"] = warns
            return out
        except csv.Error as exc:
            return {"row_count": 0, "columns": [], "numeric_summary": {}, "parse_error": str(exc)}
    return {"row_count": 0, "columns": [], "numeric_summary": {}, "parse_error": str(last_err) if last_err else "unable to decode table"}


def _summarize_json_bytes(raw: bytes) -> dict[str, Any]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return {"json_type": "invalid", "top_level_keys": [], "parse_error": str(exc)}
    nf = 0

    def _on_nf(tok: str) -> float:
        nonlocal nf
        nf += 1
        return float(tok)

    try:
        obj = json.loads(text, parse_constant=_on_nf)
    except json.JSONDecodeError as exc:
        return {"json_type": "invalid", "top_level_keys": [], "parse_error": str(exc)}
    if isinstance(obj, dict):
        out: dict[str, Any] = {"json_type": "dict", "top_level_keys": sorted(str(k) for k in obj), "key_count": len(obj)}
    elif isinstance(obj, list):
        out = {"json_type": "list", "top_level_keys": [], "item_count": len(obj)}
    else:
        out = {"json_type": type(obj).__name__, "top_level_keys": []}
    if nf:
        out["non_finite_count"] = nf
        out["data_quality_warnings"] = [f"JSON table contains {nf} non-finite numeric literal(s) (NaN/Infinity)."]
    return out


def _describe_table(project: Path, path: Path) -> dict[str, Any]:
    ext, raw = path.suffix.lower(), path.read_bytes()
    rec: dict[str, Any] = {"path": _rel_posix(project, path), "format": ext.lstrip("."), "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if ext in {".csv", ".tsv"}:
        rec.update(_summarize_delimited_bytes(raw, "," if ext == ".csv" else "\t"))
    elif ext == ".json":
        rec.update(_summarize_json_bytes(raw))
    return rec


def _extract_recorded_hashes(manifest: dict[str, Any]) -> dict[str, str]:
    sidecar = manifest.get("sidecar_artifacts")
    if not isinstance(sidecar, dict):
        return {}
    freeze = sidecar.get("freeze_sha256")
    if isinstance(freeze, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in freeze.items()):
        return dict(freeze)
    return {
        item["path"]: item["sha256"]
        for bucket in ("tables", "figures", "scripts")
        for item in (sidecar.get(bucket) if isinstance(sidecar.get(bucket), list) else ())
        if isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("sha256"), str)
    }


def _verify_against_manifest(project: Path, manifest_path: Path, current_freeze: dict[str, str]) -> dict[str, Any]:
    base_fail = {"status": "DRIFT", "verified": False, "drifted": [], "added": sorted(current_freeze), "drift_details": [], "tracked_count": 0, "manifest_path": str(manifest_path)}
    if not manifest_path.is_file():
        return {**base_fail, "missing": [_rel_posix(project, manifest_path)]}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {**base_fail, "missing": [_rel_posix(project, manifest_path)], "error": str(exc)}
    if not isinstance(manifest, dict) or not isinstance(manifest.get("sidecar_artifacts"), dict):
        return {**base_fail, "missing": ["sidecar_artifacts"]}
    recorded = _extract_recorded_hashes(manifest)
    drifted, missing, details, proot = [], [], [], project.resolve()
    for rel, exp in sorted(recorded.items()):
        act = current_freeze.get(rel)
        if act is None:
            cand = Path(rel)
            dp = (proot / cand).resolve() if not cand.is_absolute() else None
            if dp is not None and dp.is_relative_to(proot) and dp.is_file():
                act = _core_file_hash(dp)
            else:
                missing.append(rel)
                continue
        if act != exp:
            drifted.append(rel)
            details.append({"path": rel, "expected_sha256": exp, "actual_sha256": act})
    added = sorted(p for p in current_freeze if p not in recorded)
    empty = not recorded or not any(manifest["sidecar_artifacts"].get(k) for k in ("tables", "figures", "scripts"))
    verified = not empty and not drifted and not missing and not added
    return {
        "status": "PASS" if verified else "DRIFT", **({"error_code": "EMPTY_SIDECAR_MANIFEST"} if empty else {}),
        "verified": verified, "drifted": drifted, "missing": missing, "added": added,
        "drift_details": details, "tracked_count": len(recorded), "manifest_path": str(manifest_path),
    }


def collect_sidecar_manifest(
    project: Path, *, tables_dir: Path | None = None, figures_dir: Path | None = None,
    scripts_dir: Path | None = None, output: Path | None = None, verify: bool = False,
) -> dict[str, Any]:
    proot = Path(project).resolve()
    if not proot.is_dir():
        raise FileNotFoundError(f"Project directory does not exist: {proot}")
    mpath = (proot / "outputs" / "results-manifest.json").resolve() if output is None else (Path(output).resolve() if Path(output).is_absolute() else (proot / output).resolve())
    t_roots = _resolve_input_dir(proot, tables_dir) or [proot / "outputs" / "tables", proot / "outputs", proot / "results"]
    f_roots = _resolve_input_dir(proot, figures_dir) or [proot / "figures", proot / "outputs" / "figures", proot / "paper" / "figures"]
    s_roots = _resolve_input_dir(proot, scripts_dir) or [proot / "src", proot / "scripts", proot / "code"]
    t_paths = _scan_files(proot, t_roots, TABLE_EXTENSIONS, exclude_paths={mpath}, skip_manifest_names=True, allow_outside_project=tables_dir is not None)
    f_paths = _scan_files(proot, f_roots, FIGURE_EXTENSIONS, allow_outside_project=figures_dir is not None)
    s_paths = _scan_files(proot, s_roots, SCRIPT_EXTENSIONS, allow_outside_project=scripts_dir is not None)
    if verify:
        all_p = [*t_paths, *f_paths, *s_paths]
        hashes = _hash_files_parallel(all_p)
        return _verify_against_manifest(proot, mpath, dict(sorted((_rel_posix(proot, p), hashes[p]) for p in all_p)))
    hashes = _hash_files_parallel([*f_paths, *s_paths])
    tables = [_describe_table(proot, p) for p in t_paths]
    figures = [{"path": _rel_posix(proot, p), "format": p.suffix.lower().lstrip("."), "size_bytes": int(p.stat().st_size), "sha256": hashes[p]} for p in f_paths]
    scripts = [{"path": _rel_posix(proot, p), "format": p.suffix.lower().lstrip("."), "size_bytes": int(p.stat().st_size), "sha256": hashes[p]} for p in s_paths]
    freeze = dict(sorted((e["path"], e["sha256"]) for e in (*tables, *figures, *scripts)))
    now = utc_now()
    if mpath.is_file():
        loaded = json.loads(mpath.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Existing manifest must be a JSON object: {mpath}")
        if "manifest_version" in loaded and loaded["manifest_version"] != MANIFEST_VERSION:
            raise ValueError(f"Unsupported results-manifest version: {loaded['manifest_version']!r}")
        manifest = {"manifest_version": MANIFEST_VERSION, **loaded}
        pmeta = dict(manifest["project"]) if isinstance(manifest.get("project"), dict) else {}
        pmeta["name"] = str(pmeta.get("name") or "").strip() or proot.name
        pmeta["updated_at"] = now
        manifest["project"] = pmeta
        manifest["questions"] = manifest["questions"] if isinstance(manifest.get("questions"), dict) else {}
        manifest["change_log"] = manifest["change_log"] if isinstance(manifest.get("change_log"), list) else []
    else:
        manifest = {"manifest_version": MANIFEST_VERSION, "project": {"name": proot.name, "updated_at": now}, "questions": {}, "change_log": []}
    manifest["sidecar_artifacts"] = {"mode": "custom_sidecar", "collected_at": now, "tables": tables, "figures": figures, "scripts": scripts, "freeze_sha256": freeze}
    validate_manifest_against_schema(manifest)
    _core_atomic_write_json(mpath, manifest, sort_keys=False, allow_nan=False)
    dq_warns = [{"path": t["path"], "message": msg} for t in tables for msg in (*t.get("data_quality_warnings", ()), *([f"Parse error: {t['parse_error']}"] if t.get("parse_error") else ()))]
    return {"status": "COLLECTED", "manifest_path": str(mpath), "table_count": len(tables), "figure_count": len(figures), "script_count": len(scripts), "freeze_sha256": freeze, "data_quality_warnings": dq_warns}


def _print_utf8(text: str) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass
    print(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen manifest", description="Collect custom-script artifacts into outputs/results-manifest.json and verify SHA-256 hashes.")
    sub = parser.add_subparsers(dest="action", required=True)
    col = sub.add_parser("collect", help="Scan tables, figures, and scripts into results-manifest.json (or verify with --verify).")
    col.add_argument("project_pos", nargs="?", type=Path, default=None, metavar="PROJECT")
    col.add_argument("--project", dest="project_opt", type=Path, default=None)
    col.add_argument("--tables-dir", type=Path, default=None)
    col.add_argument("--figures-dir", type=Path, default=None)
    col.add_argument("--scripts-dir", type=Path, default=None)
    col.add_argument("--output", type=Path, default=None)
    col.add_argument("--verify", action="store_true")
    col.add_argument("--json", action="store_true", dest="as_json")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    if args.project_pos is not None and args.project_opt is not None and args.project_pos.resolve() != args.project_opt.resolve():
        print("Conflicting project arguments: specify either positional PROJECT or --project.", file=sys.stderr)
        return 2
    project = args.project_opt if args.project_opt is not None else args.project_pos
    if project is None or not project.is_dir():
        print(f"Missing or non-existent project directory: {project}", file=sys.stderr)
        return 2
    try:
        res = collect_sidecar_manifest(project, tables_dir=args.tables_dir, figures_dir=args.figures_dir, scripts_dir=args.scripts_dir, output=args.output, verify=bool(args.verify))
    except Exception as exc:
        print(f"Manifest collection failed: {exc}", file=sys.stderr)
        return 2
    if args.as_json:
        _print_utf8(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.verify:
        _print_utf8(f"[{res['status']}] manifest={res['manifest_path']} tracked={res.get('tracked_count', 0)} drifted={len(res['drifted'])} missing={len(res['missing'])} added={len(res['added'])}")
    else:
        _print_utf8(f"[{res['status']}] manifest={res['manifest_path']} tables={res['table_count']} figures={res['figure_count']} scripts={res['script_count']}")
        for w in res.get("data_quality_warnings", ()):
            _print_utf8(f"[WARN] {w['path']}: {w['message']}")
    return (0 if res["verified"] else 1) if args.verify else 0


if __name__ == "__main__":
    raise SystemExit(main())
