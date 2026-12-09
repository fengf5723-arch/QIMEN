"""Deterministic directory-level QA for arbitrary custom competition figures."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import math
import os
import re
import struct
import zlib
from pathlib import Path
from typing import Any

from ..core.io import atomic_write_json as _core_atomic_write_json
from ..core.optional_deps import (
    load_numpy as _core_load_numpy,
    load_pillow as _core_load_pillow,
    load_pymupdf as _core_load_pymupdf,
)

FIGURE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".pdf", ".svg"})
RASTER_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        "__pycache__", ".git", ".hg", ".svn", ".venv", "venv",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".ipynb_checkpoints",
    }
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MISSING_DPI_MIN_WIDTH_PX = 1200
_DPI_TOLERANCE = 0.5
_BLANK_LUMINANCE_STD_THRESHOLD = 1.0
_GRAYSCALE_FG_THRESHOLD = 245.0
_GRAYSCALE_DYNAMIC_RANGE_THRESHOLD = 35.0
_GRAYSCALE_BG_CONTRAST_THRESHOLD = 40.0


def _atomic_write_json(path: Path, payload: Any) -> None:
    _core_atomic_write_json(path, payload, sort_keys=False, allow_nan=False)


def _try_load_pillow() -> Any | None:
    loaded = _core_load_pillow(required=False)
    return loaded[0] if loaded is not None else None


def _try_load_numpy() -> Any | None:
    return _core_load_numpy()


def _try_load_pymupdf() -> Any | None:
    """Import PyMuPDF safely without letting cumcm_lab/statistics shadow stdlib statistics."""
    return _core_load_pymupdf(required=False)


_PNG_TEXT_AND_HEADER_CHUNKS = frozenset({b"IHDR", b"pHYs", b"tEXt", b"iTXt", b"zTXt"})
_MAX_PNG_META_CHUNK_BYTES = 4 * 1024 * 1024


def _parse_png_metadata(path: Path) -> dict[str, Any]:
    """Stream-parse PNG IHDR dimensions, pHYs DPI, and text chunks without loading IDAT pixels."""
    width: int | None = None
    height: int | None = None
    dpi: tuple[float, float] | None = None
    texts: list[str] = []
    try:
        file_size = int(path.stat().st_size)
        if file_size < 33:
            return {"valid": False, "width": None, "height": None, "dpi": None, "texts": []}
        with path.open("rb") as handle:
            if handle.read(8) != _PNG_SIGNATURE:
                return {"valid": False, "width": None, "height": None, "dpi": None, "texts": []}
            pos = 8
            while pos + 12 <= file_size:
                header = handle.read(8)
                if len(header) < 8:
                    break
                length = struct.unpack(">I", header[:4])[0]
                ctype = header[4:8]
                data_end = pos + 8 + length
                if data_end + 4 > file_size:
                    break
                if ctype == b"IEND":
                    break
                if ctype not in _PNG_TEXT_AND_HEADER_CHUNKS or length > _MAX_PNG_META_CHUNK_BYTES:
                    handle.seek(length + 4, os.SEEK_CUR)
                    pos = data_end + 4
                    continue
                data = handle.read(length)
                handle.seek(4, os.SEEK_CUR)
                if ctype == b"IHDR" and len(data) >= 8:
                    width, height = struct.unpack(">II", data[:8])
                elif ctype == b"pHYs" and len(data) >= 9:
                    ppu_x, ppu_y, unit = struct.unpack(">IIB", data[:9])
                    if unit == 1 and ppu_x > 0 and ppu_y > 0:
                        dpi = (ppu_x * 0.0254, ppu_y * 0.0254)
                elif ctype == b"tEXt":
                    try:
                        texts.append(data.decode("utf-8"))
                    except UnicodeDecodeError:
                        texts.append(data.decode("latin-1", errors="replace"))
                elif ctype == b"iTXt":
                    nul = data.find(b"\x00")
                    if nul != -1 and nul + 3 <= len(data) and data[nul + 1] == 1:
                        rest = data[nul + 3 :]
                        parts = rest.split(b"\x00", 2)
                        if len(parts) == 3:
                            try:
                                texts.append(zlib.decompress(parts[2]).decode("utf-8", errors="replace"))
                            except zlib.error:
                                texts.append(data.decode("utf-8", errors="replace"))
                        else:
                            texts.append(data.decode("utf-8", errors="replace"))
                    else:
                        texts.append(data.decode("utf-8", errors="replace"))
                elif ctype == b"zTXt":
                    nul = data.find(b"\x00")
                    if nul != -1 and nul + 2 <= len(data):
                        try:
                            decompressed = zlib.decompress(data[nul + 2 :])
                            texts.append(decompressed.decode("utf-8", errors="replace"))
                        except zlib.error:
                            pass
                pos = data_end + 4
    except OSError:
        return {"valid": False, "width": None, "height": None, "dpi": None, "texts": []}

    return {
        "valid": width is not None and height is not None,
        "width": width,
        "height": height,
        "dpi": dpi,
        "texts": texts,
    }


def _extract_dpi_from_info(info: dict[str, Any]) -> tuple[float, float] | None:
    raw_dpi = info.get("dpi")
    if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 2:
        try:
            dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
            if math.isfinite(dx) and math.isfinite(dy) and dx > 0 and dy > 0:
                return (dx, dy)
        except (TypeError, ValueError):
            return None
    return None


def _extract_cjk_snippet(text: str) -> str | None:
    match = _CJK_RE.search(text)
    if not match:
        return None
    start = max(0, match.start() - 12)
    end = min(len(text), match.end() + 12)
    return text[start:end].replace("\n", " ").strip()


def _to_rgb_on_white(image: Any, pil_image_mod: Any) -> Any:
    if image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = pil_image_mod.new("RGBA", rgba.size, (255, 255, 255, 255))
        return pil_image_mod.alpha_composite(background, rgba).convert("RGB")
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def _compute_luminance_metrics(image: Any, pil_image_mod: Any, np_mod: Any | None) -> dict[str, Any]:
    rgb = _to_rgb_on_white(image, pil_image_mod)
    if np_mod is not None:
        arr = np_mod.asarray(rgb, dtype=float)
        gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        lum_std = float(np_mod.std(gray))
        img_p95 = float(np_mod.percentile(gray, 95.0))
        fg = gray[gray < _GRAYSCALE_FG_THRESHOLD]
        if fg.size > 0:
            fg_p05, fg_p95 = [float(v) for v in np_mod.percentile(fg, [5.0, 95.0])]
            fg_dynamic_range = fg_p95 - fg_p05
            bg_contrast = max(0.0, img_p95 - fg_p05)
            fg_ratio = float(fg.size / gray.size) if gray.size > 0 else 0.0
        else:
            fg_dynamic_range = 0.0
            bg_contrast = 0.0
            fg_ratio = 0.0
    else:
        # Pure-Pillow BT.601 grayscale fallback (Pillow convert('L') uses 0.299R + 0.587G + 0.114B)
        gray_img = rgb.convert("L")
        hist = gray_img.histogram()
        total = sum(hist)
        if total <= 0:
            return {
                "luminance_std": 0.0,
                "grayscale_dynamic_range": 0.0,
                "grayscale_bg_contrast": 0.0,
                "foreground_ratio": 0.0,
            }
        mean = sum(level * count for level, count in enumerate(hist)) / total
        var = sum(((level - mean) ** 2) * count for level, count in enumerate(hist)) / total
        lum_std = math.sqrt(max(0.0, var))

        def _hist_percentile(counts: list[int], pct: float) -> float:
            n = sum(counts)
            if n <= 0:
                return 255.0
            target = (pct / 100.0) * (n - 1)
            acc = 0
            for idx, cnt in enumerate(counts):
                acc += cnt
                if acc > target:
                    return float(idx)
            return float(len(counts) - 1)

        img_p95 = _hist_percentile(hist, 95.0)
        fg_hist = hist[: int(_GRAYSCALE_FG_THRESHOLD)]
        fg_total = sum(fg_hist)
        if fg_total > 0:
            fg_p05 = _hist_percentile(fg_hist, 5.0)
            fg_p95 = _hist_percentile(fg_hist, 95.0)
            fg_dynamic_range = fg_p95 - fg_p05
            bg_contrast = max(0.0, img_p95 - fg_p05)
            fg_ratio = fg_total / total
        else:
            fg_dynamic_range = 0.0
            bg_contrast = 0.0
            fg_ratio = 0.0

    return {
        "luminance_std": round(lum_std, 3),
        "grayscale_dynamic_range": round(fg_dynamic_range, 2),
        "grayscale_bg_contrast": round(bg_contrast, 2),
        "foreground_ratio": round(fg_ratio, 6),
    }


def _add_finding(
    findings: list[dict[str, Any]], rel_path: str, code: str, severity: str, message: str,
) -> None:
    findings.append({"file": rel_path, "code": code, "severity": severity, "message": message})


def _audit_raster_figure(
    path: Path,
    rel_path: str,
    *,
    min_dpi: int,
    english_only: bool,
    check_grayscale: bool,
    pil_image_mod: Any | None,
    np_mod: Any | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    ext = path.suffix.lower()
    size_bytes = int(path.stat().st_size)
    record: dict[str, Any] = {
        "path": rel_path,
        "format": ext.lstrip("."),
        "size_bytes": size_bytes,
        "width_px": None,
        "height_px": None,
        "dpi": None,
        "luminance_std": None,
        "grayscale_contrast_ok": None,
    }
    if size_bytes <= 0:
        _add_finding(findings, rel_path, "EMPTY_FIGURE_FILE", "error", "Figure file is empty (0 bytes).")
        return record, findings

    png_meta = _parse_png_metadata(path) if ext == ".png" else None
    text_blobs: list[str] = []
    if png_meta is not None:
        text_blobs.extend(png_meta["texts"])

    dpi_pair: tuple[float, float] | None = None
    width_px: int | None = None
    height_px: int | None = None

    if pil_image_mod is not None:
        try:
            with pil_image_mod.open(path) as img:
                width_px, height_px = int(img.size[0]), int(img.size[1])
                dpi_pair = _extract_dpi_from_info(img.info)
                if dpi_pair is None and png_meta is not None:
                    dpi_pair = png_meta["dpi"]
                for key, val in img.info.items():
                    if isinstance(val, str) and val.strip():
                        text_blobs.append(f"{key}={val}")
                pil_text = getattr(img, "text", None)
                if isinstance(pil_text, dict):
                    for key, val in pil_text.items():
                        if isinstance(val, str) and val.strip():
                            text_blobs.append(f"{key}={val}")

                lum_metrics = _compute_luminance_metrics(img, pil_image_mod, np_mod)
                lum_std = lum_metrics["luminance_std"]
                record["luminance_std"] = lum_std
                record["grayscale_dynamic_range"] = lum_metrics["grayscale_dynamic_range"]
                record["grayscale_bg_contrast"] = lum_metrics["grayscale_bg_contrast"]

                if lum_std < _BLANK_LUMINANCE_STD_THRESHOLD:
                    record["grayscale_contrast_ok"] = False
                    _add_finding(
                        findings,
                        rel_path,
                        "BLANK_OR_FLAT_FIGURE",
                        "error",
                        f"Figure luminance std={lum_std:.3f} (< {_BLANK_LUMINANCE_STD_THRESHOLD}); appears blank or flat.",
                    )
                elif check_grayscale:
                    contrast_ok = (
                        lum_metrics["grayscale_dynamic_range"] >= _GRAYSCALE_DYNAMIC_RANGE_THRESHOLD
                        or lum_metrics["grayscale_bg_contrast"] >= _GRAYSCALE_BG_CONTRAST_THRESHOLD
                    )
                    record["grayscale_contrast_ok"] = contrast_ok
                    if not contrast_ok:
                        _add_finding(
                            findings,
                            rel_path,
                            "LOW_GRAYSCALE_CONTRAST",
                            "warning",
                            (
                                f"Low BT.601 grayscale contrast (dynamic_range={lum_metrics['grayscale_dynamic_range']:.1f}, "
                                f"bg_contrast={lum_metrics['grayscale_bg_contrast']:.1f}); figure may look washed out in B&W print."
                            ),
                        )
        except Exception as exc:
            _add_finding(
                findings,
                rel_path,
                "INVALID_IMAGE",
                "error",
                f"Failed to decode raster image: {exc}",
            )
            return record, findings
    elif png_meta is not None:
        if not png_meta["valid"]:
            _add_finding(findings, rel_path, "INVALID_IMAGE", "error", "Invalid PNG signature or IHDR header.")
            return record, findings
        width_px = png_meta["width"]
        height_px = png_meta["height"]
        dpi_pair = png_meta["dpi"]
    else:
        _add_finding(
            findings,
            rel_path,
            "PILLOW_UNAVAILABLE",
            "warning",
            f"Pillow is not installed; skipping pixel inspection for {ext} file.",
        )

    record["width_px"] = width_px
    record["height_px"] = height_px
    if dpi_pair is not None:
        reported_dpi = round(min(dpi_pair[0], dpi_pair[1]), 1)
        record["dpi"] = reported_dpi
        if reported_dpi < (float(min_dpi) - _DPI_TOLERANCE):
            _add_finding(
                findings,
                rel_path,
                "LOW_DPI",
                "warning",
                f"Reported DPI {reported_dpi:.1f} is below required minimum {min_dpi} DPI ({width_px}x{height_px} px).",
            )
    elif width_px is not None and width_px < _MISSING_DPI_MIN_WIDTH_PX:
        _add_finding(
            findings,
            rel_path,
            "LOW_DPI",
            "warning",
            (
                f"DPI metadata is missing and image width {width_px}px is below "
                f"{_MISSING_DPI_MIN_WIDTH_PX}px minimum for print quality."
            ),
        )

    if english_only:
        cjk_sources: list[str] = [path.name, *text_blobs]
        for blob in cjk_sources:
            snippet = _extract_cjk_snippet(blob)
            if snippet is not None:
                _add_finding(
                    findings,
                    rel_path,
                    "CJK_TEXT_DETECTED",
                    "error",
                    f"CJK characters detected in English-only figure metadata/name: {snippet!r}",
                )
                break

    return record, findings


def _audit_vector_figure(
    path: Path,
    rel_path: str,
    *,
    english_only: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    ext = path.suffix.lower()
    size_bytes = int(path.stat().st_size)
    record: dict[str, Any] = {
        "path": rel_path,
        "format": ext.lstrip("."),
        "size_bytes": size_bytes,
        "width_px": None,
        "height_px": None,
        "dpi": None,
        "luminance_std": None,
        "grayscale_contrast_ok": None,
    }
    if size_bytes <= 0:
        _add_finding(findings, rel_path, "EMPTY_FIGURE_FILE", "error", "Figure file is empty (0 bytes).")
        return record, findings

    extracted_texts: list[str] = [path.name]
    if ext == ".svg":
        svg_text = path.read_text(encoding="utf-8", errors="replace")
        extracted_texts.append(svg_text)
    elif ext == ".pdf":
        raw_head = path.read_bytes()[:8]
        if not raw_head.startswith(b"%PDF-"):
            _add_finding(findings, rel_path, "INVALID_PDF", "error", "PDF magic header %PDF- is missing.")
            return record, findings
        pymupdf = _try_load_pymupdf()
        if pymupdf is not None:
            try:
                doc = pymupdf.open(path)
                try:
                    record["page_count"] = int(doc.page_count)
                    if record["page_count"] <= 0:
                        _add_finding(
                            findings,
                            rel_path,
                            "INVALID_PDF",
                            "error",
                            "PDF figure contains 0 pages.",
                        )
                        return record, findings
                    if english_only:
                        for page in doc:
                            extracted_texts.append(page.get_text("text") or "")
                finally:
                    doc.close()
            except Exception as exc:
                _add_finding(
                    findings,
                    rel_path,
                    "INVALID_PDF",
                    "error",
                    f"PDF figure could not be parsed by PyMuPDF: {exc}",
                )
                return record, findings
        elif english_only:
            raw_text = path.read_bytes().decode("utf-8", errors="ignore")
            extracted_texts.append(raw_text)

    if english_only:
        for blob in extracted_texts:
            snippet = _extract_cjk_snippet(blob)
            if snippet is not None:
                _add_finding(
                    findings,
                    rel_path,
                    "CJK_TEXT_DETECTED",
                    "error",
                    f"CJK characters detected in English-only {ext.upper().lstrip('.')} figure: {snippet!r}",
                )
                break

    return record, findings


def _discover_figures(target: Path) -> tuple[Path, list[Path]]:
    if target.is_file():
        if target.suffix.lower() in FIGURE_EXTENSIONS:
            return target.parent, [target]
        return target.parent, []
    found: list[Path] = []
    for current, dirs, filenames in os.walk(target):
        dirs[:] = sorted(
            d
            for d in dirs
            if d.lower() not in _SKIP_DIR_NAMES and not d.startswith(".")
        )
        current_path = Path(current)
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            file_path = current_path / filename
            if file_path.suffix.lower() in FIGURE_EXTENSIONS and file_path.is_file():
                found.append(file_path)
    found.sort(key=lambda item: item.relative_to(target).as_posix())
    return target, found


def audit_figures_dir(
    target_dir: Path,
    *,
    min_dpi: int = 300,
    english_only: bool = False,
    check_grayscale: bool = True,
    output: Path | None = None,
) -> dict[str, Any]:
    """Run deterministic resolution, blank-page, grayscale-contrast, and CJK checks on a figure directory."""
    resolved_target = Path(target_dir).resolve()
    if not resolved_target.exists():
        raise FileNotFoundError(f"Figure directory does not exist: {resolved_target}")

    base_dir, figure_paths = _discover_figures(resolved_target)
    pil_image_mod = _try_load_pillow()
    np_mod = _try_load_numpy()

    figure_reports: list[dict[str, Any]] = []
    all_findings: list[dict[str, Any]] = []

    if not figure_paths:
        _add_finding(
            all_findings,
            "",
            "NO_FIGURES_FOUND",
            "warning",
            f"No supported figure files found in {resolved_target}.",
        )

    def _audit_one(fig_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        rel_path = fig_path.relative_to(base_dir).as_posix()
        if fig_path.suffix.lower() in RASTER_EXTENSIONS:
            record, fig_findings = _audit_raster_figure(
                fig_path,
                rel_path,
                min_dpi=min_dpi,
                english_only=english_only,
                check_grayscale=check_grayscale,
                pil_image_mod=pil_image_mod,
                np_mod=np_mod,
            )
        else:
            record, fig_findings = _audit_vector_figure(
                fig_path,
                rel_path,
                english_only=english_only,
            )
        fig_errors = sum(1 for item in fig_findings if item["severity"] == "error")
        fig_warnings = sum(1 for item in fig_findings if item["severity"] == "warning")
        record["status"] = "FAIL" if fig_errors else ("WARN" if fig_warnings else "PASS")
        record["findings"] = fig_findings
        return record, fig_findings

    # Raster decode & NumPy stats release the GIL; vector PDF audit touches PyMuPDF sequentially.
    has_pdf_vectors = any(p.suffix.lower() == ".pdf" for p in figure_paths)
    if len(figure_paths) >= 4 and not has_pdf_vectors:
        max_workers = min(8, max(2, os.cpu_count() or 4), len(figure_paths))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            audited = list(pool.map(_audit_one, figure_paths))
    else:
        audited = [_audit_one(fig_path) for fig_path in figure_paths]

    for record, fig_findings in audited:
        figure_reports.append(record)
        all_findings.extend(fig_findings)

    error_count = sum(1 for item in all_findings if item["severity"] == "error")
    warning_count = sum(1 for item in all_findings if item["severity"] == "warning")
    status = "FAIL" if error_count > 0 else ("WARN" if warning_count > 0 else "PASS")

    report: dict[str, Any] = {
        "status": status,
        "target_dir": str(resolved_target),
        "min_dpi": int(min_dpi),
        "english_only": bool(english_only),
        "check_grayscale": bool(check_grayscale),
        "figure_count": len(figure_reports),
        "error_count": error_count,
        "warning_count": warning_count,
        "figures": figure_reports,
        "findings": all_findings,
    }
    if output is not None:
        out_path = Path(output)
        if not out_path.is_absolute():
            out_path = (resolved_target / out_path).resolve()
        _atomic_write_json(out_path, report)
        report["output_path"] = str(out_path)
    return report
