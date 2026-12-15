"""DOCX/Markdown/TeX manuscript surface extraction, author-year locks, and paragraph blocks."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Mapping, Sequence

__all__ = ["load_manuscript_surface", "extract_author_year_citations", "segment_paragraphs_with_locks"]

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
_TEX_CMD_UNWRAP_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{([^{}]*)\})?")
_MULTICOL_RE = re.compile(r"\\(?:multicolumn|multirow)\s*\{[^}]*\}\s*\{[^}]*\}\s*\{([^{}]*)\}")
_MATH_SPAN_RE = re.compile(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|(?<!\\)\$[^$\n]+?(?<!\\)\$")
_PURE_NUM_SYMBOL_RE = re.compile(r"^[\s0-9.,%％+\-*/=<>()\[\]{}^_±×÷≤≥≈~:;·—–]+$")
_ZH_CITE_RE = re.compile(r"([\u4e00-\u9fff]{2,4}(?:(?:与|和|、)[\u4e00-\u9fff]{2,4})?(?:等)?)\s*[（(]((?:19|20)\d{2}[a-z]?)[)）]")
_ZH_PREP_PREFIX_RE = re.compile(r"^(?:如|见|据|按)")
_ZH_NON_AUTHOR_WORDS = "自|在|于|至|截至|表|图|式|年|版|第|阶段|期间|样本|数据|文献|报告|调查|统计|模型|研究|标准|规范|政策|计划|其中|以及|或者|对比|相比|结合|根据|按照|依据|参考"
_ZH_NON_AUTHOR_PREFIX_RE = re.compile(rf"^(?:{_ZH_NON_AUTHOR_WORDS})")
_ZH_NON_AUTHOR_NOUN_RE = re.compile(r"(?:截至|阶段|期间|样本|数据|文献|报告|调查|统计|模型|研究|标准|规范|政策|计划|其中|以及|或者|对比|相比|结合|根据|按照|依据|参考)")
_ZH_NON_AUTHOR_SUFFIX_RE = re.compile(r"(?:自|在|于|至|表|图|式|年|版)$")
_EN_CITE_RE = re.compile(r"\b([A-Z][a-zA-Z'-]{1,24}(?:\s+(?:&|and)\s+[A-Z][a-zA-Z'-]{1,24}|\s+et\s+al\.)?)\s*\(((?:19|20)\d{2}[a-z]?)\)")
_EN_NON_AUTHOR_WORDS = frozenset({
    "Table", "Tab", "Figure", "Fig", "Equation", "Eq", "Section", "Sec", "Chapter", "Appendix",
    "Model", "Theorem", "Lemma", "Proposition", "Algorithm", "Step", "Case", "Phase", "Part",
    "Dataset", "Data", "Spring", "Summer", "Autumn", "Winter", "January", "February", "March",
    "April", "May", "June", "July", "August", "September", "October", "November", "December",
    "China", "Beijing", "Shanghai", "ISO", "IEEE", "GB",
})
_STRUCTURAL_TEX_LINE_RE = re.compile(
    r"^\s*\\(?:documentclass|usepackage|begin|end|(?:sub)*section|chapter|part|title|author|date|maketitle|tableofcontents|"
    r"caption|label|includegraphics|bibliography|bibliographystyle|centering|hline|toprule|midrule|bottomrule|newpage|clearpage|vspace|hspace)\*?(?:\[[^\]]*\])*(?:\{.*\})?\s*$"
)
_MD_HEADING_RE = re.compile(r"^\s*#{1,6}(?:\s+.*)?$")
_MD_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TEX_TBL_BEGIN_RE = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}")
_TEX_TBL_END_RE = re.compile(r"\\end\{(tabular\*?|tabularx|longtable)\}")
_TEX_ROW_BREAK_RE = re.compile(r"(?<!\\)(?:\\\\\*?(?:\[[^\]]*\])?|\\tabularnewline\b)")


def _local(tag: str) -> str: return tag.rsplit("}", 1)[-1]
def _ws(value: str) -> str: return re.sub(r"\s+", " ", value).strip()
def _child(elem: ET.Element, name: str) -> ET.Element | None: return next((ch for ch in elem if _local(ch.tag) == name), None)


def _flag_on(elem: ET.Element) -> bool:
    val = next((v for k, v in elem.attrib.items() if _local(k) == "val"), None)
    return True if val is None else val.strip().lower() not in {"0", "false", "off"}


def _rpr_flagged(rpr: ET.Element | None, flags: frozenset[str]) -> bool:
    return rpr is not None and any(_local(ch.tag) in flags and _flag_on(ch) for ch in rpr)


def _extract_run_text(run: ET.Element) -> str:
    if _rpr_flagged(_child(run, "rPr"), frozenset({"vanish", "webHidden", "strike", "dstrike"})):
        return ""
    return "".join((ch.text or "") if (t := _local(ch.tag)) == "t" else (" " if t in {"tab", "br", "cr"} else ("-" if t == "noBreakHyphen" else "")) for ch in run)


def _collect_inline_text(node: ET.Element, parts: list[str]) -> None:
    for ch in node:
        tag = _local(ch.tag)
        if tag in {"pPr", "rPr", "del", "delText", "instrText", "moveFrom", "tbl"}:
            continue
        if tag == "r":
            parts.append(_extract_run_text(ch))
        elif tag == "AlternateContent":
            if (branch := _child(ch, "Choice") or _child(ch, "Fallback")) is not None:
                _collect_inline_text(branch, parts)
        else:
            _collect_inline_text(ch, parts)


def _extract_paragraph_text(p: ET.Element) -> str:
    ppr = _child(p, "pPr")
    if ppr is not None and _rpr_flagged(_child(ppr, "rPr"), frozenset({"vanish", "webHidden"})):
        return ""
    parts: list[str] = []
    _collect_inline_text(p, parts)
    return _ws("".join(parts))


def _is_prose_cell(cell_text: str) -> bool:
    stripped = cell_text.strip()
    if not stripped or _PURE_NUM_SYMBOL_RE.fullmatch(stripped):
        return False
    without_math = _MATH_SPAN_RE.sub(" ", stripped).strip()
    if not without_math or _PURE_NUM_SYMBOL_RE.fullmatch(without_math):
        return False
    if len(_CJK_RE.findall(stripped)) >= 18:
        return True
    latin_tokens = _LATIN_WORD_RE.findall(without_math)
    return len(latin_tokens) >= 12 and any(len(tok) >= 2 for tok in latin_tokens)


def _load_docx_surface(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError(f"DOCX_MISSING_DOCUMENT_XML: {path}")
        root = ET.fromstring(zf.read("word/document.xml"))
    body = _child(root, "body")
    body_paragraphs, all_table_texts, prose_table_cells, cell_seq = [], [], [], 0
    for child in (body if body is not None else ()):
        tag = _local(child.tag)
        if tag == "p":
            if pt := _extract_paragraph_text(child):
                body_paragraphs.append(pt)
        elif tag == "tbl":
            for tr in (ch for ch in child if _local(ch.tag) == "tr"):
                trpr = _child(tr, "trPr")
                if (hid := _child(trpr, "hidden") if trpr is not None else None) is not None and _flag_on(hid):
                    continue
                for tc in (ch for ch in tr if _local(ch.tag) == "tc"):
                    tcpr = _child(tc, "tcPr")
                    vm = _child(tcpr, "vMerge") if tcpr is not None else None
                    vm_cont = vm is not None and ((val := next((v for k, v in vm.attrib.items() if _local(k) == "val"), None)) is None or val.strip().lower() != "restart")
                    cell_text = _ws(" ".join(pt for p in tc if _local(p.tag) == "p" and (pt := _extract_paragraph_text(p))))
                    if (vm_cont and not cell_text) or not cell_text:
                        continue
                    cell_seq += 1
                    all_table_texts.append(cell_text)
                    if _is_prose_cell(cell_text):
                        prose_table_cells.append({"line": cell_seq, "text": cell_text, "source": "docx_table"})
    return {"format": "docx", "text": "\n\n".join(body_paragraphs), "anchor_text": "\n".join(body_paragraphs + all_table_texts), "table_cells": prose_table_cells}


def _extract_md_table_cells(raw: str) -> list[dict[str, Any]]:
    cells, in_fence = [], False
    for lineno, line in enumerate(raw.splitlines(), start=1):
        st = line.strip()
        if re.match(r"^(?:```|~~~)", st):
            in_fence = not in_fence
            continue
        if in_fence or not (st.startswith("|") and st.endswith("|") and len(st) >= 3) or (re.fullmatch(r"\|[\s:\-|]+\|", st) and "-" in st):
            continue
        for raw_cell in re.split(r"(?<!\\)\|", st[1:-1]):
            if _is_prose_cell(ct := _ws(raw_cell.replace(r"\|", "|"))):
                cells.append({"line": lineno, "text": ct, "source": "md_table"})
    return cells


def _skip_tex_table_args(line: str, pos: int, env_name: str) -> int:
    n, expected, seen = len(line), (2 if env_name in {"tabular*", "tabularx"} else 1), 0
    while pos < n and seen < expected:
        while pos < n and line[pos].isspace():
            pos += 1
        if pos < n and line[pos] == "[":
            end_br = line.find("]", pos + 1)
            if end_br == -1:
                break
            pos = end_br + 1
        elif pos < n and line[pos] == "{":
            depth = 0
            while pos < n:
                esc = pos > 0 and line[pos - 1] == "\\"
                depth += 1 if line[pos] == "{" and not esc else (-1 if line[pos] == "}" and not esc else 0)
                pos += 1
                if depth == 0:
                    break
            seen += 1
        else:
            break
    return pos


def _clean_tex_cell(cell: str) -> str:
    cleaned = re.sub(r"\\(?:hline|toprule|midrule|bottomrule|endfirsthead|endhead|endfoot|endlastfoot|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\})", " ", _MULTICOL_RE.sub(r" \1 ", cell))
    for _ in range(3):
        updated = _TEX_CMD_UNWRAP_RE.sub(lambda m: f" {m.group(1)} " if m.group(1) else " ", cleaned)
        if updated == cleaned:
            break
        cleaned = updated
    return _ws(cleaned.replace(r"\&", "&").replace(r"\%", "%"))


def _extract_tex_table_cells(raw: str) -> list[dict[str, Any]]:
    cells, in_table, row_buf, row_start = [], False, [], 0

    def _flush() -> None:
        nonlocal row_buf, row_start
        if joined := " ".join(row_buf).strip():
            for rc in re.split(r"(?<!\\)&", joined):
                if _is_prose_cell(ct := _clean_tex_cell(rc)):
                    cells.append({"line": row_start, "text": ct, "source": "tex_table"})
        row_buf, row_start = [], 0

    for lineno, raw_line in enumerate(raw.splitlines(), start=1):
        line = "" if raw_line.lstrip().startswith("%") else re.sub(r"(?<!\\)%.*$", "", raw_line)
        if not in_table:
            if not (mb := _TEX_TBL_BEGIN_RE.search(line)):
                continue
            in_table, line = True, line[_skip_tex_table_args(line, mb.end(), mb.group(1)) :]
        me = _TEX_TBL_END_RE.search(line)
        seg, pos = (line[: me.start()] if me else line), 0
        for mk in _TEX_ROW_BREAK_RE.finditer(seg):
            if chunk := seg[pos : mk.start()].strip():
                row_start = row_start or lineno
                row_buf.append(chunk)
            _flush()
            pos = mk.end()
        if tail := seg[pos:].strip():
            row_start = row_start or lineno
            row_buf.append(tail)
        if me:
            _flush()
            in_table = False
    return cells


def load_manuscript_surface(path: Path) -> dict[str, Any]:
    target = Path(path)
    if target.suffix.lower() == ".docx":
        return _load_docx_surface(target)
    raw = target.read_text(encoding="utf-8", errors="replace")
    fmt = "tex" if target.suffix.lower() == ".tex" else "md"
    return {"format": fmt, "text": raw, "anchor_text": raw, "table_cells": _extract_tex_table_cells(raw) if fmt == "tex" else _extract_md_table_cells(raw)}


def extract_author_year_citations(prose_no_math: str) -> list[str]:
    tokens: list[str] = []
    for m in _ZH_CITE_RE.finditer(prose_no_math):
        author = _ZH_PREP_PREFIX_RE.sub("", m.group(1))
        base = re.split(r"(?<=[\u4e00-\u9fff]{2})[与和、]|等$", author)[0]
        if len(base) >= 2 and not (_ZH_NON_AUTHOR_PREFIX_RE.search(author) or _ZH_NON_AUTHOR_NOUN_RE.search(author) or _ZH_NON_AUTHOR_SUFFIX_RE.search(base)):
            tokens.append(f"author_year:{author}({m.group(2)})")
    for m in _EN_CITE_RE.finditer(prose_no_math):
        norm = _ws(re.sub(r"\s+et\s+al\.", " et al.", re.sub(r"\s+and\s+|\s*&\s*", " & ", m.group(1))))
        parts = [p.strip() for p in re.split(r"\s+&\s+|\s+et\s+al\.", norm) if p.strip()]
        if parts and not any(p in _EN_NON_AUTHOR_WORDS for p in parts):
            tokens.append(f"author_year:{norm}({m.group(2)})")
    return tokens


def segment_paragraphs_with_locks(prose: str, findings: Sequence[Mapping[str, Any]], *, line_offset: int = 0) -> list[dict[str, Any]]:
    blocks: list[tuple[int, int, str]] = []
    cur_lines, cur_start, cur_end = [], 0, 0
    for rel_idx, line in enumerate(prose.splitlines(), start=1):
        st = line.strip()
        if not st or _MD_HEADING_RE.match(st) or _MD_TABLE_ROW_RE.match(st) or _STRUCTURAL_TEX_LINE_RE.match(st):
            if cur_lines:
                blocks.append((cur_start, cur_end, "\n".join(cur_lines)))
                cur_lines = []
            continue
        if not cur_lines:
            cur_start = line_offset + rel_idx
        cur_end = line_offset + rel_idx
        cur_lines.append(line)
    if cur_lines:
        blocks.append((cur_start, cur_end, "\n".join(cur_lines)))

    plan: list[dict[str, Any]] = []
    for p_idx, (s_ln, e_ln, b_txt) in enumerate(blocks, start=1):
        matched = [f for f in findings if f.get("category") != "table_prose" and isinstance(f.get("line"), int) and s_ln <= f["line"] <= e_ln]
        codes = [str(f["code"]) for f in matched if f.get("code")]
        plan.append({
            "paragraph_index": p_idx, "start_line": s_ln, "end_line": e_ln, "preview": _ws(b_txt)[:60],
            "unit_count": len(_CJK_RE.findall(b_txt)) + len(_LATIN_WORD_RE.findall(b_txt)),
            "finding_codes": codes, "weight_sum": round(sum(float(f.get("weight", 0.0)) for f in matched), 2),
            "action": "LOCKED" if not codes else "REWRITE_TARGET",
        })
    return plan
