"""Clean python-docx exporter supporting custom .docx templates, three-line tables, and English Policy Memo."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..core.io import sha256_file
from ._common import (
    _EN_SUMMARY_HEADS, extract_memo_metadata, extract_title_abstract_keywords,
    is_english_memo_heading, is_english_mode, is_md_table, split_markdown_blocks,
    split_md_table_row, split_top_level_sections, strip_heading_number, translate_heading_to_english,
)

def _style_run(run: Any, *, font: str, size: float = 11.0, bold: bool = False, italic: bool = False, mono: bool = False) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    run.font.name, run.font.size, run.font.bold, run.font.italic, run.font.color.rgb = ("Consolas" if mono else font), Pt(size), bold, italic, RGBColor(0, 0, 0)
    rf = run._element.get_or_add_rPr().get_or_add_rFonts()
    for attr, val in (("w:ascii", "Consolas" if mono else "Times New Roman"), ("w:hAnsi", "Consolas" if mono else "Times New Roman"), ("w:eastAsia", "Consolas" if mono else font)):
        rf.set(qn(attr), val)

def _add_inline_runs(para: Any, text: str, *, font: str, size: float = 11.5) -> None:
    for part in re.split(r"(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`|\$[^$\n]+\$)", text):
        if not part: continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4: _style_run(para.add_run(part[2:-2]), font=font, size=size, bold=True)
        elif part.startswith("*") and part.endswith("*") and len(part) >= 2: _style_run(para.add_run(part[1:-1]), font=font, size=size, italic=True)
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2: _style_run(para.add_run(part[1:-1]), font=font, size=size - 1.0, mono=True)
        elif part.startswith("$") and part.endswith("$") and len(part) >= 2: _style_run(para.add_run(part[1:-1]), font=font, size=size, italic=True)
        else: _style_run(para.add_run(part), font=font, size=size)

def _set_border(parent: Any, side: str, val: str, sz: str, color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    b = OxmlElement("w:" + side)
    b.set(qn("w:val"), val); b.set(qn("w:sz"), sz); b.set(qn("w:color"), color)
    parent.append(b)

def _add_three_line_table(doc: Any, block: str, *, font: str) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    rows = [split_md_table_row(ln) for ln in block.strip().splitlines() if ln.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", ln)]
    if not rows: return
    cols = max(len(r) for r in rows)
    tbl = doc.add_table(rows=len(rows), cols=cols); tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for side, val, sz in (("top", "single", "12"), ("bottom", "single", "12"), ("left", "none", "0"), ("right", "none", "0"), ("insideH", "none", "0"), ("insideV", "none", "0")):
        _set_border(borders, side, val, sz, "000000")
    tbl._tbl.tblPr.append(borders)
    for ri, row in enumerate(rows):
        for ci, txt in enumerate(row + [""] * (cols - len(row))):
            cell = tbl.cell(ri, ci)
            if ri == 0:
                tc_b = OxmlElement("w:tcBorders"); _set_border(tc_b, "bottom", "single", "6", "000000")
                cell._tc.get_or_add_tcPr().append(tc_b)
            _style_run(cell.paragraphs[0].add_run(txt.replace("**", "")), font=font, size=10.5, bold=(ri == 0))

def _add_memo_box(doc: Any, meta: dict[str, str], *, control_number: str) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    tbl = doc.add_table(rows=2, cols=1); tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders, margins = OxmlElement("w:tblBorders"), OxmlElement("w:tblCellMar")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        _set_border(borders, side, "nil" if side == "insideV" else "single", "6" if side == "insideH" else "10", "2C3E50")
    for side, dxa in (("top", "80"), ("bottom", "80"), ("left", "140"), ("right", "140")):
        m = OxmlElement("w:" + side); m.set(qn("w:w"), dxa); m.set(qn("w:type"), "dxa"); margins.append(m)
    tbl._tbl.tblPr.extend((borders, margins))
    p_hdr = tbl.cell(0, 0).paragraphs[0]; p_hdr.paragraph_format.first_line_indent = Pt(0)
    _style_run(p_hdr.add_run("MEMORANDUM"), font="Times New Roman", size=12.0, bold=True)
    mc = tbl.cell(1, 0)
    for idx, (lbl, val) in enumerate((("TO: ", meta["to"]), ("FROM: ", f"Team #{control_number}"), ("DATE: ", meta["date"]), ("SUBJECT: ", meta["subject"]))):
        p = mc.paragraphs[0] if idx == 0 else mc.add_paragraph(); p.paragraph_format.first_line_indent = Pt(0)
        _style_run(p.add_run(lbl), font="Times New Roman", size=11.0, bold=True)
        _style_run(p.add_run(val), font="Times New Roman", size=11.0)

def _render_blocks_to_docx(doc: Any, md_text: str, *, base_dir: Path, font: str, english: bool) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt
    styles = {s.name for s in doc.styles}
    for blk in split_markdown_blocks(md_text):
        if re.match(r"^ {0,3}(`{3,}|~{3,})", blk):
            p = doc.add_paragraph(); p.paragraph_format.first_line_indent = Pt(0)
            _style_run(p.add_run("\n".join(blk.splitlines()[1:-1] if len(blk.splitlines()) >= 2 else [])), font=font, size=9.5, mono=True); continue
        raw = blk.strip()
        if not raw: continue
        if m_img := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw):
            pr = Path(m_img.group(2).strip()); cand = pr if pr.is_absolute() else (base_dir / pr)
            if img_p := next((c for c in (cand, cand.with_suffix(".png")) if c.is_file() and c.suffix.lower() in {".png", ".jpg", ".jpeg"}), None):
                p_pic = doc.add_paragraph(); p_pic.alignment = WD_ALIGN_PARAGRAPH.CENTER; p_pic.add_run().add_picture(str(img_p), width=Inches(5.6))
                if cap := m_img.group(1).strip():
                    p_cap = doc.add_paragraph(); p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER; _style_run(p_cap.add_run(cap), font=font, size=10.5)
            continue
        if raw.startswith("$$") and raw.endswith("$$"):
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; _style_run(p.add_run(raw[2:-2].strip()), font=font, size=11.5, italic=True); continue
        if is_md_table(raw): _add_three_line_table(doc, raw, font=font); continue
        if raw.startswith(("### ", "#### ")):
            lvl = 2 if raw.startswith("### ") else 3
            h_txt, _, rest = raw[4 if lvl == 2 else 5 :].partition("\n")
            _style_run(doc.add_heading(level=lvl).add_run(h_txt.strip()), font=font, size=13.0 if lvl == 2 else 12.0, bold=True)
            if rest.strip(): _render_blocks_to_docx(doc, rest.strip(), base_dir=base_dir, font=font, english=english)
            continue
        ne = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if ne and all(ln.startswith(("- ", "* ")) for ln in ne):
            for ln in ne: _add_inline_runs(doc.add_paragraph(style="List Bullet") if "List Bullet" in styles else doc.add_paragraph(), ln[2:].strip(), font=font)
        elif ne and all(re.match(r"^\d+[.)、]\s+", ln) for ln in ne):
            for ln in ne: _add_inline_runs(doc.add_paragraph(style="List Number") if "List Number" in styles else doc.add_paragraph(), re.sub(r"^\d+[.)、]\s+", "", ln), font=font)
        else:
            p = doc.add_paragraph(); p.paragraph_format.first_line_indent = Pt(0 if english else 24); _add_inline_runs(p, raw, font=font)

def export_markdown_to_docx(md_path: Path | str, output_dir: Path | str | None = None, *, output_path: Path | str | None = None, contest: str = "cumcm", team_number: str = "T0000", problem_code: str = "A", language: str | None = None, contest_year: str = "2026", title: str | None = None, docx_template: Path | str | None = None) -> dict[str, Any]:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm, Pt
    md_p = Path(md_path)
    out_docx = Path(output_path) if output_path else ((Path(output_dir) if output_dir else md_p.parent) / f"{md_p.stem}.docx")
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    english = is_english_mode(contest=contest, language=language)
    eff_team, font = ("APMCM0000" if (english and team_number in {"T0000", "MC0000"}) else team_number), ("Times New Roman" if english else "SimSun")
    tpl_p = Path(docx_template) if docx_template else None
    if tpl_p is not None and not tpl_p.is_file(): raise FileNotFoundError(f"DOCX template not found: {tpl_p}")
    doc = Document(str(tpl_p)) if tpl_p is not None else Document()
    if tpl_p is None:
        sec = doc.sections[0]; sec.page_width, sec.page_height = Mm(210), Mm(297)
        sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Mm(25)
    doc.core_properties.author = doc.core_properties.title = ""
    pre_md, secs = split_top_level_sections(md_p.read_text(encoding="utf-8"))
    resolved_title, abs_md, kws = extract_title_abstract_keywords(pre_md, secs, fallback_title=md_p.stem, english=english)
    resolved_title = (title or "").strip() or resolved_title
    p_title = doc.add_paragraph(); p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER; _style_run(p_title.add_run(resolved_title), font=font, size=16.0, bold=True)
    if abs_md:
        h_abs = doc.add_heading(level=1); h_abs.alignment = WD_ALIGN_PARAGRAPH.CENTER; _style_run(h_abs.add_run("Summary" if english else "摘  要"), font=font, size=14.0, bold=True)
        _render_blocks_to_docx(doc, abs_md, base_dir=md_p.parent, font=font, english=english)
        p_kw = doc.add_paragraph(); p_kw.paragraph_format.first_line_indent = Pt(0)
        _style_run(p_kw.add_run("Keywords: " if english else "关键词："), font=font, size=11.5, bold=True)
        _style_run(p_kw.add_run(("; " if english else "；").join(kws)), font=font, size=11.5)
    for raw_h, content in secs:
        ch = translate_heading_to_english(strip_heading_number(raw_h)) if english else strip_heading_number(raw_h)
        if (ch.casefold() in _EN_SUMMARY_HEADS) if english else (ch == "摘要"): continue
        _style_run(doc.add_heading(level=1).add_run(ch), font=font, size=14.0, bold=True)
        if english and is_english_memo_heading(ch):
            meta, body_md = extract_memo_metadata(content, heading=ch, default_date=str(contest_year))
            _add_memo_box(doc, meta, control_number=eff_team)
            _render_blocks_to_docx(doc, body_md, base_dir=md_p.parent, font=font, english=english)
        else: _render_blocks_to_docx(doc, content, base_dir=md_p.parent, font=font, english=english)
    doc.save(str(out_docx))
    return {"status": "SUCCESS", "docx": str(out_docx), "path": str(out_docx), "sha256": sha256_file(out_docx), "template_used": str(tpl_p) if tpl_p else "default", "english": english, "problem_code": problem_code}
