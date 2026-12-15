"""Publication-size profiles, semantic palette, bilingual style, and array validators."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Sequence

import numpy as np

from ..runtime.discovery import discover_fonts

MM_PER_INCH, PNG_DPI_PREVIEW, PNG_DPI_PRINT = 25.4, 300, 600
LATIN_SERIF, LATIN_SANS = ("Times New Roman", "DejaVu Serif"), ("Arial", "Helvetica", "DejaVu Sans")
ENGLISH_CONTESTS, LINESTYLES, MARKERS = ("apmcm", "mcm", "icm"), ("-", "--", "-.", ":"), ("o", "s", "D", "^", "v", "x")
SEMANTIC_COLORS: dict[str, str] = {
    "primary": "#28679E", "primary_light": "#D9E8F3", "secondary": "#D8842F", "secondary_light": "#F5E2CC",
    "feasible": "#2F7D5B", "infeasible": "#B84C43", "threshold": "#A33B35", "selected": "#6F4C9B",
    "neutral_dark": "#27313A", "neutral_mid": "#67737D", "neutral_light": "#D8DEE3", "background": "#FFFFFF",
}
SERIES_COLORS: tuple[str, ...] = tuple(SEMANTIC_COLORS[k] for k in ("primary", "secondary", "feasible", "selected", "infeasible", "neutral_mid"))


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
    row[0]: FigureProfile(*row) for row in (
        ("single_column", 89.0, 62.0, 8.0, 6.0, 9.0, 0.9, 3.4),
        ("double_column", 183.0, 105.0, 8.5, 6.0, 9.0, 1.0, 3.8),
        ("full_page", 183.0, 225.0, 9.0, 6.5, 10.0, 1.05, 4.0),
        ("competition_single_column", 89.0, 68.0, 8.0, 6.0, 9.0, 0.9, 3.4),
        ("competition_double_column", 183.0, 110.0, 8.5, 6.0, 9.0, 1.0, 3.8),
        ("competition_full_width", 183.0, 92.0, 8.5, 6.0, 9.0, 1.0, 3.8),
        ("full_page_figure", 183.0, 225.0, 9.0, 6.5, 10.0, 1.05, 4.0),
    )
}
_REGISTERED_FONTS: tuple[str, ...] | None = None


def _classify_lang(value: str | None) -> str | None:
    norm = str(value or "").strip().lower()
    if not norm:
        return None
    if norm in {"zh", "zh-cn", "zh_cn", "chinese", "cn", "cumcm"} or "cumcm" in norm:
        return "zh"
    if norm in {"en", "en-us", "en_us", "en-gb", "en_gb", "english"} or any(t in norm for t in ENGLISH_CONTESTS):
        return "en"
    return None


def contains_cjk(obj: Any) -> bool:
    if isinstance(obj, str):
        return any("\u4e00" <= ch <= "\u9fff" for ch in obj)
    if isinstance(obj, Mapping):
        return any(contains_cjk(v) for v in obj.values())
    return isinstance(obj, (list, tuple)) and any(contains_cjk(v) for v in obj)


def resolve_language(language: str | None = None, *, contest: str | None = None, context: Mapping[str, Any] | None = None) -> str:
    explicit = _classify_lang(language)
    if explicit is not None and (str(language or "").strip().lower() != "zh" or (contest is None and context is None)):
        return explicit
    cands: list[Any] = [contest]
    if context is not None:
        cands.extend(context.get(k) for k in ("language", "lang", "contest", "competition"))
        if isinstance(context.get("project"), Mapping):
            cands.extend(context["project"].get(k) for k in ("language", "contest", "competition"))
    return next((r for c in cands if (r := _classify_lang(str(c or ""))) is not None), explicit or "zh")


def infer_language(data: Mapping[str, Any]) -> str:
    exp = data.get("language")
    return resolve_language(str(exp), context=data) if (exp is not None and str(exp).strip()) else ("zh" if contains_cjk(data) else "en")


def register_local_fonts() -> tuple[str, ...]:
    global _REGISTERED_FONTS
    if _REGISTERED_FONTS is None:
        _REGISTERED_FONTS = tuple(discover_fonts()["chinese_font_candidates"])
    return _REGISTERED_FONTS


def get_profile(value: str | FigureProfile) -> FigureProfile:
    if isinstance(value, FigureProfile):
        return value
    if value in PROFILES:
        return PROFILES[value]
    raise ValueError(f"Unknown figure profile: {value}")


def format_si(value: float, digits: int = 3) -> str:
    return f"{float(value):.{digits}f}"


def safe_fontsize(selected: FigureProfile, delta: float = 0.0) -> float:
    return max(selected.minimum_text_pt + 0.2, selected.font_size_pt + delta)


def rc_params(profile: str | FigureProfile, language: str = "zh") -> dict[str, Any]:
    sel = get_profile(profile)
    cjk = list(dict.fromkeys([*register_local_fonts(), "SimSun", "Microsoft YaHei", "SimHei"]))
    is_en = resolve_language(language) == "en"
    serif = [*LATIN_SERIF, *cjk] if is_en else [*LATIN_SERIF, *cjk, "DejaVu Serif"]
    sans = [*LATIN_SANS, *cjk] if is_en else [*cjk, "Arial", "DejaVu Sans"]
    from cycler import cycler
    return {
        "font.family": serif, "font.serif": serif, "font.sans-serif": sans,
        "mathtext.fontset": "stix", "axes.unicode_minus": False,
        "svg.fonttype": "none", "svg.hashsalt": "cumcm-modeling-lab", "pdf.fonttype": 42, "ps.fonttype": 42,
        "font.size": sel.font_size_pt, "axes.titlesize": sel.font_size_pt + 0.5, "axes.labelsize": sel.font_size_pt,
        "xtick.labelsize": sel.font_size_pt - 0.4, "ytick.labelsize": sel.font_size_pt - 0.4, "legend.fontsize": sel.font_size_pt - 0.4,
        "axes.linewidth": sel.line_width_pt, "lines.linewidth": sel.line_width_pt * 1.35, "lines.markersize": sel.marker_size_pt,
        "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "axes.grid": False, "legend.borderpad": 0.3,
        "figure.facecolor": SEMANTIC_COLORS["background"], "axes.facecolor": SEMANTIC_COLORS["background"],
        "savefig.facecolor": SEMANTIC_COLORS["background"], "savefig.transparent": False,
        "axes.prop_cycle": cycler(color=[*SERIES_COLORS[:4], SEMANTIC_COLORS["neutral_mid"]], linestyle=[*LINESTYLES, "-"], marker=list(MARKERS)[:5]),
        "figure.dpi": 120, "figure.autolayout": False, "savefig.dpi": PNG_DPI_PREVIEW,
    }


@contextmanager
def publication_style(profile: str | FigureProfile, language: str = "zh") -> Iterator[FigureProfile]:
    import matplotlib as mpl
    sel = get_profile(profile)
    with mpl.rc_context(rc=rc_params(sel, language=language)):
        yield sel


def add_panel_label(axis: Any, label: str, profile: str | FigureProfile) -> None:
    sel = get_profile(profile)
    (axis.text2D if hasattr(axis, "text2D") else axis.text)(
        -0.10, 1.04, label, transform=axis.transAxes, fontsize=sel.panel_label_pt,
        fontweight="bold", va="top", ha="left", color=SEMANTIC_COLORS["neutral_dark"],
    )


def clean_axis(axis: Any, grid_axis: str | None = None) -> None:
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    if grid_axis:
        axis.grid(axis=grid_axis, color=SEMANTIC_COLORS["neutral_light"], linewidth=0.55, alpha=0.7, zorder=0)


def req_array(data: Mapping[str, Any], key: str, *, dtype: Any = float) -> np.ndarray:
    if key not in data:
        raise ValueError(f"Template data lacks {key}")
    arr = np.asarray(data[key], dtype=dtype)
    if arr.size == 0:
        raise ValueError(f"Template data {key} is empty")
    return arr


def finite_1d(data: Mapping[str, Any], key: str, *, min_len: int = 1) -> np.ndarray:
    arr = req_array(data, key, dtype=float)
    if arr.ndim != 1 or arr.size < min_len or not np.all(np.isfinite(arr)):
        raise ValueError(f"Template data {key} must be a finite 1D array with >= {min_len} element(s)")
    return arr


def finite_2d(data: Mapping[str, Any], key: str) -> np.ndarray:
    arr = req_array(data, key, dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0 or not np.all(np.isfinite(arr)):
        raise ValueError(f"Template data {key} must be a non-empty finite 2D array")
    return arr


def same_length(*arrays: Sequence[Any]) -> None:
    if len({len(a) for a in arrays}) > 1:
        raise ValueError(f"Template arrays have inconsistent lengths: {sorted({len(a) for a in arrays})}")
