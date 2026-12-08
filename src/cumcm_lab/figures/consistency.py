"""Block formal figures when data, claims, captions, or run status disagree."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_-])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?")
NOT_RUN_STATUSES = frozenset(
    {"planned", "not_run", "NOT_RUN", "DESIGNED_NOT_RUN", "UNAVAILABLE"}
)
GENERIC_PURPOSE_ZH = ("画一个", "作图", "示意图而已")
GENERIC_PURPOSE_EN = (
    "draw a",
    "plot a",
    "make a chart",
    "just a diagram",
    "schematic only",
)
GENERIC_PURPOSE = (*GENERIC_PURPOSE_ZH, *GENERIC_PURPOSE_EN)


class FigureConsistencyError(ValueError):
    """Raised when a formal figure would show an unbacked or conflicting number."""


_FIGURE_LABEL_PREFIX_RE = re.compile(r"(?:图|Figure|Fig\.?)\s*$", re.IGNORECASE)


def extract_numbers(text: str, *, skip_figure_indexes: bool = True) -> list[float]:
    values: list[float] = []
    raw_text = text or ""
    for match in NUMBER_RE.finditer(raw_text):
        token = match.group(0)
        start = match.start()
        if (
            skip_figure_indexes
            and "." not in token
            and "e" not in token.lower()
            and _FIGURE_LABEL_PREFIX_RE.search(raw_text[:start])
        ):
            continue
        raw = token.rstrip("%")
        try:
            value = float(raw)
        except ValueError:
            continue
        if token.endswith("%"):
            value /= 100.0
        values.append(value)
    return values


def _close(left: float, right: float, digits: int = 3) -> bool:
    tol = 0.51 * 10 ** (-digits)
    return abs(left - right) <= max(tol, abs(right) * 5e-5, 1e-12)


def series_extrema(values: Sequence[float]) -> dict[str, float]:
    array = [float(item) for item in values]
    if not array:
        raise FigureConsistencyError("empty series")
    return {"min": min(array), "max": max(array), "mean": sum(array) / len(array)}


def validate_purpose(purpose: str) -> None:
    text = (purpose or "").strip()
    if len(text) < 12:
        raise FigureConsistencyError("FIGURE_PURPOSE_TOO_THIN")
    if any(token in text and len(text) < 18 for token in GENERIC_PURPOSE_ZH):
        raise FigureConsistencyError("FIGURE_PURPOSE_GENERIC")
    lowered = text.lower()
    if any(token in lowered and len(text) < 64 for token in GENERIC_PURPOSE_EN):
        raise FigureConsistencyError("FIGURE_PURPOSE_GENERIC")
    if lowered.startswith(
        ("draw a ", "plot a ", "make a chart", "just a diagram", "schematic only")
    ):
        raise FigureConsistencyError("FIGURE_PURPOSE_GENERIC")


def assert_run_status_allows_formal(status: str | None) -> None:
    if status in NOT_RUN_STATUSES:
        raise FigureConsistencyError("NOT_RUN_EXPERIMENT_BLOCKED_FROM_FORMAL_FIGURE")


def check_caption_against_series(
    caption: str,
    values: Sequence[float],
    *,
    digits: int = 3,
    extra: Mapping[str, float] | None = None,
) -> list[str]:
    findings: list[str] = []
    stats = series_extrema(values) if values else {}
    allowed = list(stats.values())
    if extra:
        allowed.extend(
            float(item)
            for item in extra.values()
            if isinstance(item, (int, float)) and not isinstance(item, bool)
        )
    for number in extract_numbers(caption):
        if not any(_close(number, item, digits) for item in allowed):
            findings.append(f"CAPTION_NUMBER_NOT_IN_DATA:{number}")
    return findings


def check_claim_against_data(
    claim_value: float | None,
    data_value: float | None,
    *,
    digits: int = 3,
) -> None:
    if claim_value is None or data_value is None:
        return
    if not _close(float(claim_value), float(data_value), digits):
        raise FigureConsistencyError(
            f"CLAIM_FIGURE_CONFLICT: claim={claim_value} data={data_value}"
        )


def audit_formal_figure(
    *,
    purpose: str,
    values: Sequence[float] | None,
    caption: str,
    source_status: str | None = None,
    claim_value: float | None = None,
    displayed_value: float | None = None,
    extra: Mapping[str, float] | None = None,
    synthetic: bool = False,
) -> dict[str, Any]:
    """Return a machine report. Conflicts and not-run sources raise."""

    if synthetic:
        return {"passed": True, "synthetic": True, "findings": []}
    assert_run_status_allows_formal(source_status)
    validate_purpose(purpose)
    findings = []
    series = [float(item) for item in (values or []) if not isinstance(item, bool)]
    extras = {
        str(key): float(val)
        for key, val in (extra or {}).items()
        if isinstance(val, (int, float)) and not isinstance(val, bool)
    }
    if series or extras:
        findings.extend(check_caption_against_series(caption, series, extra=extras))
    check_claim_against_data(claim_value, displayed_value if displayed_value is not None else (series[-1] if series else None))
    if findings:
        raise FigureConsistencyError(";".join(findings))
    return {"passed": True, "synthetic": False, "findings": []}
