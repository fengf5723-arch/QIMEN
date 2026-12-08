"""Enforce the QIMEN Resource Contract in Skills and documentation.

Rules (see ``docs/contracts/resource-contract.md``):

1. A shared resource is referenced as ``<ROOT>/relative/path`` with a root that
   exists in the Runtime Contract.
2. A bare path such as ``scripts/plan_figures.py`` is only legal when the file
   really lives inside the Skill's own directory; otherwise it is ambiguous and
   must carry an explicit root.
3. A bare shared script name such as ``validate_state.py`` is ambiguous whenever
   the file resolves inside ``<BUNDLE_ROOT>/scripts`` but not inside the Skill.
4. Parent-directory guessing (``../../bundle``) is forbidden.
5. Machine-specific absolute paths are forbidden outside negative examples.

Negative examples are recognised by looking at the text *immediately before* a
token, not at the whole line: a line may both forbid a pattern and use a real
path.  The checker never guesses: anything it cannot classify is reported as an
``UNKNOWN`` finding and fails the run instead of silently passing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from _bootstrap import bootstrap_bundle  # noqa: E402

DEFAULT_ROOT = REPO_ROOT
bootstrap_bundle(__file__)

from cumcm_lab.contracts.roots import (  # noqa: E402
    AMBIGUOUS_BARE_DIRS,
    MACHINE_ABSOLUTE,
    PARENT_GUESS,
    REFERENCE,
    ROOT_SEMANTICS,
    parse_root_references,
    root_path,
)
from cumcm_lab.runtime.resources import RuntimeRoots  # noqa: E402

BACKTICKED = re.compile(r"`([^`\n]+)`")
NEGATIVE_CONTEXT = re.compile(
    r"禁止|不得|不要|不允许|是否没有|违规|反例|示例错误|拒绝|不接受|forbidden|must not|rejected|not allowed",
    re.I,
)
NEGATIVE_WINDOW = 40
#: A contract document must be able to quote the forms it forbids.  A line
#: carrying this marker is treated as a deliberate example and is not checked.
EXAMPLE_MARKER = "contract-example"
PLACEHOLDER_MARKERS = ("<", ">", "*", "{", "}", "...", "$")
BARE_SCRIPT_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.(?:py|ps1|cmd|json|yaml|md)$")
#: The same rule applies to unbackticked mentions, which are just as
#: unactionable for an agent as backticked ones.
UNBACKTICKED_SCRIPT = re.compile(r"(?<![`\w/.\-])([A-Za-z0-9_]+\.py)(?![`\w])")
MARKDOWN_LINK = re.compile(r"\]\(([^)\s]+)\)")
INSTALLER_GENERATED_RESOURCES = frozenset({
    ".venv/Scripts/python.exe",
    ".venv/bin/python",
    "runtime-local.json",
    "qimen-local.cmd",
    "thesis-local.cmd",
})


def is_installed_environment(root: Path, roots: RuntimeRoots) -> bool:
    """Return True when ``root`` is an installed bundle rather than an uninstalled tree."""

    if (root / "runtime-local.json").is_file() or (root / ".venv").is_dir():
        return True
    if (
        (root / "install.ps1").is_file()
        or (root / "scripts" / "install_canonical.ps1").is_file()
    ):
        return False
    if roots.repo_root is None:
        return True
    return False


def _installed_runtime_target_exists(base: Path, relative: str, *, installed: bool) -> bool:
    target = base / relative
    if target.exists():
        return True
    if not installed:
        return (
            (base / "scripts" / "install_canonical.ps1").is_file()
            or (base / "install.ps1").is_file()
        )
    if relative in {".venv/Scripts/python.exe", ".venv/bin/python"}:
        runtime_local = base / "runtime-local.json"
        if runtime_local.is_file():
            try:
                payload = json.loads(runtime_local.read_text(encoding="utf-8-sig"))
                python_path = payload.get("python")
                if python_path and Path(python_path).is_file():
                    return True
            except (OSError, ValueError, TypeError):
                return False
    return False


def _intra_skills_markdown_link(path: Path, line: str, start: int, end: int, roots: RuntimeRoots) -> bool:
    skills_root = (roots.bundle_root / ".agents" / "skills").resolve()
    try:
        path.resolve().relative_to(skills_root)
    except ValueError:
        return False
    for link_match in MARKDOWN_LINK.finditer(line):
        if link_match.start(1) <= start and end <= link_match.end(1):
            raw_target = link_match.group(1).split("#", 1)[0].strip()
            if not raw_target:
                return False
            candidate = (path.parent / raw_target).resolve()
            try:
                candidate.relative_to(skills_root)
            except ValueError:
                return False
            return candidate.is_file()
    return False


def skill_documents(root: Path) -> list[Path]:
    skill_root = root / ".agents" / "skills"
    if not skill_root.is_dir():
        return []
    documents: list[Path] = []
    for skill in sorted(skill_root.iterdir(), key=lambda item: item.name):
        if not skill.is_dir():
            continue
        documents.extend(sorted(skill.rglob("SKILL.md")))
        references = skill / "references"
        if references.is_dir():
            documents.extend(sorted(references.rglob("*.md")))
    return documents


def negative_example(line: str, position: int) -> bool:
    """True when ``position`` sits inside a documented negative example.

    The marker may precede or follow the token ("``../../bundle`` is
    forbidden", "rejected: ``F:\\...``"), so both sides are inspected.
    """

    before = line[max(0, position - NEGATIVE_WINDOW):position]
    after = line[position:position + NEGATIVE_WINDOW]
    return bool(NEGATIVE_CONTEXT.search(before) or NEGATIVE_CONTEXT.search(after))


def bare_shared_path(token: str, skill_directory: Path, roots: RuntimeRoots) -> dict | None:
    """Return a finding when a backticked token is an ambiguous shared resource."""

    cleaned = token.strip()
    if any(marker in cleaned for marker in PLACEHOLDER_MARKERS):
        return None
    if cleaned.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", cleaned):
        return None
    if " " in cleaned or cleaned.endswith("."):
        return None
    parts = cleaned.split("/")
    if len(parts) >= 2 and parts[0] in AMBIGUOUS_BARE_DIRS and re.search(r"\.[A-Za-z0-9]{1,8}$", parts[-1]):
        if skill_directory is not None and (skill_directory / cleaned).exists():
            return None
        return {
            "code": "AMBIGUOUS_BARE_PATH",
            "detail": cleaned,
            "hint": f"use <BUNDLE_ROOT>/{cleaned} for a shared resource, or "
                    f"<SKILL_ROOT>/{cleaned} when the file belongs to this Skill",
        }
    if len(parts) == 1 and BARE_SCRIPT_NAME.match(cleaned):
        bundle_scripts = roots.bundle_root / "scripts" / cleaned
        in_skill = skill_directory is not None and (skill_directory / cleaned).exists()
        if bundle_scripts.is_file() and not in_skill:
            return {
                "code": "AMBIGUOUS_BARE_PATH",
                "detail": cleaned,
                "hint": f"the file resolves to <BUNDLE_ROOT>/scripts/{cleaned}; "
                        "write the explicit root instead of a bare file name",
            }
    return None


def check_document(
    path: Path,
    roots: RuntimeRoots,
    skill_directory: Path | None,
    *,
    installed: bool = False,
) -> list[dict]:
    findings: list[dict] = []
    text = path.read_text(encoding="utf-8")
    relative = path.as_posix().replace("\\", "/")
    for index, line in enumerate(text.splitlines(), start=1):
        if EXAMPLE_MARKER in line:
            continue
        for match in REFERENCE.finditer(line):
            if negative_example(line, match.start()):
                continue
            for reference in parse_root_references(match.group(0)):
                if reference.root not in ROOT_SEMANTICS:
                    findings.append({
                        "code": "UNKNOWN_ROOT_PLACEHOLDER",
                        "file": relative,
                        "line": index,
                        "detail": reference.raw,
                    })
                    continue
                base = root_path(roots, reference.root)
                if base is None:
                    continue
                if (
                    reference.root == "BUNDLE_ROOT"
                    and reference.relative in INSTALLER_GENERATED_RESOURCES
                ):
                    exists = _installed_runtime_target_exists(
                        Path(base), reference.relative, installed=installed
                    )
                else:
                    exists = (Path(base) / reference.relative).exists()
                if not exists:
                    findings.append({
                        "code": "MISSING_RESOURCE",
                        "file": relative,
                        "line": index,
                        "detail": f"<{reference.root}>/{reference.relative}",
                    })
        for match in PARENT_GUESS.finditer(line):
            if negative_example(line, match.start()):
                continue
            if _intra_skills_markdown_link(path, line, match.start(), match.end(), roots):
                continue
            findings.append({
                "code": "PARENT_DIRECTORY_GUESS",
                "file": relative,
                "line": index,
                "detail": match.group(0),
            })
        for match in MACHINE_ABSOLUTE.finditer(line):
            if (
                match.start() > 0
                and line[match.start() - 1].isascii()
                and line[match.start() - 1].isalpha()
                and line[match.end():].startswith("/")
            ):
                continue
            if negative_example(line, match.start()):
                continue
            findings.append({
                "code": "MACHINE_ABSOLUTE_PATH",
                "file": relative,
                "line": index,
                "detail": match.group(0),
            })
        for match in BACKTICKED.finditer(line):
            if negative_example(line, match.start()):
                continue
            found = bare_shared_path(match.group(1), skill_directory, roots)
            if found is None:
                continue
            findings.append({**found, "file": relative, "line": index})
        for match in UNBACKTICKED_SCRIPT.finditer(line):
            if negative_example(line, match.start()):
                continue
            if any(match.group(1) == item for item in BACKTICKED.findall(line)):
                continue
            found = bare_shared_path(match.group(1), skill_directory, roots)
            if found is None:
                continue
            findings.append({**found, "file": relative, "line": index})
    return findings


def run(root: Path) -> dict:
    roots = RuntimeRoots.resolve(bundle_root=root)
    installed = is_installed_environment(root, roots)
    findings: list[dict] = []
    documents = skill_documents(root)
    for document in documents:
        skill_directory = None
        parts = document.parts
        if ".agents" in parts:
            marker = parts.index(".agents")
            if len(parts) > marker + 2:
                skill_directory = Path(*parts[: marker + 3])
        findings.extend(check_document(document, roots, skill_directory, installed=installed))
    contracts = root / "docs" / "contracts"
    if contracts.is_dir():
        for document in sorted(contracts.rglob("*.md")):
            findings.extend(check_document(document, roots, None, installed=installed))
    return {
        "check": "resource_contract",
        "root": root.as_posix(),
        "environment_mode": "installed" if installed else "source",
        "documents_scanned": len(documents),
        "roots": {name: (root_path(roots, name).as_posix() if root_path(roots, name) else None)
                  for name in ROOT_SEMANTICS},
        "findings": findings,
        "unknown_count": sum(1 for item in findings if item["code"] == "UNKNOWN_ROOT_PLACEHOLDER"),
        "passed": not findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run(args.root.resolve())
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for item in report["findings"]:
        print(f"{item['code']} {item['file']}:{item['line']} {item['detail']}")
    print(json.dumps({
        "check": report["check"],
        "documents_scanned": report["documents_scanned"],
        "finding_count": len(report["findings"]),
        "passed": report["passed"],
    }, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
