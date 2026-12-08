"""Find structurally similar past competition problems (read-only, problems.jsonl only).

Similarity uses ONLY the controlled structure fields of ``problems.jsonl``:
``task_types``, ``math_structures``, ``objective_forms``, ``constraints`` and
``decision_units``.  The script never opens ``cases.jsonl``, ``papers.jsonl`` or any
paper text, so it is safe to use during topic selection and problem analysis.

Library root resolution (first hit wins):
``--library`` argument > ``QIMEN_COMPETITION_LIBRARY`` environment variable >
``<home>/Downloads/数学建模竞赛库``.  The root may contain ``problems.jsonl``
directly or under ``lib/``.

Examples (PowerShell)::

    python <BUNDLE_ROOT>/scripts/find_similar_problems.py --task-types optimization scheduling `
        --math-structures combinatorial --constraints capacity time_window --top 8
    python <BUNDLE_ROOT>/scripts/find_similar_problems.py --like CUMCM-2023-B --competition CUMCM
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

ENV_VAR = "QIMEN_COMPETITION_LIBRARY"
DEFAULT_DIRNAME = "数学建模竞赛库"
PROBLEMS_FILE = "problems.jsonl"
#: Structure fields and their weights; nothing else participates in matching.
FIELD_WEIGHTS: dict[str, float] = {
    "task_types": 3.0,
    "math_structures": 3.0,
    "objective_forms": 2.0,
    "constraints": 1.0,
    "decision_units": 1.0,
}
DERIVED_LABEL = "结构标注为整理者推断"


@dataclass(frozen=True)
class Match:
    score: float
    record: dict
    overlaps: dict[str, list[str]]


def resolve_library(explicit: str | None) -> Path:
    """Return the directory that holds problems.jsonl, or raise FileNotFoundError."""

    if explicit:
        roots = [Path(explicit).expanduser()]
    elif os.environ.get(ENV_VAR):
        roots = [Path(os.environ[ENV_VAR]).expanduser()]
    else:
        roots = [Path.home() / "Downloads" / DEFAULT_DIRNAME]
    for root in roots:
        for candidate in (root, root / "lib"):
            if (candidate / PROBLEMS_FILE).is_file():
                return candidate
    raise FileNotFoundError(
        f"LIBRARY_NOT_FOUND: no {PROBLEMS_FILE} under {roots[0]} (set --library or {ENV_VAR})"
    )


def load_problems(library: Path) -> list[dict]:
    records: list[dict] = []
    with (library / PROBLEMS_FILE).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{PROBLEMS_FILE}:{line_number}: invalid JSON: {exc}") from exc
    return records


def as_set(value: object) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if item}
    return set()


def score_record(query: dict[str, set[str]], record: dict) -> Match:
    total_weight = 0.0
    score = 0.0
    overlaps: dict[str, list[str]] = {}
    for field, weight in FIELD_WEIGHTS.items():
        wanted = query.get(field) or set()
        if not wanted:
            continue
        have = as_set(record.get(field))
        total_weight += weight
        union = wanted | have
        common = wanted & have
        if union:
            score += weight * len(common) / len(union)
        if common:
            overlaps[field] = sorted(common)
    return Match(round(score / total_weight, 4) if total_weight else 0.0, record, overlaps)


def rank(
    records: Iterable[dict],
    query: dict[str, set[str]],
    *,
    competitions: Sequence[str] = (),
    year_min: int | None = None,
    year_max: int | None = None,
    exclude_ids: Sequence[str] = (),
    top: int = 10,
) -> list[Match]:
    wanted_competitions = {item.upper() for item in competitions}
    matches: list[Match] = []
    for record in records:
        if record.get("problem_id") in exclude_ids:
            continue
        if wanted_competitions and str(record.get("competition_id", "")).upper() not in wanted_competitions:
            continue
        year = record.get("year")
        if isinstance(year, int):
            if year_min is not None and year < year_min:
                continue
            if year_max is not None and year > year_max:
                continue
        match = score_record(query, record)
        if match.score > 0:
            matches.append(match)
    matches.sort(key=lambda m: (-m.score, -(m.record.get("year") or 0), str(m.record.get("problem_id"))))
    return matches[:top]


def known_terms(records: Iterable[dict]) -> dict[str, set[str]]:
    seen: dict[str, set[str]] = {field: set() for field in FIELD_WEIGHTS}
    for record in records:
        for field in FIELD_WEIGHTS:
            seen[field] |= as_set(record.get(field))
    return seen


def render_text(matches: Sequence[Match], query: dict[str, set[str]], warnings: Sequence[str]) -> str:
    lines = ["# 结构相似的历年赛题（仅用 problems.jsonl 结构字段）", ""]
    lines.append("查询：" + "；".join(f"{k}={','.join(sorted(v))}" for k, v in query.items() if v))
    for warning in warnings:
        lines.append(f"[WARN] {warning}")
    if not matches:
        lines.append("没有结构重叠的记录。")
    for index, match in enumerate(matches, 1):
        record = match.record
        basis = record.get("record_basis", "")
        label = f"（{DERIVED_LABEL}）" if basis == "derived" else ""
        lines.append(
            f"{index}. {record.get('problem_id')} {record.get('title', '')} "
            f"score={match.score:.3f} basis={basis}{label}"
        )
        for field, terms in match.overlaps.items():
            lines.append(f"   - {field}: {', '.join(terms)}")
        if record.get("source_url"):
            lines.append(f"   - source: {record['source_url']}")
    lines.append("")
    lines.append("相似只表示结构字段重叠，不代表同一模型适用；不得据此读取论文或经验卡。")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--library", help=f"library root (default: ${ENV_VAR} or ~/Downloads/{DEFAULT_DIRNAME})")
    for field in FIELD_WEIGHTS:
        parser.add_argument("--" + field.replace("_", "-"), nargs="+", default=[], metavar="TERM")
    parser.add_argument("--like", help="use the structure fields of this problem_id as the query")
    parser.add_argument("--profile", type=Path, help="JSON file with any of the five structure fields")
    parser.add_argument("--competition", action="append", default=[], help="filter, repeatable (e.g. CUMCM)")
    parser.add_argument("--year-min", type=int)
    parser.add_argument("--year-max", type=int)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        library = resolve_library(args.library)
        records = load_problems(library)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    query: dict[str, set[str]] = {field: set() for field in FIELD_WEIGHTS}
    exclude: list[str] = []
    if args.like:
        source = next((r for r in records if r.get("problem_id") == args.like), None)
        if source is None:
            print(f"UNKNOWN_PROBLEM_ID: {args.like}", file=sys.stderr)
            return 2
        for field in FIELD_WEIGHTS:
            query[field] |= as_set(source.get(field))
        exclude.append(args.like)
    if args.profile:
        profile = json.loads(args.profile.read_text(encoding="utf-8"))
        for field in FIELD_WEIGHTS:
            query[field] |= as_set(profile.get(field))
    for field in FIELD_WEIGHTS:
        query[field] |= set(getattr(args, field))
    if not any(query.values()):
        print("EMPTY_QUERY: give at least one structure term, --like or --profile", file=sys.stderr)
        return 2
    seen = known_terms(records)
    warnings = [
        f"{field}: '{term}' does not occur in the library vocabulary and cannot match"
        for field, terms in query.items()
        for term in sorted(terms - seen[field])
    ]
    matches = rank(
        records,
        query,
        competitions=args.competition,
        year_min=args.year_min,
        year_max=args.year_max,
        exclude_ids=exclude,
        top=args.top,
    )
    if args.json:
        payload = {
            "library_file": PROBLEMS_FILE,
            "fields_used": list(FIELD_WEIGHTS),
            "query": {k: sorted(v) for k, v in query.items() if v},
            "warnings": warnings,
            "results": [
                {
                    "problem_id": m.record.get("problem_id"),
                    "competition_id": m.record.get("competition_id"),
                    "year": m.record.get("year"),
                    "title": m.record.get("title"),
                    "score": m.score,
                    "overlaps": m.overlaps,
                    "record_basis": m.record.get("record_basis"),
                    "structure_label": DERIVED_LABEL if m.record.get("record_basis") == "derived" else None,
                    "source_url": m.record.get("source_url"),
                }
                for m in matches
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_text(matches, query, warnings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
