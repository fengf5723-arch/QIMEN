"""Hard-constraint production validation and load-bearing prose registration checks."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

from ..research_agent.types import ClaimRecord, ModelSpec
from ..semantics.requirements import REQUIREMENT_CLASSES, is_load_bearing_statement
from ._gate_evidence import _load_json
from .evaluator import _finding
from .physical_consistency import validate_hard_constraints_from_primitives

_INDEPENDENT_VALIDATION_CLASSES = frozenset(
    {
        "INDEPENDENT_RECOMPUTATION",
        "PHYSICAL_FEASIBILITY",
        "NEGATIVE_TEST",
        "BOUNDARY_TEST",
        "EXTERNAL_INVARIANT",
    }
)
_TABLE_SEPARATOR_CELL = re.compile(r":?-{3,}:?")


def _project_reference_path(project: Path, reference: object) -> Path | None:
    if not isinstance(reference, str) or not reference or "\\" in reference:
        return None
    relative = reference.split("#", 1)[0]
    pure = PurePosixPath(relative)
    if not relative or pure.is_absolute() or ".." in pure.parts:
        return None
    root = project.resolve()
    candidate = root.joinpath(*pure.parts).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _load_executable_constraint_fixture(
    project: Path,
    references: Sequence[object],
) -> tuple[Mapping[str, Any], Sequence[Mapping[str, float]]] | None:
    """Load a registered primitive-state fixture; never trust saved actual_* values."""

    for reference in references:
        path = _project_reference_path(project, reference)
        if path is None or path.suffix.lower() != ".json":
            continue
        try:
            payload = _load_json(path)
        except (OSError, ValueError):
            continue
        constraint = payload.get("constraint")
        primitive_states = payload.get("primitive_states")
        if not isinstance(constraint, Mapping) or not isinstance(primitive_states, list):
            continue
        if not all(isinstance(item, Mapping) for item in primitive_states):
            continue
        return constraint, primitive_states
    return None


def _hard_constraint_production_findings(
    project: Path,
    contract: Mapping[str, Any],
    *,
    require_independent_validation: bool,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[str], list[str]]:
    """Enforce live hard-constraint paths inside the canonical production gate."""

    problem = contract.get("problem")
    if not isinstance(problem, Mapping):
        return [], [], [], []
    requirements = problem.get("requirement_records")
    if not isinstance(requirements, list):
        requirements = []
    constraints = problem.get("hard_constraints")
    if not isinstance(constraints, list):
        constraints = []
    linked_ids = {
        str(record.get("constraint_id"))
        for record in requirements
        if isinstance(record, Mapping)
        and record.get("classification") == "HARD_CONSTRAINT"
        and record.get("constraint_id")
    }
    load_bearing = [
        constraint
        for constraint in constraints
        if isinstance(constraint, Mapping)
        and (
            bool(constraint.get("requirement_class"))
            or str(constraint.get("constraint_id")) in linked_ids
        )
    ]
    findings: list[dict[str, str]] = []
    validation_reports: list[dict[str, Any]] = []
    hard_ids: list[str] = []
    failed_ids: list[str] = []
    for constraint in load_bearing:
        constraint_id = str(constraint.get("constraint_id") or "UNNAMED_HARD_CONSTRAINT")
        hard_ids.append(constraint_id)
        enforcement_refs = constraint.get("enforcement_refs")
        if not isinstance(enforcement_refs, list) or not any(
            _project_reference_path(project, reference) is not None
            for reference in enforcement_refs
        ):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_ENFORCEMENT_UNRESOLVED",
                    "BLOCK",
                    f"hard constraint {constraint_id} has no resolvable production enforcement path",
                )
            )
        validation_refs = constraint.get("validation_refs")
        if not isinstance(validation_refs, list) or not any(
            _project_reference_path(project, reference) is not None
            for reference in validation_refs
        ):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATION_UNRESOLVED",
                    "BLOCK",
                    f"hard constraint {constraint_id} has no resolvable validation path",
                )
            )
        if not require_independent_validation:
            continue
        if constraint.get("validation_information_class") not in _INDEPENDENT_VALIDATION_CLASSES:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATION_NOT_INDEPENDENT",
                    "BLOCK",
                    f"hard constraint {constraint_id} lacks an independent validation class",
                )
            )
            failed_ids.append(constraint_id)
            continue
        fixture = _load_executable_constraint_fixture(project, validation_refs or [])
        if fixture is None:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_EXECUTABLE_EVIDENCE_MISSING",
                    "BLOCK",
                    f"hard constraint {constraint_id} lacks a registered primitive-state validation fixture",
                )
            )
            failed_ids.append(constraint_id)
            continue
        executable_constraint, primitive_states = fixture
        if str(executable_constraint.get("constraint_id")) != constraint_id:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATION_ID_MISMATCH",
                    "BLOCK",
                    f"hard constraint {constraint_id} is bound to a different validation fixture",
                )
            )
            failed_ids.append(constraint_id)
            continue
        try:
            validation = validate_hard_constraints_from_primitives(
                executable_constraint,
                primitive_states,
            )
        except (TypeError, ValueError, ArithmeticError) as exc:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATION_ERROR",
                    "BLOCK",
                    f"hard constraint {constraint_id} validation could not execute: {exc}",
                )
            )
            failed_ids.append(constraint_id)
            continue
        validation_reports.append(validation)
        if not validation.get("passed"):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATION_FAILED",
                    "BLOCK",
                    f"hard constraint {constraint_id} failed independent primitive recomputation",
                )
            )
            failed_ids.append(constraint_id)
    return findings, validation_reports, hard_ids, failed_ids


def _normalize_statement(text: object) -> str:
    return " ".join(str(text or "").split())


def _classified_requirement_statements(
    requirement_records: Sequence[object] | None,
) -> tuple[str, ...]:
    statements: list[str] = []
    for record in requirement_records or ():
        if not isinstance(record, Mapping):
            continue
        if record.get("classification") not in REQUIREMENT_CLASSES:
            continue
        statement = _normalize_statement(record.get("statement"))
        if statement:
            statements.append(statement)
    return tuple(statements)


def _statement_is_registered(statement: str, classified: Sequence[str]) -> bool:
    needle = statement.casefold()
    if len(needle) < 8:
        return False
    for item in classified:
        hay = item.casefold()
        if needle == hay or needle in hay or hay in needle:
            return True
    return False


def _is_markdown_table_separator(line: str) -> bool:
    if "|" not in line:
        return False
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return bool(cells) and all(_TABLE_SEPARATOR_CELL.fullmatch(cell or "") for cell in cells)


def _iter_markdown_statements(text: str) -> tuple[str, ...]:
    statements: list[str] = []
    in_fence = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line or line.startswith("#") or line.startswith(">"):
            continue
        if _is_markdown_table_separator(line):
            continue
        if "|" in line:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if cells and max(len(cell) for cell in cells) < 12:
                continue
            for cell in cells:
                if len(cell) > 500 or len(cell) < 12:
                    continue
                if is_load_bearing_statement(cell):
                    statements.append(_normalize_statement(cell))
            continue
        if line[0] in "-*+" and len(line) > 1 and line[1].isspace():
            line = line[2:].strip()
        elif len(line) > 2 and line[0].isdigit() and line[1] in ".)":
            line = line.split(None, 1)[-1]
        if len(line) > 500 or len(line) < 12:
            continue
        if is_load_bearing_statement(line):
            statements.append(_normalize_statement(line))
    return tuple(dict.fromkeys(statements))


def _source_fact_statements(payload: Mapping[str, Any]) -> tuple[str, ...]:
    statements: list[str] = []
    facts = payload.get("facts")
    if not isinstance(facts, list):
        return ()
    for fact in facts:
        if not isinstance(fact, Mapping):
            continue
        for field in ("value", "source_label", "key"):
            value = fact.get(field)
            if isinstance(value, str) and is_load_bearing_statement(value):
                statements.append(_normalize_statement(value))
    return tuple(dict.fromkeys(statements))


def _load_bearing_prose_sources(
    project: Path, question_id: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Collect load-bearing prose and report every source that could not be read.

    A source that exists but cannot be read is returned instead of skipped:
    dropping it would silently remove prose from the unregistered-prose gate
    and let the gate approve a question it never inspected.
    """

    statements: list[str] = []
    unreadable: list[str] = []

    def label(path: Path, error: BaseException) -> str:
        try:
            relative = path.relative_to(project).as_posix()
        except ValueError:
            relative = path.as_posix()
        return f"{relative} ({type(error).__name__}: {error})"

    problem_map = project / "analysis" / "problem-map.md"
    if problem_map.is_file():
        try:
            statements.extend(_iter_markdown_statements(problem_map.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as error:
            unreadable.append(label(problem_map, error))
    question_map = project / "analysis" / "problem-map" / f"{question_id}.md"
    if question_map.is_file():
        try:
            statements.extend(_iter_markdown_statements(question_map.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as error:
            unreadable.append(label(question_map, error))
    facts_dir = project / "analysis" / "source-facts"
    for name in (f"{question_id}.yaml", f"{question_id}.json", f"{question_id}.yml"):
        path = facts_dir / name
        if not path.is_file():
            continue
        try:
            payload = _load_json(path)
        except (OSError, UnicodeDecodeError, ValueError) as error:
            unreadable.append(label(path, error))
            continue
        statements.extend(_source_fact_statements(payload))
    return tuple(dict.fromkeys(statements)), tuple(dict.fromkeys(unreadable))


def _load_bearing_prose_statements(project: Path, question_id: str) -> tuple[str, ...]:
    """Collect load-bearing prose from existing problem-map and source-fact files."""

    statements, _ = _load_bearing_prose_sources(project, question_id)
    return statements


def unreadable_load_bearing_sources(project: Path, question_id: str) -> tuple[str, ...]:
    """Load-bearing sources that exist but could not be read.

    Their prose was never classified, so the gate must block instead of
    treating the missing statements as an absence of load-bearing prose.
    """

    _, unreadable = _load_bearing_prose_sources(project, question_id)
    return unreadable


def unregistered_load_bearing_prose(
    project: Path,
    question_id: str,
    requirement_records: Sequence[object] = (),
) -> tuple[str, ...]:
    classified = _classified_requirement_statements(requirement_records)
    return tuple(
        statement
        for statement in _load_bearing_prose_statements(project, question_id)
        if not _statement_is_registered(statement, classified)
    )


def evaluate_default_hard_constraint_pipeline(
    *,
    project: Path,
    requirement_records: Sequence[Mapping[str, Any]] = (),
    model: ModelSpec | None = None,
    closure_claims: Sequence[ClaimRecord] = (),
    reasoning_contract: Mapping[str, Any] | None = None,
    independent_constraint: Mapping[str, Any] | None = None,
    primitive_states: Sequence[Mapping[str, float]] = (),
    claim_ledger: Mapping[str, Any] | None = None,
    figure_specs: Sequence[Mapping[str, Any]] = (),
    failed_hard_constraint_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Compatibility facade for the downstream composition helper."""

    from importlib import import_module

    implementation = getattr(
        import_module("cumcm_lab.reasoning.default_pipeline"),
        "evaluate_default_hard_constraint_pipeline",
    )
    return implementation(
        project=project,
        requirement_records=requirement_records,
        model=model,
        closure_claims=closure_claims,
        reasoning_contract=reasoning_contract,
        independent_constraint=independent_constraint,
        primitive_states=primitive_states,
        claim_ledger=claim_ledger,
        figure_specs=figure_specs,
        failed_hard_constraint_ids=failed_hard_constraint_ids,
    )
