"""Final LaTeX/PDF checks with dynamic contest rule profiles."""
from __future__ import annotations

import argparse, json, re, subprocess, sys
from pathlib import Path
from typing import Any

if __package__:
    from .contest_profiles import CONTEST_PROFILES, ContestProfile, detect_contest_from_tex, get_contest_profile, has_placeholder_team_token, normalize_contest_name, resolve_contest_profile
else:
    import importlib.util as _ilu
    _s = _ilu.spec_from_file_location("contest_profiles", Path(__file__).resolve().with_name("contest_profiles.py"))
    _m = _ilu.module_from_spec(_s); sys.modules[_s.name] = _m; _s.loader.exec_module(_m)  # type: ignore[union-attr]
    CONTEST_PROFILES, ContestProfile, detect_contest_from_tex, get_contest_profile, has_placeholder_team_token, normalize_contest_name, resolve_contest_profile = (
        _m.CONTEST_PROFILES, _m.ContestProfile, _m.detect_contest_from_tex, _m.get_contest_profile, _m.has_placeholder_team_token, _m.normalize_contest_name, _m.resolve_contest_profile,
    )

_CLEAN_RE = re.compile(r"\\begin\{(?:verbatim|lstlisting|minted)\*?\}|\\verb\*?(?![A-Za-z])|\\(?:url|href)(?=\s*\{)|\\+%|%")
_VERB_RE = re.compile(r"\\begin\{(?:verbatim|lstlisting|minted)\*?\}|\\verb\*?(?![A-Za-z])")
_TEX_INC_RE = re.compile(r"\\(?:(?:input|include)\s*\{([^}]+)\}|input[ \t]+([^\s\\%{}]+))")
_GPATH_RE = re.compile(r"\\graphicspath\s*\{((?:\s*\{[^{}]+\}\s*)+)\}")
_GINC_RE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_BIB_RES_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_CLS_RE = re.compile(r"\\(?:documentclass|LoadClass(?:WithOptions)?)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_PKG_RE = re.compile(r"\\(?:usepackage|RequirePackage(?:WithOptions)?)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_FLS_IGNORE = frozenset({".aux", ".toc", ".out", ".bbl", ".blg", ".log", ".fls", ".fdb_latexmk", ".lof", ".lot", ".nav", ".snm", ".vrb", ".idx", ".ilg", ".ind", ".bcf", ".run.xml"})
_GRAPHIC_EXTS, _HANG_PUNCT, _HANG_ALLOW_PT = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg"), set("，。、；：！？．·,.;:!?)]}"), 13
_BOOK_M_RE, _BOOK_ID_STRIP_RE = re.compile(r"(?:\{\[M\]\}|\[M\])"), re.compile(r"\b(?:ISBN|ISSN|DOI)\s*[:：]?\s*[0-9A-Za-z./-]+", re.I)
_BOOK_PAGE_RE = re.compile(r"(?:\b(?:pp\.?|p\.)(?:\s|~|\\[\s,;:])*\d+(?:\s*(?:--|-|–|—)\s*\d+)?|\bpages?(?:\s|~|\\[\s,;:])+\d+(?:\s*(?:--|-|–|—)\s*\d+)?|(?:19|20)\d{2}\s*[:：]\s*\d+(?:\s*(?:--|-|–|—)\s*\d+)?|[:：]\s*\d+\s*(?:--|-|–|—)\s*\d+|第\s*\d+(?:\s*(?:--|-|–|—)\s*\d+)?\s*页|\d+(?:\s*(?:--|-|–|—)\s*\d+)?\s*页)", re.I)
_PAGE_NUMBER, _CJK_RE = re.compile(r"^\d{1,3}$"), re.compile(r"[\u4e00-\u9fff]+")
_ID_LEAK_RE = re.compile(r"(?im)^\s*(?:student\s*names?|team\s*members?|advisor|coach|instructor|supervisor|mentor|school\s*name|university\s*name|institution|college|department|author|prepared\s+by|submitted\s+by)\s*[:：]|(?:参赛队员|队员姓名|指导教师|所在学校|姓名\s*[:：])")
_BODY_HDG_RE, _REFS_RE = re.compile(r"(?im)^\s*1\.?\s+(?:introduction|problem\s+restatement|background)\b"), re.compile(r"(?im)^\s*(?:\d+\.?\s*)?(?:references|bibliography)\s*$")
_REC_HDG_RE = re.compile(r"^(?:(?:policy|executive|decision)\s+memo(?:randum)?(?:\b|[:\s\-—].*)|memorandum(?:\b|[:\s\-—].*)|policy\s+letter(?:\b|[:\s\-—].*)|(?:open\s+)?letter\s+to\b.*|(?:management|policy|operational|actionable)\s+recommendations?(?:\b|[:\s\-—].*)|(?:政策|管理|决策|行动|运营|实施)建议.*|(?:政策|决策|执行|管理)?备忘录.*|建议书.*|(?:给|致).{1,24}的(?:一封)?(?:建议|公开)?信.*|一封(?:建议|公开)?信.*)$", re.I)
_HOLLOW_RE = re.compile(r"\breturned\s+by\s+(?:the\s+)?(?:function|solver|script|program|code|routine|algorithm|[a-z_][a-z0-9_]*\s*\(\s*\)|solve\b)|\b(?:output|return\s+value|result)\s+(?:of|from)\s+(?:the\s+)?(?:function|script|program|code|[a-z_][a-z0-9_]*\s*\(\s*\))|\b(?:see|refer\s+to)\s+(?:the\s+)?(?:program|code|script|console|terminal|function)\s+output\b|(?:参见|见|详见|查阅|参考).{0,6}(?:程序|代码|脚本|函数|终端|控制台).{0,4}(?:输出|返回值|运行结果)", re.I)
_QUANT_RE = re.compile(r"(?<![A-Za-z0-9_])([+-])?(\d+(?:,\d{3})*(?:\.\d+)?)(%)?(?![A-Za-z0-9_])")
_MANIFEST_META = frozenset({"schema_version", "manifest_version", "version", "seed", "random_state", "timestamp", "created_at", "updated_at"})
_MANIFEST_SKIP = frozenset({"sidecar_artifacts", "change_log"})
_HDR_RE = re.compile(r"^(?:(?:team\s*#\S+\s+)?page\s+\d+(?:\s+of\s+\d+)?|team\s*#\S+|control\s+number\s*[:：]?\s*\S+|\d{1,3})$", re.I)
_TOC_BANNER_RE = re.compile(r"^(?:(?:team\s*#\S+\s+)?page\s+\d+(?:\s+of\s+\d+)?|team\s*#\S+|control\s+number\s*[:：]?\s*\S+)$", re.I)
_SEC1_RE = re.compile(r"(?im)^\s*(?:1\.?\s+(?:introduction|problem\s+restatement|background|问题重述|问题背景)\b|一、\s*问题)")
_CONTENTS_RE = re.compile(r"^(?:table\s+of\s+contents|contents|directory|目\s*录)$", re.I)
_APP_HDG_RE = re.compile(r"^(?:(?:\d+\.?\s+)?(?:appendices|appendix)(?:\b.*)?|(?:[一二三四五六七八九十]+[、.\s]+|\d+\.?\s+)?附录(?:\s*[A-Za-z0-9一二三四五六七八九十]+)?(?:\s*[:：.\-—].*)?)$", re.I)
_APP_PROSE_RE = re.compile(r"^appendix(?:\s+[A-Za-z0-9]+)?\s+(?:shows|presents|contains|lists|provides|reports|gives|summarizes|details|includes|demonstrates|illustrates|describes|is|are|was|were|has|have|can|will|further)\b", re.I)
_TOC_CORE = r"(?:\d+(?:\.\d+)*\.?\s+\S.{0,80}|[一二三四五六七八九十]+[、.\s]+\S.{0,60}|(?:references|bibliography|appendices|appendix(?:\s+[A-Za-z0-9]+)?(?:\s*[:：.\-—].{0,60})?|ai\s+usage\s+declaration|report\s+on\s+use\s+of\s+ai|policy\s+memo(?:randum)?|memorandum|参考文献|附录(?:.{0,40})?))"
_TOC_NUM_RE, _TOC_SPLIT_RE, _APP_TOC_RE = re.compile(rf"^{_TOC_CORE}\s+\d{{1,3}}$", re.I), re.compile(rf"^{_TOC_CORE}$", re.I), re.compile(r"^(?:\d+\.?\s+)?appendices\s+\d{1,3}$", re.I)

def _bslashes(text: str, idx: int) -> int:
    c = 0
    while idx - 1 - c >= 0 and text[idx - 1 - c] == "\\": c += 1
    return c

def _scan_braces(text: str, i: int) -> int:
    depth, n = 0, len(text)
    while i < n:
        if text[i] == "\\": i += 2; continue
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0: return i
        i += 1
    return n - 1

def _verb_end(text: str, e: int, tok: str) -> int:
    n = len(text)
    if tok.startswith(r"\begin{"):
        mk = f"\\end{{{tok[7:-1]}}}"; ci = text.find(mk, e)
        return n if ci == -1 else ci + len(mk)
    if e >= n or text[e] == "\n": return e
    nl = text.find("\n", e + 1); ci = text.find(text[e], e + 1, n if nl == -1 else nl)
    return (e + 1) if ci == -1 else (ci + 1)

def clean_tex(text: str) -> str:
    if "%" not in text: return text
    out, pos, n = [], 0, len(text)
    while pos < n and (m := _CLEAN_RE.search(text, pos)):
        s, e, tok = m.start(), m.end(), m.group(0)
        if tok.startswith((r"\begin{", r"\verb")): nxt = e if _bslashes(text, s) % 2 else _verb_end(text, e, tok)
        elif tok in (r"\url", r"\href"):
            bi = -1 if _bslashes(text, s) % 2 else text.find("{", e)
            nxt = e if bi == -1 else _scan_braces(text, bi) + 1
        elif tok.endswith("%") and (len(tok) - 1) % 2 == 0:
            out.append(text[pos : e - 1]); pos = text.find("\n", e)
            if pos == -1: return "".join(out)
            continue
        else: nxt = e
        out.append(text[pos:nxt]); pos = nxt
    out.append(text[pos:])
    return "".join(out)

def _iter_verb_spans(text: str):
    pos, n = 0, len(text)
    while pos < n and (m := _VERB_RE.search(text, pos)):
        s, e, tok = m.start(), m.end(), m.group(0)
        if _bslashes(text, s) % 2: pos = e; continue
        end = _verb_end(text, e, tok); yield s, end; pos = end

def _sub_no_verb(pat: re.Pattern[str], repl, text: str) -> str:
    out, pos = [], 0
    for s, e in _iter_verb_spans(text): out.append(pat.sub(repl, text[pos:s])); out.append(text[s:e]); pos = e
    out.append(pat.sub(repl, text[pos:]))
    return "".join(out)

def _mask_verb(text: str) -> str:
    out, pos = [], 0
    for s, e in _iter_verb_spans(text): out.append(text[pos:s]); out.append(" " * (e - s)); pos = e
    out.append(text[pos:])
    return "".join(out)

def _resolve_child(cur: Path, raw: str, root: Path) -> Path:
    c = Path(raw.strip())
    c = c if c.suffix else Path(f"{raw.strip()}.tex")
    return c if c.is_absolute() else ((root / c) if (root / c).is_file() else (cur.parent / c))

def read_tex(path: Path, seen: set[Path] | None = None, *, _root_dir: Path | None = None) -> str:
    seen, path = (set() if seen is None else seen), path.resolve()
    root = path.parent if _root_dir is None else _root_dir
    if path in seen: raise ValueError(f"循环引用：{path}")
    seen.add(path)
    txt = _sub_no_verb(_TEX_INC_RE, lambda m: read_tex(_resolve_child(path, m.group(1) or m.group(2), root), seen, _root_dir=root), clean_tex(path.read_text(encoding="utf-8-sig")))
    seen.remove(path)
    return txt

def collect_tex_dependencies(tex: Path, *, exclude: set[Path] | None = None, include_dir_siblings: bool = False) -> set[Path]:
    rtex = Path(tex).resolve()
    rdir, exc, deps = rtex.parent, {p.resolve() for p in (exclude or set())}, set()
    if rtex.is_file() and rtex not in exc: deps.add(rtex)
    if include_dir_siblings and rdir.is_dir():
        deps.update(e.resolve() for e in rdir.iterdir() if e.is_file() and e.suffix.lower() in (".tex", ".bib", ".sty", ".cls") and e.resolve() not in exc)
    if (fls := rtex.with_suffix(".fls")).is_file():
        scope, pwd = (rdir.parent if rdir.name.lower() == "paper" else rdir), rdir
        try:
            for ln in fls.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("PWD ") and ln[4:].strip(): pwd = Path(ln[4:].strip()).resolve()
                elif ln.startswith("INPUT ") and (tok := ln[6:].strip()):
                    c = Path(tok)
                    res = c.resolve() if c.is_absolute() else ((pwd / c).resolve() if (pwd / c).is_file() else (rdir / c).resolve())
                    if res.is_file() and (res.is_relative_to(scope) or (rtex.is_relative_to(pwd) and res.is_relative_to(pwd))) and res.suffix.lower() not in _FLS_IGNORE and res not in exc:
                        deps.add(res)
        except OSError: pass
    vis, gdirs, grefs, brefs = set(), [], [], []
    def _walk(cur: Path) -> None:
        res = cur.resolve()
        if res in vis or not res.is_file(): return
        vis.add(res)
        if res not in exc: deps.add(res)
        try: cl = _mask_verb(clean_tex(res.read_text(encoding="utf-8-sig", errors="replace")))
        except OSError: return
        for m in _GPATH_RE.finditer(cl):
            for sub in re.findall(r"\{([^{}]+)\}", m.group(1)):
                d = Path(sub.strip()) if Path(sub.strip()).is_absolute() else (rdir / sub.strip())
                if d.is_dir() and d not in gdirs: gdirs.append(d)
        grefs.extend((res, m.group(1).strip()) for m in _GINC_RE.finditer(cl))
        brefs.extend((res, i.strip()) for m in _BIB_RES_RE.finditer(cl) for i in m.group(1).split(",") if i.strip())
        for raw, ext in [*((m.group(1).strip(), ".cls") for m in _CLS_RE.finditer(cl)), *((i.strip(), ".sty") for m in _PKG_RE.finditer(cl) for i in m.group(1).split(","))]:
            if not raw: continue
            sc = Path(raw) if Path(raw).suffix else Path(f"{raw}{ext}")
            if hit := next((b.resolve() for b in ([sc] if sc.is_absolute() else [rdir / sc, res.parent / sc]) if b.is_file()), None): _walk(hit)
        for m in _TEX_INC_RE.finditer(cl):
            if (ch := _resolve_child(res, m.group(1) or m.group(2), rdir)).is_file(): _walk(ch)
    _walk(rtex)
    for sf, rb in brefs:
        bc = Path(rb) if Path(rb).suffix else Path(f"{rb}.bib")
        if (hit := next((c.resolve() for c in ([bc] if bc.is_absolute() else [rdir / bc, sf.parent / bc]) if c.is_file()), None)) and hit not in exc: deps.add(hit)
    for sf, ri in grefs:
        if not (ci := ri.strip().strip("{}")): continue
        ip, sdirs = Path(ci), [rdir, sf.parent, *gdirs]
        for ext in _GRAPHIC_EXTS:
            cr = ip if (ext == "" or ip.suffix) else Path(f"{ci}{ext}")
            if hit := next((c.resolve() for c in ([cr] if cr.is_absolute() else [d / cr for d in sdirs]) if c.is_file()), None):
                if hit not in exc: deps.add(hit)
                break
    return deps

def body_tex(text: str) -> str:
    return re.split(r"\\(?:appendix\b|qmappendix\b|section\*?\{(?:附录[^}]*|Append(?:ix|ices)[^}]*|AI\s+Usage[^}]*|Report\s+on\s+Use\s+of\s+AI[^}]*)\}|bibliography\{|begin\{thebibliography\})", text.split(r"\begin{document}", 1)[-1], flags=re.I)[0]

def check_source(text: str) -> list[str]:
    body = body_tex(clean_tex(text))
    floats = list(re.finditer(r"\\begin\{(figure\*?|table\*?|longtable)\}(.*?)\\end\{\1\}", body, re.S))
    prose = body
    for m in reversed(floats): prose = prose[: m.start()] + prose[m.end() :]
    refs, errors = set(re.findall(r"\\ref\*?\{([^}]+)\}", prose)), []
    for m in floats:
        if not re.search(r"\\ContinuedFloat\b", m[2]):
            lbs = re.findall(r"\\label\{([^}]+)\}", m[2])
            if not any(lb in refs for lb in lbs): errors.append(f"图表未在正文用 \\ref 引用：{lbs or m[1]}")
    if re.search(r"(?:work|results|code|data)/|[\w\\.-]+\.(?:json|csv|xlsx|py|m|tex|md)\b", re.sub(r"\\includegraphics(?:\[[^]]*\])?\{[^}]*\}", "", body)):
        errors.append("正文含文件路径或代码文件名，请移至附录")
    return errors

def check_log(log: str) -> list[str]:
    errs = [f"Overfull hbox {s}pt" for s in re.findall(r"Overfull\s+\\hbox\s*\(([\d.]+)pt too wide\)", log) if float(s) > 1]
    if re.search(r"(?:Citation|Reference)[\s\S]{0,250}?undefined|undefined (?:references|citations)|Label\(s\) may have changed|multiply defined", log, re.I): errs.append("引用或标签未解决（或需再次编译）")
    if re.search(r"^!|Missing character:|Emergency stop|Fatal error", log, re.M): errs.append("编译错误或缺字")
    if not re.search(r"Output written on .*\.(?:pdf|xdv)", log): errs.append("日志未确认 PDF 编译完成")
    return errs

def _load_pymupdf():
    if __package__:
        from .core.optional_deps import load_pymupdf
        return load_pymupdf(required=True)
    here, saved = Path(__file__).resolve().parent, list(sys.path)
    sys.path[:] = [e for e in sys.path if not (e and Path(e).resolve() == here)]
    if "cumcm_lab/statistics" in str(getattr(sys.modules.get("statistics"), "__file__", "") or "").replace("\\", "/"): del sys.modules["statistics"]
    try:
        try: import pymupdf; return pymupdf
        except ImportError: import fitz; return fitz
    finally: sys.path[:] = saved

def _overflow_word(x1: float, text: str, limit: float) -> bool:
    return x1 > limit + 1 and not ((st := text.rstrip()) and st[-1] in _HANG_PUNCT and x1 <= limit + _HANG_ALLOW_PT)

def _normalize_contest_name(contest: str | None) -> str | None: return normalize_contest_name(contest, default=None)
def _is_apmcm(text: str, path: Path | None = None) -> bool: return detect_contest_from_tex(text, path) == "apmcm"

def _extract_apmcm_cid(text: str) -> str | None:
    ph = {t.upper() for t in CONTEST_PROFILES["apmcm"].placeholder_team_tokens}
    for pat in (r"\\(?:new|renew|provide)command\{\\(?:teamcontrolnumber|baominghao)\}\{(?!\s*\})([^}]+)\}", r"\\(?:teamcontrolnumber|baominghao)\{(?!\s*\})([^}]+)\}"):
        if (m := re.search(pat, text)) and (v := m.group(1).strip()) and v.upper() not in ph: return v
    return None

def _has_valid_apmcm_control_number(text: str) -> bool: return not has_placeholder_team_token(text, "apmcm") and _extract_apmcm_cid(text) is not None
def _has_apmcm_problem_choice(text: str) -> bool: return bool(re.search(r"\\(?:(?:new|renew|provide)command\{\\)?(?:problemchosen|problemchoice|tihao)\}?\{(?!\s*\})[^}]+\}", text))

def _bibliography_text(tex: Path, source: str, pdf: Path | None = None) -> str:
    cands = [tex.with_suffix(".bbl"), *([pdf.resolve().with_suffix(".bbl")] if pdf and pdf.resolve().with_suffix(".bbl") != tex.with_suffix(".bbl") else [])]
    for bp in cands:
        if bp.is_file() and re.search(r"\\bibitem\b", bbl := bp.read_text(encoding="utf-8-sig")): return bbl
    if re.search(r"\\begin\{thebibliography\}", source): return source
    for bp in cands:
        if bp.is_file(): return bp.read_text(encoding="utf-8-sig")
    raise OSError(f"缺少参考文献：{cands[0].name}")

def _cite_order(source: str) -> list[str]:
    return list(dict.fromkeys(k.strip() for g in re.findall(r"\\cite(?:\[[^]]*\])*\{([^}]+)\}", body_tex(source)) for k in g.split(",") if k.strip()))

def _book_page_errors(source: str, bib: str, *, contest: str | None = None, path: Path | None = None, profile: ContestProfile | None = None) -> list[str]:
    prof = profile or get_contest_profile(_normalize_contest_name(contest) or detect_contest_from_tex(source, path))
    pol = prof.book_page_policy if prof else "publisher_cite_page"
    if pol == "none": return []
    cites, errs = re.findall(r"\\cite(\[[^]]*\])?\{([^}]+)\}", body_tex(source)), []
    for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}(.*?)(?=\\bibitem|\\end\{thebibliography\}|\Z)", bib, re.S):
        key, entry = m.group(1), m.group(2)
        paged = any(key in [n.strip() for n in ks.split(",")] and opt and re.search(r"页|p{1,2}\.", opt, re.I) for opt, ks in cites)
        if pol == "apmcm_m_marker":
            if _BOOK_M_RE.search(entry) and not (paged or _BOOK_PAGE_RE.search(_BOOK_ID_STRIP_RE.sub(" ", entry))):
                errs.append(f"APMCM book reference [M] '{key}' is missing page number/range (e.g., pp. 12-45 or : 12-45)")
        elif ("出版社" in entry or "出版地" in entry) and not paged: errs.append(f"书籍 {key} 的正文引用须注明页码")
    return errs

def _reference_errors(source: str, bib: str, *, path: Path | None = None, contest: str | None = None, profile: ContestProfile | None = None) -> list[str]:
    entries, order, errs = re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", bib), _cite_order(source), []
    if not set(entries) <= set(order): errs.append("参考文献须在正文用 \\cite 引用；真实性另需核验来源")
    if entries != [k for k in order if k in set(entries)]: errs.append("参考文献须按正文首次引用次序排列")
    prof = profile or get_contest_profile(_normalize_contest_name(contest) or detect_contest_from_tex(source, path))
    if prof and prof.book_page_policy != "none": errs.extend(_book_page_errors(source, bib, contest=prof.contest_id, path=path, profile=prof))
    return errs

def _check_profile_ai_declaration(text: str, profile: ContestProfile | None) -> tuple[list[str], list[str]]:
    if not profile or profile.ai_declaration_policy == "none": return [], []
    if profile.ai_declaration_policy == "after_references_required":
        bib_at = min((m.start() for p in (r"\\bibliography\{", r"\\begin\{thebibliography\}", r"\\section\*?\{参考文献\}") if (m := re.search(p, text))), default=None)
        if bib_at is None: return ["参考文献之后须有 AI 使用声明，但未找到参考文献"], []
        tail = text[bib_at:]
        region = tail[: m.start()] if (m := re.search(r"\\(?:appendix\b|qmappendix\b|section\*?\{附录)", tail)) else tail
        if not (hdg := re.search(r"\\section\*?\{[^}]*(?:AI|人工智能)[^}]*使用声明[^}]*\}", region)): return ["参考文献之后、附录之前须有 AI 使用声明"], []
        body = region[hdg.end() :]
        return [], (["⚠ AI 使用声明仍是占位。"] if re.search(r"按实际记录填写|声明占位|不能直接提交|待填", body) and "本参赛队未使用任何AI工具" not in re.sub(r"\s+", "", body) else [])
    if not (hdg := re.search(r"\\section\*?\{[^}]*(?:AI\s+Usage\s+Declaration|Report\s+on\s+Use\s+of\s+AI|Use\s+of\s+AI)[^}]*\}", text, re.I)):
        return [], ["⚠ No AI Usage Declaration section found; verify whether the current year's official notice requires one."]
    tail = text[hdg.end() :]
    body = tail[: m.start()] if (m := re.search(r"\\(?:clearpage|newpage|appendix\b|section\*?\{|end\{document\})", tail)) else tail
    return [], (["⚠ AI Usage Declaration still contains placeholder text."] if re.search(r"Placeholder:|Do not submit this placeholder|Replace this placeholder", body, re.I) else [])

def _collect_manifest_numbers(obj: object, out: list[float], parent_key: str = "") -> None:
    if isinstance(obj, bool) or obj is None: return
    if isinstance(obj, (int, float)):
        if parent_key.lower() not in _MANIFEST_META and obj == obj and abs(obj) != float("inf"): out.append(float(obj))
    elif isinstance(obj, str):
        if parent_key.lower() not in _MANIFEST_META and (m := re.fullmatch(r"([+-]?\d+(?:,\d{3})*(?:\.\d+)?)(%)?", obj.strip())):
            v = float(m.group(1).replace(",", "")); out.append(v)
            if m.group(2): out.append(v / 100.0)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() not in _MANIFEST_SKIP: _collect_manifest_numbers(v, out, str(k))
    elif isinstance(obj, (list, tuple, set)):
        for it in obj: _collect_manifest_numbers(it, out, parent_key)

def _discover_results_manifest(tex: Path) -> dict | None:
    cands = [tex.parent / "outputs/results-manifest.json", tex.parent / "results-manifest.json", *([tex.parent.parent / "outputs/results-manifest.json"] if tex.parent.name.lower() in {"paper", "tex", "build", "bundle", "outputs", "drafts"} else [])]
    for c in cands:
        if c.is_file():
            try: obj = json.loads(c.read_text(encoding="utf-8"))
            except (OSError, ValueError): continue
            nums: list[float] = []
            if isinstance(obj, dict):
                _collect_manifest_numbers(obj, nums)
                if nums: return obj
    return None

def _extract_rec_sections(text: str) -> list[tuple[str, str]]:
    ms = list(re.finditer(r"\\(?:sub)*section\*?\{([^}]+)\}", text))
    return [(t, text[m.end() : (ms[i + 1].start() if i + 1 < len(ms) else len(text))]) for i, m in enumerate(ms) if _REC_HDG_RE.match(t := re.sub(r"^\s*(?:\d+(?:\.\d+)*\.?\s+|[一二三四五六七八九十]+[、.\s]+)", "", m.group(1).strip()))]

def check_actionable_recommendations(text: str, *, language: str = "en", manifest: dict | Path | str | None = None) -> list[str]:
    pool: list[float] = []
    if isinstance(manifest, dict): _collect_manifest_numbers(manifest, pool)
    elif isinstance(manifest, (str, Path)) and Path(manifest).is_file():
        try: _collect_manifest_numbers(json.loads(Path(manifest).read_text(encoding="utf-8")), pool)
        except (OSError, ValueError): pass
    errs = []
    for hdg, raw in _extract_rec_sections(text):
        prose = re.sub(r"\\[a-zA-Z]+\*?", " ", re.sub(r"\\(?:cite|ref|label|includegraphics)(?:\[[^\]]*\])?\{[^}]*\}", " ", clean_tex(raw))).strip()
        if not prose: errs.append(f"Recommendation/Memo section ({hdg}) is empty.")
        elif m := _HOLLOW_RE.search(prose): errs.append(f"Recommendation/Memo section ({hdg}) delegates decisions to code output ('{m.group(0)}').")
        elif pool:
            bad = []
            for m in _QUANT_RE.finditer(prose):
                v = float(m.group(2).replace(",", "")) * (-1 if m.group(1) == "-" else 1)
                if not any(abs(v - t) <= 0.5 or abs(v - t * 100.0) <= 0.5 for t in pool): bad.append(str(v))
            if bad: errs.append(f"Recommendation/Memo section ({hdg}) contains untraced figure(s): {', '.join(bad[:5])}")
    return errs

def _is_toc_line(raw: str) -> bool: return bool(re.search(r"(?:\.\s*){3,}\d+\s*$|\s{2,}\d{1,3}\s*$", raw.strip()))

def _is_contents_page(txt: str) -> bool:
    top = [ln for raw in (txt or "").splitlines() if (ln := re.sub(r"\s+", " ", raw).strip()) and not _HDR_RE.match(ln)][:5]
    return any(_CONTENTS_RE.match(ln.strip(":：")) for ln in top)

def _is_toc_cont(txt: str) -> bool:
    if _is_contents_page(txt): return True
    raws = [s for ln in (txt or "").splitlines() if (s := ln.strip()) and not _TOC_BANNER_RE.match(re.sub(r"\s+", " ", s))]
    if not raws: return False
    th = ph = i = 0
    while i < len(raws):
        c = re.sub(r"\s+", " ", raws[i])
        if _is_toc_line(raws[i]) or _TOC_NUM_RE.match(c): th += 1; i += 1
        elif i + 1 < len(raws) and re.fullmatch(r"\d{1,3}", raws[i + 1]) and _TOC_SPLIT_RE.match(c) and not (c.endswith(".") and len(c.split()) >= 5): th += 1; i += 2
        elif re.fullmatch(r"\d{1,3}", c): i += 1
        elif _SEC1_RE.match(c): return False
        else: ph += int(len(c) >= 90 or (c[-1] in ".。?!" and len(c.split()) >= 8)); i += 1
    return (th >= 2 and ph == 0) or (th >= 3 and th >= ph * 2) or (th == 1 and ph == 0 and len(raws) <= 3)

def _analyze_pdf_page_structure(texts: list[str], *, assume_page1_front_matter: bool = False) -> dict[str, Any]:
    total = len(texts)
    if total == 0: return {"total_pages": 0, "body_pages": 0, "appendix_start_page": None, "front_matter_pages": 0, "contents_page": None, "toc_pages": []}
    p0 = texts[0]
    p0_sum = bool(p0 and not _SEC1_RE.search(p0) and (re.search(r"\bsummary\s+sheet\b", p0, re.I) or (re.search(r"(?im)^\s*(?:summary|abstract)\b", p0) and re.search(r"\bkeywords?\b", p0, re.I)) or ("摘要" in re.sub(r"\s+", "", p0) and ("关键词" in p0 or "关键字" in p0))))
    cp, toc, fm, skip = None, [], 0, {1}
    if assume_page1_front_matter or p0_sum:
        fm = 1
        if total >= 2 and _is_contents_page(texts[1]): cp, fm = 2, 2; toc.append(2); skip.add(2)
    elif _is_contents_page(p0): cp, fm = 1, 1; toc.append(1)
    elif total >= 2 and _is_contents_page(texts[1]): cp = 2; toc.append(2); skip.add(2)
    if cp is not None:
        nxt = cp
        while nxt < total and _is_toc_cont(texts[nxt]): toc.append(nxt + 1); skip.add(nxt + 1); fm += int(fm > 0); nxt += 1
    app = None
    for pno, txt in enumerate(texts, 1):
        if pno <= 1 or pno in skip or _is_contents_page(txt): continue
        checked = 0
        for raw in (txt or "").splitlines():
            if not (s := raw.strip()) or _HDR_RE.match(c := re.sub(r"\s+", " ", s)): continue
            checked += 1
            if checked > 8: break
            if len(c) <= 90 and not (_is_toc_line(s) or _APP_TOC_RE.match(c) or _APP_PROSE_RE.match(c) or (c.endswith(".") and len(c.split()) >= 5)) and _APP_HDG_RE.match(c): app = pno; break
        if app is not None: break
    return {"total_pages": total, "body_pages": max(1, ((app - 1) if app is not None else total) - fm), "appendix_start_page": app, "front_matter_pages": fm, "contents_page": cp, "toc_pages": toc}

def _pdf_blocks(page) -> list[tuple[float, float, float, float, str]]:
    return [(float(b[0]), float(b[1]), float(b[2]), float(b[3]), t) for b in page.get_text("blocks") if (t := str(b[4] or "").strip())]

def _footer_nums(page) -> list[str]:
    h, w = page.rect.height, page.rect.width
    return [t for x0, y0, x1, _, t in _pdf_blocks(page) if y0 >= h - 80 and abs((x0 + x1) / 2 - w / 2) <= w * 0.25 and _PAGE_NUMBER.fullmatch(t)]

def check_mathorcup_layout(path: Path, *, max_body_pages: int | None = None) -> list[str]:
    errs = []
    with _load_pymupdf().open(path) as pdf:
        if len(pdf) < 3: return ["MathorCup 论文至少应有摘要页、目录页和正文第 1 页"]
        texts, nums = [p.get_text() or "" for p in pdf], [_footer_nums(p) for p in pdf]
        if hdrs := [f"第 {i + 1} 页：{h[0]}" for i, p in enumerate(pdf) if (h := [re.sub(r"\s+", " ", t)[:40] for _, _, _, y1, t in _pdf_blocks(p) if y1 <= 54 and not _PAGE_NUMBER.fullmatch(t)])]:
            errs.append("论文不能有页眉：" + "；".join(hdrs[:4]))
        first = re.sub(r"\s+", "", texts[0])
        if "摘要" not in first or ("关键词" not in first and "关键字" not in first): errs.append("第 1 页须含摘要和关键词")
        if nums[0]: errs.append("第 1 页不编页码")
        if "目录" not in texts[1]: errs.append("第 2 页须为目录")
        if nums[1]: errs.append("第 2 页不编页码")
        if broken := [f"第 {o + 2} 页应为 {o}，实际 {lb or '无'}" for o, lb in enumerate(nums[2:], 1) if str(o) not in lb]:
            errs.append("正文页脚应从 1 连续编号：" + "；".join(broken[:4]))
        app = next((i for i, t in enumerate(texts) if i >= 2 and any((s := re.sub(r"\s+", "", ln)).startswith("附录") and len(s) <= 16 for ln in t.splitlines())), None)
        bp, lim = (app if app is not None else len(pdf)) - 2, (max_body_pages if max_body_pages is not None else (CONTEST_PROFILES["mathorcup"].default_max_body_pages or 30))
        if bp > lim: errs.append(f"正文 {bp} 页，超过 {lim} 页（附录不计入）")
    return errs

def inspect_pdf(path: Path) -> dict[str, Any]:
    with _load_pymupdf().open(path) as doc:
        texts, nums = [p.get_text() or "" for p in doc], [_footer_nums(p) for p in doc]
        p1 = re.sub(r"\s+", "", texts[0]) if texts else ""
        log_txt = path.with_suffix(".log").read_text(encoding="utf-8", errors="replace") if path.with_suffix(".log").is_file() else ""
        body_all = "\n".join(texts[2:])
        ref_pos, app_m = body_all.find("参考文献"), re.search(r"(?:^|\n)\s*(?:[一二三四五六七八九十]+[、.\s]+|\d+\.?\s+)?附录", body_all)
        ai_reg = body_all[ref_pos : app_m.start() if app_m and app_m.start() > ref_pos else len(body_all)] if ref_pos >= 0 else ""
        app_txt = body_all[app_m.start() :] if app_m else ""
        checks = (
            ("PAGE_A4", all(abs(p.rect.width - 595.28) <= 6 and abs(p.rect.height - 841.89) <= 6 for p in doc)),
            ("FIRST_PAGE_CONTENT", "摘要" in p1 and ("关键词" in p1 or "关键字" in p1)),
            ("PAGE_NUMBERS", len(doc) >= 3 and not nums[0] and not nums[1] and all(str(o) in lb for o, lb in enumerate(nums[2:], 1))),
            ("MARGIN_TEMPLATE", all(x0 >= 65 and x1 <= p.rect.width - 65 for p in doc[2:] for x0, y0, x1, y1, _ in _pdf_blocks(p) if 54 < y0 and y1 < p.rect.height - 60)),
            ("GLYPH_INTEGRITY", not (any("\ufffd" in t or "\x00" in t for t in texts) or "Missing character:" in log_txt)),
            ("AI_DECLARATION", bool(re.search(r"(?:AI|人工智能)\s*工具?使用声明", ai_reg)) and not re.search(r"按实际记录填写|声明占位|待填", ai_reg)),
            ("CODE_APPENDIX", bool(app_txt and re.search(r"\b(?:def |import |function |for |while |return |class )", app_txt))),
        )
    return {"path": str(path), "findings": [{"id": k, "status": "PASS" if ok else "FAIL"} for k, ok in checks]}

def check_apmcm_layout(
    path: Path, *, require_references: bool = True, allow_chinese: bool = False, manifest: dict | Path | str | None = None,
    max_body_pages: int | None = CONTEST_PROFILES["apmcm"].default_max_body_pages,
    source: str | None = None, warnings: list[str] | None = None, metrics: dict[str, Any] | None = None,
) -> list[str]:
    errs, src_cid = [], None
    if source is not None:
        cl = clean_tex(source); src_cid = _extract_apmcm_cid(cl)
        if warnings is not None:
            if r"\tableofcontents" not in cl and not any("\\tableofcontents" in w for w in warnings): warnings.append("⚠ APMCM .tex source omits \\tableofcontents (recommends Page 2 Contents).")
            if not _has_valid_apmcm_control_number(cl) and not any("Team Control Number" in w for w in warnings): warnings.append("⚠ Team Control Number is still APMCM0000 or empty.")
    try: pymupdf = _load_pymupdf()
    except ImportError:
        if warnings is not None: warnings.append("⚠ PyMuPDF is not installed; skipped APMCM PDF layout checks.")
        return errs
    with pymupdf.open(path) as pdf:
        meta, texts, has_m = dict(pdf.metadata or {}), [p.get_text() or "" for p in pdf], [bool(p.get_images() or p.get_drawings()) for p in pdf]
    total = len(texts)
    if total < 2:
        if metrics is not None: metrics.update(total_pages=total, body_pages=total, appendix_start_page=None, front_matter_pages=total, contents_page=None)
        return ["APMCM paper must have at least Page 1 (Summary Sheet) and Page 2+ (main body)"]
    ps = _analyze_pdf_page_structure(texts, assume_page1_front_matter=True)
    if metrics is not None: metrics.update(ps)
    if max_body_pages is not None and (bp := int(ps["body_pages"] or 0)) > max_body_pages:
        errs.append(f"APMCM main body is {bp} pages, exceeding the {max_body_pages}-page limit (total {total} pages)")
    if ma := str(meta.get("author") or "").strip(): errs.append(f"PDF metadata leaks author identity ({ma}); clear pdfauthor")
    for idx, (pt, hm) in enumerate(zip(texts, has_m), 1):
        if not pt.strip() and not hm: errs.append(f"Page {idx} is blank")
        if lm := _ID_LEAK_RE.search(pt): errs.append(f"Page {idx} may leak identity ({re.sub(r'\\s+', ' ', lm.group(0)).strip()})")
        if not allow_chinese and (cjks := _CJK_RE.findall(pt)): errs.append(f"Page {idx} contains Chinese text in English paper: {' / '.join(list(dict.fromkeys(cjks))[:4])}")
    p1, rest = texts[0], texts[1:]
    if not re.search(r"\b(?:summary|abstract)\b", p1, re.I): errs.append("Page 1 Summary Sheet must include Summary/Abstract")
    if not re.search(r"\bkeywords?\b", p1, re.I): errs.append("Page 1 Summary Sheet must include Keywords")
    if not (re.search(r"(?:team\s+control\s+number|control\s+number|registration\s+number|team\s*#|problem\s+chosen|problem\s+choice)", p1, re.I) or (src_cid and len(src_cid) >= 4 and src_cid in p1)):
        errs.append("Page 1 Summary Sheet must display Problem Chosen / Team Control Number")
    if _BODY_HDG_RE.search(p1): errs.append("Section 1 must begin on Page 2, keeping Page 1 for Summary Sheet")
    if not any(re.search(r"(?:team\s*#|control\s+number|registration\s+number)", t, re.I) or (src_cid and len(src_cid) >= 4 and src_cid in "\n".join(t.splitlines()[:6] + t.splitlines()[-4:])) for t in rest):
        errs.append("Body pages (Page 2+) must display Team Control Number header")
    if not any(re.search(r"\bpage\s+\d+\s+of\s+\d+\b", t, re.I) for t in rest): errs.append("Body pages (Page 2+) should display Page X of Y header")
    if require_references and not any(_REFS_RE.search(t) for t in rest): errs.append("English APMCM paper is missing a References section")
    return errs

def check_pdf(path: Path, right_mm: float = 25) -> tuple[list[str], int]:
    errs = []
    with _load_pymupdf().open(path) as pdf:
        if not len(pdf): return ["PDF 无页面"], 0
        wtot = 0
        for num, pg in enumerate(pdf, 1):
            ws = pg.get_text("words"); wtot += len(ws); lim = pg.rect.width - right_mm * 72 / 25.4
            if bad := [w[4] for w in ws if _overflow_word(w[2], w[4], lim)]: errs.append(f"PDF 第 {num} 页文字越过右边距：{' / '.join(bad[:5])}")
        if not wtot: errs.append("PDF 无可检查的文字，不能验证版面")
        return errs, len(pdf)

def _run_chktex(tex: Path, chktex: str) -> tuple[list[str], list[str], str | None]:
    try: r = subprocess.run([chktex, "-q", "-v1", tex.name], cwd=tex.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except FileNotFoundError as exc: return [], [], str(exc)
    except (OSError, subprocess.TimeoutExpired) as exc: return [str(exc)], [], None
    out = r.stdout + r.stderr
    lines = [ln for ln in out.splitlines() if re.match(r"(?:Warning|Error) \d+", ln)]
    errs = [ln for ln in lines if ln.startswith("Error") or int(re.search(r"\d+", ln)[0]) in {9, 10, 14, 15, 16, 17, 25, 40}]
    if r.returncode not in (0, 1, 2, 3) or (r.returncode and not lines): errs.append(f"chktex 运行失败（{r.returncode}）：{out[-500:]}")
    return errs, [ln for ln in lines if ln not in errs], None

def _placeholder_warnings(text: str, cid: str | None, prof: ContestProfile | None, *, strict_legacy: bool) -> list[str]:
    warns = []
    if cid == "apmcm":
        if not _has_valid_apmcm_control_number(text): warns.append("⚠ Team Control Number is still APMCM0000 or empty; replace with official control number.")
        if prof and prof.recommends_toc and r"\tableofcontents" not in clean_tex(text): warns.append("⚠ APMCM .tex source omits \\tableofcontents (recommends Page 2 Contents).")
    elif cid == "mathorcup" or strict_legacy:
        if has_placeholder_team_token(text, cid, include_global=strict_legacy, profile=prof) or not re.search(r"\\(?:new|renew|provide)command\{\\teamnumber\}\{(?!\s*\})[^}]+\}", text):
            warns.append("⚠ 队号仍为 MC0000 或未填写，请换成报名系统完整队号")
    elif has_placeholder_team_token(text, cid, include_global=True, profile=prof):
        warns.append("⚠ Team Control Number is still a placeholder." if (prof and prof.language == "en") else "⚠ 队号仍为占位值，请替换为正式队号")
    return warns

def _is_stale_pdf(tex: Path, pdf: Path, log: Path | None) -> bool:
    exc = {pdf.resolve(), *([log.resolve()] if log and log.is_file() else [])}
    newest = max((p.stat().st_mtime for p in collect_tex_dependencies(tex, exclude=exc)), default=tex.stat().st_mtime)
    ref_t = min(pdf.stat().st_mtime, log.stat().st_mtime) if (log and log.is_file()) else pdf.stat().st_mtime
    return ref_t < newest

def _check_english_only_pdf(path: Path, page_texts: list[str] | None = None) -> list[str]:
    if page_texts is None:
        with _load_pymupdf().open(path) as doc:
            page_texts = [p.get_text() or "" for p in doc]
    return [f"Page {i} contains Chinese text in English paper: {' / '.join(list(dict.fromkeys(cjks))[:4])}" for i, pt in enumerate(page_texts, 1) if (cjks := _CJK_RE.findall(pt))]

def check_paper(tex: Path, chktex: str = "chktex", right_mm: float = 25, pdf: Path | None = None, *, manifest: dict | Path | str | None = None, contest_config: Path | str | None = None) -> dict:
    tex = tex.resolve()
    tpdf = pdf.resolve() if pdf else tex.with_suffix(".pdf")
    tlog = tpdf.with_suffix(".log") if (pdf and tpdf.with_suffix(".log").is_file()) else tex.with_suffix(".log")
    rm, checks, warnings, pages, text, cid, prof = manifest if manifest is not None else _discover_results_manifest(tex), [], [], 0, "", None, None
    add = lambda name, errs: checks.append({"name": name, "status": "failed" if errs else "passed", "errors": errs})
    try:
        text = read_tex(tex); det = detect_contest_from_tex(text, tex)
        prof = resolve_contest_profile(det, project_root=tex.parent, config_path=contest_config); cid = prof.contest_id if prof else det
        warnings.append("⚠ Verify APMCM rules against current official notice." if cid == "apmcm" else "⚠ 承诺书签名须由队员核对；自动检查不确认签名真实性")
        add("正文与图表引用", check_source(text))
        warnings.extend(_placeholder_warnings(text, cid, prof, strict_legacy=True))
        add("参考文献", _reference_errors(text, _bibliography_text(tex, text, pdf=tpdf), path=tex, contest=cid, profile=prof))
        if prof and prof.ai_declaration_policy != "none":
            de, dw = _check_profile_ai_declaration(text, prof)
            if prof.ai_declaration_policy == "after_references_required" or de: add("AI使用声明" if prof.ai_declaration_policy == "after_references_required" else "AI Usage Declaration", de)
            warnings.extend(dw)
        if _extract_rec_sections(text): add("Actionable Recommendations" if (prof and prof.language == "en") else "可执行建议检查", check_actionable_recommendations(text, language=(prof.language if prof else "zh"), manifest=rm))
    except (OSError, ValueError) as exc: add("源文件与文献", [str(exc)])
    ce, cw, cmiss = _run_chktex(tex, chktex); add("chktex", [cmiss] if cmiss else ce); warnings.extend(cw)
    try:
        add("编译日志", check_log(tlog.read_text(encoding="utf-8", errors="replace")))
        add("编译时效", ["源文件比 PDF/日志新，须重新编译"] if _is_stale_pdf(tex, tpdf, tlog) else [])
    except OSError as exc: add("编译产物", [str(exc)])
    try: pe, pages = check_pdf(tpdf, right_mm); add("PDF右边距", pe); pdf_ok: Path | None = tpdf
    except (ImportError, OSError, ValueError, RuntimeError) as exc: add("PDF右边距", [str(exc)]); pdf_ok = None
    if pdf_ok and cid == "mathorcup":
        try: add("MathorCup版式", check_mathorcup_layout(pdf_ok, max_body_pages=prof.default_max_body_pages if prof else None))
        except Exception as exc: add("MathorCup版式", [str(exc)])
    if pdf_ok and cid == "apmcm":
        try: add("APMCM Layout", check_apmcm_layout(pdf_ok, source=text, manifest=rm, max_body_pages=prof.default_max_body_pages if prof else 25, allow_chinese=not (prof.english_only if prof else True), warnings=warnings))
        except Exception as exc: add("APMCM Layout", [str(exc)])
    elif pdf_ok and prof and prof.english_only:
        try: add("English-Only Check", _check_english_only_pdf(pdf_ok))
        except Exception as exc: add("English-Only Check", [str(exc)])
    return {"status": "failed" if any(c["status"] == "failed" for c in checks) else "passed", "pages": pages, "checks": checks, "warnings": warnings}

def run_paper_check(
    tex: Path, *, pdf: Path | None = None, compile_pdf: bool = False, contest: str | None = None,
    contest_config: Path | str | None = None, max_body_pages: int | None = None, max_total_pages: int | None = None,
    chktex: str = "chktex", right_mm: float = 25, manifest: dict | Path | str | None = None,
) -> dict[str, Any]:
    tex_path, errors, warnings, info = Path(tex).resolve(), [], [], []
    r_pdf, total_pages, body_pages, app_start, norm_c = (Path(pdf).resolve() if pdf is not None else None), None, None, None, _normalize_contest_name(contest)
    ret = lambda st, cid: {"status": st, "errors": errors, "warnings": warnings, "info": info, "tex": str(tex_path), "pdf": str(r_pdf) if r_pdf and r_pdf.is_file() else None, "contest": cid, "total_pages": total_pages, "body_pages": body_pages, "appendix_start_page": app_start}
    if not tex_path.is_file(): errors.append(f"TeX source file not found: {tex_path}"); return ret("FAIL", norm_c)
    try: text = read_tex(tex_path)
    except (OSError, ValueError) as exc: errors.append(str(exc)); return ret("FAIL", norm_c)
    det = norm_c or detect_contest_from_tex(text, tex_path)
    prof = resolve_contest_profile(det, project_root=tex_path.parent, config_path=contest_config, max_body_pages=max_body_pages, max_total_pages=max_total_pages)
    cid, eff_bl, eff_tl = (prof.contest_id if prof else det), (prof.default_max_body_pages if prof else max_body_pages), (prof.default_max_total_pages if prof else max_total_pages)
    if compile_pdf:
        try:
            for _ in range(2):
                c = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", tex_path.name], cwd=tex_path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
                if c.returncode != 0: errors.append(f"xelatex failed ({c.returncode}): {(c.stdout + c.stderr)[-400:]}"); break
        except (OSError, subprocess.TimeoutExpired) as exc: errors.append(f"xelatex unavailable: {exc}")
    if r_pdf is not None and not r_pdf.is_file(): errors.append(f"PDF file not found: {r_pdf}"); r_pdf = None
    elif r_pdf is None and (sib := tex_path.with_suffix(".pdf")).is_file(): r_pdf = sib
    rm = manifest if manifest is not None else _discover_results_manifest(tex_path)
    errors.extend(check_source(text)); warnings.extend(_placeholder_warnings(text, cid, prof, strict_legacy=False))
    if re.search(r"\\bibliography\{|\\begin\{thebibliography\}", text) or tex_path.with_suffix(".bbl").is_file() or bool(r_pdf and r_pdf.with_suffix(".bbl").is_file()):
        try: errors.extend(_reference_errors(text, _bibliography_text(tex_path, text, pdf=r_pdf), path=tex_path, contest=cid, profile=prof))
        except OSError as exc: errors.append(str(exc))
    elif _cite_order(text): errors.append(f"缺少参考文献：{tex_path.with_suffix('.bbl').name}")
    de, dw = _check_profile_ai_declaration(text, prof); errors.extend(de); warnings.extend(dw)
    if _extract_rec_sections(text): errors.extend(check_actionable_recommendations(text, language=(prof.language if prof else "zh"), manifest=rm))
    ce, cw, cmiss = _run_chktex(tex_path, chktex)
    if cmiss: info.append(f"chktex ({chktex}) not found; skipped.")
    else: errors.extend(ce); warnings.extend(cw)
    tlog = (r_pdf.with_suffix(".log") if r_pdf and r_pdf.with_suffix(".log").is_file() else tex_path.with_suffix(".log"))
    if tlog.is_file(): errors.extend(check_log(tlog.read_text(encoding="utf-8", errors="replace")))
    if r_pdf is not None:
        try:
            if _is_stale_pdf(tex_path, r_pdf, tlog if tlog.is_file() else None): errors.append("源文件比 PDF/日志新，须重新编译")
        except OSError: pass
        try: pe, total_pages = check_pdf(r_pdf, right_mm); errors.extend(pe)
        except ImportError: warnings.append("PyMuPDF not installed; skipped PDF right-margin check.")
        except Exception as exc: errors.append(str(exc))
        if cid == "mathorcup":
            try:
                errors.extend(check_mathorcup_layout(r_pdf, max_body_pages=eff_bl))
                if prof and prof.english_only: errors.extend(_check_english_only_pdf(r_pdf))
            except Exception as exc: errors.append(str(exc))
        elif cid == "apmcm":
            lm: dict[str, Any] = {}
            try:
                errors.extend(check_apmcm_layout(r_pdf, source=text, manifest=rm, max_body_pages=eff_bl, allow_chinese=not (prof.english_only if prof else True), warnings=warnings, metrics=lm))
                if "total_pages" in lm: total_pages, body_pages, app_start = lm["total_pages"], lm["body_pages"], lm["appendix_start_page"]
            except Exception as exc: errors.append(str(exc))
        else:
            try:
                with _load_pymupdf().open(r_pdf) as doc: page_texts = [p.get_text() or "" for p in doc]
                ps = _analyze_pdf_page_structure(page_texts, assume_page1_front_matter=False)
                total_pages, body_pages, app_start = ps["total_pages"], ps["body_pages"], ps["appendix_start_page"]
                if eff_bl is not None and body_pages is not None and body_pages > eff_bl:
                    errors.append(f"Main body is {body_pages} pages, exceeding max_body_pages={eff_bl} (total {total_pages} pages).")
                if prof and prof.english_only: errors.extend(_check_english_only_pdf(r_pdf, page_texts))
            except Exception: pass
        if eff_tl is not None and total_pages is not None and total_pages > eff_tl:
            errors.append(f"PDF has {total_pages} total pages, exceeding max_total_pages={eff_tl}.")
    return ret("FAIL" if errors else ("WARN" if warnings else "PASS"), cid)

def main(argv=None) -> int:
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception: pass
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tex", nargs="?", type=Path, default=None); p.add_argument("--tex", dest="tex_opt", type=Path, default=None)
    p.add_argument("--pdf", type=Path, default=None); p.add_argument("--contest", default=None); p.add_argument("--contest-config", type=Path, default=None)
    p.add_argument("--max-body-pages", type=int, default=None); p.add_argument("--max-total-pages", type=int, default=None)
    p.add_argument("--chktex", default="chktex"); p.add_argument("--right-mm", type=float, default=25)
    p.add_argument("--out", type=Path); p.add_argument("--strict", action="store_true"); p.add_argument("--json", action="store_true", dest="emit_json")
    try: args = p.parse_args(argv)
    except SystemExit as exc: return exc.code if isinstance(exc.code, int) else 2
    if args.tex and args.tex_opt and args.tex.resolve() != args.tex_opt.resolve():
        print("[ERROR] Conflicting positional <tex> and --tex.", file=sys.stderr); return 2
    if (tex_in := args.tex_opt or args.tex) is None: print("[ERROR] Missing input .tex path.", file=sys.stderr); return 2
    rep = run_paper_check(tex_in, pdf=args.pdf, contest=args.contest, contest_config=args.contest_config, max_body_pages=args.max_body_pages, max_total_pages=args.max_total_pages, chktex=args.chktex, right_mm=args.right_mm)
    if args.strict and rep["status"] == "WARN": rep["status"] = "FAIL"
    out = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out: args.out.write_text(out, encoding="utf-8")
    try: print(out)
    except UnicodeEncodeError: print(json.dumps(rep, ensure_ascii=True, indent=2))
    return 1 if rep["status"] == "FAIL" else 0

if __name__ == "__main__":
    raise SystemExit(main())
