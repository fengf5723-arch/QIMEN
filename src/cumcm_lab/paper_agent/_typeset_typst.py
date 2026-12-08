"""Clean-room Typst dual-engine typesetting backend for QIMEN."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

from ..runtime.resources import bundle_resource
from ._typeset_latex import (
    CIRCLED_NUMBERS,
    _ENGLISH_REF_HEADS,
    _ENGLISH_SUMMARY_HEADS,
    _ENGLISH_UNNUMBERED_PREFIXES,
    _is_md_table,
    _split_fenced_segments,
    _split_markdown_blocks,
    _split_top_level_sections,
    _strip_heading_number,
    extract_memo_metadata,
    is_english_memo_heading,
)
from .io import sha256_file, utc_now, write_json, write_text
from .longform_generic import is_english_mode, translate_heading_to_english


CONTEST_TEMPLATE_IDS: tuple[str, ...] = (
    "cumcm",
    "huaweibei",
    "huashubei",
    "mathorcup",
    "mcm-icm",
    "apmcm",
)

TYPST_INSTALL_HINT = "winget install Typst.Typst"
KEYWORDS_TODO_PLACEHOLDER = "[KEYWORDS_TODO]"
_TYPST_IMAGE_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp"})

_TYPST_ESCAPE_MAP = {
    "\\": r"\\",
    "#": r"\#",
    "$": r"\$",
    "*": r"\*",
    "_": r"\_",
    "`": r"\`",
    "<": r"\<",
    ">": r"\>",
    "@": r"\@",
    "[": r"\[",
    "]": r"\]",
    "/": r"\/",
    "~": r"\~",
}
_TYPST_ESCAPE_RE = re.compile(r"[\\#$*_`<>@\[\]/~]")
_LINE_START_SYNTAX_RE = re.compile(r"(?m)^([ \t]*)([=+-])")
_AFTER_NEWLINE_SYNTAX_RE = re.compile(r"(?<=\n)([ \t]*)([=+-])")

_LATEX_STRIP_PREFIX_CMDS = frozenset({
    "left", "right", "middle",
    "big", "Big", "bigg", "Bigg",
    "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr",
    "bigm", "Bigm", "biggm", "Biggm",
    "displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle",
    "limits", "nolimits", "nonumber", "notag", "allowbreak",
    "mathord", "mathop", "mathbin", "mathrel", "mathopen", "mathclose", "mathpunct",
    "cr",
})

_LATEX_DROP_ONE_ARG_CMDS = frozenset({
    "color", "hspace", "vspace", "phantom", "hphantom", "vphantom",
})

_LATEX_TEXT_CMDS: dict[str, str | None] = {
    "text": None,
    "textrm": None,
    "mbox": None,
    "hbox": None,
    "textbf": "bold",
    "textit": "italic",
    "texttt": "mono",
    "textsf": "sans",
    "textup": "upright",
}

_LATEX_WRAPPER_CMDS: dict[str, str] = {
    "mathbf": "bold",
    "boldsymbol": "bold",
    "bm": "bold",
    "mathbb": "bb",
    "mathcal": "cal",
    "mathscr": "cal",
    "mathfrak": "frak",
    "mathit": "italic",
    "mathsf": "sans",
    "mathtt": "mono",
    "hat": "hat",
    "widehat": "hat",
    "bar": "macron",
    "overline": "overline",
    "underline": "underline",
    "tilde": "tilde",
    "widetilde": "tilde",
    "vec": "arrow",
    "dot": "dot",
    "ddot": "dot.double",
    "cancel": "cancel",
}

# Verified compatible across both Typst 0.13.x and Typst 0.15.x without deprecation errors.
_LATEX_SYMBOLS: dict[str, str] = {
    # Greek lowercase (note: LaTeX \epsilon is lunate epsilon.alt; \varepsilon is curved epsilon)
    "alpha": "alpha", "beta": "beta", "gamma": "gamma", "delta": "delta",
    "epsilon": "epsilon.alt", "varepsilon": "epsilon", "zeta": "zeta", "eta": "eta",
    "theta": "theta", "vartheta": "theta.alt", "iota": "iota", "kappa": "kappa",
    "varkappa": "kappa.alt", "lambda": "lambda", "mu": "mu", "nu": "nu", "xi": "xi",
    "pi": "pi", "varpi": "pi.alt", "rho": "rho", "varrho": "rho.alt",
    "sigma": "sigma", "varsigma": "sigma.alt", "tau": "tau", "upsilon": "upsilon",
    "phi": "phi.alt", "varphi": "phi", "chi": "chi", "psi": "psi", "omega": "omega",
    # Greek uppercase
    "Gamma": "Gamma", "Delta": "Delta", "Theta": "Theta", "Lambda": "Lambda",
    "Xi": "Xi", "Pi": "Pi", "Sigma": "Sigma", "Upsilon": "Upsilon",
    "Phi": "Phi", "Psi": "Psi", "Omega": "Omega",
    # Big operators and calculus (partial works on both 0.13 and 0.15; diff fails on 0.15)
    "sum": "sum", "prod": "product", "coprod": '"\u2210"',
    "int": "integral", "iint": "integral.double", "iiint": "integral.triple",
    "oint": "integral.cont", "bigcup": "union.big", "bigcap": "inter.big",
    "partial": "partial", "nabla": "nabla", "infty": "infinity",
    # Relations & sets (inter works on both 0.13 and 0.15; sect fails on 0.15)
    "le": "<=", "leq": "<=", "leqslant": "lt.eq.slant",
    "ge": ">=", "geq": ">=", "geqslant": "gt.eq.slant",
    "ll": "lt.double", "gg": "gt.double",
    "ne": "!=", "neq": "!=",
    "approx": "approx", "equiv": "equiv", "sim": "tilde.op", "simeq": "tilde.eq",
    "cong": "tilde.equiv", "propto": "prop",
    "in": "in", "notin": "in.not", "ni": "in.rev",
    "subset": "subset", "subseteq": "subset.eq", "subsetneq": "subset.neq",
    "supset": "supset", "supseteq": "supset.eq",
    "cup": "union", "cap": "inter",
    "setminus": "without", "smallsetminus": "without", "backslash": "without",
    "emptyset": "emptyset", "varnothing": "emptyset",
    "forall": "forall", "exists": "exists", "nexists": "exists.not",
    "neg": "not", "lnot": "not", "land": "and", "wedge": "and", "lor": "or", "vee": "or",
    "models": "models", "vdash": "tack.r", "mid": "|",
    # Binary operators & punctuation (dots.h.c avoids 0.14+ deprecation of dots.c)
    "times": "times", "cdot": "dot.op", "cdots": "dots.h.c",
    "ldots": "dots.h", "dots": "dots.h", "vdots": "dots.v", "ddots": "dots.down",
    "pm": "plus.minus", "mp": "minus.plus", "div": "div",
    "ast": "ast.op", "star": "star.op", "bullet": "bullet",
    "circ": "circle.tiny", "oplus": "plus.circle", "otimes": "times.circle",
    "perp": "perp", "parallel": "parallel", "angle": "angle", "degree": "degree",
    "prime": "prime", "S": "section", "ell": "ell", "hbar": '"\u210f"',
    "Re": "Re", "Im": "Im", "aleph": "aleph", "wp": '"\u2118"',
    "top": "top", "bot": "bot", "dagger": "dagger", "ddagger": "dagger.double",
    # Arrows
    "to": "->", "rightarrow": "->", "longrightarrow": "-->",
    "leftarrow": "<-", "longleftarrow": "<--", "gets": "<-",
    "leftrightarrow": "<->", "longleftrightarrow": "<-->",
    "Rightarrow": "=>", "implies": "=>", "Longrightarrow": "==>",
    "Leftarrow": "arrow.l.double", "Leftrightarrow": "<=>", "iff": "<=>",
    "Longleftrightarrow": "<==>", "mapsto": "|->",
    "uparrow": "arrow.t", "downarrow": "arrow.b", "updownarrow": "arrow.t.b",
    # Delimiters (U+27E8/U+27E9 work on both Typst 0.13.x without chevron and 0.15.x without angle.l)
    "lfloor": "floor.l", "rfloor": "floor.r", "lceil": "ceil.l", "rceil": "ceil.r",
    "langle": "\u27e8", "rangle": "\u27e9",
    "lvert": "|", "rvert": "|", "vert": "|",
    "lVert": "||", "rVert": "||", "Vert": "||",
    # Standard functions & spacing
    "lim": "lim", "limsup": 'op("lim sup", limits: #true)', "liminf": 'op("lim inf", limits: #true)',
    "max": "max", "min": "min", "sup": "sup", "inf": "inf",
    "arg": "arg", "det": "det", "dim": "dim", "exp": "exp", "ln": "ln", "log": "log", "lg": "lg",
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh", "coth": "coth",
    "Pr": "Pr", "mod": "mod", "bmod": "mod", "gcd": "gcd", "lcm": 'op("lcm")',
    "hom": "hom", "ker": "ker", "deg": "deg",
    "argmax": 'op("argmax", limits: #true)', "argmin": 'op("argmin", limits: #true)',
    "quad": "quad", "qquad": "wide", "enspace": "space.en",
    "thinspace": "thin", "medspace": "med", "thickspace": "thick",
}

# Bare multi-letter Typst math functions/symbols that remain valid without quoting/splitting.
_TYPST_BARE_MATH_FUNCS = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan",
    "sinh", "cosh", "tanh", "coth",
    "log", "ln", "lg", "exp",
    "min", "max", "lim", "sup", "inf",
    "det", "dim", "gcd", "Pr", "mod",
    "arg", "deg", "hom", "ker", "dif",
})

_TYPST_SCRIPT_KEEP_TWO = frozenset({"ln", "Pr"})

# Common prose words appearing bare inside math/cases expressions -> emit quoted text.
_TYPST_MATH_PROSE_WORDS = frozenset({
    "otherwise", "where", "when", "for", "and", "if", "else",
    "with", "subject", "then", "const", "constant", "all", "any",
    "true", "false", "none", "such", "that", "given", "while",
    "elsewhere", "even", "odd",
})

_MATRIX_DELIMS: dict[str, str] = {
    "pmatrix": "(",
    "bmatrix": "[",
    "Bmatrix": "{",
    "vmatrix": "|",
    "matrix": "#none",
    "smallmatrix": "#none",
    "array": "#none",
}

_HASHED_IMAGE_RE = re.compile(r"_[0-9a-f]{8}$", re.IGNORECASE)

_ZH_SECTION_SLUGS: tuple[tuple[str, str], ...] = (
    ("问题重述与分析", "problem_restatement_analysis"),
    ("问题背景与重述", "problem_restatement"),
    ("问题重述", "problem_restatement"),
    ("问题背景", "problem_background"),
    ("问题分析", "problem_analysis"),
    ("模型假设", "model_assumptions"),
    ("假设与符号", "assumptions_notations"),
    ("符号说明", "notations"),
    ("数据预处理", "data_preprocessing"),
    ("数据处理", "data_processing"),
    ("探索性分析", "exploratory_analysis"),
    ("特征工程", "feature_engineering"),
    ("模型的建立与求解", "model_formulation_solution"),
    ("模型建立与求解", "model_formulation_solution"),
    ("模型建立", "model_formulation"),
    ("模型求解", "model_solution"),
    ("数学推导", "mathematical_derivation"),
    ("算法设计", "algorithm_design"),
    ("求解算法", "solution_algorithm"),
    ("实验设计", "experimental_design"),
    ("结果分析", "results_analysis"),
    ("数值实验", "numerical_experiments"),
    ("灵敏度分析", "sensitivity_analysis"),
    ("稳健性分析", "robustness_analysis"),
    ("鲁棒性分析", "robustness_analysis"),
    ("误差分析", "error_analysis"),
    ("模型检验与评价", "model_validation_evaluation"),
    ("模型检验", "model_validation"),
    ("模型评价", "model_evaluation"),
    ("优缺点", "strengths_weaknesses"),
    ("改进与推广", "improvements_extensions"),
    ("改进方向", "improvements"),
    ("模型推广", "extensions"),
    ("政策建议", "policy_recommendations"),
    ("决策建议", "decision_recommendations"),
    ("备忘录", "policy_memo"),
    ("结论与展望", "conclusion_outlook"),
    ("总结与展望", "summary_outlook"),
    ("参考文献", "references"),
    ("人工智能", "ai_declaration"),
    ("核心代码", "core_code"),
    ("附录", "appendix"),
    ("问题一", "q1"), ("问题二", "q2"), ("问题三", "q3"), ("问题四", "q4"), ("问题五", "q5"),
    ("任务一", "t1"), ("任务二", "t2"), ("任务三", "t3"), ("任务四", "t4"),
    ("问题", "problem"), ("重述", "restatement"), ("背景", "background"),
    ("分析", "analysis"), ("假设", "assumptions"), ("符号", "notations"),
    ("数据", "data"), ("预处理", "preprocessing"), ("特征", "features"),
    ("机理", "mechanism"), ("动力学", "dynamics"), ("热力学", "thermodynamics"),
    ("温控", "thermal_control"), ("温升", "thermal"), ("冷链", "cold_chain"),
    ("路径", "routing"), ("调度", "scheduling"), ("分配", "allocation"),
    ("预测", "prediction"), ("优化", "optimization"), ("评价", "evaluation"),
    ("分类", "classification"), ("聚类", "clustering"), ("回归", "regression"),
    ("仿真", "simulation"), ("策略", "strategy"), ("决策", "decision"),
    ("协同", "coordinated"), ("多目标", "multi_objective"), ("单目标", "single_objective"),
    ("模型", "model"), ("建模", "modeling"), ("建立", "formulation"),
    ("推导", "derivation"), ("求解", "solution"), ("算法", "algorithm"),
    ("实验", "experiments"), ("结果", "results"), ("对比", "comparison"),
    ("验证", "validation"), ("检验", "testing"), ("灵敏度", "sensitivity"),
    ("稳健", "robustness"), ("鲁棒", "robustness"), ("风险", "risk"),
    ("成本", "cost"), ("收益", "revenue"), ("网络", "network"),
    ("系统", "system"), ("控制", "control"), ("规划", "programming"),
    ("方案", "plan"), ("设计", "design"), ("讨论", "discussion"),
    ("结论", "conclusion"), ("总结", "summary"), ("展望", "outlook"),
    ("建议", "recommendations"), ("代码", "code"), ("程序", "code"),
    ("图表", "figures"), ("表格", "tables"), ("说明", "notes"),
)

_KW_LINE_RE_ZH = re.compile(
    r"^\s*[*_]{0,3}\s*(?:关键[词字])\s*[*_]{0,3}\s*[：:]\s*[*_]{0,3}\s*(.+)$",
    re.MULTILINE,
)
_KW_LINE_RE_EN = re.compile(
    r"^\s*[*_]{0,3}\s*(?:Key\s*words?|关键[词字])\s*[*_]{0,3}\s*[：:]\s*[*_]{0,3}\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)
_KW_STRIP_LINE_RE = re.compile(
    r"^\s*[*_]{0,3}\s*(?:Key\s*words?|关键[词字])\s*[*_]{0,3}\s*[：:]",
    re.IGNORECASE,
)
_CJK_CHAR_RE = re.compile(r"[\u3400-\u9fff]")
_STANDALONE_DISPLAY_ENV_RE = re.compile(
    r"^\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|flalign\*?)\}"
    r"[\s\S]*\\end\{\1\}$"
)
_REF_BRACKET_ITEM_RE = re.compile(r"^\[\d+\](?!:)\s*\S")
_LATEX_PROSE_REF_RE = re.compile(r"\\(eqref|ref|autoref|cref|Cref)\s*\{([^}\n]+)\}")
_CURRENCY_NUM_PREFIX_RE = re.compile(r"^\d[\d,]*(?:\.\d+)?(?:\s*[kKmMbBtT](?![A-Za-z0-9_]))?")
_MATH_OP_HINT_RE = re.compile(r"[\\=<>+\-*/^_|~{}\[\]]")

_MATH_SLASH_BOUNDARY_TOKENS = frozenset({
    "+", "-", "=", "<", ">", ",", ";", ":", "&", "|", "||", "/", "\\",
    "<=", ">=", "!=", "->", "<-", "<->", "=>", "<=>", "-->", "<--", "<-->",
    "==>", "<==>", "|->", "approx", "equiv", "tilde.op", "tilde.eq", "tilde.equiv",
    "prop", "in", "in.not", "in.rev", "subset", "subset.eq", "subset.neq",
    "supset", "supset.eq", "union", "inter", "without", "plus.minus", "minus.plus",
    "times", "dot.op", "div", "ast.op", "star.op", "circle.tiny", "plus.circle",
    "times.circle", "and", "or", "models", "tack.r", "lt.eq.slant", "gt.eq.slant",
    "lt.double", "gt.double", "arrow.l.double", "arrow.t", "arrow.b", "arrow.t.b",
    "quad", "wide", "thin", "med", "thick", "space.en",
    "sum", "product", "integral", "integral.double", "integral.triple", "integral.cont",
    "union.big", "inter.big", "lim", "max", "min", "sup", "inf",
    "forall", "exists", "exists.not", "not",
})


def resolve_typst_contest_id(contest: str, language: str | None = None) -> str:
    """Map a contest name or alias to one of the 6 clean-room Typst template IDs."""
    raw = (contest or "").strip().casefold()
    compact = re.sub(r"[\s_\-/]+", "", raw)
    tokens = set(re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", raw).split())

    if compact in CONTEST_TEMPLATE_IDS:
        return compact
    if "apmcm" in compact or "亚太" in raw:
        return "apmcm"
    if "mathorcup" in compact or "mathor" in compact:
        return "mathorcup"
    if (
        "huaweibei" in compact
        or "华为杯" in raw
        or "研赛" in raw
        or "研究生" in raw
        or "gmcm" in tokens
        or "npmcm" in tokens
    ):
        return "huaweibei"
    if "huashubei" in compact or "huashucup" in compact or "huashu" in compact or "华数杯" in raw:
        return "huashubei"
    if "cumcm" in compact or "国赛" in raw or "高教社" in raw:
        return "cumcm"
    if (
        compact in {"mcmicm", "mcm", "icm", "comap"}
        or "mcm" in tokens
        or "icm" in tokens
        or "comap" in tokens
        or "美赛" in raw
    ):
        return "mcm-icm"
    if is_english_mode(contest=contest, language=language):
        return "mcm-icm"
    return "cumcm"


def _resolve_executable(candidate: str | None) -> str | None:
    if not candidate or not str(candidate).strip():
        return None
    raw = str(candidate).strip()
    path = Path(raw)
    if path.is_file():
        return str(path.resolve())
    found = shutil.which(raw)
    return str(Path(found).resolve()) if found else None


def discover_typst(explicit_bin: str | None = None) -> dict[str, Any]:
    """Probe for a local Typst executable without installing anything."""
    missing = {
        "available": False,
        "executable": None,
        "version": None,
        "install_hint": TYPST_INSTALL_HINT,
    }
    if explicit_bin is not None and str(explicit_bin).strip():
        exe = _resolve_executable(explicit_bin)
    else:
        exe = _resolve_executable(os.environ.get("QIMEN_TYPST_BIN")) or _resolve_executable("typst")
    if not exe:
        return missing
    try:
        proc = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return missing
    if proc.returncode != 0:
        return missing
    output = (proc.stdout or proc.stderr or "").strip()
    version = output.splitlines()[0].strip() if output else "unknown"
    return {
        "available": True,
        "executable": exe,
        "version": version,
        "install_hint": TYPST_INSTALL_HINT,
    }


def _consume_balanced(text: str, pos: int, open_ch: str, close_ch: str) -> tuple[str, int] | None:
    n = len(text)
    if pos >= n or text[pos] != open_ch:
        return None
    depth = 0
    idx = pos
    while idx < n:
        ch = text[idx]
        if ch == "\\" and idx + 1 < n:
            idx += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[pos + 1 : idx], idx + 1
        idx += 1
    return text[pos + 1 :], n


def _consume_latex_arg(text: str, pos: int) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n:
        return None
    if text[pos] == "{":
        return _consume_balanced(text, pos, "{", "}")
    if text[pos] == "\\":
        m = re.match(r"\\(?:[A-Za-z]+|.)", text[pos:])
        if m:
            return m.group(0), pos + len(m.group(0))
    return text[pos], pos + 1


def _typst_math_str(raw: str) -> str:
    """Format a text payload as a double-quoted Typst math string literal."""
    cleaned = re.sub(r"\\([%&$#_])", r"\1", raw)
    cleaned = cleaned.replace(r"\,", " ").replace(r"\;", " ").replace(r"\:", " ").replace(r"\ ", " ")
    escaped = cleaned.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _sanitize_typst_label(raw_label: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "-", (raw_label or "").strip()).strip("-")
    return cleaned


def _extract_math_directives(src: str, warnings: list[str] | None) -> tuple[str, str | None]:
    """Strip \\label, \\tag, \\nonumber, \\notag from LaTeX math; return (cleaned, first_label)."""
    extracted_label: str | None = None
    out: list[str] = []
    idx = 0
    n = len(src)
    while idx < n:
        ch = src[idx]
        if ch == "\\" and idx + 1 < n:
            m = re.match(r"([A-Za-z]+)", src[idx + 1 :])
            if m:
                cmd = m.group(1)
                after = idx + 1 + len(cmd)
                if cmd == "label":
                    arg = _consume_latex_arg(src, after)
                    if arg:
                        lbl = _sanitize_typst_label(arg[0])
                        if lbl and extracted_label is None:
                            extracted_label = lbl
                        idx = arg[1]
                        continue
                if cmd == "tag":
                    probe = after
                    while probe < n and src[probe].isspace():
                        probe += 1
                    if probe < n and src[probe] == "*":
                        probe += 1
                    arg = _consume_latex_arg(src, probe)
                    if arg:
                        if warnings is not None:
                            warnings.append(f"Stripped LaTeX math directive \\tag{{{arg[0].strip()}}}")
                        idx = arg[1]
                        continue
                if cmd in {"nonumber", "notag"}:
                    idx = after
                    continue
        out.append(ch)
        idx += 1
    return "".join(out), extracted_label


def _append_token(out: list[str], token: str, *, need_sep: bool = False) -> None:
    if not token:
        return
    if out:
        prev = out[-1]
        if prev and not prev[-1].isspace() and not token[0].isspace():
            prev_end = prev[-1]
            tok_start = token[0]
            alpha_clash = (prev_end.isalnum() or prev_end in ')"') and (
                tok_start.isalpha() or tok_start == '"'
            )
            num_alpha_clash = prev_end.isdigit() and tok_start.isalpha()
            quote_num_clash = prev_end == '"' and tok_start.isalnum()
            if need_sep or alpha_clash or num_alpha_clash or quote_num_clash:
                out.append(" ")
    out.append(token)


def _protect_top_level_commas(expr: str) -> str:
    """Protect top-level commas inside a Typst cases(...) branch so they do not split branches."""
    out: list[str] = []
    depth = 0
    in_str = False
    idx = 0
    n = len(expr)
    while idx < n:
        ch = expr[idx]
        if ch == "\\" and idx + 1 < n:
            out.append(expr[idx : idx + 2])
            idx += 2
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            idx += 1
            continue
        if not in_str:
            if ch in "([":
                depth += 1
            elif ch in ")]" and depth > 0:
                depth -= 1
            elif ch == "," and depth == 0:
                out.append('","')
                idx += 1
                continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _split_latex_rows(body: str) -> list[str]:
    rows = re.split(r"\\\\(?:\s*\[[^\]]*\])?", body.strip())
    return [row.strip() for row in rows if row.strip()]


def _split_latex_cols(row: str) -> list[str]:
    return [col.strip() for col in re.split(r"(?<!\\)&", row)]


def _convert_bare_word(word: str, *, in_script: bool) -> str:
    if len(word) <= 1:
        return word
    if in_script:
        if len(word) >= 3:
            return _typst_math_str(word)
        if word in _TYPST_SCRIPT_KEEP_TWO:
            return word
        return " ".join(word)
    if word in _TYPST_BARE_MATH_FUNCS:
        return word
    if word.lower() in _TYPST_MATH_PROSE_WORDS:
        return _typst_math_str(word)
    if len(word) >= 3 and word.isupper():
        return _typst_math_str(word)
    return " ".join(word)


def _convert_env_block(env_name: str, body: str, *, warnings: list[str] | None) -> str:
    cleaned_body = body.strip()
    if env_name == "array":
        # Consume mandatory column alignment spec such as {cc} or {|c|r|}
        col_spec = _consume_latex_arg(cleaned_body, 0)
        if col_spec:
            cleaned_body = cleaned_body[col_spec[1] :].strip()

    rows = _split_latex_rows(cleaned_body)
    if env_name == "cases":
        converted_rows = []
        for row in rows:
            parts = [
                _protect_top_level_commas(_convert_math_inner(part, in_script=False, warnings=warnings))
                for part in _split_latex_cols(row)
            ]
            converted_rows.append(" & ".join(parts))
        return f"cases({', '.join(converted_rows)})"

    if env_name == "Vmatrix":
        mat_rows = []
        for row in rows:
            cols = [_convert_math_inner(col, in_script=False, warnings=warnings) for col in _split_latex_cols(row)]
            mat_rows.append(", ".join(cols))
        return f"norm(mat(delim: #none, {'; '.join(mat_rows)}))"

    if env_name in _MATRIX_DELIMS:
        delim = _MATRIX_DELIMS[env_name]
        mat_rows = []
        for row in rows:
            cols = [_convert_math_inner(col, in_script=False, warnings=warnings) for col in _split_latex_cols(row)]
            mat_rows.append(", ".join(cols))
        delim_arg = f"delim: {delim}" if delim.startswith("#") else f'delim: "{delim}"'
        return f"mat({delim_arg}, {'; '.join(mat_rows)})"

    # Strip trailing LaTeX row break before \end{equation|gather|multline|align...}
    unwrapped = re.sub(r"(?:\\\\(?:\s*\[[^\]]*\])?\s*)+$", "", cleaned_body).strip()
    return _convert_math_inner(unwrapped, in_script=False, warnings=warnings)


def _is_plain_text_arg(arg: str) -> bool:
    return bool(arg) and not re.search(r"[\\_^${}&]", arg)


def _last_nonspace_char(out: list[str]) -> str:
    for item in reversed(out):
        stripped = item.rstrip()
        if stripped:
            return stripped[-1]
    return ""


def _is_outer_parenthesized(expr: str) -> bool:
    s = expr.strip()
    if len(s) < 2 or s[0] != "(" or s[-1] != ")":
        return False
    depth = 0
    in_str = False
    idx = 0
    n = len(s)
    while idx < n:
        ch = s[idx]
        if ch == "\\" and idx + 1 < n:
            idx += 2
            continue
        if ch == '"':
            in_str = not in_str
            idx += 1
            continue
        if not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < n - 1:
                    return False
        idx += 1
    return depth == 0


def _has_top_level_space(expr: str) -> bool:
    depth = 0
    in_str = False
    idx = 0
    n = len(expr)
    while idx < n:
        ch = expr[idx]
        if ch == "\\" and idx + 1 < n:
            idx += 2
            continue
        if ch == '"':
            in_str = not in_str
            idx += 1
            continue
        if not in_str:
            if ch in "([{\u27e8":
                depth += 1
            elif ch in ")]}\u27e9" and depth > 0:
                depth -= 1
            elif ch.isspace() and depth == 0:
                return True
        idx += 1
    return False


def _consume_attached_scripts(src: str, pos: int) -> int:
    n = len(src)
    while pos < n:
        probe = pos
        while probe < n and src[probe].isspace():
            probe += 1
        if probe < n and src[probe] in "^_":
            arg = _consume_latex_arg(src, probe + 1)
            if arg is not None:
                pos = arg[1]
                continue
        break
    return pos


def _group_slash_numerator(out: list[str]) -> bool:
    """Wrap a multi-token multiplicative numerator left of '/' in (...) to prevent Typst mis-binding."""
    end = len(out)
    while end > 0 and not out[end - 1].strip():
        end -= 1
    if end == 0:
        return False

    depth = 0
    start = end
    j = end - 1
    while j >= 0:
        tok = out[j]
        stripped = tok.strip()
        if depth == 0 and stripped in _MATH_SLASH_BOUNDARY_TOKENS:
            break
        in_str = False
        crossed_open = False
        for ch in reversed(tok):
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if ch in ")]\u27e9":
                depth += 1
            elif ch in "([\u27e8":
                if depth == 0:
                    crossed_open = True
                    break
                depth -= 1
        if crossed_open:
            break
        start = j
        j -= 1

    while start < end and not out[start].strip():
        start += 1
    if start >= end:
        return False

    num_expr = "".join(out[start:end]).strip()
    if not num_expr or _is_outer_parenthesized(num_expr) or not _has_top_level_space(num_expr):
        return False

    out[start:] = [f"({num_expr})"]
    return True


def _convert_math_inner(expr: str, *, in_script: bool, warnings: list[str] | None) -> str:
    src = unicodedata.normalize("NFC", expr or "").strip()
    if not src:
        return ""

    # Convert structured environments first (cases, matrices, equation/gather/multline/aligned blocks).
    env_re = re.compile(
        r"\\begin\{(cases|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix|smallmatrix|array|"
        r"equation\*?|aligned|align\*?|gather\*?|gathered|multline\*?|split|eqnarray\*?|flalign\*?)\}"
        r"([\s\S]*?)"
        r"\\end\{\1\}"
    )
    while True:
        m_env = env_re.search(src)
        if not m_env:
            break
        replacement = _convert_env_block(m_env.group(1), m_env.group(2), warnings=warnings)
        src = src[: m_env.start()] + "\x00ENV:" + replacement + "\x00" + src[m_env.end() :]

    out: list[str] = []
    idx = 0
    n = len(src)
    prev_was_ident_cmd = False

    while idx < n:
        ch = src[idx]
        if ch == "\x00" and src.startswith("\x00ENV:", idx):
            end_marker = src.find("\x00", idx + 5)
            if end_marker != -1:
                _append_token(out, src[idx + 5 : end_marker])
                idx = end_marker + 1
                prev_was_ident_cmd = False
                continue

        if ch.isspace():
            if out and not out[-1].endswith(" "):
                out.append(" ")
            idx += 1
            prev_was_ident_cmd = False
            continue

        # Quote bare CJK runs inside math so Typst compiles cleanly with CJK text font.
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            m_cjk = re.match(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+", src[idx:])
            if m_cjk:
                _append_token(out, _typst_math_str(m_cjk.group(0)))
                idx += len(m_cjk.group(0))
                prev_was_ident_cmd = False
                continue

        if ch == "\\":
            if idx + 1 >= n:
                break
            nxt = src[idx + 1]
            if nxt == "\\":
                idx += 2
                m_opt = re.match(r"\s*\[[^\]]*\]", src[idx:])
                if m_opt:
                    idx += len(m_opt.group(0))
                out.append(" \\ ")
                prev_was_ident_cmd = False
                continue
            if nxt in "{}":
                out.append("\\" + nxt)
                idx += 2
                prev_was_ident_cmd = False
                continue
            if nxt == "|":
                _append_token(out, "||")
                idx += 2
                prev_was_ident_cmd = False
                continue
            if nxt in ",;:":
                _append_token(out, "thin", need_sep=bool(out and out[-1][-1:].isalnum()))
                idx += 2
                prev_was_ident_cmd = True
                continue
            if nxt == "!":
                idx += 2
                continue
            if nxt == " ":
                if out and not out[-1].endswith(" "):
                    out.append(" ")
                idx += 2
                prev_was_ident_cmd = False
                continue
            if nxt in "$#&_%":
                out.append("\\" + nxt)
                idx += 2
                prev_was_ident_cmd = False
                continue

            m_cmd = re.match(r"([A-Za-z]+)", src[idx + 1 :])
            if not m_cmd:
                out.append("\\" + nxt if nxt in "$#&_%\\" else nxt)
                idx += 2
                prev_was_ident_cmd = False
                continue
            cmd = m_cmd.group(1)
            idx += 1 + len(cmd)

            if cmd in _LATEX_STRIP_PREFIX_CMDS:
                if cmd in {"left", "right", "middle"}:
                    probe_i = idx
                    while probe_i < n and src[probe_i].isspace():
                        probe_i += 1
                    if probe_i < n and src[probe_i] == ".":
                        idx = probe_i + 1
                prev_was_ident_cmd = False
                continue

            if cmd in _LATEX_DROP_ONE_ARG_CMDS:
                arg = _consume_latex_arg(src, idx)
                if arg:
                    if cmd == "hspace":
                        _append_token(out, "quad", need_sep=True)
                    idx = arg[1]
                prev_was_ident_cmd = False
                continue

            if cmd == "textcolor":
                c_arg = _consume_latex_arg(src, idx)
                b_arg = _consume_latex_arg(src, c_arg[1]) if c_arg else None
                if b_arg:
                    _append_token(out, _convert_math_inner(b_arg[0], in_script=in_script, warnings=warnings))
                    idx = b_arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in {"frac", "dfrac", "tfrac", "cfrac"}:
                arg1 = _consume_latex_arg(src, idx)
                arg2 = _consume_latex_arg(src, arg1[1]) if arg1 else None
                if arg1 and arg2:
                    num = _convert_math_inner(arg1[0], in_script=False, warnings=warnings)
                    den = _convert_math_inner(arg2[0], in_script=False, warnings=warnings)
                    _append_token(out, f"({num})/({den})")
                    idx = arg2[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in {"binom", "dbinom", "tbinom"}:
                arg1 = _consume_latex_arg(src, idx)
                arg2 = _consume_latex_arg(src, arg1[1]) if arg1 else None
                if arg1 and arg2:
                    a1 = _convert_math_inner(arg1[0], in_script=False, warnings=warnings)
                    a2 = _convert_math_inner(arg2[0], in_script=False, warnings=warnings)
                    _append_token(out, f"binom({a1}, {a2})")
                    idx = arg2[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd == "sqrt":
                probe_i = idx
                while probe_i < n and src[probe_i].isspace():
                    probe_i += 1
                opt_root = _consume_balanced(src, probe_i, "[", "]")
                next_pos = opt_root[1] if opt_root else idx
                arg = _consume_latex_arg(src, next_pos)
                if arg:
                    inner = _convert_math_inner(arg[0], in_script=False, warnings=warnings)
                    if opt_root:
                        root_deg = _convert_math_inner(opt_root[0], in_script=True, warnings=warnings)
                        _append_token(out, f"root({root_deg}, {inner})")
                    else:
                        _append_token(out, f"sqrt({inner})")
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in {"overset", "stackrel"}:
                top_arg = _consume_latex_arg(src, idx)
                base_arg = _consume_latex_arg(src, top_arg[1]) if top_arg else None
                if top_arg and base_arg:
                    top_t = _convert_math_inner(top_arg[0], in_script=True, warnings=warnings)
                    base_t = _convert_math_inner(base_arg[0], in_script=in_script, warnings=warnings)
                    _append_token(out, f"limits({base_t})^({top_t})")
                    idx = base_arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd == "underset":
                bot_arg = _consume_latex_arg(src, idx)
                base_arg = _consume_latex_arg(src, bot_arg[1]) if bot_arg else None
                if bot_arg and base_arg:
                    bot_t = _convert_math_inner(bot_arg[0], in_script=True, warnings=warnings)
                    base_t = _convert_math_inner(base_arg[0], in_script=in_script, warnings=warnings)
                    _append_token(out, f"limits({base_t})_({bot_t})")
                    idx = base_arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in {"underbrace", "overbrace"}:
                arg = _consume_latex_arg(src, idx)
                if arg:
                    inner = _convert_math_inner(arg[0], in_script=False, warnings=warnings)
                    idx = arg[1]
                    probe = idx
                    while probe < n and src[probe].isspace():
                        probe += 1
                    expected_attach = "_" if cmd == "underbrace" else "^"
                    if probe < n and src[probe] == expected_attach:
                        lbl_arg = _consume_latex_arg(src, probe + 1)
                        if lbl_arg:
                            lbl_t = _convert_math_inner(lbl_arg[0], in_script=True, warnings=warnings)
                            _append_token(out, f"{cmd}({inner}, {lbl_t})")
                            idx = lbl_arg[1]
                            prev_was_ident_cmd = False
                            continue
                    _append_token(out, f"{cmd}({inner})")
                    prev_was_ident_cmd = False
                    continue

            if cmd == "xrightarrow":
                probe_i = idx
                while probe_i < n and src[probe_i].isspace():
                    probe_i += 1
                opt_below = _consume_balanced(src, probe_i, "[", "]")
                next_pos = opt_below[1] if opt_below else idx
                top_arg = _consume_latex_arg(src, next_pos)
                if top_arg:
                    top_t = _convert_math_inner(top_arg[0], in_script=True, warnings=warnings)
                    if opt_below:
                        bot_t = _convert_math_inner(opt_below[0], in_script=True, warnings=warnings)
                        _append_token(out, f"limits(arrow.r)^({top_t})_({bot_t})")
                    else:
                        _append_token(out, f"limits(arrow.r)^({top_t})")
                    idx = top_arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd == "pmod":
                arg = _consume_latex_arg(src, idx)
                if arg:
                    inner = _convert_math_inner(arg[0], in_script=False, warnings=warnings)
                    _append_token(out, f"(mod {inner})", need_sep=True)
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd == "operatorname":
                probe = idx
                while probe < n and src[probe].isspace():
                    probe += 1
                has_limits = False
                if probe < n and src[probe] == "*":
                    has_limits = True
                    probe += 1
                arg = _consume_latex_arg(src, probe)
                if arg:
                    lit = _typst_math_str(arg[0].strip())
                    rendered = f"op({lit}, limits: #true)" if has_limits else f"op({lit})"
                    _append_token(out, rendered)
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd == "mathrm":
                arg = _consume_latex_arg(src, idx)
                if arg:
                    raw_arg = arg[0].strip()
                    if _is_plain_text_arg(raw_arg):
                        _append_token(out, f"upright({_typst_math_str(raw_arg)})")
                    else:
                        inner = _convert_math_inner(raw_arg, in_script=in_script, warnings=warnings)
                        _append_token(out, f"upright({inner})")
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in _LATEX_TEXT_CMDS:
                arg = _consume_latex_arg(src, idx)
                if arg:
                    lit = _typst_math_str(arg[0])
                    wrapper = _LATEX_TEXT_CMDS[cmd]
                    rendered = f"{wrapper}({lit})" if wrapper else lit
                    _append_token(out, rendered)
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in _LATEX_WRAPPER_CMDS:
                arg = _consume_latex_arg(src, idx)
                if arg:
                    fn_name = _LATEX_WRAPPER_CMDS[cmd]
                    raw_arg = arg[0].strip()
                    if cmd in {"mathsf", "mathtt"} and _is_plain_text_arg(raw_arg) and len(raw_arg) >= 2:
                        inner = _typst_math_str(raw_arg)
                    elif cmd in {"mathbf", "boldsymbol", "bm"} and raw_arg.isalpha() and len(raw_arg) >= 3:
                        inner = _typst_math_str(raw_arg)
                    else:
                        inner = _convert_math_inner(raw_arg, in_script=in_script, warnings=warnings)
                    _append_token(out, f"{fn_name}({inner})")
                    idx = arg[1]
                    prev_was_ident_cmd = False
                    continue

            if cmd in {"bf", "rm", "it"}:
                # Legacy TeX switch inside a group like {\bf x}; skip bare switch safely.
                prev_was_ident_cmd = False
                continue

            if cmd in _LATEX_SYMBOLS:
                mapped = _LATEX_SYMBOLS[cmd]
                _append_token(out, mapped)
                prev_was_ident_cmd = bool(mapped) and mapped[-1].isalnum()
                continue

            # Unknown LaTeX command: never emit a bare identifier that crashes Typst.
            if warnings is not None:
                warnings.append(f"Unknown LaTeX math command \\{cmd} degraded to quoted text")
            _append_token(out, _typst_math_str(cmd))
            prev_was_ident_cmd = False
            continue

        if ch in "^_":
            if ch == "^":
                m_deg = re.match(r"\^\s*(?:\{\s*\\circ\s*\}|\\circ\b)", src[idx:])
                if m_deg:
                    _append_token(out, "degree")
                    idx += len(m_deg.group(0))
                    prev_was_ident_cmd = True
                    continue
            out.append(ch)
            idx += 1
            while idx < n and src[idx].isspace():
                idx += 1
            if idx < n and src[idx] == "{":
                grp = _consume_balanced(src, idx, "{", "}")
                if grp is not None:
                    inner = _convert_math_inner(grp[0], in_script=True, warnings=warnings)
                    out.append(f"({inner})" if inner else '("")')
                    idx = grp[1]
                    prev_was_ident_cmd = False
                    continue
            elif idx < n and src[idx].isalnum():
                # Single-character unbraced script token (LaTeX grammar: x_i, x^2).
                out.append(src[idx])
                idx += 1
                prev_was_ident_cmd = True
                continue
            prev_was_ident_cmd = False
            continue

        if ch == "{":
            grp = _consume_balanced(src, idx, "{", "}")
            if grp is not None:
                grp_raw = grp[0].strip()
                m_legacy = re.match(r"^\\(bf|rm|it)\b\s*([\s\S]*)$", grp_raw)
                if m_legacy:
                    legacy_fn = {"bf": "bold", "rm": "upright", "it": "italic"}[m_legacy.group(1)]
                    body_raw = m_legacy.group(2).strip()
                    if legacy_fn == "upright" and _is_plain_text_arg(body_raw):
                        _append_token(out, f"upright({_typst_math_str(body_raw)})")
                    else:
                        inner = _convert_math_inner(body_raw, in_script=in_script, warnings=warnings)
                        _append_token(out, f"{legacy_fn}({inner})")
                else:
                    inner = _convert_math_inner(grp_raw, in_script=in_script, warnings=warnings)
                    if inner:
                        _append_token(out, inner)
                idx = grp[1]
                prev_was_ident_cmd = False
                continue

        if ch == "$":
            out.append(r"\$")
            idx += 1
            prev_was_ident_cmd = False
            continue

        if ch in "#%":
            out.append("\\" + ch)
            idx += 1
            prev_was_ident_cmd = False
            continue

        if ch.isalpha():
            m_word = re.match(r"[A-Za-z]+", src[idx:])
            if m_word:
                word = m_word.group(0)
                converted = _convert_bare_word(word, in_script=in_script)
                _append_token(out, converted, need_sep=prev_was_ident_cmd)
                idx += len(word)
                prev_was_ident_cmd = bool(converted) and converted[-1].isalnum()
                continue

        if ch == "+" and not in_script:
            prev_c = _last_nonspace_char(out)
            next_c = src[idx + 1] if idx + 1 < n else ""
            if prev_c and prev_c not in "([,=^_&<>+-" and next_c and next_c not in ")]":
                if out and not out[-1].endswith(" "):
                    out.append(" ")
                out.append("+ ")
                idx += 1
                prev_was_ident_cmd = False
                continue

        if ch == "/":
            grouped_left = _group_slash_numerator(out)
            probe = idx + 1
            while probe < n and src[probe].isspace():
                probe += 1
            right_group: str | None = None
            right_end = probe
            m_partial = re.match(r"\\partial\b\s*([A-Za-z]+)", src[probe:])
            if m_partial:
                p_end = _consume_attached_scripts(src, probe + len(m_partial.group(0)))
                right_conv = _convert_math_inner(src[probe:p_end], in_script=in_script, warnings=warnings)
                if _has_top_level_space(right_conv) and not _is_outer_parenthesized(right_conv):
                    right_group = f"({right_conv})"
                    right_end = p_end
            else:
                m_rword = re.match(r"([A-Za-z]{2,})", src[probe:])
                if m_rword:
                    rword = m_rword.group(1)
                    rconv_word = _convert_bare_word(rword, in_script=in_script)
                    if _has_top_level_space(rconv_word):
                        r_end = _consume_attached_scripts(src, probe + len(rword))
                        right_conv = _convert_math_inner(src[probe:r_end], in_script=in_script, warnings=warnings)
                        if _has_top_level_space(right_conv) and not _is_outer_parenthesized(right_conv):
                            right_group = f"({right_conv})"
                            right_end = r_end
            if grouped_left or right_group is not None:
                while out and not out[-1].strip():
                    out.pop()
                out.append(" / ")
                if right_group is not None:
                    out.append(right_group)
                    idx = right_end
                else:
                    idx = probe
                prev_was_ident_cmd = False
                continue

        if prev_was_ident_cmd and ch.isdigit():
            out.append(" ")
        out.append(ch)
        prev_was_ident_cmd = False
        idx += 1

    collapsed = re.sub(r"[ \t]{2,}", " ", "".join(out))
    collapsed = re.sub(r"\(\s+", "(", collapsed)
    collapsed = re.sub(r"\s+\)", ")", collapsed)
    return collapsed.strip()


def convert_latex_math_block(
    expr: str,
    *,
    warnings: list[str] | None = None,
) -> tuple[str, str | None]:
    """Convert LaTeX math to Typst and return (typst_math, extracted_label_or_none)."""
    src = unicodedata.normalize("NFC", expr or "").strip()
    if not src:
        return "", None
    cleaned, extracted_label = _extract_math_directives(src, warnings=warnings)
    converted = _convert_math_inner(cleaned, in_script=False, warnings=warnings)
    return converted, extracted_label


def latex_math_to_typst(expr: str, *, warnings: list[str] | None = None) -> str:
    """Convert common LaTeX math constructs to clean, Typst 0.13/0.15-compatible math syntax."""
    converted, _ = convert_latex_math_block(expr, warnings=warnings)
    return converted


def _typst_str(value: str) -> str:
    escaped = (
        str(value or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "")
        .replace("\n", "\\n")
    )
    return f'"{escaped}"'


def _escape_typst_plain(text: str, *, at_line_start: bool = True) -> str:
    escaped = _TYPST_ESCAPE_RE.sub(lambda m: _TYPST_ESCAPE_MAP[m.group(0)], text)
    if at_line_start:
        escaped = _LINE_START_SYNTAX_RE.sub(r"\1\\\2", escaped)
    else:
        escaped = _AFTER_NEWLINE_SYNTAX_RE.sub(r"\1\\\2", escaped)
    return escaped


def _is_backslash_escaped(text: str, pos: int) -> bool:
    bs = 0
    k = pos - 1
    while k >= 0 and text[k] == "\\":
        bs += 1
        k -= 1
    return (bs % 2) == 1


def _has_later_unescaped_dollar_on_line(text: str, pos: int) -> bool:
    idx = pos
    n = len(text)
    while idx < n and text[idx] != "\n":
        if text[idx] == "\\" and idx + 1 < n:
            idx += 2
            continue
        if text[idx] == "$":
            return True
        idx += 1
    return False


def _looks_like_currency_collision(body: str, text: str, after_close_pos: int) -> bool:
    """Detect when a currency '$100' collides with a later math opening '$' on the same line."""
    m_num = _CURRENCY_NUM_PREFIX_RE.match(body)
    if not m_num:
        return False
    tail = body[m_num.end() :]
    if not tail:
        return False
    if tail[-1] in "，。；：、（【([":
        return True
    if _MATH_OP_HINT_RE.search(tail):
        return False
    if tail[-1] in ",.;:":
        return True
    if _has_later_unescaped_dollar_on_line(text, after_close_pos):
        return True
    return False


def _find_inline_math_end(text: str, start: int) -> int | None:
    """Return index right after closing '$' for valid inline math, or None for currency/unclosed."""
    n = len(text)
    if start >= n or text[start] != "$" or text.startswith("$$", start):
        return None
    if start + 1 >= n or text[start + 1].isspace():
        return None
    j = start + 1
    while j < n:
        ch = text[j]
        if ch == "\n":
            return None
        if ch == "\\" and j + 1 < n:
            j += 2
            continue
        if ch == "$":
            body = text[start + 1 : j]
            if not body or body[-1].isspace():
                return None
            after_ch = text[j + 1] if j + 1 < n else ""
            if after_ch.isdigit():
                return None
            if _looks_like_currency_collision(body, text, j + 1):
                return None
            return j + 1
        j += 1
    return None


def _format_unresolved_ref(cmd: str, raw_lbl: str, *, english: bool) -> str:
    m_pre = re.match(r"^(eq|fig|tab|tbl|sec|alg):(.+)$", raw_lbl, re.IGNORECASE)
    prefix = m_pre.group(1).lower() if m_pre else ("eq" if cmd == "eqref" else "")
    short = (m_pre.group(2) if m_pre else raw_lbl).strip()
    short_esc = _escape_typst_plain(short, at_line_start=False)
    is_numeric = bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)*[a-z]?", short, re.IGNORECASE))
    if cmd == "eqref" or prefix == "eq":
        if is_numeric:
            return f"({short_esc})"
        return f"Eq. ({short_esc})" if english else f"式({short_esc})"
    if prefix == "fig":
        return f"Figure {short_esc}" if english else f"图 {short_esc}"
    if prefix in {"tab", "tbl"}:
        return f"Table {short_esc}" if english else f"表 {short_esc}"
    if prefix == "sec":
        return f"Section {short_esc}" if english else f"第 {short_esc} 节"
    if prefix == "alg":
        return f"Algorithm {short_esc}" if english else f"算法 {short_esc}"
    return short_esc


def _format_typst_ref(
    cmd: str,
    raw_lbl: str,
    *,
    prev_ch: str,
    next_ch: str,
    next2_ch: str,
    known_labels: set[str] | None,
    english: bool,
    warnings: list[str] | None,
) -> str:
    sanitized = _sanitize_typst_label(raw_lbl)
    resolved: str | None = None
    if known_labels and sanitized:
        if sanitized in known_labels:
            resolved = sanitized
        elif cmd == "eqref" and f"eq:{sanitized}" in known_labels:
            resolved = f"eq:{sanitized}"

    if resolved is not None:
        prev_safe = not (prev_ch and prev_ch.isascii() and prev_ch.isalnum())
        next_safe = (
            not next_ch
            or next_ch.isspace()
            or next_ch in ",;!?)]}，。；：！？、）］】”’\"'"
            or (next_ch == "." and not (next2_ch and next2_ch.isalnum()))
        )
        if prev_safe and next_safe:
            return f"@{resolved}"
        if next_ch in "([.":
            return f"#{{ref(<{resolved}>)}}"
        return f"#ref(<{resolved}>)"

    if warnings is not None:
        warnings.append(f"Unresolved LaTeX reference \\{cmd}{{{raw_lbl}}} degraded to readable text")
    return _format_unresolved_ref(cmd, raw_lbl, english=english)


def _format_typst_inline(
    text: str,
    *,
    warnings: list[str] | None = None,
    known_labels: set[str] | None = None,
    english: bool = False,
) -> str:
    raw = text or ""
    for src, dst in CIRCLED_NUMBERS:
        raw = raw.replace(src, dst)
    raw = unicodedata.normalize("NFC", raw).replace("\u00a0", " ")

    out: list[str] = []
    plain_buf: list[str] = []

    def _flush_plain() -> None:
        if not plain_buf:
            return
        chunk = "".join(plain_buf)
        plain_buf.clear()
        at_line_start = (not out) or out[-1].endswith("\n")
        out.append(_escape_typst_plain(chunk, at_line_start=at_line_start))

    pos = 0
    n = len(raw)
    while pos < n:
        ch = raw[pos]

        # 1. Inline code `...`
        if ch == "`":
            m_code = re.match(r"`([^`\n]+)`", raw[pos:])
            if m_code:
                _flush_plain()
                code_body = m_code.group(1)
                out.append(f"#raw({_typst_str(code_body)})" if "`" in code_body else f"`{code_body}`")
                pos += len(m_code.group(0))
                continue

        # 2. C-style block comment /*...*/ (must not trigger italic)
        if ch == "/" and pos + 1 < n and raw[pos + 1] == "*":
            m_comment = re.match(r"/\*[^\n]*?\*/", raw[pos:])
            if m_comment:
                _flush_plain()
                at_line_start = (not out) or out[-1].endswith("\n")
                out.append(_escape_typst_plain(m_comment.group(0), at_line_start=at_line_start))
                pos += len(m_comment.group(0))
                continue

        # 3. Display math $$...$$ or inline math $...$ (protecting currency amounts like $100 and $200)
        if ch == "$" and not _is_backslash_escaped(raw, pos):
            if raw.startswith("$$", pos):
                m_dmath = re.match(r"\$\$((?:\\.|(?!\$\$)[\s\S])+?)\$\$", raw[pos:])
                if m_dmath:
                    _flush_plain()
                    eq_body, _ = convert_latex_math_block(m_dmath.group(1), warnings=warnings)
                    out.append(f"$ {eq_body} $")
                    pos += len(m_dmath.group(0))
                    continue
            else:
                end_math = _find_inline_math_end(raw, pos)
                if end_math is not None:
                    _flush_plain()
                    eq_body, _ = convert_latex_math_block(raw[pos + 1 : end_math - 1], warnings=warnings)
                    out.append(f"${eq_body}$")
                    pos = end_math
                    continue

        # 4. LaTeX cross-references in prose (\eqref{...}, \ref{...}, etc.) and Markdown \$
        if ch == "\\" and not _is_backslash_escaped(raw, pos):
            m_ref = _LATEX_PROSE_REF_RE.match(raw, pos)
            if m_ref:
                _flush_plain()
                end_pos = m_ref.end()
                out.append(
                    _format_typst_ref(
                        m_ref.group(1),
                        m_ref.group(2).strip(),
                        prev_ch=raw[pos - 1] if pos > 0 else "",
                        next_ch=raw[end_pos] if end_pos < n else "",
                        next2_ch=raw[end_pos + 1] if end_pos + 1 < n else "",
                        known_labels=known_labels,
                        english=english,
                        warnings=warnings,
                    )
                )
                pos = end_pos
                continue
            if pos + 1 < n and raw[pos + 1] == "$":
                _flush_plain()
                out.append(r"\$")
                pos += 2
                continue

        # 5. Markdown emphasis (***bold italic***, **bold**, *italic* without touching */ or /*)
        if ch == "*":
            if raw.startswith("***", pos):
                m_bi = re.match(r"\*\*\*([^*\n]+)\*\*\*", raw[pos:])
                if m_bi:
                    _flush_plain()
                    inner = _format_typst_inline(
                        m_bi.group(1), warnings=warnings, known_labels=known_labels, english=english
                    )
                    out.append(f"_*{inner}*_")
                    pos += len(m_bi.group(0))
                    continue
            if raw.startswith("**", pos):
                m_b = re.match(r"\*\*([^*\n]+)\*\*", raw[pos:])
                if m_b:
                    _flush_plain()
                    inner = _format_typst_inline(
                        m_b.group(1), warnings=warnings, known_labels=known_labels, english=english
                    )
                    out.append(f"*{inner}*")
                    pos += len(m_b.group(0))
                    continue
            prev_ch = raw[pos - 1] if pos > 0 else ""
            next_ch = raw[pos + 1] if pos + 1 < n else ""
            if prev_ch not in "*/" and next_ch and next_ch not in "*/ \t\r\n":
                m_it = re.match(r"\*([^*\n]+?)(?<![*/\s])\*(?![*/])", raw[pos:])
                if m_it:
                    _flush_plain()
                    inner = _format_typst_inline(
                        m_it.group(1), warnings=warnings, known_labels=known_labels, english=english
                    )
                    out.append(f"_{inner}_")
                    pos += len(m_it.group(0))
                    continue

        # 6. Markdown links [label](https://...)
        if ch == "[":
            m_link = re.match(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", raw[pos:])
            if m_link:
                _flush_plain()
                link_label = _format_typst_inline(
                    m_link.group(1), warnings=warnings, known_labels=known_labels, english=english
                )
                out.append(f"#link({_typst_str(m_link.group(2))})[{link_label}]")
                pos += len(m_link.group(0))
                continue

        plain_buf.append(ch)
        pos += 1

    _flush_plain()
    return "".join(out)


def _format_typst_array(items: list[str]) -> str:
    if not items:
        return "()"
    return "(" + ", ".join(items) + ",)"


def _split_md_table_row(line: str) -> list[str]:
    """Split a GFM table row while preserving escaped \\| and pipes inside $...$ or `...`."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not _is_backslash_escaped(s, len(s) - 1):
        s = s[:-1]

    cells: list[str] = []
    buf: list[str] = []
    pos = 0
    n = len(s)
    while pos < n:
        ch = s[pos]
        if ch == "`":
            m_code = re.match(r"`+[^`\n]*?`+", s[pos:])
            if m_code:
                buf.append(m_code.group(0))
                pos += len(m_code.group(0))
                continue
        if ch == "$" and not _is_backslash_escaped(s, pos):
            if s.startswith("$$", pos):
                m_dmath = re.match(r"\$\$(?:\\.|(?!\$\$).)+?\$\$", s[pos:])
                if m_dmath:
                    buf.append(m_dmath.group(0))
                    pos += len(m_dmath.group(0))
                    continue
            else:
                end_math = _find_inline_math_end(s, pos)
                if end_math is not None:
                    buf.append(s[pos:end_math])
                    pos = end_math
                    continue
        if ch == "\\" and pos + 1 < n and s[pos + 1] == "|":
            buf.append("|")
            pos += 2
            continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf = []
            pos += 1
            continue
        buf.append(ch)
        pos += 1
    cells.append("".join(buf).strip())
    return cells


def _md_table_to_typst(
    block: str,
    caption: str,
    *,
    label: str | None = None,
    english: bool = False,
    warnings: list[str] | None = None,
    known_labels: set[str] | None = None,
) -> str:
    lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
    rows: list[list[str]] = []
    for line in lines:
        if re.search(r"^\s*\|?\s*:?-{3,}", line):
            continue
        rows.append(_split_md_table_row(line))
    if not rows:
        return _format_typst_inline(block, warnings=warnings, known_labels=known_labels, english=english)
    width = max(len(row) for row in rows)
    aligned = [row + [""] * (width - len(row)) for row in rows]
    headers = [
        f"[{_format_typst_inline(cell, warnings=warnings, known_labels=known_labels, english=english)}]"
        for cell in aligned[0]
    ]
    body_rows = [
        _format_typst_array(
            [
                f"[{_format_typst_inline(cell, warnings=warnings, known_labels=known_labels, english=english)}]"
                for cell in row
            ]
        )
        for row in aligned[1:]
    ]
    title = re.sub(
        r"^(?:表\s*(?:[0-9]+|[一二三四五六七八九十]+)|Table\s*[0-9]+(?:\.[0-9]+)*)(?:\s+|[：:、.\-—]\s*)",
        "",
        caption,
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if title.casefold() in {"table", "表"}:
        title = ""
    cap_text = (
        _format_typst_inline(title, warnings=warnings, known_labels=known_labels, english=english)
        if title
        else ("Summary Table" if english else "数据汇总表")
    )
    rows_literal = "(\n" + "\n".join(f"    {row}," for row in body_rows) + "\n  )" if body_rows else "()"
    call = (
        "#qimen-table(\n"
        f"  caption: [{cap_text}],\n"
        f"  headers: {_format_typst_array(headers)},\n"
        f"  rows: {rows_literal},\n"
        ")"
    )
    return f"{call} <{label}>" if label else call


def _cleanup_stale_hashed_images(dest_img: Path) -> None:
    """Remove stale `<stem>_<8hex><suffix>` copies left by earlier runs in the same directory."""
    parent = dest_img.parent
    if not parent.is_dir():
        return
    prefix = f"{dest_img.stem}_"
    suffix_low = dest_img.suffix.lower()
    for sibling in parent.iterdir():
        if not sibling.is_file() or sibling == dest_img:
            continue
        if sibling.suffix.lower() != suffix_low:
            continue
        if sibling.stem.startswith(prefix) and _HASHED_IMAGE_RE.search(sibling.stem):
            base_part = sibling.stem[:-9]
            if base_part == dest_img.stem:
                try:
                    sibling.unlink()
                except OSError:
                    pass


def _resolve_typst_image(
    raw_path: str,
    base_dir: Path | None,
    output_dir: Path | None,
    *,
    image_prefix: str = "",
    doc_state: dict[str, Any] | None = None,
) -> str:
    cleaned = raw_path.strip().replace("\\", "/")
    candidates: list[Path] = []
    raw_p = Path(cleaned)
    bases = [base_dir] if base_dir is not None else []
    for base in bases:
        cand = raw_p if raw_p.is_absolute() else (base / raw_p)
        if cand.suffix.lower() in _TYPST_IMAGE_SUFFIXES:
            candidates.append(cand)
        candidates.append(cand.with_suffix(".svg"))
        candidates.append(cand.with_suffix(".png"))
        if cand.parent.name == "pdf":
            candidates.append(cand.parent.parent / "svg" / f"{cand.stem}.svg")
            candidates.append(cand.parent.parent / "png" / f"{cand.stem}.png")
    if not bases and raw_p.is_file() and raw_p.suffix.lower() in _TYPST_IMAGE_SUFFIXES:
        candidates.append(raw_p)

    src_img = next(
        (p for p in candidates if p.is_file() and p.suffix.lower() in _TYPST_IMAGE_SUFFIXES),
        None,
    )
    if src_img is not None and output_dir is not None:
        out_root = Path(output_dir).resolve()
        rel_candidate = Path(cleaned).with_suffix(src_img.suffix)
        if rel_candidate.is_absolute() or ".." in rel_candidate.parts:
            rel_dest = Path("figures") / src_img.name
        else:
            rel_dest = rel_candidate
        dest_img = (out_root / rel_dest).resolve()
        if not dest_img.is_relative_to(out_root):
            rel_dest = Path("figures") / src_img.name
            dest_img = (out_root / rel_dest).resolve()
        src_resolved = src_img.resolve()

        copied_map: dict[Path, Path] = (
            doc_state.setdefault("copied_images", {}) if doc_state is not None else {}
        )
        prev_src = copied_map.get(dest_img)
        if prev_src is not None and prev_src != src_resolved:
            # Collision between two distinct source images within the same export run.
            path_tag = hashlib.sha256(str(src_resolved).encode("utf-8")).hexdigest()[:8]
            rel_dest = rel_dest.parent / f"{src_img.stem}_{path_tag}{src_img.suffix}"
            dest_img = (out_root / rel_dest).resolve()
        else:
            _cleanup_stale_hashed_images(dest_img)

        dest_img.parent.mkdir(parents=True, exist_ok=True)
        if dest_img != src_resolved:
            shutil.copy2(src_resolved, dest_img)
        copied_map[dest_img] = src_resolved
        return f"{image_prefix}{rel_dest.as_posix()}"

    safe_rel = Path("figures") / raw_p.name if (raw_p.is_absolute() or ".." in raw_p.parts) else raw_p
    return f"{image_prefix}{safe_rel.as_posix()}"


def _wrap_typst_memo(body_typst: str, meta: dict[str, str], *, team_number: str = "T0000") -> str:
    to_val = _typst_str(meta.get("to") or "Decision Maker / Operations Director")
    from_val = _typst_str(meta.get("from") or f"Team #{team_number}")
    date_val = _typst_str(meta.get("date") or "2026")
    subj_val = _typst_str(meta.get("subject") or "Actionable Policy and Operational Recommendations")
    inner = (body_typst or "").strip()
    return (
        "#qimen-memo(\n"
        f"  to: {to_val},\n"
        f"  from: {from_val},\n"
        f"  date: {date_val},\n"
        f"  subject: {subj_val},\n"
        ")[\n"
        f"{inner}\n"
        "]"
    )


def _allocate_unique_label(preferred: str, used: set[str]) -> str:
    if preferred not in used:
        used.add(preferred)
        return preferred
    suffix = 2
    while f"{preferred}-{suffix}" in used:
        suffix += 1
    unique = f"{preferred}-{suffix}"
    used.add(unique)
    return unique


def _collect_block_labels(
    md_text: str,
    *,
    include_auto_floats: bool,
    state: dict[str, Any],
) -> None:
    """Pre-scan Markdown blocks to collect every Typst <label> that will be emitted."""
    if not md_text:
        return
    known: set[str] = state["known_labels"]
    used_eqs: set[str] = state["eq_labels"]
    used_figs: set[str] = state["fig_labels"]
    used_tabs: set[str] = state["tab_labels"]

    pending_caption = ""
    blocks = _split_markdown_blocks(md_text)
    skip_until = -1
    for index, block in enumerate(blocks):
        if index < skip_until:
            continue
        if re.match(r"^( {0,3})(`{3,}|~{3,})([A-Za-z0-9_+-]*)", block):
            continue
        raw = block.strip()
        if not raw:
            continue

        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw)
        if img_match:
            if include_auto_floats:
                caption = img_match.group(1).strip()
                m_fnum = re.match(r"^(?:图|(?:Figure|Fig\.?))\s*([0-9]+)", caption, re.IGNORECASE)
                fig_idx = int(state.get("figure_count", 0)) + 1
                state["figure_count"] = fig_idx
                preferred = f"fig:{m_fnum.group(1)}" if m_fnum else f"fig:{fig_idx}"
                known.add(_allocate_unique_label(preferred, used_figs))
            continue

        is_display_math = (raw.startswith("$$") and raw.endswith("$$")) or bool(
            _STANDALONE_DISPLAY_ENV_RE.fullmatch(raw)
        )
        if is_display_math:
            inner_tex = raw[2:-2] if (raw.startswith("$$") and raw.endswith("$$")) else raw
            _, raw_eq_lbl = _extract_math_directives(unicodedata.normalize("NFC", inner_tex).strip(), warnings=None)
            if index + 1 < len(blocks):
                eq_match = re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", blocks[index + 1].strip())
                if eq_match:
                    if not raw_eq_lbl:
                        candidate = eq_match.group(1)
                        raw_eq_lbl = candidate if candidate.startswith("eq:") else f"eq:{candidate}"
                    skip_until = index + 2
            if raw_eq_lbl:
                if include_auto_floats:
                    raw_eq_lbl = _allocate_unique_label(raw_eq_lbl, used_eqs)
                known.add(raw_eq_lbl)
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
            cap = pending_caption or (first if not first.startswith("|") and "---" not in first else "Table")
            pending_caption = ""
            if include_auto_floats:
                m_tnum = re.match(r"^(?:表|Table)\s*([0-9]+)", cap, re.IGNORECASE)
                tab_idx = int(state.get("table_count", 0)) + 1
                state["table_count"] = tab_idx
                preferred = f"tab:{m_tnum.group(1)}" if m_tnum else f"tab:{tab_idx}"
                known.add(_allocate_unique_label(preferred, used_tabs))
            continue

        m_head = re.match(r"^(#{1,4})\s+(.+)$", raw.splitlines()[0])
        if m_head:
            _, _, rest = raw[len(m_head.group(1)) + 1 :].partition("\n")
            if rest.strip():
                _collect_block_labels(rest.strip(), include_auto_floats=include_auto_floats, state=state)
            continue


def _collect_document_labels(
    md_chunks: list[str],
    *,
    include_auto_floats: bool,
) -> set[str]:
    state: dict[str, Any] = {
        "known_labels": set(),
        "eq_labels": set(),
        "fig_labels": set(),
        "tab_labels": set(),
        "figure_count": 0,
        "table_count": 0,
    }
    for chunk in md_chunks:
        _collect_block_labels(chunk, include_auto_floats=include_auto_floats, state=state)
    return state["known_labels"]


def _render_blocks_to_typst(
    md_text: str,
    *,
    base_dir: Path | None = None,
    output_dir: Path | None = None,
    english: bool = False,
    doc_state: dict[str, Any] | None = None,
    image_prefix: str = "",
    in_references: bool = False,
    known_labels: set[str] | None = None,
) -> str:
    if not md_text:
        return ""
    conv_warnings: list[str] | None = (
        doc_state.setdefault("conversion_warnings", []) if doc_state is not None else None
    )
    active_labels: set[str] | None = known_labels
    if active_labels is None and doc_state is not None:
        raw_known = doc_state.get("known_labels")
        if isinstance(raw_known, set):
            active_labels = raw_known
    chunks: list[str] = []
    pending_caption = ""
    blocks = _split_markdown_blocks(md_text)
    skip_until = -1

    for index, block in enumerate(blocks):
        if index < skip_until:
            continue
        m_fence = re.match(r"^( {0,3})(`{3,}|~{3,})([A-Za-z0-9_+-]*)", block)
        if m_fence:
            indent_len = len(m_fence.group(1))
            lang = m_fence.group(3).strip()
            code_lines = block.splitlines()
            body_lines = code_lines[1:-1] if len(code_lines) >= 2 else []
            if indent_len > 0:
                body_lines = [re.sub(rf"^ {{0,{indent_len}}}", "", ln) for ln in body_lines]
            inner = "\n".join(body_lines)
            max_ticks = max((len(m.group(0)) for m in re.finditer(r"`+", inner)), default=0)
            fence = "`" * max(3, max_ticks + 1)
            chunks.append(f"{fence}{lang}\n{inner}\n{fence}")
            continue

        raw = block.strip()
        if not raw:
            continue

        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw)
        if img_match:
            caption = img_match.group(1).strip()
            typ_img = _resolve_typst_image(
                img_match.group(2),
                base_dir,
                output_dir,
                image_prefix=image_prefix,
                doc_state=doc_state,
            )
            cap_clean = re.sub(
                r"^(?:图\s*[0-9]+(?:\.[0-9]+)*|(?:Figure|Fig\.?)\s*[0-9]+(?:\.[0-9]+)*)\s*[：:.\-—\s]*",
                "",
                caption,
                flags=re.IGNORECASE,
            ).strip() or caption
            fig_label = ""
            if doc_state is not None:
                m_fnum = re.match(r"^(?:图|(?:Figure|Fig\.?))\s*([0-9]+)", caption, re.IGNORECASE)
                fig_idx = int(doc_state.get("figure_count", 0)) + 1
                doc_state["figure_count"] = fig_idx
                used_figs: set[str] = doc_state.setdefault("fig_labels", set())
                preferred = f"fig:{m_fnum.group(1)}" if m_fnum else f"fig:{fig_idx}"
                fig_lbl = _allocate_unique_label(preferred, used_figs)
                fig_label = f" <{fig_lbl}>"
                if not cap_clean:
                    cap_clean = f"Figure {fig_idx}" if english else f"图{fig_idx}"
            cap_arg = (
                f", caption: [{_format_typst_inline(cap_clean, warnings=conv_warnings, known_labels=active_labels, english=english)}]"
                if cap_clean
                else ""
            )
            chunks.append(f"#figure(image({_typst_str(typ_img)}, width: 88%){cap_arg}){fig_label}")
            continue

        is_display_math = (raw.startswith("$$") and raw.endswith("$$")) or bool(
            _STANDALONE_DISPLAY_ENV_RE.fullmatch(raw)
        )
        if is_display_math:
            inner_tex = raw[2:-2] if (raw.startswith("$$") and raw.endswith("$$")) else raw
            eq_body, inline_lbl = convert_latex_math_block(inner_tex, warnings=conv_warnings)
            raw_eq_lbl = inline_lbl
            if index + 1 < len(blocks):
                eq_match = re.fullmatch(r"[（(]([A-Za-z0-9_.:-]+)[）)]", blocks[index + 1].strip())
                if eq_match:
                    if not raw_eq_lbl:
                        candidate = eq_match.group(1)
                        raw_eq_lbl = candidate if candidate.startswith("eq:") else f"eq:{candidate}"
                    skip_until = index + 2
            eq_label = ""
            if raw_eq_lbl:
                if doc_state is not None:
                    used_eqs: set[str] = doc_state.setdefault("eq_labels", set())
                    raw_eq_lbl = _allocate_unique_label(raw_eq_lbl, used_eqs)
                eq_label = f" <{raw_eq_lbl}>"
            chunks.append(f"$ {eq_body} ${eq_label}")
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
                preferred = f"tab:{m_tnum.group(1)}" if m_tnum else f"tab:{tab_idx}"
                tab_lbl = _allocate_unique_label(preferred, used_tabs)
            chunks.append(
                _md_table_to_typst(
                    raw,
                    cap,
                    label=tab_lbl,
                    english=english,
                    warnings=conv_warnings,
                    known_labels=active_labels,
                )
            )
            continue

        m_head = re.match(r"^(#{1,4})\s+(.+)$", raw.splitlines()[0])
        if m_head:
            level = len(m_head.group(1))
            title, _, rest = raw[len(m_head.group(1)) + 1 :].partition("\n")
            typ_level = min(3, max(1, level - 1 if level >= 2 else 1))
            chunks.append(
                f"{'=' * typ_level} {_format_typst_inline(_strip_heading_number(title), warnings=conv_warnings, known_labels=active_labels, english=english)}"
            )
            if rest.strip():
                chunks.append(
                    _render_blocks_to_typst(
                        rest.strip(),
                        base_dir=base_dir,
                        output_dir=output_dir,
                        english=english,
                        doc_state=doc_state,
                        image_prefix=image_prefix,
                        in_references=in_references,
                        known_labels=active_labels,
                    )
                )
            continue

        nonempty = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if nonempty and all(ln.startswith(">") for ln in nonempty):
            quote_body = "\n".join(
                _format_typst_inline(
                    re.sub(r"^>\s*", "", ln), warnings=conv_warnings, known_labels=active_labels, english=english
                )
                for ln in nonempty
            )
            chunks.append(f"#quote(block: true)[{quote_body}]")
            continue
        if nonempty and all(re.match(r"^[-*]\s+", ln) for ln in nonempty):
            items = []
            for ln in nonempty:
                item_body = re.sub(r"^[-*]\s+", "", ln)
                items.append(
                    f"- {_format_typst_inline(item_body, warnings=conv_warnings, known_labels=active_labels, english=english)}"
                )
            chunks.append("\n".join(items))
            continue
        if nonempty and all(re.match(r"^\d+[.)、]\s+", ln) for ln in nonempty):
            items = []
            for ln in nonempty:
                item_body = re.sub(r"^\d+[.)、]\s+", "", ln)
                items.append(
                    f"+ {_format_typst_inline(item_body, warnings=conv_warnings, known_labels=active_labels, english=english)}"
                )
            chunks.append("\n".join(items))
            continue
        if nonempty and _REF_BRACKET_ITEM_RE.match(nonempty[0]) and (
            in_references or sum(1 for ln in nonempty if _REF_BRACKET_ITEM_RE.match(ln)) >= 2
        ):
            ref_entries: list[str] = []
            for ln in nonempty:
                if _REF_BRACKET_ITEM_RE.match(ln):
                    ref_entries.append(ln)
                elif ref_entries:
                    ref_entries[-1] = f"{ref_entries[-1]} {ln}"
                else:
                    ref_entries.append(ln)
            formatted_refs = [
                "#par(first-line-indent: 0pt, hanging-indent: 1.8em)"
                f"[{_format_typst_inline(entry, warnings=conv_warnings, known_labels=active_labels, english=english)}]"
                for entry in ref_entries
            ]
            chunks.append("\n\n".join(formatted_refs))
            continue

        chunks.append(
            _format_typst_inline(raw, warnings=conv_warnings, known_labels=active_labels, english=english)
        )

    return "\n\n".join(c for c in chunks if c)


def markdown_to_typst(
    md_text: str,
    *,
    base_dir: Path | None = None,
    output_dir: Path | None = None,
    english: bool = False,
    doc_state: dict[str, Any] | None = None,
    image_prefix: str = "",
    team_number: str = "T0000",
    contest_year: str = "2026",
) -> str:
    """Convert Markdown prose, math, tables, figures, lists, and English memos to Typst."""
    if not md_text:
        return ""
    conv_warnings: list[str] | None = (
        doc_state.setdefault("conversion_warnings", []) if doc_state is not None else None
    )
    preamble, sections = _split_top_level_sections(md_text)
    if not sections:
        known_labels = _collect_document_labels([md_text], include_auto_floats=(doc_state is not None))
        if doc_state is not None:
            known_labels |= set(doc_state.get("known_labels") or ())
            doc_state["known_labels"] = known_labels
        return _render_blocks_to_typst(
            md_text,
            base_dir=base_dir,
            output_dir=output_dir,
            english=english,
            doc_state=doc_state,
            image_prefix=image_prefix,
            known_labels=known_labels,
        )

    label_chunks: list[str] = []
    if preamble.strip():
        label_chunks.append(preamble)
    prepared_sections: list[tuple[str, str, bool, bool, dict[str, str] | None]] = []
    for raw_heading, content in sections:
        clean_h = _strip_heading_number(raw_heading)
        if english:
            clean_h = translate_heading_to_english(clean_h)
        is_ref = (clean_h.casefold() in _ENGLISH_REF_HEADS) if english else (clean_h == "参考文献")
        is_memo = english and is_english_memo_heading(clean_h)
        if is_memo:
            meta, body_md = extract_memo_metadata(content, heading=clean_h, default_date=str(contest_year))
            label_chunks.append(body_md)
            prepared_sections.append((clean_h, body_md, is_ref, True, meta))
        else:
            label_chunks.append(content)
            prepared_sections.append((clean_h, content, is_ref, False, None))

    known_labels = _collect_document_labels(label_chunks, include_auto_floats=(doc_state is not None))
    if doc_state is not None:
        known_labels |= set(doc_state.get("known_labels") or ())
        doc_state["known_labels"] = known_labels

    parts: list[str] = []
    if preamble.strip():
        parts.append(
            _render_blocks_to_typst(
                preamble,
                base_dir=base_dir,
                output_dir=output_dir,
                english=english,
                doc_state=doc_state,
                image_prefix=image_prefix,
                known_labels=known_labels,
            )
        )
    for clean_h, sec_body_md, is_ref, is_memo, memo_meta in prepared_sections:
        unnumbered = is_ref or (
            clean_h.casefold().startswith(_ENGLISH_UNNUMBERED_PREFIXES)
            if english
            else clean_h.startswith(("附录", "AI", "人工智能"))
        )
        head_line = (
            f"#heading(level: 1, numbering: none)[{_format_typst_inline(clean_h, warnings=conv_warnings, known_labels=known_labels, english=english)}]"
            if unnumbered
            else f"= {_format_typst_inline(clean_h, warnings=conv_warnings, known_labels=known_labels, english=english)}"
        )
        if is_memo and memo_meta is not None:
            rendered = _render_blocks_to_typst(
                sec_body_md,
                base_dir=base_dir,
                output_dir=output_dir,
                english=english,
                doc_state=doc_state,
                image_prefix=image_prefix,
                known_labels=known_labels,
            )
            parts.append(f"{head_line}\n\n{_wrap_typst_memo(rendered, memo_meta, team_number=team_number)}")
        else:
            rendered = _render_blocks_to_typst(
                sec_body_md,
                base_dir=base_dir,
                output_dir=output_dir,
                english=english,
                doc_state=doc_state,
                image_prefix=image_prefix,
                in_references=is_ref,
                known_labels=known_labels,
            )
            parts.append(f"{head_line}\n\n{rendered}" if rendered else head_line)
    return "\n\n".join(p for p in parts if p)


def _hash_typst_source_bundle(project_dir: Path) -> tuple[str, dict[str, str]]:
    digest = hashlib.sha256()
    files: dict[str, str] = {}
    if project_dir.is_dir():
        for path in sorted(project_dir.rglob("*.typ")):
            if path.is_file():
                rel = path.relative_to(project_dir).as_posix()
                file_sha = sha256_file(path)
                files[rel] = file_sha
                digest.update(f"{rel}:{file_sha}\n".encode("utf-8"))
    return digest.hexdigest(), files


def _write_build_report(
    build_report_path: Path,
    *,
    ok: bool,
    status: str,
    main_typ: str,
    output_pdf: str | None,
    pdf_sha256: str | None,
    source_bundle_sha256: str,
    source_files: dict[str, str],
    typst_version: str | None,
    executable: str | None,
    command: list[str] | None,
    exit_code: int | None,
    stdout: str,
    stderr: str,
    install_hint: str,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "ok": ok,
        "status": status,
        "main_typ": main_typ,
        "output_pdf": output_pdf,
        "pdf_sha256": pdf_sha256,
        "source_bundle_sha256": source_bundle_sha256,
        "source_files": source_files,
        "typst_version": typst_version,
        "executable": executable,
        "command": command,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "install_hint": install_hint,
        "build_report": str(build_report_path),
        "generated_at": utc_now(),
    }
    write_json(build_report_path, report)
    return report


def compile_typst_project(
    main_typ: Path,
    output_pdf: Path,
    *,
    typst_bin: str | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Compile main.typ to PDF and write typst-build.json with source/PDF SHA-256 bindings."""
    main_typ = Path(main_typ)
    output_pdf = Path(output_pdf)
    build_report_path = output_pdf.parent / "typst-build.json"
    bundle_sha, source_files = _hash_typst_source_bundle(main_typ.parent)
    probe = discover_typst(explicit_bin=typst_bin)

    if not probe["available"]:
        return _write_build_report(
            build_report_path,
            ok=False,
            status="TYPST_UNAVAILABLE",
            main_typ=main_typ.name,
            output_pdf=None,
            pdf_sha256=None,
            source_bundle_sha256=bundle_sha,
            source_files=source_files,
            typst_version=None,
            executable=None,
            command=None,
            exit_code=None,
            stdout="",
            stderr="",
            install_hint=probe["install_hint"],
        )

    if not main_typ.is_file():
        return _write_build_report(
            build_report_path,
            ok=False,
            status="SOURCE_MISSING",
            main_typ=str(main_typ),
            output_pdf=None,
            pdf_sha256=None,
            source_bundle_sha256=bundle_sha,
            source_files=source_files,
            typst_version=probe["version"],
            executable=probe["executable"],
            command=None,
            exit_code=None,
            stdout="",
            stderr=f"Source file not found: {main_typ}",
            install_hint=probe["install_hint"],
        )

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(probe["executable"]),
        "compile",
        "--root",
        str(main_typ.parent.resolve()),
        str(main_typ.resolve()),
        str(output_pdf.resolve()),
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=main_typ.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        exit_code: int | None = proc.returncode
        stdout, stderr = proc.stdout or "", proc.stderr or ""
        ok = proc.returncode == 0 and output_pdf.is_file()
        status = "SUCCESS" if ok else "COMPILE_ERROR"
    except subprocess.TimeoutExpired as exc:
        exit_code = None
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = f"Typst compilation timed out after {timeout}s"
        ok = False
        status = "TIMEOUT"
    except OSError as exc:
        exit_code = None
        stdout, stderr = "", str(exc)
        ok = False
        status = "EXECUTION_ERROR"

    pdf_sha = sha256_file(output_pdf) if (ok and output_pdf.is_file()) else None
    return _write_build_report(
        build_report_path,
        ok=ok,
        status=status,
        main_typ=str(main_typ),
        output_pdf=str(output_pdf) if ok else None,
        pdf_sha256=pdf_sha,
        source_bundle_sha256=bundle_sha,
        source_files=source_files,
        typst_version=probe["version"],
        executable=probe["executable"],
        command=cmd,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        install_hint=probe["install_hint"],
    )


def _section_slug(heading: str, index: int) -> str:
    """Build a readable, deterministic ASCII semantic slug for Chinese or English headings."""
    raw = (heading or "").strip()
    english_hint = translate_heading_to_english(raw)
    if english_hint and not re.search(r"[\u4e00-\u9fff]", english_hint):
        slug = re.sub(r"[^a-z0-9]+", "_", english_hint.casefold()).strip("_")
        if slug:
            return slug[:40].strip("_")

    tokens: list[str] = []
    seen: set[str] = set()
    pos = 0
    n = len(raw)
    while pos < n and len(tokens) < 4:
        matched_phrase = False
        for zh_term, en_slug in _ZH_SECTION_SLUGS:
            if raw.startswith(zh_term, pos):
                if en_slug not in seen:
                    tokens.append(en_slug)
                    seen.add(en_slug)
                pos += len(zh_term)
                matched_phrase = True
                break
        if matched_phrase:
            continue
        m_ascii = re.match(r"[A-Za-z0-9]+", raw[pos:])
        if m_ascii:
            tok = m_ascii.group(0).casefold()
            if tok and tok not in seen:
                tokens.append(tok)
                seen.add(tok)
            pos += len(m_ascii.group(0))
            continue
        pos += 1

    if tokens:
        slug = re.sub(r"_+", "_", "_".join(tokens)).strip("_")
        if slug:
            return slug[:40].strip("_")
    return f"chapter_{index:02d}"


def _extract_title_and_keywords(
    preamble_md: str,
    parsed_sections: list[tuple[str, str]],
    *,
    fallback_title: str,
    english: bool,
    warnings: list[str] | None = None,
) -> tuple[str, str, list[str]]:
    title = ""
    for is_code, seg in _split_fenced_segments(preamble_md):
        if is_code:
            continue
        m_title = re.search(r"(?m)^#\s+(.+)$", seg)
        if m_title:
            title = m_title.group(1).strip()
            break
    if not title:
        title = fallback_title

    kw_re = _KW_LINE_RE_EN if english else _KW_LINE_RE_ZH
    abstract_text = ""
    raw_kw = ""
    for raw_heading, content in parsed_sections:
        clean_h = _strip_heading_number(raw_heading)
        mapped_low = translate_heading_to_english(clean_h).casefold() if english else clean_h
        is_abs = mapped_low in _ENGLISH_SUMMARY_HEADS if english else (clean_h == "摘要")
        if is_abs:
            if not raw_kw:
                for is_code, seg in _split_fenced_segments(content):
                    if not is_code:
                        m_kw = kw_re.search(seg)
                        if m_kw:
                            raw_kw = m_kw.group(1).strip().strip("*_").strip()
                            break
            abs_lines = [
                ln
                for ln in content.splitlines()
                if not _KW_STRIP_LINE_RE.match(ln)
            ]
            abstract_text = "\n".join(abs_lines).strip()
            break

    if not raw_kw:
        for is_code, seg in _split_fenced_segments(preamble_md):
            if not is_code:
                m_kw = kw_re.search(seg)
                if m_kw:
                    raw_kw = m_kw.group(1).strip().strip("*_").strip()
                    break

    keywords: list[str] = []
    if raw_kw:
        for item in re.split(r"[;；,，、]+", raw_kw):
            cleaned_kw = item.strip().strip("*_").rstrip("。. ").strip()
            if cleaned_kw:
                keywords.append(cleaned_kw)

    if english and keywords:
        en_keywords = [kw for kw in keywords if not _CJK_CHAR_RE.search(kw)]
        cjk_keywords = [kw for kw in keywords if _CJK_CHAR_RE.search(kw)]
        if cjk_keywords:
            if en_keywords:
                keywords = en_keywords
                if warnings is not None:
                    warnings.append(
                        f"KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE: dropped {len(cjk_keywords)} non-English keyword(s) in English mode"
                    )
            else:
                keywords = [KEYWORDS_TODO_PLACEHOLDER]
                if warnings is not None:
                    warnings.append(
                        f"KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE: source keywords were non-English in English mode; emitted {KEYWORDS_TODO_PLACEHOLDER}"
                    )

    if not keywords:
        keywords = [KEYWORDS_TODO_PLACEHOLDER]
        if warnings is not None:
            warnings.append(
                f"No keywords found in manuscript; emitted honest placeholder {KEYWORDS_TODO_PLACEHOLDER}"
            )
    return title, abstract_text, keywords


def export_markdown_to_typst(
    md_path: Path,
    output_dir: Path | None = None,
    *,
    contest: str = "cumcm",
    team_number: str = "T0000",
    problem_code: str = "A",
    language: str | None = None,
    contest_year: str = "2026",
    compile_pdf: bool = True,
    typst_bin: str | None = None,
) -> dict[str, Any]:
    """Export Markdown paper into a modular Typst project and optionally compile to PDF."""
    md_path = Path(md_path)
    out_dir = Path(output_dir) if output_dir is not None else md_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    sections_dir = out_dir / "sections"
    sections_dir.mkdir(parents=True, exist_ok=True)

    template_id = resolve_typst_contest_id(contest, language=language)
    english = is_english_mode(contest=contest, language=language) or template_id in {"mcm-icm", "apmcm"}

    template_src = bundle_resource(
        ".agents", "skills", "qimen-typesetter", "assets", "templates", "typst", template_id, "template.typ"
    )
    template_dst = out_dir / "template.typ"
    shutil.copy2(template_src, template_dst)

    doc_state: dict[str, Any] = {
        "table_count": 0,
        "figure_count": 0,
        "tab_labels": set(),
        "fig_labels": set(),
        "eq_labels": set(),
        "copied_images": {},
        "conversion_warnings": [],
    }
    conv_warnings: list[str] = doc_state["conversion_warnings"]

    md_text = md_path.read_text(encoding="utf-8")
    preamble_md, parsed_sections = _split_top_level_sections(md_text)
    title, abstract_md, keywords = _extract_title_and_keywords(
        preamble_md,
        parsed_sections,
        fallback_title=md_path.stem,
        english=english,
        warnings=conv_warnings,
    )

    # Pre-scan all rendered Markdown chunks so forward & backward \eqref/\ref resolve accurately.
    planned_sections: list[tuple[str, str, str, bool, bool, bool, dict[str, str] | None]] = []
    label_chunks: list[str] = [abstract_md] if abstract_md else []
    for raw_heading, content in parsed_sections:
        clean_h = _strip_heading_number(raw_heading)
        mapped_h = translate_heading_to_english(clean_h) if english else clean_h
        low = mapped_h.casefold()
        if (low in _ENGLISH_SUMMARY_HEADS) if english else (clean_h == "摘要"):
            continue
        is_ref = (low in _ENGLISH_REF_HEADS) if english else (clean_h == "参考文献")
        is_appendix = low.startswith(("appendix", "appendices")) if english else clean_h.startswith("附录")
        is_memo = english and is_english_memo_heading(mapped_h)
        if is_memo:
            meta, sec_md = extract_memo_metadata(content, heading=mapped_h, default_date=str(contest_year))
            label_chunks.append(sec_md)
            planned_sections.append((clean_h, mapped_h, sec_md, is_ref, is_appendix, True, meta))
        else:
            label_chunks.append(content)
            planned_sections.append((clean_h, mapped_h, content, is_ref, is_appendix, False, None))

    body_without_title = ""
    if not planned_sections:
        body_without_title = re.sub(r"(?m)^#\s+.+$", "", preamble_md, count=1).strip()
        if body_without_title:
            label_chunks.append(body_without_title)

    known_labels = _collect_document_labels(label_chunks, include_auto_floats=True)
    doc_state["known_labels"] = known_labels

    abstract_typ = _render_blocks_to_typst(
        abstract_md,
        base_dir=md_path.parent,
        output_dir=out_dir,
        english=english,
        doc_state=doc_state,
        known_labels=known_labels,
    )

    section_paths: list[Path] = []
    section_rel_paths: list[str] = []

    sec_idx = 0
    for clean_h, mapped_h, sec_md, is_ref, is_appendix, is_memo, memo_meta in planned_sections:
        low = mapped_h.casefold()
        sec_idx += 1
        slug = _section_slug(clean_h, sec_idx)
        sec_path = sections_dir / f"{sec_idx:02d}_{slug}.typ"

        unnumbered = is_ref or (
            low.startswith(_ENGLISH_UNNUMBERED_PREFIXES)
            if english
            else clean_h.startswith(("附录", "AI", "人工智能"))
        )

        body_chunks: list[str] = []
        if is_appendix:
            body_chunks.append("#pagebreak(weak: true)")
        head_line = (
            f"#heading(level: 1, numbering: none)[{_format_typst_inline(mapped_h, warnings=conv_warnings, known_labels=known_labels, english=english)}]"
            if unnumbered
            else f"= {_format_typst_inline(mapped_h, warnings=conv_warnings, known_labels=known_labels, english=english)}"
        )
        body_chunks.append(head_line)

        if is_memo and memo_meta is not None:
            rendered = _render_blocks_to_typst(
                sec_md,
                base_dir=md_path.parent,
                output_dir=out_dir,
                english=english,
                doc_state=doc_state,
                image_prefix="../",
                known_labels=known_labels,
            )
            body_chunks.append(_wrap_typst_memo(rendered, memo_meta, team_number=team_number))
        else:
            appendix_state: dict[str, Any] | None = (
                {
                    "copied_images": doc_state["copied_images"],
                    "conversion_warnings": conv_warnings,
                    "eq_labels": doc_state["eq_labels"],
                    "known_labels": known_labels,
                    "table_count": doc_state["table_count"],
                    "figure_count": doc_state["figure_count"],
                    "tab_labels": doc_state["tab_labels"],
                    "fig_labels": doc_state["fig_labels"],
                }
                if is_appendix
                else doc_state
            )
            rendered = _render_blocks_to_typst(
                sec_md,
                base_dir=md_path.parent,
                output_dir=out_dir,
                english=english,
                doc_state=appendix_state,
                image_prefix="../",
                in_references=is_ref,
                known_labels=known_labels,
            )
            if rendered:
                body_chunks.append(rendered)

        sec_body = "\n\n".join(body_chunks) + "\n"
        imports = [
            sym
            for sym in ("qimen-table", "qimen-memo")
            if f"#{sym}(" in sec_body
        ]
        if imports:
            sec_body = f'#import "../template.typ": {", ".join(imports)}\n\n' + sec_body
        write_text(sec_path, sec_body)
        section_paths.append(sec_path)
        section_rel_paths.append(f"sections/{sec_path.name}")

    if not section_paths:
        fallback_sec = sections_dir / "01_body.typ"
        rendered_body = _render_blocks_to_typst(
            body_without_title,
            base_dir=md_path.parent,
            output_dir=out_dir,
            english=english,
            doc_state=doc_state,
            image_prefix="../",
            known_labels=known_labels,
        )
        prefix = '#import "../template.typ": qimen-table\n\n' if "#qimen-table(" in rendered_body else ""
        write_text(fallback_sec, prefix + rendered_body + "\n")
        section_paths.append(fallback_sec)
        section_rel_paths.append(f"sections/{fallback_sec.name}")

    # Remove stale numbered section files from earlier exports to the same directory.
    expected_sec_names = {p.name for p in section_paths}
    for existing in sections_dir.iterdir():
        if (
            existing.is_file()
            and re.match(r"^\d{2}_.*\.typ$", existing.name)
            and existing.name not in expected_sec_names
        ):
            try:
                existing.unlink()
            except OSError:
                pass

    kw_tuple = _format_typst_array([_typst_str(k) for k in keywords])
    abstract_block = f"[\n{abstract_typ}\n]" if abstract_typ else "none"
    includes = "\n".join(f'#include {_typst_str(rel)}' for rel in section_rel_paths)
    main_content = (
        '#import "template.typ": qimen-paper\n\n'
        "#show: qimen-paper.with(\n"
        f"  title: {_typst_str(title)},\n"
        f"  abstract: {abstract_block},\n"
        f"  keywords: {kw_tuple},\n"
        f"  team-number: {_typst_str(team_number)},\n"
        f"  problem-code: {_typst_str(str(problem_code or 'A').strip().upper())},\n"
        f"  contest-year: {_typst_str(str(contest_year or '2026'))},\n"
        ")\n\n"
        f"{includes}\n"
    )
    main_typ_path = out_dir / "main.typ"
    write_text(main_typ_path, main_content)

    manifest_path = out_dir / "typst-project.json"
    write_json(
        manifest_path,
        {
            "schema_version": 1,
            "engine": "typst",
            "template_id": template_id,
            "contest": contest,
            "english": english,
            "title": title,
            "keywords": keywords,
            "team_number": team_number,
            "problem_code": str(problem_code or "A").strip().upper(),
            "contest_year": str(contest_year or "2026"),
            "source_markdown": md_path.name,
            "source_markdown_sha256": sha256_file(md_path),
            "main_typ": "main.typ",
            "template_typ": "template.typ",
            "sections": section_rel_paths,
            "conversion_warnings": list(conv_warnings),
            "generated_at": utc_now(),
        },
    )

    compile_report: dict[str, Any] | None = None
    pdf_path: str | None = None
    if compile_pdf:
        target_pdf = out_dir / f"{md_path.stem}.pdf"
        compile_report = compile_typst_project(main_typ_path, target_pdf, typst_bin=typst_bin)
        if compile_report.get("ok"):
            pdf_path = compile_report.get("output_pdf")

    return {
        "main_typ": str(main_typ_path),
        "sections": [str(p) for p in section_paths],
        "template_id": template_id,
        "pdf": pdf_path,
        "compile_report": compile_report,
        "project_manifest": str(manifest_path),
        "conversion_warnings": list(conv_warnings),
    }
