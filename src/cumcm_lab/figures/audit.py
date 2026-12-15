"""Deterministic directory-level QA for competition figures."""

from __future__ import annotations

import argparse, json, math, os, re, struct, sys, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Sequence

from ..core.io import atomic_write_json as _core_atomic_write_json
from ..core.optional_deps import load_numpy as _core_load_numpy, load_pillow as _core_load_pillow, load_pymupdf as _core_load_pymupdf

FIGURE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".pdf", ".svg"})
RASTER_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_SKIP_DIRS = frozenset({"__pycache__", ".git", ".hg", ".svn", ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".ipynb_checkpoints"})
_CJK_RE, _PNG_SIG = re.compile(r"[\u4e00-\u9fff]"), b"\x89PNG\r\n\x1a\n"
_PNG_META, _MAX_CHUNK = frozenset({b"IHDR", b"pHYs", b"tEXt", b"iTXt", b"zTXt"}), 4 * 1024 * 1024
_MISSING_DPI_MIN_W, _DPI_TOL, _BLANK_STD, _GRAY_FG, _GRAY_DR, _GRAY_BG = 1200, 0.5, 1.0, 245.0, 35.0, 40.0


def _try_load_pillow() -> Any | None:
    loaded = _core_load_pillow(required=False)
    return loaded[0] if loaded is not None else None


def _try_load_numpy() -> Any | None:
    return _core_load_numpy()


def _try_load_pymupdf() -> Any | None:
    return _core_load_pymupdf(required=False)


def _decode_png_text(ctype: bytes, data: bytes) -> str | None:
    if ctype == b"tEXt":
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1", errors="replace")
    nul = data.find(b"\x00")
    if ctype == b"iTXt":
        if nul != -1 and nul + 3 <= len(data) and data[nul + 1] == 1:
            parts = data[nul + 3 :].split(b"\x00", 2)
            if len(parts) == 3:
                try:
                    return zlib.decompress(parts[2]).decode("utf-8", errors="replace")
                except zlib.error:
                    pass
        return data.decode("utf-8", errors="replace")
    if ctype == b"zTXt" and nul != -1 and nul + 2 <= len(data):
        try:
            return zlib.decompress(data[nul + 2 :]).decode("utf-8", errors="replace")
        except zlib.error:
            return None
    return None


def _parse_png_metadata(path: Path) -> dict[str, Any]:
    empty: dict[str, Any] = {"valid": False, "width": None, "height": None, "dpi": None, "texts": []}
    width = height = None
    dpi: tuple[float, float] | None = None
    texts: list[str] = []
    try:
        size = int(path.stat().st_size)
        if size < 33:
            return empty
        with path.open("rb") as fh:
            if fh.read(8) != _PNG_SIG:
                return empty
            pos = 8
            while pos + 12 <= size:
                hdr = fh.read(8)
                if len(hdr) < 8:
                    break
                length, ctype = struct.unpack(">I", hdr[:4])[0], hdr[4:8]
                end = pos + 8 + length
                if end + 4 > size or ctype == b"IEND":
                    break
                if ctype not in _PNG_META or length > _MAX_CHUNK:
                    fh.seek(length + 4, os.SEEK_CUR)
                    pos = end + 4
                    continue
                data = fh.read(length)
                fh.seek(4, os.SEEK_CUR)
                if ctype == b"IHDR" and len(data) >= 8:
                    width, height = struct.unpack(">II", data[:8])
                elif ctype == b"pHYs" and len(data) >= 9:
                    px, py, unit = struct.unpack(">IIB", data[:9])
                    if unit == 1 and px > 0 and py > 0:
                        dpi = (px * 0.0254, py * 0.0254)
                else:
                    txt = _decode_png_text(ctype, data)
                    if txt is not None:
                        texts.append(txt)
                pos = end + 4
    except OSError:
        return empty
    return {"valid": width is not None and height is not None, "width": width, "height": height, "dpi": dpi, "texts": texts}


def _extract_dpi(info: dict[str, Any]) -> tuple[float, float] | None:
    raw = info.get("dpi")
    if isinstance(raw, (tuple, list)) and len(raw) >= 2:
        try:
            dx, dy = float(raw[0]), float(raw[1])
            if math.isfinite(dx) and math.isfinite(dy) and dx > 0 and dy > 0:
                return (dx, dy)
        except (TypeError, ValueError):
            pass
    return None


def _luminance_metrics(img: Any, pil_mod: Any, np_mod: Any | None) -> dict[str, float]:
    if img.mode in {"RGBA", "LA"} or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        rgb = pil_mod.alpha_composite(pil_mod.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")
    else:
        rgb = img.convert("RGB") if img.mode != "RGB" else img
    if np_mod is not None:
        arr = np_mod.asarray(rgb, dtype=float)
        gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        lum_std, img_p95, fg = float(np_mod.std(gray)), float(np_mod.percentile(gray, 95.0)), gray[gray < _GRAY_FG]
        if fg.size > 0:
            p05, p95 = [float(v) for v in np_mod.percentile(fg, [5.0, 95.0])]
            dr, bg_c, ratio = p95 - p05, max(0.0, img_p95 - p05), float(fg.size / gray.size)
        else:
            dr = bg_c = ratio = 0.0
    else:
        hist = rgb.convert("L").histogram()
        total = sum(hist)
        if total <= 0:
            return {"luminance_std": 0.0, "grayscale_dynamic_range": 0.0, "grayscale_bg_contrast": 0.0, "foreground_ratio": 0.0}
        mean = sum(i * c for i, c in enumerate(hist)) / total
        lum_std = math.sqrt(max(0.0, sum(((i - mean) ** 2) * c for i, c in enumerate(hist)) / total))

        def _hpct(counts: list[int], pct: float) -> float:
            n, acc = sum(counts), 0
            if n <= 0:
                return 255.0
            tgt = (pct / 100.0) * (n - 1)
            for idx, cnt in enumerate(counts):
                acc += cnt
                if acc > tgt:
                    return float(idx)
            return float(len(counts) - 1)

        img_p95, fg_h = _hpct(hist, 95.0), hist[: int(_GRAY_FG)]
        fg_tot = sum(fg_h)
        dr, bg_c, ratio = ((_hpct(fg_h, 95.0) - _hpct(fg_h, 5.0), max(0.0, img_p95 - _hpct(fg_h, 5.0)), fg_tot / total) if fg_tot > 0 else (0.0, 0.0, 0.0))
    return {"luminance_std": round(lum_std, 3), "grayscale_dynamic_range": round(dr, 2),
            "grayscale_bg_contrast": round(bg_c, 2), "foreground_ratio": round(ratio, 6)}


def _add(findings: list[dict[str, Any]], rel: str, code: str, sev: str, msg: str) -> None:
    findings.append({"file": rel, "code": code, "severity": sev, "message": msg})


def _check_cjk(findings: list[dict[str, Any]], rel: str, texts: Sequence[str], kind: str) -> None:
    for blob in texts:
        m = _CJK_RE.search(blob)
        if m:
            snip = blob[max(0, m.start() - 12) : min(len(blob), m.end() + 12)].replace("\n", " ").strip()
            _add(findings, rel, "CJK_TEXT_DETECTED", "error", f"CJK characters detected in English-only {kind}: {snip!r}")
            return


def _base_rec(rel: str, ext: str, size: int) -> dict[str, Any]:
    return {"path": rel, "format": ext.lstrip("."), "size_bytes": size, "width_px": None,
            "height_px": None, "dpi": None, "luminance_std": None, "grayscale_contrast_ok": None}


def _audit_raster(path: Path, rel: str, *, min_dpi: int, english_only: bool, check_grayscale: bool, pil_mod: Any | None, np_mod: Any | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    ext, size = path.suffix.lower(), int(path.stat().st_size)
    rec = _base_rec(rel, ext, size)
    if size <= 0:
        _add(findings, rel, "EMPTY_FIGURE_FILE", "error", "Figure file is empty (0 bytes).")
        return rec, findings
    png_meta = _parse_png_metadata(path) if ext == ".png" else None
    texts: list[str] = list(png_meta["texts"]) if png_meta else []
    dpi_pair: tuple[float, float] | None = None
    w_px = h_px = None
    if pil_mod is not None:
        try:
            with pil_mod.open(path) as img:
                w_px, h_px = int(img.size[0]), int(img.size[1])
                dpi_pair = _extract_dpi(img.info) or (png_meta["dpi"] if png_meta else None)
                for src in (img.info, getattr(img, "text", None) or {}):
                    if isinstance(src, dict):
                        texts.extend(f"{k}={v}" for k, v in src.items() if isinstance(v, str) and v.strip())
                lum = _luminance_metrics(img, pil_mod, np_mod)
                rec.update(luminance_std=lum["luminance_std"], grayscale_dynamic_range=lum["grayscale_dynamic_range"], grayscale_bg_contrast=lum["grayscale_bg_contrast"])
                if lum["luminance_std"] < _BLANK_STD:
                    rec["grayscale_contrast_ok"] = False
                    _add(findings, rel, "BLANK_OR_FLAT_FIGURE", "error", f"Luminance std={lum['luminance_std']:.3f} (< {_BLANK_STD}); blank or flat.")
                elif check_grayscale:
                    ok = lum["grayscale_dynamic_range"] >= _GRAY_DR or lum["grayscale_bg_contrast"] >= _GRAY_BG
                    rec["grayscale_contrast_ok"] = ok
                    if not ok:
                        _add(findings, rel, "LOW_GRAYSCALE_CONTRAST", "warning", f"Low BT.601 grayscale contrast (dr={lum['grayscale_dynamic_range']:.1f}, bg={lum['grayscale_bg_contrast']:.1f}).")
        except Exception as exc:
            _add(findings, rel, "INVALID_IMAGE", "error", f"Failed to decode raster image: {exc}")
            return rec, findings
    elif png_meta is not None:
        if not png_meta["valid"]:
            _add(findings, rel, "INVALID_IMAGE", "error", "Invalid PNG signature or IHDR header.")
            return rec, findings
        w_px, h_px, dpi_pair = png_meta["width"], png_meta["height"], png_meta["dpi"]
    else:
        _add(findings, rel, "PILLOW_UNAVAILABLE", "warning", f"Pillow unavailable; skipping pixel inspection for {ext}.")
    rec["width_px"], rec["height_px"] = w_px, h_px
    if dpi_pair is not None:
        rec["dpi"] = round(min(dpi_pair), 1)
        if rec["dpi"] < float(min_dpi) - _DPI_TOL:
            _add(findings, rel, "LOW_DPI", "warning", f"Reported DPI {rec['dpi']:.1f} < minimum {min_dpi} DPI ({w_px}x{h_px} px).")
    elif w_px is not None and w_px < _MISSING_DPI_MIN_W:
        _add(findings, rel, "LOW_DPI", "warning", f"Missing DPI metadata and width {w_px}px < {_MISSING_DPI_MIN_W}px.")
    if english_only:
        _check_cjk(findings, rel, (path.name, *texts), "figure metadata/name")
    return rec, findings


def _audit_vector(path: Path, rel: str, *, english_only: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    ext, size = path.suffix.lower(), int(path.stat().st_size)
    rec = _base_rec(rel, ext, size)
    if size <= 0:
        _add(findings, rel, "EMPTY_FIGURE_FILE", "error", "Figure file is empty (0 bytes).")
        return rec, findings
    texts: list[str] = [path.name]
    if ext == ".svg":
        texts.append(path.read_text(encoding="utf-8", errors="replace"))
    elif ext == ".pdf":
        if not path.read_bytes()[:8].startswith(b"%PDF-"):
            _add(findings, rel, "INVALID_PDF", "error", "PDF magic header %PDF- is missing.")
            return rec, findings
        fitz = _try_load_pymupdf()
        if fitz is not None:
            try:
                doc = fitz.open(path)
                try:
                    rec["page_count"] = int(doc.page_count)
                    if rec["page_count"] <= 0:
                        _add(findings, rel, "INVALID_PDF", "error", "PDF figure contains 0 pages.")
                        return rec, findings
                    if english_only:
                        texts.extend((pg.get_text("text") or "") for pg in doc)
                finally:
                    doc.close()
            except Exception as exc:
                _add(findings, rel, "INVALID_PDF", "error", f"PDF parse failed: {exc}")
                return rec, findings
        elif english_only:
            texts.append(path.read_bytes().decode("utf-8", errors="ignore"))
    if english_only:
        _check_cjk(findings, rel, texts, f"{ext.upper().lstrip('.')} figure")
    return rec, findings


def _discover_figures(target: Path) -> tuple[Path, list[Path]]:
    if target.is_file():
        return target.parent, ([target] if target.suffix.lower() in FIGURE_EXTENSIONS else [])
    found = [Path(cur) / fn for cur, dirs, files in os.walk(target)
             if not dirs.__setitem__(slice(None), sorted(d for d in dirs if d.lower() not in _SKIP_DIRS and not d.startswith(".")))
             for fn in sorted(files) if not fn.startswith(".") and (Path(cur) / fn).suffix.lower() in FIGURE_EXTENSIONS and (Path(cur) / fn).is_file()]
    found.sort(key=lambda p: p.relative_to(target).as_posix())
    return target, found


def audit_figures_dir(
    figures_dir: Path | str, *, min_dpi: int = 300, english_only: bool = False,
    check_grayscale: bool = True, output: Path | str | None = None, strict: bool = False,
) -> dict[str, Any]:
    """Run deterministic DPI, blank-page, BT.601 grayscale-contrast, and CJK checks."""
    resolved = Path(figures_dir).resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Figure directory does not exist: {resolved}")
    base_dir, paths = _discover_figures(resolved)
    pil_mod, np_mod = _try_load_pillow(), _try_load_numpy()
    all_findings: list[dict[str, Any]] = []
    if not paths:
        _add(all_findings, "", "NO_FIGURES_FOUND", "warning", f"No supported figure files found in {resolved}.")

    def _one(fp: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        rel = fp.relative_to(base_dir).as_posix()
        rec, fnds = (_audit_raster(fp, rel, min_dpi=min_dpi, english_only=english_only, check_grayscale=check_grayscale, pil_mod=pil_mod, np_mod=np_mod)
                     if fp.suffix.lower() in RASTER_EXTENSIONS else _audit_vector(fp, rel, english_only=english_only))
        errs, warns = sum(f["severity"] == "error" for f in fnds), sum(f["severity"] == "warning" for f in fnds)
        rec["status"], rec["findings"] = ("FAIL" if errs else ("WARN" if warns else "PASS")), fnds
        return rec, fnds

    if len(paths) >= 4 and not any(p.suffix.lower() == ".pdf" for p in paths):
        with ThreadPoolExecutor(max_workers=min(8, max(2, os.cpu_count() or 4), len(paths))) as pool:
            audited = list(pool.map(_one, paths))
    else:
        audited = [_one(p) for p in paths]
    fig_reports = [r for r, _ in audited]
    for _, fnds in audited:
        all_findings.extend(fnds)
    errs, warns = sum(f["severity"] == "error" for f in all_findings), sum(f["severity"] == "warning" for f in all_findings)
    status = "FAIL" if errs > 0 or (strict and warns > 0) else ("WARN" if warns > 0 else "PASS")
    report: dict[str, Any] = {
        "status": status, "target_dir": str(resolved), "min_dpi": int(min_dpi), "english_only": bool(english_only),
        "check_grayscale": bool(check_grayscale), "strict": bool(strict), "figure_count": len(fig_reports),
        "error_count": errs, "warning_count": warns, "figures": fig_reports, "findings": all_findings,
    }
    if output is not None:
        out_p = Path(output)
        out_p = out_p if out_p.is_absolute() else (resolved / out_p).resolve()
        _core_atomic_write_json(out_p, report, sort_keys=False, allow_nan=False)
        report["output_path"] = str(out_p)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="qimen figure audit", description="审查图表目录分辨率、灰度对比度与零中文规范")
    for a, kw in (("target_dir", {"nargs": "?", "type": Path, "metavar": "DIR"}), ("--dir", {"dest": "dir_opt", "type": Path}),
                  ("--min-dpi", {"type": int, "default": 300}), ("--english-only", {"action": "store_true"}),
                  ("--no-grayscale", {"dest": "check_grayscale", "action": "store_false", "default": True}),
                  ("--strict", {"action": "store_true"})):
        p.add_argument(a, **kw)
    p.add_argument("--output", "--out", dest="output", type=Path)
    args = p.parse_args(argv)
    raw = args.dir_opt or args.target_dir
    if raw is None:
        print("图片审查失败：请提供待检查目录（位置参数 <dir> 或 --dir）", file=sys.stderr)
        return 2
    try:
        rep = audit_figures_dir(raw.resolve(), min_dpi=args.min_dpi, english_only=bool(args.english_only),
                                check_grayscale=bool(args.check_grayscale),
                                output=args.output.resolve() if args.output else None, strict=bool(args.strict))
    except Exception as exc:
        print(f"图片审查失败：{exc}", file=sys.stderr)
        return 1
    try:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    except UnicodeEncodeError:
        print(json.dumps(rep, ensure_ascii=True, indent=2))
    return 1 if rep.get("status") == "FAIL" else 0
