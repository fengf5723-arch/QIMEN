"""Automated figure-object and export-bundle QA."""

from __future__ import annotations

import re
import struct
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from .style import FigureProfile, get_profile, rc_params


@dataclass(frozen=True)
class QAFinding:
    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class QAReport:
    passed: bool
    findings: tuple[QAFinding, ...]
    metrics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "findings": [asdict(item) for item in self.findings],
            "metrics": self.metrics,
        }


def _annotation_texts(figure: Any) -> list[Any]:
    texts = list(figure.texts)
    for axis in figure.axes:
        if not axis.get_visible():
            continue
        texts.extend(axis.texts)
        if axis.axison:
            for coordinate_axis in (axis.xaxis, axis.yaxis):
                if coordinate_axis.get_visible():
                    texts.extend((coordinate_axis.label, coordinate_axis.get_offset_text()))
                    lower, upper = sorted(coordinate_axis.get_view_interval())
                    ticks = coordinate_axis.get_major_ticks() + coordinate_axis.get_minor_ticks()
                    for tick in ticks:
                        if lower <= tick.get_loc() <= upper:
                            texts.extend((tick.label1, tick.label2))
        if axis.title.get_text().strip():
            texts.append(axis.title)
        legend = axis.get_legend()
        if legend is not None:
            texts.extend(legend.get_texts())
    seen: set[int] = set()
    unique: list[Any] = []
    for item in texts:
        if id(item) in seen or not item.get_visible() or not item.get_text().strip():
            continue
        seen.add(id(item))
        unique.append(item)
    return unique


def inspect_figure_object(figure: Any, profile: str | FigureProfile) -> QAReport:
    import matplotlib as mpl

    selected = get_profile(profile)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with mpl.rc_context(rc=rc_params(selected)):
            report = _inspect_figure_object(figure, selected)
    rendering_findings = tuple(
        QAFinding(
            "FONT_GLYPH_MISSING",
            "error",
            str(item.message),
        )
        for item in caught
        if "Glyph" in str(item.message) and "missing from font" in str(item.message)
    )
    findings = report.findings + rendering_findings
    metrics = {
        **report.metrics,
        "rendering_warning_count": len(caught),
        "missing_glyph_warning_count": len(rendering_findings),
    }
    return QAReport(
        passed=not any(item.severity == "error" for item in findings),
        findings=findings,
        metrics=metrics,
    )


def _inspect_figure_object(figure: Any, profile: str | FigureProfile) -> QAReport:
    selected = get_profile(profile)
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    width_px, height_px = figure.canvas.get_width_height()
    findings: list[QAFinding] = []
    texts = _annotation_texts(figure)
    font_sizes = [float(item.get_fontsize()) for item in texts]
    for item, size in zip(texts, font_sizes):
        if size + 1e-9 < selected.minimum_text_pt:
            findings.append(
                QAFinding(
                    "TEXT_TOO_SMALL",
                    "error",
                    f"{item.get_text()[:60]!r} is {size:.2f} pt; minimum is {selected.minimum_text_pt:.2f} pt",
                )
            )
    boxes: list[tuple[Any, Any]] = []
    for item in texts:
        box = item.get_window_extent(renderer=renderer)
        boxes.append((item, box))
        if box.x0 < -2 or box.y0 < -2 or box.x1 > width_px + 2 or box.y1 > height_px + 2:
            findings.append(
                QAFinding(
                    "TEXT_OUTSIDE_CANVAS",
                    "error",
                    f"{item.get_text()[:60]!r} extends outside the canvas",
                )
            )
    overlaps = 0
    for index, (left_text, left_box) in enumerate(boxes):
        for right_text, right_box in boxes[index + 1 :]:
            if left_box.overlaps(right_box):
                intersection_width = max(0.0, min(left_box.x1, right_box.x1) - max(left_box.x0, right_box.x0))
                intersection_height = max(0.0, min(left_box.y1, right_box.y1) - max(left_box.y0, right_box.y0))
                if intersection_width * intersection_height > 9.0:
                    overlaps += 1
                    if overlaps <= 8:
                        findings.append(
                            QAFinding(
                                "ANNOTATION_OVERLAP",
                                "warning",
                                f"{left_text.get_text()[:35]!r} overlaps {right_text.get_text()[:35]!r}",
                            )
                        )
    figure_width_mm = figure.get_figwidth() * 25.4
    figure_height_mm = figure.get_figheight() * 25.4
    if abs(figure_width_mm - selected.width_mm) > 0.8:
        findings.append(
            QAFinding(
                "PROFILE_WIDTH_MISMATCH",
                "error",
                f"figure width {figure_width_mm:.2f} mm differs from {selected.width_mm:.2f} mm",
            )
        )
    if abs(figure_height_mm - selected.height_mm) > 0.8:
        findings.append(
            QAFinding(
                "PROFILE_HEIGHT_MISMATCH",
                "error",
                f"figure height {figure_height_mm:.2f} mm differs from {selected.height_mm:.2f} mm",
            )
        )
    metrics = {
        "profile": selected.name,
        "canvas_pixels": [width_px, height_px],
        "figure_size_mm": [round(figure_width_mm, 3), round(figure_height_mm, 3)],
        "annotation_count": len(texts),
        "minimum_annotation_pt": min(font_sizes) if font_sizes else None,
        "annotation_overlap_count": overlaps,
    }
    return QAReport(
        passed=not any(item.severity == "error" for item in findings),
        findings=tuple(findings),
        metrics=metrics,
    )


def _png_dimensions(path: Path) -> tuple[int, int] | None:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", header[16:24])


def _inspect_single_export_bundle(
    paths: Iterable[Path],
    *,
    required_formats: tuple[str, ...] = ("svg", "pdf", "png"),
    minimum_png_pixels: int = 700,
) -> QAReport:
    files = {path.suffix.lower().lstrip("."): path for path in paths}
    findings: list[QAFinding] = []
    for format_name in required_formats:
        path = files.get(format_name)
        if path is None or not path.is_file() or path.stat().st_size == 0:
            findings.append(QAFinding("MISSING_EXPORT", "error", f"missing {format_name} export"))
    svg = files.get("svg")
    svg_text_nodes = 0
    if svg is not None and svg.is_file():
        content = svg.read_text(encoding="utf-8", errors="replace")
        svg_text_nodes = len(re.findall(r"<(?:[A-Za-z0-9_]+:)?text(?:\s|>)", content))
        if svg_text_nodes == 0:
            findings.append(QAFinding("SVG_TEXT_NOT_EDITABLE", "error", "SVG contains no text nodes"))
    pdf = files.get("pdf")
    if pdf is not None and pdf.is_file() and pdf.read_bytes()[:5] != b"%PDF-":
        findings.append(QAFinding("INVALID_PDF", "error", "PDF magic header is missing"))
    png = files.get("png")
    png_dimensions = None
    if png is not None and png.is_file():
        png_dimensions = _png_dimensions(png)
        if png_dimensions is None:
            findings.append(QAFinding("INVALID_PNG", "error", "PNG signature or IHDR is invalid"))
        elif min(png_dimensions) < minimum_png_pixels:
            findings.append(
                QAFinding(
                    "PNG_TOO_SMALL",
                    "error",
                    f"PNG dimensions {png_dimensions} are below the {minimum_png_pixels}px minimum",
                )
            )
    metrics = {
        "formats": sorted(files),
        "svg_text_nodes": svg_text_nodes,
        "png_dimensions": list(png_dimensions) if png_dimensions else None,
        "byte_sizes": {key: value.stat().st_size for key, value in files.items() if value.is_file()},
    }
    return QAReport(
        passed=not any(item.severity == "error" for item in findings),
        findings=tuple(findings),
        metrics=metrics,
    )


def inspect_export_bundle(
    paths: Iterable[Path],
    *,
    required_formats: tuple[str, ...] = ("svg", "pdf", "png"),
    minimum_png_pixels: int = 700,
) -> QAReport:
    path_list = [Path(path) for path in paths]
    groups: dict[tuple[Path, str], list[Path]] = {}
    for path in path_list:
        groups.setdefault((path.parent, path.stem), []).append(path)
    if len(groups) <= 1:
        return _inspect_single_export_bundle(
            path_list,
            required_formats=required_formats,
            minimum_png_pixels=minimum_png_pixels,
        )
    all_findings: list[QAFinding] = []
    bundles_metrics: dict[str, Any] = {}
    distinct_parents = len({parent for parent, _ in groups}) > 1
    all_formats: set[str] = set()
    for (parent, stem), group_paths in groups.items():
        sub_report = _inspect_single_export_bundle(
            group_paths,
            required_formats=required_formats,
            minimum_png_pixels=minimum_png_pixels,
        )
        key = f"{parent.as_posix()}/{stem}" if distinct_parents else stem
        bundles_metrics[key] = sub_report.metrics
        all_formats.update(sub_report.metrics.get("formats") or ())
        for finding in sub_report.findings:
            all_findings.append(
                QAFinding(finding.code, finding.severity, f"{key}: {finding.message}")
            )
    return QAReport(
        passed=not any(item.severity == "error" for item in all_findings),
        findings=tuple(all_findings),
        metrics={
            "bundle_count": len(groups),
            "formats": sorted(all_formats),
            "bundles": bundles_metrics,
        },
    )
