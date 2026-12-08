"""LaTeX runtime compilation, cross-reference linking, and Markdown/DOCX/PDF bundle export."""

from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from ..runtime.resources import bundle_resource
from .io import sha256_file, write_json, write_text
from .longform_generic import is_english_mode, translate_heading_to_english
from ._typeset_latex import (
    CIRCLED_NUMBERS, UNICODE_MATH, _LATEX_PLAIN_ESCAPE_MAP, _LATEX_PLAIN_ESCAPE_RE,
    _ENGLISH_SUMMARY_HEADS, _ENGLISH_REF_HEADS, _ENGLISH_UNNUMBERED_PREFIXES,
    _escape_plain_chunk, _escape_text, _is_md_table, _split_fenced_segments,
    _split_markdown_blocks, _md_table_to_latex, _itemize, _enumerate_list,
    _strip_heading_number, _split_top_level_sections, _resolve_md_image,
    _MEMO_META_LINE_RE, extract_memo_metadata, is_english_memo_heading,
    markdown_to_latex, wrap_latex_apmcm_memo, _graphic_for_tex, _figure_block, _bib_block,
)


FATAL_WARNING_PATTERNS = (
    r"Missing character:",
    r"Font shape `[^']+' undefined",
    r"! (?:LaTeX|XeTeX|Package|Class) Error",
    r"Missing \$ inserted",
    r"Emergency stop",
    r"Fatal error",
    r"Overfull \\hbox \((?:[3-9]\d|[1-9]\d{2,})\.\d+pt",
    r"LaTeX Warning: There were undefined (?:references|citations)",
    r"LaTeX Warning: (?:Reference|Citation) `[^']+' on page \d+ undefined",
)

NONFATAL_PATTERNS = (
    r"Underfull \\hbox",
    r"Overfull \\hbox",
    r"Package hyperref Warning",
    r"LaTeX Warning: Label\(s\) may have changed",
    r"Class scrartcl Warning",
    r"Package rerunfilecheck",
    r"LaTeX Warning: You have requested release",
)


def load_latex_runtime():
    path = bundle_resource(".agents", "skills", "qimen-typesetter", "scripts", "latex", "latex_runtime.py")
    spec = importlib.util.spec_from_file_location("qimen_typesetter_latex_runtime", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("TYPESETTER_RUNTIME_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _prepare_preamble(template: str, *, english: bool = False) -> str:
    preamble = template.split("\\begin{document}", 1)[0]
    if english:
        extra = r"""
\widowpenalty=10000
\clubpenalty=10000
\displaywidowpenalty=10000
\emergencystretch=3em
\tolerance=2500
\graphicspath{{./}{../figures/}{./figures/}}
"""
        return preamble + extra
    preamble = preamble.replace(
        "\\setCJKmainfont{SimSun}",
        "\\setCJKmainfont{SimSun}[AutoFakeBold=2.5]",
    )
    preamble = preamble.replace(
        "\\setCJKsansfont{SimHei}",
        "\\setCJKsansfont{SimHei}[AutoFakeBold=2.5]",
    )
    preamble = preamble.replace("\\heiti\\bfseries", "\\heiti")
    preamble = preamble.replace("\\usepackage{unicode-math}\n\\setmathfont{Cambria Math}", "% unicode-math optional")
    extra = r"""
\xeCJKsetup{AutoFakeBold=true}
\widowpenalty=10000
\clubpenalty=10000
\displaywidowpenalty=10000
\emergencystretch=3em
\tolerance=2500
\graphicspath{{./}{../figures/}{./figures/}}
"""
    return preamble + extra


def _english_contest_name(contest: str) -> str:
    tokens = set(re.sub(r"[^a-z]+", " ", (contest or "").casefold()).split())
    if "apmcm" in tokens:
        return "APMCM"
    if "mcm" in tokens and "icm" in tokens:
        return "MCM/ICM"
    if "mcm" in tokens:
        return "MCM"
    if "icm" in tokens:
        return "ICM"
    return contest.strip() or "APMCM"


def _derive_english_keywords(sections: dict[str, Any], pack: dict[str, Any]) -> str:
    raw_kw = sections.get("keywords") or pack.get("keywords")
    if isinstance(raw_kw, (list, tuple)):
        items = [str(x).strip() for x in raw_kw if str(x).strip() and not re.search(r"[\u4e00-\u9fff]", str(x))]
        if items:
            return "; ".join(items)
    elif isinstance(raw_kw, str) and raw_kw.strip() and not re.search(r"[\u4e00-\u9fff]", raw_kw):
        return raw_kw.strip().replace("；", "; ")
    type_labels = {
        "prediction": "predictive modeling",
        "optimization": "mathematical optimization",
        "evaluation": "multi-criteria evaluation",
        "ranking": "ranking evaluation",
        "statistics": "statistical inference",
        "physics": "mechanistic modeling",
        "classification": "classification modeling",
    }
    derived: list[str] = []
    ptype = str(pack.get("problem_type") or "").strip().lower()
    if ptype in type_labels:
        derived.append(type_labels[ptype])
    pf = pack.get("problem_facts")
    if isinstance(pf, dict):
        for obj in (pf.get("objects") or [])[:2]:
            s = str(obj).strip()
            if s and not re.search(r"[\u4e00-\u9fff]", s) and s not in derived:
                derived.append(s)
    for fallback_kw in ("mathematical modeling", "quantitative analysis", "sensitivity analysis"):
        if len(derived) >= 4:
            break
        if fallback_kw not in derived:
            derived.append(fallback_kw)
    return "; ".join(derived[:5])


def _render_apmcm_document(
    template: str,
    *,
    contest_year: str,
    contest_name: str,
    problem_code: str,
    control_number: str,
    title: str,
    keywords: str,
    abstract_latex: str,
    body_latex: str,
    post_body_latex: str = "",
    extra_graphic_dir: Path | None = None,
) -> str:
    preamble = _prepare_preamble(template, english=True)
    if extra_graphic_dir is not None:
        src_dir_posix = extra_graphic_dir.resolve().as_posix() + "/"
        preamble = preamble.replace(
            r"\graphicspath{{./}{../figures/}{./figures/}}",
            f"\\graphicspath{{{{./}}{{../figures/}}{{./figures/}}{{{src_dir_posix}}}}}",
        )
    code = str(problem_code or "A").strip().upper()
    values = {
        "contestyear": str(contest_year or "2026"),
        "contestname": str(contest_name or "APMCM"),
        "problemchosen": code if re.fullmatch(r"[A-Z]", code) else "A",
        "teamcontrolnumber": str(control_number or "APMCM0000"),
        "papertitle": str(title or "Mathematical Modeling Paper"),
        "paperkeywords": str(keywords or "mathematical modeling; quantitative analysis; sensitivity analysis"),
    }
    for macro, value in values.items():
        pattern = r"(\\(?:new|renew|provide)command\{\\" + macro + r"\}\{)[^\n]*\}"
        preamble = re.sub(
            pattern,
            lambda match, v=value: match.group(1) + _escape_text(v) + "}",
            preamble,
        )
    doc_part = template.split(r"\begin{document}", 1)[1]
    front = doc_part.split(r"\label{body:start}", 1)[0]
    front = re.sub(
        r"(?s)(\{\\sectiontitlefont Summary\\par\}\s*\\end\{center\}\s*\\vspace\{0\.2em\}\s*).*?(\s*\\vspace\{0\.8em\}\s*\\noindent\{\\keywordfont Keywords:\})",
        lambda match: match.group(1) + (abstract_latex or "Summary content pending.") + "\n" + match.group(2),
        front,
        count=1,
    )
    tail = ("\n\n" + post_body_latex) if post_body_latex.strip() else ""
    return (
        preamble
        + r"\begin{document}"
        + front
        + "\\label{body:start}\n"
        + body_latex
        + "\n\\label{body:end}"
        + tail
        + "\n\\end{document}\n"
    )


def _is_english_unnumbered_heading(heading: str) -> bool:
    low = heading.strip().casefold()
    return low.startswith(_ENGLISH_UNNUMBERED_PREFIXES)


def parse_typesetting_log(log_text: str) -> dict[str, Any]:
    fatal = []
    nonfatal = []
    for line in log_text.splitlines():
        if any(re.search(pat, line) for pat in FATAL_WARNING_PATTERNS):
            fatal.append(line.strip()[:240])
        elif any(re.search(pat, line) for pat in NONFATAL_PATTERNS):
            nonfatal.append(line.strip()[:240])
    pages = None
    match = re.search(r"Output written on .*?\((\d+) pages?", log_text)
    if match:
        pages = int(match.group(1))
    body_start = None
    body_end = None
    start_m = re.search(r"\\newlabel\{body:start\}\{\{\}\{([0-9]+)\}", log_text)
    end_m = re.search(r"\\newlabel\{body:end\}\{\{\}\{([0-9]+)\}", log_text)
    if start_m:
        body_start = int(start_m.group(1))
    if end_m:
        body_end = int(end_m.group(1))
    body_pages = None
    if body_start is not None and body_end is not None:
        body_pages = max(0, body_end - body_start + 1)
    return {
        "fatal_warnings": fatal,
        "nonfatal_warnings": nonfatal[:80],
        "fatal_count": len(fatal),
        "nonfatal_count": len(nonfatal),
        "total_page_count": pages,
        "body_page_count": body_pages,
        "body_start_page": body_start,
        "body_end_page": body_end,
    }


def pdf_page_count(pdf: Path) -> int | None:
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf)).pages)
    except Exception:
        try:
            import importlib

            reader = importlib.import_module("PyPDF2").PdfReader
            return len(reader(str(pdf)).pages)
        except Exception:
            return None


def _apply_docx_memo_blocks(
    docx_path: Path,
    parsed_sections: list[tuple[str, str]],
    *,
    control_number: str,
    contest_year: str,
) -> bool:
    memo_specs = [
        extract_memo_metadata(sec_content, heading=clean_h, default_date=contest_year)[0]
        for raw_h, sec_content in parsed_sections
        if is_english_memo_heading(clean_h := translate_heading_to_english(_strip_heading_number(raw_h)))
    ]
    if not memo_specs or not docx_path.is_file():
        return False
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt, RGBColor
        from docx.text.paragraph import Paragraph
    except ImportError:
        return False

    def _style_run(run, *, size: float = 11.0, bold: bool = False) -> None:
        run.font.name, run.font.size, run.font.bold = "Times New Roman", Pt(size), bold
        run.font.color.rgb = RGBColor(0, 0, 0)
        r_fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia"):
            r_fonts.set(qn(attr), "Times New Roman")

    doc = Document(docx_path)
    heading_paras = [
        p
        for p in doc.paragraphs
        if p.style is not None
        and p.style.name == "Heading 1"
        and is_english_memo_heading(translate_heading_to_english(_strip_heading_number(p.text)))
    ]
    if not heading_paras:
        return False
    for h_para, meta in zip(heading_paras, memo_specs):
        nxt, consumed_any = h_para._p.getnext(), False
        while nxt is not None and nxt.tag == qn("w:p"):
            cand = Paragraph(nxt, doc)
            if cand.style is not None and cand.style.name.startswith("Heading"):
                break
            lines, idx, saw_meta = cand.text.splitlines(), 0, False
            while idx < len(lines):
                st = lines[idx].strip()
                if not st:
                    idx += 1
                elif _MEMO_META_LINE_RE.match(st):
                    saw_meta = consumed_any = True
                    idx += 1
                elif (saw_meta or consumed_any) and re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", st):
                    saw_meta = True
                    idx += 1
                else:
                    break
            following = nxt.getnext()
            if not saw_meta:
                break
            rem = "\n".join(lines[idx:]).strip()
            if not rem:
                nxt.getparent().remove(nxt)
                nxt = following
                continue
            cand.text = ""
            _style_run(cand.add_run(rem.replace("**", "")), size=12.0, bold=False)
            break

        tbl = doc.add_table(rows=2, cols=1)
        tbl.style, tbl.alignment = "Normal Table", WD_TABLE_ALIGNMENT.CENTER
        borders, margins = OxmlElement("w:tblBorders"), OxmlElement("w:tblCellMar")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            bdr = OxmlElement("w:" + side)
            bdr.set(qn("w:val"), "nil" if side == "insideV" else "single")
            bdr.set(qn("w:sz"), "6" if side == "insideH" else "10")
            bdr.set(qn("w:color"), "2C3E50")
            borders.append(bdr)
        for side, dxa in (("top", "80"), ("bottom", "80"), ("left", "140"), ("right", "140")):
            mar = OxmlElement("w:" + side)
            mar.set(qn("w:w"), dxa)
            mar.set(qn("w:type"), "dxa")
            margins.append(mar)
        tbl._tbl.tblPr.extend((borders, margins))
        for r_idx, fill in ((0, "E9EEF4"), (1, "F8FAFC")):
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), fill)
            tbl.cell(r_idx, 0)._tc.get_or_add_tcPr().append(shd)
        p_hdr = tbl.cell(0, 0).paragraphs[0]
        p_hdr.paragraph_format.first_line_indent = Pt(0)
        p_hdr.paragraph_format.space_before = p_hdr.paragraph_format.space_after = Pt(2)
        _style_run(p_hdr.add_run("MEMORANDUM"), size=12.0, bold=True)
        meta_cell = tbl.cell(1, 0)
        for k_idx, (lbl, val) in enumerate(
            (("TO: ", meta["to"]), ("FROM: ", f"Team #{control_number}"), ("DATE: ", meta["date"]), ("SUBJECT: ", meta["subject"]))
        ):
            p_kv = meta_cell.paragraphs[0] if k_idx == 0 else meta_cell.add_paragraph()
            p_kv.paragraph_format.first_line_indent = Pt(0)
            p_kv.paragraph_format.space_before = p_kv.paragraph_format.space_after = Pt(1)
            p_kv.paragraph_format.line_spacing = 1.15
            _style_run(p_kv.add_run(lbl), size=11.0, bold=True)
            _style_run(p_kv.add_run(val), size=11.0, bold=False)
        h_para._p.addnext(tbl._tbl)
    doc.save(docx_path)
    return True


def compile_formal_pdf(run_dir: Path, tex_path: Path) -> dict[str, Any]:
    cand_md, cand_docx = Path(run_dir) / "paper" / "candidate.md", Path(run_dir) / "paper" / "final.docx"
    if cand_md.is_file() and cand_docx.is_file() and Path(tex_path).is_file():
        tex_src = Path(tex_path).read_text(encoding="utf-8", errors="ignore")
        if r"\teamcontrolnumber" in tex_src:
            m_ctrl = re.search(r"\\newcommand\{\\teamcontrolnumber\}\{([^}]*)\}", tex_src)
            m_yr = re.search(r"\\newcommand\{\\contestyear\}\{([^}]*)\}", tex_src)
            _, md_secs = _split_top_level_sections(cand_md.read_text(encoding="utf-8"))
            _apply_docx_memo_blocks(
                cand_docx,
                md_secs,
                control_number=(m_ctrl.group(1).strip() if m_ctrl else "APMCM0000") or "APMCM0000",
                contest_year=(m_yr.group(1).strip() if m_yr else "2026") or "2026",
            )
    module = load_latex_runtime()
    module.ensure_perl_on_path()
    toolchain = module.discover(Path(run_dir))
    report: dict[str, Any] = {"tool": "qimen-typesetter.latex_runtime"}
    if toolchain is None:
        report.update({"status": "UNAVAILABLE", "reason": "TOOLCHAIN_NOT_DISCOVERED", "path": None})
        write_json(Path(run_dir) / "paper" / "typesetter-report.json", report)
        return report
    compiled = module.compile_tex(toolchain, Path(tex_path), output_dir=Path(run_dir) / "paper")
    pdf = Path(compiled["pdf"]) if compiled.get("ok") and compiled.get("pdf") else None
    log_path = Path(compiled["log"]) if compiled.get("log") else Path(run_dir) / "paper" / "main.log"
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    parsed = parse_typesetting_log(log_text)
    aux_path = Path(tex_path).with_suffix(".aux")
    if aux_path.is_file():
        aux_text = aux_path.read_text(encoding="utf-8", errors="replace")
        start_m = re.search(r"\\newlabel\{body:start\}.*?\{([0-9]+)\}", aux_text)
        end_m = re.search(r"\\newlabel\{body:end\}.*?\{([0-9]+)\}", aux_text)
        if start_m and end_m:
            parsed["body_start_page"] = int(start_m.group(1))
            parsed["body_end_page"] = int(end_m.group(1))
            parsed["body_page_count"] = max(0, int(end_m.group(1)) - int(start_m.group(1)) + 1)
    if pdf and pdf.is_file():
        counted = pdf_page_count(pdf)
        if counted:
            parsed["total_page_count"] = counted
            if parsed.get("body_page_count") is None:
                parsed["body_page_count"] = max(0, counted - 2)
    pdf_ok = bool(compiled.get("ok") and pdf and pdf.is_file())
    has_fatal = parsed["fatal_count"] > 0
    if pdf_ok and not has_fatal:
        compile_status = "SUCCESS"
    elif pdf_ok and has_fatal:
        compile_status = "COMPILED_WITH_FATAL_WARNINGS"
    else:
        compile_status = "ERROR"
    report.update(
        {
            "status": compile_status,
            "ok": bool(pdf_ok and not has_fatal),
            "backend": compiled.get("backend"),
            "path": str(pdf) if pdf else None,
            "sha256": sha256_file(pdf) if pdf and pdf.is_file() else None,
            "attempts": compiled.get("attempts"),
            "TYPESETTING_FATAL_WARNINGS": parsed["fatal_count"],
            "fatal_warnings": list(parsed["fatal_warnings"]),
            "warnings": parsed,
        }
    )
    write_json(Path(run_dir) / "paper" / "typesetter-report.json", report)
    return report


_PROTECTED_LATEX_RE = re.compile(
    r"(\\begin\{(?:lstlisting|verbatim|figure\*?|table\*?|longtable|equation\*?|align\*?|thebibliography)\}[\s\S]*?"
    r"\\end\{(?:lstlisting|verbatim|figure\*?|table\*?|longtable|equation\*?|align\*?|thebibliography)\}"
    r"|\\\[[\s\S]*?\\\]|\$[^$\n]+\$|\\texttt\{(?:[^{}]|\{[^{}]*\})*\})"
)


def _parse_bib_entries(content: str) -> list[tuple[str, list[str]]]:
    bib_entries: list[tuple[str, list[str]]] = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_ref = re.match(r"^(?:\[(\d+)\]|(\d+)[.)、])\s*(.+)$", stripped)
        if m_ref:
            num = m_ref.group(1) or m_ref.group(2)
            bib_entries.append((f"ref{num}", [m_ref.group(3).strip()]))
        elif bib_entries:
            bib_entries[-1][1].append(stripped)
        else:
            bib_entries.append((f"ref{len(bib_entries) + 1}", [stripped]))
    return bib_entries


def _link_bundle_crossrefs(
    tex_body: str,
    *,
    tab_labels: set[str],
    fig_labels: set[str],
    bib_keys: set[str],
    english: bool = False,
) -> tuple[str, list[str]]:
    cited_order: list[str] = []
    cited_seen: set[str] = set()

    def _record_cite(key: str) -> None:
        if key not in cited_seen:
            cited_seen.add(key)
            cited_order.append(key)

    def _replace_cite(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        m_page = re.fullmatch(
            r"(\d+)\s*[,，]\s*((?:第\s*\d+(?:\s*[-–—~～]+\s*\d+)?\s*页|pp?\.\s*\d+(?:\s*[-–—~～]+\s*\d+)?))",
            inner,
            re.IGNORECASE,
        )
        if m_page:
            key = f"ref{m_page.group(1)}"
            if key in bib_keys:
                _record_cite(key)
                return f"\\cite[{m_page.group(2)}]{{{key}}}"
            return match.group(0)
        keys: list[str] = []
        for token in re.split(r"[,，、]\s*", inner):
            token = token.strip()
            if not token:
                return match.group(0)
            if re.fullmatch(r"\d+", token):
                keys.append(f"ref{token}")
                continue
            m_rng = re.fullmatch(r"(\d+)\s*(?:[-–—~～]+)\s*(\d+)", token)
            if m_rng:
                lo, hi = int(m_rng.group(1)), int(m_rng.group(2))
                if lo <= hi and hi - lo <= 20:
                    keys.extend(f"ref{k}" for k in range(lo, hi + 1))
                    continue
            return match.group(0)
        if keys and all(k in bib_keys for k in keys):
            for k in keys:
                _record_cite(k)
            return f"\\cite{{{','.join(keys)}}}"
        return match.group(0)

    parts = _PROTECTED_LATEX_RE.split(tex_body)
    out: list[str] = []
    for idx, chunk in enumerate(parts):
        if idx % 2 == 1:
            out.append(chunk)
            continue
        updated = chunk
        if tab_labels:
            updated = re.sub(
                r"(?<!\\ref\{)表\s*(\d+)(?![0-9.])",
                lambda m: f"表~\\ref{{tab:{m.group(1)}}}" if f"tab:{m.group(1)}" in tab_labels else m.group(0),
                updated,
            )
            updated = re.sub(
                r"(?<!\\ref\{)\bTable\s*(\d+)(?![0-9.])",
                lambda m: f"Table~\\ref{{tab:{m.group(1)}}}" if f"tab:{m.group(1)}" in tab_labels else m.group(0),
                updated,
            )
        if fig_labels:
            updated = re.sub(
                r"(?<!\\ref\{)图\s*(\d+)(?![0-9.])",
                lambda m: f"图~\\ref{{fig:{m.group(1)}}}" if f"fig:{m.group(1)}" in fig_labels else m.group(0),
                updated,
            )
            updated = re.sub(
                r"(?<!\\ref\{)\b(?:Figure|Fig\.)\s*(\d+)(?![0-9.])",
                lambda m: f"Figure~\\ref{{fig:{m.group(1)}}}" if f"fig:{m.group(1)}" in fig_labels else m.group(0),
                updated,
            )
        if bib_keys:
            updated = re.sub(
                r"(?<!\\cite)(?<!\\bibitem)(?<!\\includegraphics)\[([^\[\]\n]{1,40})\]",
                _replace_cite,
                updated,
            )
        out.append(updated)
    return "".join(out), cited_order


def export_markdown_bundle(
    md_path: Path,
    output_dir: Path | None = None,
    *,
    contest: str = "MathorCup",
    team_number: str = "MC0000",
    problem_code: str = "A",
    compile_pdf: bool = True,
    build_docx: bool = True,
    language: str | None = None,
    contest_year: str | None = None,
    engine: str = "latex",
    typst_bin: str | None = None,
) -> dict[str, Any]:
    """Export an authoritative Markdown paper to .tex/.pdf/.docx or modular Typst."""
    normalized_engine = str(engine or "latex").strip().lower()
    if normalized_engine == "typst":
        from ._typeset_typst import export_markdown_to_typst

        return {"engine": "typst", **export_markdown_to_typst(md_path, output_dir=output_dir, contest=contest, team_number=team_number, problem_code=problem_code, language=language, contest_year=str(contest_year or "2026"), compile_pdf=compile_pdf, typst_bin=typst_bin)}
    if normalized_engine != "latex":
        raise ValueError(f"Unsupported typesetting engine: {engine!r} (expected 'latex' or 'typst')")
    md_path = Path(md_path)
    out_dir = Path(output_dir) if output_dir is not None else md_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    text = md_path.read_text(encoding="utf-8")
    english = is_english_mode(contest=contest, language=language)
    effective_team = "APMCM0000" if (english and team_number == "MC0000") else team_number

    preamble_md, parsed_sections = _split_top_level_sections(text)
    title = ""
    for is_code, seg in _split_fenced_segments(preamble_md):
        if is_code:
            continue
        title_match = re.search(r"(?m)^#\s+(.+)$", seg)
        if title_match:
            title = title_match.group(1).strip()
            break
    if not title:
        title = md_path.stem

    kw_pattern = (
        r"(?im)^\s*(?:\*{0,2}Keywords?\s*[：:]\s*\*{0,2}|\*{0,2}关键词\s*[：:]\s*\*{0,2})\s*(.+)$"
        if english
        else r"(?m)^\s*(?:\*{0,2}关键词\s*[：:]\s*\*{0,2})\s*(.+)$"
    )
    keywords = ""
    bib_entries: list[tuple[str, list[str]]] = []
    for raw_heading, content in parsed_sections:
        clean_h = _strip_heading_number(raw_heading)
        mapped_low = translate_heading_to_english(clean_h).casefold() if english else clean_h
        is_abs = mapped_low in _ENGLISH_SUMMARY_HEADS if english else (clean_h == "摘要")
        is_ref = mapped_low in _ENGLISH_REF_HEADS if english else (clean_h == "参考文献")
        if is_abs and not keywords:
            for is_code, seg in _split_fenced_segments(content):
                if is_code:
                    continue
                kw_match = re.search(kw_pattern, seg)
                if kw_match:
                    keywords = kw_match.group(1).strip().strip("*").strip()
                    break
        elif is_ref and not bib_entries:
            bib_entries = _parse_bib_entries(content)
    if not keywords:
        for is_code, seg in _split_fenced_segments(preamble_md):
            if is_code:
                continue
            kw_match = re.search(kw_pattern, seg)
            if kw_match:
                keywords = kw_match.group(1).strip().strip("*").strip()
                break
    if english:
        keywords = keywords.replace("；", "; ") if keywords else "mathematical modeling; quantitative analysis; sensitivity analysis"
    elif not keywords:
        keywords = "数学建模；模型求解；灵敏度分析"

    doc_state: dict[str, Any] = {"table_count": 0, "figure_count": 0, "tab_labels": set(), "fig_labels": set()}
    abstract_text = ""
    pre_bib_parts: list[str] = []
    post_bib_parts: list[str] = []
    seen_bib = False
    for raw_heading, content in parsed_sections:
        clean_heading = _strip_heading_number(raw_heading)
        if english:
            clean_heading = translate_heading_to_english(clean_heading)
            low = clean_heading.casefold()
            if low in _ENGLISH_SUMMARY_HEADS:
                abstract_lines = [
                    line
                    for line in content.splitlines()
                    if not re.match(
                        r"^\s*(?:\*{0,2}Keywords?\s*[：:]\s*\*{0,2}|\*{0,2}关键词\s*[：:]\s*\*{0,2})",
                        line,
                        re.IGNORECASE,
                    )
                ]
                abstract_text = "\n".join(abstract_lines).strip()
                continue
            if low in _ENGLISH_REF_HEADS:
                seen_bib = True
                continue
            target_parts = post_bib_parts if seen_bib else pre_bib_parts
            unnumbered = _is_english_unnumbered_heading(clean_heading)
            if unnumbered:
                if low.startswith(("appendix", "appendices")):
                    target_parts.append(r"\clearpage")
                target_parts.append(
                    f"\\section*{{{_escape_text(clean_heading)}}}\n"
                    f"\\addcontentsline{{toc}}{{section}}{{{_escape_text(clean_heading)}}}"
                )
                sec_state = None if low.startswith(("appendix", "appendices")) else doc_state
            else:
                target_parts.append(f"\\section{{{_escape_text(clean_heading)}}}")
                sec_state = doc_state
        else:
            if clean_heading == "摘要":
                abstract_lines = [
                    line
                    for line in content.splitlines()
                    if not re.match(r"^\s*(?:\*\*关键词\*\*|关键词)\s*[：:]", line)
                ]
                abstract_text = "\n".join(abstract_lines).strip()
                continue
            if clean_heading == "参考文献":
                seen_bib = True
                continue
            target_parts = post_bib_parts if seen_bib else pre_bib_parts
            unnumbered = clean_heading.startswith(("附录", "AI", "人工智能"))
            if unnumbered:
                if clean_heading.startswith("附录"):
                    target_parts.append(r"\clearpage")
                target_parts.append(
                    f"\\section*{{{_escape_text(clean_heading)}}}\n"
                    f"\\addcontentsline{{toc}}{{section}}{{{_escape_text(clean_heading)}}}"
                )
                # Appendix floats stay outside body_tex, so avoid polluting body float checks.
                sec_state = None if clean_heading.startswith("附录") else doc_state
            else:
                target_parts.append(f"\\section{{{_escape_text(clean_heading)}}}")
                sec_state = doc_state
        memo_meta, sec_md = (
            extract_memo_metadata(content, heading=clean_heading, default_date=r"\contestyear")
            if (english and is_english_memo_heading(clean_heading))
            else (None, content)
        )
        rendered_sec = markdown_to_latex(
            sec_md, base_dir=md_path.parent, output_dir=out_dir, doc_state=sec_state, english=english
        )
        target_parts.append(wrap_latex_apmcm_memo(rendered_sec, memo_meta) if memo_meta is not None else rendered_sec)

    bib_key_set = {k for k, _ in bib_entries}
    linked_pre, cited_order = _link_bundle_crossrefs(
        "\n\n".join(pre_bib_parts),
        tab_labels=set(doc_state["tab_labels"]),
        fig_labels=set(doc_state["fig_labels"]),
        bib_keys=bib_key_set,
        english=english,
    )
    bib_latex = ""
    if bib_entries:
        entry_map = dict(bib_entries)
        ordered_keys = [k for k in cited_order if k in entry_map] + [
            k for k, _ in bib_entries if k not in set(cited_order)
        ]
        bib_items = [
            f"\\bibitem{{{key}}} {_escape_text(' '.join(entry_map[key]))}"
            for key in ordered_keys
        ]
        bib_latex = (
            "\\begin{thebibliography}{99}\n"
            + "\n".join(bib_items)
            + "\n\\end{thebibliography}"
        )
    linked_post = ""
    if post_bib_parts:
        linked_post, _ = _link_bundle_crossrefs(
            "\n\n".join(post_bib_parts),
            tab_labels=set(doc_state["tab_labels"]),
            fig_labels=set(doc_state["fig_labels"]),
            bib_keys=bib_key_set,
            english=english,
        )

    templates = bundle_resource(".agents", "skills", "qimen-typesetter", "assets", "templates")
    if english:
        template = (templates / "apmcm.tex").read_text(encoding="utf-8")
        post_chunks = [c for c in (bib_latex, linked_post) if c]
        tex_doc = _render_apmcm_document(
            template,
            contest_year=str(contest_year or "2026"),
            contest_name=_english_contest_name(contest),
            problem_code=problem_code,
            control_number=effective_team,
            title=title,
            keywords=keywords,
            abstract_latex=markdown_to_latex(abstract_text, base_dir=md_path.parent, output_dir=out_dir, english=True),
            body_latex=linked_pre,
            post_body_latex="\n\n".join(post_chunks),
            extra_graphic_dir=md_path.parent if md_path.parent.resolve() != out_dir.resolve() else None,
        )
    else:
        body_parts: list[str] = [p for p in (linked_pre, bib_latex, linked_post) if p]
        mathorcup = "mathorcup" in contest.casefold().replace(" ", "")
        template = (templates / ("mathorcup.tex" if mathorcup else "main.tex")).read_text(encoding="utf-8")
        preamble = _prepare_preamble(template)
        if md_path.parent.resolve() != out_dir.resolve():
            src_dir_posix = md_path.parent.resolve().as_posix() + "/"
            preamble = preamble.replace(
                r"\graphicspath{{./}{../figures/}{./figures/}}",
                f"\\graphicspath{{{{./}}{{../figures/}}{{./figures/}}{{{src_dir_posix}}}}}",
            )
        if mathorcup:
            code = str(problem_code or "A").strip().upper()
            for macro, value in (
                ("teamnumber", effective_team),
                ("papertrack", code if re.fullmatch(r"[A-Z]", code) else "A"),
                ("papertitle", title),
                ("paperkeywords", keywords),
            ):
                pattern = r"(\\(?:new|renew|provide)command\{\\" + macro + r"\}\{)[^\n]*\}"
                preamble = re.sub(
                    pattern,
                    lambda m, v=value: m.group(1) + _escape_text(str(v)) + "}",
                    preamble,
                )
            front = template.split(r"\begin{document}", 1)[1].split(r"\section{问题重述}", 1)[0]
            front = re.sub(
                r"(?s)(\\end\{center\}\s*).*?(\s*\\vspace\{1em\}\s*\\noindent 关键词：)",
                lambda m: m.group(1) + markdown_to_latex(abstract_text, base_dir=md_path.parent, output_dir=out_dir) + "\n" + m.group(2),
                front,
                count=1,
            )
            tex_doc = (
                preamble
                + r"\begin{document}"
                + front
                + "\\label{body:start}\n"
                + "\n\n".join(body_parts)
                + "\n\\label{body:end}\n\\end{document}\n"
            )
            shutil.copy2(templates / "qimen-paper.sty", out_dir / "qimen-paper.sty")
        else:
            tex_doc = (
                preamble
                + "\\begin{document}\n\\begin{center}{\\titlefont "
                + _escape_text(title)
                + "\\par}\\end{center}\n\\begin{center}{\\sectiontitlefont 摘要}\\end{center}\n\\bodyfont\n"
                + markdown_to_latex(abstract_text, base_dir=md_path.parent, output_dir=out_dir)
                + "\n\\par {\\keywordfont 关键词：} "
                + _escape_text(keywords)
                + "\\newpage\\label{body:start}\n"
                + "\n\n".join(body_parts)
                + "\n\\label{body:end}\n\\end{document}\n"
            )

    tex_path = out_dir / f"{md_path.stem}.tex"
    write_text(tex_path, tex_doc)
    result: dict[str, Any] = {"tex": str(tex_path), "pdf": None, "docx": None}

    if build_docx:
        from .package import write_docx as _write_docx

        docx_path = out_dir / f"{md_path.stem}.docx"
        docx_report = _write_docx(
            out_dir,
            {"_section_contract": "{}", **({"_language": "en", "keywords": keywords} if english else {})},
            md_path,
            title=title,
            output_path=docx_path,
            contest=contest,
            language="en" if english else language,
            team_number=effective_team,
            problem_code=problem_code,
            contest_year=contest_year,
        )
        result["docx_report"] = docx_report
        if docx_report.get("status") == "SUCCESS":
            if english and _apply_docx_memo_blocks(
                docx_path, parsed_sections, control_number=effective_team, contest_year=str(contest_year or "2026")
            ):
                docx_report["sha256"] = sha256_file(docx_path)
            result["docx"] = str(docx_path)

    if compile_pdf:
        module = load_latex_runtime()
        module.ensure_perl_on_path()
        toolchain = module.discover(out_dir)
        if toolchain is not None:
            compiled = module.compile_tex(toolchain, tex_path, output_dir=out_dir)
            if compiled.get("ok") and compiled.get("pdf"):
                result["pdf"] = str(compiled["pdf"])
            result["compile_report"] = compiled
    return result
