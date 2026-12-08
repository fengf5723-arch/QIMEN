"""Classify problem-analysis requirements without domain-word cheating.

Markers are modal/requirement-class language (must/shall/at least/feasible),
not object names such as landing feet or inventory.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping


REQUIREMENT_CLASSES = frozenset(
    {
        "HARD_CONSTRAINT",
        "SOFT_CONSTRAINT",
        "OBJECTIVE",
        "ASSUMPTION",
    }
)

_LOAD_BEARING_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bmust(?:\s+not)?\b",
        r"\bshall(?:\s+not)?\b",
        r"\bcannot\b",
        r"\bat least\b",
        r"\bat most\b",
        r"\brequired to\b",
        r"\bis required\b",
        r"\bhard constraint\b",
        r"\bphysical support\b",
        r"\bresource availability\b",
        r"\bstate legality\b",
        r"\blegal transition\b",
        r"\bfeasible\b",
        r"\blegal\b",
        r"必须",
        r"应当",
        r"不得",
        r"不能",
        r"至少",
        r"至多",
        r"严禁",
        r"切实可行",
        r"合法",
    )
)


def is_load_bearing_statement(statement: str) -> bool:
    text = str(statement or "").strip()
    if not text:
        return False
    return any(pattern.search(text) for pattern in _LOAD_BEARING_PATTERNS)


def unclassified_load_bearing_requirements(
    records: Iterable[Mapping[str, Any]] | None,
) -> tuple[dict[str, Any], ...]:
    """Return load-bearing prose that was never given a requirement class."""

    unclassified: list[dict[str, Any]] = []
    for record in records or ():
        if not isinstance(record, Mapping):
            continue
        statement = str(record.get("statement", ""))
        if not is_load_bearing_statement(statement):
            continue
        classification = record.get("classification")
        if classification not in REQUIREMENT_CLASSES:
            unclassified.append(dict(record))
    return tuple(unclassified)


_PATH_BEARING_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bat any (?:time|moment|instant)\b",
        r"\bat all times\b",
        r"\bany moment\b",
        r"\balong the (?:path|trajectory|horizon)\b",
        r"\bintermediate (?:state|stock|level|time|value)\b",
        r"\bnever (?:be |become )?(?:negative|infeasible)\b",
        r"\bfor all t\b",
        r"\\forall\s*t\b",
        r"任何时刻",
        r"任意时刻",
        r"始终不得",
        r"全程不得",
        r"路径上",
        r"中间时刻",
        r"中间状态",
        r"中间.{0,8}不得",
        r"过程中不得",
    )
)

_PATH_MATH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bfor all t\b",
        r"\\forall\s*t\b",
        r"\bI_t\b",
        r"\bs_t\b",
        r"\[t\]",
        r"\bpath\b",
        r"\bpointwise\b",
        r"\bintermediate_state\b",
        r"任意\s*t",
        r"逐时刻",
    )
)

_AGGREGATE_MATH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bsum\b",
        r"\btotal\b",
        r"\baggregate\b",
        r"\bterminal\b",
        r"总量",
        r"总需求",
        r"总供给",
        r"合计",
        r"期末",
    )
)

PATH_COVERAGE_KINDS = frozenset({"PATH", "POINTWISE", "INTERMEDIATE_STATE"})
INSUFFICIENT_COVERAGE_KINDS = frozenset({"AGGREGATE", "TERMINAL", "UNBOUND", ""})


def is_path_bearing_statement(statement: str) -> bool:
    text = str(statement or "").strip()
    if not text:
        return False
    return any(pattern.search(text) for pattern in _PATH_BEARING_PATTERNS)


def infer_mathematical_coverage_kind(expression: str) -> str:
    text = str(expression or "").strip()
    if not text:
        return "UNBOUND"
    if any(pattern.search(text) for pattern in _PATH_MATH_PATTERNS):
        return "PATH"
    if any(pattern.search(text) for pattern in _AGGREGATE_MATH_PATTERNS):
        return "AGGREGATE"
    return "UNBOUND"


def _constraint_by_id(
    constraints: Iterable[Mapping[str, Any]] | None,
    constraint_id: object,
) -> Mapping[str, Any] | None:
    if constraint_id in (None, ""):
        return None
    for item in constraints or ():
        if isinstance(item, Mapping) and item.get("constraint_id") == constraint_id:
            return item
    return None


def load_bearing_assumptions_missing_from_mathematics(
    records: Iterable[Mapping[str, Any]] | None,
    *,
    hard_constraints: Iterable[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Fail-closed: load-bearing prose must bind to covering mathematics.

    A path/temporal requirement bound only to an aggregate or terminal
    inequality is treated as missing from the model, even if a solver
    returned a feasible or optimal status.
    """

    missing: list[dict[str, Any]] = []
    for record in records or ():
        if not isinstance(record, Mapping):
            continue
        statement = str(record.get("statement", ""))
        if not is_load_bearing_statement(statement):
            continue
        classification = record.get("classification")
        if classification not in {"HARD_CONSTRAINT", "ASSUMPTION"}:
            continue
        matched = _constraint_by_id(hard_constraints, record.get("constraint_id"))
        expression = str(
            record.get("mathematical_expression")
            or (matched.get("mathematical_expression") if matched else "")
            or ""
        )
        declared = str(
            record.get("coverage_kind")
            or (matched.get("coverage_kind") if matched else "")
            or ""
        ).strip().upper()
        coverage = declared or infer_mathematical_coverage_kind(expression)
        issue = dict(record)
        issue["inferred_coverage_kind"] = coverage
        if is_path_bearing_statement(statement):
            if coverage not in PATH_COVERAGE_KINDS:
                issue["binding_failure"] = "PATH_BEARING_ASSUMPTION_BOUND_TO_NON_PATH_MATH"
                missing.append(issue)
            continue
        if not expression.strip():
            issue["binding_failure"] = "LOAD_BEARING_ASSUMPTION_HAS_NO_MATHEMATICS"
            missing.append(issue)
    return tuple(missing)
