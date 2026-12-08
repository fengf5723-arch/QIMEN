"""Markdown-to-LaTeX block, table, figure, and bibliography helpers."""

from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path
from typing import Any

from .io import sha256_file


CIRCLED_NUMBERS = (
    ("①", "(1)"),
    ("②", "(2)"),
    ("③", "(3)"),
    ("④", "(4)"),
    ("⑤", "(5)"),
    ("⑥", "(6)"),
    ("⑦", "(7)"),
    ("⑧", "(8)"),
    ("⑨", "(9)"),
    ("⑩", "(10)"),
)

UNICODE_MATH = (
    *CIRCLED_NUMBERS,
    ("Ω", r"$\Omega$"),
    ("ω", r"$\omega$"),
    ("ρ", r"$\rho$"),
    ("θ", r"$\theta$"),
    ("π", r"$\pi$"),
    ("×", r"$\times$"),
    ("∩", r"$\cap$"),
    ("∪", r"$\cup$"),
    ("∈", r"$\in$"),
    ("∉", r"$\notin$"),
    ("∅", r"$\emptyset$"),
    ("≤", r"$\le$"),
    ("≥", r"$\ge$"),
    ("≠", r"$\neq$"),
    ("≈", r"$\approx$"),
    ("⇔", r"$\Leftrightarrow$"),
    ("⇒", r"$\Rightarrow$"),
    ("→", r"$\rightarrow$"),
    ("←", r"$\leftarrow$"),
    ("±", r"$\pm$"),
    ("∞", r"$\infty$"),
    ("√", r"$\sqrt{\,}$"),
    ("°", r"$^{\circ}$"),
    ("⁰", r"$^{0}$"),
    ("¹", r"$^{1}$"),
    ("²", r"$^{2}$"),
    ("³", r"$^{3}$"),
    ("⁴", r"$^{4}$"),
    ("⁵", r"$^{5}$"),
    ("⁶", r"$^{6}$"),
    ("⁷", r"$^{7}$"),
    ("⁸", r"$^{8}$"),
    ("⁹", r"$^{9}$"),
    ("⁺", r"$^{+}$"),
    ("⁻", r"$^{-}$"),
    ("₀", r"$_{0}$"),
    ("₁", r"$_{1}$"),
    ("₂", r"$_{2}$"),
    ("₃", r"$_{3}$"),
    ("₄", r"$_{4}$"),
    ("₅", r"$_{5}$"),
    ("₆", r"$_{6}$"),
    ("₇", r"$_{7}$"),
    ("₈", r"$_{8}$"),
    ("₉", r"$_{9}$"),
    ("—", "---"),
    ("–", "--"),
    ("“", r"``"),
    ("”", r"''"),
    ("‘", "`"),
    ("’", "'"),
    ("·", r"$\cdot$"),
)

_LATEX_PLAIN_ESCAPE_MAP = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "~": r"\textasciitilde{}",
    "&": r"\&",
    "%": r"\%",
    "#": r"\#",
    "_": r"\_",
    "^": r"\textasciicircum{}",
}
_LATEX_PLAIN_ESCAPE_RE = re.compile(r"[\\{}$~&%#_^]")
_ENGLISH_SUMMARY_HEADS = frozenset({"summary", "abstract", "summary sheet", "摘要"})
_ENGLISH_REF_HEADS = frozenset({"references", "bibliography", "参考文献"})
_ENGLISH_UNNUMBERED_PREFIXES = (
    "appendix",
    "appendices",
    "ai ",
    "ai usage",
    "report on use of ai",
    "use of ai",
    "declaration",
    "附录",
    "人工智能",
)


def _escape_plain_chunk(part: str) -> str:
    chunk = _LATEX_PLAIN_ESCAPE_RE.sub(
        lambda match: _LATEX_PLAIN_ESCAPE_MAP[match.group(0)], part
    )
    for src, dst in UNICODE_MATH:
        chunk = chunk.replace(src, dst)
    return chunk


def _escape_text(text: str) -> str:
    raw_text = text or ""
    for src, dst in CIRCLED_NUMBERS:
        raw_text = raw_text.replace(src, dst)
    text = unicodedata.normalize("NFC", raw_text).replace("\u00a0", " ")
    parts = re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$|`[^`\n]+`|\*\*[^*\n]+\*\*)", text)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("$$") and part.endswith("$$") and len(part) >= 4:
            out.append(r"\[" + part[2:-2].strip() + r"\]")
            continue
        if part.startswith("$") and part.endswith("$") and len(part) >= 2:
            out.append(part)
            continue
        if part.startswith("`") and part.endswith("`") and len(part) >= 2:
            out.append(r"\texttt{" + _escape_plain_chunk(part[1:-1]) + "}")
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            out.append(r"\textbf{" + _escape_text(part[2:-2]) + "}")
            continue
        out.append(_escape_plain_chunk(part))
    return "".join(out)


def _is_md_table(block: str) -> bool:
    lines = [line for line in block.strip().splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    if not all("|" in line for line in lines[:2]):
        return False
    return bool(re.search(r"^\s*\|?\s*:?-{3,}", lines[1]))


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


def _split_markdown_blocks(text: str) -> list[str]:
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
            segments = re.split(r"(?m)(^\$\$[\s\S]*?\$\$\s*$)", stripped)
            for seg in segments:
                seg = seg.strip()
                if not seg:
                    continue
                if seg.startswith("$$") and seg.endswith("$$"):
                    blocks.append(seg)
                    continue
                lines = [line for line in seg.splitlines() if line.strip()]
                if len(lines) >= 3 and not _is_md_table(seg):
                    split_idx = None
                    for k in range(1, len(lines) - 1):
                        if _is_md_table("\n".join(lines[k:])):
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
                blocks.append(seg)
    return blocks


def _md_table_to_latex(
    block: str,
    caption: str,
    *,
    label: str | None = None,
    english: bool = False,
) -> str:
    lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
    rows = []
    for line in lines:
        if re.search(r"^\s*\|?\s*:?-{3,}", line):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        rows.append(cells)
    if not rows:
        return _escape_text(block)
    width = max(len(row) for row in rows)
    aligned = [row + [""] * (width - len(row)) for row in rows]
    colspec = "l" + "c" * max(0, width - 1)
    body = []
    for i, row in enumerate(aligned):
        cells = " & ".join(_escape_text(cell) for cell in row)
        if i == 0:
            body.append(cells + r" \\")
            body.append(r"\midrule")
        else:
            body.append(cells + r" \\")
    title = re.sub(
        r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+(?:\.[0-9]+)*)(?:\s+|[：:、.\-—]\s*)",
        "",
        caption,
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if title.casefold() in {"table", "表"}:
        title = ""
    cap = _escape_text(title) if title else ("Summary Table" if english else "登记表")
    label_line = f"\\label{{{label}}}\n" if label else ""
    tabular = (
        f"\\begin{{tabular}}{{{colspec}}}\n\\toprule\n"
        + "\n".join(body)
        + "\n\\bottomrule\n\\end{tabular}"
    )
    wide = width >= 6 or max((len("".join(r)) for r in aligned), default=0) > 48
    if wide:
        tabular = "\\resizebox{\\textwidth}{!}{%\n" + tabular + "\n}"
    return (
        "\\begin{table}[htbp]\n\\centering\n\\small\n"
        f"\\caption{{{cap}}}\n"
        + label_line
        + tabular
        + "\n\\end{table}"
    )


def _itemize(block: str) -> str:
    items = []
    for line in block.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            items.append(r"\item " + _escape_text(stripped[2:]))
        elif stripped:
            items.append(r"\item " + _escape_text(stripped))
    if not items:
        return _escape_text(block)
    return "\\begin{itemize}[leftmargin=1.8em]\n" + "\n".join(items) + "\n\\end{itemize}"


def _enumerate_list(block: str) -> str:
    items = []
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        item_text = re.sub(r"^\d+[.)、]\s+", "", stripped)
        items.append(r"\item " + _escape_text(item_text))
    if not items:
        return _escape_text(block)
    return "\\begin{enumerate}[leftmargin=2.0em]\n" + "\n".join(items) + "\n\\end{enumerate}"


def _strip_heading_number(title: str) -> str:
    cleaned = title.strip()
    cleaned = re.sub(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", "", cleaned)
    return cleaned.strip() or title.strip()


_ENGLISH_MEMO_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:policy|executive|decision)\s+memo(?:randum)?(?:\b|[:\s\-—])"
    r"|memorandum(?:\b|[:\s\-—])"
    r"|policy\s+letter(?:\b|[:\s\-—])"
    r"|(?:open\s+)?letter\s+to\b"
    r"|management\s+recommendations?(?:\b|[:\s\-—])"
    r")",
    re.IGNORECASE,
)
_MEMO_META_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s+)?\*{0,2}(to|recipient|from|date|subject|re)\*{0,2}\s*:\s*\*{0,2}\s*(.*?)\s*\*{0,2}\s*$",
    re.IGNORECASE,
)


def is_english_memo_heading(heading: str) -> bool:
    cleaned = _strip_heading_number(heading or "").strip().strip("*").strip()
    return bool(_ENGLISH_MEMO_HEADING_RE.match(cleaned))


def extract_memo_metadata(
    content: str,
    *,
    heading: str = "",
    default_date: str = r"\contestyear",
) -> tuple[dict[str, str], str]:
    clean_h = _strip_heading_number(heading or "").strip().strip("*").strip()
    default_to = "Decision Maker / Operations Director"
    m_letter = re.match(r"^(?:open\s+)?letter\s+to\s+(.+)$", clean_h, re.IGNORECASE)
    if m_letter:
        recip = re.sub(r"^the\s+", "", m_letter.group(1).strip().rstrip(":."), flags=re.IGNORECASE).strip()
        if recip:
            default_to = recip
    default_subject = "Actionable Policy and Operational Recommendations"
    if ":" in clean_h:
        subtitle = clean_h.split(":", 1)[1].strip()
        if subtitle:
            default_subject = subtitle

    lines = (content or "").replace("\r\n", "\n").splitlines()
    meta: dict[str, str] = {}
    last_meta_idx = -1
    idx = 0
    while idx < len(lines):
        stripped = lines[idx].strip()
        if not stripped:
            idx += 1
            continue
        m_meta = _MEMO_META_LINE_RE.match(stripped)
        if m_meta:
            key = m_meta.group(1).casefold()
            val = m_meta.group(2).strip().strip("*").strip()
            if key in {"to", "recipient"} and val:
                meta["to"] = val
            elif key in {"subject", "re"} and val:
                meta["subject"] = val
            elif key == "date" and val:
                meta["date"] = val
            last_meta_idx = idx
            idx += 1
            continue
        if last_meta_idx >= 0 and re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", stripped):
            last_meta_idx = idx
            idx += 1
        break

    remaining = "\n".join(lines[last_meta_idx + 1 :]).lstrip("\n") if last_meta_idx >= 0 else (content or "")
    resolved = {
        "to": meta.get("to") or default_to,
        "subject": meta.get("subject") or default_subject,
        "date": meta.get("date") or default_date,
    }
    return resolved, remaining


def wrap_latex_apmcm_memo(body_latex: str, meta: dict[str, str]) -> str:
    to_tex = _escape_text(meta.get("to") or "Decision Maker / Operations Director")
    subj_tex = _escape_text(meta.get("subject") or "Actionable Policy and Operational Recommendations")
    raw_date = str(meta.get("date") or r"\contestyear").strip()
    date_tex = r"\contestyear" if raw_date == r"\contestyear" else _escape_text(raw_date)
    inner = (body_latex or "").strip()
    return f"\\begin{{apmcmmemo}}{{{to_tex}}}{{{subj_tex}}}{{{date_tex}}}\n{inner}\n\\end{{apmcmmemo}}"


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


def _resolve_md_image(raw_path: str, base_dir: Path | None, alt_base_dir: Path | None = None) -> tuple[Path | None, str]:
    search_bases = [b for b in (base_dir, alt_base_dir) if b is not None]
    if not search_bases:
        cand = Path(raw_path)
        if cand.with_suffix(".pdf").is_file():
            return cand.with_suffix(".pdf"), Path(raw_path).with_suffix(".pdf").as_posix()
        if cand.is_file():
            return cand, Path(raw_path).as_posix()
        return None, Path(raw_path).as_posix()
    for b in search_bases:
        cand = Path(raw_path) if Path(raw_path).is_absolute() else (b / raw_path)
        if cand.with_suffix(".pdf").is_file():
            return cand.with_suffix(".pdf"), Path(raw_path).with_suffix(".pdf").as_posix()
        if cand.is_file():
            return cand, Path(raw_path).as_posix()
    return None, Path(raw_path).as_posix()


def markdown_to_latex(
    text: str,
    *,
    base_dir: Path | None = None,
    alt_base_dir: Path | None = None,
    output_dir: Path | None = None,
    render_all_images: bool = False,
    numbered_headings: bool = False,
    doc_state: dict[str, Any] | None = None,
    english: bool = False,
    fig_captions: dict[str, str] | None = None,
) -> str:
    if not text:
        return ""
    chunks: list[str] = []
    pending_caption = ""
    blocks = _split_markdown_blocks(text)
    skip_until = -1
    for index, block in enumerate(blocks):
        if index < skip_until:
            continue
        m_fence = re.match(r"^( {0,3})(`{3,}|~{3,})", block)
        if m_fence:
            indent_len = len(m_fence.group(1))
            code_lines = block.splitlines()
            body_lines = code_lines[1:-1] if len(code_lines) >= 2 else []
            if indent_len > 0:
                body_lines = [re.sub(rf"^ {{0,{indent_len}}}", "", ln) for ln in body_lines]
            inner = "\n".join(body_lines)
            chunks.append("\\begin{lstlisting}\n" + inner + "\n\\end{lstlisting}")
            continue
        raw = block.strip()
        if not raw:
            continue
        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw)
        if img_match:
            caption = img_match.group(1).strip()
            if fig_captions and caption in fig_captions and fig_captions[caption].strip():
                caption = fig_captions[caption].strip()
            raw_path = img_match.group(2).strip()
            src_img, tex_img = _resolve_md_image(raw_path, base_dir, alt_base_dir)
            exists = src_img is not None or render_all_images
            if exists:
                if src_img is not None and output_dir is not None:
                    out_root = Path(output_dir).resolve()
                    rel_candidate = Path(tex_img)
                    if rel_candidate.is_absolute() or ".." in rel_candidate.parts:
                        rel_dest = Path("figures") / src_img.name
                    else:
                        rel_dest = rel_candidate
                    dest_img = (out_root / rel_dest).resolve()
                    if not dest_img.is_relative_to(out_root):
                        rel_dest = Path("figures") / src_img.name
                        dest_img = (out_root / rel_dest).resolve()
                    src_resolved = src_img.resolve()
                    if (
                        dest_img != src_resolved
                        and dest_img.is_file()
                        and sha256_file(dest_img) != sha256_file(src_resolved)
                    ):
                        parent_tag = re.sub(
                            r"[^A-Za-z0-9_\u4e00-\u9fff-]+", "_", src_resolved.parent.name
                        ).strip("_")
                        if parent_tag and parent_tag.lower() not in {"figures", "png", "pdf", "svg", "images", "img"}:
                            alt_rel = rel_dest.parent / f"{parent_tag}_{src_img.name}"
                        else:
                            alt_rel = rel_dest.parent / f"{src_img.stem}_{sha256_file(src_resolved)[:8]}{src_img.suffix}"
                        alt_dest = (out_root / alt_rel).resolve()
                        if (
                            alt_dest != src_resolved
                            and alt_dest.is_file()
                            and sha256_file(alt_dest) != sha256_file(src_resolved)
                        ):
                            alt_rel = rel_dest.parent / f"{src_img.stem}_{sha256_file(src_resolved)[:8]}{src_img.suffix}"
                            alt_dest = (out_root / alt_rel).resolve()
                        rel_dest = alt_rel
                        dest_img = alt_dest
                    dest_img.parent.mkdir(parents=True, exist_ok=True)
                    if dest_img != src_resolved:
                        shutil.copy2(src_resolved, dest_img)
                    tex_img = rel_dest.as_posix()
                cap_clean = re.sub(
                    r"^(?:图\s*[0-9]+(?:\.[0-9]+)*|(?:Figure|Fig\.?)\s*[0-9]+(?:\.[0-9]+)*)\s*[：:.\-—\s]*",
                    "",
                    caption,
                    flags=re.IGNORECASE,
                ).strip() or caption
                fig_label_line = ""
                if doc_state is not None:
                    m_fnum = re.match(r"^(?:图|(?:Figure|Fig\.?))\s*([0-9]+)", caption, re.IGNORECASE)
                    fig_idx = int(doc_state.get("figure_count", 0)) + 1
                    doc_state["figure_count"] = fig_idx
                    used_figs: set[str] = doc_state.setdefault("fig_labels", set())
                    preferred_fig = f"fig:{m_fnum.group(1)}" if m_fnum else f"fig:{fig_idx}"
                    fig_lbl = preferred_fig if preferred_fig not in used_figs else f"fig:{fig_idx}"
                    used_figs.add(fig_lbl)
                    fig_label_line = f"\\label{{{fig_lbl}}}\n"
                    if not cap_clean:
                        cap_clean = f"Figure {fig_idx}" if english else f"图{fig_idx}"
                cap_line = f"\\caption{{{_escape_text(cap_clean)}}}\n" if cap_clean else ""
                chunks.append(
                    "\\begin{figure}[htbp]\n\\centering\n"
                    f"\\includegraphics[width=0.88\\textwidth,keepaspectratio]{{{tex_img}}}\n"
                    + cap_line
                    + fig_label_line
                    + "\\end{figure}"
                )
            continue
        if raw.startswith("$$") and raw.endswith("$$"):
            eq_body = raw[2:-2].strip()
            if index + 1 < len(blocks):
                next_raw = blocks[index + 1].strip()
                eq_match = re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", next_raw)
                if eq_match:
                    eq_id = eq_match.group(1)
                    chunks.append(
                        f"\\begin{{equation}}\\label{{{eq_id}}}\\tag{{{_escape_text(eq_id)}}}\n"
                        + eq_body
                        + "\n\\end{equation}"
                    )
                    skip_until = index + 2
                    continue
            chunks.append(r"\[" + eq_body + r"\]")
            continue
        if (
            "\n" not in raw
            and re.match(
                r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+(?:\.[0-9]+)*)(?:\s|[：:、.\-—])",
                raw,
                re.IGNORECASE,
            )
            and index + 1 < len(blocks)
            and _is_md_table(blocks[index + 1])
        ):
            pending_caption = raw
            continue
        if _is_md_table(raw):
            first = raw.splitlines()[0].strip()
            cap = pending_caption or (
                first if not first.startswith("|") and "---" not in first else ("Table" if english else "表")
            )
            pending_caption = ""
            tab_lbl: str | None = None
            if doc_state is not None:
                m_tnum = re.match(r"^(?:表|Table)\s*([0-9]+)", cap, re.IGNORECASE)
                tab_idx = int(doc_state.get("table_count", 0)) + 1
                doc_state["table_count"] = tab_idx
                used_tabs: set[str] = doc_state.setdefault("tab_labels", set())
                preferred_tab = f"tab:{m_tnum.group(1)}" if m_tnum else f"tab:{tab_idx}"
                tab_lbl = preferred_tab if preferred_tab not in used_tabs else f"tab:{tab_idx}"
                used_tabs.add(tab_lbl)
            chunks.append(_md_table_to_latex(raw, cap, label=tab_lbl, english=english))
            continue
        if raw.startswith("#### "):
            title, _, rest = raw[5:].partition("\n")
            has_num = bool(re.match(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", title.strip()))
            cmd = r"\subsubsection{" if (has_num or numbered_headings) else r"\paragraph{"
            chunks.append(cmd + _escape_text(_strip_heading_number(title)) + "}")
            if rest.strip():
                chunks.append(
                    markdown_to_latex(
                        rest.strip(),
                        base_dir=base_dir,
                        alt_base_dir=alt_base_dir,
                        output_dir=output_dir,
                        render_all_images=render_all_images,
                        numbered_headings=numbered_headings,
                        doc_state=doc_state,
                        english=english,
                    )
                )
            continue
        if raw.startswith("### "):
            title, _, rest = raw[4:].partition("\n")
            has_num = bool(re.match(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", title.strip()))
            cmd = r"\subsection{" if (has_num or numbered_headings) else r"\subsection*{"
            chunks.append(cmd + _escape_text(_strip_heading_number(title)) + "}")
            if rest.strip():
                chunks.append(
                    markdown_to_latex(
                        rest.strip(),
                        base_dir=base_dir,
                        alt_base_dir=alt_base_dir,
                        output_dir=output_dir,
                        render_all_images=render_all_images,
                        numbered_headings=numbered_headings,
                        doc_state=doc_state,
                        english=english,
                    )
                )
            continue
        nonempty_lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if nonempty_lines and all(line.startswith(">") for line in nonempty_lines):
            stripped_quote = "\n".join(re.sub(r"^>\s*", "", line) for line in nonempty_lines)
            chunks.append("\\par " + _escape_text(stripped_quote))
            continue
        if nonempty_lines and all(line.startswith("- ") for line in nonempty_lines):
            chunks.append(_itemize(raw))
            continue
        if nonempty_lines and all(re.match(r"^\d+[.)、]\s+", line) for line in nonempty_lines):
            chunks.append(_enumerate_list(raw))
            continue
        chunks.append("\\par " + _escape_text(raw))
    return "\n\n".join(chunks)


def _graphic_for_tex(item: dict[str, Any], *, base_dir: Path | None = None) -> Path | None:
    """Prefer vector PDF; PNG is the raster fallback, not a re-export of the whole set."""

    def _raw_paths(key: str) -> list[Path]:
        raw_str = str(item.get(key) or "").strip()
        if not raw_str:
            return []
        p = Path(raw_str)
        out = [p]
        if base_dir is not None and not p.is_absolute():
            out.append(base_dir / p)
        return out

    candidates: list[Path] = []
    for key in ("tex_graphic", "path"):
        for raw in _raw_paths(key):
            if raw.suffix.lower() == ".pdf":
                candidates.append(raw)
            candidates.append(raw.with_suffix(".pdf"))
            if raw.parent.name in {"png", "svg"}:
                candidates.append(raw.parent.parent / "pdf" / f"{raw.stem}.pdf")
            if raw.parent.name == "figures":
                candidates.append(raw.parent / "pdf" / f"{raw.stem}.pdf")
    for key in ("tex_graphic", "path"):
        for raw in _raw_paths(key):
            if raw.suffix.lower() in {".png", ".jpg"}:
                candidates.append(raw)
            candidates.append(raw.with_suffix(".png"))
            if raw.parent.name == "pdf":
                candidates.append(raw.parent.parent / "png" / f"{raw.stem}.png")
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file() and path.suffix.lower() in {".pdf", ".png", ".jpg"}:
            return path
    return None


def _figure_block(
    figures: list[dict[str, Any]],
    *,
    english: bool = False,
    base_dir: Path | None = None,
) -> str:
    parts = []
    for index, item in enumerate(figures or [], start=1):
        path = _graphic_for_tex(item, base_dir=base_dir)
        if path is None or not path.is_file():
            continue
        caption = item.get("caption") or item.get("binding") or (f"Figure {index}" if english else f"图{index}")
        label = str(item.get("id") or f"fig{index}").replace("_", "")
        filename = path.name
        parts.append(
            "\\begin{figure}[htbp]\n\\centering\n"
            f"\\includegraphics[width=0.88\\textwidth,keepaspectratio]{{{filename}}}\n"
            f"\\caption{{{_escape_text(str(caption))}}}\n"
            f"\\label{{fig:{label}}}\n\\end{{figure}}"
        )
    return "\n\n".join(parts)


def _bib_block(literature: dict[str, Any] | None, *, english: bool = False) -> str:
    records = list((literature or {}).get("records") or [])
    if not records:
        if english:
            return (
                r"\begin{thebibliography}{99}" + "\n"
                r"\bibitem{placeholder} No newly verified DOI references were registered in this run; unverified references are not fabricated." + "\n"
                r"\end{thebibliography}"
            )
        return (
            r"\begin{thebibliography}{99}" + "\n"
            r"\bibitem{placeholder} 本次运行无新的已验证 DOI，不编造文献。" + "\n"
            r"\end{thebibliography}"
        )
    lines = [r"\begin{thebibliography}{99}"]
    for rec in records:
        ident = str(rec.get("id") or rec.get("citation_id") or "ref")
        doi = rec.get("citation_id") or rec.get("doi") or ""
        title = rec.get("title") or ""
        year = rec.get("year") or ""
        authors = rec.get("authors") or []
        author_s = ", ".join(str(item) for item in authors[:3]) if authors else "CrossRef"
        lines.append(
            r"\bibitem{" + _escape_text(ident) + "} "
            + _escape_text(f"{author_s}. {title} ({year}). DOI:{doi}.")
        )
    lines.append(r"\end{thebibliography}")
    return "\n".join(lines)
