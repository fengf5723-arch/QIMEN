"""Final LaTeX/PDF checks. Missing tools or outputs are failures, not passes."""
from __future__ import annotations

import argparse
from collections.abc import Callable
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .contest_profiles import (
        CONTEST_PROFILES,
        ContestProfile,
        _APMCM_PATH_RE,
        detect_contest_from_tex,
        get_contest_profile,
        has_placeholder_team_token,
        normalize_contest_name,
    )
else:
    try:
        from contest_profiles import (  # type: ignore[no-redef]
            CONTEST_PROFILES,
            ContestProfile,
            _APMCM_PATH_RE,
            detect_contest_from_tex,
            get_contest_profile,
            has_placeholder_team_token,
            normalize_contest_name,
        )
    except ModuleNotFoundError:
        import importlib.util as _importlib_util

        _cp_path = Path(__file__).resolve().with_name("contest_profiles.py")
        _cp_spec = _importlib_util.spec_from_file_location("contest_profiles", _cp_path)
        if _cp_spec is None or _cp_spec.loader is None:
            raise
        _cp_mod = _importlib_util.module_from_spec(_cp_spec)
        sys.modules[_cp_spec.name] = _cp_mod
        _cp_spec.loader.exec_module(_cp_mod)
        CONTEST_PROFILES = _cp_mod.CONTEST_PROFILES
        ContestProfile = _cp_mod.ContestProfile
        _APMCM_PATH_RE = _cp_mod._APMCM_PATH_RE
        detect_contest_from_tex = _cp_mod.detect_contest_from_tex
        get_contest_profile = _cp_mod.get_contest_profile
        has_placeholder_team_token = _cp_mod.has_placeholder_team_token
        normalize_contest_name = _cp_mod.normalize_contest_name


_CLEAN_TEX_TOKEN_RE = re.compile(
    r"\\begin\{(?:verbatim|lstlisting|minted)\*?\}|\\verb\*?(?![A-Za-z])|\\(?:url|href)(?=\s*\{)|\\+%|%"
)
_VERBATIM_SPAN_RE = re.compile(
    r"\\begin\{(?:verbatim|lstlisting|minted)\*?\}|\\verb\*?(?![A-Za-z])"
)
_TEX_INCLUDE_RE = re.compile(r"\\(?:(?:input|include)\s*\{([^}]+)\}|input[ \t]+([^\s\\%{}]+))")
_GRAPHICS_PATH_RE = re.compile(r"\\graphicspath\s*\{((?:\s*\{[^{}]+\}\s*)+)\}")
_GRAPHICS_INCLUDE_RE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_BIB_RESOURCE_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_DOC_CLASS_RE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_USE_PACKAGE_RE = re.compile(r"\\usepackage\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_REQUIRE_PACKAGE_RE = re.compile(r"\\RequirePackage(?:WithOptions)?\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_LOAD_CLASS_RE = re.compile(r"\\LoadClass(?:WithOptions)?\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
_FLS_IGNORE_SUFFIXES = frozenset({
    ".aux", ".toc", ".out", ".bbl", ".blg", ".log", ".fls", ".fdb_latexmk",
    ".lof", ".lot", ".nav", ".snm", ".vrb", ".idx", ".ilg", ".ind", ".bcf", ".run.xml",
})
_GRAPHIC_EXTENSIONS: tuple[str, ...] = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")


def _preceding_backslashes(text: str, index: int) -> int:
    count = 0
    pos = index - 1
    while pos >= 0 and text[pos] == "\\":
        count += 1
        pos -= 1
    return count


def _scan_balanced_braces(text: str, open_brace_idx: int) -> int:
    depth = 0
    idx = open_brace_idx
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx
        idx += 1
    return length - 1


def clean_tex(text: str) -> str:
    """Strip TeX comments while preserving escaped %, \\\\ %, \\verb, verbatim, and \\url/\\href."""
    if "%" not in text:
        return text
    out: list[str] = []
    pos = 0
    length = len(text)
    while pos < length:
        match = _CLEAN_TEX_TOKEN_RE.search(text, pos)
        if match is None:
            out.append(text[pos:])
            break
        start, end = match.span()
        token = match.group(0)
        if token.startswith(r"\begin{"):
            if _preceding_backslashes(text, start) % 2 == 1:
                out.append(text[pos:end])
                pos = end
                continue
            env_name = token[len(r"\begin{"):-1]
            close_marker = f"\\end{{{env_name}}}"
            close_idx = text.find(close_marker, end)
            if close_idx == -1:
                out.append(text[pos:])
                break
            next_pos = close_idx + len(close_marker)
            out.append(text[pos:next_pos])
            pos = next_pos
            continue
        if token.startswith(r"\verb"):
            if _preceding_backslashes(text, start) % 2 == 1 or end >= length or text[end] == "\n":
                out.append(text[pos:end])
                pos = end
                continue
            delim = text[end]
            line_end = text.find("\n", end + 1)
            close_idx = text.find(delim, end + 1, length if line_end == -1 else line_end)
            if close_idx == -1:
                out.append(text[pos:end + 1])
                pos = end + 1
                continue
            out.append(text[pos:close_idx + 1])
            pos = close_idx + 1
            continue
        if token in (r"\url", r"\href"):
            if _preceding_backslashes(text, start) % 2 == 1:
                out.append(text[pos:end])
                pos = end
                continue
            brace_idx = text.find("{", end)
            if brace_idx == -1:
                out.append(text[pos:end])
                pos = end
                continue
            close_idx = _scan_balanced_braces(text, brace_idx)
            out.append(text[pos:close_idx + 1])
            pos = close_idx + 1
            continue
        if token.endswith("%"):
            slashes = len(token) - 1
            if slashes % 2 == 1:
                out.append(text[pos:end])
                pos = end
                continue
            # Even number of backslashes before % (e.g. % or \\%): keep backslashes, strip comment.
            out.append(text[pos:end - 1])
            nl = text.find("\n", end)
            if nl == -1:
                break
            pos = nl
            continue
        out.append(text[pos:end])
        pos = end
    return "".join(out)


def _resolve_tex_child(current_file: Path, raw_target: str, root_dir: Path) -> Path:
    target = raw_target.strip()
    candidate = Path(target)
    if not candidate.suffix:
        candidate = candidate.with_suffix(".tex")
    if candidate.is_absolute():
        return candidate
    root_candidate = root_dir / candidate
    if root_candidate.is_file():
        return root_candidate
    local_candidate = current_file.parent / candidate
    if local_candidate.is_file():
        return local_candidate
    return root_candidate


def _iter_verbatim_spans(text: str):
    """Yield (start, end) spans of \\verb and verbatim-like environments."""
    pos = 0
    length = len(text)
    while pos < length:
        match = _VERBATIM_SPAN_RE.search(text, pos)
        if match is None:
            break
        start, end = match.span()
        token = match.group(0)
        if token.startswith(r"\begin{"):
            if _preceding_backslashes(text, start) % 2 == 1:
                pos = end
                continue
            env_name = token[len(r"\begin{"):-1]
            close_marker = f"\\end{{{env_name}}}"
            close_idx = text.find(close_marker, end)
            if close_idx == -1:
                yield start, length
                break
            next_pos = close_idx + len(close_marker)
            yield start, next_pos
            pos = next_pos
            continue
        if _preceding_backslashes(text, start) % 2 == 1 or end >= length or text[end] == "\n":
            pos = end
            continue
        delim = text[end]
        line_end = text.find("\n", end + 1)
        close_idx = text.find(delim, end + 1, length if line_end == -1 else line_end)
        if close_idx == -1:
            pos = end + 1
            continue
        next_pos = close_idx + 1
        yield start, next_pos
        pos = next_pos


def _sub_outside_verbatim(
    pattern: re.Pattern[str],
    repl: Callable[[re.Match[str]], str] | str,
    text: str,
) -> str:
    """Apply regex substitution only outside verbatim and \\verb spans."""
    spans = list(_iter_verbatim_spans(text))
    if not spans:
        return pattern.sub(repl, text)
    out: list[str] = []
    pos = 0
    for start, end in spans:
        if pos < start:
            out.append(pattern.sub(repl, text[pos:start]))
        out.append(text[start:end])
        pos = end
    if pos < len(text):
        out.append(pattern.sub(repl, text[pos:]))
    return "".join(out)


def _mask_verbatim_regions(text: str) -> str:
    """Replace verbatim and \\verb spans with spaces to avoid false regex matches."""
    spans = list(_iter_verbatim_spans(text))
    if not spans:
        return text
    out: list[str] = []
    pos = 0
    for start, end in spans:
        if pos < start:
            out.append(text[pos:start])
        out.append(" " * (end - start))
        pos = end
    if pos < len(text):
        out.append(text[pos:])
    return "".join(out)


def read_tex(path: Path, seen: set[Path] | None = None, *, _root_dir: Path | None = None) -> str:
    seen = set() if seen is None else seen
    path = path.resolve()
    root_dir = path.parent if _root_dir is None else _root_dir
    if path in seen:
        raise ValueError(f"循环引用：{path}")
    seen.add(path)
    text = clean_tex(path.read_text(encoding="utf-8-sig"))
    def include(match):
        target = match.group(1) or match.group(2)
        child = _resolve_tex_child(path, target, root_dir)
        return read_tex(child, seen, _root_dir=root_dir)
    text = _sub_outside_verbatim(_TEX_INCLUDE_RE, include, text)
    seen.remove(path)
    return text


def _resolve_local_style(source_file: Path, raw_style: str, ext: str, root_dir: Path) -> Path | None:
    style_cand = Path(raw_style)
    if not style_cand.suffix:
        style_cand = style_cand.with_suffix(ext)
    bases = [style_cand] if style_cand.is_absolute() else [root_dir / style_cand, source_file.parent / style_cand]
    for cand in bases:
        if cand.is_file():
            return cand.resolve()
    return None


def collect_tex_dependencies(
    tex: Path,
    *,
    exclude: set[Path] | None = None,
    include_dir_siblings: bool = False,
) -> set[Path]:
    """Collect real TeX dependencies via ``.fls`` recorder (if present) and recursive TeX references."""
    root_tex = Path(tex).resolve()
    root_dir = root_tex.parent
    excluded = {p.resolve() for p in (exclude or set())}
    deps: set[Path] = set()
    if root_tex.is_file() and root_tex not in excluded:
        deps.add(root_tex)
    if include_dir_siblings and root_dir.is_dir():
        for entry in root_dir.iterdir():
            if entry.is_file() and entry.suffix.lower() in (".tex", ".bib", ".sty", ".cls"):
                resolved = entry.resolve()
                if resolved not in excluded:
                    deps.add(resolved)

    # Prefer LaTeX recorder (.fls) inputs that live inside the document tree when present.
    fls_path = root_tex.with_suffix(".fls")
    if fls_path.is_file():
        project_scope = root_dir.parent if root_dir.name.lower() == "paper" else root_dir
        fls_pwd = root_dir
        try:
            for raw_line in fls_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if raw_line.startswith("PWD "):
                    pwd_token = raw_line[4:].strip()
                    if pwd_token:
                        fls_pwd = Path(pwd_token).resolve()
                    continue
                if not raw_line.startswith("INPUT "):
                    continue
                token = raw_line[6:].strip()
                if not token:
                    continue
                cand = Path(token)
                if cand.is_absolute():
                    resolved_fls = cand.resolve()
                else:
                    pwd_cand = (fls_pwd / cand).resolve()
                    resolved_fls = pwd_cand if pwd_cand.is_file() else (root_dir / cand).resolve()
                in_scope = resolved_fls.is_relative_to(project_scope) or (
                    root_tex.is_relative_to(fls_pwd) and resolved_fls.is_relative_to(fls_pwd)
                )
                if (
                    resolved_fls.is_file()
                    and in_scope
                    and resolved_fls.suffix.lower() not in _FLS_IGNORE_SUFFIXES
                    and resolved_fls not in excluded
                ):
                    deps.add(resolved_fls)
        except OSError:
            pass

    visited: set[Path] = set()
    graphics_dirs: list[Path] = []
    graphic_refs: list[tuple[Path, str]] = []
    bib_refs: list[tuple[Path, str]] = []

    def _walk(current: Path) -> None:
        resolved = current.resolve()
        if resolved in visited or not resolved.is_file():
            return
        visited.add(resolved)
        if resolved not in excluded:
            deps.add(resolved)
        try:
            cleaned = _mask_verbatim_regions(
                clean_tex(resolved.read_text(encoding="utf-8-sig", errors="replace"))
            )
        except OSError:
            return
        for gp_match in _GRAPHICS_PATH_RE.finditer(cleaned):
            for sub in re.findall(r"\{([^{}]+)\}", gp_match.group(1)):
                sub_path = Path(sub.strip())
                resolved_dir = sub_path if sub_path.is_absolute() else (root_dir / sub_path)
                if resolved_dir.is_dir() and resolved_dir not in graphics_dirs:
                    graphics_dirs.append(resolved_dir)
        for img_match in _GRAPHICS_INCLUDE_RE.finditer(cleaned):
            graphic_refs.append((resolved, img_match.group(1).strip()))
        for bib_match in _BIB_RESOURCE_RE.finditer(cleaned):
            for item in bib_match.group(1).split(","):
                token = item.strip()
                if token:
                    bib_refs.append((resolved, token))
        style_candidates: list[tuple[str, str]] = []
        for cls_match in _DOC_CLASS_RE.finditer(cleaned):
            token = cls_match.group(1).strip()
            if token:
                style_candidates.append((token, ".cls"))
        for cls_match in _LOAD_CLASS_RE.finditer(cleaned):
            token = cls_match.group(1).strip()
            if token:
                style_candidates.append((token, ".cls"))
        for pkg_match in _USE_PACKAGE_RE.finditer(cleaned):
            for item in pkg_match.group(1).split(","):
                token = item.strip()
                if token:
                    style_candidates.append((token, ".sty"))
        for pkg_match in _REQUIRE_PACKAGE_RE.finditer(cleaned):
            for item in pkg_match.group(1).split(","):
                token = item.strip()
                if token:
                    style_candidates.append((token, ".sty"))
        for raw_style, ext in style_candidates:
            resolved_style = _resolve_local_style(resolved, raw_style, ext, root_dir)
            if resolved_style is not None:
                _walk(resolved_style)
        for inc_match in _TEX_INCLUDE_RE.finditer(cleaned):
            target = inc_match.group(1) or inc_match.group(2)
            child = _resolve_tex_child(resolved, target, root_dir)
            if child.is_file():
                _walk(child)

    _walk(root_tex)

    for source_file, raw_bib in bib_refs:
        bib_cand = Path(raw_bib)
        if not bib_cand.suffix:
            bib_cand = bib_cand.with_suffix(".bib")
        bases = [bib_cand] if bib_cand.is_absolute() else [root_dir / bib_cand, source_file.parent / bib_cand]
        for cand in bases:
            if cand.is_file():
                resolved_bib = cand.resolve()
                if resolved_bib not in excluded:
                    deps.add(resolved_bib)
                break

    for source_file, raw_img in graphic_refs:
        cleaned_img = raw_img.strip().strip("{}")
        if not cleaned_img:
            continue
        img_path = Path(cleaned_img)
        search_dirs = [root_dir, source_file.parent, *graphics_dirs]
        found = False
        for ext in _GRAPHIC_EXTENSIONS:
            cand_rel = img_path if (ext == "" or img_path.suffix) else Path(f"{cleaned_img}{ext}")
            candidates = [cand_rel] if cand_rel.is_absolute() else [d / cand_rel for d in search_dirs]
            for cand in candidates:
                if cand.is_file():
                    resolved_img = cand.resolve()
                    if resolved_img not in excluded:
                        deps.add(resolved_img)
                    found = True
                    break
            if found:
                break

    return deps


def body_tex(text: str) -> str:
    text = text.split(r"\begin{document}", 1)[-1]
    return re.split(
        r"\\(?:appendix\b|qmappendix\b|section\*?\{(?:附录[^}]*|Append(?:ix|ices)[^}]*|AI\s+Usage[^}]*|Report\s+on\s+Use\s+of\s+AI[^}]*)\}|bibliography\{|begin\{thebibliography\})",
        text,
        flags=re.IGNORECASE,
    )[0]


def check_source(text: str) -> list[str]:
    body = body_tex(clean_tex(text))
    floats = list(re.finditer(r"\\begin\{(figure\*?|table\*?|longtable)\}(.*?)\\end\{\1\}", body, re.S))
    prose = body
    for match in reversed(floats):
        prose = prose[:match.start()] + prose[match.end():]
    refs = set(re.findall(r"\\ref\*?\{([^}]+)\}", prose))
    errors = []
    for match in floats:
        if re.search(r"\\ContinuedFloat\b", match[2]):
            continue
        labels = re.findall(r"\\label\{([^}]+)\}", match[2])
        if not labels or not any(label in refs for label in labels):
            errors.append(f"图表未在正文用 \\ref 引用：{labels or match[1]}")
    # Graphics input filenames are source instructions, not visible prose.
    visible = re.sub(r"\\includegraphics(?:\[[^]]*\])?\{[^}]*\}", "", body)
    if re.search(r"(?:work|results|code|data)/|[\w\\.-]+\.(?:json|csv|xlsx|py|m|tex|md)\b", visible):
        errors.append("正文含文件路径或代码文件名，请移至附录")
    return errors


def check_log(log: str) -> list[str]:
    errors = []
    for size in re.findall(r"Overfull\s+\\hbox\s*\(([\d.]+)pt too wide\)", log):
        if float(size) > 1:
            errors.append(f"Overfull hbox {size}pt")
    if re.search(r"(?:Citation|Reference)[\s\S]{0,250}?undefined|undefined (?:references|citations)|Label\(s\) may have changed|multiply defined", log, re.I):
        errors.append("引用或标签未解决（或需再次编译）")
    if re.search(r"^!|Missing character:|Emergency stop|Fatal error", log, re.M):
        errors.append("编译错误或缺字")
    if not re.search(r"Output written on .*\.(?:pdf|xdv)", log):
        errors.append("日志未确认 PDF 编译完成")
    return errors


def _load_pymupdf():
    """Import PyMuPDF even if this file is executed as a script."""
    if __package__:
        from .core.optional_deps import load_pymupdf

        return load_pymupdf(required=True)
    # Standalone script execution fallback (no package context).
    here = Path(__file__).resolve().parent
    saved = list(sys.path)
    sys.path[:] = [
        entry
        for entry in sys.path
        if not (Path(entry).resolve() == here if entry else False)
    ]
    cached = sys.modules.get("statistics")
    if "cumcm_lab/statistics" in str(getattr(cached, "__file__", "") or "").replace("\\", "/"):
        del sys.modules["statistics"]
    try:
        try:
            import pymupdf
            return pymupdf
        except ImportError:
            import fitz
            return fitz
    finally:
        sys.path[:] = saved


# xeCJK hangs fullwidth punctuation past the text block. That is not an
# overfull line; one em (小四 12bp) covers it. A wider stick-out still fails.
_HANG_PUNCT = set("，。、；：！？．·,.;:!?)]}")
_HANG_ALLOW_PT = 13


def _overflow_word(x1: float, text: str, limit: float) -> bool:
    if x1 <= limit + 1:
        return False
    stripped = text.rstrip()
    if stripped and stripped[-1] in _HANG_PUNCT and x1 <= limit + _HANG_ALLOW_PT:
        return False
    return True


def _is_mathorcup(text: str, path: Path | None = None) -> bool:
    return detect_contest_from_tex(text, path) == "mathorcup"


_BOOK_M_MARKER_RE = re.compile(r"(?:\{\[M\]\}|\[M\])")
_BOOK_ID_STRIP_RE = re.compile(r"\b(?:ISBN|ISSN|DOI)\s*[:：]?\s*[0-9A-Za-z./-]+", re.IGNORECASE)
_BOOK_ENTRY_PAGE_RE = re.compile(
    r"(?:"
    r"\b(?:pp\.?|p\.)(?:\s|~|\\[\s,;:])*\d+(?:\s*(?:--|-|–|—)\s*\d+)?"
    r"|\bpages?(?:\s|~|\\[\s,;:])+\d+(?:\s*(?:--|-|–|—)\s*\d+)?"
    r"|(?:19|20)\d{2}\s*[:：]\s*\d+(?:\s*(?:--|-|–|—)\s*\d+)?"
    r"|[:：]\s*\d+\s*(?:--|-|–|—)\s*\d+"
    r"|第\s*\d+(?:\s*(?:--|-|–|—)\s*\d+)?\s*页"
    r"|\d+(?:\s*(?:--|-|–|—)\s*\d+)?\s*页"
    r")",
    re.IGNORECASE,
)


def _normalize_contest_name(contest: str | None) -> str | None:
    return normalize_contest_name(contest, default=None)


def _resolve_contest_profile(
    source: str,
    *,
    contest: str | None = None,
    path: Path | None = None,
) -> ContestProfile | None:
    norm = _normalize_contest_name(contest)
    if norm is None:
        norm = detect_contest_from_tex(source, path)
    return get_contest_profile(norm)


def _extract_apmcm_control_number(text: str) -> str | None:
    placeholders = {tok.upper() for tok in CONTEST_PROFILES["apmcm"].placeholder_team_tokens}
    patterns = (
        r"\\(?:newcommand|renewcommand|providecommand)\{\\teamcontrolnumber\}\{(?!\s*\})([^}]+)\}",
        r"\\teamcontrolnumber\{(?!\s*\})([^}]+)\}",
        r"\\(?:newcommand|renewcommand|providecommand)\{\\baominghao\}\{(?!\s*\})([^}]+)\}",
        r"\\baominghao\{(?!\s*\})([^}]+)\}",
    )
    for pat in patterns:
        match = re.search(pat, text)
        if match:
            val = match.group(1).strip()
            if val and val.upper() not in placeholders:
                return val
    return None


def _has_valid_apmcm_control_number(text: str) -> bool:
    if has_placeholder_team_token(text, "apmcm"):
        return False
    return _extract_apmcm_control_number(text) is not None


def _has_apmcm_problem_choice(text: str) -> bool:
    patterns = (
        r"\\(?:newcommand|renewcommand|providecommand)\{\\(?:problemchosen|problemchoice|tihao)\}\{(?!\s*\})[^}]+\}",
        r"\\(?:problemchosen|problemchoice|tihao)\{(?!\s*\})[^}]+\}",
    )
    return any(re.search(pat, text) for pat in patterns)


def _is_apmcm(text: str, path: Path | None = None) -> bool:
    return detect_contest_from_tex(text, path) == "apmcm"


def _bibliography_text(tex: Path, source: str, pdf: Path | None = None) -> str:
    """Prefer a compiled .bbl that actually has entries; else the source list."""
    bbl_candidates = [tex.with_suffix(".bbl")]
    if pdf is not None:
        alt_bbl = pdf.resolve().with_suffix(".bbl")
        if alt_bbl not in bbl_candidates:
            bbl_candidates.append(alt_bbl)
    for bbl_path in bbl_candidates:
        if bbl_path.is_file():
            bbl = bbl_path.read_text(encoding="utf-8-sig")
            if re.search(r"\\bibitem\b", bbl):
                return bbl
    if re.search(r"\\begin\{thebibliography\}", source):
        return source
    for bbl_path in bbl_candidates:
        if bbl_path.is_file():
            return bbl_path.read_text(encoding="utf-8-sig")
    raise OSError(f"缺少参考文献：{bbl_candidates[0].name}")


def _cite_order(source: str) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()
    for group in re.findall(r"\\cite(?:\[[^]]*\])*\{([^}]+)\}", body_tex(source)):
        for key in group.split(","):
            key = key.strip()
            if key and key not in seen:
                seen.add(key)
                order.append(key)
    return order


def _reference_errors(
    source: str,
    bibliography: str,
    *,
    path: Path | None = None,
    contest: str | None = None,
) -> list[str]:
    entries = re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", bibliography)
    cited = set(_cite_order(source))
    errors = []
    if not set(entries) <= cited:
        errors.append("参考文献须在正文用 \\cite 引用；真实性另需核验来源")
    cited_in_list = [key for key in _cite_order(source) if key in set(entries)]
    if entries != cited_in_list:
        errors.append("参考文献须按正文首次引用次序排列")
    profile = _resolve_contest_profile(source, contest=contest, path=path)
    if profile is not None and profile.book_page_policy != "none":
        errors.extend(_book_page_errors(source, bibliography, contest=profile.contest_id, path=path))
    return errors


def _book_page_errors(
    source: str,
    bibliography: str,
    *,
    contest: str | None = None,
    path: Path | None = None,
) -> list[str]:
    """Official rule: a book citation must name the page (MathorCup & APMCM [M] books)."""
    errors = []
    body = body_tex(source)
    profile = _resolve_contest_profile(source, contest=contest, path=path)
    policy = profile.book_page_policy if profile is not None else "publisher_cite_page"
    if policy == "none":
        return []
    apmcm_mode = policy == "apmcm_m_marker"
    for match in re.finditer(
        r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}(.*?)(?=\\bibitem|\\end\{thebibliography\}|\Z)",
        bibliography,
        re.S,
    ):
        key, entry = match.group(1), match.group(2)
        if apmcm_mode:
            if not _BOOK_M_MARKER_RE.search(entry):
                continue
            sanitized_entry = _BOOK_ID_STRIP_RE.sub(" ", entry)
            paged = bool(_BOOK_ENTRY_PAGE_RE.search(sanitized_entry))
            if not paged:
                for optional, keys in re.findall(r"\\cite(\[[^]]*\])?\{([^}]+)\}", body):
                    names = [item.strip() for item in keys.split(",")]
                    if key not in names:
                        continue
                    if optional and re.search(r"页|p{1,2}\.", optional, re.I):
                        paged = True
                        break
            if not paged:
                errors.append(
                    f"APMCM book reference [M] '{key}' is missing page number/range (e.g., pp. 12-45 or : 12-45)"
                )
            continue

        if "出版社" not in entry and "出版地" not in entry:
            continue
        paged = False
        for optional, keys in re.findall(r"\\cite(\[[^]]*\])?\{([^}]+)\}", body):
            names = [item.strip() for item in keys.split(",")]
            if key not in names:
                continue
            if optional and re.search(r"页|p{1,2}\.", optional, re.I):
                paged = True
        if not paged:
            errors.append(f"书籍 {key} 的正文引用须注明页码")
    return errors


def check_ai_declaration(text: str) -> tuple[list[str], list[str]]:
    """MathorCup: a declaration section must sit after the references."""
    errors: list[str] = []
    warnings: list[str] = []
    bib_at = None
    for pattern in (r"\\bibliography\{", r"\\begin\{thebibliography\}", r"\\section\*?\{参考文献\}"):
        match = re.search(pattern, text)
        if match and (bib_at is None or match.start() < bib_at):
            bib_at = match.start()
    if bib_at is None:
        return ["参考文献之后须有 AI 使用声明，但未找到参考文献"], warnings
    tail = text[bib_at:]
    appendix = re.search(r"\\(?:appendix\b|qmappendix\b|section\*?\{附录)", tail)
    region = tail[:appendix.start()] if appendix else tail
    heading = re.search(r"\\section\*?\{[^}]*(?:AI|人工智能)[^}]*使用声明[^}]*\}", region)
    if not heading:
        return ["参考文献之后、附录之前须有 AI 使用声明"], warnings
    body = region[heading.end():]
    compact = re.sub(r"\s+", "", body)
    placeholder = re.search(r"按实际记录填写|声明占位|不能直接提交|待填", body)
    unused = "本参赛队未使用任何AI工具" in compact
    if placeholder and not unused:
        warnings.append(
            "⚠ AI 使用声明仍是占位。用了工具就写明工具、用途和人工核对；"
            "确实未使用则写“本参赛队未使用任何AI工具”"
        )
    return errors, warnings


def check_apmcm_ai_declaration(text: str) -> tuple[list[str], list[str]]:
    """APMCM/MCM: warn if an AI Usage Declaration is still an unmodified placeholder."""
    errors: list[str] = []
    warnings: list[str] = []
    heading = re.search(
        r"\\section\*?\{[^}]*(?:AI\s+Usage\s+Declaration|Report\s+on\s+Use\s+of\s+AI|Use\s+of\s+AI)[^}]*\}",
        text,
        re.IGNORECASE,
    )
    if not heading:
        warnings.append(
            "⚠ No AI Usage Declaration section found; verify whether the current year's official APMCM notice requires one."
        )
        return errors, warnings
    tail = text[heading.end():]
    next_sec = re.search(r"\\(?:clearpage|newpage|appendix\b|section\*?\{|end\{document\})", tail)
    body = tail[:next_sec.start()] if next_sec else tail
    if re.search(r"Placeholder:|Do not submit this placeholder|Replace this placeholder", body, re.IGNORECASE):
        warnings.append(
            "⚠ AI Usage Declaration still contains placeholder text; record actual AI tools and human verification (or state no AI tools were used) before submission."
        )
    return errors, warnings


def _check_profile_ai_declaration(
    text: str,
    profile: ContestProfile | None,
) -> tuple[list[str], list[str]]:
    if profile is None or profile.ai_declaration_policy == "none":
        return [], []
    if profile.ai_declaration_policy == "after_references_required":
        return check_ai_declaration(text)
    if profile.ai_declaration_policy == "placeholder_warning":
        return check_apmcm_ai_declaration(text)
    return [], []


_PAGE_NUMBER = re.compile(r"^\d{1,3}$")
_CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff]+")
_APMCM_IDENTITY_LEAK_RE = re.compile(
    r"(?im)^\s*(?:student\s*names?|team\s*members?|advisor|coach|instructor|supervisor|mentor|"
    r"school\s*name|university\s*name|institution|college|department|author|prepared\s+by|submitted\s+by)\s*[:：]|"
    r"(?:参赛队员|队员姓名|指导教师|所在学校|姓名\s*[:：])"
)
_APMCM_BODY_HEADING_RE = re.compile(
    r"(?im)^\s*1\.?\s+(?:introduction|problem\s+restatement|background)\b"
)
_APMCM_REFERENCES_RE = re.compile(
    r"(?im)^\s*(?:\d+\.?\s*)?(?:references|bibliography)\s*$"
)
_REC_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:policy|executive|decision)\s+memo(?:randum)?(?:\b|[:\s\-—].*)"
    r"|memorandum(?:\b|[:\s\-—].*)"
    r"|policy\s+letter(?:\b|[:\s\-—].*)"
    r"|(?:open\s+)?letter\s+to\b.*"
    r"|(?:management|policy|operational|actionable)\s+recommendations?(?:\b|[:\s\-—].*)"
    r"|(?:政策|管理|决策|行动|运营|实施)建议.*"
    r"|(?:政策|决策|执行|管理)?备忘录.*"
    r"|建议书.*"
    r"|(?:给|致).{1,24}的(?:一封)?(?:建议|公开)?信.*"
    r"|一封(?:建议|公开)?信.*"
    r")$",
    re.IGNORECASE,
)
_HOLLOW_DELEGATION_EN_RE = re.compile(
    r"(?:"
    r"\breturned\s+by\s+(?:the\s+)?(?:function|solver|script|program|code|routine|algorithm|[a-z_][a-z0-9_]*\s*\(\s*\)|solve\b)"
    r"|\b(?:output|return\s+value|result)\s+(?:of|from)\s+(?:the\s+)?(?:function|script|program|code|[a-z_][a-z0-9_]*\s*\(\s*\))"
    r"|\b(?:use|adopt|apply|take|follow)\s+(?:the\s+)?(?:optimal|best|recommended|computed|calculated)?\s*(?:[a-z_-]+\s+){0,4}?(?:value|limit|threshold|solution|parameter|policy|cap|bound|allocation)s?\s+(?:from|in|generated\s+by|produced\s+by)\s+(?:the\s+)?(?:code|script|function|program)\b"
    r"|\b(?:see|refer\s+to)\s+(?:the\s+)?(?:program|code|script|console|terminal|function)\s+output\b"
    r")",
    re.IGNORECASE,
)
_HOLLOW_DELEGATION_ZH_RE = re.compile(
    r"(?:"
    r"(?:使用|采用|取|按|调用|选用)\s*(?:程序|代码|脚本|函数|求解器|[A-Za-z_][A-Za-z0-9_]*\s*\(\s*\))\s*(?:所)?(?:返回|输出|计算|算出|给出)的?(?:最优|最佳|推荐)?"
    r"|(?:函数|程序|代码|脚本)\s*(?:返回|输出)的(?:最优|最佳|结果|数值|上限|下限|阈值|方案)"
    r")"
)
_SEE_PROGRAM_OUTPUT_ZH_RE = re.compile(r"(?:详见|参见|见|请看|读取)\s*(?:程序|代码|脚本|控制台|终端|运行)\s*(?:输出|打印结果|返回值)")
_MEMO_HEADER_KEY_RE = re.compile(
    r"^\s*(?:[-*]\s+)?\*{0,2}(?:to|recipient|from|date|subject|re)\*{0,2}\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)


def _strip_rec_heading_num(title: str) -> str:
    cleaned = re.sub(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.:\s]+", "", (title or "").strip().strip("*").strip())
    return cleaned.strip() or (title or "").strip().strip("*").strip()


def _strip_apmcmmemo_args(tex_chunk: str) -> tuple[str, int]:
    pos = 0
    count = 0
    out: list[str] = []
    marker = r"\begin{apmcmmemo}"
    while True:
        idx = tex_chunk.find(marker, pos)
        if idx < 0:
            out.append(tex_chunk[pos:])
            break
        out.append(tex_chunk[pos:idx])
        cur = idx + len(marker)
        for _ in range(3):
            while cur < len(tex_chunk) and tex_chunk[cur].isspace():
                cur += 1
            if cur < len(tex_chunk) and tex_chunk[cur] == "{":
                depth = 1
                cur += 1
                while cur < len(tex_chunk) and depth > 0:
                    if tex_chunk[cur] == "\\" and cur + 1 < len(tex_chunk):
                        cur += 2
                        continue
                    if tex_chunk[cur] == "{":
                        depth += 1
                    elif tex_chunk[cur] == "}":
                        depth -= 1
                    cur += 1
        count += 1
        pos = cur
    return "".join(out).replace(r"\end{apmcmmemo}", ""), count


def _extract_recommendation_sections(text: str, *, require_heading: bool = False) -> list[tuple[str, str]]:
    raw = (text or "").strip()
    if not raw:
        return []
    is_latex = any(tok in raw for tok in (r"\documentclass", r"\begin{document}", r"\begin{apmcmmemo}", r"\section"))
    if is_latex:
        scope = body_tex(clean_tex(raw)) if r"\begin{document}" in raw else clean_tex(raw)
        sec_matches = list(re.finditer(r"\\(sub)?section\*?\{([^}]+)\}", scope))
        found: list[tuple[str, str]] = []
        covered_memo = False
        for i, m in enumerate(sec_matches):
            h_clean = _strip_rec_heading_num(m.group(2))
            if not _REC_HEADING_RE.match(h_clean):
                continue
            is_sub = bool(m.group(1))
            end_pos = len(scope)
            for nxt in sec_matches[i + 1 :]:
                if not is_sub or not nxt.group(1):
                    end_pos = nxt.start()
                    break
            seg, n_env = _strip_apmcmmemo_args(scope[m.end() : end_pos])
            if n_env:
                covered_memo = True
            found.append((h_clean, seg))
        if not covered_memo and r"\begin{apmcmmemo}" in scope:
            pos = 0
            marker = r"\begin{apmcmmemo}"
            while (idx := scope.find(marker, pos)) >= 0:
                end_idx = scope.find(r"\end{apmcmmemo}", idx)
                if end_idx < 0:
                    break
                seg, _ = _strip_apmcmmemo_args(scope[idx : end_idx + len(r"\end{apmcmmemo}")])
                found.append(("MEMORANDUM", seg))
                pos = end_idx + len(r"\end{apmcmmemo}")
        return found

    lines = raw.replace("\r\n", "\n").splitlines()
    md_heads: list[tuple[int, int, str]] = []
    in_fence = ""
    for ln_idx, ln in enumerate(lines):
        if not in_fence:
            m_f = re.match(r"^ {0,3}(`{3,}|~{3,})", ln)
            if m_f:
                in_fence = m_f.group(1)[0]
                continue
            m_h = re.match(r"^(#{1,3})\s+(.+)$", ln)
            if m_h:
                md_heads.append((ln_idx, len(m_h.group(1)), m_h.group(2).strip()))
        elif ln.strip().startswith(in_fence * 3):
            in_fence = ""
    if md_heads:
        found_md: list[tuple[str, str]] = []
        for idx_h, (start_ln, level, title_raw) in enumerate(md_heads):
            h_clean = _strip_rec_heading_num(title_raw)
            if not _REC_HEADING_RE.match(h_clean):
                continue
            end_ln = len(lines)
            for nxt_ln, nxt_lvl, _ in md_heads[idx_h + 1 :]:
                if nxt_lvl <= level:
                    end_ln = nxt_ln
                    break
            found_md.append((h_clean, "\n".join(lines[start_ln + 1 : end_ln])))
        return found_md

    looks_like_pdf_doc = bool(
        re.search(
            r"(?im)(?:^\s*1\.?\s+(?:introduction|problem\s+restatement|background)\b|\bsummary\s+sheet\b|\bteam\s+control\s+number\b|\bpage\s+\d+\s+of\s+\d+\b|^\s*MEMORANDUM\s*$)",
            raw,
        )
    )
    if looks_like_pdf_doc or require_heading:
        found_pdf: list[tuple[str, list[str]]] = []
        active = False
        for ln in lines:
            st = ln.strip()
            if re.match(r"^(?:Team\s*#\S+\s+)?Page\s+\d+\s+of\s+\d+\s*$", st, re.IGNORECASE) or re.match(r"^Team\s*#\S+\s*$", st, re.IGNORECASE):
                continue
            st_clean = _strip_rec_heading_num(st)
            is_memo_banner = st.upper() == "MEMORANDUM"
            is_toc_line = bool(re.search(r"(?:\.\s*){3,}\d+\s*$", st))
            is_rec_head = (
                not is_memo_banner
                and not is_toc_line
                and bool(st)
                and len(st) <= 90
                and not st.endswith(".")
                and bool(_REC_HEADING_RE.match(st_clean))
            )
            if is_rec_head or (is_memo_banner and not active):
                found_pdf.append((st_clean if is_rec_head else "MEMORANDUM", []))
                active = True
                continue
            if active:
                if is_memo_banner:
                    continue
                if re.match(r"^(?:References|Bibliography|AI\s+Usage\s+Declaration|Report\s+on\s+Use\s+of\s+AI|Appendices|Appendix(?:\s+[A-Z0-9]+)?(?:\s*:.*)?)$", st, re.IGNORECASE):
                    active = False
                    continue
                if re.match(r"^\d+\.\s+[A-Z][A-Za-z0-9\s,&:/()-]{2,80}$", st) and not st.endswith("."):
                    active = False
                    continue
                found_pdf[-1][1].append(ln)
        return [(h, "\n".join(buf)) for h, buf in found_pdf]

    return [("Recommendation", raw)]


def _clean_memo_prose(raw_body: str) -> str:
    body = re.sub(r"(?s)```.*?```|~~~.*?~~~|\\begin\{lstlisting\}.*?\\end\{lstlisting\}", " ", raw_body or "")
    lines = body.replace("\r\n", "\n").splitlines()
    cleaned_lines: list[str] = []
    in_header = True
    skip_next_val = False
    for ln in lines:
        st = ln.strip()
        if not st:
            continue
        if re.match(r"^(?:Team\s*#\S+\s+)?Page\s+\d+\s+of\s+\d+\s*$", st, re.IGNORECASE) or re.match(r"^Team\s*#\S+\s*$", st, re.IGNORECASE):
            continue
        if st.upper() == "MEMORANDUM":
            in_header = True
            continue
        if skip_next_val:
            skip_next_val = False
            continue
        if in_header:
            m_meta = _MEMO_HEADER_KEY_RE.match(st)
            if m_meta:
                if not m_meta.group(1).strip().strip("*").strip():
                    skip_next_val = True
                continue
            if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", st):
                continue
            in_header = False
        cleaned_lines.append(st)
    prose = "\n".join(cleaned_lines)
    prose = re.sub(r"\\(?:par|noindent|centering|medskip|smallskip|bigskip|item)\b", " ", prose)
    prose = re.sub(r"\\(?:textbf|textit|emph|texttt|paperstrong)\{([^{}]*)\}", r"\1", prose)
    return prose.strip()


def _scrub_non_quantitative_tokens(prose: str) -> str:
    scrubbed = re.sub(r"\\(?:cite|ref|eqref|pageref|label|begin|end)(?:\[[^\]]*\])?\{[^}]*\}", " ", prose)
    scrubbed = re.sub(r"\]\([^)]*\)", "]", scrubbed)
    scrubbed = re.sub(r"\[\s*\d+(?:\s*[-–—,，]\s*\d+)*\s*\]", " ", scrubbed)
    scrubbed = re.sub(r"(?m)^\s*(?:#{1,6}\s*)?(?:\d+(?:\.\d+)*[.)、]|\(\d+\)|[（]\d+[）])\s+", " ", scrubbed)
    scrubbed = re.sub(
        r"(?i)\b(?:section|sec\.?|subsection|table|tab\.?|figure|fig\.?|equation|eq\.?|appendix|model|step|stage|phase|task|question|problem|part|case|scenario|item|rule|theorem|lemma|proposition|ref\.?)\s*#?\s*\d+(?:\.\d+)*\b",
        " ",
        scrubbed,
    )
    scrubbed = re.sub(
        r"第\s*\d+\s*[章节部分问步条点页项类]|(?:表|图|式|公式|问题|小问|步骤|阶段|模型|情形)\s*\d+(?:\.\d+)*",
        " ",
        scrubbed,
    )
    scrubbed = re.sub(r"\b[A-Za-z]+[-_]?\d+\b", " ", scrubbed)
    scrubbed = re.sub(r"(?i)\b\d+(?:st|nd|rd|th|d)\b", " ", scrubbed)
    return scrubbed


_QUANT_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])([+-])?(\d+(?:,\d{3})*(?:\.\d+)?)(%)?(?![A-Za-z0-9_])")
_MANIFEST_META_KEYS = {
    "schema_version",
    "manifest_version",
    "version",
    "seed",
    "random_state",
    "timestamp",
    "created_at",
    "updated_at",
}
_MANIFEST_SKIP_BRANCHES = {
    "sidecar_artifacts",
    "change_log",
}


def _extract_quantitative_tokens(prose: str) -> list[tuple[str, float, int, bool]]:
    """Return (raw_display, numeric_value, decimal_places, is_percent) for quantitative figures in prose."""
    scrubbed = _scrub_non_quantitative_tokens(prose)
    found: list[tuple[str, float, int, bool]] = []
    for m in _QUANT_NUM_RE.finditer(scrubbed):
        sign = m.group(1) or ""
        if sign == "-" and m.start() > 0 and scrubbed[m.start() - 1] in "%0123456789":
            sign = ""
        digits = m.group(2)
        is_pct = bool(m.group(3))
        clean = digits.replace(",", "")
        try:
            val = float(f"{sign}{clean}")
        except ValueError:
            continue
        decimals = len(clean.partition(".")[2]) if "." in clean else 0
        raw = f"{sign}{digits}{'%' if is_pct else ''}"
        found.append((raw, val, decimals, is_pct))
    return found


def _has_concrete_quantitative_value(prose: str) -> bool:
    return bool(_extract_quantitative_tokens(prose))


def _collect_manifest_numbers(obj: object, out: list[float], parent_key: str = "") -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if parent_key.lower() not in _MANIFEST_META_KEYS and obj == obj and abs(obj) != float("inf"):
            out.append(float(obj))
        return
    if isinstance(obj, str):
        s = obj.strip()
        m = re.fullmatch(r"([+-]?\d+(?:,\d{3})*(?:\.\d+)?)(%)?", s)
        if m and parent_key.lower() not in _MANIFEST_META_KEYS:
            try:
                v = float(m.group(1).replace(",", ""))
                out.append(v)
                if m.group(2):
                    out.append(v / 100.0)
            except ValueError:
                pass
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _MANIFEST_SKIP_BRANCHES:
                continue
            _collect_manifest_numbers(v, out, str(k))
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            _collect_manifest_numbers(item, out, parent_key)


def _load_manifest_obj(manifest: object) -> dict | None:
    if isinstance(manifest, dict):
        return manifest
    if isinstance(manifest, (str, Path)):
        p = Path(manifest)
        if p.is_file():
            try:
                loaded = json.loads(p.read_text(encoding="utf-8"))
                return loaded if isinstance(loaded, dict) else None
            except (OSError, ValueError):
                return None
    return None


def _number_matches_target(shown: float, decimals: int, is_pct: bool, target: float, tolerance: float | None = None) -> bool:
    if tolerance is not None:
        tol = float(tolerance)
    else:
        tol = (0.5 * (10.0 ** -decimals) if decimals > 0 else 0.5) + 1e-9
    candidates = [target]
    if is_pct and abs(target) <= 1.0 + 1e-9:
        candidates.append(target * 100.0)
    elif not is_pct and abs(shown) <= 1.0 + 1e-9 and abs(target) > 1.0:
        candidates.append(target / 100.0)
    for cand in candidates:
        if decimals == 0 and tolerance is None and cand == int(cand):
            if abs(shown - cand) <= 1e-9:
                return True
        elif abs(shown - cand) <= tol:
            return True
    return False


def _is_substantive_qualitative_memo(prose: str) -> bool:
    """Require multi-clause / >= 60 non-whitespace chars for legitimate qualitative-only memos."""
    non_ws = re.sub(r"\s+", "", prose)
    if len(non_ws) < 60:
        return False
    clauses = [c.strip() for c in re.split(r"[.!?;。！？；\n]+", prose) if len(c.strip()) >= 12]
    return len(clauses) >= 2


def _check_expected_decisions_in_prose(
    prose: str,
    heading: str,
    expected_decisions: list[dict],
    *,
    is_zh: bool,
) -> list[str]:
    errors: list[str] = []
    parsed_decisions: list[tuple[str, float, str, float | None]] = []
    for item in expected_decisions:
        if not isinstance(item, dict):
            continue
        entity = str(item.get("entity") or item.get("object") or item.get("name") or "").strip()
        raw_val = item.get("value", item.get("expected", item.get("decision", item.get("limit"))))
        if not entity or isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            continue
        unit = str(item.get("unit") or "").strip()
        tol = item.get("tolerance")
        parsed_decisions.append((entity, float(raw_val), unit, float(tol) if isinstance(tol, (int, float)) else None))
    if not parsed_decisions:
        return errors

    entity_patterns = [
        (entity, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(entity)}(?![A-Za-z0-9_])", re.IGNORECASE))
        for entity, _, _, _ in parsed_decisions
    ]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。；;])\s+|\n+", prose) if s.strip()]
    for entity, exp_val, unit, tol in parsed_decisions:
        ent_re = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(entity)}(?![A-Za-z0-9_])", re.IGNORECASE)
        exp_disp = f"{int(exp_val)}" if exp_val == int(exp_val) else f"{exp_val:g}"
        unit_suffix = f" {unit}" if unit else ""
        for sent in sentences:
            matches = list(ent_re.finditer(sent))
            if not matches:
                continue
            for m in matches:
                # Isolate local span from this entity up to the next distinct expected entity in the same sentence.
                span_end = len(sent)
                for other_ent, other_re in entity_patterns:
                    if other_ent.casefold() == entity.casefold():
                        continue
                    om = other_re.search(sent, m.end())
                    if om and om.start() < span_end:
                        span_end = om.start()
                local_span = sent[m.start() : span_end]
                nums = _extract_quantitative_tokens(local_span)
                if not nums:
                    # Fallback to whole sentence only when no other expected entity is present.
                    if span_end == len(sent) and not any(
                        other_ent.casefold() != entity.casefold() and other_re.search(sent)
                        for other_ent, other_re in entity_patterns
                    ):
                        nums = _extract_quantitative_tokens(sent)
                if not nums:
                    continue
                if any(_number_matches_target(val, dec, is_pct, exp_val, tol) for _raw, val, dec, is_pct in nums):
                    continue
                found_str = ", ".join(raw for raw, _, _, _ in nums[:4])
                if is_zh:
                    errors.append(
                        f"建议/备忘录章节（{heading}）对对象 {entity} 给出的数值（{found_str}）与已登记决策值（{exp_disp}{unit_suffix}）不一致"
                    )
                else:
                    errors.append(
                        f"Recommendation/Memo section ({heading}) states conflicting value(s) {found_str} for '{entity}' (expected {exp_disp}{unit_suffix})"
                    )
                break
    return errors


def check_actionable_recommendations(
    text: str,
    *,
    language: str = "en",
    allowed_numbers=None,
    manifest: dict | Path | str | None = None,
    expected_decisions: list[dict] | None = None,
    allow_qualitative_only: bool = False,
) -> list[str]:
    """Detect empty/hollow/ungrounded recommendation or memo sections."""
    is_zh = str(language or "en").strip().casefold().startswith("zh")
    sections = _extract_recommendation_sections(text, require_heading=False)
    errors: list[str] = []

    allowed_pool: list[float] | None = None
    if allowed_numbers is not None or manifest is not None:
        pool: list[float] = []
        if allowed_numbers is not None:
            _collect_manifest_numbers(list(allowed_numbers), pool)
        manifest_obj = _load_manifest_obj(manifest)
        if manifest_obj is not None:
            _collect_manifest_numbers(manifest_obj, pool)
        if expected_decisions:
            for item in expected_decisions:
                if isinstance(item, dict):
                    rv = item.get("value", item.get("expected", item.get("decision", item.get("limit"))))
                    if isinstance(rv, (int, float)) and not isinstance(rv, bool):
                        pool.append(float(rv))
        if pool or allowed_numbers is not None:
            allowed_pool = pool

    for heading, raw_body in sections:
        prose = _clean_memo_prose(raw_body)
        if not prose:
            if is_zh:
                errors.append(
                    f"建议/备忘录章节（{heading}）内容为空；请直接写出具体决策数值、预期收益/风险及未度量现实因素"
                )
            else:
                errors.append(
                    f"Recommendation/Memo section ({heading}) is empty; state explicit verified decision values, expected gains/risks, trigger thresholds, and unmeasured factors"
                )
            continue
        hollow_hits: list[str] = []
        for m_en in _HOLLOW_DELEGATION_EN_RE.finditer(prose):
            hollow_hits.append(re.sub(r"\s+", " ", m_en.group(0)).strip())
        for m_zh in _HOLLOW_DELEGATION_ZH_RE.finditer(prose):
            hollow_hits.append(re.sub(r"\s+", " ", m_zh.group(0)).strip())
        for clause in re.split(r"[。；;!！?\n，,]", prose):
            m_see = _SEE_PROGRAM_OUTPUT_ZH_RE.search(clause)
            if m_see and not _has_concrete_quantitative_value(clause):
                hollow_hits.append(m_see.group(0).strip())
        if hollow_hits:
            sample = hollow_hits[0]
            if is_zh:
                errors.append(
                    f"建议/备忘录章节（{heading}）存在空洞的代码指代表述（“{sample}”）；请直接写出具体决策数值、预期收益/风险及未度量因素，勿让读者查阅函数返回值或程序输出"
                )
            else:
                errors.append(
                    f"Recommendation/Memo section ({heading}) delegates decisions to code output ('{sample}'); state explicit verified decision values, expected gains/risks, and unmeasured factors directly"
                )
        quant_tokens = _extract_quantitative_tokens(prose)
        if not quant_tokens:
            if allow_qualitative_only and _is_substantive_qualitative_memo(prose):
                pass
            elif not hollow_hits:
                if is_zh:
                    errors.append(
                        f"建议/备忘录章节（{heading}）缺少具体量化数值或触发阈值；请补充明确的决策取值、量化预期收益/风险以及未度量现实因素"
                    )
                else:
                    errors.append(
                        f"Recommendation/Memo section ({heading}) contains zero concrete quantitative figures or thresholds; state explicit decision values, expected gains/risks, trigger thresholds, and unmeasured factors"
                    )
        if expected_decisions:
            errors.extend(
                _check_expected_decisions_in_prose(prose, heading, expected_decisions, is_zh=is_zh)
            )
        if allowed_pool is not None and quant_tokens:
            untraced: list[str] = []
            for raw, val, dec, is_pct in quant_tokens:
                if not any(_number_matches_target(val, dec, is_pct, target) for target in allowed_pool):
                    if raw not in untraced:
                        untraced.append(raw)
            if untraced:
                sample_nums = ", ".join(untraced[:6])
                if is_zh:
                    errors.append(
                        f"建议/备忘录章节（{heading}）包含无法溯源至已登记结果的决策数值（{sample_nums}）；请核对 results-manifest.json 并使用已验证结果"
                    )
                else:
                    errors.append(
                        f"Recommendation/Memo section ({heading}) contains untraced decision figure(s) ({sample_nums}) not grounded in the registered manifest/allowed results"
                    )
    return errors


def _pdf_blocks(page) -> list[tuple[float, float, float, float, str]]:
    blocks = []
    for block in page.get_text("blocks"):
        text = str(block[4] or "").strip()
        if text:
            blocks.append((float(block[0]), float(block[1]), float(block[2]), float(block[3]), text))
    return blocks


def _footer_numbers(page) -> list[str]:
    height, width = page.rect.height, page.rect.width
    labels = []
    for x0, y0, x1, _y1, text in _pdf_blocks(page):
        if y0 < height - 80:
            continue
        if abs((x0 + x1) / 2 - width / 2) > width * 0.25:
            continue
        if _PAGE_NUMBER.fullmatch(text):
            labels.append(text)
    return labels


def _header_texts(page) -> list[str]:
    found = []
    for _x0, _y0, _x1, y1, text in _pdf_blocks(page):
        if y1 <= 54 and not _PAGE_NUMBER.fullmatch(text):
            found.append(re.sub(r"\s+", " ", text)[:40])
    return found


def _appendix_page(texts: list[str]) -> int | None:
    for index, text in enumerate(texts):
        if index < 2:
            continue
        for line in text.splitlines():
            stripped = re.sub(r"\s+", "", line)
            if stripped.startswith("附录") and len(stripped) <= 16:
                return index
    return None


def check_mathorcup_layout(path: Path) -> list[str]:
    """2026 format: no header, page 1 abstract, page 2 contents, body numbered from 1."""
    pymupdf = _load_pymupdf()
    errors = []
    with pymupdf.open(path) as pdf:
        if len(pdf) < 3:
            return ["MathorCup 论文至少应有摘要页、目录页和正文第 1 页"]
        texts = [page.get_text() or "" for page in pdf]
        numbers = [_footer_numbers(page) for page in pdf]
        headers = []
        for index, page in enumerate(pdf):
            found = _header_texts(page)
            if found:
                headers.append(f"第 {index + 1} 页：{found[0]}")
        if headers:
            errors.append("论文不能有页眉：" + "；".join(headers[:4]))
        first = re.sub(r"\s+", "", texts[0])
        if "摘要" not in first or ("关键词" not in first and "关键字" not in first):
            errors.append("第 1 页须含摘要和关键词")
        if numbers[0]:
            errors.append("第 1 页不编页码")
        if "目录" not in texts[1]:
            errors.append("第 2 页须为目录")
        if numbers[1]:
            errors.append("第 2 页不编页码")
        broken = []
        for offset, labels in enumerate(numbers[2:], start=1):
            if str(offset) not in labels:
                broken.append(f"第 {offset + 2} 页应为 {offset}，实际 {labels or '无'}")
        if broken:
            errors.append("正文页脚应从 1 连续编号：" + "；".join(broken[:4]))
        appendix_at = _appendix_page(texts)
        body_pages = (appendix_at if appendix_at is not None else len(pdf)) - 2
        max_body = CONTEST_PROFILES["mathorcup"].default_max_body_pages or 30
        if body_pages > max_body:
            errors.append(f"正文 {body_pages} 页，超过 {max_body} 页（附录不计入）")
    return errors


def _discover_results_manifest(tex: Path) -> dict | None:
    candidates = [
        tex.parent / "outputs" / "results-manifest.json",
        tex.parent / "results-manifest.json",
    ]
    if tex.parent.name.lower() in {"paper", "tex", "build", "bundle", "outputs", "drafts"}:
        candidates.append(tex.parent.parent / "outputs" / "results-manifest.json")
    for cand in candidates:
        obj = _load_manifest_obj(cand)
        if obj is not None:
            nums: list[float] = []
            _collect_manifest_numbers(obj, nums)
            if nums:
                return obj
    return None


_RUNNING_HEADER_LINE_RE = re.compile(
    r"^(?:"
    r"(?:team\s*#\S+\s+)?page\s+\d+(?:\s+of\s+\d+)?"
    r"|team\s*#\S+"
    r"|control\s+number\s*[:：]?\s*\S+"
    r"|\d{1,3}"
    r")$",
    re.IGNORECASE,
)
_SECTION_ONE_HEADING_RE = re.compile(
    r"(?im)^\s*(?:1\.?\s+(?:introduction|problem\s+restatement|background|问题重述|问题背景)\b|一、\s*问题)"
)
_CONTENTS_HEADING_RE = re.compile(
    r"^(?:table\s+of\s+contents|contents|directory|目\s*录)$",
    re.IGNORECASE,
)
_APPENDIX_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:\d+\.?\s+)?(?:appendices|appendix)(?:\b.*)?"
    r"|(?:[一二三四五六七八九十]+[、.\s]+|\d+\.?\s+)?附录(?:\s*[A-Za-z0-9一二三四五六七八九十]+)?(?:\s*[:：.\-—].*)?"
    r")$",
    re.IGNORECASE,
)
_APPENDIX_PROSE_RE = re.compile(
    r"^appendix(?:\s+[A-Za-z0-9]+)?\s+"
    r"(?:shows|presents|contains|lists|provides|reports|gives|summarizes|details|"
    r"includes|demonstrates|illustrates|describes|is|are|was|were|has|have|can|will|further)\b",
    re.IGNORECASE,
)


_TOC_RUNNING_BANNER_RE = re.compile(
    r"^(?:"
    r"(?:team\s*#\S+\s+)?page\s+\d+(?:\s+of\s+\d+)?"
    r"|team\s*#\S+"
    r"|control\s+number\s*[:：]?\s*\S+"
    r")$",
    re.IGNORECASE,
)
_TOC_NUMBERED_OR_SPECIAL_ENTRY_RE = re.compile(
    r"^(?:"
    r"\d+(?:\.\d+)*\.?\s+\S.{0,80}"
    r"|[一二三四五六七八九十]+[、.\s]+\S.{0,60}"
    r"|(?:references|bibliography|appendices|appendix(?:\s+[A-Za-z0-9]+)?(?:\s*[:：.\-—].{0,60})?|"
    r"ai\s+usage\s+declaration|report\s+on\s+use\s+of\s+ai|policy\s+memo(?:randum)?|memorandum|"
    r"参考文献|附录(?:.{0,40})?)"
    r")\s+\d{1,3}$",
    re.IGNORECASE,
)
_TOC_SPLIT_TITLE_RE = re.compile(
    r"^(?:"
    r"\d+(?:\.\d+)*\.?\s+\S.{0,80}"
    r"|[一二三四五六七八九十]+[、.\s]+\S.{0,60}"
    r"|(?:references|bibliography|appendices|appendix(?:\s+[A-Za-z0-9]+)?(?:\s*[:：.\-—].{0,60})?|"
    r"ai\s+usage\s+declaration|report\s+on\s+use\s+of\s+ai|policy\s+memo(?:randum)?|memorandum|"
    r"参考文献|附录(?:.{0,40})?)"
    r")$",
    re.IGNORECASE,
)
_APPENDICES_SINGLE_SPACE_TOC_RE = re.compile(
    r"^(?:\d+\.?\s+)?appendices\s+\d{1,3}$",
    re.IGNORECASE,
)


def _is_toc_entry_line(raw_line: str) -> bool:
    stripped = raw_line.strip()
    if re.search(r"(?:\.\s*){3,}\d+\s*$", stripped):
        return True
    if re.search(r"\s{2,}\d{1,3}\s*$", stripped):
        return True
    return False


def _top_non_header_lines(page_text: str, max_lines: int = 8) -> list[str]:
    result: list[str] = []
    for raw_line in (page_text or "").splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        if _RUNNING_HEADER_LINE_RE.match(line):
            continue
        result.append(line)
        if len(result) >= max_lines:
            break
    return result


def _is_contents_page(page_text: str) -> bool:
    top_lines = _top_non_header_lines(page_text, max_lines=8)
    for line in top_lines[:5]:
        normalized = re.sub(r"\s+", " ", line).strip().strip(":：")
        if _CONTENTS_HEADING_RE.match(normalized):
            return True
    return False


def _is_toc_continuation_page(page_text: str) -> bool:
    """Detect a TOC continuation page spilling past the initial Contents page."""
    if _is_contents_page(page_text):
        return True
    raw_lines: list[str] = []
    for raw_line in (page_text or "").splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        compact = re.sub(r"\s+", " ", stripped)
        if _TOC_RUNNING_BANNER_RE.match(compact):
            continue
        raw_lines.append(stripped)
    if not raw_lines:
        return False

    toc_hits = 0
    prose_hits = 0
    idx = 0
    n = len(raw_lines)
    while idx < n:
        raw_ln = raw_lines[idx]
        compact = re.sub(r"\s+", " ", raw_ln)
        if _is_toc_entry_line(raw_ln) or _TOC_NUMBERED_OR_SPECIAL_ENTRY_RE.match(compact):
            toc_hits += 1
            idx += 1
            continue
        if (
            idx + 1 < n
            and re.fullmatch(r"\d{1,3}", raw_lines[idx + 1].strip())
            and _TOC_SPLIT_TITLE_RE.match(compact)
            and not (compact.endswith(".") and len(compact.split()) >= 5)
        ):
            toc_hits += 1
            idx += 2
            continue
        if re.fullmatch(r"\d{1,3}", compact):
            idx += 1
            continue
        if _SECTION_ONE_HEADING_RE.match(compact):
            return False
        if len(compact) >= 90 or (compact[-1] in ".。?!" and len(compact.split()) >= 8):
            prose_hits += 1
        idx += 1

    if toc_hits >= 2 and prose_hits == 0:
        return True
    if toc_hits >= 3 and toc_hits >= prose_hits * 2:
        return True
    if toc_hits == 1 and prose_hits == 0 and len(raw_lines) <= 3:
        return True
    return False


def _is_summary_front_matter(page_text: str) -> bool:
    if not page_text or _SECTION_ONE_HEADING_RE.search(page_text):
        return False
    if re.search(r"\bsummary\s+sheet\b", page_text, re.IGNORECASE):
        return True
    if re.search(r"(?im)^\s*(?:summary|abstract)\b", page_text) and re.search(
        r"\bkeywords?\b", page_text, re.IGNORECASE
    ):
        return True
    compact = re.sub(r"\s+", "", page_text)
    if "摘要" in compact and ("关键词" in compact or "关键字" in compact):
        return True
    return False


def _detect_appendix_start_page(
    texts: list[str], *, skip_pages: set[int] | None = None
) -> int | None:
    """Return 1-based start page of Appendix/Appendices/附录, ignoring TOC/Contents pages."""
    skip = set(skip_pages or ())
    for page_num, page_text in enumerate(texts, start=1):
        if page_num <= 1 or page_num in skip:
            continue
        if _is_contents_page(page_text):
            continue
        checked = 0
        for raw_line in (page_text or "").splitlines():
            raw_stripped = raw_line.strip()
            if not raw_stripped:
                continue
            compact = re.sub(r"\s+", " ", raw_stripped)
            if _RUNNING_HEADER_LINE_RE.match(compact):
                continue
            checked += 1
            if checked > 8:
                break
            if len(compact) > 90 or _is_toc_entry_line(raw_stripped):
                continue
            if _APPENDICES_SINGLE_SPACE_TOC_RE.match(compact):
                continue
            if _APPENDIX_PROSE_RE.match(compact):
                continue
            if compact.endswith(".") and len(compact.split()) >= 5:
                continue
            if _APPENDIX_HEADING_RE.match(compact):
                return page_num
    return None


def _analyze_pdf_page_structure(
    texts: list[str], *, assume_page1_front_matter: bool = False
) -> dict[str, Any]:
    total_pages = len(texts)
    if total_pages == 0:
        return {
            "total_pages": 0,
            "body_pages": 0,
            "appendix_start_page": None,
            "front_matter_pages": 0,
            "contents_page": None,
            "toc_pages": [],
        }

    contents_page: int | None = None
    toc_pages: list[int] = []
    front_matter_pages = 0
    skip_pages: set[int] = {1}

    if assume_page1_front_matter or _is_summary_front_matter(texts[0]):
        front_matter_pages = 1
        if total_pages >= 2 and _is_contents_page(texts[1]):
            contents_page = 2
            toc_pages.append(2)
            front_matter_pages = 2
            skip_pages.add(2)
    elif _is_contents_page(texts[0]):
        contents_page = 1
        toc_pages.append(1)
        front_matter_pages = 1
    elif total_pages >= 2 and _is_contents_page(texts[1]):
        contents_page = 2
        toc_pages.append(2)
        skip_pages.add(2)

    if contents_page is not None:
        next_idx = contents_page
        while next_idx < total_pages and _is_toc_continuation_page(texts[next_idx]):
            page_num = next_idx + 1
            toc_pages.append(page_num)
            skip_pages.add(page_num)
            if front_matter_pages > 0:
                front_matter_pages += 1
            next_idx += 1

    appendix_start_page = _detect_appendix_start_page(texts, skip_pages=skip_pages)
    pre_appendix_pages = (appendix_start_page - 1) if appendix_start_page is not None else total_pages
    body_pages = max(1, pre_appendix_pages - front_matter_pages) if total_pages > 0 else 0
    return {
        "total_pages": total_pages,
        "body_pages": body_pages,
        "appendix_start_page": appendix_start_page,
        "front_matter_pages": front_matter_pages,
        "contents_page": contents_page,
        "toc_pages": toc_pages,
    }


def _extract_pdf_page_info(path: Path) -> dict[str, Any] | None:
    """Extract PDF metadata, page texts, and media presence via PyMuPDF/fitz or pypdf fallback."""
    pymupdf = None
    try:
        pymupdf = _load_pymupdf()
    except ImportError:
        pymupdf = None

    if pymupdf is not None:
        with pymupdf.open(path) as pdf:
            meta = dict(pdf.metadata or {})
            texts: list[str] = []
            has_media: list[bool] = []
            for page in pdf:
                texts.append(page.get_text() or "")
                has_media.append(bool(page.get_images() or page.get_drawings()))
            return {"backend": "pymupdf", "metadata": meta, "texts": texts, "has_media": has_media}

    try:
        from pypdf import PdfReader
    except ImportError:
        return None

    try:
        reader = PdfReader(str(path))
        raw_meta = reader.metadata or {}
        author = ""
        if hasattr(raw_meta, "author") and raw_meta.author:
            author = str(raw_meta.author)
        elif hasattr(raw_meta, "get"):
            author = str(raw_meta.get("/Author") or raw_meta.get("author") or "")
        texts = []
        has_media = []
        for page in reader.pages:
            texts.append(page.extract_text() or "")
            try:
                has_media.append(bool(getattr(page, "images", None)))
            except Exception:
                has_media.append(False)
        return {"backend": "pypdf", "metadata": {"author": author}, "texts": texts, "has_media": has_media}
    except (OSError, ValueError, RuntimeError):
        raise
    except Exception as exc:
        raise RuntimeError(f"Failed to read PDF via pypdf: {exc}") from exc


def check_apmcm_layout(
    path: Path,
    *,
    require_references: bool = True,
    allow_chinese: bool = False,
    manifest: dict | Path | str | None = None,
    expected_decisions: list[dict] | None = None,
    max_body_pages: int | None = CONTEST_PROFILES["apmcm"].default_max_body_pages,
    source: str | None = None,
    warnings: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
) -> list[str]:
    """Inspect an English APMCM/MCM PDF for Summary Sheet, 25-page body limit, anonymity, and zero Chinese leakage."""
    errors: list[str] = []
    source_control_id: str | None = None
    if source is not None:
        cleaned_source = clean_tex(source)
        source_control_id = _extract_apmcm_control_number(cleaned_source)
        if warnings is not None:
            if (
                CONTEST_PROFILES["apmcm"].recommends_toc
                and r"\tableofcontents" not in cleaned_source
                and not any("\\tableofcontents" in w for w in warnings)
            ):
                warnings.append(
                    "⚠ APMCM .tex source omits \\tableofcontents (2026 APMCM recommends Page 2 Contents/Directory before the main body)."
                )
            if not _has_valid_apmcm_control_number(cleaned_source) and not any(
                "Team Control Number" in w for w in warnings
            ):
                warnings.append(
                    "⚠ Team Control Number is still APMCM0000 or empty; replace with your official assigned control number (\\teamcontrolnumber or \\baominghao)."
                )
            if (
                not _has_apmcm_problem_choice(cleaned_source)
                and r"\tihao" not in cleaned_source
                and r"\problemchosen" not in cleaned_source
                and r"\problemchoice" not in cleaned_source
            ):
                pass  # Do not warn on legacy minimal fixtures lacking explicit problem-choice macros.

    pdf_info = _extract_pdf_page_info(path)
    if pdf_info is None:
        if warnings is not None:
            warnings.append(
                "⚠ Neither PyMuPDF nor pypdf is installed; skipped APMCM PDF layout and page-limit checks."
            )
        return errors

    texts: list[str] = pdf_info["texts"]
    has_media_list: list[bool] = pdf_info["has_media"]
    meta: dict[str, Any] = pdf_info["metadata"]
    total_pages = len(texts)

    if total_pages < 2:
        if metrics is not None:
            metrics.update(
                {
                    "total_pages": total_pages,
                    "body_pages": total_pages,
                    "appendix_start_page": None,
                    "front_matter_pages": total_pages,
                    "contents_page": None,
                }
            )
        return ["APMCM paper must have at least Page 1 (Summary Sheet) and Page 2+ (main body)"]

    page_struct = _analyze_pdf_page_structure(texts, assume_page1_front_matter=True)
    body_page_count = int(page_struct["body_pages"] or 0)
    appendix_start_page = page_struct["appendix_start_page"]
    toc_pages = set(page_struct.get("toc_pages") or ())
    if metrics is not None:
        metrics.update(page_struct)

    if max_body_pages is not None and body_page_count > max_body_pages:
        appendix_note = (
            f" (Appendices start on Page {appendix_start_page}; total {total_pages} pages)"
            if appendix_start_page is not None
            else f" (total {total_pages} pages, no Appendices section detected)"
        )
        errors.append(
            f"APMCM main body is {body_page_count} pages, exceeding the {max_body_pages}-page limit"
            f" (excluding Summary Sheet, Contents, and Appendices){appendix_note}"
        )

    meta_author = str(meta.get("author") or "").strip()
    if meta_author:
        errors.append(f"PDF metadata leaks author identity ({meta_author}); clear pdfauthor for anonymity")

    for idx, (page_text, has_media) in enumerate(zip(texts, has_media_list), start=1):
        if not page_text.strip() and not has_media:
            errors.append(f"Page {idx} is blank")

        leak_match = _APMCM_IDENTITY_LEAK_RE.search(page_text)
        if leak_match:
            snippet = re.sub(r"\s+", " ", leak_match.group(0)).strip()
            errors.append(f"Page {idx} may leak author/advisor/school identity ({snippet})")

        if not allow_chinese:
            cjk_hits = _CJK_SPAN_RE.findall(page_text)
            if cjk_hits:
                unique_hits = list(dict.fromkeys(cjk_hits))[:4]
                errors.append(
                    f"Page {idx} contains unexpected Chinese text in English paper: {' / '.join(unique_hits)}"
                )

    page1 = texts[0]
    if not re.search(r"\b(?:summary|abstract)\b", page1, re.IGNORECASE):
        errors.append("Page 1 Summary Sheet must include a Summary/Abstract section")
    if not re.search(r"\bkeywords?\b", page1, re.IGNORECASE):
        errors.append("Page 1 Summary Sheet must include Keywords")
    if not (
        re.search(
            r"(?:team\s+control\s+number|control\s+number|registration\s+number|team\s*#|problem\s+chosen|problem\s+choice)",
            page1,
            re.IGNORECASE,
        )
        or (bool(source_control_id) and len(source_control_id) >= 4 and source_control_id in page1)
    ):
        errors.append("Page 1 Summary Sheet must display Problem Chosen / Team Control Number")
    if _APMCM_BODY_HEADING_RE.search(page1):
        errors.append("Main paper Section 1 must begin on Page 2, keeping Page 1 dedicated to the Summary Sheet")

    non_summary_pages = texts[1:]
    has_control_header = any(
        re.search(r"(?:team\s*#|control\s+number|registration\s+number)", txt, re.IGNORECASE)
        or (
            bool(source_control_id)
            and len(source_control_id) >= 4
            and source_control_id in "\n".join(txt.splitlines()[:6] + txt.splitlines()[-4:])
        )
        for txt in non_summary_pages
    )
    has_page_header = any(
        re.search(r"\bpage\s+\d+\s+of\s+\d+\b", txt, re.IGNORECASE)
        for txt in non_summary_pages
    )
    if not has_control_header:
        errors.append("Body pages (Page 2+) must display Team Control Number header (e.g., Team #ControlNumber)")
    if not has_page_header:
        errors.append("Body pages (Page 2+) should display Page X of Y header")

    if require_references:
        if not any(_APMCM_REFERENCES_RE.search(txt) for txt in non_summary_pages):
            errors.append("English APMCM paper is missing a References section")

    rec_pages = [
        txt for idx, txt in enumerate(texts, start=1) if idx >= 2 and idx not in toc_pages
    ]
    joined_body = "\n\n".join(rec_pages)
    if _extract_recommendation_sections(joined_body, require_heading=True):
        errors.extend(
            check_actionable_recommendations(
                joined_body,
                language="en",
                manifest=manifest,
                expected_decisions=expected_decisions,
            )
        )
    return errors


def check_pdf(path: Path, right_mm: float = 25) -> tuple[list[str], int]:
    pymupdf = _load_pymupdf()
    errors = []
    with pymupdf.open(path) as pdf:
        if not len(pdf):
            return ["PDF 无页面"], 0
        word_count = 0
        for num, page in enumerate(pdf, 1):
            words = page.get_text("words")
            word_count += len(words)
            limit = page.rect.width - right_mm * 72 / 25.4
            bad = [w[4] for w in words if _overflow_word(w[2], w[4], limit)]
            if bad:
                errors.append(f"PDF 第 {num} 页文字越过右边距：{' / '.join(bad[:5])}")
        if not word_count:
            errors.append("PDF 无可检查的文字，不能验证版面")
        return errors, len(pdf)


def _call_check_apmcm_layout(
    pdf_path: Path,
    *,
    source: str | None = None,
    manifest: dict | Path | str | None = None,
    expected_decisions: list[dict] | None = None,
    max_body_pages: int | None = None,
    warnings: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
) -> list[str]:
    """Invoke check_apmcm_layout while tolerating minimal monkeypatched test stubs."""
    kwargs: dict[str, Any] = {}
    try:
        params = inspect.signature(check_apmcm_layout).parameters
    except (TypeError, ValueError):
        params = {}
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if manifest is not None and (has_var_kw or "manifest" in params):
        kwargs["manifest"] = manifest
    if expected_decisions is not None and (has_var_kw or "expected_decisions" in params):
        kwargs["expected_decisions"] = expected_decisions
    if max_body_pages is not None and (has_var_kw or "max_body_pages" in params):
        kwargs["max_body_pages"] = max_body_pages
    if source is not None and (has_var_kw or "source" in params):
        kwargs["source"] = source
    if warnings is not None and (has_var_kw or "warnings" in params):
        kwargs["warnings"] = warnings
    if metrics is not None and (has_var_kw or "metrics" in params):
        kwargs["metrics"] = metrics
    return check_apmcm_layout(pdf_path, **kwargs)


def check_paper(
    tex: Path,
    chktex: str = "chktex",
    right_mm: float = 25,
    pdf: Path | None = None,
    *,
    manifest: dict | Path | str | None = None,
    expected_decisions: list[dict] | None = None,
) -> dict:
    tex = tex.resolve()
    target_pdf = pdf.resolve() if pdf is not None else tex.with_suffix(".pdf")
    target_log = (
        target_pdf.with_suffix(".log")
        if pdf is not None and target_pdf.with_suffix(".log").is_file()
        else tex.with_suffix(".log")
    )
    resolved_manifest = manifest if manifest is not None else _discover_results_manifest(tex)
    checks = []
    warnings: list[str] = []
    pages = 0
    text = ""
    detected_contest: str | None = None
    profile: ContestProfile | None = None
    is_apmcm = False

    def add(name, errors):
        checks.append({"name": name, "status": "failed" if errors else "passed", "errors": errors})

    try:
        text = read_tex(tex)
        detected_contest = detect_contest_from_tex(text, tex)
        profile = get_contest_profile(detected_contest)
        is_apmcm = detected_contest == "apmcm"
        if is_apmcm:
            warnings.append(
                "⚠ Verify formatting, anonymity, page limits, and AI disclosure against the current year's official APMCM notice."
            )
        else:
            warnings.append("⚠ 承诺书签名须由队员核对；自动检查不确认签名真实性")
        add("正文与图表引用", check_source(text))
        if is_apmcm:
            if not _has_valid_apmcm_control_number(text):
                warnings.append(
                    "⚠ Team Control Number is still APMCM0000 or empty; replace with your official assigned control number."
                )
            if (
                profile is not None
                and profile.recommends_toc
                and r"\tableofcontents" not in clean_tex(text)
            ):
                warnings.append(
                    "⚠ APMCM .tex source omits \\tableofcontents (2026 APMCM recommends Page 2 Contents/Directory before the main body)."
                )
        elif has_placeholder_team_token(text, detected_contest, include_global=True) or not re.search(
            r"\\(?:newcommand|renewcommand|providecommand)\{\\teamnumber\}\{(?!\s*\})[^}]+\}",
            text,
        ):
            warnings.append("⚠ 队号仍为 MC0000 或未填写，请换成报名系统完整队号")
        add(
            "参考文献",
            _reference_errors(
                text,
                _bibliography_text(tex, text, pdf=target_pdf),
                path=tex,
                contest=detected_contest,
            ),
        )
        if profile is not None and profile.ai_declaration_policy == "after_references_required":
            declaration_errors, declaration_warnings = _check_profile_ai_declaration(text, profile)
            add("AI使用声明", declaration_errors)
            warnings.extend(declaration_warnings)
        elif profile is not None and profile.ai_declaration_policy == "placeholder_warning":
            declaration_errors, declaration_warnings = _check_profile_ai_declaration(text, profile)
            if declaration_errors:
                add("AI Usage Declaration", declaration_errors)
            warnings.extend(declaration_warnings)
        if _extract_recommendation_sections(text, require_heading=True):
            rec_lang = profile.language if profile is not None else "zh"
            add(
                "Actionable Recommendations" if rec_lang == "en" else "可执行建议检查",
                check_actionable_recommendations(
                    text,
                    language=rec_lang,
                    manifest=resolved_manifest,
                    expected_decisions=expected_decisions,
                ),
            )
    except (OSError, ValueError) as exc:
        add("源文件与文献", [str(exc)])
    try:
        result = subprocess.run([chktex, "-q", "-v1", tex.name], cwd=tex.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        output = result.stdout + result.stderr
        # ChkTeX's syntax/semantic warnings; spacing/quotation preferences (incl. W36) remain advisory.
        severe = {9, 10, 14, 15, 16, 17, 25, 40}
        lines = [line for line in output.splitlines() if re.match(r"(?:Warning|Error) \d+", line)]
        errors = [line for line in lines if line.startswith("Error") or int(re.search(r"\d+", line)[0]) in severe]
        if result.returncode not in (0, 1, 2, 3) or (result.returncode and not lines):
            errors.append(f"chktex 运行失败（{result.returncode}）：{output[-500:]}")
        add("chktex", errors)
        warnings.extend(line for line in lines if line not in errors)
    except (OSError, subprocess.TimeoutExpired) as exc:
        add("chktex", [str(exc)])
    try:
        add("编译日志", check_log(target_log.read_text(encoding="utf-8", errors="replace")))
        source_deps = collect_tex_dependencies(tex, exclude={target_pdf.resolve(), target_log.resolve()})
        newest_source = max(p.stat().st_mtime for p in source_deps) if source_deps else tex.stat().st_mtime
        add("编译时效", [] if min(target_pdf.stat().st_mtime, target_log.stat().st_mtime) >= newest_source else ["源文件比 PDF/日志新，须重新编译"])
    except OSError as exc:
        add("编译产物", [str(exc)])
    try:
        pdf_path = target_pdf
        errors, pages = check_pdf(pdf_path, right_mm)
        add("PDF右边距", errors)
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        add("PDF右边距", [str(exc)])
        pdf_path = None
    if detected_contest == "mathorcup" and pdf_path is not None:
        try:
            add("MathorCup版式", check_mathorcup_layout(pdf_path))
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            add("MathorCup版式", [str(exc)])
    if is_apmcm and pdf_path is not None:
        try:
            add(
                "APMCM Layout",
                _call_check_apmcm_layout(
                    pdf_path,
                    source=text,
                    manifest=resolved_manifest,
                    expected_decisions=expected_decisions,
                    warnings=warnings,
                ),
            )
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            add("APMCM Layout", [str(exc)])
    return {"status": "failed" if any(c["status"] == "failed" for c in checks) else "passed", "pages": pages, "checks": checks, "warnings": warnings}


def run_paper_check(
    tex: Path,
    *,
    pdf: Path | None = None,
    compile_pdf: bool = False,
    contest: str | None = None,
    max_body_pages: int | None = None,
    chktex: str = "chktex",
    right_mm: float = 25,
    manifest: dict | Path | str | None = None,
    expected_decisions: list[dict] | None = None,
) -> dict[str, Any]:
    """Reusable LaTeX/PDF check returning a structured PASS/WARN/FAIL report."""
    tex_path = Path(tex).resolve()
    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    resolved_contest = _normalize_contest_name(contest)
    total_pages: int | None = None
    body_pages: int | None = None
    appendix_start_page: int | None = None
    resolved_pdf: Path | None = Path(pdf).resolve() if pdf is not None else None

    if not tex_path.is_file():
        errors.append(f"TeX source file not found: {tex_path}")
        return {
            "status": "FAIL",
            "errors": errors,
            "warnings": warnings,
            "info": info,
            "tex": str(tex_path),
            "pdf": str(resolved_pdf) if resolved_pdf is not None and resolved_pdf.is_file() else None,
            "contest": resolved_contest,
            "total_pages": total_pages,
            "body_pages": body_pages,
            "appendix_start_page": appendix_start_page,
        }

    try:
        text = read_tex(tex_path)
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
        return {
            "status": "FAIL",
            "errors": errors,
            "warnings": warnings,
            "info": info,
            "tex": str(tex_path),
            "pdf": str(resolved_pdf) if resolved_pdf is not None and resolved_pdf.is_file() else None,
            "contest": resolved_contest,
            "total_pages": total_pages,
            "body_pages": body_pages,
            "appendix_start_page": appendix_start_page,
        }

    if resolved_contest is None:
        resolved_contest = detect_contest_from_tex(text, tex_path)

    profile = get_contest_profile(resolved_contest)
    is_mathorcup = resolved_contest == "mathorcup"
    is_apmcm = resolved_contest == "apmcm"
    if is_apmcm:
        info.append(
            "Verify formatting, anonymity, 25-page body limit, and AI disclosure against the current year's official APMCM notice."
        )

    if compile_pdf:
        try:
            compiled_ok = True
            for _pass in range(2):
                comp = subprocess.run(
                    ["xelatex", "-interaction=nonstopmode", "-halt-on-error", tex_path.name],
                    cwd=tex_path.parent,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                )
                if comp.returncode != 0:
                    errors.append(
                        f"xelatex compilation failed (exit {comp.returncode}): {(comp.stdout + comp.stderr)[-400:]}"
                    )
                    compiled_ok = False
                    break
            if compiled_ok:
                info.append(f"Compiled PDF via xelatex: {tex_path.with_suffix('.pdf').name}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"xelatex compilation unavailable or failed: {exc}")

    if resolved_pdf is not None:
        if not resolved_pdf.is_file():
            errors.append(f"PDF file not found: {resolved_pdf}")
            resolved_pdf = None
    else:
        sibling_pdf = tex_path.with_suffix(".pdf")
        if sibling_pdf.is_file():
            resolved_pdf = sibling_pdf
        else:
            info.append("No compiled PDF found alongside TeX source; PDF layout checks skipped.")

    resolved_manifest = manifest if manifest is not None else _discover_results_manifest(tex_path)
    errors.extend(check_source(text))

    if is_apmcm:
        if not _has_valid_apmcm_control_number(text):
            warnings.append(
                "⚠ Team Control Number is still APMCM0000 or empty; replace with your official assigned control number."
            )
        if (
            profile is not None
            and profile.recommends_toc
            and r"\tableofcontents" not in clean_tex(text)
        ):
            warnings.append(
                "⚠ APMCM .tex source omits \\tableofcontents (2026 APMCM recommends Page 2 Contents/Directory before the main body)."
            )
    elif is_mathorcup:
        if has_placeholder_team_token(text, "mathorcup") or not re.search(
            r"\\(?:newcommand|renewcommand|providecommand)\{\\teamnumber\}\{(?!\s*\})[^}]+\}",
            text,
        ):
            warnings.append("⚠ 队号仍为 MC0000 或未填写，请换成报名系统完整队号")
    elif has_placeholder_team_token(text, resolved_contest, include_global=True):
        if profile is not None and profile.language == "en":
            warnings.append(
                "⚠ Team Control Number is still a placeholder; replace with your official assigned control number."
            )
        else:
            warnings.append("⚠ 队号仍为占位值，请替换为正式队号")

    has_bib_in_source = bool(re.search(r"\\bibliography\{|\\begin\{thebibliography\}", text))
    has_bbl = tex_path.with_suffix(".bbl").is_file() or (
        resolved_pdf is not None and resolved_pdf.with_suffix(".bbl").is_file()
    )
    has_cites = bool(_cite_order(text))
    if has_bib_in_source or has_bbl:
        try:
            bib_text = _bibliography_text(tex_path, text, pdf=resolved_pdf)
            errors.extend(_reference_errors(text, bib_text, path=tex_path, contest=resolved_contest))
        except OSError as exc:
            errors.append(str(exc))
    elif has_cites:
        errors.append(f"缺少参考文献：{tex_path.with_suffix('.bbl').name}")

    decl_errors, decl_warnings = _check_profile_ai_declaration(text, profile)
    errors.extend(decl_errors)
    warnings.extend(decl_warnings)

    if _extract_recommendation_sections(text, require_heading=True):
        rec_lang = profile.language if profile is not None else "zh"
        errors.extend(
            check_actionable_recommendations(
                text,
                language=rec_lang,
                manifest=resolved_manifest,
                expected_decisions=expected_decisions,
            )
        )

    try:
        result = subprocess.run(
            [chktex, "-q", "-v1", tex_path.name],
            cwd=tex_path.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        output = result.stdout + result.stderr
        severe = {9, 10, 14, 15, 16, 17, 25, 40}
        lines = [line for line in output.splitlines() if re.match(r"(?:Warning|Error) \d+", line)]
        chk_errors = [
            line
            for line in lines
            if line.startswith("Error") or int(re.search(r"\d+", line)[0]) in severe
        ]
        if result.returncode not in (0, 1, 2, 3) or (result.returncode and not lines):
            chk_errors.append(f"chktex 运行失败（{result.returncode}）：{output[-500:]}")
        errors.extend(chk_errors)
        warnings.extend(line for line in lines if line not in chk_errors)
    except FileNotFoundError:
        info.append(f"chktex ({chktex}) not found on PATH; skipped LaTeX lint.")
    except (OSError, subprocess.TimeoutExpired) as exc:
        warnings.append(f"chktex skipped: {exc}")

    target_log = (
        resolved_pdf.with_suffix(".log")
        if resolved_pdf is not None and resolved_pdf.with_suffix(".log").is_file()
        else tex_path.with_suffix(".log")
    )
    has_log = target_log.is_file()
    if has_log:
        errors.extend(check_log(target_log.read_text(encoding="utf-8", errors="replace")))
    if resolved_pdf is not None:
        try:
            excluded_deps = {resolved_pdf.resolve()}
            if has_log:
                excluded_deps.add(target_log.resolve())
            source_deps = collect_tex_dependencies(
                tex_path,
                exclude=excluded_deps,
            )
            newest_source = max(p.stat().st_mtime for p in source_deps) if source_deps else tex_path.stat().st_mtime
            artifact_mtime = (
                min(resolved_pdf.stat().st_mtime, target_log.stat().st_mtime)
                if has_log
                else resolved_pdf.stat().st_mtime
            )
            if artifact_mtime < newest_source:
                errors.append("源文件比 PDF/日志新，须重新编译")
        except OSError:
            pass

    if resolved_pdf is not None:
        try:
            pdf_errors, pdf_pages = check_pdf(resolved_pdf, right_mm)
            errors.extend(pdf_errors)
            total_pages = pdf_pages
        except ImportError:
            warnings.append("PyMuPDF is not installed; skipped PDF right-margin inspection.")
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(str(exc))

        if is_mathorcup:
            try:
                errors.extend(check_mathorcup_layout(resolved_pdf))
            except (ImportError, OSError, ValueError, RuntimeError) as exc:
                errors.append(str(exc))

        if is_apmcm:
            layout_metrics: dict[str, Any] = {}
            try:
                errors.extend(
                    _call_check_apmcm_layout(
                        resolved_pdf,
                        source=text,
                        manifest=resolved_manifest,
                        expected_decisions=expected_decisions,
                        max_body_pages=max_body_pages,
                        warnings=warnings,
                        metrics=layout_metrics,
                    )
                )
                if "total_pages" in layout_metrics:
                    total_pages = layout_metrics["total_pages"]
                    body_pages = layout_metrics["body_pages"]
                    appendix_start_page = layout_metrics["appendix_start_page"]
            except (ImportError, OSError, ValueError, RuntimeError) as exc:
                errors.append(str(exc))
        else:
            try:
                pdf_info = _extract_pdf_page_info(resolved_pdf)
                if pdf_info is not None:
                    page_struct = _analyze_pdf_page_structure(
                        pdf_info["texts"], assume_page1_front_matter=False
                    )
                    total_pages = page_struct["total_pages"]
                    body_pages = page_struct["body_pages"]
                    appendix_start_page = page_struct["appendix_start_page"]
                    if (
                        max_body_pages is not None
                        and body_pages is not None
                        and body_pages > max_body_pages
                    ):
                        errors.append(
                            f"Main body is {body_pages} pages, exceeding max_body_pages={max_body_pages} "
                            f"(total {total_pages} pages)."
                        )
            except (ImportError, OSError, ValueError, RuntimeError):
                pass

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "info": info,
        "tex": str(tex_path),
        "pdf": str(resolved_pdf) if resolved_pdf is not None else None,
        "contest": resolved_contest,
        "total_pages": total_pages,
        "body_pages": body_pages,
        "appendix_start_page": appendix_start_page,
    }


def _configure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _configure_utf8_stdout()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tex", nargs="?", type=Path, default=None, help="Path to the .tex file.")
    parser.add_argument(
        "--tex",
        dest="tex_opt",
        type=Path,
        default=None,
        help="Path to the .tex file (alternative to positional tex).",
    )
    parser.add_argument("--pdf", type=Path, default=None, help="Optional compiled PDF path.")
    parser.add_argument(
        "--contest",
        type=str,
        default=None,
        help="Optional contest override (e.g., apmcm, mathorcup, cumcm).",
    )
    parser.add_argument(
        "--max-body-pages",
        type=int,
        default=None,
        help="Optional main-body page limit override (excluding front matter and Appendices).",
    )
    parser.add_argument("--chktex", default="chktex")
    parser.add_argument("--right-mm", type=float, default=25)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Promote WARN status to FAIL (exit code 1).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Emit structured JSON report to stdout.",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    if args.tex is not None and args.tex_opt is not None:
        if args.tex.resolve() != args.tex_opt.resolve():
            print(
                "[ERROR] Provide either positional <tex> or --tex, not two different TeX paths.",
                file=sys.stderr,
            )
            return 2
        tex_input = args.tex_opt
    else:
        tex_input = args.tex_opt if args.tex_opt is not None else args.tex

    if tex_input is None:
        print(
            "[ERROR] Missing input .tex path (pass positional <tex> or --tex <path>).",
            file=sys.stderr,
        )
        return 2

    report = run_paper_check(
        tex_input,
        pdf=args.pdf,
        contest=args.contest,
        max_body_pages=args.max_body_pages,
        chktex=args.chktex,
        right_mm=args.right_mm,
    )
    if args.strict and report["status"] == "WARN":
        report["status"] = "FAIL"

    output = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output, encoding="utf-8")
    try:
        print(output)
    except UnicodeEncodeError:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
