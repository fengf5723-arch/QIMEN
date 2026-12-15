"""PDF page-by-page rendering and labeled contact-sheet visual audit."""
from __future__ import annotations

import argparse, json, math, os, re, sys
from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Mapping, Sequence

from .contest_profiles import resolve_contest_profile
from .core.io import file_hash as _core_file_hash
from .core.optional_deps import load_pillow as _core_load_pillow, load_pymupdf as _core_load_pymupdf
from .paper_check import _analyze_pdf_page_structure

SCHEMA_VERSION, PT_PER_INCH, MM_PER_INCH = 1, 72.0, 25.4
INK_GRAY_THRESHOLD, BLANK_INK_RATIO_THRESHOLD, BLANK_TEXT_LENGTH_THRESHOLD = 245, 0.0015, 10
EDGE_BAND_MM, EXTREME_EDGE_BAND_MM = 4.0, 2.0
EXTREME_EDGE_OVERALL_THRESHOLD, EXTREME_EDGE_SIDE_THRESHOLD, EXTREME_EDGE_MIN_PIXELS = 0.001, 0.002, 15
DEFAULT_MIN_MARGIN_MM, MARGIN_INTRUSION_TOLERANCE_MM = 12.0, 0.25
HEADER_FOOTER_EXCLUDE_MM, HEADER_FOOTER_MAX_HEIGHT_MM, HEADER_FOOTER_MAX_PAGE_FRACTION = 16.0, 12.0, 0.08
MIN_RASTER_DIM_PX, LOW_IMAGE_DPI_THRESHOLD = 32, 150.0
_BROKEN_GLYPH_CHARS = ("\ufffd", "\x00", "\ufffe", "\uffff")
_NOTDEF_RE, _GRID_RE, _HAS_WORD_RE = re.compile(r"(?<![A-Za-z0-9_])\.notdef(?![A-Za-z0-9_])"), re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$"), re.compile(r"[A-Za-z\u4e00-\u9fff]")
_BROKEN_CITE_RE = re.compile(r"\[\s*(?:\?{1,2}(?:\s*,\s*(?:\?{1,2}|\d+))*|\d+(?:\s*,\s*\d+)*\s*,\s*\?{1,2})\s*\]")
_BROKEN_REF_RE = re.compile(r"(?:(?:Figure|Fig\.?|Table|Tab\.?|Section|Sec\.?|Equation|Eq\.?|Appendix|Algorithm|Alg\.?|图|表|式|第)\s*\(?\s*)?(?<!\?)\?\?(?!\?)(?:\s*\))?", re.I)
_RAW_LATEX_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref|cite|citet|citep|citeauthor|citeyear|label|begin|end)\s*\{[^}\n]{0,80}\}?|\\includegraphics(?:\s*\[[^\]]{0,120}\])?\s*(?:\{[^}\n]{0,120}\}?|\b)")
_RAW_LABEL_RE = re.compile(r"\((?:eq|fig|tab|tbl|sec|alg):[A-Za-z0-9_.-]+\)", re.I)
_RAW_BOLD_RE = re.compile(r"(?<![A-Za-z0-9_*)\]])\*\*(?![\s*])((?:(?!\*\*|\n\s*\n).){1,240}?(?<![\s*]))\*\*(?![A-Za-z0-9_*])", re.S)
_STD14 = frozenset({"Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique", "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic", "Symbol", "ZapfDingbats"})
_STATUS_STYLE = {"OK": ((51, 65, 85), (100, 116, 139)), "WARN": ((180, 83, 9), (217, 119, 6)), "FAIL": ((185, 28, 28), (220, 38, 38))}
_VISION_CHECKLIST = ("Inspect contact sheets via read-only vision reviewer.", "Verify margins without text/equation/figure clipping.", "Check for blank pages, orphan headings, or detached captions.", "Confirm equations, tables, and legends remain legible.", "Verify no garbled glyphs, unembedded fonts, or low-DPI rasters.", "Check header/footer numbering and anonymity.")


def _load_pymupdf() -> Any: return _core_load_pymupdf(required=True, install_hint="PyMuPDF>=1.24 is required.")
def _load_pillow() -> tuple[Any, Any, Any]:
    loaded = _core_load_pillow(required=True); assert loaded is not None; return loaded
def _dark_px(gray: Any) -> int: return int(sum(gray.histogram()[:INK_GRAY_THRESHOLD]))
def _snip(text: str, n: int = 96) -> str:
    c = re.sub(r"\s+", " ", text).strip(); return c if len(c) <= n else c[: n - 3].rstrip() + "..."


def _measure_border_ink(gray: Any, *, width_mm: float, height_mm: float, band_mm: float) -> tuple[float, int, dict[str, tuple[float, int]]]:
    w, h = gray.size
    if w <= 0 or h <= 0 or width_mm <= 0 or height_mm <= 0:
        return 0.0, 0, {}
    bx, by = min(max(1, int(round(band_mm * w / width_mm))), max(1, w // 2)), min(max(1, int(round(band_mm * h / height_mm))), max(1, h // 2))
    top_a, top_d, bot_y0 = w * by, _dark_px(gray.crop((0, 0, w, by))), max(0, h - by)
    bot_a, bot_d, b_dis, r_x0 = w * (h - bot_y0), _dark_px(gray.crop((0, bot_y0, w, h))), max(by, h - by), max(0, w - bx)
    l_a, r_a = bx * h, (w - r_x0) * h
    if by < b_dis:
        l_mid = _dark_px(gray.crop((0, by, bx, b_dis)))
        left_d = _dark_px(gray.crop((0, 0, bx, by))) + l_mid + _dark_px(gray.crop((0, b_dis, bx, h)))
        r_dis = max(bx, w - bx)
        r_mid = _dark_px(gray.crop((r_dis, by, w, b_dis))) if r_dis < w else 0
        right_d = (_dark_px(gray.crop((r_x0, 0, w, by))) + r_mid + _dark_px(gray.crop((r_x0, b_dis, w, h)))) if r_x0 == r_dis else _dark_px(gray.crop((r_x0, 0, w, h)))
        tot_a, tot_d = top_a + w * (h - b_dis) + (bx + max(0, w - r_dis)) * (b_dis - by), top_d + bot_d + l_mid + r_mid
    else:
        left_d, right_d = _dark_px(gray.crop((0, 0, bx, h))), _dark_px(gray.crop((r_x0, 0, w, h)))
        tot_a, tot_d = top_a + (w * (h - b_dis) if b_dis < h else 0), top_d + (_dark_px(gray.crop((0, b_dis, w, h))) if b_dis < h else 0)
    return tot_d / max(1, tot_a), tot_d, {"top": (top_d / max(1, top_a), top_d), "bottom": (bot_d / max(1, bot_a), bot_d), "left": (left_d / max(1, l_a), left_d), "right": (right_d / max(1, r_a), right_d)}


def _inspect_broken_glyphs(page: Any, raw: str) -> tuple[int, list[dict[str, Any]]]:
    tb, tn, rb, rn, det = sum(raw.count(c) for c in _BROKEN_GLYPH_CHARS), len(_NOTDEF_RE.findall(raw)), 0, 0, []
    if isinstance(rd := page.get_text("rawdict"), Mapping):
        for blk in (b for b in (rd.get("blocks") or ()) if isinstance(b, Mapping) and b.get("type") == 0):
            for ln in blk.get("lines") or ():
                for sp in (ln.get("spans") or ()) if isinstance(ln, Mapping) else ():
                    if not isinstance(sp, Mapping): continue
                    fname, parts = str(sp.get("font") or ""), []
                    for ci in sp.get("chars") or ():
                        ch = ci.get("c") if isinstance(ci, Mapping) else None
                        if isinstance(ch, str): parts.append(ch)
                        if ch == "" or (isinstance(ch, str) and any(u in _BROKEN_GLYPH_CHARS or 0xFDD0 <= ord(u) <= 0xFDEF for u in ch)):
                            rb += 1
                            if len(det) < 20:
                                bb = ci.get("bbox")
                                det.append({"char": ch if isinstance(ch, str) else "", "codepoint": f"U+{ord(ch[0]):04X}" if isinstance(ch, str) and ch else "EMPTY", "font": fname, "bbox_pt": [round(float(v), 2) for v in bb[:4]] if isinstance(bb, (list, tuple)) and len(bb) >= 4 else []})
                    if parts: rn += len(_NOTDEF_RE.findall("".join(parts)))
    return max(tb, rb) + max(tn, rn), det


def _inspect_markup(text: str) -> list[dict[str, str]]:
    if not text: return []
    hits, occ = [], []
    def _add(m, cat, sev):
        s, e = m.span()
        if not any(not (e <= a or s >= b) for a, b in occ):
            occ.append((s, e)); hits.append({"category": cat, "severity": sev, "snippet": _snip(m.group(0))})
    for pat, cat, sev in ((_RAW_LATEX_RE, "raw_latex_command", "error"), (_BROKEN_CITE_RE, "broken_citation", "error"), (_BROKEN_REF_RE, "broken_ref", "error"), (_RAW_LABEL_RE, "raw_label_tag", "warning")):
        for m in pat.finditer(text): _add(m, cat, sev)
    for m in _RAW_BOLD_RE.finditer(text):
        if m.group(1).count("\n") <= 2 and _HAS_WORD_RE.search(m.group(1)): _add(m, "raw_markdown_bold", "warning")
    return hits


def _inspect_page_fonts(doc: Any, page: Any) -> list[dict[str, Any]]:
    fonts, seen = [], set()
    for e in page.get_fonts(full=True) or ():
        if not isinstance(e, (list, tuple)) or len(e) < 4: continue
        xref, ext, ftype, name = int(e[0] or 0), str(e[1] or "").strip(), str(e[2] or "").strip(), str(e[3] or "").strip().lstrip("/") or f"xref:{e[0]}"
        std14, el = name in _STD14, ext.lower()
        emb = el not in ("", "n/a", "none") or ftype == "Type3"
        if not emb and xref > 0:
            try:
                if (ex := doc.extract_font(xref)) and len(ex) >= 4:
                    ed = str(ex[1] or "").strip().lower()
                    emb = bool(ex[3]) or ed not in ("", "n/a", "none")
                    if ed not in ("", "n/a", "none"): ext = str(ex[1]).strip()
            except Exception: pass
        if (k := (name, ftype, emb, std14)) not in seen:
            seen.add(k); fonts.append({"name": name, "type": ftype, "ext": ext or "n/a", "embedded": emb, "standard_14": std14})
    return fonts


def _display_bbox(page: Any, x0: float, y0: float, x1: float, y1: float) -> tuple[float, float, float, float]:
    if int(getattr(page, "rotation", 0) or 0) % 360 != 0 and hasattr(page, "rotation_matrix"):
        r = _load_pymupdf().Rect(x0, y0, x1, y1) * page.rotation_matrix
        return min(float(r.x0), float(r.x1)), min(float(r.y0), float(r.y1)), max(float(r.x0), float(r.x1)), max(float(r.y0), float(r.y1))
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _inspect_margins(page: Any, *, width_mm: float, height_mm: float, min_margin_mm: float) -> list[dict[str, Any]]:
    pw, ph = float(page.rect.width), float(page.rect.height)
    if not math.isfinite(min_margin_mm) or min_margin_mm <= 0 or width_mm <= 0 or height_mm <= 0 or pw <= 0 or ph <= 0:
        return []
    thr, k_mm, out, seen = min_margin_mm - MARGIN_INTRUSION_TOLERANCE_MM, MM_PER_INCH / PT_PER_INCH, [], set()
    hf = lambda y0m, y1m: max(0.0, y1m - y0m) <= HEADER_FOOTER_MAX_HEIGHT_MM and (0.5 * (y0m + y1m) <= min(HEADER_FOOTER_EXCLUDE_MM, height_mm * HEADER_FOOTER_MAX_PAGE_FRACTION) or 0.5 * (y0m + y1m) >= height_mm - min(HEADER_FOOTER_EXCLUDE_MM, height_mm * HEADER_FOOTER_MAX_PAGE_FRACTION))
    for b in page.get_text("blocks") or ():
        if not isinstance(b, (list, tuple)) or len(b) < 7 or int(b[6]) != 0 or not (prev := re.sub(r"\s+", " ", str(b[4] or "")).strip()): continue
        x0, y0, x1, y1 = _display_bbox(page, *(float(b[i]) for i in range(4)))
        if x1 <= 0 or x0 >= pw or y1 <= 0 or y0 >= ph or hf(y0 * k_mm, y1 * k_mm): continue
        lmm, rmm = x0 * k_mm, (pw - x1) * k_mm
        if sides := [s for s, v in (("left", lmm), ("right", rmm)) if v < thr]:
            out.append({"kind": "text", "sides": sides, "left_mm": round(lmm, 2), "right_mm": round(rmm, 2), "bbox_pt": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)], "preview": _snip(prev, 60)})
    for info in page.get_image_info(xrefs=True) or ():
        if not (bb := info.get("bbox")) or len(bb) != 4: continue
        x0, y0, x1, y1 = _display_bbox(page, *(float(c) for c in bb))
        bw, bh = abs(x1 - x0), abs(y1 - y0)
        if bw < 4 or bh < 4 or x1 <= 0 or x0 >= pw or y1 <= 0 or y0 >= ph or (bw >= 0.98 * pw and bh >= 0.98 * ph) or hf(y0 * k_mm, y1 * k_mm): continue
        lmm, rmm = x0 * k_mm, (pw - x1) * k_mm
        rbb = (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        if (sides := [s for s, v in (("left", lmm), ("right", rmm)) if v < thr]) and rbb not in seen:
            seen.add(rbb); out.append({"kind": "image", "sides": sides, "left_mm": round(lmm, 2), "right_mm": round(rmm, 2), "bbox_pt": list(rbb), "xref": info.get("xref")})
    return out


def _inspect_low_dpi(page: Any) -> list[dict[str, Any]]:
    out, seen = [], set()
    for info in page.get_image_info(xrefs=True) or ():
        pw, ph, bb = int(info.get("width") or 0), int(info.get("height") or 0), info.get("bbox")
        if pw < MIN_RASTER_DIM_PX or ph < MIN_RASTER_DIM_PX or not bb or len(bb) != 4: continue
        x0, y0, x1, y1 = (float(c) for c in bb); bw, bh = abs(x1 - x0), abs(y1 - y0)
        if bw <= 0 or bh <= 0: continue
        dx, dy = pw / (bw / PT_PER_INCH), ph / (bh / PT_PER_INCH); eff = min(dx, dy)
        rbb = (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        if eff < LOW_IMAGE_DPI_THRESHOLD and (info.get("xref"), rbb) not in seen:
            seen.add((info.get("xref"), rbb)); out.append({"xref": info.get("xref"), "width_px": pw, "height_px": ph, "bbox_pt": list(rbb), "dpi_x": round(dx, 1), "dpi_y": round(dy, 1), "effective_dpi": round(eff, 1)})
    return out


def _mkf(code: str, sev: str, page: int | None, msg: str, *, strict: bool = False) -> dict[str, Any]:
    return {"code": code, "severity": ("error" if strict and sev == "warning" else sev), "page": page, "message": msg}


def _save_png(img: Any, p: Path) -> None:
    try: img.save(p, format="PNG")
    finally: img.close()


def _render_chunk(pdf_str: str, pages_str: str, pnums: list[int], dpi: int, min_m: float, strict: bool, req_s14: bool) -> list[dict[str, Any]]:
    pymupdf, (Image, _, _), pdir = _load_pymupdf(), _load_pillow(), Path(pages_str)
    mat, recs, futs = pymupdf.Matrix(dpi / PT_PER_INCH, dpi / PT_PER_INCH), [], deque()
    with pymupdf.open(pdf_str) as doc, ThreadPoolExecutor(max_workers=min(4, max(1, len(pnums)))) as io_pool:
        try:
            for pno in pnums:
                page = doc[pno - 1]; pix = page.get_pixmap(matrix=mat, alpha=False)
                wpx, hpx = int(pix.width), int(pix.height)
                wmm, hmm = round(float(page.rect.width) * MM_PER_INCH / PT_PER_INCH, 2), round(float(page.rect.height) * MM_PER_INCH / PT_PER_INCH, 2)
                png = (pdir / f"page_{pno:03d}.png").resolve()
                img = Image.frombytes("RGB", (wpx, hpx), pix.samples)
                try:
                    gray = img.convert("L")
                    try:
                        ink = round(_dark_px(gray) / max(1, wpx * hpx), 6)
                        e4, _, _ = _measure_border_ink(gray, width_mm=wmm, height_mm=hmm, band_mm=EDGE_BAND_MM)
                        e2, e2_d, e2_s = _measure_border_ink(gray, width_mm=wmm, height_mm=hmm, band_mm=EXTREME_EDGE_BAND_MM)
                    finally: gray.close()
                except Exception:
                    img.close(); raise
                futs.append(io_pool.submit(_save_png, img, png))
                while len(futs) >= 8: futs.popleft().result()
                raw = page.get_text("text") or ""; tlen = len(re.sub(r"\s+", "", raw))
                tofu, gdet = _inspect_broken_glyphs(page, raw); m_hits = _inspect_markup(raw)
                pfonts = _inspect_page_fonts(doc, page)
                non_emb = [f["name"] for f in pfonts if not f["embedded"] and not f["standard_14"]]
                std14_un = [f["name"] for f in pfonts if not f["embedded"] and f["standard_14"]]
                intr, ldpis = _inspect_margins(page, width_mm=wmm, height_mm=hmm, min_margin_mm=min_m), _inspect_low_dpi(page)
                clipped = [s for s in ("top", "bottom", "left", "right") if s in e2_s and e2_s[s][1] >= EXTREME_EDGE_MIN_PIXELS and e2_s[s][0] > EXTREME_EDGE_SIDE_THRESHOLD]
                fnds: list[dict[str, Any]] = []
                if ink < BLANK_INK_RATIO_THRESHOLD and tlen < BLANK_TEXT_LENGTH_THRESHOLD: fnds.append(_mkf("BLANK_PAGE", "error", pno, f"Page {pno} appears blank (ink={ink:.6f}, text={tlen})."))
                if tofu: fnds.append(_mkf("MISSING_GLYPH_TOFU", "error", pno, f"Page {pno} contains {tofu} broken glyph marker(s)."))
                if e2_d >= EXTREME_EDGE_MIN_PIXELS and (e2 > EXTREME_EDGE_OVERALL_THRESHOLD or clipped): fnds.append(_mkf("MARGIN_CLIP_RISK", "error", pno, f"Page {pno} has dark ink within 2mm ({', '.join(clipped) or 'edge'}; ratio={e2:.5f})."))
                if intr:
                    worst = min(min((it["left_mm"] for it in intr if "left" in it["sides"]), default=999.0), min((it["right_mm"] for it in intr if "right" in it["sides"]), default=999.0))
                    fnds.append(_mkf("MARGIN_INTRUSION", "warning", pno, f"Page {pno} has {len(intr)} margin intrusion(s) (< {min_m:g}mm; min {worst:.1f}mm).", strict=strict))
                if sev := [h for h in m_hits if h["severity"] == "error"]: fnds.append(_mkf("UNRENDERED_MARKUP_OR_REF", "error", pno, f"Page {pno} broken ref/LaTeX leak: {', '.join(repr(h['snippet']) for h in sev[:5])}."))
                if mod := [h for h in m_hits if h["severity"] != "error"]: fnds.append(_mkf("UNRENDERED_MARKUP_OR_REF", "warning", pno, f"Page {pno} unrendered markup: {', '.join(repr(h['snippet']) for h in mod[:5])}.", strict=strict))
                if non_emb: fnds.append(_mkf("FONT_NOT_EMBEDDED", "warning", pno, f"Page {pno} non-embedded font(s): {', '.join(non_emb)}.", strict=strict))
                if req_s14 and std14_un: fnds.append(_mkf("STANDARD_14_FONT_NOT_EMBEDDED", "warning", pno, f"Page {pno} unembedded Standard-14 font(s): {', '.join(std14_un)}.", strict=strict))
                for li in ldpis: fnds.append(_mkf("LOW_IMAGE_DPI", "warning", pno, f"Page {pno} low-DPI raster ({li['width_px']}x{li['height_px']} px, {li['effective_dpi']:.1f} DPI).", strict=strict))
                st = "FAIL" if any(f["severity"] == "error" for f in fnds) else ("WARN" if fnds else "OK")
                recs.append({"page_number": pno, "png_path": str(png), "width_mm": wmm, "height_mm": hmm, "width_px": wpx, "height_px": hpx, "text_length": tlen, "ink_ratio": ink, "edge_ink_ratio": round(e4, 6), "extreme_edge_ink_ratio": round(e2, 6), "clipped_edges": clipped, "margin_intrusions": intr, "tofu_count": tofu, "broken_glyph_details": gdet, "unrendered_markup_hits": m_hits, "fonts": pfonts, "non_embedded_fonts": non_emb, "unembedded_standard_14_fonts": std14_un, "low_dpi_images": ldpis, "findings": fnds, "status": st})
            while futs: futs.popleft().result()
        except Exception:
            while futs:
                try: futs.popleft().result()
                except Exception: pass
            raise
    return recs


def render_pdf_pages(pdf_path: Path, output_dir: Path, *, dpi: int = 150, pages: Sequence[int] | None = None, min_margin_mm: float = DEFAULT_MIN_MARGIN_MM, strict: bool = False, require_embedded_standard_14: bool = False, workers: int | None = None) -> list[dict[str, Any]]:
    pf = Path(pdf_path)
    if not pf.is_file(): raise FileNotFoundError(f"PDF file not found: {pf}")
    if dpi <= 0 or not math.isfinite(min_margin_mm) or min_margin_mm < 0 or (workers is not None and workers <= 0): raise ValueError("Invalid dpi, min_margin_mm, or workers.")
    pymupdf = _load_pymupdf(); _load_pillow()
    pdir = Path(output_dir) / "pages"; pdir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pf) as doc:
        total = len(doc)
        if total == 0:
            if pages: raise ValueError("Cannot select pages from 0-page PDF.")
            return []
        sel = list(range(1, total + 1)) if pages is None else list(dict.fromkeys(int(p) for p in pages))
        if any(isinstance(p, bool) or p < 1 or p > total for p in (pages or ())): raise ValueError("Page out of range.")
    cpus = os.cpu_count() or 1
    psize = min(workers, len(sel)) if workers else (min(cpus, max(2, len(sel) // 8)) if len(sel) >= (60 if os.name == "nt" else 20) and cpus > 1 else 1)
    psize = min(psize, 61) if os.name == "nt" else psize
    if psize > 1:
        try:
            with ProcessPoolExecutor(max_workers=psize) as ex:
                by_p = {int(r["page_number"]): r for fut in [ex.submit(_render_chunk, str(pf), str(pdir), ch, dpi, float(min_margin_mm), strict, require_embedded_standard_14) for ch in [sel[i::psize] for i in range(psize)] if ch] for r in fut.result()}
            return [by_p[p] for p in sel]
        except Exception: pass
    return _render_chunk(str(pf), str(pdir), sel, dpi, float(min_margin_mm), strict, require_embedded_standard_14)


def build_contact_sheets(page_records: Sequence[Mapping[str, Any]], output_dir: Path, *, cols: int = 2, rows: int = 2, cell_max_width: int = 900) -> list[dict[str, Any]]:
    if cols < 1 or rows < 1 or cell_max_width < 64: raise ValueError("Invalid grid or cell_max_width.")
    if not page_records: return []
    Image, ImageDraw, ImageFont = _load_pillow()
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
    sdir = Path(output_dir) / "sheets"; sdir.mkdir(parents=True, exist_ok=True)
    hdr_h = max(30, min(44, cell_max_width // 18)); fsize = max(14, min(22, hdr_h - 16))
    try: font = ImageFont.load_default(size=fsize)
    except TypeError: font = ImageFont.load_default()
    meta = []
    for sidx, start in enumerate(range(0, len(page_records), cols * rows), 1):
        chunk, tiles = page_records[start : start + cols * rows], []
        try:
            for rec in chunk:
                with Image.open(Path(str(rec["png_path"]))) as src: rgb = src.convert("RGB")
                if rgb.width > cell_max_width:
                    ti = rgb.resize((cell_max_width, max(1, int(round(rgb.height * (cell_max_width / rgb.width))))), resample=resample); rgb.close()
                else: ti = rgb
                tiles.append((rec, ti))
            sw, sh = max(t.width for _, t in tiles), max(t.height for _, t in tiles)
            ac, ar, cw, ch = min(cols, len(chunk)), math.ceil(len(chunk) / cols), sw + 4, hdr_h + sh + 4
            canvas = Image.new("RGB", (48 + ac * cw + (ac - 1) * 20, 48 + ar * ch + (ar - 1) * 20), (229, 231, 235))
            try:
                draw = ImageDraw.Draw(canvas)
                for tidx, (rec, ti) in enumerate(tiles):
                    x0, y0 = 24 + (tidx % cols) * (cw + 20), 24 + (tidx // cols) * (ch + 20)
                    st = str(rec.get("status") or "OK").upper(); st = st if st in _STATUS_STYLE else ("OK" if st == "PASS" else "FAIL")
                    bg, fc = _STATUS_STYLE[st]
                    draw.rectangle((x0, y0, x0 + cw - 1, y0 + ch - 1), fill=(255, 255, 255), outline=fc, width=2)
                    draw.rectangle((x0 + 2, y0 + 2, x0 + cw - 3, y0 + 1 + hdr_h), fill=bg)
                    codes = list(dict.fromkeys(str(f["code"]) for f in (rec.get("findings") or ()) if isinstance(f, Mapping) and f.get("code")))
                    draw.text((x0 + 14, y0 + 2 + max(4, (hdr_h - fsize) // 2 - 1)), (f"Page {int(rec['page_number'])}  [{st}]" + (f"  {' | '.join(codes[:2])}" if codes else ""))[:48], fill=(255, 255, 255), font=font)
                    px, py = x0 + 2 + (sw - ti.width) // 2, y0 + 2 + hdr_h + (sh - ti.height) // 2
                    canvas.paste(ti, (px, py)); draw.rectangle((px, py, px + ti.width - 1, py + ti.height - 1), outline=(148, 163, 184), width=1)
                sp = (sdir / f"sheet_{sidx:02d}_p{int(chunk[0]['page_number']):02d}-p{int(chunk[-1]['page_number']):02d}.png").resolve()
                canvas.save(sp, format="PNG")
                meta.append({"path": str(sp), "pages": [int(r["page_number"]) for r in chunk], "width_px": int(canvas.width), "height_px": int(canvas.height), "sha256": _core_file_hash(sp)})
            finally: canvas.close()
        finally:
            for _, ti in tiles: ti.close()
    return meta


def _summarize_fonts(recs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    agg: dict[tuple[str, str, bool, bool], dict[str, Any]] = {}
    for rec in recs:
        pno = int(rec["page_number"])
        for f in rec.get("fonts") or ():
            if not isinstance(f, Mapping): continue
            k = (str(f.get("name") or ""), str(f.get("type") or ""), bool(f.get("embedded")), bool(f.get("standard_14")))
            b = agg.setdefault(k, {"name": k[0], "type": k[1], "ext": str(f.get("ext") or "n/a"), "embedded": k[2], "standard_14": k[3], "pages": []})
            if pno not in b["pages"]: b["pages"].append(pno)
    fl = sorted(agg.values(), key=lambda i: (i["name"], i["type"]))
    ne, s14 = sorted({i["name"] for i in fl if not i["embedded"] and not i["standard_14"]}), sorted({i["name"] for i in fl if i["standard_14"] and not i["embedded"]})
    return {"total_fonts": len(fl), "embedded_count": sum(1 for i in fl if i["embedded"]), "standard_14_count": len(s14), "non_embedded_count": len(ne), "non_embedded_fonts": ne, "standard_14_fonts": s14, "fonts": fl}


def audit_pdf_visual(
    pdf_path: Path, output_dir: Path, *, dpi: int = 150, cols: int = 2, rows: int = 2, max_pages: int | None = None,
    max_body_pages: int | None = None, pages: Sequence[int] | None = None, min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    strict: bool = False, truncate_at_max_pages: bool = False, require_embedded_standard_14: bool = False, workers: int | None = None,
) -> dict[str, Any]:
    pf = Path(pdf_path)
    if not pf.is_file(): raise FileNotFoundError(f"PDF file not found: {pf}")
    if (max_pages is not None and max_pages <= 0) or (max_body_pages is not None and max_body_pages <= 0) or not math.isfinite(min_margin_mm) or min_margin_mm < 0:
        raise ValueError("Invalid page limit or min_margin_mm.")
    out_dir = Path(output_dir); out_dir.mkdir(parents=True, exist_ok=True)
    pdf_sha = _core_file_hash(pf)
    with _load_pymupdf().open(pf) as doc:
        pcount, ptexts = len(doc), [(doc[i].get_text("text") or "") for i in range(len(doc))]
    ps = _analyze_pdf_page_structure(ptexts, assume_page1_front_matter=False)
    fm_pages, app_start, body_count = ps["front_matter_pages"], ps["appendix_start_page"], ps["body_pages"]
    trunc = bool(truncate_at_max_pages and pages is None and max_pages is not None and pcount > max_pages)
    recs = render_pdf_pages(pf, out_dir, dpi=dpi, pages=list(range(1, max_pages + 1)) if trunc and max_pages else pages, min_margin_mm=float(min_margin_mm), strict=strict, require_embedded_standard_14=bool(require_embedded_standard_14), workers=workers)
    sheets = build_contact_sheets(recs, out_dir, cols=cols, rows=rows)
    findings = ([_mkf("EMPTY_PDF", "error", None, "PDF contains 0 pages.")] if pcount == 0 else []) + [f for r in recs for f in r["findings"]]
    if max_pages is not None and pcount > max_pages: findings.append(_mkf("PAGE_LIMIT_EXCEEDED", "error", None, f"PDF has {pcount} pages, exceeding max_pages={max_pages}."))
    if max_body_pages is not None and body_count > max_body_pages:
        findings.append(_mkf("BODY_PAGE_LIMIT_EXCEEDED", "error", None, f"PDF main body has {body_count} page(s), exceeding max_body_pages={max_body_pages} (total={pcount}, front_matter={fm_pages}" + (f", appendix_start=p.{app_start}" if app_start else "") + ")."))
    ec, wc = sum(1 for f in findings if f["severity"] == "error"), sum(1 for f in findings if f["severity"] == "warning")
    status = "FAIL" if (ec > 0 or (strict and wc > 0)) else ("WARN" if wc > 0 else "PASS")
    rpath = (out_dir / "visual-audit-report.json").resolve()
    report = {
        "schema_version": SCHEMA_VERSION, "pdf_path": str(pf.resolve()), "pdf_sha256": pdf_sha, "page_count": pcount,
        "audited_pages": [int(r["page_number"]) for r in recs], "dpi": dpi, "grid": {"cols": cols, "rows": rows},
        "max_pages": max_pages, "max_body_pages": max_body_pages, "body_page_count": body_count,
        "appendix_start_page": app_start, "front_matter_pages": fm_pages, "min_margin_mm": float(min_margin_mm),
        "strict": bool(strict), "require_embedded_standard_14": bool(require_embedded_standard_14), "truncate_at_max_pages": bool(truncate_at_max_pages),
        "status": status, "summary": {"error_count": ec, "warning_count": wc, "contact_sheet_count": len(sheets), "render_truncated": trunc, "skipped_pages_count": (pcount - max_pages) if trunc and max_pages else 0},
        "font_audit": _summarize_fonts(recs), "findings": findings, "pages": recs, "contact_sheets": sheets,
        "vision_review_checklist": list(_VISION_CHECKLIST), "report_path": str(rpath),
    }
    rpath.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


run_visual_audit = audit_pdf_visual


def _parse_pages_spec(spec: str) -> list[int]:
    out: list[int] = []
    for tok in (p.strip() for p in spec.split(",") if p.strip()):
        if "-" in tok:
            a, b = (int(x.strip()) for x in tok.split("-", 1))
            if a < 1 or b < a: raise ValueError(f"Invalid page range '{tok}'.")
            out.extend(range(a, b + 1))
        else:
            if (v := int(tok)) < 1: raise ValueError(f"Invalid page '{tok}'.")
            out.append(v)
    if not out: raise ValueError("Empty --pages spec.")
    return out


def main(argv: Sequence[str] | None = None, *, default_json: bool = False, workflow: str | None = None) -> int:
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception: pass
    p = argparse.ArgumentParser(prog="qimen paper visual-audit")
    p.add_argument("pdf", nargs="?", type=Path, default=None); p.add_argument("--pdf", dest="pdf_opt", type=Path, default=None)
    p.add_argument("--output-dir", "--out", dest="output_dir", type=Path, default=None); p.add_argument("--dpi", type=int, default=150)
    p.add_argument("--grid", default="2x2"); p.add_argument("--contest", default=None); p.add_argument("--contest-config", type=Path, default=None)
    p.add_argument("--max-pages", type=int, default=None); p.add_argument("--max-body-pages", type=int, default=None)
    p.add_argument("--truncate-at-max-pages", action="store_true"); p.add_argument("--min-margin-mm", type=float, default=DEFAULT_MIN_MARGIN_MM)
    p.add_argument("--strict", action="store_true"); p.add_argument("--require-embedded-fonts", action="store_true", dest="req_s14")
    p.add_argument("--pages", default=None); p.add_argument("--workers", type=int, default=None)
    p.add_argument("--html", nargs="?", const="__AUTO__", default=None); p.add_argument("--json", action="store_true", dest="emit_json")
    try: args = p.parse_args(argv)
    except SystemExit as exc: return exc.code if isinstance(exc.code, int) else 2
    if args.pdf and args.pdf_opt and args.pdf.resolve() != args.pdf_opt.resolve():
        print("[ERROR] Conflicting positional <pdf> and --pdf.", file=sys.stderr); return 2
    if (pdf_in := args.pdf_opt or args.pdf) is None:
        print("[ERROR] Missing input PDF path.", file=sys.stderr); return 2
    try:
        if not (gm := _GRID_RE.match(args.grid or "")) or int(gm.group(1)) < 1 or int(gm.group(2)) < 1:
            raise ValueError(f"Invalid --grid '{args.grid}'.")
        out_dir = args.output_dir or (pdf_in.parent / f"{pdf_in.stem}-visual-audit")
        prof = resolve_contest_profile(args.contest, project_root=pdf_in.parent, config_path=args.contest_config, max_body_pages=args.max_body_pages, max_total_pages=args.max_pages) if (args.contest or args.contest_config) else None
        report = audit_pdf_visual(
            pdf_in, out_dir, dpi=args.dpi, cols=int(gm.group(1)), rows=int(gm.group(2)),
            max_pages=args.max_pages if args.max_pages is not None else (prof.default_max_total_pages if prof else None),
            max_body_pages=args.max_body_pages if args.max_body_pages is not None else (prof.default_max_body_pages if prof else None),
            pages=_parse_pages_spec(args.pages) if args.pages else None, min_margin_mm=args.min_margin_mm, strict=bool(args.strict),
            truncate_at_max_pages=bool(args.truncate_at_max_pages), require_embedded_standard_14=bool(args.req_s14), workers=args.workers,
        )
        if workflow: report["workflow"] = workflow
        if args.html is not None:
            from .report_renderer import build_dashboard_from_visual_report, write_html_report
            ht = (out_dir / "qimen-report.html") if args.html == "__AUTO__" else Path(args.html)
            report["html_report_path"] = str(write_html_report(build_dashboard_from_visual_report(report), ht, allowed_preview_roots=(out_dir.resolve(),)))
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr); return 2
    if args.emit_json or default_json:
        try: print(json.dumps(report, ensure_ascii=False, indent=2))
        except UnicodeEncodeError: print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        s = report["summary"]
        print(f"[{report['status']}] {Path(report['pdf_path']).name}: {report['page_count']} page(s), {s['contact_sheet_count']} sheet(s), {s['error_count']} error(s), {s['warning_count']} warning(s)")
        for f in report["findings"]:
            print(f"  - [{f['severity'].upper()}] {f['code']} ({'p.' + str(f['page']) if f['page'] else 'doc'}): {f['message']}")
        print(f"Report: {report['report_path']}")
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
