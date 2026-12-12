"""Deterministic academic naturalness & anti-AI-ese audit with zero-drift locks.

This module provides a transparent, reproducible style audit for Chinese and
English mathematical modeling / academic manuscripts (.tex, .md, and .docx). It
flags high-frequency AI-style cliches, translationese, rigid transitions,
bullet-colon prose, repetitive sentence starters, and uniform sentence-length
rhythm (low burstiness), while enforcing hard preservation locks on numbers,
math formulas, citations (including author-year), cross-references, and claim
strength across rewrites.

Honest scope: ``style_risk_score`` is a deterministic lexical and structural
style indicator. It is NOT an external commercial AIGC detector probability
and does not guarantee any third-party screening score.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from ._deai_docx_and_anchors import (
    extract_author_year_citations,
    load_manuscript_surface,
    segment_paragraphs_with_locks,
)
from ._deai_rules import (
    STYLE_RULES,
    THESIS_STYLE_RULES,
    StyleRule,
    _STAT_CONTEXT_RE,
    _ZH_NONSTAT_SIG_RE,
)
from .language_lint import lint_language
from .number_lint import UNIT_SUFFIX, labeled_numbers

VALID_PROFILES = ("competition", "thesis")

DISCLAIMER = (
    "Deterministic academic style & cliche risk indicator only — not an external "
    "AIGC detector probability and does not guarantee any third-party screening score."
)


def _finding(
    code: str, category: str, line: int, match: str, excerpt: str, suggestion: str, weight: float
) -> dict[str, Any]:
    return {"code": code, "category": category, "line": line, "match": match, "excerpt": excerpt, "suggestion": suggestion, "weight": weight}

_COLON_BULLET_RE = re.compile(
    r"^\s*(?:[-*+]|\d+[.)]|\\item)\s*(?:\*\*[^*\n]{2,40}\*\*|\\textbf\{[^}\n]{2,40}\})\s*[:：]",
    re.MULTILINE,
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_TEX_VERBATIM_RE = re.compile(
    r"\\begin\{(?:lstlisting|verbatim|minted)\}[\s\S]*?\\end\{(?:lstlisting|verbatim|minted)\}",
    re.IGNORECASE,
)
_TEX_MATH_ENV_RE = re.compile(
    r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}[\s\S]*?\\end\{\1\}",
    re.IGNORECASE,
)
_DISPLAY_DOLLAR_RE = re.compile(r"\$\$[\s\S]+?\$\$")
_DISPLAY_BRACKET_RE = re.compile(r"\\\[[\s\S]+?\\\]")
_INLINE_DOLLAR_RE = re.compile(r"(?<!\\)\$(?!\$)(?![0-9]+(?:\.[0-9]+)?\s*(?:to|-|–|—|and|or|与|至|到|\$))([^\n$]+?)(?<!\\)\$")
_TEX_CITE_RE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}")
_MD_BRACKET_CITE_RE = re.compile(r"(?<!\])\[(\d+(?:\s*[-–,]\s*\d+)*)\](?!\()")
_TEX_REF_RE = re.compile(r"\\(?:eq|page|auto|c|C)?ref\{([^}]+)\}")
_TEXT_XREF_RE = re.compile(
    r"(?:\b(?:Table|Tab\.|Figure|Fig\.|Equation|Eq\.)\s*(\d+(?:\.\d+)?)|([图表公式])\s*(\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
_QUANT_NUMBER_RE = re.compile(
    r"(?<![A-Za-z_\\{])"
    r"([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*\\?[%％])?)"
    r"(?![A-Za-z_}])"
)
_HEADING_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s+\d+(?:\.\d+)*\.?\s*|\\(?:sub)*section\*?\{[^}]*\}\s*|\d+\.\s+)")
_TEX_CMD_STRIP_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{([^{}]*)\})?")


def _strip_preamble_and_comments(text: str) -> tuple[str, int]:
    """Keep document body if LaTeX \\begin{document} exists; return (body, line_offset)."""
    lines = text.splitlines()
    is_latex = r"\begin{document}" in text or r"\documentclass" in text
    start_idx = 0
    for idx, line in enumerate(lines):
        if r"\begin{document}" in line:
            lines[idx] = line.partition(r"\begin{document}")[2]
            start_idx = idx if lines[idx].strip() else idx + 1
            break
    body_lines: list[str] = []
    for line in lines[start_idx:]:
        if is_latex:
            if line.lstrip().startswith("%"):
                body_lines.append("")
                continue
            cleaned = re.sub(r"(?<!\\)%.*$", "", line)
            if r"\end{document}" in cleaned:
                body_lines.append(cleaned.split(r"\end{document}", 1)[0])
                break
            body_lines.append(cleaned)
        else:
            body_lines.append(line)
    return "\n".join(body_lines), start_idx


def _normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalize_number(token: str) -> str:
    cleaned = token.strip().replace(",", "").replace(r"\%", "%").replace("％", "%")
    cleaned = re.sub(r"\s+%", "%", cleaned)
    return cleaned


def _is_significant_number(norm: str) -> bool:
    """Focus number locks on decimals, percentages, scientific notation, negatives, or >= 10."""
    if any(ch in norm for ch in (".", "%", "e", "E", "-")):
        return True
    digits = norm.lstrip("+")
    if digits.isdigit():
        # Skip single-digit prose enumerators (1..9) that often shift when rephrasing lists;
        # keep years, counts >= 10, and zero when explicitly written as decimal/percent.
        return int(digits) >= 10
    return False


def _strip_math_and_code(body: str) -> tuple[str, list[str]]:
    scrubbed = _TEX_VERBATIM_RE.sub(" ", _CODE_FENCE_RE.sub(" ", body))
    formulas: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        formulas.append(_normalize_ws(match.group(0)))
        return " [MATH] "

    no_math = _INLINE_DOLLAR_RE.sub(
        _collect,
        _DISPLAY_BRACKET_RE.sub(_collect, _DISPLAY_DOLLAR_RE.sub(_collect, _TEX_MATH_ENV_RE.sub(_collect, scrubbed))),
    )
    return no_math, formulas


def extract_protected_anchors(text: str) -> dict[str, Any]:
    """Extract scientific anchors (numbers, formulas, citations, cross-refs) to lock across rewrites."""
    body, _ = _strip_preamble_and_comments(text)
    no_math, formulas = _strip_math_and_code(body)

    citations: list[str] = []
    for m in _TEX_CITE_RE.finditer(no_math):
        for key in m.group(1).split(","):
            k = key.strip()
            if k:
                citations.append(f"cite:{k}")
    for m in _MD_BRACKET_CITE_RE.finditer(no_math):
        citations.append(f"refnum:[{_normalize_ws(m.group(1))}]")
    citations.extend(extract_author_year_citations(no_math))

    crossrefs: list[str] = []
    for m in _TEX_REF_RE.finditer(no_math):
        crossrefs.append(f"ref:{m.group(1).strip()}")
    for m in _TEXT_XREF_RE.finditer(no_math):
        if m.group(1):
            label = m.group(0).split()[0].rstrip(".").lower()
            crossrefs.append(f"{label}:{m.group(1)}")
        elif m.group(2) and m.group(3):
            crossrefs.append(f"{m.group(2)}:{m.group(3)}")

    # Remove citations/refs/headings before scanning quantitative numbers
    num_surface = _TEX_CITE_RE.sub(" ", no_math)
    num_surface = _TEX_REF_RE.sub(" ", num_surface)
    num_surface = _MD_BRACKET_CITE_RE.sub(" ", num_surface)
    num_surface = _TEXT_XREF_RE.sub(" ", num_surface)
    num_lines = [_HEADING_PREFIX_RE.sub("", ln) for ln in num_surface.splitlines()]
    num_surface = "\n".join(num_lines)

    numbers: list[str] = []
    rhetorical_count_re = re.compile(
        r"^\s*个(?:方面|维度|层面|视角|角度|部分|要点|特点|优势|环节|步骤|阶段|方向|原因|因素|问题|模块)"
    )
    for m in _QUANT_NUMBER_RE.finditer(num_surface):
        norm = _normalize_number(m.group(1))
        tail = num_surface[m.end():]
        unit = None if rhetorical_count_re.match(tail) else (
            re.match(
                r"\s*(毫秒|分钟|小时|秒|天|年|千克|公斤|克|吨|千米|公里|米|万元|元|组|次|个|例|人|份|"
                r"seconds?\b|minutes?\b|hours?\b|groups?\b|samples?\b)", tail, re.I,
            ) or UNIT_SUFFIX.match(tail)
        )
        if unit or _is_significant_number(norm):
            numbers.append(norm + (unit[1].casefold() if unit else ""))
    for trend in re.finditer(
        r"(?:从|由|from\s+)\s*([+-]?\d+(?:\.\d+)?\s*\\?[%％]?)\s*"
        r"(?:提高|降低|下降|增长|上升|减少|增加|升高|升|降)?(?:到|至|to)\s*"
        r"([+-]?\d+(?:\.\d+)?\s*\\?[%％]?)", num_surface, re.I,
    ):
        numbers.append(_normalize_number(trend[1]) + "→" + _normalize_number(trend[2]))
    for sign in re.finditer(
        r"(?:未|不|没有|无)(?:达到|具有|呈现|存在|表现出?|见)?(?:统计学上?)?显著(?:性水平|水平|性差异|差异|性)?"
        r"|(?:达到|具有|呈现|存在)(?:统计学上?)?显著(?:性水平|水平|性差异|差异|性)"
        r"|(?:统计学上?)?显著(?:性水平|性差异|差异|高于|低于|优于|劣于|相关)"
        r"|(?:差异|变化|效应|相关性?)(?:较?为?)?显著"
        r"|(?:not\s+)?statistically\s+significant\b", num_surface, re.I,
    ):
        numbers.append("significance:" + ("negative" if re.match(r"未|不|没有|无|not", sign[0], re.I) else "positive"))

    return {
        "numbers": Counter(numbers),
        "formulas": Counter(formulas),
        "citations": Counter(citations),
        "crossrefs": Counter(crossrefs),
        "counts": {
            "numbers": len(numbers),
            "formulas": len(formulas),
            "citations": len(citations),
            "crossrefs": len(crossrefs),
        },
        "prose_surface": no_math,
    }


def detect_language(text: str) -> str:
    cjk_count = len(_CJK_RE.findall(text))
    latin_words = len(_LATIN_WORD_RE.findall(text))
    if cjk_count >= 20 and latin_words >= 30:
        ratio = cjk_count / max(cjk_count + latin_words, 1)
        if 0.2 <= ratio <= 0.8:
            return "mixed"
    return "zh" if cjk_count >= latin_words else "en"


def _clean_prose_for_sentences(prose: str) -> str:
    cleaned = re.sub(r"^\s*#{1,6}\s+.*$", "", prose, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*\|.*\|\s*$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\\(?:documentclass|usepackage|label|caption|title|author|date|includegraphics|bibliography|bibliographystyle|begin|end)(?:\[[^\]]*\])?(?:\{[^}]*\})*", " ", cleaned)
    cleaned = _TEX_CMD_STRIP_RE.sub(lambda m: f" {m.group(1)} " if m.group(1) else " ", cleaned)
    cleaned = cleaned.replace("[MATH]", " X ")
    return cleaned


def _sentence_metrics(prose: str, language: str) -> dict[str, Any]:
    semicolon_count = prose.count("；") + prose.count(";")
    cleaned = _clean_prose_for_sentences(prose)
    if language == "zh":
        raw_sentences = re.split(r"[。！？!?；;\n]+", cleaned)
        lengths = [len(_CJK_RE.findall(s)) + len(_LATIN_WORD_RE.findall(s)) for s in raw_sentences]
        lengths = [ln for ln in lengths if ln >= 6]
        starters = [s.strip()[:2] for s in raw_sentences if len(_CJK_RE.findall(s)) >= 6]
    else:
        raw_sentences = re.split(r"(?<=[.!?])\s+|\n{2,}", cleaned)
        lengths = [len(_LATIN_WORD_RE.findall(s)) for s in raw_sentences]
        lengths = [ln for ln in lengths if ln >= 4]
        starters = []
        for s in raw_sentences:
            words = _LATIN_WORD_RE.findall(s)
            if len(words) >= 4:
                starters.append(" ".join(w.lower() for w in words[:2]))

    if not lengths:
        return {
            "sentence_count": 0, "mean_length": 0.0, "std_length": 0.0, "burstiness_cv": 0.0,
            "semicolon_count": semicolon_count, "lengths": [], "repetitive_starter_runs": [],
        }

    mean_len = sum(lengths) / len(lengths)
    std_len = math.sqrt(sum((x - mean_len) ** 2 for x in lengths) / len(lengths))
    cv = std_len / mean_len if mean_len > 0 else 0.0
    runs: list[dict[str, Any]] = []
    idx = 0
    while idx < len(starters):
        j = idx + 1
        while j < len(starters) and starters[j] == starters[idx] and starters[idx]:
            j += 1
        if j - idx >= 3:
            runs.append({"starter": starters[idx], "run_length": j - idx, "start_sentence": idx + 1})
        idx = j
    return {
        "sentence_count": len(lengths), "mean_length": round(mean_len, 2), "std_length": round(std_len, 2),
        "burstiness_cv": round(cv, 3), "semicolon_count": semicolon_count, "lengths": lengths, "repetitive_starter_runs": runs,
    }


def _validate_profile(profile: str) -> str:
    if profile not in VALID_PROFILES:
        raise ValueError(f"Unsupported profile {profile!r}; expected one of {VALID_PROFILES}.")
    return profile


def _scan_line_rules(
    line: str,
    lineno: int,
    rules: Sequence[StyleRule],
    active_langs: set[str],
    profile: str,
    *,
    category_override: str | None = None,
    match_prefix: str = "",
    flagged_dense_semi_lines: set[int] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    out: list[dict[str, Any]] = []
    weight_sum = 0.0
    snippet = _normalize_ws(line)[:140]
    for rule in rules:
        if rule.language != "both" and rule.language not in active_langs:
            continue
        for match in rule.pattern.finditer(line):
            out.append(_finding(
                rule.code, category_override or rule.category, lineno,
                f"{match_prefix}{match.group(0)}", snippet, rule.suggestion, rule.weight,
            ))
            weight_sum += rule.weight
    if profile == "thesis" and "zh" in active_langs:
        for match in _ZH_NONSTAT_SIG_RE.finditer(line):
            ctx = line[max(0, match.start() - 40) : min(len(line), match.end() + 40)]
            if not _STAT_CONTEXT_RE.search(ctx):
                out.append(_finding(
                    "ZH_NONSTAT_SIGNIFICANT", category_override or "cliche_lexicon", lineno,
                    f"{match_prefix}{match.group(0)}", snippet,
                    "Reserve '显著' for statistically tested results with p-values/CIs, or replace with exact magnitude.",
                    1.6,
                ))
                weight_sum += 1.6
        semi_count = line.count("；") + line.count(";")
        if semi_count >= 2 and (flagged_dense_semi_lines is None or lineno not in flagged_dense_semi_lines):
            out.append(_finding(
                "ZH_DENSE_SEMICOLONS", category_override or "parallel_stacking", lineno,
                f"{match_prefix}{semi_count} semicolons", snippet,
                "Break multi-semicolon sentence chains into shorter standalone claims.", 2.0,
            ))
            weight_sum += 2.0
            if flagged_dense_semi_lines is not None:
                flagged_dense_semi_lines.add(lineno)
    return out, weight_sum


def _risk_band(score: float) -> str:
    if score < 25.0:
        return "LOW"
    if score < 55.0:
        return "MODERATE"
    return "HIGH"


def audit_deai_text(
    text: str,
    *,
    language: str = "auto",
    max_risk_score: float = 30.0,
    profile: str = "competition",
    table_cells: Sequence[Mapping[str, Any]] | None = None,
    anchor_text: str | None = None,
) -> dict[str, Any]:
    """Audit a manuscript string for deterministic AI-style patterns and rhythm."""
    profile = _validate_profile(profile)
    body, line_offset = _strip_preamble_and_comments(text)
    if anchor_text is not None and anchor_text != text:
        prose, _ = _strip_math_and_code(body)
        anchors = extract_protected_anchors(anchor_text)
    else:
        anchors = extract_protected_anchors(text)
        prose = anchors["prose_surface"]
    detected_lang = detect_language(prose) if language == "auto" else language.lower()
    active_langs = {"zh", "en"} if detected_lang == "mixed" else {detected_lang}
    active_rules = STYLE_RULES + THESIS_STYLE_RULES if profile == "thesis" else STYLE_RULES

    findings: list[dict[str, Any]] = []
    category_counts: Counter[str] = Counter()
    weighted_hits = 0.0
    flagged_dense_semi_lines: set[int] = set()

    def _add(item: dict[str, Any]) -> None:
        findings.append(item)
        category_counts[item["category"]] += 1

    for rel_idx, line in enumerate(prose.splitlines()):
        if not line.strip():
            continue
        lineno = line_offset + rel_idx + 1
        hits, line_w = _scan_line_rules(
            line, lineno, active_rules, active_langs, profile, flagged_dense_semi_lines=flagged_dense_semi_lines
        )
        for item in hits:
            _add(item)
        weighted_hits += line_w

    extra_table_units = 0
    for cell in table_cells or ():
        cell_text = str(cell.get("text", "")).strip()
        if not cell_text:
            continue
        cell_line = int(cell.get("line", 0) or 0)
        if cell.get("source") == "docx_table":
            extra_table_units += len(_CJK_RE.findall(cell_text)) + len(_LATIN_WORD_RE.findall(cell_text))
            hits, cell_w = _scan_line_rules(
                cell_text, cell_line, active_rules, active_langs, profile,
                category_override="table_prose", match_prefix="[table] ",
            )
            for item in hits:
                _add(item)
            weighted_hits += cell_w
        elif profile == "thesis" and "zh" in active_langs and cell_line not in flagged_dense_semi_lines:
            semi_count = cell_text.count("；") + cell_text.count(";")
            if semi_count >= 2:
                _add(_finding(
                    "ZH_DENSE_SEMICOLONS", "table_prose", cell_line, f"[table] {semi_count} semicolons",
                    _normalize_ws(cell_text)[:140], "Split semicolon-chained table prose into concise phrases.", 2.0,
                ))
                weighted_hits += 2.0
                flagged_dense_semi_lines.add(cell_line)

    # Bullet-colon prose check (>= 3 occurrences in one document indicates template prose)
    bullet_matches = list(_COLON_BULLET_RE.finditer(prose))
    if len(bullet_matches) >= 3:
        first_line = line_offset + prose[: bullet_matches[0].start()].count("\n") + 1
        bullet_weight = 2.0 * min(len(bullet_matches), 6)
        findings.append(
            _finding(
                "COLON_BULLET_PROSE", "template_structure", first_line,
                f"{len(bullet_matches)} bold-label bullet lines", _normalize_ws(bullet_matches[0].group(0)),
                "Convert repetitive '**Label**: sentence' bullet chains into cohesive academic paragraphs.", bullet_weight,
            )
        )
        category_counts["template_structure"] += len(bullet_matches)
        weighted_hits += bullet_weight

    # Sentence rhythm / burstiness check
    primary_lang = "zh" if detected_lang == "zh" else "en"
    rhythm = _sentence_metrics(prose, primary_lang)
    burstiness_penalty = 0.0
    cv_threshold = 0.25 if primary_lang == "zh" else 0.28
    if rhythm["sentence_count"] >= 5 and rhythm["burstiness_cv"] < cv_threshold:
        burstiness_penalty = 12.0
        findings.append(
            _finding(
                "LOW_SENTENCE_BURSTINESS", "uniform_rhythm", line_offset + 1,
                f"burstiness_cv={rhythm['burstiness_cv']} (< {cv_threshold})",
                f"{rhythm['sentence_count']} sentences, mean={rhythm['mean_length']}, std={rhythm['std_length']}",
                "Mix concise claim sentences with fuller derivation/explanation sentences to remove robotic cadence.", 12.0,
            )
        )
        category_counts["uniform_rhythm"] += 1

    for run in rhythm["repetitive_starter_runs"]:
        run_weight = 2.5 * run["run_length"]
        findings.append(
            _finding(
                "REPETITIVE_SENTENCE_STARTER", "uniform_rhythm", line_offset + 1,
                f"{run['starter']!r} x{run['run_length']}", f"Repeated opener starting around sentence #{run['start_sentence']}",
                "Vary grammatical subjects across consecutive sentences instead of repeating the same opener.", run_weight,
            )
        )
        category_counts["uniform_rhythm"] += 1
        weighted_hits += run_weight

    # Cross-check overclaims via QIMEN's existing evidence-oriented language_lint
    overclaim_issues = lint_language(body)
    for item in overclaim_issues:
        category_counts["overclaim_or_empty_praise"] += 1
        weighted_hits += 2.5

    # Compute transparent density-normalized score (0..100)
    unit_count = len(_CJK_RE.findall(prose)) + len(_LATIN_WORD_RE.findall(prose)) + extra_table_units
    per_100_units = weighted_hits / max(unit_count / 100.0, 1.0)
    score = min(100.0, round(per_100_units * 13.5 + burstiness_penalty, 1))
    band = _risk_band(score)
    paragraph_plan = segment_paragraphs_with_locks(prose, findings, line_offset=line_offset)
    locked_paragraphs = sum(1 for p in paragraph_plan if p.get("action") == "LOCKED")
    target_paragraphs = sum(1 for p in paragraph_plan if p.get("action") == "REWRITE_TARGET")

    status = "PASS" if score <= max_risk_score and not overclaim_issues else "WARN"
    return {
        "mode": "audit", "profile": profile, "language": detected_lang, "status": status,
        "style_risk_score": score, "risk_band": band, "max_risk_score": float(max_risk_score),
        "unit_count": unit_count, "finding_count": len(findings), "overclaim_count": len(overclaim_issues),
        "locked_paragraphs": locked_paragraphs, "target_paragraphs": target_paragraphs,
        "category_counts": dict(sorted(category_counts.items())), "rhythm": rhythm,
        "locked_anchors": anchors["counts"], "paragraph_plan": paragraph_plan,
        "findings": findings, "overclaim_issues": overclaim_issues, "ai_probability": None, "disclaimer": DISCLAIMER,
    }


def _diff_counter(before: Counter[str], after: Counter[str]) -> dict[str, Any]:
    missing = list((before - after).elements())
    added = list((after - before).elements())
    return {
        "locked": not missing and not added,
        "before_count": sum(before.values()),
        "after_count": sum(after.values()),
        "missing": missing[:25],
        "added": added[:25],
    }


def verify_deai_rewrite(
    original_text: str,
    rewritten_text: str,
    *,
    language: str = "auto",
    max_risk_score: float = 30.0,
    require_risk_drop: bool = True,
    profile: str = "competition",
    original_table_cells: Sequence[Mapping[str, Any]] | None = None,
    rewritten_table_cells: Sequence[Mapping[str, Any]] | None = None,
    original_anchor_text: str | None = None,
    rewritten_anchor_text: str | None = None,
) -> dict[str, Any]:
    """Verify a de-AI-ese rewrite preserved all scientific anchors while reducing style risk."""
    profile = _validate_profile(profile)
    before_audit = audit_deai_text(
        original_text, language=language, max_risk_score=max_risk_score, profile=profile,
        table_cells=original_table_cells, anchor_text=original_anchor_text,
    )
    after_audit = audit_deai_text(
        rewritten_text, language=language, max_risk_score=max_risk_score, profile=profile,
        table_cells=rewritten_table_cells, anchor_text=rewritten_anchor_text,
    )
    before_anchors = extract_protected_anchors(original_anchor_text if original_anchor_text is not None else original_text)
    after_anchors = extract_protected_anchors(rewritten_anchor_text if rewritten_anchor_text is not None else rewritten_text)
    num_lock = _diff_counter(before_anchors["numbers"], after_anchors["numbers"])
    num_lock["locked"] = not (num_lock["missing"] or num_lock["added"])

    def bindings(text: str, known_entities: Sequence[str] | None = None) -> dict[tuple[str, str], Counter]:
        body, _ = _strip_preamble_and_comments(text)
        result: dict[tuple[str, str], Counter] = {}
        for entity, metric, value in labeled_numbers(_CODE_FENCE_RE.sub("", body), known_entities=known_entities).values():
            result.setdefault((entity, metric), Counter())[value] += 1
        return result

    original = bindings(original_anchor_text if original_anchor_text is not None else original_text)
    original_entities = sorted({entity for entity, _ in original if entity})
    revised = bindings(
        rewritten_anchor_text if rewritten_anchor_text is not None else rewritten_text,
        known_entities=original_entities or None,
    )
    shared = sorted(original.keys() & revised.keys())
    # A changed multi-model statement cannot silently downgrade to presence-only verification.
    if len(original) >= 2:
        shared = sorted(original.keys())
    entity_metrics_orig: dict[str, set[str]] = {}
    for ent, met in original:
        entity_metrics_orig.setdefault(ent, set()).add(met)
    revised_by_entity: dict[str, Counter] = {}
    for (ent, _met), cnt in revised.items():
        revised_by_entity.setdefault(ent, Counter()).update(cnt)

    def _revised_for(key: tuple[str, str]) -> Counter:
        if key in revised:
            return revised[key]
        ent, met = key
        # Allow legitimate rewording that drops redundant metric nouns when the entity stays unambiguous.
        if met and (ent, "") in revised and len(entity_metrics_orig.get(ent, set())) == 1:
            return revised[(ent, "")]
        if not met and ent in revised_by_entity and len(entity_metrics_orig.get(ent, set())) == 1:
            return revised_by_entity[ent]
        return Counter()

    changed = [
        {"entity": key[0], "metric": key[1],
         "before": sorted(map(str, original[key].elements())),
         "after": sorted(map(str, _revised_for(key).elements()))}
        for key in shared if original[key] != _revised_for(key)
    ]
    matched_keys = sum(1 for key in shared if original[key] == _revised_for(key))
    num_lock["binding_count"] = matched_keys if shared else len(original.keys() & revised.keys())
    num_lock["verification_scope"] = "entity_value" if shared else "number_presence"
    num_lock["binding_changes"] = changed
    if changed:
        num_lock["locked"] = False
    formula_lock = _diff_counter(before_anchors["formulas"], after_anchors["formulas"])
    cite_lock = _diff_counter(before_anchors["citations"], after_anchors["citations"])
    xref_lock = _diff_counter(before_anchors["crossrefs"], after_anchors["crossrefs"])

    before_overclaims = Counter(i["code"] for i in before_audit["overclaim_issues"])
    after_overclaims = Counter(i["code"] for i in after_audit["overclaim_issues"])
    new_overclaims = list((after_overclaims - before_overclaims).elements())
    claim_lock = {
        "locked": not new_overclaims, "before_count": before_audit["overclaim_count"],
        "after_count": after_audit["overclaim_count"], "new_overclaims": new_overclaims,
    }

    blocking_errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for lock_info, code, detail in (
        (num_lock, "LOCKED_NUMBER_DRIFT", f"Missing {num_lock['missing']}, added {num_lock['added']}, changed assignments {changed[:10]}."),
        (formula_lock, "LOCKED_FORMULA_DRIFT", f"Removed {formula_lock['missing']}, added {formula_lock['added']}."),
        (cite_lock, "LOCKED_CITATION_DRIFT", f"Removed {cite_lock['missing']}, added {cite_lock['added']}."),
        (xref_lock, "LOCKED_CROSSREF_DRIFT", f"Removed {xref_lock['missing']}, added {xref_lock['added']}."),
        (claim_lock, "NEW_OVERCLAIM_INTRODUCED", f"Rewrite introduced new overclaim / empty praise code(s): {new_overclaims}"),
    ):
        if not lock_info["locked"]:
            blocking_errors.append({"code": code, "detail": detail})

    delta_risk = round(after_audit["style_risk_score"] - before_audit["style_risk_score"], 1)
    if require_risk_drop and before_audit["style_risk_score"] > max_risk_score and delta_risk >= 0.0:
        warnings.append({"code": "STYLE_RISK_NOT_REDUCED", "detail": f"AI-style risk score did not decrease ({before_audit['style_risk_score']} -> {after_audit['style_risk_score']})."})
    if after_audit["style_risk_score"] > max_risk_score:
        warnings.append({"code": "STYLE_RISK_ABOVE_THRESHOLD", "detail": f"Rewritten style risk score {after_audit['style_risk_score']} exceeds threshold {max_risk_score}."})

    status = "FAIL" if blocking_errors else ("WARN" if warnings else "PASS")

    return {
        "mode": "verify_rewrite", "profile": profile, "language": after_audit["language"], "status": status,
        "risk_before": before_audit["style_risk_score"], "risk_after": after_audit["style_risk_score"],
        "delta_risk": delta_risk, "band_before": before_audit["risk_band"], "band_after": after_audit["risk_band"],
        "max_risk_score": float(max_risk_score), "burstiness_before": before_audit["rhythm"]["burstiness_cv"],
        "burstiness_after": after_audit["rhythm"]["burstiness_cv"],
        "locked_paragraphs": after_audit["locked_paragraphs"], "target_paragraphs": after_audit["target_paragraphs"],
        "locks": {"numbers": num_lock, "formulas": formula_lock, "citations": cite_lock, "crossrefs": xref_lock, "claims": claim_lock},
        "all_scientific_locks_passed": not blocking_errors, "blocking_errors": blocking_errors, "warnings": warnings,
        "before_summary": {
            "finding_count": before_audit["finding_count"], "category_counts": before_audit["category_counts"], "rhythm": before_audit["rhythm"],
        },
        "after_summary": {
            "finding_count": after_audit["finding_count"], "category_counts": after_audit["category_counts"],
            "rhythm": after_audit["rhythm"], "findings": after_audit["findings"],
            "paragraph_plan": after_audit["paragraph_plan"], "locked_paragraphs": after_audit["locked_paragraphs"],
            "target_paragraphs": after_audit["target_paragraphs"],
        },
        "disclaimer": DISCLAIMER,
    }


def render_deai_brief_markdown(
    report: Mapping[str, Any], *, source_path: str | Path, profile: str = "competition"
) -> str:
    """Render an actionable, zero-drift rewrite brief for human or AI editing."""
    _validate_profile(profile)
    active_profile = _validate_profile(str(profile if profile != "competition" else (report.get("profile") or profile)))
    src = str(source_path)
    locks = report.get("locked_anchors") or {k: v.get("before_count", 0) for k, v in (report.get("locks") or {}).items()}
    findings: Sequence[Mapping[str, Any]] = report.get("findings") or report.get("after_summary", {}).get("findings") or []
    paragraph_plan: Sequence[Mapping[str, Any]] = (
        report.get("paragraph_plan") or report.get("after_summary", {}).get("paragraph_plan") or []
    )
    score = report.get("style_risk_score", report.get("risk_after", 0.0))
    band = report.get("risk_band", report.get("band_after", "LOW"))

    lines = [
        "# QIMEN Zero-Drift Academic Style (De-AI-ese) Rewrite Brief", "",
        f"- **Source Manuscript**: `{src}`",
        f"- **Profile**: `{active_profile}`",
        f"- **Detected Language**: `{report.get('language', 'auto')}`",
        f"- **Style Risk Index**: `{score} / 100` (`{band}`)",
        f"- **Scope Note**: {DISCLAIMER}", "",
        "## Hard Preservation Locks (MUST NOT Change)", "",
        f"1. Keep every quantitative result number, unit, percentage, and sign identical (`{locks.get('numbers', 0)}` locked items).",
        f"2. Keep every LaTeX math formula (`$...$`, `$$...$$`, `equation`/`align`) intact (`{locks.get('formulas', 0)}` locked blocks).",
        f"3. Keep every bibliography citation (`\\cite{{...}}`, `[1]`, author-year) and cross-reference (`\\ref{{...}}`, Table/Figure refs) intact (`{locks.get('citations', 0)}` citations, `{locks.get('crossrefs', 0)}` cross-refs).",
        "4. Never upgrade correlation to causation, heuristic/time-limited solutions to global optima, or inject unverified explanations.", "",
        "## Paragraph-Level Surgical Plan", "",
    ]
    if not paragraph_plan:
        lines.append("- No prose paragraphs segmented.")
    else:
        locked_cnt = sum(1 for p in paragraph_plan if p.get("action") == "LOCKED")
        target_cnt = sum(1 for p in paragraph_plan if p.get("action") == "REWRITE_TARGET")
        lines.append(f"- Summary: `{locked_cnt}` `LOCKED (do not edit)` | `{target_cnt}` `REWRITE_TARGET` paragraphs.")
        for p in paragraph_plan:
            tag = "LOCKED (do not edit)" if p.get("action") == "LOCKED" else f"REWRITE_TARGET ({', '.join(p.get('finding_codes', []))})"
            lines.append(
                f"- **P{p.get('paragraph_index', '?')}** (Lines {p.get('start_line', '?')}-{p.get('end_line', '?')}, "
                f"{p.get('unit_count', 0)} units): `{tag}` — `{p.get('preview', '')}`"
            )
    table_targets = [f for f in findings if f.get("category") == "table_prose"]
    if table_targets:
        lines.append(f"- **Table-Cell Targets**: `{len(table_targets)}` flagged table-cell prose item(s) listed below.")
    lines.extend(["", "## Flagged Style & Rhythm Items", ""])
    if not findings:
        lines.append("- No high-risk AI-style patterns detected. Manuscript prose is clean.")
    else:
        for idx, item in enumerate(findings, start=1):
            lines.append(f"{idx}. **Line {item.get('line', '?')} · `{item.get('code')}`** — matched `{item.get('match')}`")
            lines.append(f"   - Excerpt: `{item.get('excerpt', '')}`")
            lines.append(f"   - Action: {item.get('suggestion', '')}")
    profile_flag = f" --profile {active_profile}" if active_profile != "competition" else ""
    lines.extend([
        "", "## Post-Rewrite Verification Command", "",
        "After revising into a new file (keep the original manuscript untouched), verify zero drift:", "",
        "```bash", f"qimen paper deai <rewritten_file> --verify-against {src}{profile_flag} --strict", "```", "",
    ])
    return "\n".join(lines)


def run_paper_deai(
    source_path: Path,
    *,
    verify_against: Path | None = None,
    language: str = "auto",
    profile: str = "competition",
    max_risk_score: float | None = None,
    emit_brief: Path | None = None,
    output_json: Path | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """File-level entry point for ``qimen paper deai``."""
    profile = _validate_profile(profile)
    effective_max = float(max_risk_score) if max_risk_score is not None else (20.0 if profile == "thesis" else 30.0)
    target = Path(source_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"SOURCE_FILE_NOT_FOUND: {target}")
    surface = load_manuscript_surface(target)

    if verify_against is not None:
        orig_path = Path(verify_against).resolve()
        if not orig_path.is_file():
            raise FileNotFoundError(f"ORIGINAL_FILE_NOT_FOUND: {orig_path}")
        orig_surface = load_manuscript_surface(orig_path)
        report = verify_deai_rewrite(
            orig_surface["text"], surface["text"], language=language, max_risk_score=effective_max, profile=profile,
            original_table_cells=orig_surface["table_cells"], rewritten_table_cells=surface["table_cells"],
            original_anchor_text=orig_surface["anchor_text"], rewritten_anchor_text=surface["anchor_text"],
        )
        report["original_file"] = str(orig_path)
    else:
        report = audit_deai_text(
            surface["text"], language=language, max_risk_score=effective_max, profile=profile,
            table_cells=surface["table_cells"], anchor_text=surface["anchor_text"],
        )

    report["file"] = str(target)
    report["format"] = surface["format"]
    report["profile"] = profile
    report["strict"] = bool(strict)
    if strict and report["status"] == "WARN":
        report["status"] = "FAIL"

    if emit_brief is not None:
        brief_path = Path(emit_brief).resolve()
        brief_path.parent.mkdir(parents=True, exist_ok=True)
        brief_path.write_text(
            render_deai_brief_markdown(report, source_path=target, profile=profile), encoding="utf-8", newline="\n"
        )
        report["brief_path"] = str(brief_path)

    if output_json is not None:
        import json

        out_path = Path(output_json).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        report["report_path"] = str(out_path)

    return report
