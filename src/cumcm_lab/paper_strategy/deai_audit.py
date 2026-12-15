"""Deterministic academic naturalness & anti-AI-ese audit with zero-drift locks."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from ._deai_docx_and_anchors import extract_author_year_citations, load_manuscript_surface, segment_paragraphs_with_locks
from ._deai_rules import STYLE_RULES, THESIS_STYLE_RULES, StyleRule, _STAT_CONTEXT_RE, _ZH_NONSTAT_SIG_RE
from ._deai_verify import _diff_counter, evaluate_rewrite_locks, format_deai_brief_markdown
from .language_lint import lint_language
from .number_lint import UNIT_SUFFIX, labeled_numbers

VALID_PROFILES = ("competition", "thesis")
DISCLAIMER = (
    "Deterministic academic style & cliche risk indicator only — not an external "
    "AIGC detector probability and does not guarantee any third-party screening score."
)

_COLON_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\\item)\s*(?:\*\*[^*\n]{2,40}\*\*|\\textbf\{[^}\n]{2,40}\})\s*[:：]", re.M)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_TEX_VERBATIM_RE = re.compile(r"\\begin\{(?:lstlisting|verbatim|minted)\}[\s\S]*?\\end\{(?:lstlisting|verbatim|minted)\}", re.I)
_TEX_MATH_ENV_RE = re.compile(r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}[\s\S]*?\\end\{\1\}", re.I)
_DISPLAY_DOLLAR_RE = re.compile(r"\$\$[\s\S]+?\$\$")
_DISPLAY_BRACKET_RE = re.compile(r"\\\[[\s\S]+?\\\]")
_INLINE_DOLLAR_RE = re.compile(r"(?<!\\)\$(?!\$)(?![0-9]+(?:\.[0-9]+)?\s*(?:to|-|–|—|and|or|与|至|到|\$))([^\n$]+?)(?<!\\)\$")
_TEX_CITE_RE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}")
_MD_BRACKET_CITE_RE = re.compile(r"(?<!\])\[(\d+(?:\s*[-–,]\s*\d+)*)\](?!\()")
_TEX_REF_RE = re.compile(r"\\(?:eq|page|auto|c|C)?ref\{([^}]+)\}")
_TEXT_XREF_RE = re.compile(r"(?:\b(?:Table|Tab\.|Figure|Fig\.|Equation|Eq\.)\s*(\d+(?:\.\d+)?)|([图表公式])\s*(\d+(?:\.\d+)?))", re.I)
_QUANT_NUMBER_RE = re.compile(r"(?<![A-Za-z_\\{])([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*\\?[%％])?)(?![A-Za-z_}])")
_HEADING_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s+\d+(?:\.\d+)*\.?\s*|\\(?:sub)*section\*?\{[^}]*\}\s*|\d+\.\s+)")
_TEX_CMD_STRIP_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{([^{}]*)\})?")
_RHETORICAL_COUNT_RE = re.compile(r"^\s*个(?:方面|维度|层面|视角|角度|部分|要点|特点|优势|环节|步骤|阶段|方向|原因|因素|问题|模块)")
_INLINE_UNIT_RE = re.compile(r"\s*(毫秒|分钟|小时|秒|天|年|千克|公斤|克|吨|千米|公里|米|万元|元|组|次|个|例|人|份|seconds?\b|minutes?\b|hours?\b|groups?\b|samples?\b)", re.I)


def _finding(code: str, category: str, line: int, match: str, excerpt: str, suggestion: str, weight: float) -> dict[str, Any]:
    return {"code": code, "category": category, "line": line, "match": match, "excerpt": excerpt, "suggestion": suggestion, "weight": weight}


def _strip_preamble_and_comments(text: str) -> tuple[str, int]:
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
    return re.sub(r"\s+%", "%", token.strip().replace(",", "").replace(r"\%", "%").replace("％", "%"))


def _is_significant_number(norm: str) -> bool:
    if any(ch in norm for ch in (".", "%", "e", "E", "-")):
        return True
    digits = norm.lstrip("+")
    return int(digits) >= 10 if digits.isdigit() else False


def _strip_math_and_code(body: str) -> tuple[str, list[str]]:
    scrubbed = _TEX_VERBATIM_RE.sub(" ", _CODE_FENCE_RE.sub(" ", body))
    formulas: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        formulas.append(_normalize_ws(match.group(0)))
        return " [MATH] "

    no_math = _INLINE_DOLLAR_RE.sub(_collect, _DISPLAY_BRACKET_RE.sub(_collect, _DISPLAY_DOLLAR_RE.sub(_collect, _TEX_MATH_ENV_RE.sub(_collect, scrubbed))))
    return no_math, formulas


def extract_protected_anchors(text: str) -> dict[str, Any]:
    body, _ = _strip_preamble_and_comments(text)
    no_math, formulas = _strip_math_and_code(body)
    citations = [f"cite:{k}" for m in _TEX_CITE_RE.finditer(no_math) for raw_k in m.group(1).split(",") if (k := raw_k.strip())]
    citations.extend(f"refnum:[{_normalize_ws(m.group(1))}]" for m in _MD_BRACKET_CITE_RE.finditer(no_math))
    citations.extend(extract_author_year_citations(no_math))

    crossrefs = [f"ref:{m.group(1).strip()}" for m in _TEX_REF_RE.finditer(no_math)]
    for m in _TEXT_XREF_RE.finditer(no_math):
        if m.group(1):
            crossrefs.append(f"{m.group(0).split()[0].rstrip('.').lower()}:{m.group(1)}")
        elif m.group(2) and m.group(3):
            crossrefs.append(f"{m.group(2)}:{m.group(3)}")

    num_surface = "\n".join(_HEADING_PREFIX_RE.sub("", ln) for ln in _TEXT_XREF_RE.sub(" ", _MD_BRACKET_CITE_RE.sub(" ", _TEX_REF_RE.sub(" ", _TEX_CITE_RE.sub(" ", no_math)))).splitlines())
    numbers: list[str] = []
    for m in _QUANT_NUMBER_RE.finditer(num_surface):
        norm, tail = _normalize_number(m.group(1)), num_surface[m.end() :]
        unit = None if _RHETORICAL_COUNT_RE.match(tail) else (_INLINE_UNIT_RE.match(tail) or UNIT_SUFFIX.match(tail))
        if unit or _is_significant_number(norm):
            numbers.append(norm + (unit[1].casefold() if unit else ""))
    for trend in re.finditer(r"(?:从|由|from\s+)\s*([+-]?\d+(?:\.\d+)?\s*\\?[%％]?)\s*(?:提高|降低|下降|增长|上升|减少|增加|升高|升|降)?(?:到|至|to)\s*([+-]?\d+(?:\.\d+)?\s*\\?[%％]?)", num_surface, re.I):
        numbers.append(_normalize_number(trend[1]) + "→" + _normalize_number(trend[2]))
    for sign in re.finditer(
        r"(?:未|不|没有|无)(?:达到|具有|呈现|存在|表现出?|见)?(?:统计学上?)?显著(?:性水平|水平|性差异|差异|性)?|"
        r"(?:达到|具有|呈现|存在)(?:统计学上?)?显著(?:性水平|水平|性差异|差异|性)|(?:统计学上?)?显著(?:性水平|性差异|差异|高于|低于|优于|劣于|相关)|"
        r"(?:差异|变化|效应|相关性?)(?:较?为?)?显著|(?:not\s+)?statistically\s+significant\b",
        num_surface, re.I,
    ):
        numbers.append("significance:" + ("negative" if re.match(r"未|不|没有|无|not", sign[0], re.I) else "positive"))
    return {
        "numbers": Counter(numbers), "formulas": Counter(formulas), "citations": Counter(citations), "crossrefs": Counter(crossrefs),
        "counts": {"numbers": len(numbers), "formulas": len(formulas), "citations": len(citations), "crossrefs": len(crossrefs)},
        "prose_surface": no_math,
    }


def detect_language(text: str) -> str:
    cjk, latin = len(_CJK_RE.findall(text)), len(_LATIN_WORD_RE.findall(text))
    if cjk >= 20 and latin >= 30 and 0.2 <= cjk / max(cjk + latin, 1) <= 0.8:
        return "mixed"
    return "zh" if cjk >= latin else "en"


def _sentence_metrics(prose: str, language: str) -> dict[str, Any]:
    semis = prose.count("；") + prose.count(";")
    cleaned = re.sub(r"^\s*\|.*\|\s*$", "", re.sub(r"^\s*#{1,6}\s+.*$", "", prose, flags=re.M), flags=re.M)
    cleaned = re.sub(r"\\(?:documentclass|usepackage|label|caption|title|author|date|includegraphics|bibliography|bibliographystyle|begin|end)(?:\[[^\]]*\])?(?:\{[^}]*\})*", " ", cleaned)
    cleaned = _TEX_CMD_STRIP_RE.sub(lambda m: f" {m.group(1)} " if m.group(1) else " ", cleaned).replace("[MATH]", " X ")
    if language == "zh":
        raw_sents = re.split(r"[。！？!?；;\n]+", cleaned)
        lengths = [ln for s in raw_sents if (ln := len(_CJK_RE.findall(s)) + len(_LATIN_WORD_RE.findall(s))) >= 6]
        starters = [s.strip()[:2] for s in raw_sents if len(_CJK_RE.findall(s)) >= 6]
    else:
        raw_sents = re.split(r"(?<=[.!?])\s+|\n{2,}", cleaned)
        lengths = [ln for s in raw_sents if (ln := len(_LATIN_WORD_RE.findall(s))) >= 4]
        starters = [" ".join(w.lower() for w in words[:2]) for s in raw_sents if len(words := _LATIN_WORD_RE.findall(s)) >= 4]
    if not lengths:
        return {"sentence_count": 0, "mean_length": 0.0, "std_length": 0.0, "burstiness_cv": 0.0, "semicolon_count": semis, "lengths": [], "repetitive_starter_runs": []}
    mean_len = sum(lengths) / len(lengths)
    std_len = math.sqrt(sum((x - mean_len) ** 2 for x in lengths) / len(lengths))
    runs, idx = [], 0
    while idx < len(starters):
        j = idx + 1
        while j < len(starters) and starters[j] == starters[idx] and starters[idx]:
            j += 1
        if j - idx >= 3:
            runs.append({"starter": starters[idx], "run_length": j - idx, "start_sentence": idx + 1})
        idx = j
    return {
        "sentence_count": len(lengths), "mean_length": round(mean_len, 2), "std_length": round(std_len, 2),
        "burstiness_cv": round(std_len / mean_len if mean_len > 0 else 0.0, 3), "semicolon_count": semis,
        "lengths": lengths, "repetitive_starter_runs": runs,
    }


def _validate_profile(profile: str) -> str:
    if profile not in VALID_PROFILES:
        raise ValueError(f"Unsupported profile {profile!r}; expected one of {VALID_PROFILES}.")
    return profile


def _scan_line_rules(
    line: str, lineno: int, rules: Sequence[StyleRule], active_langs: set[str], profile: str, *,
    category_override: str | None = None, match_prefix: str = "", flagged_dense_semi_lines: set[int] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    out, weight_sum, snippet = [], 0.0, _normalize_ws(line)[:140]
    for rule in rules:
        if rule.language == "both" or rule.language in active_langs:
            for match in rule.pattern.finditer(line):
                out.append(_finding(rule.code, category_override or rule.category, lineno, f"{match_prefix}{match.group(0)}", snippet, rule.suggestion, rule.weight))
                weight_sum += rule.weight
    if profile == "thesis" and "zh" in active_langs:
        for match in _ZH_NONSTAT_SIG_RE.finditer(line):
            if not _STAT_CONTEXT_RE.search(line[max(0, match.start() - 40) : min(len(line), match.end() + 40)]):
                out.append(_finding("ZH_NONSTAT_SIGNIFICANT", category_override or "cliche_lexicon", lineno, f"{match_prefix}{match.group(0)}", snippet, "Reserve '显著' for statistically tested results with p-values/CIs, or replace with exact magnitude.", 1.6))
                weight_sum += 1.6
        semi_count = line.count("；") + line.count(";")
        if semi_count >= 2 and (flagged_dense_semi_lines is None or lineno not in flagged_dense_semi_lines):
            out.append(_finding("ZH_DENSE_SEMICOLONS", category_override or "parallel_stacking", lineno, f"{match_prefix}{semi_count} semicolons", snippet, "Break multi-semicolon sentence chains into shorter standalone claims.", 2.0))
            weight_sum += 2.0
            if flagged_dense_semi_lines is not None:
                flagged_dense_semi_lines.add(lineno)
    return out, weight_sum


def audit_deai_text(
    text: str, *, language: str = "auto", max_risk_score: float = 30.0, profile: str = "competition",
    table_cells: Sequence[Mapping[str, Any]] | None = None, anchor_text: str | None = None,
) -> dict[str, Any]:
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
    weighted_hits, flagged_semi = 0.0, set()

    def _add(item: dict[str, Any]) -> None:
        findings.append(item)
        category_counts[item["category"]] += 1

    for rel_idx, line in enumerate(prose.splitlines()):
        if line.strip():
            hits, lw = _scan_line_rules(line, line_offset + rel_idx + 1, active_rules, active_langs, profile, flagged_dense_semi_lines=flagged_semi)
            for it in hits:
                _add(it)
            weighted_hits += lw

    extra_table_units = 0
    for cell in table_cells or ():
        ct = str(cell.get("text", "")).strip()
        if not ct:
            continue
        cl = int(cell.get("line", 0) or 0)
        if cell.get("source") == "docx_table":
            extra_table_units += len(_CJK_RE.findall(ct)) + len(_LATIN_WORD_RE.findall(ct))
            hits, cw = _scan_line_rules(ct, cl, active_rules, active_langs, profile, category_override="table_prose", match_prefix="[table] ")
            for it in hits:
                _add(it)
            weighted_hits += cw
        elif profile == "thesis" and "zh" in active_langs and cl not in flagged_semi and (sc := ct.count("；") + ct.count(";")) >= 2:
            _add(_finding("ZH_DENSE_SEMICOLONS", "table_prose", cl, f"[table] {sc} semicolons", _normalize_ws(ct)[:140], "Split semicolon-chained table prose into concise phrases.", 2.0))
            weighted_hits += 2.0
            flagged_semi.add(cl)

    bullets = list(_COLON_BULLET_RE.finditer(prose))
    if len(bullets) >= 3:
        bw = 2.0 * min(len(bullets), 6)
        findings.append(_finding("COLON_BULLET_PROSE", "template_structure", line_offset + prose[: bullets[0].start()].count("\n") + 1, f"{len(bullets)} bold-label bullet lines", _normalize_ws(bullets[0].group(0)), "Convert repetitive '**Label**: sentence' bullet chains into cohesive academic paragraphs.", bw))
        category_counts["template_structure"] += len(bullets)
        weighted_hits += bw

    primary_lang = "zh" if detected_lang == "zh" else "en"
    rhythm = _sentence_metrics(prose, primary_lang)
    cv_thr = 0.25 if primary_lang == "zh" else 0.28
    b_pen = 12.0 if (rhythm["sentence_count"] >= 5 and rhythm["burstiness_cv"] < cv_thr) else 0.0
    if b_pen:
        findings.append(_finding("LOW_SENTENCE_BURSTINESS", "uniform_rhythm", line_offset + 1, f"burstiness_cv={rhythm['burstiness_cv']} (< {cv_thr})", f"{rhythm['sentence_count']} sentences, mean={rhythm['mean_length']}, std={rhythm['std_length']}", "Mix concise claim sentences with fuller derivation/explanation sentences to remove robotic cadence.", 12.0))
        category_counts["uniform_rhythm"] += 1
    for run in rhythm["repetitive_starter_runs"]:
        rw = 2.5 * run["run_length"]
        findings.append(_finding("REPETITIVE_SENTENCE_STARTER", "uniform_rhythm", line_offset + 1, f"{run['starter']!r} x{run['run_length']}", f"Repeated opener starting around sentence #{run['start_sentence']}", "Vary grammatical subjects across consecutive sentences instead of repeating the same opener.", rw))
        category_counts["uniform_rhythm"] += 1
        weighted_hits += rw

    overclaims = lint_language(body)
    if overclaims:
        category_counts["overclaim_or_empty_praise"] += len(overclaims)
        weighted_hits += 2.5 * len(overclaims)

    unit_count = len(_CJK_RE.findall(prose)) + len(_LATIN_WORD_RE.findall(prose)) + extra_table_units
    score = min(100.0, round((weighted_hits / max(unit_count / 100.0, 1.0)) * 13.5 + b_pen, 1))
    band = "LOW" if score < 25.0 else ("MODERATE" if score < 55.0 else "HIGH")
    plan = segment_paragraphs_with_locks(prose, findings, line_offset=line_offset)
    return {
        "mode": "audit", "profile": profile, "language": detected_lang,
        "status": "PASS" if score <= max_risk_score and not overclaims else "WARN",
        "style_risk_score": score, "risk_band": band, "max_risk_score": float(max_risk_score),
        "unit_count": unit_count, "finding_count": len(findings), "overclaim_count": len(overclaims),
        "locked_paragraphs": sum(1 for p in plan if p.get("action") == "LOCKED"),
        "target_paragraphs": sum(1 for p in plan if p.get("action") == "REWRITE_TARGET"),
        "category_counts": dict(sorted(category_counts.items())), "rhythm": rhythm,
        "locked_anchors": anchors["counts"], "paragraph_plan": plan, "findings": findings,
        "overclaim_issues": overclaims, "ai_probability": None, "disclaimer": DISCLAIMER,
    }


def verify_deai_rewrite(
    original_text: str, rewritten_text: str, *, language: str = "auto", max_risk_score: float = 30.0,
    require_risk_drop: bool = True, profile: str = "competition",
    original_table_cells: Sequence[Mapping[str, Any]] | None = None, rewritten_table_cells: Sequence[Mapping[str, Any]] | None = None,
    original_anchor_text: str | None = None, rewritten_anchor_text: str | None = None,
) -> dict[str, Any]:
    profile = _validate_profile(profile)
    before_audit = audit_deai_text(original_text, language=language, max_risk_score=max_risk_score, profile=profile, table_cells=original_table_cells, anchor_text=original_anchor_text)
    after_audit = audit_deai_text(rewritten_text, language=language, max_risk_score=max_risk_score, profile=profile, table_cells=rewritten_table_cells, anchor_text=rewritten_anchor_text)
    orig_surface = original_anchor_text if original_anchor_text is not None else original_text
    rev_surface = rewritten_anchor_text if rewritten_anchor_text is not None else rewritten_text
    locks, blocking_errors = evaluate_rewrite_locks(
        orig_surface=orig_surface, rev_surface=rev_surface,
        before_anchors=extract_protected_anchors(orig_surface), after_anchors=extract_protected_anchors(rev_surface),
        before_audit=before_audit, after_audit=after_audit,
        strip_preamble_fn=_strip_preamble_and_comments, strip_math_fn=_strip_math_and_code,
    )
    warnings: list[dict[str, Any]] = []
    delta_risk = round(after_audit["style_risk_score"] - before_audit["style_risk_score"], 1)
    if require_risk_drop and before_audit["style_risk_score"] > max_risk_score and delta_risk >= 0.0:
        warnings.append({"code": "STYLE_RISK_NOT_REDUCED", "detail": f"AI-style risk score did not decrease ({before_audit['style_risk_score']} -> {after_audit['style_risk_score']})."})
    if after_audit["style_risk_score"] > max_risk_score:
        warnings.append({"code": "STYLE_RISK_ABOVE_THRESHOLD", "detail": f"Rewritten style risk score {after_audit['style_risk_score']} exceeds threshold {max_risk_score}."})
    return {
        "mode": "verify_rewrite", "profile": profile, "language": after_audit["language"],
        "status": "FAIL" if blocking_errors else ("WARN" if warnings else "PASS"),
        "risk_before": before_audit["style_risk_score"], "risk_after": after_audit["style_risk_score"],
        "delta_risk": delta_risk, "band_before": before_audit["risk_band"], "band_after": after_audit["risk_band"],
        "max_risk_score": float(max_risk_score), "burstiness_before": before_audit["rhythm"]["burstiness_cv"],
        "burstiness_after": after_audit["rhythm"]["burstiness_cv"],
        "locked_paragraphs": after_audit["locked_paragraphs"], "target_paragraphs": after_audit["target_paragraphs"],
        "locks": locks, "all_scientific_locks_passed": not blocking_errors,
        "blocking_errors": blocking_errors, "warnings": warnings,
        "before_summary": {"finding_count": before_audit["finding_count"], "category_counts": before_audit["category_counts"], "rhythm": before_audit["rhythm"]},
        "after_summary": {
            "finding_count": after_audit["finding_count"], "category_counts": after_audit["category_counts"],
            "rhythm": after_audit["rhythm"], "findings": after_audit["findings"], "paragraph_plan": after_audit["paragraph_plan"],
            "locked_paragraphs": after_audit["locked_paragraphs"], "target_paragraphs": after_audit["target_paragraphs"],
        },
        "disclaimer": DISCLAIMER,
    }


def render_deai_brief_markdown(report: Mapping[str, Any], *, source_path: str | Path, profile: str = "competition") -> str:
    _validate_profile(profile)
    active_profile = _validate_profile(str(profile if profile != "competition" else (report.get("profile") or profile)))
    return format_deai_brief_markdown(report, source_path=source_path, active_profile=active_profile, disclaimer=DISCLAIMER)


def run_paper_deai(
    source_path: Path, *, verify_against: Path | None = None, language: str = "auto", profile: str = "competition",
    max_risk_score: float | None = None, emit_brief: Path | None = None, output_json: Path | None = None, strict: bool = False,
) -> dict[str, Any]:
    profile = _validate_profile(profile)
    eff_max = float(max_risk_score) if max_risk_score is not None else (20.0 if profile == "thesis" else 30.0)
    target = Path(source_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"SOURCE_FILE_NOT_FOUND: {target}")
    surface = load_manuscript_surface(target)
    if verify_against is not None:
        orig_path = Path(verify_against).resolve()
        if not orig_path.is_file():
            raise FileNotFoundError(f"ORIGINAL_FILE_NOT_FOUND: {orig_path}")
        orig_s = load_manuscript_surface(orig_path)
        report = verify_deai_rewrite(
            orig_s["text"], surface["text"], language=language, max_risk_score=eff_max, profile=profile,
            original_table_cells=orig_s["table_cells"], rewritten_table_cells=surface["table_cells"],
            original_anchor_text=orig_s["anchor_text"], rewritten_anchor_text=surface["anchor_text"],
        )
        report["original_file"] = str(orig_path)
    else:
        report = audit_deai_text(surface["text"], language=language, max_risk_score=eff_max, profile=profile, table_cells=surface["table_cells"], anchor_text=surface["anchor_text"])
    report.update(file=str(target), format=surface["format"], profile=profile, strict=bool(strict))
    if strict and report["status"] == "WARN":
        report["status"] = "FAIL"
    if emit_brief is not None:
        bp = Path(emit_brief).resolve()
        bp.parent.mkdir(parents=True, exist_ok=True)
        bp.write_text(render_deai_brief_markdown(report, source_path=target, profile=profile), encoding="utf-8", newline="\n")
        report["brief_path"] = str(bp)
    if output_json is not None:
        op = Path(output_json).resolve()
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        report["report_path"] = str(op)
    return report
