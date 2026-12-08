"""Check that documentation still describes the repository it ships with.

Documentation drift is quiet: a README keeps claiming "37 check scripts" after
the 38th script lands, and a doc keeps linking a file that was renamed.  This
gate compares three kinds of claim against the tree on disk:

1. Declared counts -- ``N 个检查脚本``, ``N 个技能``, ``N Skills``,
   ``N 个绘图模板`` -- against the real number of files and Skill directories.
2. Repository-relative paths written in ``README.md``, ``AGENTS.md`` and
   ``docs/`` -- every referenced path must exist, and a missing one is reported
   with its file and line.
3. Relative Markdown links and images in those documents plus the
   qimen-typesetter README -- every target must resolve.

A path reference is only judged when it really claims a file in this tree:
concrete file names carrying a known extension are checked, while directory
mentions, glob and prefix patterns (``qimen-*``, ``test_*``), prose slashes such
as ``human/Nature``, paths rooted in another root placeholder
(``<BUNDLE_ROOT>/scripts/...`` is resolved by the Resource Contract, not here),
line-anchored citations to another document, references the document itself
marks as absent or foreign ("excluded from this work"), and quoted string
literals inside JSON/YAML example fences (data owned by the example) are
excluded.  Every exclusion is recorded in the report under
``excluded_references`` with its reason, so nothing is skipped silently.

A claim the gate cannot evaluate is reported as ``UNKNOWN`` and never passes;
a rule whose declaration disappeared entirely is also ``UNKNOWN``, because the
gate can then no longer prove anything.  Exit codes: 0 pass, 1 fail, 2 unknown.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any, Iterable

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

TYPESETTER = Path(".agents") / "skills" / "qimen-typesetter"
CHECKS_DIR = TYPESETTER / "scripts" / "checks"
FIGURES_TEMPLATES_FILE = Path("src") / "cumcm_lab" / "figures" / "templates.py"
FIGURES_COMPOSITE_FILE = Path("src") / "cumcm_lab" / "figures" / "composite_templates.py"
HISTORICAL_AUDIT_BANNER = "> Historical capability evidence retained"

#: Documents whose repository-relative path claims are verified.
PATH_DOCUMENTS = ("README.md", "AGENTS.md")
PATH_DOCUMENT_GLOBS = ("docs/**/*.md",)
#: Documents whose relative links and images are verified.
LINK_DOCUMENTS = (*PATH_DOCUMENTS, (TYPESETTER / "README.md").as_posix())
LINK_DOCUMENT_GLOBS = PATH_DOCUMENT_GLOBS
#: Documents whose declared counts are verified, including every Skill document.
COUNT_DOCUMENTS = ("README.md", "AGENTS.md")
COUNT_DOCUMENT_GLOBS = (
    "*.md",
    "docs/**/*.md",
    "release/**/*.md",
    "integrations/**/*.md",
    ".agents/skills/**/*.md",
)

#: First path segments that can only be a repository-relative reference.
ROOT_SEGMENTS = (
    ".agents",
    "assets",
    "benchmarks",
    "config",
    "constraints",
    "docs",
    "evals",
    "examples",
    "human",
    "integrations",
    "knowledge",
    "references",
    "release",
    "schemas",
    "scripts",
    "src",
    "templates",
    "tests",
    "workspace",
)
SEGMENT = r"[A-Za-z0-9_.@%\u4e00-\u9fff-]+"
PATH_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_./\\-])("
    + "|".join(re.escape(segment) for segment in ROOT_SEGMENTS)
    + r")/(?:"
    + SEGMENT
    + r"/)*"
    + SEGMENT
    + r"/?"
)
PLACEHOLDER = re.compile(r"[<>{}*?$]|\.\.\.|\.\./")
#: A reference the document itself labels as absent or belonging elsewhere is a
#: statement about something other than this tree, not a broken path claim.
NEGATIVE_CONTEXT = re.compile(
    r"禁止|不得|不要|不允许|反例|示例错误|不存在|未包含|缺失|排除|不在本次|"
    r"forbidden|must not|absent|missing|excluded|exclude|not included|removed|another worktree",
    re.I,
)
NEGATIVE_WINDOW = 40
#: ``path.md:61`` is a citation into another document, not a resource pointer.
LINE_CITATION = re.compile(r":\d+")
#: Fenced blocks in these languages hold data examples: a quoted string inside
#: them is owned by the example (for example an external provider descriptor),
#: not a claim about this repository.
DATA_LANGUAGES = {"json", "jsonc", "yaml", "yml", "toml", "xml", "csv", "ini"}
FENCE = re.compile(r"^\s*(?:```+|~~~+)\s*([A-Za-z0-9_+-]*)")
#: Only concrete file references are judged; directory mentions, glob prefixes
#: and prose slashes are not path claims.
FILE_EXTENSIONS = (
    ".md", ".py", ".json", ".yaml", ".yml", ".txt", ".csv", ".tex", ".ps1",
    ".cmd", ".sh", ".toml", ".cfg", ".ini", ".jpg", ".jpeg", ".png", ".pdf",
    ".svg", ".sty", ".cls", ".bib", ".ipynb", ".js", ".ts",
)
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SKIPPED_LINK_PREFIXES = ("http://", "https://", "mailto:", "#", "data:")
IGNORED_ROOTS = {"work", "outputs", "reports", "workspace", "dist", "build", "tmp"}

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_UNKNOWN = 2

DOC_CHECK_SCRIPTS = "check_script_count"
DOC_SKILLS = "skill_count"
DOC_TEMPLATES = "template_count"
DOC_READABLE = "document_readability"
DOC_PATHS = "documented_paths"
DOC_LINKS = "documented_links"


def finding(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    """Build one finding record."""

    return {"code": code, "detail": detail, **extra}


def outcome(check: str, status: str, findings: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    """Wrap one check as a report entry."""

    return {
        "check": check,
        "status": status,
        "finding_count": len(findings),
        "findings": findings,
        **extra,
    }


def check_script_count(root: Path) -> int:
    """Return the real number of ``check_*.py`` gate scripts."""

    directory = root / CHECKS_DIR
    if not directory.is_dir():
        return 0
    return sum(1 for path in directory.glob("check_*.py") if path.is_file())


def skill_count(root: Path) -> int:
    """Return the real number of Skill directories, matching check_structure."""

    directory = root / ".agents" / "skills"
    if not directory.is_dir():
        return 0
    return sum(1 for path in directory.iterdir() if path.is_dir() and (path / "SKILL.md").is_file())


def _dict_literal_key_count(path: Path, target_name: str) -> int:
    """Count explicit non-unpacked keys in a top-level dict literal assignment."""

    if not path.is_file():
        return 0
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return 0
    for node in tree.body:
        value = None
        if isinstance(node, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == target_name for target in node.targets):
                value = node.value
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == target_name:
                value = node.value
        if isinstance(value, ast.Dict):
            return sum(1 for key in value.keys if key is not None)
    return 0


def template_count(root: Path) -> int:
    """Return the real number of native QIMEN Matplotlib figure templates."""

    base_count = _dict_literal_key_count(root / FIGURES_TEMPLATES_FILE, "TEMPLATE_RENDERERS")
    composite_count = _dict_literal_key_count(
        root / FIGURES_COMPOSITE_FILE, "COMPOSITE_TEMPLATE_RENDERERS"
    )
    return base_count + composite_count


COUNT_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "release_gate_checks",
        "check": DOC_CHECK_SCRIPTS,
        "pattern": re.compile(r"(\d+)\s*个[^\s，。、）)：:]{0,6}检查脚本"),
        "counter": check_script_count,
        "subject": "check_*.py gate scripts",
    },
    {
        "id": "skills",
        "check": DOC_SKILLS,
        "pattern": re.compile(r"(\d+)\s*个\s*(?:正式\s*)?(?:Skill|技能)"),
        "counter": skill_count,
        "subject": "Skill directories",
    },
    {
        "id": "skills_en",
        "check": DOC_SKILLS,
        "pattern": re.compile(r"(\d+)\s+(?:`[^`]+`\s+)?Skills\b"),
        "counter": skill_count,
        "subject": "Skill directories",
    },
    {
        "id": "figure_templates",
        "check": DOC_TEMPLATES,
        "pattern": re.compile(r"(\d+)\s*个[^，。、）)0-9]{0,14}?绘图模板"),
        "counter": template_count,
        "subject": "Python figure templates",
    },
)


def markdown_documents(root: Path, names: Iterable[str], globs: Iterable[str]) -> list[Path]:
    """Resolve an explicit document list plus glob patterns, deterministically."""

    documents: dict[str, Path] = {}
    for name in names:
        path = root / name
        if path.is_file():
            documents[path.as_posix()] = path
    for pattern in globs:
        for path in sorted(root.glob(pattern)):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if relative.parts[0] in IGNORED_ROOTS or "__pycache__" in relative.parts:
                continue
            documents[path.as_posix()] = path
    return [documents[key] for key in sorted(documents)]


def iter_lines(path: Path) -> Iterable[tuple[int, str]]:
    """Yield ``(line_number, text)`` for a document.

    Unreadable documents are reported by :func:`unreadable_findings` instead of
    being skipped silently here.
    """

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    for number, line in enumerate(text.splitlines(), start=1):
        yield number, line


def unreadable_findings(root: Path, documents: Iterable[Path]) -> list[dict[str, Any]]:
    """Report documents the gate cannot read, so no claim goes unchecked silently."""

    findings: list[dict[str, Any]] = []
    for document in documents:
        try:
            document.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(
                finding(
                    "DOC_UNREADABLE",
                    f"{document.relative_to(root).as_posix()} cannot be read: "
                    f"{type(exc).__name__}: {exc}",
                    file=document.relative_to(root).as_posix(),
                )
            )
    return findings


def iter_fenced_lines(path: Path) -> Iterable[tuple[int, str, str]]:
    """Yield ``(line_number, text, fence_language)`` for a document."""

    fence: str = ""
    for number, line in iter_lines(path):
        match = FENCE.match(line)
        if match:
            fence = "" if fence else match.group(1).lower()
            yield number, line, ""
            continue
        yield number, line, fence


def is_concrete_file(token: str) -> bool:
    """True when a token names a file rather than a directory or a pattern."""

    name = token.rstrip("/").rsplit("/", 1)[-1]
    if name.endswith(("-", "_")):
        return False
    return "." in name and name.endswith(FILE_EXTENSIONS)


def quoted_literal(line: str, start: int, end: int) -> bool:
    """True when the token is a quoted string literal."""

    before = line[start - 1] if start > 0 else ""
    after = line[end] if end < len(line) else ""
    return before in {'"', "'"} and after in {'"', "'"}


def is_historical_audit_document(path: Path) -> bool:
    """True when a document declares itself as a retained historical audit snapshot."""

    for _, line in iter_lines(path):
        stripped = line.strip()
        if not stripped:
            continue
        return stripped.startswith(HISTORICAL_AUDIT_BANNER)
    return False


def path_references(
    root: Path,
    documents: Iterable[Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return missing-path findings and the audited exclusion list."""

    findings: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for document in documents:
        relative = document.relative_to(root).as_posix()
        historical_audit = is_historical_audit_document(document)
        for number, line, fence in iter_fenced_lines(document):
            for match in PATH_TOKEN.finditer(line):
                token = match.group(0).rstrip(".,;:)]}`\"'、。，；：）")
                location = f"{relative}:{number}"
                if PLACEHOLDER.search(token):
                    excluded.append(
                        finding("DOC_REFERENCE_PLACEHOLDER", f"{location} {token}", reason="placeholder")
                    )
                    continue
                if not is_concrete_file(token):
                    excluded.append(
                        finding(
                            "DOC_REFERENCE_NOT_A_FILE",
                            f"{location} {token}",
                            reason="directory mention, pattern or prose slash rather than a file",
                        )
                    )
                    continue
                if LINE_CITATION.match(line[match.end() :]):
                    excluded.append(
                        finding(
                            "DOC_REFERENCE_LINE_CITATION",
                            f"{location} {token}",
                            reason="citation anchored to a line of another document",
                        )
                    )
                    continue
                window = line[max(0, match.start() - NEGATIVE_WINDOW) : match.start()]
                if NEGATIVE_CONTEXT.search(window):
                    excluded.append(
                        finding(
                            "DOC_REFERENCE_MARKED_ABSENT",
                            f"{location} {token}",
                            reason="the document states this reference is absent or belongs to another tree",
                        )
                    )
                    continue
                if fence in DATA_LANGUAGES and quoted_literal(line, match.start(), match.end()):
                    excluded.append(
                        finding(
                            "DOC_REFERENCE_EXAMPLE_DATA",
                            f"{location} {token}",
                            reason=f"quoted data value inside a {fence} example block",
                        )
                    )
                    continue
                if not (root / token.rstrip("/")).exists():
                    if historical_audit:
                        excluded.append(
                            finding(
                                "DOC_REFERENCE_HISTORICAL_AUDIT",
                                f"{location} {token}",
                                reason="historical pre-development audit document marked as non-current",
                            )
                        )
                        continue
                    findings.append(
                        finding(
                            "DOC_PATH_MISSING",
                            f"{location} references {token} which does not exist",
                            file=relative,
                            line=number,
                            path=token,
                        )
                    )
    return findings, excluded


def declared_count_findings(
    root: Path,
    rule: dict[str, Any],
    declarations: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Compare one rule's declarations with the real count."""

    if not declarations:
        return (
            "UNKNOWN",
            [
                finding(
                    "DOC_DECLARATION_MISSING",
                    f"no document declares the number of {rule['subject']}, "
                    "so the documentation claim cannot be checked",
                )
            ],
        )
    actual = rule["counter"](root)
    if actual == 0:
        return (
            "UNKNOWN",
            [
                finding(
                    "DOC_ACTUAL_COUNT_UNDECIDABLE",
                    f"no {rule['subject']} found under {root.as_posix()}",
                )
            ],
        )
    findings = []
    for declaration in declarations:
        if declaration["declared"] != actual:
            findings.append(
                finding(
                    "DOC_COUNT_DRIFT",
                    f"{declaration['file']}:{declaration['line']} declares "
                    f"{declaration['declared']} {rule['subject']} but {actual} exist "
                    f"({declaration['text']!r})",
                    file=declaration["file"],
                    line=declaration["line"],
                    declared=declaration["declared"],
                    actual=actual,
                )
            )
    return ("FAIL" if findings else "PASS"), findings


def count_checks(root: Path) -> list[dict[str, Any]]:
    """Run every declared-count rule and group findings per check id.

    A phrasing that no document uses cannot drift, so it neither passes nor
    fails on its own; a check whose every phrasing is absent is ``UNKNOWN``,
    because the gate then has no claim to compare with the tree.
    """

    documents = markdown_documents(root, COUNT_DOCUMENTS, COUNT_DOCUMENT_GLOBS)
    grouped: dict[str, list[dict[str, Any]]] = {}
    statuses: dict[str, str] = {}
    declaration_counts: dict[str, int] = {}
    for rule in COUNT_RULES:
        declarations: list[dict[str, Any]] = []
        for document in documents:
            relative = document.relative_to(root).as_posix()
            for number, line in iter_lines(document):
                for match in rule["pattern"].finditer(line):
                    declarations.append(
                        {
                            "file": relative,
                            "line": number,
                            "declared": int(match.group(1)),
                            "text": match.group(0),
                        }
                    )
        declaration_counts[rule["id"]] = len(declarations)
        if not declarations:
            grouped.setdefault(rule["check"], [])
            statuses.setdefault(rule["check"], "UNKNOWN")
            continue
        status, findings = declared_count_findings(root, rule, declarations)
        grouped.setdefault(rule["check"], []).extend(findings)
        current = statuses.get(rule["check"])
        if current is None or (current == "PASS" and status != "PASS"):
            statuses[rule["check"]] = status

    checks: list[dict[str, Any]] = []
    for check in (DOC_CHECK_SCRIPTS, DOC_SKILLS, DOC_TEMPLATES):
        findings = grouped.get(check, [])
        status = statuses.get(check, "UNKNOWN")
        if status == "UNKNOWN" and not findings:
            rule_ids = [rule["id"] for rule in COUNT_RULES if rule["check"] == check]
            absent = ", ".join(rule_ids)
            findings = [
                finding(
                    "DOC_DECLARATION_MISSING",
                    f"no document declares this count ({absent}), so the claim cannot be checked",
                )
            ]
        checks.append(
            outcome(
                check,
                status,
                findings,
                declarations={
                    rule["id"]: declaration_counts[rule["id"]]
                    for rule in COUNT_RULES
                    if rule["check"] == check
                },
            )
        )
    return checks


def link_findings(root: Path, documents: Iterable[Path]) -> list[dict[str, Any]]:
    """Report relative Markdown links and images that do not resolve."""

    findings: list[dict[str, Any]] = []
    for document in documents:
        relative = document.relative_to(root).as_posix()
        for number, line in iter_lines(document):
            for match in MARKDOWN_LINK.finditer(line):
                target = match.group(1).strip()
                if target.startswith(SKIPPED_LINK_PREFIXES) or target.startswith("/"):
                    continue
                if PLACEHOLDER.search(target):
                    continue
                clean = target.split("#", 1)[0]
                if not clean:
                    continue
                if not (document.parent / clean).resolve().exists():
                    findings.append(
                        finding(
                            "DOC_LINK_UNRESOLVED",
                            f"{relative}:{number} links {target} which does not resolve",
                            file=relative,
                            line=number,
                            target=target,
                        )
                    )
    return findings


def run(root: Path) -> dict[str, Any]:
    """Run the documentation drift gate against ``root``."""

    checks: list[dict[str, Any]] = list(count_checks(root))

    scorched = markdown_documents(
        root,
        LINK_DOCUMENTS + COUNT_DOCUMENTS,
        (*LINK_DOCUMENT_GLOBS, *COUNT_DOCUMENT_GLOBS),
    )
    readability = unreadable_findings(root, scorched)
    checks.append(
        outcome(
            DOC_READABLE,
            "FAIL" if readability else "PASS",
            readability,
            documents_scanned=len(scorched),
        )
    )

    path_documents = markdown_documents(root, PATH_DOCUMENTS, PATH_DOCUMENT_GLOBS)
    excluded: list[dict[str, Any]] = []
    if not path_documents:
        checks.append(
            outcome(
                DOC_PATHS,
                "UNKNOWN",
                [finding("DOC_PATHS_UNDECIDABLE", "no README.md, AGENTS.md or docs/*.md found")],
            )
        )
    else:
        findings, excluded = path_references(root, path_documents)
        checks.append(
            outcome(
                DOC_PATHS,
                "FAIL" if findings else "PASS",
                findings,
                documents_scanned=len(path_documents),
                excluded_count=len(excluded),
            )
        )

    link_documents = markdown_documents(root, LINK_DOCUMENTS, LINK_DOCUMENT_GLOBS)
    if not link_documents:
        checks.append(
            outcome(
                DOC_LINKS,
                "UNKNOWN",
                [finding("DOC_LINKS_UNDECIDABLE", "no linkable document found")],
            )
        )
    else:
        findings = link_findings(root, link_documents)
        checks.append(
            outcome(
                DOC_LINKS,
                "FAIL" if findings else "PASS",
                findings,
                documents_scanned=len(link_documents),
            )
        )

    findings = [entry for check in checks for entry in check["findings"]]
    statuses = {check["status"] for check in checks}
    if "FAIL" in statuses:
        status = "FAIL"
    elif "UNKNOWN" in statuses:
        status = "UNKNOWN"
    else:
        status = "PASS"
    return {
        "check": "documentation_drift",
        "root": root.as_posix(),
        "actual_counts": {
            "check_scripts": check_script_count(root),
            "skills": skill_count(root),
            "figure_templates": template_count(root),
        },
        "checks": checks,
        "findings": findings,
        "excluded_references": excluded,
        "finding_count": len(findings),
        "excluded_count": len(excluded),
        "failed_checks": sum(1 for check in checks if check["status"] == "FAIL"),
        "unknown_checks": sum(1 for check in checks if check["status"] == "UNKNOWN"),
        "status": status,
        "passed": status == "PASS",
    }


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    """Run the gate and report every finding."""

    args = parse_args()
    report = run(args.root.resolve())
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
                "actual_counts": report["actual_counts"],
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
