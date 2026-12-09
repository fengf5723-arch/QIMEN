"""PDF page-by-page rendering and labeled contact-sheet visual audit."""

from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from .core.io import file_hash as _core_file_hash
from .core.optional_deps import (
    load_pillow as _core_load_pillow,
    load_pymupdf as _core_load_pymupdf,
)

SCHEMA_VERSION = 1
PT_PER_INCH = 72.0
MM_PER_INCH = 25.4
INK_GRAY_THRESHOLD = 245
BLANK_INK_RATIO_THRESHOLD = 0.0015
BLANK_TEXT_LENGTH_THRESHOLD = 10
EDGE_BAND_MM = 4.0
EXTREME_EDGE_BAND_MM = 2.0
EXTREME_EDGE_OVERALL_THRESHOLD = 0.001
EXTREME_EDGE_SIDE_THRESHOLD = 0.002
EXTREME_EDGE_MIN_PIXELS = 15
DEFAULT_MIN_MARGIN_MM = 12.0
MARGIN_INTRUSION_TOLERANCE_MM = 0.25
HEADER_FOOTER_EXCLUDE_MM = 16.0
HEADER_FOOTER_MAX_HEIGHT_MM = 12.0
HEADER_FOOTER_MAX_PAGE_FRACTION = 0.08
MIN_RASTER_DIM_PX = 32
LOW_IMAGE_DPI_THRESHOLD = 150.0
_MAX_WINDOWS_PROCESS_WORKERS = 61

_BROKEN_GLYPH_CHARS = ("\ufffd", "\x00", "\ufffe", "\uffff")
_NOTDEF_RE = re.compile(r"(?<![A-Za-z0-9_])\.notdef(?![A-Za-z0-9_])")
_GRID_RE = re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")

_BROKEN_CITATION_RE = re.compile(
    r"\[\s*(?:\?{1,2}(?:\s*,\s*(?:\?{1,2}|\d+))*|\d+(?:\s*,\s*\d+)*\s*,\s*\?{1,2})\s*\]"
)
_BROKEN_REF_RE = re.compile(
    r"(?:(?:Figure|Fig\.?|Table|Tab\.?|Section|Sec\.?|Equation|Eq\.?|Appendix|Algorithm|Alg\.?|图|表|式|第)\s*\(?\s*)?"
    r"(?<!\?)\?\?(?!\?)"
    r"(?:\s*\))?",
    re.IGNORECASE,
)
_RAW_LATEX_CMD_RE = re.compile(
    r"\\(?:ref|eqref|autoref|cref|Cref|pageref|cite|citet|citep|citeauthor|citeyear|label|begin|end)\s*\{[^}\n]{0,80}\}?"
    r"|\\includegraphics(?:\s*\[[^\]]{0,120}\])?\s*(?:\{[^}\n]{0,120}\}?|\b)"
)
_RAW_LABEL_TAG_RE = re.compile(
    r"\((?:eq|fig|tab|tbl|sec|alg):[A-Za-z0-9_.-]+\)",
    re.IGNORECASE,
)
_RAW_MD_BOLD_RE = re.compile(
    r"(?<![A-Za-z0-9_*)\]])\*\*(?![\s*])((?:(?!\*\*|\n\s*\n).){1,240}?(?<![\s*]))\*\*(?![A-Za-z0-9_*])",
    re.DOTALL,
)
_HAS_LETTER_OR_CJK_RE = re.compile(r"[A-Za-z\u4e00-\u9fff]")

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

_PDF_STANDARD_14_FONTS: frozenset[str] = frozenset(
    {
        "Courier",
        "Courier-Bold",
        "Courier-Oblique",
        "Courier-BoldOblique",
        "Helvetica",
        "Helvetica-Bold",
        "Helvetica-Oblique",
        "Helvetica-BoldOblique",
        "Times-Roman",
        "Times-Bold",
        "Times-Italic",
        "Times-BoldItalic",
        "Symbol",
        "ZapfDingbats",
    }
)

_SHEET_BG = (229, 231, 235)
_PAGE_INNER_BORDER = (148, 163, 184)
_STATUS_STYLE: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "OK": ((51, 65, 85), (100, 116, 139)),
    "WARN": ((180, 83, 9), (217, 119, 6)),
    "FAIL": ((185, 28, 28), (220, 38, 38)),
}

_VISION_REVIEW_CHECKLIST: tuple[str, ...] = (
    "Inspect contact sheets via a read-only vision reviewer so raw page images do not flood main chat context.",
    "Verify every page shows balanced margins without text, equations, or figures clipping into page edges.",
    "Check for unexpected blank pages, awkward large whitespace gaps, orphaned headings, or detached captions.",
    "Confirm equations, multi-page tables, and figure legends remain legible at final print size without truncation.",
    "Verify no garbled glyphs, unembedded fonts, unrendered markup/refs, or visibly pixelated low-DPI raster figures appear.",
    "Check header/footer numbering continuity and contest anonymity rules where applicable.",
)


def _load_pymupdf() -> Any:
    """Import PyMuPDF (falling back to fitz) while shielding stdlib statistics."""
    return _core_load_pymupdf(
        required=True,
        install_hint=(
            "PyMuPDF is required for PDF visual audit. "
            "Install optional extra 'figure-workflow' (PyMuPDF>=1.24)."
        ),
    )


def _load_pillow() -> tuple[Any, Any, Any]:
    """Import Pillow imaging helpers with a clear error when absent."""
    loaded = _core_load_pillow(required=True)
    assert loaded is not None
    return loaded


def _sha256_file(path: Path) -> str:
    return _core_file_hash(path)


def _dark_pixel_count(gray_image: Any, threshold: int = INK_GRAY_THRESHOLD) -> int:
    return int(sum(gray_image.histogram()[:threshold]))


def _measure_border_ink(
    gray_image: Any, *, width_mm: float, height_mm: float, band_mm: float
) -> tuple[float, int, dict[str, tuple[float, int]]]:
    """Measure non-white pixel density inside the outer frame without corner double-counting."""
    width_px, height_px = gray_image.size
    if width_px <= 0 or height_px <= 0 or width_mm <= 0 or height_mm <= 0:
        return 0.0, 0, {}

    bx = min(max(1, int(round(band_mm * width_px / width_mm))), max(1, width_px // 2))
    by = min(max(1, int(round(band_mm * height_px / height_mm))), max(1, height_px // 2))

    # Top and bottom full-width strips are reused for both side metrics and disjoint totals.
    top_area = width_px * by
    top_dark = _dark_pixel_count(gray_image.crop((0, 0, width_px, by))) if top_area > 0 else 0

    bottom_side_y0 = max(0, height_px - by)
    bottom_area = width_px * max(0, height_px - bottom_side_y0)
    bottom_dark = (
        _dark_pixel_count(gray_image.crop((0, bottom_side_y0, width_px, height_px)))
        if bottom_area > 0
        else 0
    )

    bottom_disjoint_y0 = max(by, height_px - by)
    left_side_area = bx * height_px
    right_side_x0 = max(0, width_px - bx)
    right_side_area = max(0, width_px - right_side_x0) * height_px

    if by < bottom_disjoint_y0:
        # Compute disjoint middle strips + 4 small corner tiles instead of double-scanning left/right.
        left_mid_dark = _dark_pixel_count(gray_image.crop((0, by, bx, bottom_disjoint_y0)))
        tl_dark = _dark_pixel_count(gray_image.crop((0, 0, bx, by)))
        bl_dark = _dark_pixel_count(gray_image.crop((0, bottom_disjoint_y0, bx, height_px)))
        left_dark = tl_dark + left_mid_dark + bl_dark

        right_disjoint_x0 = max(bx, width_px - bx)
        right_mid_dark = (
            _dark_pixel_count(gray_image.crop((right_disjoint_x0, by, width_px, bottom_disjoint_y0)))
            if right_disjoint_x0 < width_px
            else 0
        )
        if right_side_x0 == right_disjoint_x0:
            tr_dark = _dark_pixel_count(gray_image.crop((right_side_x0, 0, width_px, by)))
            br_dark = _dark_pixel_count(
                gray_image.crop((right_side_x0, bottom_disjoint_y0, width_px, height_px))
            )
            right_dark = tr_dark + right_mid_dark + br_dark
        else:
            right_dark = (
                _dark_pixel_count(gray_image.crop((right_side_x0, 0, width_px, height_px)))
                if right_side_area > 0
                else 0
            )
        total_area = (
            top_area
            + width_px * (height_px - bottom_disjoint_y0)
            + bx * (bottom_disjoint_y0 - by)
            + max(0, width_px - right_disjoint_x0) * (bottom_disjoint_y0 - by)
        )
        total_dark = top_dark + bottom_dark + left_mid_dark + right_mid_dark
    else:
        left_dark = (
            _dark_pixel_count(gray_image.crop((0, 0, bx, height_px))) if left_side_area > 0 else 0
        )
        right_dark = (
            _dark_pixel_count(gray_image.crop((right_side_x0, 0, width_px, height_px)))
            if right_side_area > 0
            else 0
        )
        total_area = top_area
        total_dark = top_dark
        if bottom_disjoint_y0 < height_px:
            extra_area = width_px * (height_px - bottom_disjoint_y0)
            total_area += extra_area
            total_dark += _dark_pixel_count(
                gray_image.crop((0, bottom_disjoint_y0, width_px, height_px))
            )

    side_metrics: dict[str, tuple[float, int]] = {
        "top": ((top_dark / top_area) if top_area > 0 else 0.0, top_dark),
        "bottom": ((bottom_dark / bottom_area) if bottom_area > 0 else 0.0, bottom_dark),
        "left": ((left_dark / left_side_area) if left_side_area > 0 else 0.0, left_dark),
        "right": ((right_dark / right_side_area) if right_side_area > 0 else 0.0, right_dark),
    }
    return ((total_dark / total_area) if total_area > 0 else 0.0), total_dark, side_metrics


def _count_tofu_markers(text: str) -> int:
    return sum(text.count(ch) for ch in _BROKEN_GLYPH_CHARS) + len(_NOTDEF_RE.findall(text))


def _is_broken_glyph_char(ch: Any) -> bool:
    if ch == "":
        return True
    if not isinstance(ch, str):
        return False
    for unit in ch:
        code = ord(unit)
        if unit in _BROKEN_GLYPH_CHARS or 0xFDD0 <= code <= 0xFDEF:
            return True
    return False


def _inspect_broken_glyphs(page: Any, raw_text: str) -> tuple[int, list[dict[str, Any]]]:
    """Combine text-layer tofu markers with character-level PyMuPDF rawdict glyph inspection."""
    text_broken_chars = sum(raw_text.count(ch) for ch in _BROKEN_GLYPH_CHARS)
    text_notdef = len(_NOTDEF_RE.findall(raw_text))

    rawdict_broken_count = 0
    rawdict_notdef_count = 0
    details: list[dict[str, Any]] = []
    rawdict = page.get_text("rawdict")
    if isinstance(rawdict, Mapping):
        for block in rawdict.get("blocks") or []:
            if not isinstance(block, Mapping) or block.get("type") != 0:
                continue
            for line in block.get("lines") or []:
                if not isinstance(line, Mapping):
                    continue
                for span in line.get("spans") or []:
                    if not isinstance(span, Mapping):
                        continue
                    font_name = str(span.get("font") or "")
                    span_chars = span.get("chars") or []
                    span_text_parts: list[str] = []
                    for ch_info in span_chars:
                        if not isinstance(ch_info, Mapping):
                            continue
                        ch = ch_info.get("c")
                        if isinstance(ch, str):
                            span_text_parts.append(ch)
                        if _is_broken_glyph_char(ch):
                            rawdict_broken_count += 1
                            if len(details) < 20:
                                bbox = ch_info.get("bbox")
                                bbox_pt = (
                                    [round(float(v), 2) for v in bbox[:4]]
                                    if isinstance(bbox, (list, tuple)) and len(bbox) >= 4
                                    else []
                                )
                                details.append(
                                    {
                                        "char": ch if isinstance(ch, str) else "",
                                        "codepoint": (
                                            f"U+{ord(ch[0]):04X}"
                                            if isinstance(ch, str) and ch
                                            else "EMPTY"
                                        ),
                                        "font": font_name,
                                        "bbox_pt": bbox_pt,
                                    }
                                )
                    if span_text_parts:
                        rawdict_notdef_count += len(_NOTDEF_RE.findall("".join(span_text_parts)))

    total_tofu = max(text_broken_chars, rawdict_broken_count) + max(text_notdef, rawdict_notdef_count)
    return total_tofu, details


def _normalize_snippet(text: str, max_len: int = 96) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3].rstrip() + "..."


def _inspect_unrendered_markup_or_refs(text: str) -> list[dict[str, str]]:
    """Detect unrendered Markdown/LaTeX markup fragments and broken cross-references in page text."""
    if not text:
        return []

    hits: list[dict[str, str]] = []
    occupied_spans: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied_spans)

    def _record(match: re.Match[str], *, category: str, severity: str) -> None:
        start, end = match.span()
        if _overlaps(start, end):
            return
        occupied_spans.append((start, end))
        hits.append(
            {
                "category": category,
                "severity": severity,
                "snippet": _normalize_snippet(match.group(0)),
            }
        )

    # Severe leaks first (error): raw LaTeX commands, broken [?]/[??] citations, and ?? refs.
    for match in _RAW_LATEX_CMD_RE.finditer(text):
        _record(match, category="raw_latex_command", severity="error")
    for match in _BROKEN_CITATION_RE.finditer(text):
        _record(match, category="broken_citation", severity="error")
    for match in _BROKEN_REF_RE.finditer(text):
        _record(match, category="broken_ref", severity="error")

    # Moderate leaks (warning; escalated to error in --strict mode): raw label tags and Markdown bold.
    for match in _RAW_LABEL_TAG_RE.finditer(text):
        _record(match, category="raw_label_tag", severity="warning")
    for match in _RAW_MD_BOLD_RE.finditer(text):
        inner = match.group(1)
        if inner.count("\n") > 2:
            continue
        if not _HAS_LETTER_OR_CJK_RE.search(inner):
            continue
        _record(match, category="raw_markdown_bold", severity="warning")

    return hits


def _inspect_page_fonts(doc: Any, page: Any) -> list[dict[str, Any]]:
    """Inspect fonts referenced on a PDF page and determine embedding vs Standard-14 status."""
    fonts: list[dict[str, Any]] = []
    seen: set[tuple[str, str, bool, bool]] = set()
    for entry in page.get_fonts(full=True) or []:
        if not isinstance(entry, (list, tuple)) or len(entry) < 4:
            continue
        xref = int(entry[0]) if entry[0] is not None else 0
        ext = str(entry[1] or "").strip()
        ftype = str(entry[2] or "").strip()
        raw_name = str(entry[3] or "").strip().lstrip("/")
        name = raw_name or f"xref:{xref}"
        is_standard_14 = name in _PDF_STANDARD_14_FONTS

        ext_lower = ext.lower()
        if ext_lower not in ("", "n/a", "none"):
            embedded = True
        elif ftype == "Type3":
            embedded = True
        elif xref > 0:
            embedded = False
            try:
                extracted = doc.extract_font(xref)
                if extracted and len(extracted) >= 4:
                    ext_doc = str(extracted[1] or "").strip().lower()
                    embedded = bool(extracted[3]) or ext_doc not in ("", "n/a", "none")
                    if ext_lower in ("", "n/a", "none") and ext_doc not in ("", "n/a", "none"):
                        ext = str(extracted[1]).strip()
            except Exception:
                embedded = False
        else:
            embedded = False

        dedup_key = (name, ftype, embedded, is_standard_14)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        fonts.append(
            {
                "name": name,
                "type": ftype,
                "ext": ext or "n/a",
                "embedded": embedded,
                "standard_14": is_standard_14,
            }
        )
    return fonts


def _is_header_or_footer_box(y0_mm: float, y1_mm: float, *, height_mm: float) -> bool:
    band_mm = min(HEADER_FOOTER_EXCLUDE_MM, height_mm * HEADER_FOOTER_MAX_PAGE_FRACTION)
    box_h_mm = max(0.0, y1_mm - y0_mm)
    y_mid_mm = 0.5 * (y0_mm + y1_mm)
    if box_h_mm <= HEADER_FOOTER_MAX_HEIGHT_MM:
        if y_mid_mm <= band_mm or y_mid_mm >= (height_mm - band_mm):
            return True
    return False


def _to_display_bbox(
    page: Any,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> tuple[float, float, float, float]:
    """Map unrotated PyMuPDF text/image bbox coordinates into rotated display space."""
    if int(getattr(page, "rotation", 0) or 0) % 360 != 0 and hasattr(page, "rotation_matrix"):
        pymupdf = _load_pymupdf()
        rect = pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix
        return (
            min(float(rect.x0), float(rect.x1)),
            min(float(rect.y0), float(rect.y1)),
            max(float(rect.x0), float(rect.x1)),
            max(float(rect.y0), float(rect.y1)),
        )
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _inspect_margin_intrusions(
    page: Any,
    *,
    width_mm: float,
    height_mm: float,
    min_margin_mm: float,
) -> list[dict[str, Any]]:
    """Detect body text blocks or images intruding into left/right min_margin_mm safety bands."""
    if (
        not math.isfinite(min_margin_mm)
        or min_margin_mm <= 0.0
        or width_mm <= 0.0
        or height_mm <= 0.0
    ):
        return []

    page_w_pt = float(page.rect.width)
    page_h_pt = float(page.rect.height)
    if page_w_pt <= 0.0 or page_h_pt <= 0.0:
        return []

    threshold_mm = min_margin_mm - MARGIN_INTRUSION_TOLERANCE_MM
    intrusions: list[dict[str, Any]] = []

    for block in page.get_text("blocks") or []:
        if not isinstance(block, (list, tuple)) or len(block) < 7:
            continue
        x0, y0, x1, y1 = _to_display_bbox(
            page,
            float(block[0]),
            float(block[1]),
            float(block[2]),
            float(block[3]),
        )
        block_type = int(block[6])
        if block_type != 0:
            continue
        preview = re.sub(r"\s+", " ", str(block[4] or "")).strip()
        if not preview:
            continue
        if x1 <= 0.0 or x0 >= page_w_pt or y1 <= 0.0 or y0 >= page_h_pt:
            continue

        left_mm = x0 * MM_PER_INCH / PT_PER_INCH
        right_mm = (page_w_pt - x1) * MM_PER_INCH / PT_PER_INCH
        y0_mm = y0 * MM_PER_INCH / PT_PER_INCH
        y1_mm = y1 * MM_PER_INCH / PT_PER_INCH
        if _is_header_or_footer_box(y0_mm, y1_mm, height_mm=height_mm):
            continue

        sides: list[str] = []
        if left_mm < threshold_mm:
            sides.append("left")
        if right_mm < threshold_mm:
            sides.append("right")
        if sides:
            intrusions.append(
                {
                    "kind": "text",
                    "sides": sides,
                    "left_mm": round(left_mm, 2),
                    "right_mm": round(right_mm, 2),
                    "bbox_pt": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                    "preview": _normalize_snippet(preview, max_len=60),
                }
            )

    seen_img_boxes: set[tuple[float, float, float, float]] = set()
    for info in page.get_image_info(xrefs=True) or []:
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        bx0, by0, bx1, by1 = (float(coord) for coord in bbox)
        x0, y0, x1, y1 = _to_display_bbox(page, bx0, by0, bx1, by1)
        bbox_w = abs(x1 - x0)
        bbox_h = abs(y1 - y0)
        if bbox_w < 4.0 or bbox_h < 4.0:
            continue
        if x1 <= 0.0 or x0 >= page_w_pt or y1 <= 0.0 or y0 >= page_h_pt:
            continue
        if bbox_w >= 0.98 * page_w_pt and bbox_h >= 0.98 * page_h_pt:
            continue

        left_mm = x0 * MM_PER_INCH / PT_PER_INCH
        right_mm = (page_w_pt - x1) * MM_PER_INCH / PT_PER_INCH
        y0_mm = y0 * MM_PER_INCH / PT_PER_INCH
        y1_mm = y1 * MM_PER_INCH / PT_PER_INCH
        if _is_header_or_footer_box(y0_mm, y1_mm, height_mm=height_mm):
            continue

        sides = []
        if left_mm < threshold_mm:
            sides.append("left")
        if right_mm < threshold_mm:
            sides.append("right")
        if not sides:
            continue
        rounded = (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        if rounded in seen_img_boxes:
            continue
        seen_img_boxes.add(rounded)
        intrusions.append(
            {
                "kind": "image",
                "sides": sides,
                "left_mm": round(left_mm, 2),
                "right_mm": round(right_mm, 2),
                "bbox_pt": list(rounded),
                "xref": info.get("xref"),
            }
        )

    return intrusions


def _inspect_low_dpi_images(page: Any) -> list[dict[str, Any]]:
    low_dpi: list[dict[str, Any]] = []
    seen: set[tuple[Any, tuple[float, ...]]] = set()
    for info in page.get_image_info(xrefs=True) or []:
        pixel_w = int(info.get("width") or 0)
        pixel_h = int(info.get("height") or 0)
        bbox = info.get("bbox")
        if pixel_w < MIN_RASTER_DIM_PX or pixel_h < MIN_RASTER_DIM_PX or not bbox or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = (float(coord) for coord in bbox)
        bbox_w_pt, bbox_h_pt = abs(x1 - x0), abs(y1 - y0)
        if bbox_w_pt <= 0.0 or bbox_h_pt <= 0.0:
            continue
        dpi_x = pixel_w / (bbox_w_pt / PT_PER_INCH)
        dpi_y = pixel_h / (bbox_h_pt / PT_PER_INCH)
        effective_dpi = min(dpi_x, dpi_y)
        if effective_dpi >= LOW_IMAGE_DPI_THRESHOLD:
            continue
        rounded_bbox = (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        dedup_key = (info.get("xref"), rounded_bbox)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        low_dpi.append(
            {
                "xref": info.get("xref"),
                "width_px": pixel_w,
                "height_px": pixel_h,
                "bbox_pt": list(rounded_bbox),
                "dpi_x": round(dpi_x, 1),
                "dpi_y": round(dpi_y, 1),
                "effective_dpi": round(effective_dpi, 1),
            }
        )
    return low_dpi


def _resolve_selected_pages(total_pages: int, pages: Sequence[int] | None) -> list[int]:
    if pages is None:
        return list(range(1, total_pages + 1))
    selected: list[int] = []
    seen: set[int] = set()
    for raw_page in pages:
        if isinstance(raw_page, bool) or not isinstance(raw_page, int):
            raise ValueError(f"Page numbers must be integers, got: {raw_page!r}")
        if raw_page < 1 or raw_page > total_pages:
            raise ValueError(
                f"Page number {raw_page} is out of range for PDF with {total_pages} page(s)."
            )
        if raw_page not in seen:
            seen.add(raw_page)
            selected.append(raw_page)
    return selected


def _make_finding(code: str, severity: str, page: int | None, message: str) -> dict[str, Any]:
    return {"code": code, "severity": severity, "page": page, "message": message}


def _resolve_severity(base_severity: str, *, strict: bool) -> str:
    if strict and base_severity == "warning":
        return "error"
    return base_severity


def _build_page_findings(
    *,
    page_number: int,
    ink_ratio: float,
    text_length: int,
    tofu_count: int,
    has_margin_clip: bool,
    clipped_edges: list[str],
    extreme_ratio_2mm: float,
    low_dpi_images: list[dict[str, Any]],
    unrendered_markup_hits: Sequence[Mapping[str, str]] = (),
    non_embedded_fonts: Sequence[str] = (),
    unembedded_standard_14_fonts: Sequence[str] = (),
    margin_intrusions: Sequence[Mapping[str, Any]] = (),
    min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    strict: bool = False,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if ink_ratio < BLANK_INK_RATIO_THRESHOLD and text_length < BLANK_TEXT_LENGTH_THRESHOLD:
        findings.append(
            _make_finding(
                "BLANK_PAGE",
                "error",
                page_number,
                f"Page {page_number} appears blank (ink_ratio={ink_ratio:.6f}, text_length={text_length}).",
            )
        )
    if tofu_count > 0:
        findings.append(
            _make_finding(
                "MISSING_GLYPH_TOFU",
                "error",
                page_number,
                f"Page {page_number} contains {tofu_count} broken/replacement glyph marker(s).",
            )
        )
    if has_margin_clip:
        edge_label = ", ".join(clipped_edges) if clipped_edges else "outer 2mm frame"
        findings.append(
            _make_finding(
                "MARGIN_CLIP_RISK",
                "error",
                page_number,
                f"Page {page_number} has dark ink within 2mm of page edge "
                f"({edge_label}; extreme_edge_ink_ratio={extreme_ratio_2mm:.5f}).",
            )
        )
    if margin_intrusions:
        intruded_sides = sorted(
            {
                str(side)
                for item in margin_intrusions
                for side in (item.get("sides") or [])
            }
        )
        min_observed_mm = min(
            (
                float(item["left_mm"])
                for item in margin_intrusions
                if "left" in (item.get("sides") or [])
            ),
            default=float("inf"),
        )
        min_right_mm = min(
            (
                float(item["right_mm"])
                for item in margin_intrusions
                if "right" in (item.get("sides") or [])
            ),
            default=float("inf"),
        )
        worst_mm = min(min_observed_mm, min_right_mm)
        findings.append(
            _make_finding(
                "MARGIN_INTRUSION",
                _resolve_severity("warning", strict=strict),
                page_number,
                f"Page {page_number} has {len(margin_intrusions)} body element(s) intruding into "
                f"{', '.join(intruded_sides)} margin (< {min_margin_mm:g}mm; min observed {worst_mm:.1f}mm).",
            )
        )
    if unrendered_markup_hits:
        severe_hits = [item for item in unrendered_markup_hits if item.get("severity") == "error"]
        moderate_hits = [item for item in unrendered_markup_hits if item.get("severity") != "error"]
        if severe_hits:
            samples = ", ".join(repr(item["snippet"]) for item in severe_hits[:5])
            findings.append(
                _make_finding(
                    "UNRENDERED_MARKUP_OR_REF",
                    "error",
                    page_number,
                    f"Page {page_number} contains {len(severe_hits)} broken reference or raw LaTeX command leak(s): {samples}.",
                )
            )
        if moderate_hits:
            samples = ", ".join(repr(item["snippet"]) for item in moderate_hits[:5])
            findings.append(
                _make_finding(
                    "UNRENDERED_MARKUP_OR_REF",
                    _resolve_severity("warning", strict=strict),
                    page_number,
                    f"Page {page_number} contains {len(moderate_hits)} unrendered markup/label fragment(s): {samples}.",
                )
            )
    if non_embedded_fonts:
        font_list = ", ".join(non_embedded_fonts)
        findings.append(
            _make_finding(
                "FONT_NOT_EMBEDDED",
                _resolve_severity("warning", strict=strict),
                page_number,
                f"Page {page_number} references {len(non_embedded_fonts)} non-embedded non-standard font(s): {font_list}.",
            )
        )
    if unembedded_standard_14_fonts:
        std14_list = ", ".join(unembedded_standard_14_fonts)
        findings.append(
            _make_finding(
                "STANDARD_14_FONT_NOT_EMBEDDED",
                _resolve_severity("warning", strict=strict),
                page_number,
                f"Page {page_number} references {len(unembedded_standard_14_fonts)} "
                f"unembedded PDF Standard-14 font(s) (required embedded for IEEE PDF eXpress): {std14_list}.",
            )
        )
    for img_info in low_dpi_images:
        findings.append(
            _make_finding(
                "LOW_IMAGE_DPI",
                _resolve_severity("warning", strict=strict),
                page_number,
                f"Page {page_number} embeds a low-resolution raster image "
                f"({img_info['width_px']}x{img_info['height_px']} px, "
                f"effective {img_info['effective_dpi']:.1f} DPI < {LOW_IMAGE_DPI_THRESHOLD:.0f} DPI).",
            )
        )
    return findings


def _save_and_close_png(img: Any, png_path: Path) -> None:
    try:
        img.save(png_path, format="PNG")
    finally:
        img.close()


def _render_page_chunk(
    pdf_path_str: str,
    pages_dir_str: str,
    page_numbers: list[int],
    dpi: int,
    min_margin_mm: float,
    strict: bool,
    require_embedded_standard_14: bool,
) -> list[dict[str, Any]]:
    """Worker entrypoint to render and audit a slice of PDF pages in parallel."""
    pymupdf = _load_pymupdf()
    Image, _, _ = _load_pillow()
    pages_dir = Path(pages_dir_str)
    matrix = pymupdf.Matrix(dpi / PT_PER_INCH, dpi / PT_PER_INCH)
    records: list[dict[str, Any]] = []
    save_futures: deque[Any] = deque()
    io_workers = min(4, max(1, len(page_numbers)))
    max_pending_saves = max(2, io_workers * 2)

    with pymupdf.open(pdf_path_str) as doc, ThreadPoolExecutor(max_workers=io_workers) as io_pool:
        try:
            for page_number in page_numbers:
                page = doc[page_number - 1]
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                width_px, height_px = int(pix.width), int(pix.height)
                width_mm = round(float(page.rect.width) * MM_PER_INCH / PT_PER_INCH, 2)
                height_mm = round(float(page.rect.height) * MM_PER_INCH / PT_PER_INCH, 2)
                png_path = (pages_dir / f"page_{page_number:03d}.png").resolve()

                samples = pix.samples
                img = Image.frombytes("RGB", (width_px, height_px), samples)
                try:
                    gray = img.convert("L")
                    try:
                        ink_ratio = round(_dark_pixel_count(gray) / max(1, width_px * height_px), 6)
                        edge_ratio_4mm, _, _ = _measure_border_ink(
                            gray, width_mm=width_mm, height_mm=height_mm, band_mm=EDGE_BAND_MM
                        )
                        extreme_ratio_2mm, extreme_dark, extreme_sides = _measure_border_ink(
                            gray, width_mm=width_mm, height_mm=height_mm, band_mm=EXTREME_EDGE_BAND_MM
                        )
                    finally:
                        gray.close()
                except Exception:
                    img.close()
                    raise
                save_futures.append(io_pool.submit(_save_and_close_png, img, png_path))
                while len(save_futures) >= max_pending_saves:
                    save_futures.popleft().result()

                raw_text = page.get_text("text") or ""
                text_length = len(re.sub(r"\s+", "", raw_text))
                tofu_count, broken_glyph_details = _inspect_broken_glyphs(page, raw_text)
                unrendered_markup_hits = _inspect_unrendered_markup_or_refs(raw_text)
                page_fonts = _inspect_page_fonts(doc, page)
                non_embedded_fonts = [
                    f["name"] for f in page_fonts if not f["embedded"] and not f["standard_14"]
                ]
                unembedded_standard_14_fonts = [
                    f["name"] for f in page_fonts if not f["embedded"] and f["standard_14"]
                ]
                margin_intrusions = _inspect_margin_intrusions(
                    page,
                    width_mm=width_mm,
                    height_mm=height_mm,
                    min_margin_mm=float(min_margin_mm),
                )
                low_dpi_images = _inspect_low_dpi_images(page)

                clipped_edges = [
                    side
                    for side in ("top", "bottom", "left", "right")
                    if side in extreme_sides
                    and extreme_sides[side][1] >= EXTREME_EDGE_MIN_PIXELS
                    and extreme_sides[side][0] > EXTREME_EDGE_SIDE_THRESHOLD
                ]
                has_margin_clip = extreme_dark >= EXTREME_EDGE_MIN_PIXELS and (
                    extreme_ratio_2mm > EXTREME_EDGE_OVERALL_THRESHOLD or bool(clipped_edges)
                )
                findings = _build_page_findings(
                    page_number=page_number,
                    ink_ratio=ink_ratio,
                    text_length=text_length,
                    tofu_count=tofu_count,
                    has_margin_clip=has_margin_clip,
                    clipped_edges=clipped_edges,
                    extreme_ratio_2mm=extreme_ratio_2mm,
                    low_dpi_images=low_dpi_images,
                    unrendered_markup_hits=unrendered_markup_hits,
                    non_embedded_fonts=non_embedded_fonts,
                    unembedded_standard_14_fonts=(
                        unembedded_standard_14_fonts if require_embedded_standard_14 else ()
                    ),
                    margin_intrusions=margin_intrusions,
                    min_margin_mm=float(min_margin_mm),
                    strict=strict,
                )
                if any(item["severity"] == "error" for item in findings):
                    page_status = "FAIL"
                elif any(item["severity"] == "warning" for item in findings):
                    page_status = "WARN"
                else:
                    page_status = "OK"

                records.append(
                    {
                        "page_number": page_number,
                        "png_path": str(png_path),
                        "width_mm": width_mm,
                        "height_mm": height_mm,
                        "width_px": width_px,
                        "height_px": height_px,
                        "text_length": text_length,
                        "ink_ratio": ink_ratio,
                        "edge_ink_ratio": round(edge_ratio_4mm, 6),
                        "extreme_edge_ink_ratio": round(extreme_ratio_2mm, 6),
                        "clipped_edges": clipped_edges,
                        "margin_intrusions": margin_intrusions,
                        "tofu_count": tofu_count,
                        "broken_glyph_details": broken_glyph_details,
                        "unrendered_markup_hits": unrendered_markup_hits,
                        "fonts": page_fonts,
                        "non_embedded_fonts": non_embedded_fonts,
                        "unembedded_standard_14_fonts": unembedded_standard_14_fonts,
                        "low_dpi_images": low_dpi_images,
                        "findings": findings,
                        "status": page_status,
                    }
                )
            while save_futures:
                save_futures.popleft().result()
        except Exception:
            while save_futures:
                fut = save_futures.popleft()
                try:
                    fut.result()
                except Exception:
                    pass
            raise
    return records


def _is_windows_platform() -> bool:
    return os.name == "nt"


def render_pdf_pages(
    pdf_path: Path,
    output_dir: Path,
    *,
    dpi: int = 150,
    pages: Sequence[int] | None = None,
    min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    strict: bool = False,
    require_embedded_standard_14: bool = False,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    """Render selected PDF pages to PNGs and compute deterministic per-page diagnostics."""
    pdf_file = Path(pdf_path)
    if not pdf_file.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_file}")
    if dpi <= 0:
        raise ValueError("dpi must be a positive integer.")
    if not math.isfinite(min_margin_mm) or min_margin_mm < 0.0:
        raise ValueError("min_margin_mm must be a finite number >= 0.")
    if workers is not None and workers <= 0:
        raise ValueError("workers must be a positive integer.")

    pymupdf = _load_pymupdf()
    _load_pillow()

    pages_dir = Path(output_dir) / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    with pymupdf.open(pdf_file) as doc:
        total_pages = len(doc)
        if total_pages == 0:
            if pages:
                raise ValueError("Cannot select specific pages from a 0-page PDF.")
            return []
        selected_pages = _resolve_selected_pages(total_pages, pages)

    cpu_count = os.cpu_count() or 1
    auto_mp_threshold = 60 if _is_windows_platform() else 20
    if workers is not None:
        pool_size = min(workers, len(selected_pages))
    elif len(selected_pages) >= auto_mp_threshold and cpu_count > 1:
        pool_size = min(cpu_count, max(2, len(selected_pages) // 8))
    else:
        pool_size = 1
    if _is_windows_platform():
        pool_size = min(pool_size, _MAX_WINDOWS_PROCESS_WORKERS)

    if pool_size > 1:
        chunks: list[list[int]] = [[] for _ in range(pool_size)]
        for idx, page_num in enumerate(selected_pages):
            chunks[idx % pool_size].append(page_num)
        non_empty = [chunk for chunk in chunks if chunk]
        try:
            with ProcessPoolExecutor(max_workers=len(non_empty)) as executor:
                futures = [
                    executor.submit(
                        _render_page_chunk,
                        str(pdf_file),
                        str(pages_dir),
                        chunk,
                        dpi,
                        float(min_margin_mm),
                        strict,
                        require_embedded_standard_14,
                    )
                    for chunk in non_empty
                ]
                by_page: dict[int, dict[str, Any]] = {}
                for fut in futures:
                    for rec in fut.result():
                        by_page[int(rec["page_number"])] = rec
            return [by_page[page_num] for page_num in selected_pages]
        except Exception:
            pass

    return _render_page_chunk(
        str(pdf_file),
        str(pages_dir),
        list(selected_pages),
        dpi,
        float(min_margin_mm),
        strict,
        require_embedded_standard_14,
    )


def _summarize_font_audit(page_records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    aggregated: dict[tuple[str, str, bool, bool], dict[str, Any]] = {}
    for rec in page_records:
        page_num = int(rec["page_number"])
        for font in rec.get("fonts") or []:
            if not isinstance(font, Mapping):
                continue
            key = (
                str(font.get("name") or ""),
                str(font.get("type") or ""),
                bool(font.get("embedded")),
                bool(font.get("standard_14")),
            )
            bucket = aggregated.get(key)
            if bucket is None:
                bucket = {
                    "name": key[0],
                    "type": key[1],
                    "ext": str(font.get("ext") or "n/a"),
                    "embedded": key[2],
                    "standard_14": key[3],
                    "pages": [],
                }
                aggregated[key] = bucket
            if page_num not in bucket["pages"]:
                bucket["pages"].append(page_num)

    fonts_list = sorted(aggregated.values(), key=lambda item: (item["name"], item["type"]))
    non_embedded_fonts = sorted(
        {item["name"] for item in fonts_list if not item["embedded"] and not item["standard_14"]}
    )
    standard_14_fonts = sorted(
        {item["name"] for item in fonts_list if item["standard_14"] and not item["embedded"]}
    )
    embedded_count = sum(1 for item in fonts_list if item["embedded"])
    return {
        "total_fonts": len(fonts_list),
        "embedded_count": embedded_count,
        "standard_14_count": len(standard_14_fonts),
        "non_embedded_count": len(non_embedded_fonts),
        "non_embedded_fonts": non_embedded_fonts,
        "standard_14_fonts": standard_14_fonts,
        "fonts": fonts_list,
    }


def _load_banner_font(ImageFont: Any, size: int) -> Any:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        for font_name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "arial.ttf"):
            try:
                return ImageFont.truetype(font_name, size=size)
            except OSError:
                continue
        return ImageFont.load_default()


def _page_badge_status(record: Mapping[str, Any]) -> str:
    raw_status = str(record.get("status") or "").upper()
    if raw_status in _STATUS_STYLE:
        return raw_status
    if raw_status == "PASS":
        return "OK"
    findings = record.get("findings") or []
    if any(isinstance(item, Mapping) and item.get("severity") == "error" for item in findings):
        return "FAIL"
    if any(isinstance(item, Mapping) and item.get("severity") == "warning" for item in findings):
        return "WARN"
    return "OK"


def _format_banner_label(record: Mapping[str, Any], status: str) -> str:
    codes = list(
        dict.fromkeys(
            str(item["code"])
            for item in (record.get("findings") or [])
            if isinstance(item, Mapping) and item.get("code")
        )
    )
    base = f"Page {int(record['page_number'])}  [{status}]"
    return f"{base}  {' | '.join(codes[:2])}" if codes else base


def build_contact_sheets(
    page_records: Sequence[Mapping[str, Any]],
    output_dir: Path,
    *,
    cols: int = 2,
    rows: int = 2,
    cell_max_width: int = 900,
) -> list[dict[str, Any]]:
    """Tile rendered page PNGs into high-contrast labeled contact sheets."""
    if cols < 1 or rows < 1:
        raise ValueError("cols and rows must be >= 1.")
    if cell_max_width < 64:
        raise ValueError("cell_max_width must be >= 64.")
    if not page_records:
        return []

    Image, ImageDraw, ImageFont = _load_pillow()
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
    sheets_dir = Path(output_dir) / "sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)

    per_sheet = cols * rows
    margin, gap, border = 24, 20, 2
    header_height = max(30, min(44, cell_max_width // 18))
    font_size = max(14, min(22, header_height - 16))
    font = _load_banner_font(ImageFont, font_size)

    metadata: list[dict[str, Any]] = []
    for sheet_idx, start in enumerate(range(0, len(page_records), per_sheet), start=1):
        chunk = page_records[start : start + per_sheet]
        resized_tiles: list[tuple[Mapping[str, Any], Any]] = []
        try:
            for rec in chunk:
                png_path = Path(str(rec["png_path"]))
                if not png_path.is_file():
                    raise FileNotFoundError(f"Rendered page image not found: {png_path}")
                with Image.open(png_path) as src:
                    rgb = src.convert("RGB")
                if rgb.width > cell_max_width:
                    new_h = max(1, int(round(rgb.height * (cell_max_width / rgb.width))))
                    tile_img = rgb.resize((cell_max_width, new_h), resample=resample)
                    rgb.close()
                else:
                    tile_img = rgb
                resized_tiles.append((rec, tile_img))

            slot_w = max(tile.width for _, tile in resized_tiles)
            slot_h = max(tile.height for _, tile in resized_tiles)
            actual_cols = min(cols, len(chunk))
            actual_rows = math.ceil(len(chunk) / cols)
            cell_w, cell_h = slot_w + 2 * border, header_height + slot_h + 2 * border
            sheet_w = 2 * margin + actual_cols * cell_w + (actual_cols - 1) * gap
            sheet_h = 2 * margin + actual_rows * cell_h + (actual_rows - 1) * gap

            canvas = Image.new("RGB", (sheet_w, sheet_h), _SHEET_BG)
            try:
                draw = ImageDraw.Draw(canvas)
                for tile_idx, (rec, tile_img) in enumerate(resized_tiles):
                    x0 = margin + (tile_idx % cols) * (cell_w + gap)
                    y0 = margin + (tile_idx // cols) * (cell_h + gap)
                    x1, y1 = x0 + cell_w - 1, y0 + cell_h - 1
                    status = _page_badge_status(rec)
                    banner_bg, frame_color = _STATUS_STYLE[status]

                    draw.rectangle(
                        (x0, y0, x1, y1), fill=(255, 255, 255), outline=frame_color, width=border
                    )
                    banner_bottom = y0 + border + header_height - 1
                    draw.rectangle(
                        (x0 + border, y0 + border, x1 - border, banner_bottom), fill=banner_bg
                    )
                    label = _format_banner_label(rec, status)
                    max_text_w = max(40, slot_w - 24)
                    while len(label) > 12 and draw.textlength(label, font=font) > max_text_w:
                        label = label[:-4].rstrip() + "..."
                    text_y = y0 + border + max(4, (header_height - font_size) // 2 - 1)
                    draw.text((x0 + border + 12, text_y), label, fill=(255, 255, 255), font=font)

                    paste_x = x0 + border + (slot_w - tile_img.width) // 2
                    paste_y = banner_bottom + 1 + (slot_h - tile_img.height) // 2
                    canvas.paste(tile_img, (paste_x, paste_y))
                    draw.rectangle(
                        (paste_x, paste_y, paste_x + tile_img.width - 1, paste_y + tile_img.height - 1),
                        outline=_PAGE_INNER_BORDER,
                        width=1,
                    )

                first_p, last_p = int(chunk[0]["page_number"]), int(chunk[-1]["page_number"])
                sheet_path = (
                    sheets_dir / f"sheet_{sheet_idx:02d}_p{first_p:02d}-p{last_p:02d}.png"
                ).resolve()
                canvas.save(sheet_path, format="PNG")
                metadata.append(
                    {
                        "path": str(sheet_path),
                        "pages": [int(rec["page_number"]) for rec in chunk],
                        "width_px": int(canvas.width),
                        "height_px": int(canvas.height),
                        "sha256": _sha256_file(sheet_path),
                    }
                )
            finally:
                canvas.close()
        finally:
            for _, tile_img in resized_tiles:
                tile_img.close()
    return metadata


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
    page_texts: Sequence[str], *, skip_pages: set[int] | None = None
) -> int | None:
    """Return 1-based page number where Appendix/Appendices/附录 starts, ignoring TOC/Contents."""
    skip = set(skip_pages or ())
    for page_num, page_text in enumerate(page_texts, start=1):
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


def _detect_document_page_structure(
    page_texts: Sequence[str],
) -> tuple[int, int | None, int]:
    """Compute (front_matter_pages, appendix_start_page, body_page_count) from PDF page texts.

    Formula:
    - front_matter_pages: 1 if Page 1 is a detected Summary Sheet / Abstract page (or standalone
      Contents), plus consecutive detected Contents/Directory page(s) starting on Page 2 (including
      multi-page TOC continuations); 0 if unclear.
    - appendix_start_page: 1-based page number of the first page (after front matter / TOC)
      whose top heading matches Appendix / Appendices / 附录; None if absent.
    - body_page_count: pages before appendix_start_page (or total page_count if no appendix)
      minus front_matter_pages, clamped to >= 1 for non-empty PDFs (0 for 0-page PDFs).
    """
    page_count = len(page_texts)
    if page_count == 0:
        return 0, None, 0

    contents_page: int | None = None
    front_matter_pages = 0
    skip_pages: set[int] = {1}
    if _is_summary_front_matter(page_texts[0]):
        front_matter_pages = 1
        if page_count >= 2 and _is_contents_page(page_texts[1]):
            contents_page = 2
            front_matter_pages = 2
            skip_pages.add(2)
    elif _is_contents_page(page_texts[0]):
        contents_page = 1
        front_matter_pages = 1
    elif page_count >= 2 and _is_contents_page(page_texts[1]):
        contents_page = 2
        skip_pages.add(2)

    if contents_page is not None:
        next_idx = contents_page
        while next_idx < page_count and _is_toc_continuation_page(page_texts[next_idx]):
            skip_pages.add(next_idx + 1)
            if front_matter_pages > 0:
                front_matter_pages += 1
            next_idx += 1

    appendix_start_page = _detect_appendix_start_page(page_texts, skip_pages=skip_pages)
    pre_appendix_pages = (appendix_start_page - 1) if appendix_start_page is not None else page_count
    body_page_count = max(1, pre_appendix_pages - front_matter_pages)
    return front_matter_pages, appendix_start_page, body_page_count


def audit_pdf_visual(
    pdf_path: Path,
    output_dir: Path,
    *,
    dpi: int = 150,
    cols: int = 2,
    rows: int = 2,
    max_pages: int | None = None,
    max_body_pages: int | None = None,
    pages: Sequence[int] | None = None,
    min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    strict: bool = False,
    truncate_at_max_pages: bool = False,
    require_embedded_standard_14: bool = False,
    workers: int | None = None,
) -> dict[str, Any]:
    """Run full PDF visual rendering, contact-sheet tiling, and report generation."""
    pdf_file = Path(pdf_path)
    if not pdf_file.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_file}")
    if max_pages is not None and max_pages <= 0:
        raise ValueError("max_pages must be a positive integer.")
    if max_body_pages is not None and max_body_pages <= 0:
        raise ValueError("max_body_pages must be a positive integer.")
    if not math.isfinite(min_margin_mm) or min_margin_mm < 0.0:
        raise ValueError("min_margin_mm must be a finite number >= 0.")

    pymupdf = _load_pymupdf()
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf_sha256 = _sha256_file(pdf_file)
    with pymupdf.open(pdf_file) as doc:
        page_count = len(doc)
        all_page_texts = [(doc[idx].get_text("text") or "") for idx in range(page_count)]

    front_matter_pages, appendix_start_page, body_page_count = _detect_document_page_structure(
        all_page_texts
    )

    render_truncated = False
    skipped_pages_count = 0
    effective_pages: Sequence[int] | None = pages
    if truncate_at_max_pages and pages is None and max_pages is not None and page_count > max_pages:
        effective_pages = list(range(1, max_pages + 1))
        render_truncated = True
        skipped_pages_count = page_count - max_pages

    page_records = render_pdf_pages(
        pdf_file,
        out_dir,
        dpi=dpi,
        pages=effective_pages,
        min_margin_mm=float(min_margin_mm),
        strict=strict,
        require_embedded_standard_14=bool(require_embedded_standard_14),
        workers=workers,
    )
    contact_sheets = build_contact_sheets(page_records, out_dir, cols=cols, rows=rows)
    font_audit = _summarize_font_audit(page_records)

    findings: list[dict[str, Any]] = []
    if page_count == 0:
        findings.append(_make_finding("EMPTY_PDF", "error", None, "PDF contains 0 pages."))
    for rec in page_records:
        findings.extend(rec["findings"])
    if max_pages is not None and page_count > max_pages:
        findings.append(
            _make_finding(
                "PAGE_LIMIT_EXCEEDED",
                "error",
                None,
                f"PDF has {page_count} pages, exceeding max_pages={max_pages}.",
            )
        )
    if max_body_pages is not None and body_page_count > max_body_pages:
        detail_parts = [f"total={page_count}", f"front_matter={front_matter_pages}"]
        if appendix_start_page is not None:
            detail_parts.append(f"appendix_start=p.{appendix_start_page}")
        findings.append(
            _make_finding(
                "BODY_PAGE_LIMIT_EXCEEDED",
                "error",
                None,
                f"PDF main body has {body_page_count} page(s), exceeding max_body_pages={max_body_pages} "
                f"({', '.join(detail_parts)}).",
            )
        )

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    if error_count > 0 or (strict and warning_count > 0):
        status = "FAIL"
    elif warning_count > 0:
        status = "WARN"
    else:
        status = "PASS"

    report_path = (out_dir / "visual-audit-report.json").resolve()
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "pdf_path": str(pdf_file.resolve()),
        "pdf_sha256": pdf_sha256,
        "page_count": page_count,
        "audited_pages": [int(rec["page_number"]) for rec in page_records],
        "dpi": dpi,
        "grid": {"cols": cols, "rows": rows},
        "max_pages": max_pages,
        "max_body_pages": max_body_pages,
        "body_page_count": body_page_count,
        "appendix_start_page": appendix_start_page,
        "front_matter_pages": front_matter_pages,
        "min_margin_mm": float(min_margin_mm),
        "strict": bool(strict),
        "require_embedded_standard_14": bool(require_embedded_standard_14),
        "truncate_at_max_pages": bool(truncate_at_max_pages),
        "status": status,
        "summary": {
            "error_count": error_count,
            "warning_count": warning_count,
            "contact_sheet_count": len(contact_sheets),
            "render_truncated": render_truncated,
            "skipped_pages_count": skipped_pages_count,
        },
        "font_audit": font_audit,
        "findings": findings,
        "pages": page_records,
        "contact_sheets": contact_sheets,
        "vision_review_checklist": list(_VISION_REVIEW_CHECKLIST),
        "report_path": str(report_path),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


run_visual_audit = audit_pdf_visual


def _parse_grid(spec: str) -> tuple[int, int]:
    match = _GRID_RE.match(spec or "")
    if not match:
        raise ValueError(f"Invalid --grid format '{spec}'; expected '<cols>x<rows>' such as '2x2'.")
    cols, rows = int(match.group(1)), int(match.group(2))
    if cols < 1 or rows < 1:
        raise ValueError("--grid dimensions must be positive integers (e.g., '2x2').")
    return cols, rows


def _parse_pages_spec(spec: str) -> list[int]:
    pages: list[int] = []
    for raw_part in spec.split(","):
        token = raw_part.strip()
        if not token:
            continue
        if "-" in token:
            left, right = token.split("-", 1)
            try:
                start, end = int(left.strip()), int(right.strip())
            except ValueError as exc:
                raise ValueError(f"Invalid page range '{token}'.") from exc
            if start < 1 or end < start:
                raise ValueError(f"Invalid page range '{token}'.")
            pages.extend(range(start, end + 1))
        else:
            try:
                value = int(token)
            except ValueError as exc:
                raise ValueError(f"Invalid page number '{token}'.") from exc
            if value < 1:
                raise ValueError(f"Page numbers must be >= 1, got '{token}'.")
            pages.append(value)
    if not pages:
        raise ValueError("--pages did not contain any valid page numbers.")
    return pages


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m cumcm_lab.paper_visual_audit",
        description="Render PDF pages, tile labeled contact sheets, and run visual diagnostics.",
    )
    parser.add_argument("pdf", nargs="?", type=Path, default=None, help="Path to the input PDF file.")
    parser.add_argument(
        "--pdf",
        dest="pdf_opt",
        type=Path,
        default=None,
        help="Path to the input PDF file (alternative to positional pdf).",
    )
    parser.add_argument(
        "--output-dir",
        "--out",
        dest="output_dir",
        type=Path,
        default=None,
        help="Output directory (alias: --out).",
    )
    parser.add_argument("--dpi", type=int, default=150, help="Rendering DPI (default: 150).")
    parser.add_argument("--grid", type=str, default="2x2", help="Contact sheet grid (default: 2x2).")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional page-count limit (exceeding fails the audit).",
    )
    parser.add_argument(
        "--max-body-pages",
        type=int,
        default=None,
        help=(
            "Optional main-body page limit excluding detected front matter (Summary Sheet/Contents) "
            "and Appendices (exceeding fails the audit with BODY_PAGE_LIMIT_EXCEEDED)."
        ),
    )
    parser.add_argument(
        "--truncate-at-max-pages",
        action="store_true",
        help="When --max-pages is exceeded and --pages is omitted, render only pages 1..max_pages.",
    )
    parser.add_argument(
        "--min-margin-mm",
        type=float,
        default=DEFAULT_MIN_MARGIN_MM,
        help=(
            "Minimum left/right body margin in mm before flagging MARGIN_INTRUSION "
            f"(default: {DEFAULT_MIN_MARGIN_MM:g}; 0 disables)."
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Escalate all warning findings to FAIL (exit code 1).",
    )
    parser.add_argument(
        "--require-embedded-fonts",
        action="store_true",
        dest="require_embedded_standard_14",
        help=(
            "Flag unembedded PDF Standard-14 fonts (e.g. Helvetica, Times-Roman) as "
            "STANDARD_14_FONT_NOT_EMBEDDED (IEEE PDF eXpress readiness; fails under --strict)."
        ),
    )
    parser.add_argument("--pages", type=str, default=None, help="Optional 1-based pages (e.g. 1-4,8).")
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Optional worker count for parallel page rendering.",
    )
    parser.add_argument(
        "--html",
        nargs="?",
        const="__AUTO__",
        default=None,
        help="Also generate a single-file offline interactive HTML report (optional path, default: <out>/qimen-report.html).",
    )
    parser.add_argument("--json", action="store_true", dest="emit_json", help="Emit JSON to stdout.")
    return parser


def _configure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _safe_print_line(line: str) -> None:
    try:
        print(line)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(line.encode(encoding, errors="replace").decode(encoding, errors="replace"))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning 0 on PASS/WARN, 1 on FAIL, 2 on invalid args or missing PDF."""
    _configure_utf8_stdout()
    parser = _build_arg_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    if args.pdf is not None and args.pdf_opt is not None:
        if args.pdf.resolve() != args.pdf_opt.resolve():
            print(
                "[ERROR] Provide either positional <pdf> or --pdf, not two different PDF paths.",
                file=sys.stderr,
            )
            return 2
        pdf_input = args.pdf_opt
    else:
        pdf_input = args.pdf_opt if args.pdf_opt is not None else args.pdf

    if pdf_input is None:
        print(
            "[ERROR] Missing input PDF path (pass positional <pdf> or --pdf <path>).",
            file=sys.stderr,
        )
        return 2

    try:
        cols, rows = _parse_grid(args.grid)
        selected_pages = _parse_pages_spec(args.pages) if args.pages is not None else None
        output_dir = (
            args.output_dir
            if args.output_dir is not None
            else pdf_input.parent / f"{pdf_input.stem}-visual-audit"
        )
        audit_kwargs: dict[str, Any] = {
            "dpi": args.dpi,
            "cols": cols,
            "rows": rows,
            "max_pages": args.max_pages,
            "max_body_pages": args.max_body_pages,
            "pages": selected_pages,
            "min_margin_mm": args.min_margin_mm,
            "strict": bool(args.strict),
            "truncate_at_max_pages": bool(args.truncate_at_max_pages),
            "require_embedded_standard_14": bool(args.require_embedded_standard_14),
        }
        if args.workers is not None:
            audit_kwargs["workers"] = args.workers
        report = audit_pdf_visual(
            pdf_input,
            output_dir,
            **audit_kwargs,
        )
        if args.html is not None:
            from .report_renderer import build_dashboard_from_visual_report, write_html_report

            html_target = (
                (output_dir / "qimen-report.html")
                if args.html == "__AUTO__"
                else Path(args.html)
            )
            written_html = write_html_report(
                build_dashboard_from_visual_report(report),
                html_target,
                allowed_preview_roots=(output_dir.resolve(),),
            )
            report["html_report_path"] = str(written_html)
    except (FileNotFoundError, ValueError, ImportError, OSError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.emit_json:
        output = json.dumps(report, ensure_ascii=False, indent=2)
        try:
            print(output)
        except UnicodeEncodeError:
            print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        summary = report["summary"]
        _safe_print_line(
            f"[{report['status']}] {Path(report['pdf_path']).name}: "
            f"{report['page_count']} page(s), "
            f"{summary['contact_sheet_count']} contact sheet(s), "
            f"{summary['error_count']} error(s), "
            f"{summary['warning_count']} warning(s)"
        )
        for finding in report["findings"]:
            page_tag = f"p.{finding['page']}" if finding["page"] is not None else "doc"
            _safe_print_line(
                f"  - [{finding['severity'].upper()}] {finding['code']} ({page_tag}): {finding['message']}"
            )
        _safe_print_line(f"Report: {report['report_path']}")
        if report.get("html_report_path"):
            _safe_print_line(f"HTML:   {report['html_report_path']}")
        for sheet in report["contact_sheets"]:
            _safe_print_line(f"Sheet:  {sheet['path']} (pages {sheet['pages']})")

    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
