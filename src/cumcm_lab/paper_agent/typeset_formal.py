"""Compile through qimen-typesetter latex_runtime (read-only import of the skill script)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from ..runtime.resources import bundle_resource
from .io import sha256_file, write_json, write_text
from .longform_generic import is_english_mode, translate_heading_to_english
from ._typeset_latex import (
    CIRCLED_NUMBERS,
    UNICODE_MATH,
    _LATEX_PLAIN_ESCAPE_MAP,
    _LATEX_PLAIN_ESCAPE_RE,
    _ENGLISH_SUMMARY_HEADS,
    _ENGLISH_REF_HEADS,
    _ENGLISH_UNNUMBERED_PREFIXES,
    _escape_plain_chunk,
    _escape_text,
    _is_md_table,
    _split_fenced_segments,
    _split_markdown_blocks,
    _md_table_to_latex,
    _itemize,
    _enumerate_list,
    _strip_heading_number,
    _split_top_level_sections,
    _resolve_md_image,
    extract_memo_metadata,
    is_english_memo_heading,
    markdown_to_latex,
    wrap_latex_apmcm_memo,
    _graphic_for_tex,
    _figure_block,
    _bib_block,
)
from ._typeset_docx import (
    FATAL_WARNING_PATTERNS,
    NONFATAL_PATTERNS,
    load_latex_runtime,
    _prepare_preamble,
    _english_contest_name,
    _derive_english_keywords,
    _render_apmcm_document,
    _is_english_unnumbered_heading,
    parse_typesetting_log,
    pdf_page_count,
    compile_formal_pdf,
    _PROTECTED_LATEX_RE,
    _parse_bib_entries,
    _link_bundle_crossrefs,
    export_markdown_bundle,
)


def write_cumcm_tex(
    run_dir: Path,
    sections: dict[str, str],
    equations: dict[str, Any],
    figures: list[dict[str, Any]] | None = None,
    literature: dict[str, Any] | None = None,
    title: str | None = None,
    competition_pack: dict[str, Any] | None = None,
    *,
    contest: str | None = None,
    language: str | None = None,
) -> Path:
    """Fill the typesetter CUMCM/MathorCup/APMCM template preamble with generated body."""

    templates = bundle_resource(".agents", "skills", "qimen-typesetter", "assets", "templates")
    pack = competition_pack or {}
    english = is_english_mode(pack, contest=contest, language=language or sections.get("_language"))
    paper = Path(run_dir) / "paper"
    paper.mkdir(parents=True, exist_ok=True)

    for item in figures or []:
        graphic = _graphic_for_tex(item, base_dir=Path(run_dir))
        raw_p = Path(str(item.get("path") or ""))
        src = graphic or (raw_p if raw_p.is_file() else (Path(run_dir) / raw_p))
        if src.is_file():
            dest = paper / src.name
            if dest.resolve() != src.resolve():
                shutil.copy2(src, dest)
        png = src.with_suffix(".png")
        if png.is_file() and png.resolve() != src.resolve():
            dest_png = paper / png.name
            if dest_png.resolve() != png.resolve():
                shutil.copy2(png, dest_png)

    if english:
        template = (templates / "apmcm.tex").read_text(encoding="utf-8")
        fig_block = _figure_block(list(figures or []), english=True, base_dir=Path(run_dir))
        kw_str = _derive_english_keywords(sections, pack)
        abstract_text = str(sections.get("abstract", ""))
        pre_bib_parts: list[str] = []
        post_bib_parts: list[str] = []
        bib_entries: list[tuple[str, list[str]]] = []
        doc_state: dict[str, Any] = {"table_count": 0, "figure_count": 0, "tab_labels": set(), "fig_labels": set()}
        if "_section_contract" in sections:
            document = (paper / "candidate.md").read_text(encoding="utf-8")
            _, parsed_sections = _split_top_level_sections(document)
            seen_bib = False
            for raw_heading, content in parsed_sections:
                clean_h = translate_heading_to_english(_strip_heading_number(raw_heading))
                low = clean_h.casefold()
                if low in _ENGLISH_SUMMARY_HEADS:
                    abstract_lines: list[str] = []
                    for line in content.splitlines():
                        m_kw = re.match(
                            r"^\s*(?:\*{0,2}Keywords?\s*[：:]\s*\*{0,2}|\*{0,2}关键词\s*[：:]\s*\*{0,2})\s*(.+)$",
                            line,
                            re.IGNORECASE,
                        )
                        if m_kw:
                            kw_candidate = m_kw.group(1).strip().strip("*").strip().replace("；", "; ")
                            if kw_candidate and not re.search(r"[\u4e00-\u9fff]", kw_candidate):
                                kw_str = kw_candidate
                        else:
                            abstract_lines.append(line)
                    abstract_text = "\n".join(abstract_lines).strip()
                    continue
                if low in _ENGLISH_REF_HEADS:
                    seen_bib = True
                    bib_entries = _parse_bib_entries(content)
                    continue
                target_parts = post_bib_parts if seen_bib else pre_bib_parts
                unnumbered = _is_english_unnumbered_heading(clean_h)
                if unnumbered:
                    if low.startswith("appendix") or low.startswith("appendices"):
                        target_parts.append(r"\clearpage")
                    target_parts.append(
                        f"\\section*{{{_escape_text(clean_h)}}}\n"
                        f"\\addcontentsline{{toc}}{{section}}{{{_escape_text(clean_h)}}}"
                    )
                    sec_state = None if low.startswith(("appendix", "appendices")) else doc_state
                else:
                    target_parts.append(f"\\section{{{_escape_text(clean_h)}}}")
                    sec_state = doc_state
                if is_english_memo_heading(clean_h):
                    memo_meta, section_md = extract_memo_metadata(content, heading=clean_h, default_date=r"\contestyear")
                else:
                    memo_meta, section_md = None, content
                rendered_content = markdown_to_latex(
                    section_md,
                    base_dir=paper,
                    alt_base_dir=Path(run_dir),
                    output_dir=paper,
                    doc_state=sec_state,
                    english=True,
                    fig_captions={
                        str(f.get("id") or ""): str(f.get("caption") or f.get("binding") or "")
                        for f in (figures or [])
                        if f.get("id")
                    },
                )
                if memo_meta is not None:
                    rendered_content = wrap_latex_apmcm_memo(rendered_content, memo_meta)
                target_parts.append(rendered_content)
                if low.startswith("model formulation") and (equations.get("equations") or []):
                    missing_eqs = [
                        f"\\begin{{equation}}\\label{{{item['id']}}}\n{item['latex']}\n\\end{{equation}}"
                        for item in (equations.get("equations") or [])
                        if item.get("id") and item.get("latex") and f"\\label{{{item['id']}}}" not in rendered_content
                    ]
                    if missing_eqs:
                        target_parts.append("\n".join(missing_eqs))
                if low.startswith("figures") and fig_block and r"\includegraphics" not in rendered_content:
                    target_parts.append(fig_block)
            bib_key_set = {k for k, _ in bib_entries}
            linked_pre, cited_order = _link_bundle_crossrefs(
                "\n\n".join(pre_bib_parts),
                tab_labels=set(doc_state["tab_labels"]),
                fig_labels=set(doc_state["fig_labels"]),
                bib_keys=bib_key_set,
                english=True,
            )
            post_chunks: list[str] = []
            if bib_entries:
                entry_map = dict(bib_entries)
                ordered_keys = [k for k in cited_order if k in entry_map] + [
                    k for k, _ in bib_entries if k not in set(cited_order)
                ]
                bib_items = [
                    f"\\bibitem{{{key}}} {_escape_text(' '.join(entry_map[key]))}"
                    for key in ordered_keys
                ]
                post_chunks.append(
                    "\\begin{thebibliography}{99}\n" + "\n".join(bib_items) + "\n\\end{thebibliography}"
                )
            elif (literature or {}).get("records"):
                post_chunks.append(_bib_block(literature, english=True))
            if post_bib_parts:
                linked_post, _ = _link_bundle_crossrefs(
                    "\n\n".join(post_bib_parts),
                    tab_labels=set(doc_state["tab_labels"]),
                    fig_labels=set(doc_state["fig_labels"]),
                    bib_keys=bib_key_set,
                    english=True,
                )
                if linked_post:
                    post_chunks.append(linked_post)
            body_latex = linked_pre
            post_body_latex = "\n\n".join(post_chunks)
        else:
            eq_block = "\n".join(
                f"\\begin{{equation}}\\label{{{item['id']}}}\n{item['latex']}\n\\end{{equation}}"
                for item in (equations.get("equations") or [])
            )
            legacy_sections = [
                ("Introduction and Problem Restatement", sections.get("problem", "")),
                ("Problem Analysis", sections.get("analysis", "")),
                ("Assumptions and Justifications", sections.get("assumptions", "")),
                ("Notations", sections.get("symbols", "")),
                ("Data Processing", sections.get("data", "")),
                ("Model Formulation and Solution", sections.get("model", "")),
                ("Mathematical Derivation", sections.get("derivation", "")),
                ("Algorithm and Solution Procedure", sections.get("solve", "")),
                ("Experimental Design", sections.get("experiment_design", "")),
                ("Results", sections.get("results", "")),
                ("Figures and Discussion", sections.get("figure_notes", "")),
                ("Sensitivity Analysis and Validation", sections.get("sensitivity", "")),
                ("Robustness Analysis", sections.get("robustness", "")),
                ("Strengths", sections.get("advantages", "")),
                ("Weaknesses and Limitations", sections.get("limitations", "")),
                ("Extensions and Improvements", sections.get("improvements", "")),
                ("Conclusions", sections.get("conclusion", "")),
            ]
            body_chunks: list[str] = []
            for heading_en, content in legacy_sections:
                body_chunks.append(f"\\section{{{heading_en}}}")
                body_chunks.append(
                    markdown_to_latex(content, base_dir=paper, alt_base_dir=Path(run_dir), output_dir=paper, english=True)
                )
                if heading_en == "Model Formulation and Solution" and eq_block:
                    body_chunks.append("\\subsection*{Numbered Equations}\n" + eq_block)
                if heading_en == "Figures and Discussion" and fig_block:
                    body_chunks.append(fig_block)
            body_latex = "\n\n".join(body_chunks)
            post_body_latex = (
                _bib_block(literature, english=True)
                + "\n\n\\clearpage\n\\section*{Appendix: Original Author Insight}\n"
                + "\\addcontentsline{toc}{section}{Appendix: Original Author Insight}\n"
                + markdown_to_latex(sections.get("original_insight", ""), base_dir=paper, alt_base_dir=Path(run_dir), output_dir=paper, english=True)
            )
        abstract_latex = markdown_to_latex(abstract_text, base_dir=paper, alt_base_dir=Path(run_dir), output_dir=paper, english=True)
        tex = _render_apmcm_document(
            template,
            contest_year=str(pack.get("year") or pack.get("contest_year") or "2026"),
            contest_name=_english_contest_name(str(contest or pack.get("contest") or "APMCM")),
            problem_code=str(pack.get("problem_code") or "A"),
            control_number=str(pack.get("team_control_number") or pack.get("team_number") or "APMCM0000"),
            title=title or "Mathematical Modeling Paper",
            keywords=kw_str,
            abstract_latex=abstract_latex,
            body_latex=body_latex,
            post_body_latex=post_body_latex,
        )
        path = paper / "main.tex"
        write_text(path, tex)
        return path

    eq_block = "\n".join(
        f"\\begin{{equation}}\\label{{{item['id']}}}\n{item['latex']}\n\\end{{equation}}"
        for item in (equations.get("equations") or [])
    )
    fig_block = _figure_block(list(figures or []), base_dir=Path(run_dir))
    body = r"""
\begin{document}
\begin{center}
\vspace*{0.8cm}
{\titlefont """ + _escape_text(title or "数学建模论文") + r"""\par}
\vspace{0.45cm}
\end{center}
\begin{center}
{\sectiontitlefont 摘要}
\end{center}
\vspace{0.35cm}
\bodyfont
""" + markdown_to_latex(sections.get("abstract", "")) + r"""

\par {\keywordfont 关键词：} 骨架覆盖；可行集；清除证书；rollout\label{abstract:end}

\newpage
\label{body:start}
\bodyfont
\section{问题重述}
""" + markdown_to_latex(sections.get("problem", "")) + r"""
\section{问题分析}
""" + markdown_to_latex(sections.get("analysis", "")) + r"""
\section{模型假设}
""" + markdown_to_latex(sections.get("assumptions", "")) + r"""
\section{符号说明}
""" + markdown_to_latex(sections.get("symbols", "")) + r"""
\section{数据处理}
""" + markdown_to_latex(sections.get("data", "")) + r"""
\section{模型建立}
""" + markdown_to_latex(sections.get("model", "")) + r"""
\subsection*{编号公式}
""" + eq_block + r"""
\section{数学推导}
""" + markdown_to_latex(sections.get("derivation", "")) + r"""
\section{算法与求解流程}
""" + markdown_to_latex(sections.get("solve", "")) + r"""
\section{实验设计}
""" + markdown_to_latex(sections.get("experiment_design", "")) + r"""
\section{结果}
""" + markdown_to_latex(sections.get("results", "")) + r"""
\section{图表解释}
""" + markdown_to_latex(sections.get("figure_notes", "")) + "\n" + fig_block + r"""
\section{灵敏度分析}
""" + markdown_to_latex(sections.get("sensitivity", "")) + r"""
\section{稳健性分析}
""" + markdown_to_latex(sections.get("robustness", "")) + r"""
\section{模型优点}
""" + markdown_to_latex(sections.get("advantages", "")) + r"""
\section{模型局限}
""" + markdown_to_latex(sections.get("limitations", "")) + r"""
\section{改进方向}
""" + markdown_to_latex(sections.get("improvements", "")) + r"""
\section{结论}
""" + markdown_to_latex(sections.get("conclusion", "")) + r"""
\label{body:end}
""" + _bib_block(literature) + r"""
\section*{附录 用户原始思想}
""" + markdown_to_latex(sections.get("original_insight", "")) + r"""
\end{document}
"""
    abstract = sections.get("abstract", "")
    if "_section_contract" in sections:
        document = (paper / "candidate.md").read_text(encoding="utf-8")
        _, parsed_sections = _split_top_level_sections(document)
        parts = [r"\begin{document}", r"\begin{center}{\titlefont " + _escape_text(title or "数学建模论文") + r"\par}\end{center}", r"\bodyfont"]
        pack_dict = competition_pack or {}
        raw_kw = sections.get("keywords") or pack_dict.get("keywords")
        if isinstance(raw_kw, (list, tuple)):
            kw_str = "；".join(str(x).strip() for x in raw_kw if str(x).strip())
        elif isinstance(raw_kw, str) and raw_kw.strip():
            kw_str = raw_kw.strip()
        else:
            type_labels = {
                "prediction": "预测建模",
                "optimization": "优化求解",
                "evaluation": "综合评价",
                "ranking": "排序评价",
                "statistics": "统计推断",
                "physics": "机理建模",
                "classification": "分类识别",
            }
            derived_kw: list[str] = []
            ptype = str(pack_dict.get("problem_type") or "").strip().lower()
            if ptype in type_labels:
                derived_kw.append(type_labels[ptype])
            pf = pack_dict.get("problem_facts")
            if isinstance(pf, dict):
                for obj in (pf.get("objects") or [])[:2]:
                    s = str(obj).strip()
                    if s and s not in derived_kw:
                        derived_kw.append(s)
            for fallback_kw in ("数学建模", "模型求解", "灵敏度分析"):
                if len(derived_kw) >= 4:
                    break
                if fallback_kw not in derived_kw:
                    derived_kw.append(fallback_kw)
            kw_str = "；".join(derived_kw[:5])
        for heading, content in parsed_sections:
            clean_h = _strip_heading_number(heading)
            unnumbered = clean_h in {"摘要", "参考文献"} or clean_h.startswith(("附录", "AI", "人工智能"))
            sec_cmd = r"\section*{" if unnumbered else r"\section{"
            parts.append(sec_cmd + _escape_text(clean_h) + "}")
            rendered_content = markdown_to_latex(
                content,
                base_dir=paper,
                output_dir=paper,
            )
            parts.append(rendered_content)
            if clean_h in {"模型建立", "模型的建立与求解"} and (equations.get("equations") or []):
                missing_eqs = [
                    f"\\begin{{equation}}\\label{{{item['id']}}}\n{item['latex']}\n\\end{{equation}}"
                    for item in (equations.get("equations") or [])
                    if item.get("id") and item.get("latex") and f"\\label{{{item['id']}}}" not in rendered_content
                ]
                if missing_eqs:
                    parts.append("\n".join(missing_eqs))
            if clean_h == "摘要":
                abstract = content
                if kw_str and not re.search(r"(?m)^\s*(?:\*\*关键词\*\*|关键词)\s*[：:]", content):
                    parts.append(r"\par {\keywordfont 关键词：} " + _escape_text(kw_str))
                parts.extend([r"\label{abstract:end}\newpage", r"\label{body:start}"])
            if clean_h == "图表解释" and fig_block:
                parts.append(fig_block)
        parts.extend([r"\label{body:end}", r"\end{document}"])
        body = "\n\n".join(parts)
    mathorcup = "mathorcup" in str(pack.get("contest") or "").casefold().replace(" ", "")
    template = (templates / ("mathorcup.tex" if mathorcup else "main.tex")).read_text(encoding="utf-8")
    preamble = _prepare_preamble(template)
    if mathorcup:
        code = str(pack.get("problem_code") or "").strip().upper()
        values = {
            "teamnumber": str(pack.get("team_number") or "MC0000"),
            "papertrack": code if re.fullmatch(r"[A-Z]", code) else "待作者复核",
            "papertitle": title or "数学建模论文",
            "paperkeywords": sections.get("keywords") or "待作者填写",
        }
        for macro, value in values.items():
            pattern = r"(\\(?:new|renew|provide)command\{\\" + macro + r"\}\{)[^\n]*\}"
            preamble = re.sub(pattern, lambda match, value=value: match.group(1) + _escape_text(str(value)) + "}", preamble)
        front = template.split(r"\begin{document}", 1)[1].split(r"\section{问题重述}", 1)[0]
        front = re.sub(
            r"(?s)(\\end\{center\}\s*).*?(\s*\\vspace\{1em\}\s*\\noindent 关键词：)",
            lambda match: match.group(1) + markdown_to_latex(str(abstract)) + "\n" + match.group(2),
            front, count=1,
        )
        marker = r"\label{body:start}"
        if marker not in body:
            raise ValueError("MATHORCUP_ABSTRACT_MISSING: cannot locate body after abstract")
        body = r"\begin{document}" + front + marker + "\n" + body.split(marker, 1)[1]
    tex = preamble + body
    if mathorcup:
        shutil.copy2(templates / "qimen-paper.sty", paper / "qimen-paper.sty")
    path = paper / "main.tex"
    write_text(path, tex)
    return path

__all__ = [
    "CIRCLED_NUMBERS",
    "FATAL_WARNING_PATTERNS",
    "NONFATAL_PATTERNS",
    "UNICODE_MATH",
    "compile_formal_pdf",
    "export_markdown_bundle",
    "load_latex_runtime",
    "markdown_to_latex",
    "parse_typesetting_log",
    "pdf_page_count",
    "write_cumcm_tex",
]
