"""DOCX / PDF / supporting package.  Missing tools are recorded, never faked as PASS."""

from __future__ import annotations

import shutil
import re
import subprocess
import textwrap
from pathlib import Path
from typing import Any

from .io import copy_snapshot, sha256_file, utc_now, write_json, write_text
from .longform_generic import is_english_mode, translate_heading_to_english


def write_tex(run_dir: Path, sections: dict[str, str]) -> Path:
    body = sections["abstract"].replace("%", r"\%")
    tex = r"""\documentclass[UTF8,a4paper,12pt]{ctexart}
\usepackage{graphicx}
\usepackage{geometry}
\geometry{margin=2.5cm}
\setCJKmainfont{SimSun}
\setCJKsansfont{SimHei}
\setmainfont{Times New Roman}
\linespread{1.25}
\setlength{\parindent}{2em}
\setlength{\parskip}{0pt}
\title{2026年全国大学生数学建模竞赛 B题}
\date{}
\begin{document}
\maketitle
\begin{abstract}
""" + body + r"""
\end{abstract}
\section{问题重述}
""" + sections["problem"] + r"""
\section{假设}
""" + sections["assumptions"].replace("- ", r"\item ") + r"""
\section{结论}
""" + sections["conclusion"] + r"""
\end{document}
"""
    path = Path(run_dir) / "paper" / "main.tex"
    write_text(path, tex)
    return path


def _set_run_font(run, *, east_asia: str = "SimSun", ascii_font: str = "Times New Roman", size: float = 12, bold: bool = False) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = ascii_font
    run.font.color.rgb = RGBColor(0, 0, 0)
    rPr = run._element.get_or_add_rPr()
    for name in list(rPr.color.attrib):
        if "theme" in name.lower():
            del rPr.color.attrib[name]
    for tag, value in (("szCs", str(round(size * 2))), ("bCs", "1" if bold else "0")):
        element = rPr.find(qn("w:" + tag))
        if element is None:
            element = OxmlElement("w:" + tag)
            rPr.append(element)
        element.set(qn("w:val"), value)
    for tag in ("spacing", "kern"):
        for element in list(rPr.findall(qn("w:" + tag))):
            rPr.remove(element)
    rFonts = rPr.get_or_add_rFonts()
    for name in list(rFonts.attrib):
        if "theme" in name.lower():
            del rFonts.attrib[name]
    rFonts.set(qn("w:ascii"), ascii_font)
    rFonts.set(qn("w:hAnsi"), ascii_font)
    rFonts.set(qn("w:eastAsia"), east_asia)


def _append_word_field(paragraph, field_name: str, *, east_asia: str = "SimSun", ascii_font: str = "Times New Roman", size: float = 10.5) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run = paragraph.add_run()
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr)
    run._r.append(fld_char2)
    _set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size)


def _add_page_number(doc) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    section = doc.sections[0]
    footer = section.footer
    footer.is_linked_to_previous = False
    paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.first_line_indent = Pt(0)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.0
    _append_word_field(paragraph, "PAGE", size=10.5)


def _add_english_header(doc, *, control_number: str) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    section = doc.sections[0]
    section.different_first_page_header_footer = True
    header = section.header
    header.is_linked_to_previous = False
    for p in list(header.paragraphs):
        p.text = ""
    tbl = header.add_table(rows=1, cols=2, width=Inches(6.27))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement("w:" + side)
        border.set(qn("w:val"), "single" if side == "bottom" else "nil")
        border.set(qn("w:sz"), "4")
        border.set(qn("w:color"), "666666")
        borders.append(border)
    tbl._tbl.tblPr.append(borders)
    left_p = tbl.cell(0, 0).paragraphs[0]
    left_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    left_p.paragraph_format.first_line_indent = Pt(0)
    left_p.paragraph_format.space_after = Pt(2)
    r_left = left_p.add_run(f"Team #{control_number}")
    _set_run_font(r_left, east_asia="Times New Roman", ascii_font="Times New Roman", size=10)

    right_p = tbl.cell(0, 1).paragraphs[0]
    right_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    right_p.paragraph_format.first_line_indent = Pt(0)
    right_p.paragraph_format.space_after = Pt(2)
    r_p1 = right_p.add_run("Page ")
    _set_run_font(r_p1, east_asia="Times New Roman", ascii_font="Times New Roman", size=10)
    _append_word_field(right_p, "PAGE", east_asia="Times New Roman", ascii_font="Times New Roman", size=10)
    r_p2 = right_p.add_run(" of ")
    _set_run_font(r_p2, east_asia="Times New Roman", ascii_font="Times New Roman", size=10)
    _append_word_field(right_p, "NUMPAGES", east_asia="Times New Roman", ascii_font="Times New Roman", size=10)


def _is_table_block(block: str) -> bool:
    lines = [line for line in block.strip().splitlines() if line.strip()]
    return len(lines) >= 2 and all("|" in line for line in lines[:2]) and bool(re.search(r"^\s*\|?\s*:?-{3,}", lines[1]))


def _populate_formatted_runs(
    paragraph,
    text: str,
    *,
    size: float = 12,
    base_bold: bool = False,
    east_asia: str = "SimSun",
    ascii_font: str = "Times New Roman",
) -> None:
    parts = re.split(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)", text or "")
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            run = paragraph.add_run(part[2:-2])
            _set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size, bold=True)
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
            run = paragraph.add_run(part[1:-1])
            _set_run_font(run, east_asia=east_asia, ascii_font="Consolas", size=size, bold=base_bold)
        else:
            run = paragraph.add_run(part)
            _set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size, bold=base_bold)


def _split_fenced_segments(text: str) -> list[tuple[bool, str]]:
    lines = (text or "").replace("\r\n", "\n").splitlines()
    segments: list[tuple[bool, list[str]]] = []
    fence_char = ""
    fence_len = 0
    for line in lines:
        if not fence_char:
            m_open = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if m_open:
                fence_char = m_open.group(1)[0]
                fence_len = len(m_open.group(1))
                segments.append((True, [line]))
            else:
                if segments and not segments[-1][0]:
                    segments[-1][1].append(line)
                else:
                    segments.append((False, [line]))
        else:
            segments[-1][1].append(line)
            if re.match(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$", line):
                fence_char = ""
                fence_len = 0
    return [(is_code, "\n".join(seg_lines)) for is_code, seg_lines in segments]


def _split_docx_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    for is_code, chunk in _split_fenced_segments(text):
        if is_code:
            blocks.append(chunk)
            continue
        raw_blocks = re.split(r"\n\s*\n", chunk)
        for raw_block in raw_blocks:
            stripped = raw_block.strip()
            if not stripped:
                continue
            lines = [line for line in stripped.splitlines() if line.strip()]
            if len(lines) >= 3 and not _is_table_block(stripped):
                split_idx = None
                for k in range(1, len(lines) - 1):
                    if _is_table_block("\n".join(lines[k:])):
                        split_idx = k
                        break
                if split_idx is not None:
                    prefix = "\n".join(lines[:split_idx]).strip()
                    table_part = "\n".join(lines[split_idx:]).strip()
                    if prefix:
                        blocks.append(prefix)
                    if table_part:
                        blocks.append(table_part)
                    continue
            blocks.append(stripped)
    return blocks


def _add_table(doc, block: str, *, east_asia: str = "SimSun", ascii_font: str = "Times New Roman") -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    lines = [line.strip() for line in block.strip().splitlines() if line.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", line)]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    if not rows:
        return
    width = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Normal Table"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement("w:" + side)
        border.set(qn("w:val"), "single" if side in ("top", "bottom") else "nil")
        border.set(qn("w:sz"), "12")
        border.set(qn("w:color"), "000000")
        borders.append(border)
    table._tbl.tblPr.append(borders)
    for i, row in enumerate(rows):
        row_props = table.rows[i]._tr.get_or_add_trPr()
        row_props.append(OxmlElement("w:cantSplit"))
        if i == 0:
            row_props.append(OxmlElement("w:tblHeader"))
        for j in range(width):
            cell = table.cell(i, j)
            cell.text = ""
            cell_val = row[j] if j < len(row) else ""
            if i == 0:
                cell_borders = OxmlElement("w:tcBorders")
                border = OxmlElement("w:bottom")
                border.set(qn("w:val"), "single")
                border.set(qn("w:sz"), "6")
                cell_borders.append(border)
                cell._tc.get_or_add_tcPr().append(cell_borders)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.first_line_indent = Pt(0)
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.15
                paragraph.paragraph_format.keep_with_next = i == 0
                _populate_formatted_runs(
                    paragraph,
                    cell_val,
                    size=10.5,
                    base_bold=(i == 0),
                    east_asia=east_asia,
                    ascii_font=ascii_font,
                )


def _resolve_docx_image(item: dict[str, Any], *, base_dirs: list[Path] | None = None) -> Path | None:
    """Word embeds PNG. Vector PDF/SVG stay as sidecars, not a quality downgrade."""

    candidates: list[Path] = []
    roots = list(base_dirs or [])
    for key in ("path", "tex_graphic"):
        raw_str = str(item.get(key) or "").strip()
        if not raw_str:
            continue
        raw_paths = [Path(raw_str)]
        if not Path(raw_str).is_absolute():
            raw_paths.extend(root / raw_str for root in roots)
        for raw in raw_paths:
            candidates.append(raw)
            candidates.append(raw.with_suffix(".png"))
            if raw.parent.name in {"pdf", "svg"}:
                candidates.append(raw.parent.parent / "png" / f"{raw.stem}.png")
            if raw.parent.name == "figures":
                candidates.append(raw.parent / "png" / f"{raw.stem}.png")
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            return path
    return None


def _add_body(
    doc,
    text: str,
    figures: list[dict[str, Any]] | None = None,
    *,
    base_dir: Path | None = None,
    english: bool = False,
    run_dir: Path | None = None,
) -> int:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    east_asia = "Times New Roman" if english else "SimSun"
    ascii_font = "Times New Roman"
    base_dirs = [p for p in (base_dir, base_dir.parent if base_dir is not None else None, run_dir) if p is not None]
    used_figs: set[str] = set()
    embedded_paths: set[Path] = set()
    embedded_count = 0
    for block in _split_docx_blocks(text or ""):
        m_fence = re.match(r"^( {0,3})(`{3,}|~{3,})", block)
        if m_fence:
            indent_len = len(m_fence.group(1))
            fence_tok = m_fence.group(2)
            code_lines = block.splitlines()
            if len(code_lines) >= 2 and re.match(
                rf"^ {{0,3}}{re.escape(fence_tok[0])}{{{len(fence_tok)},}}[ \t]*$",
                code_lines[-1],
            ):
                body_lines = code_lines[1:-1]
            else:
                body_lines = code_lines[1:]
            if indent_len > 0:
                body_lines = [re.sub(rf"^ {{0,{indent_len}}}", "", ln) for ln in body_lines]
            code_para = doc.add_paragraph()
            code_para.paragraph_format.first_line_indent = Pt(0)
            code_para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            code_para.paragraph_format.line_spacing = 1.1
            code_para.paragraph_format.space_before = Pt(3)
            code_para.paragraph_format.space_after = Pt(3)
            run = code_para.add_run("\n".join(body_lines))
            _set_run_font(run, east_asia=east_asia, ascii_font="Consolas", size=9.5)
            continue
        raw = block.strip()
        if not raw:
            continue
        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw)
        if img_match:
            caption = img_match.group(1).strip()
            raw_path = img_match.group(2).strip()
            img_path = _resolve_docx_image({"path": raw_path}, base_dirs=base_dirs)
            if img_path is not None and img_path.is_file():
                try:
                    doc.add_picture(str(img_path), width=Cm(15.5 if english else 16))
                    picture = doc.paragraphs[-1]
                    picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    picture.paragraph_format.first_line_indent = Pt(0)
                    picture.paragraph_format.keep_with_next = True
                    if caption:
                        cap = doc.add_paragraph(caption, style="Caption")
                        for run in cap.runs:
                            _set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=10.5 if english else 11)
                    embedded_paths.add(img_path.resolve())
                    embedded_count += 1
                except Exception:
                    pass
            continue
        if raw.startswith("#### "):
            heading = raw[5:].split("\n", 1)[0].strip().strip("*")
            doc.add_heading(heading, level=3)
            rest = raw.split("\n", 1)[1] if "\n" in raw else ""
            if rest.strip():
                embedded_count += _add_body(doc, rest.strip(), figures=None, base_dir=base_dir, english=english, run_dir=run_dir)
            continue
        if raw.startswith("### "):
            heading = raw[4:].split("\n", 1)[0].strip().strip("*")
            doc.add_heading(heading, level=2)
            rest = raw.split("\n", 1)[1] if "\n" in raw else ""
            if rest.strip():
                embedded_count += _add_body(doc, rest.strip(), figures=None, base_dir=base_dir, english=english, run_dir=run_dir)
            continue
        if _is_table_block(raw):
            _add_table(doc, raw, east_asia=east_asia, ascii_font=ascii_font)
            continue
        nonempty_lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if nonempty_lines and all(line.startswith(">") for line in nonempty_lines):
            raw = "\n".join(re.sub(r"^>\s*", "", line) for line in nonempty_lines)
        para = doc.add_paragraph()
        _populate_formatted_runs(para, raw, east_asia=east_asia, ascii_font=ascii_font)
    if figures:
        for index, item in enumerate(figures, start=1):
            path = _resolve_docx_image(item, base_dirs=base_dirs)
            ident = str(item.get("id") or "")
            if ident in used_figs or path is None or path.resolve() in embedded_paths:
                continue
            try:
                doc.add_picture(str(path), width=Cm(15.5 if english else 16))
                picture = doc.paragraphs[-1]
                picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
                picture.paragraph_format.first_line_indent = Pt(0)
                picture.paragraph_format.keep_with_next = True
                default_cap = f"Figure {index}. {ident}" if english and ident else (f"Figure {index}" if english else ident)
                cap = doc.add_paragraph(item.get("caption") or item.get("binding") or default_cap, style="Caption")
                for run in cap.runs:
                    _set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=10.5 if english else 11)
                used_figs.add(ident)
                embedded_paths.add(path.resolve())
                embedded_count += 1
            except Exception:
                continue
    return embedded_count


def _split_top_level_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    fence_char = ""
    fence_len = 0
    for line in (text or "").replace("\r\n", "\n").splitlines():
        if not fence_char:
            m_open = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if m_open:
                fence_char = m_open.group(1)[0]
                fence_len = len(m_open.group(1))
        else:
            if re.match(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$", line):
                fence_char = ""
                fence_len = 0
        match = None if fence_char else re.match(r"^##\s+(.+)$", line)
        if match:
            sections.append((match.group(1).strip(), []))
        elif sections:
            sections[-1][1].append(line)
        else:
            preamble.append(line)
    return "\n".join(preamble), [(h, "\n".join(lines)) for h, lines in sections]


def _add_english_summary_sheet(
    doc,
    *,
    contest_year: str,
    contest_name: str,
    problem_code: str,
    control_number: str,
    title: str,
    abstract_text: str,
    keywords: str,
    base_dir: Path | None = None,
    run_dir: Path | None = None,
) -> int:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    tbl = doc.add_table(rows=2, cols=3)
    tbl.style = "Normal Table"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement("w:" + side)
        border.set(qn("w:val"), "single" if side in ("top", "bottom") else "nil")
        border.set(qn("w:sz"), "12")
        border.set(qn("w:color"), "000000")
        borders.append(border)
    tbl._tbl.tblPr.append(borders)
    meta_rows = [
        ("Problem Chosen", f"{contest_year} {contest_name}", "Team Control Number"),
        (problem_code, "Summary Sheet", control_number),
    ]
    aligns = (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT)
    for r_idx, row_vals in enumerate(meta_rows):
        for c_idx, val in enumerate(row_vals):
            p = tbl.cell(r_idx, c_idx).paragraphs[0]
            p.alignment = aligns[c_idx]
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(str(val))
            _set_run_font(
                run,
                east_asia="Times New Roman",
                ascii_font="Times New Roman",
                size=13 if r_idx == 1 and c_idx in (0, 2) else 11,
                bold=True,
            )

    heading = doc.add_heading(title, level=0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in heading.runs:
        _set_run_font(run, east_asia="Times New Roman", ascii_font="Times New Roman", size=16, bold=True)

    sum_head = doc.add_heading("Summary", level=1)
    sum_head.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in sum_head.runs:
        _set_run_font(run, east_asia="Times New Roman", ascii_font="Times New Roman", size=13, bold=True)

    embedded = _add_body(doc, abstract_text, base_dir=base_dir, english=True, run_dir=run_dir)

    kw_para = doc.add_paragraph()
    kw_para.paragraph_format.first_line_indent = Pt(0)
    kw_para.paragraph_format.space_before = Pt(8)
    r_lbl = kw_para.add_run("Keywords: ")
    _set_run_font(r_lbl, east_asia="Times New Roman", ascii_font="Times New Roman", size=12, bold=True)
    r_val = kw_para.add_run(keywords)
    _set_run_font(r_val, east_asia="Times New Roman", ascii_font="Times New Roman", size=12, bold=False)

    doc.add_page_break()
    return embedded


def write_docx(
    run_dir: Path,
    sections: dict[str, str],
    markdown_path: Path,
    figures: list[dict[str, Any]] | None = None,
    title: str | None = None,
    template: Path | None = None,
    output_path: Path | None = None,
    *,
    competition_pack: dict[str, Any] | None = None,
    contest: str | None = None,
    language: str | None = None,
    team_number: str | None = None,
    problem_code: str | None = None,
    contest_year: str | None = None,
) -> dict[str, Any]:
    dest = Path(output_path) if output_path is not None else Path(run_dir) / "paper" / "final.docx"
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError:
        return {"status": "UNAVAILABLE", "reason": "python-docx missing", "path": None}

    pack = competition_pack or {}
    english = is_english_mode(pack, contest=contest, language=language or sections.get("_language"))
    doc = Document(template) if template is not None else Document()
    if template is None:
        from docx.shared import Cm, Inches, Pt
        from docx.oxml.ns import qn

        if english:
            for section in doc.sections:
                section.page_width, section.page_height = Cm(21), Cm(29.7)
                section.top_margin = section.bottom_margin = Inches(1.0)
                section.left_margin = section.right_margin = Inches(1.0)
                section.header_distance = Inches(0.5)
                section.footer_distance = Inches(0.5)
            normal = doc.styles["Normal"]
            _set_run_font(normal, east_asia="Times New Roman", ascii_font="Times New Roman", size=12)
            normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            normal.paragraph_format.line_spacing = 1.15
            normal.paragraph_format.first_line_indent = Pt(0)
            normal.paragraph_format.space_before = Pt(0)
            normal.paragraph_format.space_after = Pt(6)
            for name, size, bold, before, after, align in (
                ("Title", 16, True, 10, 8, WD_ALIGN_PARAGRAPH.CENTER),
                ("Heading 1", 14, True, 12, 6, WD_ALIGN_PARAGRAPH.LEFT),
                ("Heading 2", 12, True, 10, 4, WD_ALIGN_PARAGRAPH.LEFT),
                ("Heading 3", 12, True, 8, 3, WD_ALIGN_PARAGRAPH.LEFT),
                ("Caption", 10.5, False, 4, 6, WD_ALIGN_PARAGRAPH.CENTER),
            ):
                style = doc.styles[name]
                _set_run_font(style, east_asia="Times New Roman", ascii_font="Times New Roman", size=size, bold=bold)
                for border in list(style.element.get_or_add_pPr().findall(qn("w:pBdr"))):
                    style.element.pPr.remove(border)
                fmt = style.paragraph_format
                fmt.first_line_indent = Pt(0)
                fmt.line_spacing = 1.15
                fmt.space_before, fmt.space_after = Pt(before), Pt(after)
                fmt.alignment = align
                fmt.keep_with_next = name != "Caption"
                fmt.keep_together = True
        else:
            for section in doc.sections:
                section.page_width, section.page_height = Cm(21), Cm(29.7)
                section.top_margin = section.bottom_margin = Cm(2.5)
                section.left_margin = section.right_margin = Cm(2.5)
                section.footer_distance = Cm(1.25)
            normal = doc.styles["Normal"]
            _set_run_font(normal)
            normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            normal.paragraph_format.line_spacing = 1.25
            normal.paragraph_format.first_line_indent = Pt(24)
            normal.paragraph_format.space_before = Pt(0)
            normal.paragraph_format.space_after = Pt(0)
            for name, size, font, before, after in (
                ("Title", 16, "SimHei", 0, 12),
                ("Heading 1", 14, "SimHei", 12, 7),
                ("Heading 2", 12, "SimHei", 8, 4),
                ("Heading 3", 12, "SimHei", 8, 4),
                ("Caption", 11, "SimSun", 4, 6),
            ):
                style = doc.styles[name]
                _set_run_font(style, east_asia=font, size=size)
                for border in list(style.element.get_or_add_pPr().findall(qn("w:pBdr"))):
                    style.element.pPr.remove(border)
                fmt = style.paragraph_format
                fmt.first_line_indent = Pt(0)
                fmt.line_spacing = 1.15
                fmt.space_before, fmt.space_after = Pt(before), Pt(after)
                fmt.alignment = (WD_ALIGN_PARAGRAPH.CENTER if name in ("Title", "Heading 1", "Caption")
                                 else WD_ALIGN_PARAGRAPH.LEFT)
                fmt.keep_with_next = name != "Caption"
                fmt.keep_together = True
    else:
        for para in doc.paragraphs:
            for run in para.runs:
                if "{{TITLE}}" in run.text:
                    run.text = run.text.replace("{{TITLE}}", title or "")

    if english:
        raw_contest = str(contest or pack.get("contest") or "APMCM").strip()
        c_tokens = set(re.sub(r"[^a-z]+", " ", raw_contest.casefold()).split())
        if "apmcm" in c_tokens:
            contest_name = "APMCM"
        elif "mcm" in c_tokens and "icm" in c_tokens:
            contest_name = "MCM/ICM"
        elif "mcm" in c_tokens:
            contest_name = "MCM"
        elif "icm" in c_tokens:
            contest_name = "ICM"
        else:
            contest_name = raw_contest or "APMCM"
        control_number = str(
            team_number or pack.get("team_control_number") or pack.get("team_number") or "APMCM0000"
        ).strip()
        raw_code = str(problem_code or pack.get("problem_code") or "A").strip().upper()
        p_code = raw_code if re.fullmatch(r"[A-Z]", raw_code) else "A"
        year = str(contest_year or pack.get("year") or pack.get("contest_year") or "2026").strip()
        raw_kw = sections.get("keywords") or pack.get("keywords")
        if isinstance(raw_kw, (list, tuple)):
            default_kw = "; ".join(str(x).strip() for x in raw_kw if str(x).strip())
        elif isinstance(raw_kw, str) and raw_kw.strip():
            default_kw = raw_kw.strip().replace("；", "; ")
        else:
            default_kw = "mathematical modeling; quantitative analysis; sensitivity analysis"

        if "_section_contract" in sections:
            document = markdown_path.read_text(encoding="utf-8")
            preamble_text, parsed_sections = _split_top_level_sections(document)
            first_line = ""
            for is_code, seg in _split_fenced_segments(preamble_text):
                if is_code:
                    continue
                m_title = re.search(r"(?m)^#\s+(.+)$", seg)
                if m_title:
                    first_line = m_title.group(1).strip()
                    break
            resolved_title = title or first_line or Path(markdown_path).stem
            abstract_text = ""
            keywords = ""
            body_sections: list[tuple[str, str]] = []
            for sec_heading, sec_body in parsed_sections:
                clean_h = re.sub(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", "", sec_heading.strip()).strip() or sec_heading.strip()
                mapped_h = translate_heading_to_english(clean_h)
                if mapped_h.casefold() in {"summary", "abstract", "summary sheet"} and not abstract_text:
                    kept_lines: list[str] = []
                    for ln in sec_body.splitlines():
                        m_kw = re.match(
                            r"^\s*(?:\*{0,2}Keywords?\s*[：:]\s*\*{0,2}|\*{0,2}关键词\s*[：:]\s*\*{0,2})\s*(.+)$",
                            ln,
                            re.IGNORECASE,
                        )
                        if m_kw and not keywords:
                            keywords = m_kw.group(1).strip().strip("*").strip().replace("；", "; ")
                        elif not m_kw:
                            kept_lines.append(ln)
                    abstract_text = "\n".join(kept_lines).strip()
                else:
                    display_heading = mapped_h if mapped_h != clean_h else sec_heading
                    body_sections.append((display_heading, sec_body))
            if not keywords:
                keywords = default_kw
            total_embedded = _add_english_summary_sheet(
                doc,
                contest_year=year,
                contest_name=contest_name,
                problem_code=p_code,
                control_number=control_number,
                title=resolved_title,
                abstract_text=abstract_text or sections.get("abstract", ""),
                keywords=keywords,
                base_dir=Path(markdown_path).parent,
                run_dir=Path(run_dir),
            )
            for sec_heading, sec_body in body_sections:
                doc.add_heading(sec_heading, level=1)
                is_fig_sec = sec_heading.casefold().startswith("figure") or "figure" in sec_heading.casefold()
                total_embedded += _add_body(
                    doc,
                    sec_body,
                    figures=figures if is_fig_sec else None,
                    base_dir=Path(markdown_path).parent,
                    english=True,
                    run_dir=Path(run_dir),
                )
            _add_english_header(doc, control_number=control_number)
            dest.parent.mkdir(parents=True, exist_ok=True)
            doc.save(dest)
            return {
                "status": "SUCCESS",
                "path": dest.as_posix(),
                "sha256": sha256_file(dest),
                "headings": 1 + len(body_sections),
                "embedded_figures": bool(figures or total_embedded > 0),
                "docx_image_format": "png",
                "language": "en",
            }

        resolved_title = title or "Mathematical Modeling Paper"
        total_embedded = _add_english_summary_sheet(
            doc,
            contest_year=year,
            contest_name=contest_name,
            problem_code=p_code,
            control_number=control_number,
            title=resolved_title,
            abstract_text=sections.get("abstract", ""),
            keywords=default_kw,
            base_dir=Path(markdown_path).parent if markdown_path else None,
            run_dir=Path(run_dir),
        )
        mapping_en = [
            ("1. Introduction and Problem Restatement", "problem"),
            ("2. Problem Analysis", "analysis"),
            ("3. Assumptions and Justifications", "assumptions"),
            ("4. Notations", "symbols"),
            ("5. Data Processing", "data"),
            ("6. Model Formulation and Solution", "model"),
            ("7. Mathematical Derivation", "derivation"),
            ("8. Algorithm and Solution Procedure", "solve"),
            ("9. Experimental Design", "experiment_design"),
            ("10. Results", "results"),
            ("11. Figures and Discussion", "figure_notes"),
            ("12. Sensitivity Analysis and Validation", "sensitivity"),
            ("13. Robustness Analysis", "robustness"),
            ("14. Strengths", "advantages"),
            ("15. Weaknesses and Limitations", "limitations"),
            ("16. Extensions and Improvements", "improvements"),
            ("17. Conclusions", "conclusion"),
            ("References", "references"),
            ("Appendix: Original Author Insight (Frozen Verbatim)", "original_insight"),
        ]
        for heading_text, key in mapping_en:
            doc.add_heading(heading_text, level=1)
            total_embedded += _add_body(
                doc,
                sections.get(key, ""),
                figures=figures if key == "figure_notes" else None,
                base_dir=Path(markdown_path).parent if markdown_path else None,
                english=True,
                run_dir=Path(run_dir),
            )
        _add_english_header(doc, control_number=control_number)
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc.save(dest)
        return {
            "status": "SUCCESS",
            "path": dest.as_posix(),
            "sha256": sha256_file(dest),
            "headings": 1 + len(mapping_en),
            "embedded_figures": bool(figures or total_embedded > 0),
            "docx_image_format": "png",
            "language": "en",
        }

    if "_section_contract" in sections:
        # Project the already assembled candidate; do not reintroduce fixed
        # chapters, a user transcript, or contest-specific material at export.
        document = markdown_path.read_text(encoding="utf-8")
        preamble_text, parsed_sections = _split_top_level_sections(document)
        first_line = ""
        for is_code, seg in _split_fenced_segments(preamble_text):
            if is_code:
                continue
            m_title = re.search(r"(?m)^#\s+(.+)$", seg)
            if m_title:
                first_line = m_title.group(1).strip()
                break
        if not first_line:
            for is_code, seg in _split_fenced_segments(preamble_text):
                if is_code:
                    continue
                nonempty = [ln.strip() for ln in seg.splitlines() if ln.strip()]
                if nonempty:
                    first_line = nonempty[0].lstrip("# ").strip()
                    break
        heading = doc.add_heading(title or first_line or Path(markdown_path).stem, level=0)
        heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        total_embedded = 0
        for sec_heading, sec_body in parsed_sections:
            doc.add_heading(sec_heading, level=1)
            total_embedded += _add_body(
                doc,
                sec_body,
                figures=figures if sec_heading == "图表解释" else None,
                base_dir=Path(markdown_path).parent,
                run_dir=Path(run_dir),
            )
        _add_page_number(doc)
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc.save(dest)
        return {"status": "SUCCESS", "path": dest.as_posix(), "sha256": sha256_file(dest),
                "headings": len(parsed_sections), "embedded_figures": bool(figures or total_embedded > 0), "docx_image_format": "png"}
    title_para = doc.add_heading(title or "2026年全国大学生数学建模竞赛 B题", level=0)
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in title_para.runs:
        _set_run_font(run, east_asia="SimHei", size=16)
    doc.add_heading("摘要", level=1)
    _add_body(doc, sections.get("abstract", ""), run_dir=Path(run_dir))
    mapping = [
        ("问题重述", "problem"),
        ("问题分析", "analysis"),
        ("模型假设", "assumptions"),
        ("符号说明", "symbols"),
        ("数据处理", "data"),
        ("模型建立", "model"),
        ("数学推导", "derivation"),
        ("求解流程", "solve"),
        ("实验设计", "experiment_design"),
        ("结果", "results"),
        ("图表解释", "figure_notes"),
        ("灵敏度分析", "sensitivity"),
        ("稳健性分析", "robustness"),
        ("模型优点", "advantages"),
        ("模型局限", "limitations"),
        ("改进方向", "improvements"),
        ("结论", "conclusion"),
        ("参考文献", "references"),
        ("用户原始思想（原文冻结）", "original_insight"),
    ]
    for heading, key in mapping:
        doc.add_heading(heading, level=1)
        _add_body(doc, sections.get(key, ""), figures=figures if key == "figure_notes" else None, run_dir=Path(run_dir))
    _add_page_number(doc)
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc.save(dest)
    return {
        "status": "SUCCESS",
        "path": dest.as_posix(),
        "sha256": sha256_file(dest),
        "headings": 1 + len(mapping),
        "embedded_figures": bool(figures),
        "docx_image_format": "png",
    }


def write_pdf_xelatex(tex_path: Path) -> dict[str, Any]:
    xelatex = shutil.which("xelatex")
    latexmk = shutil.which("latexmk")
    if not xelatex and not latexmk:
        return {"status": "UNAVAILABLE", "reason": "xelatex/latexmk missing", "path": None}
    cwd = tex_path.parent
    try:
        if latexmk:
            cmd = [latexmk, "-xelatex", "-interaction=nonstopmode", tex_path.name]
        else:
            cmd = [xelatex, "-interaction=nonstopmode", tex_path.name]
        completed = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=120)
        pdf = cwd / (tex_path.stem + ".pdf")
        if completed.returncode == 0 and pdf.is_file():
            return {"status": "SUCCESS", "path": pdf.as_posix(), "sha256": sha256_file(pdf), "tool": cmd[0]}
        return {
            "status": "ERROR",
            "reason": f"returncode={completed.returncode}",
            "stderr_tail": (completed.stderr or "")[-500:],
            "path": pdf.as_posix() if pdf.is_file() else None,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "ERROR", "reason": type(exc).__name__ + ":" + str(exc), "path": None}


def write_pdf_matplotlib(run_dir: Path, sections: dict[str, str], *, title: str | None = None) -> dict[str, Any]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
        from matplotlib.mathtext import MathTextParser
    except ImportError:
        return {"status": "UNAVAILABLE", "reason": "matplotlib missing", "path": None}
    english = is_english_mode(language=sections.get("_language"))
    if english:
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Times New Roman"]
    else:
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    dest = Path(run_dir) / "paper" / "final.pdf"
    if english:
        pages = [
            ("Summary", sections.get("abstract", "")),
            ("Introduction and Problem Restatement", sections.get("problem", "")),
            ("Model Formulation and Solution", sections.get("model", "")),
            ("Results", sections.get("results", "")),
            ("Conclusions", sections.get("conclusion", "")),
            ("Appendix: Original Author Insight", sections.get("original_insight", "")),
        ]
    else:
        pages = [
            ("摘要", sections.get("abstract", "")),
            ("问题重述", sections.get("problem", "")),
            ("模型建立", sections.get("model", "")),
            ("结果", sections.get("results", "")),
            ("结论", sections.get("conclusion", "")),
            ("用户原始思想", sections.get("original_insight", "")),
        ]
    generic = "_section_contract" in sections
    if generic:
        document = (Path(run_dir) / "paper" / "candidate.md").read_text(encoding="utf-8")
        blocks = re.split(r"(?m)^## (.+)\n", document)
        pages = [(blocks[i], blocks[i+1]) for i in range(1, len(blocks), 2)]
    parser = MathTextParser("path")
    preview_pages = []
    for heading, body in pages:
        # Markdown display delimiters are not Mathtext syntax. Newlines inside
        # a single expression are whitespace; keep the whole expression intact.
        body = re.sub(r"(?<!\\)\$\$(.*?)(?<!\\)\$\$",
                      lambda match: "$" + " ".join(match.group(1).split()) + "$", body, flags=re.S)
        lines = [""] if not body and not generic else []
        for line in body.splitlines():
            delimiters = re.findall(r"(?<!\\)\$", line)
            if delimiters:
                if len(delimiters) % 2:
                    raise ValueError("PREVIEW_MATH_DELIMITER_ERROR:" + repr(line))
                try:
                    parser.parse(line)
                except ValueError as exc:
                    raise ValueError("PREVIEW_MATH_PARSE_ERROR:" + repr(line) + ":" + str(exc)) from exc
                lines.append(line)
            else:
                lines.extend(textwrap.wrap(line, width=76 if english else 42) or [""])
        preview_pages.extend((heading, "\n".join(lines[j:j+42])) for j in range(0, len(lines), 42))
    # Validate every expression before opening a PDF, including on later pages.
    with PdfPages(dest) as pdf:
        for heading, body in preview_pages:
            fig = plt.figure(figsize=(8.27, 11.69))
            fallback_title = (
                "Mathematical Modeling Candidate Draft"
                if english
                else ("数学建模候选稿" if generic else "2026 CUMCM B")
            )
            fig.text(0.5, 0.96, title or fallback_title, ha="center", fontsize=12)
            fig.text(0.12, 0.90, heading, fontsize=14, fontweight="bold")
            fig.text(0.12, 0.86, body, va="top", fontsize=9, wrap=False)
            try:
                pdf.savefig(fig)
            finally:
                plt.close(fig)
    return {"status": "SUCCESS", "path": dest.as_posix(), "sha256": sha256_file(dest), "tool": "matplotlib"}


def stage_final_package(
    run_dir: Path,
    *,
    sections: dict[str, str],
    markdown_path: Path,
    docx: dict[str, Any],
    pdf: dict[str, Any],
) -> dict[str, Any]:
    run_dir = Path(run_dir)
    final = run_dir / "final"
    mapping = {
        "paper": final / "paper",
        "figures": final / "figures",
        "tables": final / "tables",
        "code": final / "code",
        "data": final / "data",
        "results": final / "results",
        "experiments": final / "experiments",
        "robustness": final / "robustness",
        "evidence": final / "evidence",
        "references": final / "references",
        "supporting-materials": final / "supporting-materials",
    }
    for path in mapping.values():
        path.mkdir(parents=True, exist_ok=True)

    if markdown_path.is_file():
        copy_snapshot(markdown_path, mapping["paper"] / "candidate.md")
    if docx.get("path") and Path(docx["path"]).is_file():
        copy_snapshot(Path(docx["path"]), mapping["paper"] / "final.docx")
    if pdf.get("path") and Path(pdf["path"]).is_file():
        copy_snapshot(Path(pdf["path"]), mapping["paper"] / "final.pdf")

    for folder in ("", "png", "svg", "pdf", "figure-specs"):
        src_dir = run_dir / "figures" / folder if folder else run_dir / "figures"
        dest_dir = mapping["figures"] / folder if folder else mapping["figures"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        if src_dir.is_dir():
            for src in src_dir.glob("*"):
                if src.is_file():
                    copy_snapshot(src, dest_dir / src.name)
    for name in (
        "ABSTRACT_FACT_SHEET.json",
        "ABSTRACT_CONSISTENCY.json",
        "FIGURE_CONSISTENCY.json",
    ):
        src = run_dir / name
        if src.is_file():
            copy_snapshot(src, final / name)
    for name in (
        "abstract-fact-sheet.json",
        "abstract-draft.md",
        "abstract-final.md",
        "abstract-consistency.json",
    ):
        src = run_dir / "paper" / name
        if src.is_file():
            copy_snapshot(src, mapping["paper"] / name)
    for src in (run_dir / "tables").glob("*"):
        if src.is_file():
            copy_snapshot(src, mapping["tables"] / src.name)
    for src in (run_dir / "claims").glob("*.json"):
        copy_snapshot(src, mapping["results"] / src.name)
    for src in (run_dir / "experiments").rglob("*"):
        if src.is_file():
            rel = src.relative_to(run_dir / "experiments")
            copy_snapshot(src, mapping["experiments"] / rel)
    rob = run_dir / "experiments" / "robustness.json"
    if rob.is_file():
        copy_snapshot(rob, mapping["robustness"] / "robustness.json")
    for src in (run_dir / "tables").glob("sensitivity*"):
        copy_snapshot(src, mapping["robustness"] / src.name)
    for src in (run_dir / "literature").glob("*"):
        if src.is_file():
            copy_snapshot(src, mapping["references"] / src.name)
    for src in (run_dir / "literature" / "records").glob("*"):
        if src.is_file():
            copy_snapshot(src, mapping["evidence"] / src.name)
    numbers = run_dir / "experiments" / "certified-numbers.json"
    if numbers.is_file():
        copy_snapshot(numbers, mapping["results"] / numbers.name)
    for src in (run_dir / "inputs" / "certified").glob("*"):
        if src.is_file():
            copy_snapshot(src, mapping["data"] / src.name)
            copy_snapshot(src, mapping["evidence"] / src.name)
    freeze = run_dir / "inputs" / "certified" / "freeze.json"
    if freeze.is_file():
        copy_snapshot(freeze, mapping["code"] / "freeze.json")
        write_text(
            mapping["code"] / "CODE_PROVENANCE.md",
            "# Frozen code provenance\n\n"
            "This package does not copy the Q3 policy tree. "
            "Identity is the freeze.json hashes (read-only, verified at snapshot time).\n",
        )
    for src in (run_dir / "evidence").glob("*"):
        if src.is_file():
            copy_snapshot(src, mapping["evidence"] / src.name)
    insight = run_dir / "insight" / "original.txt"
    if insight.is_file():
        copy_snapshot(insight, mapping["supporting-materials"] / "RAW_USER_INSIGHT.txt")
    refs = run_dir / "inputs" / "certified" / "REFERENCES_VERIFIED.md"
    if refs.is_file():
        copy_snapshot(refs, mapping["references"] / "REFERENCES_VERIFIED.md")

    ai_use = (
        "# AI使用详情\n\n"
        "- 系统：QIMEN One-Click Paper Agent（Phase 6.1 closeout）\n"
        "- 用户负责核心建模思想；系统负责形式化、证据、写作、审稿、排版。\n"
        "- Nature 输出若存在，只经 Handoff/Evidence 进入，不直接写入正式主张。\n"
        "- 未把 Stage6 终稿整篇复制为输出。\n"
        "- 实验令牌不得把稿件自动升格为 SUBMISSION_READY。\n"
        f"- 生成时间：{utc_now()}\n"
    )
    write_text(final / "AI使用详情.md", ai_use)

    manifest = {
        "schema_version": 1,
        "created_at": utc_now(),
        "docx": docx,
        "pdf": pdf,
        "insight_sha256": sha256_file(insight) if insight.is_file() else None,
        "copied_existing_paper": False,
    }
    write_json(final / "MANIFEST.json", manifest)
    return {"final_dir": final.as_posix(), "manifest": manifest, "docx": docx, "pdf": pdf}
