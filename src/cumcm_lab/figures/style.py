"""Publication-size profiles and semantic Matplotlib style."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Mapping

from cumcm_lab.runtime.discovery import discover_fonts


MM_PER_INCH = 25.4
PNG_DPI_PREVIEW = 300
PNG_DPI_PRINT = 600
LATIN_SERIF = ("Times New Roman", "DejaVu Serif")
LATIN_SANS = ("Arial", "Helvetica", "DejaVu Sans")
ENGLISH_CONTESTS = ("apmcm", "mcm", "icm")
LINESTYLES = ("-", "--", "-.", ":")
MARKERS = ("o", "s", "D", "^", "v", "x")


def _classify_lang_token(value: str | None) -> str | None:
    if not value or not str(value).strip():
        return None
    norm = str(value).strip().lower()
    if norm in {"zh", "zh-cn", "zh_cn", "chinese", "cn", "cumcm"}:
        return "zh"
    if norm in {"en", "en-us", "en_us", "en-gb", "en_gb", "english"}:
        return "en"
    if any(tag in norm for tag in ENGLISH_CONTESTS):
        return "en"
    if "cumcm" in norm:
        return "zh"
    return None


def resolve_language(
    language: str | None = None,
    *,
    contest: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> str:
    """Resolve 'en' vs 'zh' from explicit language, contest, or spec/intent context."""

    raw_lang = str(language).strip().lower() if language is not None else ""
    explicit = _classify_lang_token(language)
    if explicit is not None and (raw_lang != "zh" or (contest is None and context is None)):
        return explicit
    if context is not None:
        ctx_lang = _classify_lang_token(
            str(context.get("language") or context.get("lang") or "")
        )
        if ctx_lang is not None:
            return ctx_lang
    contest_token = _classify_lang_token(contest)
    if contest_token is not None:
        return contest_token
    if context is not None:
        for key in ("contest", "competition"):
            found = _classify_lang_token(str(context.get(key) or ""))
            if found is not None:
                return found
        proj = context.get("project")
        if isinstance(proj, Mapping):
            for key in ("language", "contest", "competition"):
                found = _classify_lang_token(str(proj.get(key) or ""))
                if found is not None:
                    return found
    return explicit or "zh"


@dataclass(frozen=True)
class FigureProfile:
    name: str
    width_mm: float
    height_mm: float
    font_size_pt: float
    minimum_text_pt: float
    panel_label_pt: float
    line_width_pt: float
    marker_size_pt: float

    @property
    def figsize(self) -> tuple[float, float]:
        return (self.width_mm / MM_PER_INCH, self.height_mm / MM_PER_INCH)


PROFILES: dict[str, FigureProfile] = {
    "single_column": FigureProfile("single_column", 89.0, 62.0, 8.0, 6.0, 9.0, 0.9, 3.4),
    "double_column": FigureProfile("double_column", 183.0, 105.0, 8.5, 6.0, 9.0, 1.0, 3.8),
    "full_page": FigureProfile("full_page", 183.0, 225.0, 9.0, 6.5, 10.0, 1.05, 4.0),
    "competition_single_column": FigureProfile("competition_single_column", 89.0, 68.0, 8.0, 6.0, 9.0, 0.9, 3.4),
    "competition_double_column": FigureProfile("competition_double_column", 183.0, 110.0, 8.5, 6.0, 9.0, 1.0, 3.8),
    "competition_full_width": FigureProfile("competition_full_width", 183.0, 92.0, 8.5, 6.0, 9.0, 1.0, 3.8),
    "full_page_figure": FigureProfile("full_page_figure", 183.0, 225.0, 9.0, 6.5, 10.0, 1.05, 4.0),
}


SEMANTIC_COLORS = {
    "primary": "#28679E",
    "primary_light": "#D9E8F3",
    "secondary": "#D8842F",
    "secondary_light": "#F5E2CC",
    "feasible": "#2F7D5B",
    "infeasible": "#B84C43",
    "threshold": "#A33B35",
    "selected": "#6F4C9B",
    "neutral_dark": "#27313A",
    "neutral_mid": "#67737D",
    "neutral_light": "#D8DEE3",
    "background": "#FFFFFF",
}


_REGISTERED_FONT_NAMES: tuple[str, ...] | None = None


def register_local_fonts() -> tuple[str, ...]:
    """Discover installed CJK fonts without fixed paths or copying font files."""

    global _REGISTERED_FONT_NAMES
    if _REGISTERED_FONT_NAMES is not None:
        return _REGISTERED_FONT_NAMES
    _REGISTERED_FONT_NAMES = tuple(discover_fonts()["chinese_font_candidates"])
    return _REGISTERED_FONT_NAMES


def get_profile(value: str | FigureProfile) -> FigureProfile:
    if isinstance(value, FigureProfile):
        return value
    try:
        return PROFILES[value]
    except KeyError as exc:
        raise ValueError(f"Unknown figure profile: {value}") from exc


def format_si(value: float, digits: int = 3) -> str:
    """Display rounding only. Never a second calculation of the source value."""

    return f"{float(value):.{digits}f}"


def rc_params(profile: str | FigureProfile, language: str = "zh") -> dict[str, Any]:
    selected = get_profile(profile)
    local_fonts = list(register_local_fonts())
    latin = [name for name in LATIN_SERIF]
    cjk = [*local_fonts, "SimSun", "Microsoft YaHei", "SimHei"]
    if resolve_language(language) == "en":
        cjk_fallbacks = list(dict.fromkeys(cjk))
        family_stack = [*LATIN_SERIF, *cjk_fallbacks]
        serif_stack = [*LATIN_SERIF, *cjk_fallbacks]
        sans_stack = [*LATIN_SANS, *cjk_fallbacks]
    else:
        family_stack = [*latin, *cjk, "DejaVu Serif"]
        serif_stack = [*latin, *cjk, "DejaVu Serif"]
        sans_stack = [*cjk, "Arial", "DejaVu Sans"]
    return {
        # List form enables per-glyph fallback: Latin from Times/Arial, CJK from fallbacks.
        "font.family": family_stack,
        "font.serif": serif_stack,
        "font.sans-serif": sans_stack,
        "mathtext.fontset": "stix",
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "svg.hashsalt": "cumcm-modeling-lab",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": selected.font_size_pt,
        "axes.titlesize": selected.font_size_pt + 0.5,
        "axes.labelsize": selected.font_size_pt,
        "xtick.labelsize": selected.font_size_pt - 0.4,
        "ytick.labelsize": selected.font_size_pt - 0.4,
        "legend.fontsize": selected.font_size_pt - 0.4,
        "axes.linewidth": selected.line_width_pt,
        "lines.linewidth": selected.line_width_pt * 1.35,
        "lines.markersize": selected.marker_size_pt,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "figure.facecolor": SEMANTIC_COLORS["background"],
        "axes.facecolor": SEMANTIC_COLORS["background"],
        "savefig.facecolor": SEMANTIC_COLORS["background"],
        "savefig.transparent": False,
        "axes.prop_cycle": __import__("cycler").cycler(
            color=[
                SEMANTIC_COLORS["primary"],
                SEMANTIC_COLORS["secondary"],
                SEMANTIC_COLORS["feasible"],
                SEMANTIC_COLORS["selected"],
                SEMANTIC_COLORS["neutral_mid"],
            ],
            linestyle=list(LINESTYLES) + ["-"],
            marker=list(MARKERS)[:5],
        ),
        "axes.grid": False,
        "legend.borderpad": 0.3,
        "figure.dpi": 120,
        "figure.autolayout": False,
        "savefig.dpi": PNG_DPI_PREVIEW,
    }


@contextmanager
def publication_style(
    profile: str | FigureProfile,
    language: str = "zh",
) -> Iterator[FigureProfile]:
    import matplotlib as mpl

    selected = get_profile(profile)
    with mpl.rc_context(rc=rc_params(selected, language=language)):
        yield selected


def add_panel_label(axis: Any, label: str, profile: str | FigureProfile) -> None:
    selected = get_profile(profile)
    if hasattr(axis, "text2D"):
        axis.text2D(
            -0.10,
            1.04,
            label,
            transform=axis.transAxes,
            fontsize=selected.panel_label_pt,
            fontweight="bold",
            va="top",
            ha="left",
            color=SEMANTIC_COLORS["neutral_dark"],
        )
    else:
        axis.text(
            -0.10,
            1.04,
            label,
            transform=axis.transAxes,
            fontsize=selected.panel_label_pt,
            fontweight="bold",
            va="top",
            ha="left",
            color=SEMANTIC_COLORS["neutral_dark"],
        )


def clean_axis(axis: Any, grid_axis: str | None = None) -> None:
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    if grid_axis:
        axis.grid(
            axis=grid_axis,
            color=SEMANTIC_COLORS["neutral_light"],
            linewidth=0.55,
            alpha=0.7,
            zorder=0,
        )
