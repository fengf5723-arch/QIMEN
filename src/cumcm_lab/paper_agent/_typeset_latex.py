"""Markdown-to-XeLaTeX typesetting using clean templates under qimen-typesetter."""
from __future__ import annotations

import re, shutil, subprocess, unicodedata
from pathlib import Path
from typing import Any

from ..core.io import sha256_file, write_json, write_text
from ..runtime.discovery import ensure_perl_on_process_path
from ..runtime.resources import bundle_resource
from ._common import (
    CIRCLED_NUMBERS, _EN_REF_HEADS, _EN_SUMMARY_HEADS, _EN_UNNUMBERED_PREFIXES,
    extract_memo_metadata, extract_title_abstract_keywords, is_english_memo_heading,
    is_english_mode, is_md_table, parse_bib_entries, split_markdown_blocks,
    split_md_table_row, split_top_level_sections, strip_heading_number, translate_heading_to_english,
)

UNICODE_MATH: tuple[tuple[str, str], ...] = (
    *CIRCLED_NUMBERS, ("Ω", r"$\Omega$"), ("ω", r"$\omega$"), ("ρ", r"$\rho$"), ("θ", r"$\theta$"), ("π", r"$\pi$"),
    ("×", r"$\times$"), ("∩", r"$\cap$"), ("∪", r"$\cup$"), ("∈", r"$\in$"), ("∉", r"$\notin$"), ("∅", r"$\emptyset$"),
    ("≤", r"$\le$"), ("≥", r"$\ge$"), ("≠", r"$\neq$"), ("≈", r"$\approx$"), ("⇔", r"$\Leftrightarrow$"),
    ("⇒", r"$\Rightarrow$"), ("→", r"$\rightarrow$"), ("←", r"$\leftarrow$"), ("±", r"$\pm$"), ("∞", r"$\infty$"),
    ("√", r"$\sqrt{\,}$"), ("°", r"$^{\circ}$"), ("·", r"$\cdot$"), ("—", "---"), ("–", "--"),
    ("“", "``"), ("”", "''"), ("‘", "`"), ("’", "'"),
    *((ch, f"$^{{{d}}}$") for ch, d in zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")),
    *((ch, f"$_{{{d}}}$") for ch, d in zip("₀₁₂₃₄₅₆₇₈₉", "0123456789")),
)
_ESC_MAP = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "~": r"\textasciitilde{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_", "^": r"\textasciicircum{}"}
_ESC_RE = re.compile(r"[\\{}$~&%#_^]")
_PROTECTED_RE = re.compile(r"(\\begin\{(?:lstlisting|verbatim|figure\*?|table\*?|longtable|equation\*?|align\*?|thebibliography)\}[\s\S]*?\\end\{(?:lstlisting|verbatim|figure\*?|table\*?|longtable|equation\*?|align\*?|thebibliography)\}|\\\[[\s\S]*?\\\]|\$[^$\n]+\$|\\texttt\{(?:[^{}]|\{[^{}]*\})*\})")
FATAL_WARNING_PATTERNS = (
    r"Missing character:", r"Font shape `[^']+' undefined", r"! (?:LaTeX|XeTeX|Package|Class) Error", r"Missing \$ inserted", r"Emergency stop", r"Fatal error",
    r"Overfull \\hbox \((?:[3-9]\d|[1-9]\d{2,})\.\d+pt", r"LaTeX Warning: There were undefined (?:references|citations)", r"LaTeX Warning: (?:Reference|Citation) `[^']+' on page \d+ undefined",
)
NONFATAL_PATTERNS = (r"Underfull \\hbox", r"Overfull \\hbox", r"Package hyperref Warning", r"LaTeX Warning: Label\(s\) may have changed")

def _escape_plain_chunk(part: str) -> str:
    chunk = _ESC_RE.sub(lambda m: _ESC_MAP[m.group(0)], part)
    for src, dst in UNICODE_MATH: chunk = chunk.replace(src, dst)
    return chunk

def escape_latex(text: str) -> str:
    raw = text or ""
    for s, d in CIRCLED_NUMBERS: raw = raw.replace(s, d)
    norm, out = unicodedata.normalize("NFC", raw).replace("\u00a0", " "), []
    for part in re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$|`[^`\n]+`|\*\*[^*\n]+\*\*)", norm):
        if not part: continue
        if part.startswith("$$") and part.endswith("$$") and len(part) >= 4: out.append(r"\[" + part[2:-2].strip() + r"\]")
        elif part.startswith("$") and part.endswith("$") and len(part) >= 2: out.append(part)
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2: out.append(r"\texttt{" + _escape_plain_chunk(part[1:-1]) + "}")
        elif part.startswith("**") and part.endswith("**") and len(part) >= 4: out.append(r"\textbf{" + escape_latex(part[2:-2]) + "}")
        else: out.append(_escape_plain_chunk(part))
    return "".join(out)

_escape_text = escape_latex

def wrap_latex_apmcm_memo(body_latex: str, meta: dict[str, str]) -> str:
    rd = str(meta.get("date") or r"\contestyear").strip()
    dt = r"\contestyear" if rd == r"\contestyear" else escape_latex(rd)
    return f"\\begin{{apmcmmemo}}{{{escape_latex(meta.get('to') or 'Decision Maker')}}}{{{escape_latex(meta.get('subject') or 'Recommendations')}}}{{{dt}}}\n{(body_latex or '').strip()}\n\\end{{apmcmmemo}}"

def _md_table_to_latex(block: str, caption: str, *, label: str | None = None, english: bool = False) -> str:
    rows = [split_md_table_row(ln) for ln in block.strip().splitlines() if ln.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", ln)]
    if not rows: return escape_latex(block)
    w = max(len(r) for r in rows); al = [r + [""] * (w - len(r)) for r in rows]
    body = [" & ".join(escape_latex(c) for c in al[0]) + r" \\", r"\midrule", *(" & ".join(escape_latex(c) for c in r) + r" \\" for r in al[1:])]
    title = re.sub(r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+(?:\.[0-9]+)*)(?:\s+|[：:、.\-—]\s*)", "", caption, count=1, flags=re.I).strip()
    cap = escape_latex(title) if (title and title.casefold() not in {"table", "表"}) else ("Summary Table" if english else "数据汇总表")
    col_spec = "l" + "c" * max(0, w - 1)
    tab = f"\\begin{{tabular}}{{{col_spec}}}\n\\toprule\n" + "\n".join(body) + "\n\\bottomrule\n\\end{tabular}"
    if w >= 6 or max((len("".join(r)) for r in al), default=0) > 48: tab = "\\resizebox{\\textwidth}{!}{%\n" + tab + "\n}"
    lbl_s = f"\\label{{{label}}}\n" if label else ""
    return f"\\begin{{table}}[htbp]\n\\centering\n\\small\n\\caption{{{cap}}}\n{lbl_s}{tab}\n\\end{{table}}"

def _resolve_img(raw_path: str, base_dir: Path | None, output_dir: Path | None) -> tuple[Path | None, str]:
    p = Path(raw_path.strip())
    cand = (p if p.is_absolute() else (base_dir / p)) if base_dir else p
    src = next((pr for pr in (cand.with_suffix(".pdf"), cand) if pr.is_file()), None)
    if src is not None and output_dir is not None:
        out_root = Path(output_dir).resolve()
        rel = Path("figures") / src.name if (p.is_absolute() or ".." in p.parts) else p.with_suffix(src.suffix)
        dest = (out_root / rel).resolve()
        if not dest.is_relative_to(out_root): rel, dest = Path("figures") / src.name, (out_root / "figures" / src.name).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest != src.resolve(): shutil.copy2(src, dest)
        return src, rel.as_posix()
    return src, p.as_posix()

def markdown_to_latex(text: str, *, base_dir: Path | None = None, output_dir: Path | None = None, numbered_headings: bool = False, doc_state: dict[str, Any] | None = None, english: bool = False) -> str:
    if not text: return ""
    chunks, pend, blocks, skip = [], "", split_markdown_blocks(text), -1
    for idx, blk in enumerate(blocks):
        if idx < skip: continue
        if re.match(r"^( {0,3})(`{3,}|~{3,})", blk):
            chunks.append("\\begin{lstlisting}\n" + "\n".join(blk.splitlines()[1:-1] if len(blk.splitlines()) >= 2 else []) + "\n\\end{lstlisting}"); continue
        raw = blk.strip()
        if not raw: continue
        if m_img := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw):
            cap, (src, tex_img) = m_img.group(1).strip(), _resolve_img(m_img.group(2), base_dir, output_dir)
            if src is not None or output_dir is None:
                cap_c = re.sub(r"^(?:图\s*[0-9]+(?:\.[0-9]+)*|(?:Figure|Fig\.?)\s*[0-9]+(?:\.[0-9]+)*)\s*[：:.\-—\s]*", "", cap, flags=re.I).strip() or cap
                flbl = ""
                if doc_state is not None:
                    doc_state["figure_count"] = int(doc_state.get("figure_count", 0)) + 1
                    mn, used = re.match(r"^(?:图|Figure|Fig\.?)\s*([0-9]+)", cap, re.I), doc_state.setdefault("fig_labels", set())
                    pref = f"fig:{mn.group(1)}" if mn else f"fig:{doc_state['figure_count']}"
                    lbl = pref if pref not in used else f"fig:{doc_state['figure_count']}"; used.add(lbl); flbl = f"\\label{{{lbl}}}\n"
                    cap_c = cap_c or (f"Figure {doc_state['figure_count']}" if english else f"图{doc_state['figure_count']}")
                cap_s = f"\\caption{{{escape_latex(cap_c)}}}\n" if cap_c else ""
                chunks.append(f"\\begin{{figure}}[htbp]\n\\centering\n\\includegraphics[width=0.88\\textwidth,keepaspectratio]{{{tex_img}}}\n{cap_s}{flbl}\\end{{figure}}")
            continue
        if raw.startswith("$$") and raw.endswith("$$"):
            eq = raw[2:-2].strip()
            if idx + 1 < len(blocks) and (m_eq := re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", blocks[idx + 1].strip())):
                eid = m_eq.group(1); chunks.append(f"\\begin{{equation}}\\label{{{eid}}}\\tag{{{escape_latex(eid)}}}\n{eq}\n\\end{{equation}}"); skip = idx + 2
            else: chunks.append(r"\[" + eq + r"\]")
            continue
        if "\n" not in raw and re.match(r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+)", raw, re.I) and idx + 1 < len(blocks) and is_md_table(blocks[idx + 1]):
            pend = raw; continue
        if is_md_table(raw):
            cap, pend, tlbl = (pend or ("Table" if english else "表")), "", None
            if doc_state is not None:
                doc_state["table_count"] = int(doc_state.get("table_count", 0)) + 1
                mn, used = re.match(r"^(?:表|Table)\s*([0-9]+)", cap, re.I), doc_state.setdefault("tab_labels", set())
                pref = f"tab:{mn.group(1)}" if mn else f"tab:{doc_state['table_count']}"
                tlbl = pref if pref not in used else f"tab:{doc_state['table_count']}"; used.add(tlbl)
            chunks.append(_md_table_to_latex(raw, cap, label=tlbl, english=english)); continue
        if raw.startswith(("### ", "#### ")):
            is_h3 = raw.startswith("### "); t_raw, _, rest = raw[4 if is_h3 else 5 :].partition("\n")
            has_n = bool(re.match(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.\s]+", t_raw.strip()))
            cmd = (r"\subsection{" if (has_n or numbered_headings) else r"\subsection*{") if is_h3 else (r"\subsubsection{" if (has_n or numbered_headings) else r"\paragraph{")
            chunks.append(cmd + escape_latex(strip_heading_number(t_raw)) + "}")
            if rest.strip(): chunks.append(markdown_to_latex(rest.strip(), base_dir=base_dir, output_dir=output_dir, numbered_headings=numbered_headings, doc_state=doc_state, english=english))
            continue
        ne = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if ne and all(ln.startswith(">") for ln in ne): chunks.append("\\par " + escape_latex("\n".join(re.sub(r"^>\s*", "", ln) for ln in ne)))
        elif ne and all(ln.startswith(("- ", "* ")) for ln in ne): chunks.append("\\begin{itemize}[leftmargin=1.8em]\n" + "\n".join(r"\item " + escape_latex(ln[2:]) for ln in ne) + "\n\\end{itemize}")
        elif ne and all(re.match(r"^\d+[.)、]\s+", ln) for ln in ne): chunks.append("\\begin{enumerate}[leftmargin=2.0em]\n" + "\n".join(r"\item " + escape_latex(re.sub(r"^\d+[.)、]\s+", "", ln)) for ln in ne) + "\n\\end{enumerate}")
        else: chunks.append("\\par " + escape_latex(raw))
    return "\n\n".join(chunks)

def link_latex_crossrefs(tex: str, *, tab_labels: set[str], fig_labels: set[str], bib_keys: set[str]) -> tuple[str, list[str]]:
    cited: list[str] = []
    def _rep_cite(m: re.Match[str]) -> str:
        keys: list[str] = []
        for tok in (t.strip() for t in re.split(r"[,，、]\s*", m.group(1).strip()) if t.strip()):
            if re.fullmatch(r"\d+", tok): keys.append(f"ref{tok}")
            elif (mr := re.fullmatch(r"(\d+)\s*[-–—~～]+\s*(\d+)", tok)) and int(mr.group(1)) <= int(mr.group(2)) <= int(mr.group(1)) + 20:
                keys.extend(f"ref{k}" for k in range(int(mr.group(1)), int(mr.group(2)) + 1))
            else: return m.group(0)
        if keys and all(k in bib_keys for k in keys):
            cited.extend(k for k in keys if k not in cited); return f"\\cite{{{','.join(keys)}}}"
        return m.group(0)
    parts = _PROTECTED_RE.split(tex)
    for i in range(0, len(parts), 2):
        s = parts[i]
        if tab_labels:
            s = re.sub(r"(?<!\\ref\{)表\s*(\d+)(?![0-9.])", lambda m: f"表~\\ref{{tab:{m.group(1)}}}" if f"tab:{m.group(1)}" in tab_labels else m.group(0), s)
            s = re.sub(r"(?<!\\ref\{)\bTable\s*(\d+)(?![0-9.])", lambda m: f"Table~\\ref{{tab:{m.group(1)}}}" if f"tab:{m.group(1)}" in tab_labels else m.group(0), s)
        if fig_labels:
            s = re.sub(r"(?<!\\ref\{)图\s*(\d+)(?![0-9.])", lambda m: f"图~\\ref{{fig:{m.group(1)}}}" if f"fig:{m.group(1)}" in fig_labels else m.group(0), s)
            s = re.sub(r"(?<!\\ref\{)\b(?:Figure|Fig\.)\s*(\d+)(?![0-9.])", lambda m: f"Figure~\\ref{{fig:{m.group(1)}}}" if f"fig:{m.group(1)}" in fig_labels else m.group(0), s)
        if bib_keys: s = re.sub(r"(?<!\\cite)(?<!\\bibitem)(?<!\\includegraphics)\[([^\[\]\n]{1,40})\]", _rep_cite, s)
        parts[i] = s
    return "".join(parts), cited

def parse_typesetting_log(log_text: str) -> dict[str, Any]:
    fatal = [ln.strip()[:240] for ln in log_text.splitlines() if any(re.search(p, ln) for p in FATAL_WARNING_PATTERNS)]
    nonfatal = [ln.strip()[:240] for ln in log_text.splitlines() if not any(re.search(p, ln) for p in FATAL_WARNING_PATTERNS) and any(re.search(p, ln) for p in NONFATAL_PATTERNS)]
    m_pg = re.search(r"Output written on .*?\((\d+) pages?", log_text)
    return {"fatal_warnings": fatal, "nonfatal_warnings": nonfatal[:80], "fatal_count": len(fatal), "nonfatal_count": len(nonfatal), "total_page_count": int(m_pg.group(1)) if m_pg else None}

def compile_latex_pdf(tex_path: Path, output_dir: Path | None = None, *, timeout: int = 120) -> dict[str, Any]:
    tex_p, out_d = Path(tex_path).resolve(), Path(output_dir or Path(tex_path).parent).resolve()
    ensure_perl_on_process_path()
    xe, lmk, perl = shutil.which("xelatex"), shutil.which("latexmk"), shutil.which("perl")
    if lmk and perl: cmd, backend, passes = [lmk, "-xelatex", "-interaction=nonstopmode", "-halt-on-error", tex_p.name], "latexmk-xelatex", 1
    elif xe: cmd, backend, passes = [xe, "-interaction=nonstopmode", "-halt-on-error", tex_p.name], "xelatex", 2
    else: return {"status": "UNAVAILABLE", "ok": False, "backend": None, "path": None}
    rc = -1
    for _ in range(passes):
        rc = subprocess.run(cmd, cwd=out_d, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False).returncode
        if rc != 0: break
    pdf, log_p = out_d / tex_p.with_suffix(".pdf").name, out_d / tex_p.with_suffix(".log").name
    parsed = parse_typesetting_log(log_p.read_text(encoding="utf-8", errors="replace") if log_p.is_file() else "")
    pdf_ok = rc == 0 and pdf.is_file() and pdf.stat().st_size > 0
    rep = {"status": "SUCCESS" if (pdf_ok and parsed["fatal_count"] == 0) else ("COMPILED_WITH_FATAL_WARNINGS" if pdf_ok else "ERROR"),
           "ok": pdf_ok and parsed["fatal_count"] == 0, "backend": backend, "path": str(pdf) if pdf_ok else None,
           "sha256": sha256_file(pdf) if pdf_ok else None, "TYPESETTING_FATAL_WARNINGS": parsed["fatal_count"], "warnings": parsed}
    write_json(out_d / "typesetter-report.json", rep)
    return rep

def _prepare_preamble(template: str, *, english: bool, extra_dir: Path | None = None) -> str:
    pre = template.split(r"\begin{document}", 1)[0]
    if not english:
        pre = pre.replace(r"\setCJKmainfont{SimSun}", r"\setCJKmainfont{SimSun}[AutoFakeBold=2.5]").replace(r"\setCJKsansfont{SimHei}", r"\setCJKsansfont{SimHei}[AutoFakeBold=2.5]").replace(r"\heiti\bfseries", r"\heiti")
    return pre + "\n\\widowpenalty=10000\n\\clubpenalty=10000\n\\emergencystretch=3em\n" + r"\graphicspath{{./}{../figures/}{./figures/}" + (f"{{{extra_dir.resolve().as_posix()}/}}" if extra_dir else "") + "}\n"

def export_markdown_to_latex(md_path: Path | str, output_dir: Path | str | None = None, *, contest: str = "cumcm", team_number: str = "T0000", problem_code: str = "A", language: str | None = None, contest_year: str = "2026", latex_template: Path | str | None = None, compile_pdf: bool = False) -> dict[str, Any]:
    md_p, out_d = Path(md_path), Path(output_dir) if output_dir else Path(md_path).parent
    out_d.mkdir(parents=True, exist_ok=True)
    english = is_english_mode(contest=contest, language=language)
    eff_team = "APMCM0000" if (english and team_number in {"T0000", "MC0000"}) else team_number
    pre_md, secs = split_top_level_sections(md_p.read_text(encoding="utf-8"))
    title, abs_md, kws = extract_title_abstract_keywords(pre_md, secs, fallback_title=md_p.stem, english=english)
    kw_str = ("; " if english else "；").join(kws)
    state: dict[str, Any] = {"table_count": 0, "figure_count": 0, "tab_labels": set(), "fig_labels": set()}
    pre_bib, post_bib, bib_entries, seen_bib = [], [], [], False
    for raw_h, content in secs:
        ch = translate_heading_to_english(strip_heading_number(raw_h)) if english else strip_heading_number(raw_h); low = ch.casefold()
        if (low in _EN_SUMMARY_HEADS) if english else (ch == "摘要"): continue
        if (low in _EN_REF_HEADS) if english else (ch == "参考文献"): seen_bib, bib_entries = True, parse_bib_entries(content); continue
        tgt, unnum = (post_bib if seen_bib else pre_bib), (low.startswith(_EN_UNNUMBERED_PREFIXES) if english else ch.startswith(("附录", "AI", "人工智能")))
        is_app = low.startswith(("appendix", "appendices")) if english else ch.startswith("附录")
        tgt.append(((r"\clearpage" + "\n") if is_app else "") + (f"\\section*{{{escape_latex(ch)}}}\n\\addcontentsline{{toc}}{{section}}{{{escape_latex(ch)}}}" if unnum else f"\\section{{{escape_latex(ch)}}}"))
        memo_meta, sec_md = extract_memo_metadata(content, heading=ch, default_date=r"\contestyear") if (english and is_english_memo_heading(ch)) else (None, content)
        rendered = markdown_to_latex(sec_md, base_dir=md_p.parent, output_dir=out_d, doc_state=None if is_app else state, english=english)
        tgt.append(wrap_latex_apmcm_memo(rendered, memo_meta) if memo_meta else rendered)
    bkeys = {k for k, _ in bib_entries}
    linked_pre, cited = link_latex_crossrefs("\n\n".join(pre_bib), tab_labels=state["tab_labels"], fig_labels=state["fig_labels"], bib_keys=bkeys)
    linked_post = link_latex_crossrefs("\n\n".join(post_bib), tab_labels=state["tab_labels"], fig_labels=state["fig_labels"], bib_keys=bkeys)[0] if post_bib else ""
    bib_tex = ("\\begin{thebibliography}{99}\n" + "\n".join(f"\\bibitem{{{k}}} {escape_latex(' '.join(dict(bib_entries)[k]))}" for k in ([k for k in cited if k in bkeys] + [k for k, _ in bib_entries if k not in set(cited)])) + "\n\\end{thebibliography}") if bib_entries else ""
    abs_tex, extra_dir = markdown_to_latex(abs_md, base_dir=md_p.parent, output_dir=out_d, english=english), (md_p.parent if md_p.parent.resolve() != out_d.resolve() else None)
    if latex_template is not None:
        tpl = Path(latex_template).read_text(encoding="utf-8")
        body_all = "\n\n".join(p for p in (linked_pre, bib_tex, linked_post) if p)
        tex_doc = (tpl.replace("{{TITLE}}", escape_latex(title)).replace("{{ABSTRACT}}", abs_tex).replace("{{KEYWORDS}}", escape_latex(kw_str)).replace("{{BODY}}", body_all)) if ("{{TITLE}}" in tpl and "{{BODY}}" in tpl) else (_prepare_preamble(tpl, english=english, extra_dir=extra_dir) + "\\begin{document}\n\\title{" + escape_latex(title) + "}\\date{}\\maketitle\n" + "\n\n".join(p for p in (abs_tex, body_all) if p) + "\n\\end{document}\n")
    else:
        tpl_dir = bundle_resource(".agents", "skills", "qimen-typesetter", "assets", "templates")
        if english:
            tpl = (tpl_dir / "apmcm.tex").read_text(encoding="utf-8"); pre = _prepare_preamble(tpl, english=True, extra_dir=extra_dir)
            cname = "MCM/ICM" if "mcm" in contest.casefold() and "apmcm" not in contest.casefold() else "APMCM"
            for m, v in (("contestyear", contest_year), ("contestname", cname), ("problemchosen", problem_code.upper() or "A"), ("teamcontrolnumber", eff_team), ("papertitle", title), ("paperkeywords", kw_str)):
                pre = re.sub(r"(\\(?:new|renew|provide)command\{\\" + m + r"\}\{)[^\n]*\}", lambda mt, val=v: mt.group(1) + escape_latex(str(val)) + "}", pre)
            front = re.sub(r"(?s)(\{\\sectiontitlefont Summary\\par\}\s*\\end\{center\}\s*\\vspace\{0\.2em\}\s*).*?(\s*\\vspace\{0\.8em\}\s*\\noindent\{\\keywordfont Keywords:\})", lambda mt: mt.group(1) + (abs_tex or "Summary pending.") + "\n" + mt.group(2), tpl.split(r"\begin{document}", 1)[1].split(r"\label{body:start}", 1)[0], count=1)
            tail = "\n\n".join(p for p in (bib_tex, linked_post) if p)
            tex_doc = pre + r"\begin{document}" + front + "\\label{body:start}\n" + linked_pre + "\n\\label{body:end}" + (("\n\n" + tail) if tail else "") + "\n\\end{document}\n"
        elif "mathorcup" in contest.casefold().replace(" ", ""):
            tpl = (tpl_dir / "mathorcup.tex").read_text(encoding="utf-8"); pre = _prepare_preamble(tpl, english=False, extra_dir=extra_dir)
            for m, v in (("teamnumber", eff_team), ("papertrack", problem_code.upper() or "A"), ("papertitle", title), ("paperkeywords", kw_str)):
                pre = re.sub(r"(\\(?:new|renew|provide)command\{\\" + m + r"\}\{)[^\n]*\}", lambda mt, val=v: mt.group(1) + escape_latex(str(val)) + "}", pre)
            front = re.sub(r"(?s)(\\end\{center\}\s*).*?(\s*\\vspace\{1em\}\s*\\noindent 关键词：)", lambda mt: mt.group(1) + abs_tex + "\n" + mt.group(2), tpl.split(r"\begin{document}", 1)[1].split(r"\section{问题重述}", 1)[0], count=1)
            shutil.copy2(tpl_dir / "qimen-paper.sty", out_d / "qimen-paper.sty")
            tex_doc = pre + r"\begin{document}" + front + "\\label{body:start}\n" + "\n\n".join(p for p in (linked_pre, bib_tex, linked_post) if p) + "\n\\label{body:end}\n\\end{document}\n"
        else:
            tpl = (tpl_dir / "main.tex").read_text(encoding="utf-8"); pre = _prepare_preamble(tpl, english=False, extra_dir=extra_dir)
            tex_doc = pre + "\\begin{document}\n\\begin{center}{\\titlefont " + escape_latex(title) + "\\par}\\end{center}\n\\begin{center}{\\sectiontitlefont 摘要}\\end{center}\n\\bodyfont\n" + abs_tex + "\n\\par {\\keywordfont 关键词：} " + escape_latex(kw_str) + "\\newpage\\label{body:start}\n" + "\n\n".join(p for p in (linked_pre, bib_tex, linked_post) if p) + "\n\\label{body:end}\n\\end{document}\n"
    tex_p = write_text(out_d / f"{md_p.stem}.tex", tex_doc)
    res: dict[str, Any] = {"status": "SUCCESS", "tex": str(tex_p), "sha256": sha256_file(tex_p), "pdf": None, "english": english}
    if compile_pdf:
        comp = compile_latex_pdf(tex_p, out_d); res["compile_report"], res["pdf"] = comp, comp.get("path")
    return res
