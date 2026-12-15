"""Shared Markdown parsing, heading translation, memo extraction, and contest helpers."""
from __future__ import annotations

import re
from typing import Any, Mapping

from ..contest_profiles import get_contest_profile, normalize_contest_name

CIRCLED_NUMBERS: tuple[tuple[str, str], ...] = tuple((chr(0x2460 + i), f"({i + 1})") for i in range(10))
_EN_SUMMARY_HEADS = frozenset({"summary", "abstract", "summary sheet", "摘要"})
_EN_REF_HEADS = frozenset({"references", "bibliography", "参考文献"})
_EN_UNNUMBERED_PREFIXES = ("appendix", "appendices", "ai ", "ai usage", "report on use of ai", "use of ai", "declaration", "附录", "人工智能")
_ZH_HEADING_MAP: dict[str, str] = {
    "摘要": "Summary", "问题重述": "Introduction and Problem Restatement", "问题背景": "Background",
    "问题分析": "Problem Analysis", "模型假设": "Assumptions and Justifications", "符号说明": "Notations",
    "数据预处理": "Data Preprocessing", "数据处理": "Data Processing",
    "模型的建立与求解": "Model Formulation and Solution", "模型建立与求解": "Model Formulation and Solution",
    "模型建立": "Model Formulation", "模型求解": "Model Solution", "数学推导": "Mathematical Derivation",
    "算法与求解流程": "Algorithm and Solution Procedure", "实验设计": "Experimental Design",
    "结果": "Results", "结果分析": "Results and Analysis", "图表解释": "Figures and Discussion",
    "灵敏度分析": "Sensitivity Analysis", "稳健性分析": "Robustness Analysis", "鲁棒性分析": "Robustness Analysis",
    "灵敏度与稳健性分析": "Sensitivity and Robustness Analysis", "模型检验": "Model Validation",
    "模型评价与推广": "Strengths, Weaknesses, and Extensions", "模型优点": "Strengths",
    "模型局限": "Weaknesses and Limitations", "改进方向": "Extensions and Improvements",
    "结论": "Conclusions", "参考文献": "References", "附录": "Appendices",
    "政策建议": "Policy Memo", "备忘录": "Policy Memo", "AI 工具使用声明": "AI Usage Declaration",
}
_MEMO_HEAD_RE = re.compile(r"^(?:(?:policy|executive|decision)\s+memo(?:randum)?|memorandum|policy\s+letter|(?:open\s+)?letter\s+to\b|management\s+recommendations?)(?:\b|[:\s\-—])", re.I)
_MEMO_META_RE = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}(to|recipient|from|date|subject|re)\*{0,2}\s*:\s*\*{0,2}\s*(.*?)\s*\*{0,2}\s*$", re.I)
_KW_ZH_RE = re.compile(r"^\s*[*_]{0,3}\s*(?:关键[词字])\s*[*_]{0,3}\s*[：:]\s*[*_]{0,3}\s*(.+)$", re.M)
_KW_EN_RE = re.compile(r"^\s*[*_]{0,3}\s*(?:Key\s*words?|关键[词字])\s*[*_]{0,3}\s*[：:]\s*[*_]{0,3}\s*(.+)$", re.I | re.M)
_KW_STRIP_RE = re.compile(r"^\s*[*_]{0,3}\s*(?:Key\s*words?|关键[词字])\s*[*_]{0,3}\s*[：:]", re.I)
_CJK_RE, KEYWORDS_TODO = re.compile(r"[\u3400-\u9fff]"), "[KEYWORDS_TODO]"

def is_english_mode(pack: Mapping[str, Any] | None = None, *, contest: str | None = None, language: str | None = None) -> bool:
    lang = str(language or (pack or {}).get("language") or (pack or {}).get("_language") or "").strip().lower()
    if lang in {"en", "en-us", "en-gb", "english"}: return True
    if lang in {"zh", "zh-cn", "chinese", "cn"}: return False
    raw = contest or str((pack or {}).get("contest") or "")
    prof = get_contest_profile(raw)
    return prof.english_only if prof is not None else ((normalize_contest_name(raw, default="") or "") in {"apmcm", "mcm-icm"})

def translate_heading_to_english(heading: str) -> str: return _ZH_HEADING_MAP.get((heading or "").strip(), (heading or "").strip())

def strip_heading_number(title: str) -> str:
    return re.sub(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", "", (title or "").strip()).strip() or (title or "").strip()

def is_md_table(block: str) -> bool:
    lines = [ln for ln in block.strip().splitlines() if ln.strip()]
    return len(lines) >= 2 and all("|" in ln for ln in lines[:2]) and bool(re.search(r"^\s*\|?\s*:?-{3,}", lines[1]))

def split_fenced_segments(text: str) -> list[tuple[bool, str]]:
    segs: list[tuple[bool, list[str]]] = []
    fc, fl = "", 0
    for ln in (text or "").replace("\r\n", "\n").splitlines():
        if not fc:
            if m := re.match(r"^ {0,3}(`{3,}|~{3,})", ln): fc, fl = m.group(1)[0], len(m.group(1)); segs.append((True, [ln]))
            elif segs and not segs[-1][0]: segs[-1][1].append(ln)
            else: segs.append((False, [ln]))
        else:
            segs[-1][1].append(ln)
            if re.match(rf"^ {{0,3}}{re.escape(fc)}{{{fl},}}[ \t]*$", ln): fc, fl = "", 0
    return [(code, "\n".join(ls)) for code, ls in segs]

def split_top_level_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    pre, secs, fc, fl = [], [], "", 0
    for ln in (text or "").replace("\r\n", "\n").splitlines():
        if not fc and (m := re.match(r"^ {0,3}(`{3,}|~{3,})", ln)): fc, fl = m.group(1)[0], len(m.group(1))
        elif fc and re.match(rf"^ {{0,3}}{re.escape(fc)}{{{fl},}}[ \t]*$", ln): fc, fl = "", 0
        if not fc and (mh := re.match(r"^##\s+(.+)$", ln)): secs.append((mh.group(1).strip(), []))
        elif secs: secs[-1][1].append(ln)
        else: pre.append(ln)
    return "\n".join(pre), [(h, "\n".join(ls)) for h, ls in secs]

def split_markdown_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    for is_code, chunk in split_fenced_segments(text):
        if is_code: blocks.append(chunk); continue
        for st in (b.strip() for b in re.split(r"\n\s*\n", chunk) if b.strip()):
            for seg in (s.strip() for s in re.split(r"(?m)(^\$\$[\s\S]*?\$\$\s*$)", st) if s.strip()):
                if seg.startswith("$$") and seg.endswith("$$"): blocks.append(seg); continue
                lines = [ln for ln in seg.splitlines() if ln.strip()]
                if len(lines) >= 3 and not is_md_table(seg) and (idx := next((k for k in range(1, len(lines) - 1) if is_md_table("\n".join(lines[k:]))), None)) is not None:
                    blocks.extend(p for p in ("\n".join(lines[:idx]).strip(), "\n".join(lines[idx:]).strip()) if p); continue
                blocks.append(seg)
    return blocks

def split_md_table_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"): s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"): s = s[:-1]
    cells, buf, pos, n = [], [], 0, len(s)
    while pos < n:
        ch = s[pos]
        if ch == "`" and (m := re.match(r"`+[^`\n]*?`+", s[pos:])): buf.append(m.group(0)); pos += len(m.group(0)); continue
        if ch == "$" and (pos == 0 or s[pos - 1] != "\\") and (m := re.match(r"\$\$(?:\\.|(?!\$\$).)+?\$\$|\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$", s[pos:])):
            buf.append(m.group(0)); pos += len(m.group(0)); continue
        if ch == "\\" and pos + 1 < n and s[pos + 1] == "|": buf.append("|"); pos += 2; continue
        if ch == "|": cells.append("".join(buf).strip()); buf = []
        else: buf.append(ch)
        pos += 1
    cells.append("".join(buf).strip())
    return cells

def parse_bib_entries(content: str) -> list[tuple[str, list[str]]]:
    entries: list[tuple[str, list[str]]] = []
    for st in (ln.strip() for ln in content.splitlines() if ln.strip()):
        if m := re.match(r"^(?:\[(\d+)\]|(\d+)[.)、])\s*(.+)$", st): entries.append((f"ref{m.group(1) or m.group(2)}", [m.group(3).strip()]))
        elif entries: entries[-1][1].append(st)
        else: entries.append((f"ref{len(entries) + 1}", [st]))
    return entries

def is_english_memo_heading(heading: str) -> bool: return bool(_MEMO_HEAD_RE.match(strip_heading_number(heading or "").strip("*").strip()))

def extract_memo_metadata(content: str, *, heading: str = "", default_date: str = "2026") -> tuple[dict[str, str], str]:
    clean_h = strip_heading_number(heading or "").strip("*").strip()
    m_let = re.match(r"^(?:open\s+)?letter\s+to\s+(.+)$", clean_h, re.I)
    def_to = re.sub(r"^the\s+", "", m_let.group(1).strip().rstrip(":."), flags=re.I).strip() if m_let else "Decision Maker / Operations Director"
    def_sub = clean_h.split(":", 1)[1].strip() if ":" in clean_h and clean_h.split(":", 1)[1].strip() else "Actionable Policy and Operational Recommendations"
    lines, meta, last_idx, idx = (content or "").replace("\r\n", "\n").splitlines(), {}, -1, 0
    while idx < len(lines):
        st = lines[idx].strip()
        if not st: idx += 1; continue
        if m := _MEMO_META_RE.match(st):
            k, v = m.group(1).casefold(), m.group(2).strip("*").strip()
            if v: meta[{"recipient": "to", "re": "subject"}.get(k, k)] = v
            last_idx, idx = idx, idx + 1; continue
        if last_idx >= 0 and re.fullmatch(r"[-*_]{3,}", st): last_idx = idx
        break
    rem = "\n".join(lines[last_idx + 1 :]).lstrip("\n") if last_idx >= 0 else (content or "")
    return {"to": meta.get("to") or def_to, "subject": meta.get("subject") or def_sub, "date": meta.get("date") or default_date}, rem

def extract_title_abstract_keywords(preamble_md: str, parsed_sections: list[tuple[str, str]], *, fallback_title: str, english: bool, warnings: list[str] | None = None) -> tuple[str, str, list[str]]:
    title = next((m.group(1).strip() for ic, s in split_fenced_segments(preamble_md) if not ic and (m := re.search(r"(?m)^#\s+(.+)$", s))), "") or fallback_title
    kw_re, abstract_text, raw_kw = (_KW_EN_RE if english else _KW_ZH_RE), "", ""
    for raw_h, content in parsed_sections:
        ch = strip_heading_number(raw_h)
        if (translate_heading_to_english(ch).casefold() in _EN_SUMMARY_HEADS) if english else (ch == "摘要"):
            raw_kw = next((m.group(1).strip("*_").strip() for ic, s in split_fenced_segments(content) if not ic and (m := kw_re.search(s))), "")
            abstract_text = "\n".join(ln for ln in content.splitlines() if not _KW_STRIP_RE.match(ln)).strip()
            break
    if not raw_kw:
        raw_kw = next((m.group(1).strip("*_").strip() for ic, s in split_fenced_segments(preamble_md) if not ic and (m := kw_re.search(s))), "")
    kws = [it.strip("*_").rstrip("。. ").strip() for it in re.split(r"[;；,，、]+", raw_kw) if it.strip("*_").rstrip("。. ").strip()] if raw_kw else []
    if english and kws:
        en_kws = [k for k in kws if not _CJK_RE.search(k)]
        if len(en_kws) != len(kws):
            if warnings is not None: warnings.append("KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE: dropped non-English keyword(s)")
            kws = en_kws
    if not kws:
        kws = [KEYWORDS_TODO]
        if warnings is not None: warnings.append(f"No keywords found; emitted placeholder {KEYWORDS_TODO}")
    return title, abstract_text, kws
