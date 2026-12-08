"""Check that every state name a Skill document requires has a legal writer.

The defect this gate exists for
--------------------------------

A Skill text may ask an agent to "set ``X``".  If QIMEN has no legal path that
writes ``X``, the instruction is impossible to follow and the agent has to
invent the value.  ``STOP_USER_REASONING_PATH`` was such a name: it is a derived
``StateSnapshot`` field, so the only legal way to make it true is to enter
``USER_INSIGHT_REQUIRED`` - not to assign it.

How a name is judged
--------------------

Every upper-snake token in the scanned corpus is looked up in the machine
readable registry ``cumcm_lab.contracts.state_fields`` (see
``docs/contracts/state-contract.md``).  The registry classifies each name as
``derived``, ``writable`` or ``readonly`` and names the code that declares it and
the code that writes it.

* ``derived``  - computed by the named writer.  A document must describe the
  derivation.  Any assignment (``NAME = true``), with or without an obligation
  cue, is a failure: ``DERIVED_FIELD_DIRECT_ASSIGNMENT``.
* ``writable`` - a named, precondition-checking API accepts it.  A document may
  ask for it; the writer reference must resolve in the real tree.
* ``readonly`` - constant or documentation label.  An assignment under an
  obligation cue is a failure: ``READONLY_FIELD_DIRECT_ASSIGNMENT`` (restating a
  constant's own value, as ``MAX_VISUAL_REPAIR_ROUNDS = 3`` does, is allowed
  because it asserts no new state).  Reporting the label is allowed and is
  recorded as a label row.

Detection is a closed set of patterns (see ``REQUIREMENT_PATTERNS`` below):
assignment with an obligation cue, enum field declaration, and a production verb
directly in front of the token.  Tokens followed by a file extension are file
names, not state names, and are ignored.  A single-word token is only judged when
the registry knows it, so acronyms in prose do not create noise.

Failure modes (non-zero exit)
-----------------------------

* an unregistered name appears in a write context (``UNKNOWN``);
* a registered name whose declared definition or writer does not exist in the
  real tree (``REGISTRY_*``);
* a document assigning a derived or read-only name under an obligation cue.

``--allow-unknown`` downgrades only the ``UNKNOWN`` rows to warnings and prints
an explicit warning line; it never downgrades the other two.

The script never treats "cannot decide" as a pass.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

SKILL_DOC_GLOB = ".agents/skills/*/SKILL.md"
REFERENCE_DOC_GLOBS: tuple[str, ...] = ("references/**/*.md", ".agents/skills/*/references/refine-mode.md")

#: Upper snake token: the canonical shape of a QIMEN state or field name.
SNAKE_TOKEN = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)(?![A-Za-z0-9_])")
#: Single-word upper token: judged only when the registry knows it (VALIDATED, REVIEWED...).
PLAIN_TOKEN = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]{2,})(?![A-Za-z0-9_])")
#: ``NAME.md`` is a file, not a state name.
FILE_SUFFIX = re.compile(
    r"^\.(?:md|json|ya?ml|py|txt|csv|jsonl|tsv|svg|pdf|docx|tex|bib|sh|cfg|ini|log)\b"
)

ASSIGN_LITERAL = re.compile(
    r"[ \t]{0,2}(?:=|:=|\uff1d)[ \t]{0,2}"
    r"(?:true|false|True|False|TRUE|FALSE|\u771f|\u5047|\d+)\b"
)
FIELD_DECLARATION = re.compile(r"(?::|\uff1a)\s*([A-Z0-9_<>|-]{2,})")
OBLIGATION_CUE = re.compile(
    r"\u5fc5\u987b|\u5e94\u5f53|\u987b|\u9700\u8981|\u4e0d\u5f97|\u7981\u6b62|\u4e0d\u5f97|"
    r"\u4ee4|\u8bbe\u7f6e\u4e3a|\u8bbe\u4e3a|\u7f6e\u4e3a|\u6807\u8bb0\u4e3a|"
    r"\bMUST\b|\bSHALL\b|\bNEVER\b|\bMUST NOT\b",
    re.IGNORECASE,
)
PRODUCTION_VERBS = (
    "\u4ee4",
    "\u8bbe\u7f6e\u4e3a",
    "\u8bbe\u7f6e",
    "\u8bbe\u4e3a",
    "\u7f6e\u4e3a",
    "\u6807\u8bb0\u4e3a",
    "\u6807\u8bb0",
    "\u767b\u8bb0",
    "\u8bb0\u5f55",
    "\u62a5\u544a",
    "\u8f93\u51fa",
    "\u5199\u5165",
    "\u8d4b\u503c",
    "\u4fdd\u5b58",
    "\u751f\u6210",
    "\u8fd4\u56de",
    "\u63a8\u8fdb\u5230",
    "\u63a8\u8fdb",
    "\u8fdb\u5165",
    "\u56de\u9000\u5230",
    "\u505c\u5728",
    "\u5206\u7c7b\u4e3a",
    "\u5f52\u4e3a",
    "\u5224\u5b9a\u4e3a",
    "\u5224\u4e3a",
    "\u66f4\u65b0\u4e3a",
)
PRODUCTION_VERBS_EN = (
    "set",
    "sets",
    "mark",
    "marks",
    "marked",
    "record",
    "records",
    "recorded",
    "report",
    "reports",
    "reported",
    "emit",
    "emits",
    "output",
    "outputs",
    "write",
    "writes",
    "written",
    "assign",
    "assigns",
    "return",
    "returns",
    "advance",
    "advances",
    "enter",
    "enters",
    "stay",
    "stays",
    "classify",
    "classified",
)
PRODUCTION_PREFIX = re.compile(
    "(?:" + "|".join(PRODUCTION_VERBS) + ")[\u4e00-\u9fff]{0,3}\\s*`?$"
)
PRODUCTION_PREFIX_EN = re.compile(
    r"(?:" + "|".join(PRODUCTION_VERBS_EN) + r")[\s:]+`?$", re.IGNORECASE
)
SENTENCE_END = ("\u3002", "\uff01", "\uff1f", ".", "\uff1b", ";", "\uff1a", ":", "|", "\u300d")

#: A window carrying this marker quotes a forbidden form as a documented
#: negative example, exactly like ``scripts/check_resource_contract.py``.
EXAMPLE_MARKER = "contract-example"

VERDICT_DERIVED_OK = "DERIVED_OK"
VERDICT_WRITABLE_OK = "WRITABLE_OK"
VERDICT_LABEL_OK = "READONLY_LABEL"
VERDICT_UNKNOWN = "UNKNOWN"
VERDICT_DERIVED_ASSIGNMENT = "DERIVED_FIELD_DIRECT_ASSIGNMENT"
VERDICT_READONLY_ASSIGNMENT = "READONLY_FIELD_DIRECT_ASSIGNMENT"

REQUIREMENT_KINDS = ("assign", "declaration", "production")

EXIT_OK = 0
EXIT_CONTRACT_VIOLATION = 1
EXIT_REGISTRY_FAILURE = 2


@dataclass(frozen=True, slots=True)
class Reference:
    """A parsed ``<repo-relative path>::<symbol>`` reference."""

    raw: str
    file: str
    symbol: str


@dataclass(slots=True)
class Requirement:
    """One place where a document asks for a state or field name."""

    token: str
    document: str
    line: int
    kind: str
    quote: str
    registered: bool
    name_kind: str
    owner: str
    definition: str
    writer: str
    verdict: str
    detail: str
    code: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class RegistryFinding:
    """One registry claim that does not hold in the real tree."""

    token: str
    field: str
    ok: bool
    detail: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class Report:
    root: str
    documents: list[str] = field(default_factory=list)
    requirements: list[Requirement] = field(default_factory=list)
    registry_findings: list[RegistryFinding] = field(default_factory=list)
    mentions: dict[str, int] = field(default_factory=dict)
    unregistered_mentions: dict[str, list[str]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "generated_by": "scripts/check_state_writeability.py",
            "root": self.root,
            "documents": self.documents,
            "requirements": [item.to_dict() for item in self.requirements],
            "registry_findings": [item.to_dict() for item in self.registry_findings],
            "mentions": dict(sorted(self.mentions.items())),
            "unregistered_mentions": dict(sorted(self.unregistered_mentions.items())),
            "summary": {
                "documents_scanned": len(self.documents),
                "requirements": len(self.requirements),
                "errors": len(self.errors),
                "warnings": len(self.warnings),
                "unknown": len(self.unknown),
                "registered_names": len(REGISTRY_INDEX),
            },
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "unknown": list(self.unknown),
        }


# --------------------------------------------------------------------------- #
# Registry access
# --------------------------------------------------------------------------- #

REGISTRY_INDEX: dict[str, object] = {}


def load_registry() -> None:
    """Import the state-field registry, locating the bundle the portable way."""

    global REGISTRY_INDEX
    if REGISTRY_INDEX:
        return
    scripts_dir = Path(__file__).resolve().parent
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        from _bootstrap import bootstrap_bundle  # noqa: PLC0415 - script-local helper
    except ImportError as exc:  # pragma: no cover - packaging failure
        raise SystemExit(f"[FAIL] cannot import scripts/_bootstrap.py: {exc}") from exc
    bootstrap_bundle(__file__)
    try:
        from cumcm_lab.contracts.state_fields import STATE_FIELD_INDEX  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - packaging failure
        raise SystemExit(
            f"[FAIL] cannot import cumcm_lab.contracts.state_fields: {exc}"
        ) from exc
    REGISTRY_INDEX = dict(STATE_FIELD_INDEX)


def _parse_references(text: str) -> tuple[Reference, ...]:
    found: list[Reference] = []
    for raw in (item.strip() for item in text.split(";")):
        if not raw:
            continue
        file_part, _, symbol = raw.partition("::")
        found.append(Reference(raw=raw, file=file_part.strip(), symbol=symbol.strip()))
    return tuple(found)


def _normalize(name: str) -> str:
    return name.replace("_", "").casefold()


def _collect_identifiers(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for item in ast.walk(node):
        if isinstance(item, ast.Name):
            names.add(item.id)
        elif isinstance(item, ast.Attribute):
            names.add(item.attr)
        elif isinstance(item, ast.arg):
            names.add(item.arg)
        elif isinstance(item, ast.keyword) and item.arg:
            names.add(item.arg)
        elif isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(item.name)
        elif isinstance(item, ast.alias):
            names.add((item.asname or item.name).split(".")[-1])
        elif isinstance(item, ast.Attribute):
            names.add(item.attr)
    return names


def _collect_strings(node: ast.AST) -> set[str]:
    return {
        item.value
        for item in ast.walk(node)
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    }


def _collect_docstrings(node: ast.AST) -> str:
    """Return the docstrings declared by ``node`` and its immediate members."""

    parts: list[str] = []
    for item in (node, *getattr(node, "body", ())):
        if isinstance(item, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            text = ast.get_docstring(item, clean=False)
            if text:
                parts.append(text)
    return "\n".join(parts)


def _mentions_name(scope: ast.AST | None, module: ast.AST, name: str) -> bool:
    """Return whether ``name`` is declared or referenced in the given scopes."""

    identifier = _normalize(name)
    word = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
    for node in (scope, module):
        if node is None:
            continue
        if name in _collect_strings(node):
            return True
        if any(_normalize(item) == identifier for item in _collect_identifiers(node)):
            return True
        if word.search(_collect_docstrings(node)):
            return True
    return False


def _assigns_attribute(scope: ast.AST | None, attribute: str) -> bool:
    """Return whether the writer itself assigns or accepts ``attribute``."""

    if scope is None or not attribute:
        return False
    for item in ast.walk(scope):
        if isinstance(item, ast.keyword) and item.arg == attribute:
            return True
        if isinstance(item, ast.Attribute) and item.attr == attribute:
            return True
        if isinstance(item, ast.Name) and item.id == attribute:
            return True
        if isinstance(item, ast.arg) and item.arg == attribute:
            return True
    return False


def _python_scopes(path: Path) -> tuple[ast.Module, dict[str, ast.AST | None]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    scopes: dict[str, ast.AST | None] = {"": tree}
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scopes[node.name] = node
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        scopes[f"{node.name}.{child.name}"] = child
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    scopes.setdefault(target.id, None)
    return tree, scopes


def _check_reference(root: Path, reference: Reference, token: str, field_name: str) -> RegistryFinding:
    path = root / reference.file
    if not path.is_file():
        return RegistryFinding(token, field_name, False, f"missing file {reference.file}")
    if path.suffix != ".py":
        if token in path.read_text(encoding="utf-8"):
            return RegistryFinding(token, field_name, True, "literal present in document")
        return RegistryFinding(token, field_name, False, f"literal {token} absent from {reference.file}")
    tree, scopes = _python_scopes(path)
    if reference.symbol and reference.symbol not in scopes:
        return RegistryFinding(token, field_name, False, f"unknown symbol {reference.symbol}")
    scope = scopes.get(reference.symbol) if reference.symbol else tree
    if not _mentions_name(scope, tree, token):
        return RegistryFinding(token, field_name, False, f"{reference.raw} never mentions {token}")
    return RegistryFinding(token, field_name, True, "resolved in source tree")


def verify_registry(root: Path) -> list[RegistryFinding]:
    """Verify every registry claim against the real source tree."""

    findings: list[RegistryFinding] = []
    for entry in REGISTRY_INDEX.values():
        token = entry.name  # type: ignore[attr-defined]
        findings.append(_check_reference(root, _parse_references(entry.definition)[0], token, "definition"))  # type: ignore[attr-defined]
        for reference in _parse_references(entry.definition)[1:]:  # type: ignore[attr-defined]
            findings.append(_check_reference(root, reference, token, "definition"))
        if entry.kind in {"derived", "writable"}:  # type: ignore[attr-defined]
            references = _parse_references(entry.writer)  # type: ignore[attr-defined]
            if not references:
                findings.append(RegistryFinding(token, "writer", False, "no writer reference"))
            for reference in references:
                findings.append(_check_reference(root, reference, token, "writer"))
            attribute = getattr(entry, "attribute", "")
            if attribute:
                first = references[0]
                path = root / first.file
                if path.is_file() and path.suffix == ".py":
                    _tree, scopes = _python_scopes(path)
                    scope = scopes.get(first.symbol)
                    ok = _assigns_attribute(scope, attribute)
                    findings.append(
                        RegistryFinding(
                            token,
                            "attribute",
                            ok,
                            (
                                f"{first.raw} assigns {attribute}"
                                if ok
                                else f"{first.raw} never assigns {attribute}"
                            ),
                        )
                    )
        elif entry.writer:  # type: ignore[attr-defined]
            findings.append(
                RegistryFinding(token, "writer", False, "readonly name must not declare a writer")
            )
    return findings


# --------------------------------------------------------------------------- #
# Document scanning
# --------------------------------------------------------------------------- #


def document_paths(root: Path, extra_globs: Sequence[str] = ()) -> tuple[Path, ...]:
    """Return the scanned corpus in deterministic order."""

    globs = (SKILL_DOC_GLOB, *REFERENCE_DOC_GLOBS, *extra_globs)
    found: dict[str, Path] = {}
    for pattern in globs:
        for path in root.glob(pattern):
            if path.is_file():
                found[str(path.relative_to(root))] = path
    return tuple(found[key] for key in sorted(found))


def _windows(lines: Sequence[str]) -> Iterable[tuple[int, str]]:
    """Yield (first line number, joined text) for wrapped markdown blocks."""

    buffer: list[str] = []
    start = 1
    for index, line in enumerate(lines, 1):
        stripped = line.rstrip()
        if not stripped:
            if buffer:
                yield start, "\n".join(buffer)
                buffer = []
            continue
        if not buffer:
            start = index
        buffer.append(stripped)
        if stripped.endswith(SENTENCE_END) or stripped.startswith("#"):
            yield start, "\n".join(buffer)
            buffer = []
    if buffer:
        yield start, "\n".join(buffer)


def _tokens(text: str, offset: int) -> Iterable[tuple[str, int]]:
    for match in SNAKE_TOKEN.finditer(text):
        if FILE_SUFFIX.match(text[match.end() :]):
            continue
        yield match.group(1), offset + match.start()
    for match in PLAIN_TOKEN.finditer(text):
        if FILE_SUFFIX.match(text[match.end() :]):
            continue
        token = match.group(1)
        if token in REGISTRY_INDEX:
            yield token, offset + match.start()


def _classify(window: str, position: int, token: str) -> str:
    """Return the requirement kind for one token occurrence."""

    tail = window[position + len(token) :]
    if ASSIGN_LITERAL.match(tail) and OBLIGATION_CUE.search(window):
        return "assign"
    if ASSIGN_LITERAL.match(tail):
        return "reference"
    head = window[:position]
    if FIELD_DECLARATION.match(tail):
        return "declaration"
    if PRODUCTION_PREFIX.search(head) or PRODUCTION_PREFIX_EN.search(head):
        return "production"
    return "mention"


def scan_documents(root: Path, extra_globs: Sequence[str] = ()) -> tuple[list[Path], list[Requirement], dict[str, int], dict[str, list[str]]]:
    """Scan the corpus and return requirements plus raw mention statistics."""

    paths = document_paths(root, extra_globs)
    requirements: list[Requirement] = []
    mentions: dict[str, int] = {}
    unregistered: dict[str, list[str]] = {}
    for path in paths:
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for start, window in _windows(lines):
            for token, position in _tokens(window, 0):
                mentions[token] = mentions.get(token, 0) + 1
                kind = "mention" if EXAMPLE_MARKER in window else _classify(window, position, token)
                if token not in REGISTRY_INDEX:
                    unregistered.setdefault(token, [])
                    if relative not in unregistered[token]:
                        unregistered[token].append(relative)
                    if kind == "mention":
                        continue
                line = start + window[:position].count("\n")
                requirements.append(
                    Requirement(
                        token=token,
                        document=relative,
                        line=line,
                        kind=kind,
                        quote=" ".join(window.split())[:160],
                        registered=False,
                        name_kind="",
                        owner="",
                        definition="",
                        writer="",
                        verdict="",
                        detail="",
                    )
                )
    return list(paths), requirements, mentions, unregistered


def evaluate(requirements: Iterable[Requirement]) -> None:
    """Fill verdicts and codes in place from the registry."""

    for item in requirements:
        if item.kind == "mention":
            item.verdict = "MENTION"
            item.detail = "named without a write instruction"
            continue
        entry = REGISTRY_INDEX.get(item.token)
        if entry is None:
            item.verdict = VERDICT_UNKNOWN
            item.code = VERDICT_UNKNOWN
            item.detail = (
                "document requires this name but the state-field registry does not define it, "
                "so no legal writer can be verified"
            )
            continue
        item.registered = True
        item.name_kind = entry.kind  # type: ignore[attr-defined]
        item.owner = entry.owner  # type: ignore[attr-defined]
        item.definition = entry.definition  # type: ignore[attr-defined]
        item.writer = entry.writer  # type: ignore[attr-defined]
        if item.kind in {"assign", "reference"} and item.name_kind == "derived":
            item.verdict = VERDICT_DERIVED_ASSIGNMENT
            item.code = VERDICT_DERIVED_ASSIGNMENT
            item.detail = (
                "derived name assigned directly; the document must describe the derivation "
                f"instead ({entry.writer})"  # type: ignore[attr-defined]
            )
        elif item.kind == "assign" and item.name_kind == "readonly":
            item.verdict = VERDICT_READONLY_ASSIGNMENT
            item.code = VERDICT_READONLY_ASSIGNMENT
            item.detail = "read-only name assigned directly; QIMEN exposes no writer for it"
        elif item.name_kind == "derived":
            item.verdict = VERDICT_DERIVED_OK
            item.detail = f"derived by {entry.writer}"  # type: ignore[attr-defined]
        elif item.name_kind == "writable":
            item.verdict = VERDICT_WRITABLE_OK
            item.detail = f"written through {entry.writer}"  # type: ignore[attr-defined]
        else:
            item.verdict = VERDICT_LABEL_OK
            item.detail = "read-only label a document may report but not set"


def build_report(
    root: Path,
    extra_globs: Sequence[str] = (),
    allow_unknown: bool = False,
    registry_root: Path | None = None,
) -> Report:
    """Run the whole check and return the machine readable report.

    ``registry_root`` defaults to ``root``; a caller that scans a fixture corpus
    can point the registry verification at the real bundle instead.
    """

    report = Report(root=str(root))
    paths, requirements, mentions, unregistered = scan_documents(root, extra_globs)
    report.documents = [path.relative_to(root).as_posix() for path in paths]
    report.mentions = mentions
    report.unregistered_mentions = unregistered
    evaluate(requirements)
    report.requirements = requirements

    for finding in verify_registry(registry_root or root):
        report.registry_findings.append(finding)
        if not finding.ok:
            report.errors.append(
                f"REGISTRY_{finding.field.upper()}_UNVERIFIED: {finding.token} - {finding.detail}"
            )

    for item in requirements:
        location = f"{item.document}:{item.line}"
        if item.verdict == VERDICT_DERIVED_ASSIGNMENT:
            report.errors.append(f"{item.code}: {location} {item.token} - {item.detail}")
        elif item.verdict == VERDICT_READONLY_ASSIGNMENT:
            report.errors.append(f"{item.code}: {location} {item.token} - {item.detail}")
        elif item.verdict == VERDICT_UNKNOWN:
            report.unknown.append(f"{location} {item.token} [{item.kind}] - {item.detail}")

    for token, documents in sorted(unregistered.items()):
        if any(
            item.token == token and item.kind != "mention" for item in requirements
        ):
            continue
        report.warnings.append(
            f"UNREGISTERED_MENTION: {token} named in {', '.join(sorted(documents))} "
            "without a write instruction"
        )

    if report.unknown:
        if allow_unknown:
            report.warnings.append(
                "ALLOW_UNKNOWN: "
                f"{len(report.unknown)} undecided requirement(s) were downgraded to warnings "
                "by --allow-unknown; the gate is NOT proving those names"
            )
        else:
            report.errors.extend(
                f"UNKNOWN_STATE_NAME: {item}" for item in report.unknown
            )
    return report


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def _verdict_for_table(report: Report) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in report.requirements:
        if item.kind == "mention" or item.token in seen:
            continue
        seen.add(item.token)
        rows.append(
            {
                "name": item.token,
                "kind": item.name_kind or "-",
                "owner": item.owner or "-",
                "definition": item.definition or "-",
                "writer": item.writer or "(none)",
                "verdict": item.verdict,
                "where": f"{item.document}:{item.line}",
            }
        )
    return sorted(rows, key=lambda row: row["name"])


def render_summary(report: Report) -> str:
    rows = _verdict_for_table(report)
    lines = [
        f"[INFO] scanned {len(report.documents)} document(s); "
        f"registry holds {len(REGISTRY_INDEX)} name(s)."
    ]
    if rows:
        width = max(len(row["name"]) for row in rows)
        lines.append("[TABLE] name | kind | definition -> writer | verdict | first requirement")
        for row in rows:
            lines.append(
                f"  {row['name'].ljust(width)} | {row['kind']:<8} | "
                f"{row['definition']} -> {row['writer'] or '(none)'} | "
                f"{row['verdict']} | {row['where']}"
            )
    else:
        lines.append("[TABLE] no write requirement found in the scanned corpus.")
    notes = [item for item in report.requirements if item.verdict == VERDICT_LABEL_OK]
    if notes:
        lines.append(
            f"[NOTE] {len(notes)} read-only label requirement(s) are allowed but carry no "
            "state write: " + ", ".join(sorted({item.token for item in notes}))
        )
    doc_only = sorted(
        {item.token for item in notes if item.definition.endswith(".md")}
    )
    if doc_only:
        lines.append(
            "[NOTE] doc-only label(s) with no machine-readable definition (registered as "
            "read-only, may be reported but never required as a write): " + ", ".join(doc_only)
        )
    if report.errors:
        lines.append(f"[FAIL] {len(report.errors)} state-writeability problem(s):")
        lines.extend(f"  - {item}" for item in report.errors)
    else:
        lines.append("[OK] every required state name has a verified definition and writer.")
    if report.warnings:
        lines.append(f"[WARN] {len(report.warnings)} warning(s):")
        lines.extend(f"  - {item}" for item in report.warnings)
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="write the machine readable JSON report to this path",
    )
    parser.add_argument(
        "--allow-unknown",
        action="store_true",
        help="downgrade undecided (unregistered) names to warnings and print a warning",
    )
    parser.add_argument(
        "--extra-doc-glob",
        action="append",
        default=[],
        help="additional repo-relative glob of markdown to scan (repeatable)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    root = args.root.resolve()
    if not (root / "src" / "cumcm_lab").is_dir():
        print(f"[FAIL] {root} does not look like a QIMEN bundle root.")
        return EXIT_REGISTRY_FAILURE
    load_registry()
    report = build_report(root, tuple(args.extra_doc_glob), allow_unknown=args.allow_unknown)
    print(render_summary(report))
    if args.output is not None:
        payload = report.to_dict()
        payload["table"] = _verdict_for_table(report)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"[INFO] wrote {args.output}")
    if report.errors:
        return EXIT_CONTRACT_VIOLATION
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
