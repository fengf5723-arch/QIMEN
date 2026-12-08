"""Vector-first deterministic figure export and manifest generation."""

from __future__ import annotations

import io
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from .qa import QAFinding, QAReport, inspect_export_bundle, inspect_figure_object
from .spec import sha256_file
from .style import FigureProfile, get_profile, rc_params


_GRAYSCALE_FG_THRESHOLD = 245.0
_GRAYSCALE_LOW_CONTRAST_THRESHOLD = 35.0
_GRAYSCALE_CMAP_SYMMETRY_THRESHOLD = 25.0
_GRAYSCALE_SERIES_LUMINANCE_THRESHOLD = 18.0


def _perceived_luminance_255(rgba: Sequence[float]) -> float:
    return 255.0 * (
        0.299 * float(rgba[0]) + 0.587 * float(rgba[1]) + 0.114 * float(rgba[2])
    )


def _normalize_line_style(line: Any) -> tuple[str, tuple[float, tuple[float, ...] | None]]:
    raw_ls = line.get_linestyle()
    ls_map = {
        "-": "solid",
        "solid": "solid",
        "--": "dashed",
        "dashed": "dashed",
        "-.": "dashdot",
        "dashdot": "dashdot",
        ":": "dotted",
        "dotted": "dotted",
        "none": "none",
        "": "none",
        " ": "none",
    }
    if isinstance(raw_ls, str):
        ls_name = ls_map.get(raw_ls.strip().lower(), raw_ls.strip().lower())
    else:
        ls_name = str(raw_ls)
    unscaled = getattr(line, "_unscaled_dash_pattern", None)
    if ls_name == "none":
        pattern: tuple[float, tuple[float, ...] | None] = (0.0, None)
    elif isinstance(unscaled, tuple) and len(unscaled) == 2:
        offset = round(float(unscaled[0] or 0.0), 3)
        dashes = unscaled[1]
        if dashes is None:
            pattern = (offset, None)
        else:
            pattern = (offset, tuple(round(float(v), 3) for v in dashes))
    else:
        pattern = (0.0, None)
    return ls_name, pattern


def _normalize_line_marker(line: Any) -> str:
    raw = line.get_marker()
    if raw is None:
        return "none"
    ms = line.get_markersize()
    if ms is not None and float(ms) <= 0.0:
        return "none"
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped == "" or stripped.lower() == "none":
            return "none"
        return stripped
    return repr(raw)


def _inspect_grayscale_readability(figure: Any, gray_image: Any) -> QAReport:
    """Compute true grayscale print contrast and colormap luminance-symmetry QA."""
    import numpy as np
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import to_rgba
    from matplotlib.image import AxesImage

    gray_arr = np.asarray(gray_image, dtype=float)
    fg = gray_arr[gray_arr < _GRAYSCALE_FG_THRESHOLD]
    findings: list[QAFinding] = []

    if fg.size > 0:
        p05, p95 = [float(v) for v in np.percentile(fg, [5.0, 95.0])]
        dynamic_range = float(p95 - p05)
        fg_std = float(np.std(fg))
        fg_ratio = float(fg.size / gray_arr.size) if gray_arr.size > 0 else 0.0
    else:
        p05 = 255.0
        p95 = 255.0
        dynamic_range = 0.0
        fg_std = 0.0
        fg_ratio = 0.0

    if dynamic_range < _GRAYSCALE_LOW_CONTRAST_THRESHOLD:
        findings.append(
            QAFinding(
                "GRAYSCALE_LOW_CONTRAST",
                "warning",
                (
                    f"Grayscale foreground dynamic range p95 - p05 = {dynamic_range:.1f} "
                    f"(< {_GRAYSCALE_LOW_CONTRAST_THRESHOLD:.1f}; p05={p05:.1f}, "
                    f"p95={p95:.1f}, std={fg_std:.1f}); figure may lose contrast in B&W print"
                ),
            )
        )

    cmap_metrics: list[dict[str, Any]] = []
    seen_cmaps: set[tuple[str, float, float]] = set()
    for axis in getattr(figure, "axes", ()):
        if not axis.get_visible():
            continue
        for artist in axis.get_children():
            if not isinstance(artist, ScalarMappable) or not artist.get_visible():
                continue
            arr = artist.get_array()
            if arr is None or np.size(arr) == 0:
                continue
            if isinstance(artist, AxesImage) and np.ndim(arr) >= 3:
                continue
            cmap = artist.cmap
            if cmap is None:
                continue
            l_low = _perceived_luminance_255(cmap(0.0))
            l_high = _perceived_luminance_255(cmap(1.0))
            delta_l = abs(l_low - l_high)
            cmap_name = str(getattr(cmap, "name", "custom"))
            dedup_key = (cmap_name, round(l_low, 2), round(l_high, 2))
            if dedup_key in seen_cmaps:
                continue
            seen_cmaps.add(dedup_key)
            symmetry_risk = delta_l < _GRAYSCALE_CMAP_SYMMETRY_THRESHOLD
            cmap_metrics.append(
                {
                    "name": cmap_name,
                    "luminance_low": round(l_low, 2),
                    "luminance_high": round(l_high, 2),
                    "luminance_delta": round(delta_l, 2),
                    "symmetry_risk": symmetry_risk,
                }
            )
            if symmetry_risk:
                findings.append(
                    QAFinding(
                        "GRAYSCALE_COLORMAP_SYMMETRY_RISK",
                        "warning",
                        (
                            f"Colormap '{cmap_name}' has near-symmetric endpoint luminance "
                            f"(L_low={l_low:.1f}, L_high={l_high:.1f}, "
                            f"delta_L={delta_l:.1f} < {_GRAYSCALE_CMAP_SYMMETRY_THRESHOLD:.1f}); "
                            "high and low ends collapse to similar gray tones in B&W print"
                        ),
                    )
                )

    similar_series_pairs: list[dict[str, Any]] = []
    for axis in getattr(figure, "axes", ()):
        if not axis.get_visible():
            continue
        series_entries: list[
            tuple[str, str, tuple[float, tuple[float, ...] | None], str, float]
        ] = []
        for line in axis.get_lines():
            if not line.get_visible():
                continue
            label = str(line.get_label() or "").strip()
            if not label or label.startswith("_"):
                continue
            xdata = line.get_xdata()
            if xdata is None or len(xdata) == 0:
                continue
            ls_name, ls_pattern = _normalize_line_style(line)
            marker_norm = _normalize_line_marker(line)
            if ls_name == "none" and marker_norm == "none":
                continue
            try:
                rgba = to_rgba(line.get_color(), alpha=line.get_alpha())
            except ValueError:
                continue
            alpha_val = float(rgba[3])
            if alpha_val <= 0.0:
                continue
            eff_rgb = (
                alpha_val * float(rgba[0]) + (1.0 - alpha_val),
                alpha_val * float(rgba[1]) + (1.0 - alpha_val),
                alpha_val * float(rgba[2]) + (1.0 - alpha_val),
            )
            lum = _perceived_luminance_255(eff_rgb)
            series_entries.append((label, ls_name, ls_pattern, marker_norm, lum))

        seen_pairs: set[tuple[str, str, str, str]] = set()
        for idx_i in range(len(series_entries)):
            label_i, ls_i, pat_i, mk_i, lum_i = series_entries[idx_i]
            for idx_j in range(idx_i + 1, len(series_entries)):
                label_j, ls_j, pat_j, mk_j, lum_j = series_entries[idx_j]
                if ls_i != ls_j or pat_i != pat_j or mk_i != mk_j:
                    continue
                delta_l = abs(lum_i - lum_j)
                if delta_l >= _GRAYSCALE_SERIES_LUMINANCE_THRESHOLD:
                    continue
                pair_key = (
                    min(label_i, label_j),
                    max(label_i, label_j),
                    ls_i,
                    mk_i,
                )
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                similar_series_pairs.append(
                    {
                        "series_a": label_i,
                        "series_b": label_j,
                        "luminance_a": round(lum_i, 2),
                        "luminance_b": round(lum_j, 2),
                        "luminance_delta": round(delta_l, 2),
                        "linestyle": ls_i,
                        "marker": mk_i,
                    }
                )
                findings.append(
                    QAFinding(
                        "GRAYSCALE_SERIES_SIMILAR_LUMINANCE",
                        "warning",
                        (
                            f"Series '{label_i}' (L={lum_i:.1f}) and '{label_j}' (L={lum_j:.1f}) "
                            f"share linestyle '{ls_i}' and marker '{mk_i}' with "
                            f"delta_L={delta_l:.1f} < {_GRAYSCALE_SERIES_LUMINANCE_THRESHOLD:.1f}; "
                            "lines may merge in B&W print"
                        ),
                    )
                )

    metrics = {
        "foreground_pixel_count": int(fg.size),
        "foreground_pixel_ratio": round(fg_ratio, 6),
        "p05": round(p05, 2),
        "p95": round(p95, 2),
        "dynamic_range": round(dynamic_range, 2),
        "std": round(fg_std, 2),
        "colormaps": cmap_metrics,
        "similar_luminance_series_pairs": similar_series_pairs,
    }
    return QAReport(
        passed=not any(item.severity == "error" for item in findings),
        findings=tuple(findings),
        metrics=metrics,
    )


def export_figure(
    figure: Any,
    output_base: Path,
    *,
    profile: str | FigureProfile,
    backend: str = "matplotlib",
    formats: Sequence[str] = ("svg", "pdf", "png"),
    png_dpi: int = 300,
    provenance: Mapping[str, Any] | None = None,
    grayscale_preview: bool = False,
) -> dict[str, Any]:
    """Export one already-built figure without changing its scientific content."""

    if backend != "matplotlib":
        raise ValueError("This exporter only accepts the explicit matplotlib backend")
    selected = get_profile(profile)
    normalized = tuple(str(item).lower().lstrip(".") for item in formats)
    unsupported = sorted(set(normalized) - {"svg", "pdf", "png", "tiff"})
    if unsupported:
        raise ValueError("Unsupported export formats: " + ", ".join(unsupported))
    output_base.parent.mkdir(parents=True, exist_ok=True)
    object_qa = inspect_figure_object(figure, selected)
    saved: list[Path] = []
    import matplotlib as mpl

    with mpl.rc_context(rc={**rc_params(selected), "savefig.bbox": None}):
        for format_name in normalized:
            path = output_base.with_suffix(f".{format_name}")
            if format_name == "svg":
                figure.savefig(
                    path,
                    format="svg",
                    dpi=png_dpi,
                    metadata={"Date": None, "Creator": "CUMCM-Minimal-P2/Matplotlib"},
                )
            elif format_name == "pdf":
                figure.savefig(
                    path,
                    format="pdf",
                    dpi=png_dpi,
                    metadata={
                        "Creator": "CUMCM-Minimal-P2/Matplotlib",
                        "Producer": "Matplotlib",
                        "CreationDate": None,
                        "ModDate": None,
                    },
                )
            elif format_name == "png":
                figure.savefig(
                    path,
                    format="png",
                    dpi=png_dpi,
                    metadata={"Software": "CUMCM-Minimal-P2/Matplotlib"},
                )
            else:
                figure.savefig(path, format="tiff", dpi=max(600, png_dpi))
            saved.append(path)
    bundle_qa = inspect_export_bundle(saved)
    grayscale_record: dict[str, Any] | None = None
    if grayscale_preview:
        from PIL import Image

        png_path = output_base.with_suffix(".png")
        gray_path = output_base.with_name(f"{png_path.stem}.grayscale.png")
        if png_path.is_file():
            with Image.open(png_path) as image:
                gray_image = image.convert("L")
                gray_image.save(gray_path, format="PNG")
                gray_qa = _inspect_grayscale_readability(figure, gray_image)
        else:
            buffer = io.BytesIO()
            with mpl.rc_context(rc={**rc_params(selected), "savefig.bbox": None}):
                figure.savefig(buffer, format="png", dpi=png_dpi)
            buffer.seek(0)
            with Image.open(buffer) as image:
                gray_image = image.convert("L")
                gray_image.save(gray_path, format="PNG")
                gray_qa = _inspect_grayscale_readability(figure, gray_image)
        grayscale_record = {
            "path": gray_path.name,
            "format": "grayscale_png",
            "mode": "L",
            "sha256": sha256_file(gray_path),
            "bytes": gray_path.stat().st_size,
            "qa": gray_qa.to_dict(),
        }
    try:
        import matplotlib

        matplotlib_version = matplotlib.__version__
    except Exception:
        matplotlib_version = "unknown"
    outputs = [
        {
            "path": path.name,
            "format": path.suffix.lower().lstrip("."),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
        }
        for path in saved
    ]
    if grayscale_record is not None:
        outputs.append(
            {
                "path": grayscale_record["path"],
                "format": grayscale_record["format"],
                "sha256": grayscale_record["sha256"],
                "bytes": grayscale_record["bytes"],
            }
        )
    export_settings: dict[str, Any] = {"raster_dpi": png_dpi, "canvas": "fixed"}
    if grayscale_preview:
        export_settings["grayscale_preview"] = True
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "backend": backend,
        "backend_version": matplotlib_version,
        "python_version": platform.python_version(),
        "profile": {
            "name": selected.name,
            "width_mm": selected.width_mm,
            "height_mm": selected.height_mm,
            "minimum_text_pt": selected.minimum_text_pt,
        },
        "export_settings": export_settings,
        "outputs": outputs,
        "object_qa": object_qa.to_dict(),
        "bundle_qa": bundle_qa.to_dict(),
        "provenance": dict(provenance or {}),
    }
    if grayscale_record is not None:
        manifest["grayscale_preview"] = grayscale_record
    manifest_path = output_base.with_suffix(".manifest.json")
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    manifest["manifest_path"] = manifest_path.name
    manifest["manifest_sha256"] = sha256_file(manifest_path)
    return manifest


def combined_qa(manifest: Mapping[str, Any]) -> QAReport:
    findings: list[QAFinding] = []
    components = ["object_qa", "bundle_qa"]
    for key in ("object_qa", "bundle_qa"):
        report = manifest.get(key, {})
        for item in report.get("findings", []):
            findings.append(QAFinding(**item))
    gray_preview = manifest.get("grayscale_preview")
    if isinstance(gray_preview, Mapping) and isinstance(gray_preview.get("qa"), Mapping):
        components.append("grayscale_qa")
        for item in gray_preview["qa"].get("findings", []):
            findings.append(QAFinding(**item))
    return QAReport(
        passed=not any(item.severity == "error" for item in findings),
        findings=tuple(findings),
        metrics={"component_reports": components},
    )
