"""Deterministic 300-DPI vector-first figure export, grayscale preview, and QA manifest."""

from __future__ import annotations

import io, json, platform
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..core.io import sha256_file
from .style import FigureProfile, PNG_DPI_PREVIEW, get_profile, rc_params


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
        return {"passed": self.passed, "findings": [asdict(f) for f in self.findings], "metrics": self.metrics}


def _lum255(rgba: Sequence[float]) -> float:
    return 255.0 * (0.299 * float(rgba[0]) + 0.587 * float(rgba[1]) + 0.114 * float(rgba[2]))


def _inspect_grayscale(figure: Any, gray_img: Any) -> QAReport:
    import numpy as np
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import to_rgba
    from matplotlib.image import AxesImage

    arr = np.asarray(gray_img, dtype=float)
    fg = arr[arr < 245.0]
    findings: list[QAFinding] = []
    if fg.size > 0:
        p05, p95 = [float(v) for v in np.percentile(fg, [5.0, 95.0])]
        dr, fg_std, fg_ratio = p95 - p05, float(np.std(fg)), float(fg.size / arr.size)
    else:
        p05, p95, dr, fg_std, fg_ratio = 255.0, 255.0, 0.0, 0.0, 0.0
    if dr < 35.0:
        findings.append(QAFinding("GRAYSCALE_LOW_CONTRAST", "warning", f"Grayscale p95-p05={dr:.1f} (< 35.0)"))

    cmaps, seen_cm, sim_pairs = [], set(), []
    for ax in (a for a in getattr(figure, "axes", ()) if a.get_visible()):
        for art in ax.get_children():
            if not isinstance(art, ScalarMappable) or not art.get_visible() or art.cmap is None:
                continue
            a = art.get_array()
            if a is None or np.size(a) == 0 or (isinstance(art, AxesImage) and np.ndim(a) >= 3):
                continue
            l0, l1 = _lum255(art.cmap(0.0)), _lum255(art.cmap(1.0))
            dl, cname = abs(l0 - l1), str(getattr(art.cmap, "name", "custom"))
            key = (cname, round(l0, 2), round(l1, 2))
            if key not in seen_cm:
                seen_cm.add(key)
                risk = dl < 25.0
                cmaps.append({"name": cname, "luminance_low": round(l0, 2), "luminance_high": round(l1, 2), "luminance_delta": round(dl, 2), "symmetry_risk": risk})
                if risk:
                    findings.append(QAFinding("GRAYSCALE_COLORMAP_SYMMETRY_RISK", "warning", f"Colormap '{cname}' endpoint delta_L={dl:.1f}"))
        series = []
        for ln in ax.get_lines():
            lbl = str(ln.get_label() or "").strip()
            ls, mk = str(ln.get_linestyle() or "none").strip().lower(), str(ln.get_marker() or "none").strip()
            xd = ln.get_xdata()
            if not ln.get_visible() or not lbl or lbl.startswith("_") or (xd is None or len(xd) == 0) or (ls in {"none", "", " "} and mk.lower() in {"none", ""}):
                continue
            try:
                r, g, b, alpha = to_rgba(ln.get_color(), alpha=ln.get_alpha())
            except ValueError:
                continue
            if alpha > 0:
                series.append((lbl, ls, mk, _lum255((alpha * r + 1 - alpha, alpha * g + 1 - alpha, alpha * b + 1 - alpha))))
        for i in range(len(series)):
            for j in range(i + 1, len(series)):
                la, lsa, mka, luma = series[i]
                lb, lsb, mkb, lumb = series[j]
                if lsa == lsb and mka == mkb and abs(luma - lumb) < 18.0:
                    dl = abs(luma - lumb)
                    sim_pairs.append({"series_a": la, "series_b": lb, "luminance_delta": round(dl, 2)})
                    findings.append(QAFinding("GRAYSCALE_SERIES_SIMILAR_LUMINANCE", "warning", f"Series '{la}'/'{lb}' share style with delta_L={dl:.1f}"))
    return QAReport(not any(f.severity == "error" for f in findings), tuple(findings),
                    {"foreground_pixel_count": int(fg.size), "foreground_pixel_ratio": round(fg_ratio, 6), "p05": round(p05, 2),
                     "p95": round(p95, 2), "dynamic_range": round(dr, 2), "std": round(fg_std, 2),
                     "colormaps": cmaps, "similar_luminance_series_pairs": sim_pairs})


def export_figure(
    figure: Any, output_base: Path | str, *, profile: str | FigureProfile = "single_column",
    backend: str = "matplotlib", formats: Sequence[str] = ("svg", "pdf", "png"),
    png_dpi: int = PNG_DPI_PREVIEW, language: str = "zh",
    provenance: Mapping[str, Any] | None = None, grayscale_preview: bool = False,
) -> dict[str, Any]:
    """Export figure at >=300 DPI with autolayout=False and write QA manifest."""
    if backend != "matplotlib":
        raise ValueError("This exporter only accepts the explicit matplotlib backend")
    sel, base = get_profile(profile), Path(output_base)
    fmts = tuple(str(f).lower().lstrip(".") for f in formats)
    if set(fmts) - {"svg", "pdf", "png", "tiff"}:
        raise ValueError("Unsupported export formats: " + ", ".join(sorted(set(fmts) - {"svg", "pdf", "png", "tiff"})))
    base.parent.mkdir(parents=True, exist_ok=True)
    w_in, h_in = [float(v) for v in figure.get_size_inches()]
    vis_axes = [ax for ax in getattr(figure, "axes", ()) if ax.get_visible()]
    obj_fnds = ([QAFinding("NO_VISIBLE_AXES", "error", "Figure contains no visible axes")] if not vis_axes else []) + (
        [QAFinding("CANVAS_SIZE_MISMATCH", "warning", f"Canvas {w_in:.2f}x{h_in:.2f}in != profile")]
        if (abs(w_in - sel.figsize[0]) > 0.15 or abs(h_in - sel.figsize[1]) > 0.15) else []
    )
    obj_qa = QAReport(not any(f.severity == "error" for f in obj_fnds), tuple(obj_fnds), {"width_in": round(w_in, 3), "height_in": round(h_in, 3), "axes_count": len(vis_axes)})

    import matplotlib as mpl
    saved: list[Path] = []
    meta_map = {"svg": {"Date": None, "Creator": "QIMEN/Matplotlib"}, "png": {"Software": "QIMEN/Matplotlib"},
                "pdf": {"Creator": "QIMEN/Matplotlib", "Producer": "Matplotlib", "CreationDate": None, "ModDate": None}}
    rc = {**rc_params(sel, language=language), "figure.autolayout": False, "savefig.bbox": None}
    with mpl.rc_context(rc=rc):
        for fmt in fmts:
            out_p = base.with_suffix(f".{fmt}")
            kw: dict[str, Any] = {"format": fmt, "dpi": max(600, png_dpi) if fmt == "tiff" else png_dpi}
            if fmt in meta_map:
                kw["metadata"] = meta_map[fmt]
            figure.savefig(out_p, **kw)
            saved.append(out_p)
    b_fnds = [QAFinding("EMPTY_EXPORT_FILE", "error", f"Empty output: {p.name}") for p in saved if not p.is_file() or p.stat().st_size <= 0]
    bundle_qa = QAReport(not b_fnds, tuple(b_fnds), {"file_count": len(saved)})

    gray_rec: dict[str, Any] | None = None
    if grayscale_preview:
        from PIL import Image
        png_p, gray_p = base.with_suffix(".png"), base.with_name(f"{base.name}.grayscale.png")
        src: Any = png_p
        if not png_p.is_file():
            src = io.BytesIO()
            with mpl.rc_context(rc=rc):
                figure.savefig(src, format="png", dpi=png_dpi)
            src.seek(0)
        with Image.open(src) as im:
            gray = im.convert("L")
            gray.save(gray_p, format="PNG", dpi=(png_dpi, png_dpi))
            gray_qa = _inspect_grayscale(figure, gray)
        gray_rec = {"path": gray_p.name, "format": "grayscale_png", "mode": "L", "sha256": sha256_file(gray_p), "bytes": gray_p.stat().st_size, "qa": gray_qa.to_dict()}

    outputs = [{"path": p.name, "format": p.suffix.lower().lstrip("."), "sha256": sha256_file(p), "bytes": p.stat().st_size} for p in saved]
    if gray_rec:
        outputs.append({k: gray_rec[k] for k in ("path", "format", "sha256", "bytes")})
    manifest: dict[str, Any] = {
        "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(), "backend": backend,
        "backend_version": getattr(mpl, "__version__", "unknown"), "python_version": platform.python_version(),
        "profile": {"name": sel.name, "width_mm": sel.width_mm, "height_mm": sel.height_mm, "minimum_text_pt": sel.minimum_text_pt},
        "export_settings": {"raster_dpi": png_dpi, "canvas": "fixed", **({"grayscale_preview": True} if grayscale_preview else {})},
        "outputs": outputs, "object_qa": obj_qa.to_dict(), "bundle_qa": bundle_qa.to_dict(), "provenance": dict(provenance or {}),
        **({"grayscale_preview": gray_rec} if gray_rec else {}),
    }
    m_path = base.with_suffix(".manifest.json")
    m_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"], manifest["manifest_sha256"] = m_path.name, sha256_file(m_path)
    return manifest


def combined_qa(manifest: Mapping[str, Any]) -> QAReport:
    fnds = [QAFinding(**it) for key in ("object_qa", "bundle_qa") for it in (manifest.get(key) or {}).get("findings", [])]
    comps = ["object_qa", "bundle_qa"]
    gp = manifest.get("grayscale_preview")
    if isinstance(gp, Mapping) and isinstance(gp.get("qa"), Mapping):
        comps.append("grayscale_qa")
        fnds.extend(QAFinding(**it) for it in gp["qa"].get("findings", []))
    return QAReport(not any(f.severity == "error" for f in fnds), tuple(fnds), {"component_reports": comps})
