"""Clean-room Typst dual-engine typesetting backend for QIMEN (6 contest templates)."""
from __future__ import annotations

import hashlib, os, re, shutil, subprocess, unicodedata
from pathlib import Path
from typing import Any

from ..core.io import sha256_file, utc_now, write_json, write_text
from ..runtime.resources import bundle_resource
from ._common import (
    CIRCLED_NUMBERS, KEYWORDS_TODO, _EN_REF_HEADS, _EN_SUMMARY_HEADS, _EN_UNNUMBERED_PREFIXES,
    extract_memo_metadata, extract_title_abstract_keywords, is_english_memo_heading, is_english_mode,
    is_md_table, split_markdown_blocks, split_md_table_row, split_top_level_sections,
    strip_heading_number, translate_heading_to_english,
)

CONTEST_TEMPLATE_IDS: tuple[str, ...] = ("cumcm", "huaweibei", "huashubei", "mathorcup", "mcm-icm", "apmcm")
TYPST_INSTALL_HINT, KEYWORDS_TODO_PLACEHOLDER = "winget install Typst.Typst", KEYWORDS_TODO
_IMG_EXTS = frozenset({".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp"})
_ESC_MAP, _ESC_RE = {c: "\\" + c for c in r"\#$*_`<>@[]/~"}, re.compile(r"[\\#$*_`<>@\[\]/~]")
_LINE_START_RE, _AFTER_NL_RE = re.compile(r"(?m)^([ \t]*)([=+-])"), re.compile(r"(?<=\n)([ \t]*)([=+-])")
_STRIP_CMDS = frozenset("left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr bigm Bigm biggm Biggm displaystyle textstyle scriptstyle scriptscriptstyle limits nolimits nonumber notag allowbreak mathord mathop mathbin mathrel mathopen mathclose mathpunct cr bf rm it".split())
_DROP1_CMDS = frozenset({"color", "hspace", "vspace", "phantom", "hphantom", "vphantom"})
_TEXT_CMDS: dict[str, str | None] = {"text": None, "textrm": None, "mbox": None, "hbox": None, "textbf": "bold", "textit": "italic", "texttt": "mono", "textsf": "sans", "textup": "upright"}
_WRAP_CMDS = {"mathbf": "bold", "boldsymbol": "bold", "bm": "bold", "mathbb": "bb", "mathcal": "cal", "mathscr": "cal", "mathfrak": "frak", "mathit": "italic", "mathsf": "sans", "mathtt": "mono", "hat": "hat", "widehat": "hat", "bar": "macron", "overline": "overline", "underline": "underline", "tilde": "tilde", "widetilde": "tilde", "vec": "arrow", "dot": "dot", "ddot": "dot.double", "cancel": "cancel"}
_SAME_SYMS = "alpha beta gamma delta zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega sum partial nabla approx equiv in subset supset forall exists models times div bullet perp parallel angle degree prime ell Re Im aleph top bot dagger lim max min sup inf arg det dim exp ln log lg sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth Pr mod gcd hom ker deg quad".split()
_SYMBOLS: dict[str, str] = {
    **{s: s for s in _SAME_SYMS},
    "epsilon": "epsilon.alt", "varepsilon": "epsilon", "vartheta": "theta.alt", "varkappa": "kappa.alt", "varpi": "pi.alt", "varrho": "rho.alt",
    "varsigma": "sigma.alt", "phi": "phi.alt", "varphi": "phi", "prod": "product", "coprod": '"\u2210"', "int": "integral", "iint": "integral.double",
    "iiint": "integral.triple", "oint": "integral.cont", "bigcup": "union.big", "bigcap": "inter.big", "infty": "infinity",
    "le": "<=", "leq": "<=", "leqslant": "lt.eq.slant", "ge": ">=", "geq": ">=", "geqslant": "gt.eq.slant", "ll": "lt.double", "gg": "gt.double",
    "ne": "!=", "neq": "!=", "sim": "tilde.op", "simeq": "tilde.eq", "cong": "tilde.equiv", "propto": "prop", "notin": "in.not", "ni": "in.rev",
    "subseteq": "subset.eq", "subsetneq": "subset.neq", "supseteq": "supset.eq", "cup": "union", "cap": "inter", "setminus": "without",
    "smallsetminus": "without", "backslash": "without", "emptyset": "emptyset", "varnothing": "emptyset", "nexists": "exists.not",
    "neg": "not", "lnot": "not", "land": "and", "wedge": "and", "lor": "or", "vee": "or", "vdash": "tack.r", "mid": "|",
    "cdot": "dot.op", "cdots": "dots.h.c", "ldots": "dots.h", "dots": "dots.h", "vdots": "dots.v", "ddots": "dots.down",
    "pm": "plus.minus", "mp": "minus.plus", "ast": "ast.op", "star": "star.op", "circ": "circle.tiny", "oplus": "plus.circle",
    "otimes": "times.circle", "S": "section", "hbar": '"\u210f"', "wp": '"\u2118"', "ddagger": "dagger.double",
    "to": "->", "rightarrow": "->", "longrightarrow": "-->", "leftarrow": "<-", "longleftarrow": "<--", "gets": "<-",
    "leftrightarrow": "<->", "longleftrightarrow": "<-->", "Rightarrow": "=>", "implies": "=>", "Longrightarrow": "==>",
    "Leftarrow": "arrow.l.double", "Leftrightarrow": "<=>", "iff": "<=>", "Longleftrightarrow": "<==>", "mapsto": "|->",
    "uparrow": "arrow.t", "downarrow": "arrow.b", "updownarrow": "arrow.t.b",
    "lfloor": "floor.l", "rfloor": "floor.r", "lceil": "ceil.l", "rceil": "ceil.r", "langle": "\u27e8", "rangle": "\u27e9",
    "lvert": "|", "rvert": "|", "vert": "|", "lVert": "||", "rVert": "||", "Vert": "||", "bmod": "mod",
    "limsup": 'op("lim sup", limits: #true)', "liminf": 'op("lim inf", limits: #true)', "lcm": 'op("lcm")',
    "argmax": 'op("argmax", limits: #true)', "argmin": 'op("argmin", limits: #true)',
    "qquad": "wide", "enspace": "space.en", "thinspace": "thin", "medspace": "med", "thickspace": "thick",
}
_BARE_FUNCS = frozenset("sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth log ln lg exp min max lim sup inf det dim gcd Pr mod arg deg hom ker dif".split())
_PROSE_WORDS = frozenset("otherwise where when for and if else with subject then const constant all any true false none such that given while elsewhere even odd".split())
_MAT_DELIMS = {"pmatrix": "(", "bmatrix": "[", "Bmatrix": "{", "vmatrix": "|", "matrix": "#none", "smallmatrix": "#none", "array": "#none"}
_ENV_RE = re.compile(r"\\begin\{(cases|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix|smallmatrix|array|equation\*?|aligned|align\*?|gather\*?|gathered|multline\*?|split|eqnarray\*?|flalign\*?)\}([\s\S]*?)\\end\{\1\}")
_STANDALONE_ENV_RE = re.compile(r"^\\begin\{(equation\*?|align\*?|aligned|gather\*?|multline\*?|eqnarray\*?|flalign\*?)\}[\s\S]*\\end\{\1\}$")
_REF_ITEM_RE, _PROSE_REF_RE = re.compile(r"^\[\d+\](?!:)\s*\S"), re.compile(r"\\(eqref|ref|autoref|cref|Cref)\s*\{([^}\n]+)\}")
_CURR_RE, _MATH_HINT_RE, _HASH_IMG_RE = re.compile(r"^\d[\d,]*(?:\.\d+)?(?:\s*[kKmMbBtT](?![A-Za-z0-9_]))?"), re.compile(r"[\\=<>+\-*/^_|~{}\[\]]"), re.compile(r"_[0-9a-f]{8}$", re.I)

def resolve_typst_contest_id(contest: str, language: str | None = None) -> str:
    raw, compact = (contest or "").strip().casefold(), re.sub(r"[\s_\-/]+", "", (contest or "").strip().casefold())
    tokens = set(re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", raw).split())
    if compact in CONTEST_TEMPLATE_IDS: return compact
    if "apmcm" in compact or "亚太" in raw: return "apmcm"
    if "mathor" in compact: return "mathorcup"
    if "huaweibei" in compact or any(k in raw for k in ("华为杯", "研赛", "研究生")) or (tokens & {"gmcm", "npmcm"}): return "huaweibei"
    if "huashu" in compact or "华数杯" in raw: return "huashubei"
    if "cumcm" in compact or "国赛" in raw or "高教社" in raw: return "cumcm"
    if compact in {"mcmicm", "mcm", "icm", "comap"} or (tokens & {"mcm", "icm", "comap"}) or "美赛" in raw: return "mcm-icm"
    return "mcm-icm" if is_english_mode(contest=contest, language=language) else "cumcm"

def discover_typst(explicit_bin: str | None = None) -> dict[str, Any]:
    missing = {"available": False, "executable": None, "version": None, "install_hint": TYPST_INSTALL_HINT}
    cand = (explicit_bin or "").strip() or (os.environ.get("QIMEN_TYPST_BIN") or "").strip() or "typst"
    p = Path(cand)
    exe = str(p.resolve()) if p.is_file() else (str(Path(w).resolve()) if (w := shutil.which(cand)) else None)
    if not exe: return missing
    try:
        proc = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return missing
    if proc.returncode != 0: return missing
    ver = ((proc.stdout or proc.stderr or "").strip().splitlines() or ["unknown"])[0].strip()
    return {"available": True, "executable": exe, "version": ver, "install_hint": TYPST_INSTALL_HINT}

def _consume_balanced(text: str, pos: int, open_ch: str, close_ch: str) -> tuple[str, int] | None:
    n = len(text)
    if pos >= n or text[pos] != open_ch: return None
    depth, idx = 0, pos
    while idx < n:
        ch = text[idx]
        if ch == "\\" and idx + 1 < n: idx += 2; continue
        depth += (ch == open_ch) - (ch == close_ch)
        if depth == 0: return text[pos + 1 : idx], idx + 1
        idx += 1
    return text[pos + 1 :], n

def _consume_arg(text: str, pos: int) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace(): pos += 1
    if pos >= n: return None
    if text[pos] == "{": return _consume_balanced(text, pos, "{", "}")
    if text[pos] == "\\" and (m := re.match(r"\\(?:[A-Za-z]+|.)", text[pos:])): return m.group(0), pos + len(m.group(0))
    return text[pos], pos + 1

def _mstr(raw: str) -> str:
    s = re.sub(r"\\([%&$#_])", r"\1", raw).replace(r"\,", " ").replace(r"\;", " ").replace(r"\:", " ").replace(r"\ ", " ")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

def _tstr(value: str) -> str:
    return '"' + str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\n").replace("\r", "").replace("\n", "\\n") + '"'

def _clean_lbl(raw: str) -> str: return re.sub(r"[^A-Za-z0-9_.:-]+", "-", (raw or "").strip()).strip("-")
def _tarr(items: list[str]) -> str: return "(" + ", ".join(items) + ",)" if items else "()"
def _esc_plain(text: str, *, line_start: bool = True) -> str: return (_LINE_START_RE if line_start else _AFTER_NL_RE).sub(r"\1\\\2", _ESC_RE.sub(lambda m: _ESC_MAP[m.group(0)], text))

def _extract_math_directives(src: str, warnings: list[str] | None) -> tuple[str, str | None]:
    lbl, out, idx, n = None, [], 0, len(src)
    while idx < n:
        if src[idx] == "\\" and idx + 1 < n and (m := re.match(r"([A-Za-z]+)", src[idx + 1 :])):
            cmd, after = m.group(1), idx + 1 + len(m.group(1))
            if cmd == "label" and (arg := _consume_arg(src, after)):
                lbl = lbl or _clean_lbl(arg[0]) or None; idx = arg[1]; continue
            if cmd == "tag":
                probe = after
                while probe < n and src[probe].isspace(): probe += 1
                probe += int(probe < n and src[probe] == "*")
                if arg := _consume_arg(src, probe):
                    if warnings is not None: warnings.append(f"Stripped LaTeX math directive \\tag{{{arg[0].strip()}}}")
                    idx = arg[1]; continue
            if cmd in {"nonumber", "notag"}: idx = after; continue
        out.append(src[idx]); idx += 1
    return "".join(out), lbl

def _append(out: list[str], tok: str, *, sep: bool = False) -> None:
    if not tok: return
    if out and out[-1] and not out[-1][-1].isspace() and not tok[0].isspace():
        pe, ts = out[-1][-1], tok[0]
        if sep or ((pe.isalnum() or pe in ')"') and (ts.isalpha() or ts == '"')) or (pe == '"' and ts.isalnum()): out.append(" ")
    out.append(tok)

def _protect_commas(expr: str) -> str:
    out, depth, in_s, idx, n = [], 0, False, 0, len(expr)
    while idx < n:
        ch = expr[idx]
        if ch == "\\" and idx + 1 < n: out.append(expr[idx : idx + 2]); idx += 2; continue
        if ch == '"': in_s = not in_s
        elif not in_s:
            if ch in "([": depth += 1
            elif ch in ")]" and depth > 0: depth -= 1
            elif ch == "," and depth == 0: out.append('","'); idx += 1; continue
        out.append(ch); idx += 1
    return "".join(out)

def _bare_word(word: str, *, in_script: bool) -> str:
    if len(word) <= 1: return word
    if in_script: return _mstr(word) if len(word) >= 3 else (word if word in {"ln", "Pr"} else " ".join(word))
    if word in _BARE_FUNCS: return word
    return _mstr(word) if (word.lower() in _PROSE_WORDS or (len(word) >= 3 and word.isupper())) else " ".join(word)

def _convert_env(name: str, body: str, warnings: list[str] | None) -> str:
    b = body.strip()
    if name == "array" and (spec := _consume_arg(b, 0)): b = b[spec[1] :].strip()
    rows = [r.strip() for r in re.split(r"\\\\(?:\s*\[[^\]]*\])?", b) if r.strip()]
    if name == "cases":
        return "cases(" + ", ".join(" & ".join(_protect_commas(_conv_math(c.strip(), False, warnings)) for c in re.split(r"(?<!\\)&", r)) for r in rows) + ")"
    if name == "Vmatrix" or name in _MAT_DELIMS:
        mrows = [", ".join(_conv_math(c.strip(), False, warnings) for c in re.split(r"(?<!\\)&", r)) for r in rows]
        if name == "Vmatrix": return f"norm(mat(delim: #none, {'; '.join(mrows)}))"
        d = _MAT_DELIMS[name]
        return f"mat(delim: {d if d.startswith('#') else _tstr(d)}, {'; '.join(mrows)})"
    return _conv_math(re.sub(r"(?:\\\\(?:\s*\[[^\]]*\])?\s*)+$", "", b).strip(), False, warnings)

def _conv_math(expr: str, in_script: bool, warnings: list[str] | None) -> str:
    src = unicodedata.normalize("NFC", expr or "").strip()
    if not src: return ""
    while m := _ENV_RE.search(src):
        src = src[: m.start()] + "\x00E:" + _convert_env(m.group(1), m.group(2), warnings) + "\x00" + src[m.end() :]
    out, idx, n, prev_id = [], 0, len(src), False
    while idx < n:
        ch = src[idx]
        if ch == "\x00" and src.startswith("\x00E:", idx) and (end := src.find("\x00", idx + 3)) != -1:
            _append(out, src[idx + 3 : end]); idx, prev_id = end + 1, False; continue
        if ch.isspace():
            if out and not out[-1].endswith(" "): out.append(" ")
            idx, prev_id = idx + 1, False; continue
        if m_cjk := re.match(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+", src[idx:]):
            _append(out, _mstr(m_cjk.group(0))); idx += len(m_cjk.group(0)); prev_id = False; continue
        if ch == "\\":
            if idx + 1 >= n: break
            nxt = src[idx + 1]
            if nxt == "\\":
                idx += 2
                if mo := re.match(r"\s*\[[^\]]*\]", src[idx:]): idx += len(mo.group(0))
                out.append(" \\ "); prev_id = False; continue
            if nxt in "{}$#&_%": out.append("\\" + nxt); idx += 2; prev_id = False; continue
            if nxt == "|": _append(out, "||"); idx += 2; prev_id = False; continue
            if nxt in ",;:! ":
                if nxt in ",;:": _append(out, "thin", sep=bool(out and out[-1][-1:].isalnum()))
                elif nxt == " " and out and not out[-1].endswith(" "): out.append(" ")
                idx += 2; prev_id = (nxt in ",;:"); continue
            m_c = re.match(r"([A-Za-z]+)", src[idx + 1 :])
            if not m_c: out.append(nxt); idx += 2; prev_id = False; continue
            cmd = m_c.group(1); idx += 1 + len(cmd)
            if cmd in _STRIP_CMDS:
                if cmd in {"left", "right", "middle"}:
                    p = idx
                    while p < n and src[p].isspace(): p += 1
                    if p < n and src[p] == ".": idx = p + 1
                prev_id = False; continue
            if cmd in _DROP1_CMDS:
                if a := _consume_arg(src, idx):
                    if cmd == "hspace": _append(out, "quad", sep=True)
                    idx = a[1]
                prev_id = False; continue
            if cmd == "textcolor" and (a1 := _consume_arg(src, idx)) and (a2 := _consume_arg(src, a1[1])):
                _append(out, _conv_math(a2[0], in_script, warnings)); idx, prev_id = a2[1], False; continue
            if cmd in {"frac", "dfrac", "tfrac", "cfrac", "binom", "dbinom", "tbinom"} and (a1 := _consume_arg(src, idx)) and (a2 := _consume_arg(src, a1[1])):
                t1, t2 = _conv_math(a1[0], False, warnings), _conv_math(a2[0], False, warnings)
                _append(out, f"({t1})/({t2})" if "frac" in cmd else f"binom({t1}, {t2})"); idx, prev_id = a2[1], False; continue
            if cmd in {"sqrt", "xrightarrow"}:
                p = idx
                while p < n and src[p].isspace(): p += 1
                opt = _consume_balanced(src, p, "[", "]")
                if a := _consume_arg(src, opt[1] if opt else idx):
                    if cmd == "sqrt": _append(out, f"root({_conv_math(opt[0], True, warnings)}, {_conv_math(a[0], False, warnings)})" if opt else f"sqrt({_conv_math(a[0], False, warnings)})")
                    else:
                        sub = f"_({_conv_math(opt[0], True, warnings)})" if opt else ""
                        _append(out, f"limits(arrow.r)^({_conv_math(a[0], True, warnings)}){sub}")
                    idx, prev_id = a[1], False; continue
            if cmd in {"overset", "stackrel", "underset"} and (a1 := _consume_arg(src, idx)) and (a2 := _consume_arg(src, a1[1])):
                _append(out, f"limits({_conv_math(a2[0], in_script, warnings)}){'_' if cmd == 'underset' else '^'}({_conv_math(a1[0], True, warnings)})"); idx, prev_id = a2[1], False; continue
            if cmd in {"underbrace", "overbrace"} and (a := _consume_arg(src, idx)):
                inn, idx, p = _conv_math(a[0], False, warnings), a[1], a[1]
                while p < n and src[p].isspace(): p += 1
                if p < n and src[p] == ("_" if cmd == "underbrace" else "^") and (la := _consume_arg(src, p + 1)):
                    _append(out, f"{cmd}({inn}, {_conv_math(la[0], True, warnings)})"); idx = la[1]
                else: _append(out, f"{cmd}({inn})")
                prev_id = False; continue
            if cmd == "pmod" and (a := _consume_arg(src, idx)):
                _append(out, f"(mod {_conv_math(a[0], False, warnings)})", sep=True); idx, prev_id = a[1], False; continue
            if cmd == "operatorname":
                p = idx
                while p < n and src[p].isspace(): p += 1
                hl = p < n and src[p] == "*"
                if a := _consume_arg(src, p + int(hl)):
                    _append(out, f"op({_mstr(a[0].strip())}, limits: #true)" if hl else f"op({_mstr(a[0].strip())})"); idx, prev_id = a[1], False; continue
            if cmd == "mathrm" and (a := _consume_arg(src, idx)):
                r = a[0].strip()
                inn = _mstr(r) if (r and not re.search(r"[\\_^${}&]", r)) else _conv_math(r, in_script, warnings)
                _append(out, f"upright({inn})"); idx, prev_id = a[1], False; continue
            if cmd in _TEXT_CMDS and (a := _consume_arg(src, idx)):
                w, lit = _TEXT_CMDS[cmd], _mstr(a[0])
                _append(out, f"{w}({lit})" if w else lit); idx, prev_id = a[1], False; continue
            if cmd in _WRAP_CMDS and (a := _consume_arg(src, idx)):
                r, fn = a[0].strip(), _WRAP_CMDS[cmd]
                inn = _mstr(r) if ((cmd in {"mathsf", "mathtt"} and r and not re.search(r"[\\_^${}&]", r) and len(r) >= 2) or (cmd in {"mathbf", "boldsymbol", "bm"} and r.isalpha() and len(r) >= 3)) else _conv_math(r, in_script, warnings)
                _append(out, f"{fn}({inn})"); idx, prev_id = a[1], False; continue
            if cmd in _SYMBOLS:
                ms = _SYMBOLS[cmd]; _append(out, ms); prev_id = bool(ms) and ms[-1].isalnum(); continue
            if warnings is not None: warnings.append(f"Unknown LaTeX math command \\{cmd} degraded to quoted text")
            _append(out, _mstr(cmd)); prev_id = False; continue
        if ch in "^_":
            if ch == "^" and (md := re.match(r"\^\s*(?:\{\s*\\circ\s*\}|\\circ\b)", src[idx:])):
                _append(out, "degree"); idx += len(md.group(0)); prev_id = True; continue
            out.append(ch); idx += 1
            while idx < n and src[idx].isspace(): idx += 1
            if idx < n and src[idx] == "{" and (g := _consume_balanced(src, idx, "{", "}")):
                inn = _conv_math(g[0], True, warnings)
                out.append(f"({inn})" if inn else '("")'); idx, prev_id = g[1], False; continue
            if idx < n and src[idx].isalnum(): out.append(src[idx]); idx += 1; prev_id = True; continue
            prev_id = False; continue
        if ch == "{" and (g := _consume_balanced(src, idx, "{", "}")):
            gr = g[0].strip()
            if ml := re.match(r"^\\(bf|rm|it)\b\s*([\s\S]*)$", gr):
                fn, br = {"bf": "bold", "rm": "upright", "it": "italic"}[ml.group(1)], ml.group(2).strip()
                _append(out, f"upright({_mstr(br)})" if (fn == "upright" and br and not re.search(r"[\\_^${}&]", br)) else f"{fn}({_conv_math(br, in_script, warnings)})")
            elif inn := _conv_math(gr, in_script, warnings): _append(out, inn)
            idx, prev_id = g[1], False; continue
        if ch in "$#%": out.append("\\" + ch); idx += 1; prev_id = False; continue
        if ch.isalpha() and (mw := re.match(r"[A-Za-z]+", src[idx:])):
            conv = _bare_word(mw.group(0), in_script=in_script)
            _append(out, conv, sep=prev_id); idx += len(mw.group(0)); prev_id = bool(conv) and conv[-1].isalnum(); continue
        if prev_id and ch.isdigit(): out.append(" ")
        out.append(ch); prev_id = False; idx += 1
    return re.sub(r"\s+\)", ")", re.sub(r"\(\s+", "(", re.sub(r"[ \t]{2,}", " ", "".join(out)))).strip()

def convert_latex_math_block(expr: str, *, warnings: list[str] | None = None) -> tuple[str, str | None]:
    src = unicodedata.normalize("NFC", expr or "").strip()
    if not src: return "", None
    cleaned, lbl = _extract_math_directives(src, warnings=warnings)
    return _conv_math(cleaned, False, warnings), lbl

def latex_math_to_typst(expr: str, *, warnings: list[str] | None = None) -> str: return convert_latex_math_block(expr, warnings=warnings)[0]

def _find_inline_math_end(text: str, start: int) -> int | None:
    n = len(text)
    if start + 1 >= n or text[start] != "$" or text.startswith("$$", start) or text[start + 1].isspace(): return None
    j = start + 1
    while j < n:
        ch = text[j]
        if ch == "\n": return None
        if ch == "\\" and j + 1 < n: j += 2; continue
        if ch == "$":
            body, after = text[start + 1 : j], (text[j + 1] if j + 1 < n else "")
            if not body or body[-1].isspace() or after.isdigit(): return None
            if (m_num := _CURR_RE.match(body)) and (tail := body[m_num.end() :]) and (tail[-1] in "，。；：、（【([" or (not _MATH_HINT_RE.search(tail) and (tail[-1] in ",.;:" or "$" in text[j + 1 :].split("\n", 1)[0]))):
                return None
            return j + 1
        j += 1
    return None

def _fmt_ref(cmd: str, raw_lbl: str, prev_ch: str, next_ch: str, next2_ch: str, known: set[str] | None, english: bool, warnings: list[str] | None) -> str:
    san = _clean_lbl(raw_lbl)
    res = san if (known and san in known) else (f"eq:{san}" if (known and cmd == "eqref" and f"eq:{san}" in known) else None)
    if res is not None:
        ps = not (prev_ch and prev_ch.isascii() and prev_ch.isalnum())
        ns = not next_ch or next_ch.isspace() or next_ch in ",;!?)]}，。；：！？、）］】”’\"'" or (next_ch == "." and not (next2_ch and next2_ch.isalnum()))
        return f"@{res}" if (ps and ns) else (f"#{{ref(<{res}>)}}" if next_ch in "([." else f"#ref(<{res}>)")
    if warnings is not None: warnings.append(f"Unresolved LaTeX reference \\{cmd}{{{raw_lbl}}} degraded to readable text")
    mp = re.match(r"^(eq|fig|tab|tbl|sec|alg):(.+)$", raw_lbl, re.I)
    pre, sh = (mp.group(1).lower(), mp.group(2).strip()) if mp else (("eq" if cmd == "eqref" else ""), raw_lbl.strip())
    se = _esc_plain(sh, line_start=False)
    if cmd == "eqref" or pre == "eq":
        return f"({se})" if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*[a-z]?", sh, re.I) else (f"Eq. ({se})" if english else f"式({se})")
    labels = {"fig": ("Figure ", "图 "), "tab": ("Table ", "表 "), "tbl": ("Table ", "表 "), "sec": ("Section ", "第 "), "alg": ("Algorithm ", "算法 ")}
    return (f"{labels[pre][1]}{se} 节" if (pre == "sec" and not english) else f"{labels[pre][0 if english else 1]}{se}") if pre in labels else se

def _fmt_inline(text: str, *, warnings: list[str] | None = None, known: set[str] | None = None, english: bool = False) -> str:
    raw = unicodedata.normalize("NFC", text or "").replace("\u00a0", " ")
    for s, d in CIRCLED_NUMBERS: raw = raw.replace(s, d)
    out, buf, pos, n = [], [], 0, len(raw)
    def flush() -> None:
        if buf: out.append(_esc_plain("".join(buf), line_start=(not out or out[-1].endswith("\n")))); buf.clear()
    while pos < n:
        ch, bs_esc = raw[pos], (pos > 0 and (len(raw[:pos]) - len(raw[:pos].rstrip("\\"))) % 2 == 1)
        if ch == "`" and (m := re.match(r"`([^`\n]+)`", raw[pos:])):
            flush(); b = m.group(1); out.append(f"#raw({_tstr(b)})" if "`" in b else f"`{b}`"); pos += len(m.group(0)); continue
        if ch == "$" and not bs_esc:
            if raw.startswith("$$", pos) and (m := re.match(r"\$\$((?:\\.|(?!\$\$)[\s\S])+?)\$\$", raw[pos:])):
                flush(); out.append(f"$ {latex_math_to_typst(m.group(1), warnings=warnings)} $"); pos += len(m.group(0)); continue
            if end := _find_inline_math_end(raw, pos):
                flush(); out.append(f"${latex_math_to_typst(raw[pos + 1 : end - 1], warnings=warnings)}$"); pos = end; continue
        if ch == "\\" and not bs_esc:
            if mr := _PROSE_REF_RE.match(raw, pos):
                flush(); ep = mr.end()
                out.append(_fmt_ref(mr.group(1), mr.group(2).strip(), raw[pos - 1] if pos else "", raw[ep] if ep < n else "", raw[ep + 1] if ep + 1 < n else "", known, english, warnings)); pos = ep; continue
            if pos + 1 < n and raw[pos + 1] == "$": flush(); out.append(r"\$"); pos += 2; continue
        if ch == "*":
            for pat, wrap in ((r"\*\*\*([^*\n]+)\*\*\*", "_*{}*_"), (r"\*\*([^*\n]+)\*\*", "*{}*")):
                if m := re.match(pat, raw[pos:]):
                    flush(); out.append(wrap.format(_fmt_inline(m.group(1), warnings=warnings, known=known, english=english))); pos += len(m.group(0)); break
            else:
                if (raw[pos - 1] if pos else "") not in "*/" and (raw[pos + 1] if pos + 1 < n else "") not in "*/ \t\r\n" and (m := re.match(r"\*([^*\n]+?)(?<![*/\s])\*(?![*/])", raw[pos:])):
                    flush(); out.append(f"_{_fmt_inline(m.group(1), warnings=warnings, known=known, english=english)}_"); pos += len(m.group(0)); continue
                buf.append(ch); pos += 1
            continue
        if ch == "[" and (ml := re.match(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", raw[pos:])):
            flush(); out.append(f"#link({_tstr(ml.group(2))})[{_fmt_inline(ml.group(1), warnings=warnings, known=known, english=english)}]"); pos += len(ml.group(0)); continue
        buf.append(ch); pos += 1
    flush()
    return "".join(out)

def _alloc_lbl(pref: str, used: set[str]) -> str:
    cand, k = pref, 2
    while cand in used: cand, k = f"{pref}-{k}", k + 1
    used.add(cand); return cand

def _resolve_img(raw_path: str, base_dir: Path | None, out_dir: Path | None, *, prefix: str = "", doc_state: dict[str, Any] | None = None) -> str:
    cleaned, rp = raw_path.strip().replace("\\", "/"), Path(raw_path.strip().replace("\\", "/"))
    cands: list[Path] = []
    if base_dir is not None:
        c = rp if rp.is_absolute() else (base_dir / rp)
        cands.extend([c, c.with_suffix(".svg"), c.with_suffix(".png")])
        if c.parent.name == "pdf": cands.extend([c.parent.parent / "svg" / f"{c.stem}.svg", c.parent.parent / "png" / f"{c.stem}.png"])
    elif rp.is_file(): cands.append(rp)
    src = next((p for p in cands if p.is_file() and p.suffix.lower() in _IMG_EXTS), None)
    if src is not None and out_dir is not None:
        root, rc = Path(out_dir).resolve(), Path(cleaned).with_suffix(src.suffix)
        rel = Path("figures") / src.name if (rc.is_absolute() or ".." in rc.parts) else rc
        dest = (root / rel).resolve()
        if not dest.is_relative_to(root): rel, dest = Path("figures") / src.name, (root / "figures" / src.name).resolve()
        sres, cmap = src.resolve(), (doc_state.setdefault("copied_images", {}) if doc_state is not None else {})
        if cmap.get(dest) not in (None, sres):
            rel = rel.parent / f"{src.stem}_{hashlib.sha256(str(sres).encode()).hexdigest()[:8]}{src.suffix}"; dest = (root / rel).resolve()
        elif dest.parent.is_dir():
            for sib in dest.parent.iterdir():
                if sib.is_file() and sib != dest and sib.suffix.lower() == dest.suffix.lower() and sib.stem.startswith(f"{dest.stem}_") and _HASH_IMG_RE.search(sib.stem) and sib.stem[:-9] == dest.stem:
                    sib.unlink(missing_ok=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest != sres: shutil.copy2(sres, dest)
        cmap[dest] = sres
        return f"{prefix}{rel.as_posix()}"
    return f"{prefix}{(Path('figures') / rp.name if (rp.is_absolute() or '..' in rp.parts) else rp).as_posix()}"

def _md_table_typst(blk: str, cap: str, lbl: str | None, english: bool, warns: list[str] | None, known: set[str] | None) -> str:
    rows = [split_md_table_row(ln) for ln in blk.strip().splitlines() if ln.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", ln)]
    if not rows: return _fmt_inline(blk, warnings=warns, known=known, english=english)
    w = max(len(r) for r in rows); al = [r + [""] * (w - len(r)) for r in rows]
    hdrs = [f"[{_fmt_inline(c, warnings=warns, known=known, english=english)}]" for c in al[0]]
    brows = [_tarr([f"[{_fmt_inline(c, warnings=warns, known=known, english=english)}]" for c in r]) for r in al[1:]]
    t = re.sub(r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+(?:\.[0-9]+)*)(?:\s+|[：:、.\-—]\s*)", "", cap, count=1, flags=re.I).strip()
    ct = _fmt_inline(t, warnings=warns, known=known, english=english) if (t and t.casefold() not in {"table", "表"}) else ("Summary Table" if english else "数据汇总表")
    rl = "(\n" + "\n".join(f"    {r}," for r in brows) + "\n  )" if brows else "()"
    call = f"#qimen-table(\n  caption: [{ct}],\n  headers: {_tarr(hdrs)},\n  rows: {rl},\n)"
    return f"{call} <{lbl}>" if lbl else call

def _wrap_memo(body: str, meta: dict[str, str], team_number: str) -> str:
    return (f"#qimen-memo(\n  to: {_tstr(meta.get('to') or 'Decision Maker / Operations Director')},\n  from: {_tstr(meta.get('from') or f'Team #{team_number}')},\n"
            f"  date: {_tstr(meta.get('date') or '2026')},\n  subject: {_tstr(meta.get('subject') or 'Actionable Policy and Operational Recommendations')},\n)[\n{(body or '').strip()}\n]")

def _collect_labels(chunks: list[str], auto_floats: bool) -> set[str]:
    st: dict[str, Any] = {"known": set(), "eq": set(), "fig": set(), "tab": set(), "fc": 0, "tc": 0}
    def scan(md: str) -> None:
        blks, pend, skip = split_markdown_blocks(md), "", -1
        for i, blk in enumerate(blks):
            if i < skip or re.match(r"^ {0,3}(`{3,}|~{3,})", blk): continue
            raw = blk.strip()
            if not raw: continue
            if mi := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw):
                if auto_floats:
                    st["fc"] += 1; mn = re.match(r"^(?:图|(?:Figure|Fig\.?))\s*([0-9]+)", mi.group(1).strip(), re.I)
                    st["known"].add(_alloc_lbl(f"fig:{mn.group(1)}" if mn else f"fig:{st['fc']}", st["fig"]))
            elif (raw.startswith("$$") and raw.endswith("$$")) or _STANDALONE_ENV_RE.fullmatch(raw):
                _, rl = _extract_math_directives(unicodedata.normalize("NFC", raw[2:-2] if raw.startswith("$$") else raw).strip(), None)
                if i + 1 < len(blks) and (me := re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", blks[i + 1].strip())):
                    rl, skip = rl or (me.group(1) if me.group(1).startswith("eq:") else f"eq:{me.group(1)}"), i + 2
                if rl: st["known"].add(_alloc_lbl(rl, st["eq"]) if auto_floats else rl)
            elif "\n" not in raw and re.match(r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+)", raw, re.I) and i + 1 < len(blks) and is_md_table(blks[i + 1]): pend = raw
            elif is_md_table(raw):
                cap, pend = pend or "Table", ""
                if auto_floats:
                    st["tc"] += 1; mn = re.match(r"^(?:表|Table)\s*([0-9]+)", cap, re.I)
                    st["known"].add(_alloc_lbl(f"tab:{mn.group(1)}" if mn else f"tab:{st['tc']}", st["tab"]))
            elif (mh := re.match(r"^(#{1,4})\s+(.+)$", raw.splitlines()[0])) and (rest := raw[len(mh.group(1)) + 1 :].partition("\n")[2].strip()): scan(rest)
    for c in chunks:
        if c: scan(c)
    return st["known"]

def _render_blocks(md_text: str, *, base_dir: Path | None = None, output_dir: Path | None = None, english: bool = False, doc_state: dict[str, Any] | None = None, image_prefix: str = "", in_refs: bool = False, known: set[str] | None = None) -> str:
    if not md_text: return ""
    warns = doc_state.setdefault("conversion_warnings", []) if doc_state is not None else None
    klbl = known if known is not None else (doc_state.get("known_labels") if doc_state else None)
    out, pend, blks, skip = [], "", split_markdown_blocks(md_text), -1
    for i, blk in enumerate(blks):
        if i < skip: continue
        if mf := re.match(r"^( {0,3})(`{3,}|~{3,})([A-Za-z0-9_+-]*)", blk):
            lines = blk.splitlines()[1:-1] if len(blk.splitlines()) >= 2 else []
            inn = "\n".join(re.sub(rf"^ {{0,{len(mf.group(1))}}}", "", ln) for ln in lines) if mf.group(1) else "\n".join(lines)
            f = "`" * max(3, max((len(m.group(0)) for m in re.finditer(r"`+", inn)), default=0) + 1)
            out.append(f"{f}{mf.group(3).strip()}\n{inn}\n{f}"); continue
        raw = blk.strip()
        if not raw: continue
        if mi := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw):
            cap, timg = mi.group(1).strip(), _resolve_img(mi.group(2), base_dir, output_dir, prefix=image_prefix, doc_state=doc_state)
            cc = re.sub(r"^(?:图\s*[0-9]+(?:\.[0-9]+)*|(?:Figure|Fig\.?)\s*[0-9]+(?:\.[0-9]+)*)\s*[：:.\-—\s]*", "", cap, flags=re.I).strip() or cap
            flbl = ""
            if doc_state is not None:
                fc = int(doc_state.get("figure_count", 0)) + 1
                doc_state["figure_count"] = fc
                mn = re.match(r"^(?:图|(?:Figure|Fig\.?))\s*([0-9]+)", cap, re.I)
                flbl = f" <{_alloc_lbl(f'fig:{mn.group(1)}' if mn else f'fig:{fc}', doc_state.setdefault('fig_labels', set()))}>"
                cc = cc or (f"Figure {fc}" if english else f"图{fc}")
            out.append(f"#figure(image({_tstr(timg)}, width: 88%){f', caption: [{_fmt_inline(cc, warnings=warns, known=klbl, english=english)}]' if cc else ''}){flbl}"); continue
        if (raw.startswith("$$") and raw.endswith("$$")) or _STANDALONE_ENV_RE.fullmatch(raw):
            body, rl = convert_latex_math_block(raw[2:-2] if raw.startswith("$$") else raw, warnings=warns)
            if i + 1 < len(blks) and (me := re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", blks[i + 1].strip())):
                rl, skip = rl or (me.group(1) if me.group(1).startswith("eq:") else f"eq:{me.group(1)}"), i + 2
            el = f" <{_alloc_lbl(rl, doc_state.setdefault('eq_labels', set())) if doc_state is not None else rl}>" if rl else ""
            out.append(f"$ {body} ${el}"); continue
        if "\n" not in raw and re.match(r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+)", raw, re.I) and i + 1 < len(blks) and is_md_table(blks[i + 1]): pend = raw; continue
        if is_md_table(raw):
            cap, pend, tlbl = pend or ("Table" if english else "表"), "", None
            if doc_state is not None:
                doc_state["table_count"] = int(doc_state.get("table_count", 0)) + 1
                mn = re.match(r"^(?:表|Table)\s*([0-9]+)", cap, re.I)
                tlbl = _alloc_lbl(f"tab:{mn.group(1)}" if mn else f"tab:{doc_state['table_count']}", doc_state.setdefault("tab_labels", set()))
            out.append(_md_table_typst(raw, cap, tlbl, english, warns, klbl)); continue
        if mh := re.match(r"^(#{1,4})\s+(.+)$", raw.splitlines()[0]):
            lvl, title, rest = len(mh.group(1)), *raw[len(mh.group(1)) + 1 :].partition("\n")[::2]
            out.append(f"{'=' * min(3, max(1, lvl - 1 if lvl >= 2 else 1))} {_fmt_inline(strip_heading_number(title), warnings=warns, known=klbl, english=english)}")
            if rest.strip(): out.append(_render_blocks(rest.strip(), base_dir=base_dir, output_dir=output_dir, english=english, doc_state=doc_state, image_prefix=image_prefix, in_refs=in_refs, known=klbl))
            continue
        ne = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if ne and all(ln.startswith(">") for ln in ne): out.append("#quote(block: true)[" + "\n".join(_fmt_inline(re.sub(r"^>\s*", "", ln), warnings=warns, known=klbl, english=english) for ln in ne) + "]")
        elif ne and all(re.match(r"^[-*]\s+", ln) for ln in ne): out.append("\n".join("- " + _fmt_inline(re.sub(r"^[-*]\s+", "", ln), warnings=warns, known=klbl, english=english) for ln in ne))
        elif ne and all(re.match(r"^\d+[.)、]\s+", ln) for ln in ne): out.append("\n".join("+ " + _fmt_inline(re.sub(r"^\d+[.)、]\s+", "", ln), warnings=warns, known=klbl, english=english) for ln in ne))
        elif ne and _REF_ITEM_RE.match(ne[0]) and (in_refs or sum(bool(_REF_ITEM_RE.match(ln)) for ln in ne) >= 2):
            entries: list[str] = []
            for ln in ne:
                if _REF_ITEM_RE.match(ln) or not entries: entries.append(ln)
                else: entries[-1] += " " + ln
            out.append("\n\n".join(f"#par(first-line-indent: 0pt, hanging-indent: 1.8em)[{_fmt_inline(e, warnings=warns, known=klbl, english=english)}]" for e in entries))
        else: out.append(_fmt_inline(raw, warnings=warns, known=klbl, english=english))
    return "\n\n".join(c for c in out if c)

def markdown_to_typst(md_text: str, *, base_dir: Path | None = None, output_dir: Path | None = None, english: bool = False, doc_state: dict[str, Any] | None = None, image_prefix: str = "", team_number: str = "T0000", contest_year: str = "2026") -> str:
    if not md_text: return ""
    warns, (pre, secs) = (doc_state.setdefault("conversion_warnings", []) if doc_state is not None else None), split_top_level_sections(md_text)
    if not secs:
        kl = _collect_labels([md_text], doc_state is not None) | (set(doc_state.get("known_labels") or ()) if doc_state else set())
        if doc_state is not None: doc_state["known_labels"] = kl
        return _render_blocks(md_text, base_dir=base_dir, output_dir=output_dir, english=english, doc_state=doc_state, image_prefix=image_prefix, known=kl)
    prep, lchunks = [], ([pre] if pre.strip() else [])
    for rh, c in secs:
        ch = translate_heading_to_english(strip_heading_number(rh)) if english else strip_heading_number(rh)
        is_ref = (ch.casefold() in _EN_REF_HEADS) if english else (ch == "参考文献")
        meta, sc = extract_memo_metadata(c, heading=ch, default_date=str(contest_year)) if (english and is_english_memo_heading(ch)) else (None, c)
        lchunks.append(sc); prep.append((ch, sc, is_ref, meta))
    kl = _collect_labels(lchunks, doc_state is not None) | (set(doc_state.get("known_labels") or ()) if doc_state else set())
    if doc_state is not None: doc_state["known_labels"] = kl
    parts = [_render_blocks(pre, base_dir=base_dir, output_dir=output_dir, english=english, doc_state=doc_state, image_prefix=image_prefix, known=kl)] if pre.strip() else []
    for ch, sc, is_ref, meta in prep:
        unnum = is_ref or (ch.casefold().startswith(_EN_UNNUMBERED_PREFIXES) if english else ch.startswith(("附录", "AI", "人工智能")))
        hl = f"#heading(level: 1, numbering: none)[{_fmt_inline(ch, warnings=warns, known=kl, english=english)}]" if unnum else f"= {_fmt_inline(ch, warnings=warns, known=kl, english=english)}"
        rd = _render_blocks(sc, base_dir=base_dir, output_dir=output_dir, english=english, doc_state=doc_state, image_prefix=image_prefix, in_refs=is_ref, known=kl)
        parts.append(f"{hl}\n\n{_wrap_memo(rd, meta, team_number)}" if meta else (f"{hl}\n\n{rd}" if rd else hl))
    return "\n\n".join(p for p in parts if p)

def compile_typst_project(main_typ: Path, output_pdf: Path, *, typst_bin: str | None = None, timeout: int = 120) -> dict[str, Any]:
    mt, op, dig, sfiles = Path(main_typ), Path(output_pdf), hashlib.sha256(), {}
    if mt.parent.is_dir():
        for p in sorted(mt.parent.rglob("*.typ")):
            if p.is_file(): rel, sha = p.relative_to(mt.parent).as_posix(), sha256_file(p); sfiles[rel] = sha; dig.update(f"{rel}:{sha}\n".encode())
    probe = discover_typst(explicit_bin=typst_bin)
    rep: dict[str, Any] = {"ok": False, "status": "TYPST_UNAVAILABLE", "main_typ": str(mt), "output_pdf": None, "pdf_sha256": None,
                           "source_bundle_sha256": dig.hexdigest(), "source_files": sfiles, "typst_version": probe["version"], "executable": probe["executable"],
                           "command": None, "exit_code": None, "stdout": "", "stderr": "", "install_hint": probe["install_hint"], "build_report": str(op.parent / "typst-build.json"), "generated_at": utc_now()}
    if probe["available"] and not mt.is_file(): rep.update(status="SOURCE_MISSING", stderr=f"Source file not found: {mt}")
    elif probe["available"]:
        op.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(probe["executable"]), "compile", "--root", str(mt.parent.resolve()), str(mt.resolve()), str(op.resolve())]; rep["command"] = cmd
        try:
            proc = subprocess.run(cmd, cwd=mt.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
            ok = proc.returncode == 0 and op.is_file()
            rep.update(ok=ok, status="SUCCESS" if ok else "COMPILE_ERROR", exit_code=proc.returncode, stdout=proc.stdout or "", stderr=proc.stderr or "",
                       output_pdf=str(op) if ok else None, pdf_sha256=sha256_file(op) if ok else None)
        except subprocess.TimeoutExpired: rep.update(status="TIMEOUT", stderr=f"Typst compilation timed out after {timeout}s")
        except OSError as exc: rep.update(status="EXECUTION_ERROR", stderr=str(exc))
    write_json(op.parent / "typst-build.json", rep)
    return rep

def export_markdown_to_typst(md_path: Path | str, output_dir: Path | str | None = None, *, contest: str = "cumcm", team_number: str = "T0000", problem_code: str = "A", language: str | None = None, contest_year: str = "2026", compile_pdf: bool = True, typst_bin: str | None = None) -> dict[str, Any]:
    md_p, out_d = Path(md_path), Path(output_dir) if output_dir is not None else Path(md_path).parent
    sec_d = out_d / "sections"; sec_d.mkdir(parents=True, exist_ok=True)
    tid = resolve_typst_contest_id(contest, language=language)
    english = is_english_mode(contest=contest, language=language) or tid in {"mcm-icm", "apmcm"}
    shutil.copy2(bundle_resource(".agents", "skills", "qimen-typesetter", "assets", "templates", "typst", tid, "template.typ"), out_d / "template.typ")
    state: dict[str, Any] = {"table_count": 0, "figure_count": 0, "tab_labels": set(), "fig_labels": set(), "eq_labels": set(), "copied_images": {}, "conversion_warnings": []}
    warns: list[str] = state["conversion_warnings"]
    pre_md, secs = split_top_level_sections(md_p.read_text(encoding="utf-8"))
    title, abs_md, kws = extract_title_abstract_keywords(pre_md, secs, fallback_title=md_p.stem, english=english, warnings=warns)
    planned, lchunks = [], ([abs_md] if abs_md else [])
    for rh, c in secs:
        ch = strip_heading_number(rh); mh = translate_heading_to_english(ch) if english else ch; low = mh.casefold()
        if (low in _EN_SUMMARY_HEADS) if english else (ch == "摘要"): continue
        is_ref, is_app = ((low in _EN_REF_HEADS) if english else (ch == "参考文献")), (low.startswith(("appendix", "appendices")) if english else ch.startswith("附录"))
        meta, sc = extract_memo_metadata(c, heading=mh, default_date=str(contest_year)) if (english and is_english_memo_heading(mh)) else (None, c)
        lchunks.append(sc); planned.append((ch, mh, sc, is_ref, is_app, meta))
    body_fallback = re.sub(r"(?m)^#\s+.+$", "", pre_md, count=1).strip() if not planned else ""
    if body_fallback: lchunks.append(body_fallback)
    known = _collect_labels(lchunks, auto_floats=True); state["known_labels"] = known
    abs_typ = _render_blocks(abs_md, base_dir=md_p.parent, output_dir=out_d, english=english, doc_state=state, known=known)
    sec_paths, sec_rels = [], []
    for idx, (ch, mh, sc, is_ref, is_app, meta) in enumerate(planned, 1):
        hint = translate_heading_to_english(ch)
        slug = (re.sub(r"[^a-z0-9]+", "_", hint.casefold()).strip("_")[:40].strip("_") if not re.search(r"[\u4e00-\u9fff]", hint) else "") or f"section_{idx:02d}"
        sp = sec_d / f"{idx:02d}_{slug}.typ"
        unnum = is_ref or (mh.casefold().startswith(_EN_UNNUMBERED_PREFIXES) if english else ch.startswith(("附录", "AI", "人工智能")))
        chunks = (["#pagebreak(weak: true)"] if is_app else []) + [f"#heading(level: 1, numbering: none)[{_fmt_inline(mh, warnings=warns, known=known, english=english)}]" if unnum else f"= {_fmt_inline(mh, warnings=warns, known=known, english=english)}"]
        rd = _render_blocks(sc, base_dir=md_p.parent, output_dir=out_d, english=english, doc_state=state, image_prefix="../", in_refs=is_ref, known=known)
        if meta is not None: chunks.append(_wrap_memo(rd, meta, team_number))
        elif rd: chunks.append(rd)
        body = "\n\n".join(chunks) + "\n"
        if imps := [s for s in ("qimen-table", "qimen-memo") if f"#{s}(" in body]: body = f'#import "../template.typ": {", ".join(imps)}\n\n' + body
        write_text(sp, body); sec_paths.append(sp); sec_rels.append(f"sections/{sp.name}")
    if not sec_paths:
        sp = sec_d / "01_body.typ"
        rd = _render_blocks(body_fallback, base_dir=md_p.parent, output_dir=out_d, english=english, doc_state=state, image_prefix="../", known=known)
        write_text(sp, ('#import "../template.typ": qimen-table\n\n' if "#qimen-table(" in rd else "") + rd + "\n")
        sec_paths.append(sp); sec_rels.append(f"sections/{sp.name}")
    for old in sec_d.iterdir():
        if old.is_file() and re.match(r"^\d{2}_.*\.typ$", old.name) and old.name not in {p.name for p in sec_paths}: old.unlink(missing_ok=True)
    abs_arg = "[\n" + abs_typ + "\n]" if abs_typ else "none"
    main_typ = write_text(out_d / "main.typ", (
        f'#import "template.typ": qimen-paper\n\n#show: qimen-paper.with(\n  title: {_tstr(title)},\n  abstract: {abs_arg},\n'
        f'  keywords: {_tarr([_tstr(k) for k in kws])},\n  team-number: {_tstr(team_number)},\n  problem-code: {_tstr(str(problem_code or "A").strip().upper())},\n  contest-year: {_tstr(str(contest_year or "2026"))},\n)\n\n'
        + "\n".join(f"#include {_tstr(r)}" for r in sec_rels) + "\n"
    ))
    man = write_json(out_d / "typst-project.json", {
        "schema_version": 1, "engine": "typst", "template_id": tid, "contest": contest, "english": english, "title": title, "keywords": kws,
        "team_number": team_number, "problem_code": str(problem_code or "A").strip().upper(), "contest_year": str(contest_year or "2026"),
        "source_markdown": md_p.name, "source_markdown_sha256": sha256_file(md_p), "main_typ": "main.typ", "template_typ": "template.typ",
        "sections": sec_rels, "conversion_warnings": list(warns), "generated_at": utc_now(),
    })
    comp = compile_typst_project(main_typ, out_d / f"{md_p.stem}.pdf", typst_bin=typst_bin) if compile_pdf else None
    return {"main_typ": str(main_typ), "sections": [str(p) for p in sec_paths], "template_id": tid,
            "pdf": comp.get("output_pdf") if (comp and comp.get("ok")) else None, "compile_report": comp,
            "project_manifest": str(man), "conversion_warnings": list(warns)}
