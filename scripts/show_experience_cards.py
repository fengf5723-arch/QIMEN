"""Contrast experience cards after a learner's attempt or a finished model design.

Ranks problems with the same structure fields as ``find_similar_problems.py``
(problems.jsonl only for matching). Papers and cases are opened only to print
validation, sensitivity, weaknesses, limits and the curator's claim boundary.
The paper's idea, model, algorithm and innovation are never printed.

Not for topic selection or problem reading: those steps must not open cases.

Library root: ``--library`` > ``QIMEN_COMPETITION_LIBRARY`` >
``<home>/Downloads/数学建模竞赛库``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Sequence

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from find_similar_problems import (  # noqa: E402
    DERIVED_LABEL,
    FIELD_WEIGHTS,
    as_set,
    known_terms,
    load_problems,
    rank,
    resolve_library,
)

MAX_CARDS = 6
_ANON = re.compile(r"CASE-[A-Z0-9-]+|PAPER-[A-Z0-9-]+")
_VISIBLE = (
    ("弱点", "weaknesses"),
    ("验证做法", "validation_methods"),
    ("敏感性 / 稳健性", "sensitivity_robustness"),
    ("不适用的情形", "not_transferable_when"),
    ("原文与推断的边界", "claim_boundary"),
)


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name}:{line_number}: invalid JSON: {exc}") from exc
    return rows


def problem_key(record: dict) -> tuple:
    year = record.get("year")
    return (str(record.get("competition_id") or ""), year, str(record.get("problem_code") or ""))


def card_index(library: Path) -> dict[tuple, list[tuple[dict, dict]]]:
    cases = read_jsonl(library / "cases.jsonl")
    by_paper = {row.get("paper_id"): row for row in cases if row.get("paper_id")}
    by_case = {row.get("case_id"): row for row in cases if row.get("case_id")}
    grouped: dict[tuple, list[tuple[dict, dict]]] = {}
    for paper in read_jsonl(library / "papers.jsonl"):
        case = by_paper.get(paper.get("paper_id")) or by_case.get(paper.get("case_id"))
        if not case:
            continue
        key = problem_key(paper)
        if not key[0] or key[1] is None:
            continue
        grouped.setdefault(key, []).append((paper, case))
    return grouped


def anonymise(text: str) -> str:
    return _ANON.sub("某论文", text)


def as_lines(value: object) -> list[str]:
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def render_card(paper: dict, case: dict, index: int) -> list[str]:
    award = str(paper.get("award") or "unknown")
    note = "（官方论文集收录，不是奖项等级）" if award == "official_paper_set" else ""
    lines = [
        f"### 卡片 {index} · evidence_scope={case.get('evidence_scope') or 'unknown'} · award={award}{note}",
    ]
    shown = False
    for label, field in _VISIBLE:
        items = [anonymise(item) for item in as_lines(case.get(field))]
        if not items:
            continue
        shown = True
        lines.append(f"- {label}：")
        lines.extend(f"  - {item}" for item in items)
    if not shown:
        lines.append("- 这条卡片没有可对照的验证、敏感性或弱点。")
    return lines


def render(
    ordered: Sequence[dict],
    cards: dict[tuple, list[tuple[dict, dict]]],
    *,
    scanned: int,
) -> str:
    lines = [
        "# 经验卡对照（验证、敏感性、弱点）",
        "",
        "这些卡片是整理者对已发表论文的摘录，不是标准答案，也不是本题证据。",
        "这里不列出论文的思路、模型、算法或创新点。",
        f"查看了 {scanned} 道结构相关赛题。",
        "",
    ]
    shown = 0
    for record in ordered:
        bundle = cards.get(problem_key(record)) or []
        if not bundle:
            continue
        basis = record.get("record_basis") or ""
        label = f"（{DERIVED_LABEL}）" if basis == "derived" else ""
        lines.append(f"## {record.get('problem_id')} {record.get('title') or ''}{label}".rstrip())
        lines.append("")
        for paper, case in bundle:
            if shown == MAX_CARDS:
                break
            shown += 1
            lines.extend(render_card(paper, case, shown))
            lines.append("")
        if shown == MAX_CARDS:
            break
    if shown == 0:
        lines.append("这些赛题没有可对照的经验卡。审稿仍用已提交的 winning-paper-pitfalls.md，不要为此打开论文。")
    return "\n".join(lines).rstrip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library")
    for field in FIELD_WEIGHTS:
        parser.add_argument("--" + field.replace("_", "-"), nargs="+", default=[], metavar="TERM")
    parser.add_argument("--like", help="problem_id；先对照该题自己的卡片，再对照结构相似题")
    parser.add_argument("--top", type=int, default=8)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        library = resolve_library(args.library)
        records = load_problems(library)
        cards = card_index(library)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    query: dict[str, set[str]] = {field: set() for field in FIELD_WEIGHTS}
    source = None
    if args.like:
        source = next((row for row in records if row.get("problem_id") == args.like), None)
        if source is None:
            print(f"UNKNOWN_PROBLEM_ID: {args.like}", file=sys.stderr)
            return 2
        for field in FIELD_WEIGHTS:
            query[field] |= as_set(source.get(field))
    for field in FIELD_WEIGHTS:
        query[field] |= set(getattr(args, field))
    if not any(query.values()):
        print("EMPTY_QUERY: give at least one structure term or --like", file=sys.stderr)
        return 2
    seen = known_terms(records)
    warnings = [
        f"[WARN] {field}: '{term}' does not occur in the library vocabulary and cannot match"
        for field, terms in query.items()
        for term in sorted(terms - seen[field])
    ]
    matches = rank(
        records,
        query,
        exclude_ids=[args.like] if args.like else (),
        top=args.top,
    )
    ordered = ([source] if source is not None else []) + [match.record for match in matches]
    text = render(ordered, cards, scanned=len(ordered))
    if warnings:
        text = "\n".join(warnings) + "\n" + text
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
