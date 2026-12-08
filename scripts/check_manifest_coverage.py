"""Check that the published inventory covers the tree it claims to describe.

``CANONICAL_MANIFEST.json`` and ``SHA256SUMS.txt`` are the release inventory.
They go stale silently whenever files appear, and a stale inventory is exactly
how a capability such as the fast-draft handoff can ship without being listed.
This gate recomputes coverage with the *same* rule the generator uses
(``scripts/canonical_manifest.py::source_files``) and reports:

* ``MANIFEST_COVERAGE_DRIFT``  -- files on disk that the manifest omits, or
  manifest rows that no longer exist on disk.
* ``MANIFEST_INVENTORY_DRIFT`` -- the manifest and ``SHA256SUMS.txt`` disagree
  about which files exist, or record different hashes for a file.
* ``MANIFEST_SELF_HASH_DRIFT`` -- the manifest's own digest in ``SHA256SUMS.txt``
  does not match the manifest on disk.
* ``MANIFEST_CONTENT_DRIFT``   -- a listed file's content or size changed after
  the inventory was written.
* ``MANIFEST_COVERAGE_DRIFT_AGAINST`` -- the same coverage question asked of
  another tree (``--against``), for example a release or install candidate.

The gate never rewrites the inventory: rebuilding is the release owner's act.
Anything it cannot read is reported as ``UNKNOWN`` and the run does not pass.
Exit codes: 0 pass, 1 fail, 2 unknown.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent

MANIFEST_NAME = "CANONICAL_MANIFEST.json"
SUMS_NAME = "SHA256SUMS.txt"

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_UNKNOWN = 2


def finding(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    """Build one finding record."""

    return {"code": code, "detail": detail, **extra}


def digest(path: Path) -> str:
    """Return the SHA-256 of a file's bytes."""

    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_source_rule() -> tuple[Any, str]:
    """Import the canonical inventory rule without ever invoking its writer."""

    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        import canonical_manifest
    except ImportError as exc:  # pragma: no cover - broken checkout
        return None, f"MANIFEST_RULE_UNREADABLE: {exc}"
    return canonical_manifest.source_files, ""


def disk_inventory(root: Path) -> tuple[dict[str, Path] | None, str]:
    """Return the file set that the canonical rule says must be listed."""

    source_files, error = load_source_rule()
    if source_files is None:
        return None, error
    try:
        paths = list(source_files(root))
    except OSError as exc:
        return None, f"MANIFEST_TREE_UNREADABLE: {type(exc).__name__}: {exc}"
    return {path.relative_to(root).as_posix(): path for path in paths}, ""


def read_manifest(path: Path) -> tuple[dict[str, dict[str, Any]] | None, str]:
    """Read inventory rows, keyed by repository-relative POSIX path."""

    if not path.is_file():
        return None, f"MANIFEST_MISSING: {path.as_posix()}"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"MANIFEST_UNREADABLE: {type(exc).__name__}: {exc}"
    if not isinstance(document, dict) or not isinstance(document.get("files"), list):
        return None, f"MANIFEST_SHAPE_INVALID: {path.as_posix()} has no 'files' array"
    rows: dict[str, dict[str, Any]] = {}
    for entry in document["files"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            return None, f"MANIFEST_SHAPE_INVALID: {path.as_posix()} has a malformed row"
        rows[entry["path"]] = entry
    return rows, ""


def read_sums(path: Path) -> tuple[dict[str, str] | None, str]:
    """Read ``sha256 <two spaces> path`` lines from a checksum inventory."""

    if not path.is_file():
        return None, f"SUMS_MISSING: {path.as_posix()}"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"SUMS_UNREADABLE: {type(exc).__name__}: {exc}"
    rows: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        if "  " not in line:
            return None, f"SUMS_SHAPE_INVALID: line {number} is not 'sha256  path'"
        recorded, name = line.split("  ", 1)
        name = name.lstrip("*")
        if name in rows:
            return None, f"SUMS_SHAPE_INVALID: line {number} repeats {name!r}"
        rows[name] = recorded
    return rows, ""


def coverage_findings(
    disk: dict[str, Path],
    rows: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compare the tree on disk with the inventory rows."""

    findings: list[dict[str, Any]] = []
    for path in sorted(set(disk) - set(rows)):
        findings.append(
            finding(
                "MANIFEST_COVERAGE_DRIFT",
                f"{path} exists on disk but is absent from {MANIFEST_NAME}",
                direction="missing_from_manifest",
                path=path,
            )
        )
    for path in sorted(set(rows) - set(disk)):
        findings.append(
            finding(
                "MANIFEST_COVERAGE_DRIFT",
                f"{path} is listed in {MANIFEST_NAME} but does not exist on disk",
                direction="listed_but_missing_on_disk",
                path=path,
            )
        )
    return findings


def inventory_findings(
    root: Path,
    manifest_path: Path,
    rows: dict[str, dict[str, Any]],
    sums: dict[str, str],
) -> list[dict[str, Any]]:
    """Compare the two inventories with each other and with the disk."""

    findings: list[dict[str, Any]] = []
    expected_sums_names = set(rows) | {MANIFEST_NAME}
    for path in sorted(expected_sums_names - set(sums)):
        findings.append(
            finding(
                "MANIFEST_INVENTORY_DRIFT",
                f"{path} is listed in {MANIFEST_NAME} but has no {SUMS_NAME} line",
                direction="missing_from_sums",
                path=path,
            )
        )
    for path in sorted(set(sums) - expected_sums_names):
        findings.append(
            finding(
                "MANIFEST_INVENTORY_DRIFT",
                f"{path} has a {SUMS_NAME} line but is absent from {MANIFEST_NAME}",
                direction="missing_from_manifest",
                path=path,
            )
        )
    for path in sorted(set(rows) & set(sums)):
        recorded = rows[path].get("sha256")
        if recorded != sums[path]:
            findings.append(
                finding(
                    "MANIFEST_INVENTORY_DRIFT",
                    f"{path} records {recorded} in {MANIFEST_NAME} and {sums[path]} in {SUMS_NAME}",
                    direction="hash_disagreement",
                    path=path,
                )
            )
    manifest_self = sums.get(MANIFEST_NAME)
    if manifest_self is None:
        findings.append(
            finding(
                "MANIFEST_SELF_HASH_DRIFT",
                f"{SUMS_NAME} has no self-hash line for {MANIFEST_NAME}",
                path=MANIFEST_NAME,
            )
        )
    elif manifest_self != digest(manifest_path):
        findings.append(
            finding(
                "MANIFEST_SELF_HASH_DRIFT",
                f"{MANIFEST_NAME} on disk hashes to {digest(manifest_path)}, "
                f"{SUMS_NAME} records {manifest_self}",
                path=MANIFEST_NAME,
            )
        )
    return findings


def content_findings(
    root: Path,
    disk: dict[str, Path],
    rows: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Verify recorded hashes and sizes against the files on disk."""

    findings: list[dict[str, Any]] = []
    for path in sorted(set(disk) & set(rows)):
        entry = rows[path]
        try:
            actual_hash = digest(disk[path])
            actual_size = disk[path].stat().st_size
        except OSError as exc:
            findings.append(
                finding(
                    "MANIFEST_CONTENT_DRIFT",
                    f"{path} unreadable: {type(exc).__name__}: {exc}",
                    path=path,
                )
            )
            continue
        if entry.get("sha256") != actual_hash:
            findings.append(
                finding(
                    "MANIFEST_CONTENT_DRIFT",
                    f"{path} changed after the inventory was written "
                    f"(recorded {entry.get('sha256')}, now {actual_hash})",
                    direction="sha256",
                    path=path,
                )
            )
        if entry.get("size") != actual_size:
            findings.append(
                finding(
                    "MANIFEST_CONTENT_DRIFT",
                    f"{path} size drift (recorded {entry.get('size')}, now {actual_size})",
                    direction="size",
                    path=path,
                )
            )
    return findings


def against_findings(
    against: Path,
    disk: dict[str, Path],
    rows: dict[str, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Compare inventory coverage with another tree or published inventory.

    Semantics are deliberately narrow so that a legitimately smaller candidate
    is not reported: every comparison is about *coverage of the same content*.
    For a directory, the other tree's own coverage is checked, and every file
    present in both trees must be listed by both inventories.  For a file, the
    two published listings are compared entry by entry.
    """

    summary: dict[str, Any] = {"against": against.as_posix()}
    if against.is_file():
        other_names: set[str] | None
        if against.suffix.lower() == ".json":
            other_rows, error = read_manifest(against)
            other_names = set(other_rows) if other_rows is not None else None
        else:
            other_sums, error = read_sums(against)
            # A checksum inventory legitimately carries the manifest self-line,
            # which is not a covered source file.
            other_names = set(other_sums) - {MANIFEST_NAME} if other_sums is not None else None
        if other_names is None:
            return (
                "UNKNOWN",
                [finding("MANIFEST_AGAINST_UNREADABLE", error, path=against.as_posix())],
                summary,
            )
        summary.update(
            {
                "kind": "listing",
                "against_entries": len(other_names),
                "our_entries": len(rows),
            }
        )
        findings: list[dict[str, Any]] = []
        for path in sorted(set(rows) - other_names):
            findings.append(
                finding(
                    "MANIFEST_COVERAGE_DRIFT_AGAINST",
                    f"{path} is published here but not by {against.as_posix()}",
                    direction="listed_only_here",
                    path=path,
                )
            )
        for path in sorted(other_names - set(rows)):
            findings.append(
                finding(
                    "MANIFEST_COVERAGE_DRIFT_AGAINST",
                    f"{path} is published by {against.as_posix()} but not here",
                    direction="listed_only_there",
                    path=path,
                )
            )
        return ("FAIL" if findings else "PASS"), findings, summary

    if not against.is_dir():
        return (
            "UNKNOWN",
            [
                finding(
                    "MANIFEST_AGAINST_MISSING",
                    f"{against.as_posix()} is neither a file nor a directory",
                )
            ],
            summary,
        )

    other_disk, disk_error = disk_inventory(against)
    if other_disk is None:
        return (
            "UNKNOWN",
            [finding("MANIFEST_AGAINST_UNREADABLE", disk_error, path=against.as_posix())],
            summary,
        )
    other_rows, manifest_error = read_manifest(against / MANIFEST_NAME)
    if other_rows is None:
        return (
            "UNKNOWN",
            [finding("MANIFEST_AGAINST_UNREADABLE", manifest_error, path=against.as_posix())],
            summary,
        )

    summary.update(
        {
            "kind": "tree",
            "against_files": len(other_disk),
            "against_entries": len(other_rows),
            "shared_files": len(set(disk) & set(other_disk)),
        }
    )
    findings = []
    for path in sorted(set(other_disk) - set(other_rows)):
        findings.append(
            finding(
                "MANIFEST_COVERAGE_DRIFT_AGAINST",
                f"{path} exists under {against.as_posix()} but is absent from its {MANIFEST_NAME}",
                direction="unlisted_in_against",
                path=path,
            )
        )
    for path in sorted(set(other_rows) - set(other_disk)):
        findings.append(
            finding(
                "MANIFEST_COVERAGE_DRIFT_AGAINST",
                f"{path} is listed by {against.as_posix()} but does not exist there",
                direction="stale_row_in_against",
                path=path,
            )
        )
    for path in sorted(set(disk) & set(other_disk)):
        here = path in rows
        there = path in other_rows
        if here != there:
            findings.append(
                finding(
                    "MANIFEST_COVERAGE_DRIFT_AGAINST",
                    f"{path} exists in both trees but is listed "
                    f"{'here only' if here else 'by ' + against.as_posix() + ' only'}",
                    direction="coverage_mismatch_on_shared_file",
                    path=path,
                )
            )
    return ("FAIL" if findings else "PASS"), findings, summary


def run(root: Path, against: Path | None = None) -> dict[str, Any]:
    """Run the coverage gate against ``root``."""

    manifest_path = root / MANIFEST_NAME
    sums_path = root / SUMS_NAME
    checks: list[dict[str, Any]] = []

    def add(check: str, status: str, findings: list[dict[str, Any]], **extra: Any) -> None:
        checks.append(
            {
                "check": check,
                "status": status,
                "finding_count": len(findings),
                "findings": findings,
                **extra,
            }
        )

    disk, disk_error = disk_inventory(root)
    rows, manifest_error = read_manifest(manifest_path)
    sums, sums_error = read_sums(sums_path)

    if disk is None:
        add("tree_coverage", "UNKNOWN", [finding("MANIFEST_TREE_UNREADABLE", disk_error)])
    elif rows is None:
        add("tree_coverage", "UNKNOWN", [finding("MANIFEST_UNREADABLE", manifest_error)])
    else:
        findings = coverage_findings(disk, rows)
        add(
            "tree_coverage",
            "FAIL" if findings else "PASS",
            findings,
            listed_files=len(rows),
            disk_files=len(disk),
        )

    if rows is None or sums is None:
        add(
            "inventory_consistency",
            "UNKNOWN",
            [finding("MANIFEST_INVENTORY_UNDECIDABLE", manifest_error or sums_error)],
        )
    else:
        findings = inventory_findings(root, manifest_path, rows, sums)
        add(
            "inventory_consistency",
            "FAIL" if findings else "PASS",
            findings,
            manifest_entries=len(rows),
            sums_entries=len(sums),
        )

    if disk is None or rows is None:
        add(
            "recorded_content",
            "UNKNOWN",
            [finding("MANIFEST_CONTENT_UNDECIDABLE", disk_error or manifest_error)],
        )
    else:
        findings = content_findings(root, disk, rows)
        add("recorded_content", "FAIL" if findings else "PASS", findings)

    if against is None:
        add(
            "against_tree",
            "PASS",
            [],
            against=None,
            note="no --against tree supplied; cross-tree coverage was not evaluated",
        )
    else:
        status, findings, summary = against_findings(against, disk or {}, rows or {})
        add("against_tree", status, findings, **summary)

    findings = [entry for check in checks for entry in check["findings"]]
    statuses = {check["status"] for check in checks}
    if "FAIL" in statuses:
        status = "FAIL"
    elif "UNKNOWN" in statuses:
        status = "UNKNOWN"
    else:
        status = "PASS"
    return {
        "check": "manifest_coverage",
        "root": root.as_posix(),
        "manifest": MANIFEST_NAME,
        "sums": SUMS_NAME,
        "counts": {
            "listed_files": len(rows) if rows is not None else None,
            "sums_entries": len(sums) if sums is not None else None,
            "disk_files": len(disk) if disk is not None else None,
        },
        "checks": checks,
        "findings": findings,
        "finding_count": len(findings),
        "failed_checks": sum(1 for check in checks if check["status"] == "FAIL"),
        "unknown_checks": sum(1 for check in checks if check["status"] == "UNKNOWN"),
        "status": status,
        "passed": status == "PASS",
    }


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument(
        "--against",
        type=Path,
        help="another tree root, or a published CANONICAL_MANIFEST.json / SHA256SUMS.txt",
    )
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    """Run the gate and report every finding."""

    args = parse_args()
    report = run(
        args.root.resolve(),
        args.against.expanduser().resolve() if args.against else None,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for check in report["checks"]:
        for item in check["findings"]:
            print(f"[{check['status']}] {item['code']} {item['detail']}")
    print(
        json.dumps(
            {
                "check": report["check"],
                "status": report["status"],
                "counts": report["counts"],
                "failed_checks": report["failed_checks"],
                "unknown_checks": report["unknown_checks"],
                "finding_count": report["finding_count"],
                "passed": report["passed"],
            },
            ensure_ascii=False,
        )
    )
    if report["status"] == "PASS":
        return EXIT_PASS
    return EXIT_FAIL if report["status"] == "FAIL" else EXIT_UNKNOWN


if __name__ == "__main__":
    raise SystemExit(main())
