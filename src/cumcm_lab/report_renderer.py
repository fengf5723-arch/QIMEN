"""Zero-CDN single-file interactive HTML audit dashboard renderer for QIMEN."""

from __future__ import annotations

import base64
import html
import io
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from .core.optional_deps import load_pillow

_PT_PER_MM = 72.0 / 25.4


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"


def encode_page_preview_data_uri(
    image_path: Path,
    *,
    max_width: int = 920,
    jpeg_quality: int = 82,
    allowed_roots: tuple[Path, ...] | None = None,
) -> str | None:
    """Return a compact inline data URI for a verified rendered page image within ``allowed_roots``."""
    try:
        src = Path(image_path).resolve()
    except OSError:
        return None
    if not src.is_file():
        return None
    if allowed_roots is not None:
        if not any(src.is_relative_to(root.resolve()) for root in allowed_roots):
            return None
    loaded = load_pillow(required=False)
    if loaded is not None:
        Image, _, _ = loaded
        try:
            with Image.open(src) as img:
                rgb = img.convert("RGB")
                if max_width > 0 and rgb.width > max_width:
                    new_h = max(1, int(round(rgb.height * (max_width / rgb.width))))
                    resample = getattr(Image, "Resampling", Image).LANCZOS
                    rgb = rgb.resize((max_width, new_h), resample=resample)
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                return f"data:image/jpeg;base64,{encoded}"
        except Exception:
            # Never fall back to raw read_bytes when Pillow rejects a non-image/corrupt file.
            return None
    try:
        with src.open("rb") as fh:
            head = fh.read(12)
            if head.startswith(_PNG_MAGIC):
                mime = "image/png"
            elif head.startswith(_JPEG_MAGIC):
                mime = "image/jpeg"
            else:
                return None
            raw = head + fh.read()
    except OSError:
        return None
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _sanitize_json_value(obj: Any) -> Any:
    """Recursively replace non-finite floats with ``None`` for strict RFC-8259 JSON."""
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Mapping):
        return {k: _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_value(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_sanitize_json_value(v) for v in obj)
    return obj


def _safe_json_for_script(payload: Any) -> str:
    """Serialize RFC-8259-valid JSON safely for embedding inside a ``<script>`` tag."""
    text = json.dumps(
        _sanitize_json_value(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _derive_preview_roots(
    data: Mapping[str, Any],
    visual: Mapping[str, Any],
    *,
    explicit_roots: Sequence[Path] | None = None,
) -> tuple[Path, ...] | None:
    if explicit_roots is not None:
        return tuple(Path(r).resolve() for r in explicit_roots)
    report_scope: Path | None = None
    report_raw = visual.get("report_path")
    if isinstance(report_raw, str) and report_raw.strip():
        try:
            report_dir = Path(report_raw).resolve().parent
            pages_dir = report_dir / "pages"
            report_scope = pages_dir if pages_dir.is_dir() else report_dir
        except OSError:
            report_scope = None
    proj_raw = data.get("project_root")
    if isinstance(proj_raw, str) and proj_raw.strip():
        proj = Path(proj_raw).resolve()
        if report_scope is not None and report_scope.is_relative_to(proj):
            return (report_scope,)
        return (proj,)
    return (report_scope,) if report_scope is not None else None


def _safe_mm_dimension(value: Any, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed) or parsed <= 0:
        return default
    return parsed


def _prepare_client_payload(
    data: Mapping[str, Any],
    *,
    embed_images: bool,
    max_page_width: int,
    allowed_preview_roots: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Build a self-contained JSON payload for the browser UI."""
    payload = dict(data)
    visual = data.get("visual_audit")
    prepared_pages: list[dict[str, Any]] = []
    if isinstance(visual, Mapping):
        allowed_roots = _derive_preview_roots(
            data,
            visual,
            explicit_roots=allowed_preview_roots,
        )
        for raw_page in visual.get("pages") or ():
            if not isinstance(raw_page, Mapping):
                continue
            page = dict(raw_page)
            png_raw = page.get("png_path")
            if embed_images and isinstance(png_raw, str) and png_raw:
                data_uri = encode_page_preview_data_uri(
                    Path(png_raw),
                    max_width=max_page_width,
                    allowed_roots=allowed_roots,
                )
                if data_uri:
                    page["preview_uri"] = data_uri
            elif isinstance(png_raw, str) and png_raw and "preview_uri" not in page:
                try:
                    resolved_png = Path(png_raw).resolve()
                    if allowed_roots is None or any(resolved_png.is_relative_to(r) for r in allowed_roots):
                        page["preview_uri"] = resolved_png.as_uri()
                except (OSError, ValueError):
                    pass
            width_mm = _safe_mm_dimension(page.get("width_mm"), 210.0)
            height_mm = _safe_mm_dimension(page.get("height_mm"), 297.0)
            page["width_pt"] = round(width_mm * _PT_PER_MM, 2)
            page["height_pt"] = round(height_mm * _PT_PER_MM, 2)
            prepared_pages.append(page)
        visual_copy = dict(visual)
        visual_copy["pages"] = prepared_pages
        payload["visual_audit"] = visual_copy
    return payload


_CSS = """
:root {
  --bg: #f6f8fb;
  --surface: #ffffff;
  --surface-2: #f1f5f9;
  --ink: #0f172a;
  --ink-muted: #475569;
  --ink-subtle: #64748b;
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --accent: #4f46e5;
  --accent-soft: #eef2ff;
  --pass: #059669;
  --pass-bg: #ecfdf5;
  --pass-border: #a7f3d0;
  --warn: #d97706;
  --warn-bg: #fffbeb;
  --warn-border: #fde68a;
  --fail: #dc2626;
  --fail-bg: #fef2f2;
  --fail-border: #fecaca;
  --shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 8px 24px rgba(15, 23, 42, 0.04);
  --radius: 14px;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  --sans: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", Roboto, sans-serif;
}
[data-theme="dark"] {
  --bg: #0b1120;
  --surface: #111827;
  --surface-2: #1e293b;
  --ink: #f8fafc;
  --ink-muted: #cbd5e1;
  --ink-subtle: #94a3b8;
  --border: #1f2937;
  --border-strong: #334155;
  --accent: #818cf8;
  --accent-soft: rgba(99, 102, 241, 0.16);
  --pass: #34d399;
  --pass-bg: rgba(16, 185, 129, 0.14);
  --pass-border: rgba(52, 211, 153, 0.35);
  --warn: #fbbf24;
  --warn-bg: rgba(245, 158, 11, 0.14);
  --warn-border: rgba(251, 191, 36, 0.35);
  --fail: #f87171;
  --fail-bg: rgba(239, 68, 68, 0.15);
  --fail-border: rgba(248, 113, 113, 0.35);
  --shadow: 0 1px 3px rgba(0, 0, 0, 0.35), 0 12px 28px rgba(0, 0, 0, 0.25);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: var(--sans);
  background: var(--bg);
  color: var(--ink);
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
.shell {
  max-width: 1480px;
  margin: 0 auto;
  padding: 20px 24px 48px;
}
.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 18px 22px;
  box-shadow: var(--shadow);
}
.brand-row {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}
.logo-mark {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: linear-gradient(135deg, #0ea5e9 0%, #4f46e5 100%);
  color: #fff;
  font-weight: 800;
  font-size: 19px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
  letter-spacing: -0.02em;
}
.title-block h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.title-meta {
  font-size: 13px;
  color: var(--ink-subtle);
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 2px;
}
.verdict-area {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.verdict-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  border-radius: 999px;
  font-weight: 700;
  font-size: 14px;
  border: 1px solid transparent;
}
.verdict-PASS { background: var(--pass-bg); color: var(--pass); border-color: var(--pass-border); }
.verdict-WARN { background: var(--warn-bg); color: var(--warn); border-color: var(--warn-border); }
.verdict-FAIL { background: var(--fail-bg); color: var(--fail); border-color: var(--fail-border); }
.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: currentColor;
}
.btn {
  appearance: none;
  background: var(--surface-2);
  color: var(--ink);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 7px 12px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, transform 0.1s;
}
.btn:hover { border-color: var(--border-strong); background: var(--accent-soft); color: var(--accent); }
.btn.active { background: var(--accent); color: #fff; border-color: var(--accent); }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-top: 16px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px 18px;
  box-shadow: var(--shadow);
}
.kpi-label { font-size: 12px; font-weight: 600; color: var(--ink-subtle); text-transform: uppercase; letter-spacing: 0.04em; }
.kpi-value { font-size: 26px; font-weight: 800; margin: 6px 0 4px; letter-spacing: -0.02em; }
.kpi-sub { font-size: 13px; color: var(--ink-muted); }
.status-bar {
  display: flex;
  height: 6px;
  border-radius: 999px;
  overflow: hidden;
  background: var(--surface-2);
  margin-top: 8px;
}
.seg-ok { background: var(--pass); }
.seg-warn { background: var(--warn); }
.seg-fail { background: var(--fail); }
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(360px, 1fr);
  gap: 18px;
  margin-top: 18px;
  align-items: start;
}
.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  overflow: hidden;
}
.panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}
.panel-title { font-size: 15px; font-weight: 700; margin: 0; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.stage-wrap {
  padding: 16px 18px;
  background: var(--surface-2);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.page-canvas-box {
  position: relative;
  display: inline-block;
  max-width: 100%;
  background: #ffffff;
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 8px 30px rgba(15, 23, 42, 0.14);
  border: 1px solid var(--border-strong);
  transition: box-shadow 0.2s;
}
.page-canvas-box.flash {
  box-shadow: 0 0 0 4px var(--accent), 0 10px 30px rgba(79, 70, 229, 0.32);
}
.page-canvas-box img {
  display: block;
  max-width: 100%;
  max-height: 540px;
  width: auto;
  height: auto;
}
.page-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.page-overlay.hidden { display: none; }
.page-overlay rect.hit-box { pointer-events: auto; cursor: help; }
.page-meta-ribbon {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: var(--ink-muted);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 9px 12px;
}
.filmstrip {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding: 12px 18px 16px;
  border-top: 1px solid var(--border);
  background: var(--surface);
}
.thumb {
  flex: 0 0 86px;
  border: 2px solid var(--border);
  border-radius: 8px;
  background: var(--surface-2);
  padding: 5px;
  cursor: pointer;
  text-align: center;
  transition: border-color 0.15s, transform 0.1s;
}
.thumb:hover { transform: translateY(-2px); border-color: var(--accent); }
.thumb.selected { border-color: var(--accent); background: var(--accent-soft); }
.thumb img { width: 100%; height: 96px; object-fit: cover; border-radius: 4px; background: #fff; display: block; }
.thumb-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 5px; font-size: 11px; font-weight: 700; }
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  border: 1px solid transparent;
}
.badge-OK, .badge-PASS { background: var(--pass-bg); color: var(--pass); border-color: var(--pass-border); }
.badge-WARN, .badge-warning { background: var(--warn-bg); color: var(--warn); border-color: var(--warn-border); }
.badge-FAIL, .badge-error { background: var(--fail-bg); color: var(--fail); border-color: var(--fail-border); }
.badge-info { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.tabs {
  display: flex;
  gap: 4px;
  padding: 10px 14px 0;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
  overflow-x: auto;
}
.tab-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ink-subtle);
  font-size: 13.5px;
  font-weight: 700;
  padding: 9px 12px 11px;
  border-bottom: 2px solid transparent;
  cursor: pointer;
  white-space: nowrap;
}
.tab-btn:hover { color: var(--ink); }
.tab-btn.active { color: var(--accent); border-bottom-color: var(--accent); }
.tab-body { padding: 14px 16px 18px; max-height: 820px; overflow-y: auto; }
.search-row { display: flex; gap: 8px; margin-bottom: 12px; }
.search-input {
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--ink);
  font-size: 13px;
}
.search-input:focus { outline: 2px solid var(--accent); border-color: transparent; }
.card-list { display: flex; flex-direction: column; gap: 10px; }
.finding-card {
  border: 1px solid var(--border);
  border-left: 4px solid var(--border-strong);
  border-radius: 10px;
  padding: 11px 13px;
  background: var(--surface);
  transition: border-color 0.15s, background 0.15s;
}
.finding-card.sev-error { border-left-color: var(--fail); }
.finding-card.sev-warning { border-left-color: var(--warn); }
.finding-card.clickable { cursor: pointer; }
.finding-card.clickable:hover { background: var(--surface-2); }
.finding-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.finding-code { font-family: var(--mono); font-size: 12px; font-weight: 700; }
.finding-msg { margin: 6px 0 0; font-size: 13px; color: var(--ink-muted); word-break: break-word; }
.ledger-item {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 11px 13px;
  background: var(--surface);
}
.ledger-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.path-mono { font-family: var(--mono); font-size: 12.5px; font-weight: 700; word-break: break-all; }
.hash-pill {
  font-family: var(--mono);
  font-size: 11.5px;
  color: var(--ink-subtle);
  background: var(--surface-2);
  padding: 2px 7px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid var(--border);
}
.hash-pill:hover { color: var(--accent); border-color: var(--accent); }
.mini-table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; }
.mini-table th, .mini-table td { text-align: left; padding: 5px 8px; border-bottom: 1px solid var(--border); }
.mini-table th { color: var(--ink-subtle); font-weight: 600; background: var(--surface-2); }
.empty-box {
  text-align: center;
  padding: 36px 18px;
  color: var(--ink-subtle);
  font-size: 13.5px;
  border: 1px dashed var(--border-strong);
  border-radius: 12px;
}
.page-findings-box { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.footer-note { margin-top: 22px; text-align: center; font-size: 12px; color: var(--ink-subtle); }
@media (max-width: 1040px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .workspace { grid-template-columns: 1fr; }
}
@media (max-width: 560px) {
  .kpi-grid { grid-template-columns: 1fr; }
  .shell { padding: 12px; }
}
@media print {
  .btn, .toolbar, .filmstrip, .search-row { display: none !important; }
  .workspace { grid-template-columns: 1fr; }
  .tab-body { max-height: none; overflow: visible; }
}
"""

_JS = r"""
(function () {
  const rawEl = document.getElementById("qimen-report-data");
  const DATA = JSON.parse(rawEl ? rawEl.textContent : "{}");
  const visual = DATA.visual_audit || null;
  const pages = (visual && Array.isArray(visual.pages)) ? visual.pages : [];
  const findings = Array.isArray(DATA.findings) ? DATA.findings : [];
  const sidecar = DATA.sidecar || null;
  const delivery = DATA.delivery || null;
  const figAudit = DATA.figure_audit || null;
  const paperCheck = DATA.paper_check || null;

  const firstIssuePage = pages.find((p) => p.status && p.status !== "OK");
  let currentPageNum = firstIssuePage ? firstIssuePage.page_number : (pages.length ? pages[0].page_number : null);
  let pageFilter = "ALL";
  let showOverlay = true;
  let activeTab = "findings";
  let findingSeverity = "ALL";
  let findingQuery = "";
  let ledgerQuery = "";

  const $ = (id) => document.getElementById(id);
  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (k === "className") node.className = v;
        else if (k === "title") node.title = v;
        else node.setAttribute(k, v);
      }
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function svgEl(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    }
    return node;
  }
  function clear(node) { while (node && node.firstChild) node.removeChild(node.firstChild); }

  function filteredPages() {
    if (pageFilter === "ISSUES") return pages.filter((p) => p.status !== "OK");
    if (pageFilter === "OK") return pages.filter((p) => p.status === "OK");
    return pages;
  }

  function renderPageInspector(flash) {
    const stage = $("page-stage");
    clear(stage);
    if (!pages.length) {
      stage.appendChild(el("div", { className: "empty-box" }, "本次报告未包含 PDF 逐页视觉扫描结果（使用 qimen report --run --pdf <paper.pdf> 可一键生成）。"));
      return;
    }
    const visible = filteredPages();
    if (!visible.length) {
      stage.appendChild(el("div", { className: "empty-box" }, "当前筛选条件下无匹配页面。"));
      return;
    }
    let page = visible.find((p) => p.page_number === currentPageNum);
    if (!page) {
      page = visible[0];
      currentPageNum = page.page_number;
    }

    const canvasBox = el("div", { className: "page-canvas-box" + (flash ? " flash" : "") });
    if (page.preview_uri) {
      const img = el("img", { src: page.preview_uri, alt: "Page " + page.page_number });
      canvasBox.appendChild(img);
    } else {
      canvasBox.appendChild(el("div", { className: "empty-box" }, "未嵌入第 " + page.page_number + " 页预览图"));
    }

    const wPt = page.width_pt || 595.28;
    const hPt = page.height_pt || 841.89;
    const minMarginMm = (visual && typeof visual.min_margin_mm === "number") ? visual.min_margin_mm : 12.0;
    const marginPt = minMarginMm * (72.0 / 25.4);
    const svg = svgEl("svg", {
      class: "page-overlay" + (showOverlay ? "" : " hidden"),
      viewBox: "0 0 " + wPt + " " + hPt,
      preserveAspectRatio: "none"
    });

    if (minMarginMm > 0) {
      svg.appendChild(svgEl("line", { x1: marginPt, y1: 0, x2: marginPt, y2: hPt, stroke: "#4f46e5", "stroke-width": 1.2, "stroke-dasharray": "5,4", opacity: 0.55 }));
      svg.appendChild(svgEl("line", { x1: wPt - marginPt, y1: 0, x2: wPt - marginPt, y2: hPt, stroke: "#4f46e5", "stroke-width": 1.2, "stroke-dasharray": "5,4", opacity: 0.55 }));
    }

    const clipped = Array.isArray(page.clipped_edges) ? page.clipped_edges : [];
    const strip = 8;
    clipped.forEach((side) => {
      const coords = side === "top" ? [0, 0, wPt, strip]
        : side === "bottom" ? [0, hPt - strip, wPt, strip]
        : side === "left" ? [0, 0, strip, hPt]
        : [wPt - strip, 0, strip, hPt];
      const r = svgEl("rect", {
        class: "hit-box",
        x: coords[0], y: coords[1], width: coords[2], height: coords[3],
        fill: "rgba(220,38,38,0.45)", stroke: "#dc2626", "stroke-width": 1.5
      });
      const t = svgEl("title");
      t.textContent = "贴边截断风险 (" + side + ")";
      r.appendChild(t);
      svg.appendChild(r);
    });

    const intrusions = Array.isArray(page.margin_intrusions) ? page.margin_intrusions : [];
    intrusions.forEach((item) => {
      const b = item.bbox_pt;
      if (!Array.isArray(b) || b.length !== 4) return;
      const r = svgEl("rect", {
        class: "hit-box",
        x: Math.max(0, b[0]),
        y: Math.max(0, b[1]),
        width: Math.max(4, b[2] - b[0]),
        height: Math.max(4, b[3] - b[1]),
        fill: "rgba(220,38,38,0.18)",
        stroke: "#dc2626",
        "stroke-width": 2
      });
      const t = svgEl("title");
      t.textContent = "边距入侵 [" + (item.kind || "block") + "] " + (item.preview || "");
      r.appendChild(t);
      svg.appendChild(r);
    });

    canvasBox.appendChild(svg);
    stage.appendChild(canvasBox);

    const ribbon = el("div", { className: "page-meta-ribbon" });
    const leftMeta = el("div");
    leftMeta.appendChild(el("span", { className: "badge badge-" + (page.status || "OK") }, page.status || "OK"));
    const totalDocPages = (visual && typeof visual.page_count === "number" && visual.page_count > 0)
      ? Math.max(visual.page_count, pages.length)
      : pages.length;
    leftMeta.appendChild(document.createTextNode("  第 " + page.page_number + " / " + totalDocPages + " 页"));
    ribbon.appendChild(leftMeta);
    const statsText = (page.width_mm || "?") + "×" + (page.height_mm || "?") + "mm · 字符 " + (page.text_length || 0)
      + " · 墨水率 " + ((page.ink_ratio || 0) * 100).toFixed(2) + "% · 字体 " + ((page.fonts || []).length);
    ribbon.appendChild(el("div", null, statsText));
    stage.appendChild(ribbon);

    const pFindings = Array.isArray(page.findings) ? page.findings : [];
    if (pFindings.length) {
      const box = el("div", { className: "page-findings-box" });
      pFindings.forEach((f) => {
        const card = el("div", { className: "finding-card sev-" + (f.severity || "warning") });
        const top = el("div", { className: "finding-top" });
        top.appendChild(el("span", { className: "finding-code" }, f.code || "ISSUE"));
        top.appendChild(el("span", { className: "badge badge-" + (f.severity || "warning") }, (f.severity || "warn").toUpperCase()));
        card.appendChild(top);
        card.appendChild(el("p", { className: "finding-msg" }, f.message || ""));
        box.appendChild(card);
      });
      stage.appendChild(box);
    }

    if (flash) {
      setTimeout(() => canvasBox.classList.remove("flash"), 850);
    }
  }

  function renderFilmstrip() {
    const strip = $("filmstrip");
    clear(strip);
    const list = filteredPages();
    if (!list.length) {
      strip.appendChild(el("div", { className: "kpi-sub" }, "当前筛选下无页面。"));
      return;
    }
    list.forEach((page) => {
      const btn = el("button", {
        type: "button",
        className: "thumb" + (page.page_number === currentPageNum ? " selected" : "")
      });
      if (page.preview_uri) {
        btn.appendChild(el("img", { src: page.preview_uri, alt: "P" + page.page_number, loading: "lazy" }));
      }
      const foot = el("div", { className: "thumb-foot" });
      foot.appendChild(el("span", null, "P" + page.page_number));
      foot.appendChild(el("span", { className: "badge badge-" + (page.status || "OK") }, page.status || "OK"));
      btn.appendChild(foot);
      btn.addEventListener("click", () => {
        currentPageNum = page.page_number;
        renderPageInspector(false);
        renderFilmstrip();
      });
      strip.appendChild(btn);
    });
  }

  function jumpToPage(pageNum) {
    if (!pageNum) return;
    currentPageNum = pageNum;
    if (pageFilter !== "ALL") {
      const stillVisible = filteredPages().some((p) => p.page_number === pageNum);
      if (!stillVisible) {
        pageFilter = "ALL";
        updatePageFilterButtons();
      }
    }
    renderPageInspector(true);
    renderFilmstrip();
  }

  function renderFindingsTab(container) {
    const row = el("div", { className: "search-row" });
    const input = el("input", { className: "search-input", type: "search", placeholder: "搜索问题代码、页码或说明…" });
    input.value = findingQuery;
    input.addEventListener("input", () => { findingQuery = input.value.trim().toLowerCase(); renderFindingsList(listWrap); });
    row.appendChild(input);
    ["ALL", "error", "warning"].forEach((sev) => {
      const label = sev === "ALL" ? "全部" : (sev === "error" ? "阻断" : "警告");
      const b = el("button", { type: "button", className: "btn" + (findingSeverity === sev ? " active" : "") }, label);
      b.addEventListener("click", () => { findingSeverity = sev; renderRightTab(); });
      row.appendChild(b);
    });
    container.appendChild(row);
    const listWrap = el("div", { className: "card-list" });
    container.appendChild(listWrap);
    renderFindingsList(listWrap);
  }

  function renderFindingsList(listWrap) {
    clear(listWrap);
    const items = findings.filter((f) => {
      if (findingSeverity !== "ALL" && f.severity !== findingSeverity) return false;
      if (!findingQuery) return true;
      const hay = ((f.code || "") + " " + (f.message || "") + " " + (f.source || "") + " p." + (f.page || "")).toLowerCase();
      return hay.includes(findingQuery);
    });
    if (!items.length) {
      listWrap.appendChild(el("div", { className: "empty-box" }, findings.length ? "没有匹配的问题项。" : "全部检查通过，未发现异常项！"));
      return;
    }
    items.forEach((f) => {
      const hasPage = typeof f.page === "number" && pages.some((p) => p.page_number === f.page);
      const card = el("div", { className: "finding-card sev-" + (f.severity || "warning") + (hasPage ? " clickable" : "") });
      const top = el("div", { className: "finding-top" });
      const left = el("div");
      left.appendChild(el("span", { className: "finding-code" }, f.code || "ISSUE"));
      if (f.source) {
        left.appendChild(document.createTextNode(" "));
        left.appendChild(el("span", { className: "badge badge-info" }, f.source));
      }
      top.appendChild(left);
      const right = el("div");
      if (typeof f.page === "number") {
        right.appendChild(el("span", { className: "badge badge-info" }, "第 " + f.page + " 页 →"));
        right.appendChild(document.createTextNode(" "));
      }
      right.appendChild(el("span", { className: "badge badge-" + (f.severity || "warning") }, (f.severity || "warn").toUpperCase()));
      top.appendChild(right);
      card.appendChild(top);
      card.appendChild(el("p", { className: "finding-msg" }, f.message || ""));
      if (hasPage) {
        card.addEventListener("click", () => jumpToPage(f.page));
      }
      listWrap.appendChild(card);
    });
  }

  function renderLedgerTab(container) {
    if (!sidecar || !sidecar.present) {
      container.appendChild(el("div", { className: "empty-box" }, "未检测到 outputs/results-manifest.json 冻结数据账本（可先运行 qimen manifest collect --project <dir>）。"));
      return;
    }
    const row = el("div", { className: "search-row" });
    const input = el("input", { className: "search-input", type: "search", placeholder: "输入论文里的数字、列名或文件名快速溯源…" });
    input.value = ledgerQuery;
    input.addEventListener("input", () => { ledgerQuery = input.value.trim().toLowerCase(); renderLedgerItems(listWrap); });
    row.appendChild(input);
    container.appendChild(row);
    const listWrap = el("div", { className: "card-list" });
    container.appendChild(listWrap);
    renderLedgerItems(listWrap);
  }

  function renderLedgerItems(listWrap) {
    clear(listWrap);
    const tables = Array.isArray(sidecar.tables) ? sidecar.tables : [];
    const figures = Array.isArray(sidecar.figures) ? sidecar.figures : [];
    const scripts = Array.isArray(sidecar.scripts) ? sidecar.scripts : [];
    const all = [
      ...tables.map((t) => ({ kind: "TABLE", item: t })),
      ...figures.map((f) => ({ kind: "FIGURE", item: f })),
      ...scripts.map((s) => ({ kind: "SCRIPT", item: s }))
    ];
    const matched = all.filter(({ kind, item }) => {
      if (!ledgerQuery) return true;
      return (kind + " " + JSON.stringify(item)).toLowerCase().includes(ledgerQuery);
    });
    if (!matched.length) {
      listWrap.appendChild(el("div", { className: "empty-box" }, "没有匹配的账本记录。"));
      return;
    }
    matched.forEach(({ kind, item }) => {
      const box = el("div", { className: "ledger-item" });
      const head = el("div", { className: "ledger-head" });
      const left = el("div");
      left.appendChild(el("span", { className: "badge badge-info" }, kind));
      left.appendChild(document.createTextNode(" "));
      left.appendChild(el("span", { className: "path-mono" }, item.path || ""));
      head.appendChild(left);
      if (item.sha256) {
        const hp = el("button", { type: "button", className: "hash-pill", title: "点击复制完整 SHA-256" }, "SHA256 " + String(item.sha256).slice(0, 12));
        hp.addEventListener("click", () => {
          if (navigator.clipboard) navigator.clipboard.writeText(String(item.sha256));
          hp.textContent = "已复制 ✓";
          setTimeout(() => { hp.textContent = "SHA256 " + String(item.sha256).slice(0, 12); }, 1200);
        });
        head.appendChild(hp);
      }
      box.appendChild(head);

      const metaParts = [];
      if (typeof item.size_bytes === "number") metaParts.push((item.size_bytes / 1024).toFixed(1) + " KB");
      if (typeof item.row_count === "number") metaParts.push(item.row_count + " 行");
      if (item.encoding) metaParts.push("编码 " + item.encoding);
      if (item.non_finite_count > 0) metaParts.push("⚠ NaN/Inf=" + item.non_finite_count);
      if (item.ragged_row_count > 0) metaParts.push("⚠ 错列行=" + item.ragged_row_count);
      if (metaParts.length) box.appendChild(el("div", { className: "kpi-sub", style: "margin-top:4px;font-size:12px;" }, metaParts.join(" · ")));

      if (item.parse_error) {
        box.appendChild(el("div", { className: "badge badge-WARN", style: "margin-top:6px;display:block;border-radius:8px;padding:5px 8px;" }, "⚠ 解析失败: " + item.parse_error));
      }
      const warns = Array.isArray(item.data_quality_warnings) ? item.data_quality_warnings : [];
      warns.forEach((w) => {
        box.appendChild(el("div", { className: "badge badge-WARN", style: "margin-top:6px;display:block;border-radius:8px;padding:5px 8px;" }, "⚠ " + w));
      });

      const ns = item.numeric_summary;
      if (ns && typeof ns === "object" && Object.keys(ns).length) {
        const tbl = el("table", { className: "mini-table" });
        const thead = el("thead");
        const tr = el("tr");
        ["数值列", "有效数", "最小值", "最大值"].forEach((h) => tr.appendChild(el("th", null, h)));
        thead.appendChild(tr);
        tbl.appendChild(thead);
        const tbody = el("tbody");
        Object.entries(ns).forEach(([col, stats]) => {
          const r = el("tr");
          r.appendChild(el("td", { className: "path-mono" }, col));
          r.appendChild(el("td", null, stats.count));
          r.appendChild(el("td", { className: "path-mono" }, stats.min));
          r.appendChild(el("td", { className: "path-mono" }, stats.max));
          tbody.appendChild(r);
        });
        tbl.appendChild(tbody);
        box.appendChild(tbl);
      }
      listWrap.appendChild(box);
    });
  }

  function renderFontsFiguresTab(container) {
    const wrap = el("div", { className: "card-list" });
    const fontAudit = visual && visual.font_audit ? visual.font_audit : null;
    if (fontAudit && Array.isArray(fontAudit.fonts) && fontAudit.fonts.length) {
      const card = el("div", { className: "ledger-item" });
      card.appendChild(el("div", { className: "panel-title" }, "PDF 字体嵌入审查 (" + fontAudit.fonts.length + ")"));
      const tbl = el("table", { className: "mini-table" });
      const tr = el("tr");
      ["字体名", "类型", "嵌入状态", "页码"].forEach((h) => tr.appendChild(el("th", null, h)));
      const thead = el("thead"); thead.appendChild(tr); tbl.appendChild(thead);
      const tbody = el("tbody");
      fontAudit.fonts.forEach((f) => {
        const r = el("tr");
        r.appendChild(el("td", { className: "path-mono" }, f.name || ""));
        r.appendChild(el("td", null, f.type || ""));
        const statusCell = el("td");
        const badgeText = f.embedded ? "已嵌入" : (f.standard_14 ? "Standard-14" : "未嵌入");
        const badgeCls = f.embedded ? "badge-PASS" : (f.standard_14 ? "badge-WARN" : "badge-FAIL");
        statusCell.appendChild(el("span", { className: "badge " + badgeCls }, badgeText));
        r.appendChild(statusCell);
        r.appendChild(el("td", null, Array.isArray(f.pages) ? f.pages.join(", ") : ""));
        tbody.appendChild(r);
      });
      tbl.appendChild(tbody);
      card.appendChild(tbl);
      wrap.appendChild(card);
    }

    if (figAudit && Array.isArray(figAudit.figures) && figAudit.figures.length) {
      const card = el("div", { className: "ledger-item" });
      card.appendChild(el("div", { className: "panel-title" }, "科研图片质量体检 (" + figAudit.figures.length + ")"));
      const tbl = el("table", { className: "mini-table" });
      const tr = el("tr");
      ["图片路径", "分辨率 / DPI", "状态"].forEach((h) => tr.appendChild(el("th", null, h)));
      const thead = el("thead"); thead.appendChild(tr); tbl.appendChild(thead);
      const tbody = el("tbody");
      figAudit.figures.forEach((f) => {
        const r = el("tr");
        r.appendChild(el("td", { className: "path-mono" }, f.path || ""));
        const dpiVal = f.dpi ? (Array.isArray(f.dpi) ? f.dpi.map((v) => Math.round(v)).join("×") : Math.round(f.dpi)) : "-";
        const dimVal = (f.width && f.height) ? (f.width + "×" + f.height + "px") : (f.format || "");
        r.appendChild(el("td", null, dimVal + " / DPI " + dpiVal));
        const sc = el("td");
        sc.appendChild(el("span", { className: "badge badge-" + (f.status || "PASS") }, f.status || "PASS"));
        r.appendChild(sc);
        tbody.appendChild(r);
      });
      tbl.appendChild(tbody);
      card.appendChild(tbl);
      wrap.appendChild(card);
    }

    if (!wrap.childNodes.length) {
      wrap.appendChild(el("div", { className: "empty-box" }, "暂无字体或图片审计明细。"));
    }
    container.appendChild(wrap);
  }

  function renderDeliveryTab(container) {
    const wrap = el("div", { className: "card-list" });
    if (delivery) {
      const card = el("div", { className: "ledger-item" });
      const head = el("div", { className: "ledger-head" });
      head.appendChild(el("span", { className: "panel-title" }, "封卷交付产物"));
      head.appendChild(el("span", { className: "badge badge-" + (delivery.status || "PASS") }, delivery.status || "PASS"));
      card.appendChild(head);
      const delivs = Array.isArray(delivery.deliverables) ? delivery.deliverables : [];
      if (delivs.length) {
        const tbl = el("table", { className: "mini-table" });
        const tr = el("tr");
        ["角色", "文件名", "大小 / 页数", "SHA-256"].forEach((h) => tr.appendChild(el("th", null, h)));
        const thead = el("thead"); thead.appendChild(tr); tbl.appendChild(thead);
        const tbody = el("tbody");
        delivs.forEach((d) => {
          const r = el("tr");
          r.appendChild(el("td", null, d.role || ""));
          r.appendChild(el("td", { className: "path-mono" }, d.filename || ""));
          const info = ((d.size_bytes || 0) / 1024).toFixed(1) + " KB" + (d.page_count ? (" · " + d.page_count + " 页") : "");
          r.appendChild(el("td", null, info));
          r.appendChild(el("td", { className: "path-mono" }, String(d.sha256 || "").slice(0, 12)));
          tbody.appendChild(r);
        });
        tbl.appendChild(tbody);
        card.appendChild(tbl);
      }
      const excl = Array.isArray(delivery.excluded_files) ? delivery.excluded_files : [];
      card.appendChild(el("div", { className: "kpi-sub", style: "margin-top:10px;font-size:12px;" },
        "压缩包内文件: " + ((delivery.zip_contents || []).length) + " 个 · 已安全排除隐私/缓存文件: " + excl.length + " 个"));
      wrap.appendChild(card);
    }
    if (paperCheck && Array.isArray(paperCheck.checks)) {
      const card = el("div", { className: "ledger-item" });
      card.appendChild(el("div", { className: "panel-title" }, "LaTeX / 规范检查明细"));
      const tbl = el("table", { className: "mini-table" });
      const tbody = el("tbody");
      paperCheck.checks.forEach((c) => {
        const r = el("tr");
        r.appendChild(el("td", null, c.name || ""));
        const sc = el("td");
        const ok = c.status === "passed" || c.status === "PASS";
        sc.appendChild(el("span", { className: "badge " + (ok ? "badge-PASS" : "badge-FAIL") }, ok ? "PASS" : "FAIL"));
        r.appendChild(sc);
        r.appendChild(el("td", null, Array.isArray(c.errors) && c.errors.length ? c.errors.join("; ") : "—"));
        tbody.appendChild(r);
      });
      tbl.appendChild(tbody);
      card.appendChild(tbl);
      wrap.appendChild(card);
    }
    if (!wrap.childNodes.length) {
      wrap.appendChild(el("div", { className: "empty-box" }, "尚未检测到封卷清单（运行 qimen delivery pack 后自动汇入）。"));
    }
    container.appendChild(wrap);
  }

  function renderRightTab() {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tab") === activeTab);
    });
    const body = $("tab-body");
    clear(body);
    if (activeTab === "findings") renderFindingsTab(body);
    else if (activeTab === "ledger") renderLedgerTab(body);
    else if (activeTab === "fonts") renderFontsFiguresTab(body);
    else renderDeliveryTab(body);
  }

  function updatePageFilterButtons() {
    document.querySelectorAll("[data-page-filter]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-page-filter") === pageFilter);
    });
  }

  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.addEventListener("click", () => {
      activeTab = b.getAttribute("data-tab");
      renderRightTab();
    });
  });

  document.querySelectorAll("[data-page-filter]").forEach((b) => {
    b.addEventListener("click", () => {
      pageFilter = b.getAttribute("data-page-filter");
      updatePageFilterButtons();
      const list = filteredPages();
      if (list.length && !list.some((p) => p.page_number === currentPageNum)) {
        currentPageNum = list[0].page_number;
      }
      renderPageInspector(false);
      renderFilmstrip();
    });
  });

  const prevBtn = $("btn-prev-page");
  const nextBtn = $("btn-next-page");
  function stepPage(delta) {
    const list = filteredPages();
    if (!list.length) return;
    const idx = list.findIndex((p) => p.page_number === currentPageNum);
    const nextIdx = (idx + delta + list.length) % list.length;
    currentPageNum = list[nextIdx].page_number;
    renderPageInspector(false);
    renderFilmstrip();
  }
  if (prevBtn) prevBtn.addEventListener("click", () => stepPage(-1));
  if (nextBtn) nextBtn.addEventListener("click", () => stepPage(1));
  document.addEventListener("keydown", (e) => {
    if (document.activeElement && document.activeElement.tagName === "INPUT") return;
    if (e.key === "ArrowLeft") stepPage(-1);
    if (e.key === "ArrowRight") stepPage(1);
  });

  const overlayBtn = $("btn-toggle-overlay");
  if (overlayBtn) {
    overlayBtn.addEventListener("click", () => {
      showOverlay = !showOverlay;
      overlayBtn.classList.toggle("active", showOverlay);
      overlayBtn.textContent = showOverlay ? "标注框：开" : "标注框：关";
      const ov = document.querySelector(".page-overlay");
      if (ov) ov.classList.toggle("hidden", !showOverlay);
    });
  }

  const themeBtn = $("btn-theme");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
      themeBtn.textContent = isDark ? "深色模式" : "浅色模式";
    });
  }

  const printBtn = $("btn-print");
  if (printBtn) printBtn.addEventListener("click", () => window.print());

  renderPageInspector(false);
  renderFilmstrip();
  renderRightTab();
})();
"""


def render_html_report(
    data: Mapping[str, Any],
    *,
    embed_images: bool = True,
    max_page_width: int = 920,
    allowed_preview_roots: Sequence[Path] | None = None,
) -> str:
    """Render a self-contained, zero-CDN interactive QIMEN HTML audit dashboard."""
    payload = _prepare_client_payload(
        data,
        embed_images=embed_images,
        max_page_width=max_page_width,
        allowed_preview_roots=allowed_preview_roots,
    )
    status = str(payload.get("status") or "PASS").upper()
    if status not in {"PASS", "WARN", "FAIL"}:
        status = "WARN"
    if status != "FAIL" and payload.get("files_verified") and not payload.get("content_verified"):
        verdict_label = "文件检查通过，内容待核对 · VERIFY CONTENT"
    else:
        verdict_label = {
            "PASS": "可交卷 · READY" if payload.get("submission_ready") else "单项检查通过 · PASS",
            "WARN": "建议复核 · REVIEW",
            "FAIL": "已拦截 · BLOCKED",
        }[status]

    project_name = html.escape(str(payload.get("project_name") or "QIMEN Project"))
    raw_generated = str(payload.get("generated_at") or "")
    generated_clean = raw_generated.split(".", 1)[0].replace("T", " ")
    if raw_generated.endswith("+00:00") or raw_generated.endswith("Z"):
        generated_clean = generated_clean.replace("+00:00", "").rstrip("Z") + " UTC"
    generated_at = html.escape(generated_clean)
    pdf_name = html.escape(str(payload.get("pdf_name") or "未指定 PDF"))

    summary = payload.get("summary") or {}
    err_cnt = int(summary.get("error_count") or 0)
    warn_cnt = int(summary.get("warning_count") or 0)
    total_pages = int(summary.get("page_count") or 0)
    audited_pages = len((payload.get("visual_audit") or {}).get("pages") or ())
    all_filter_count = audited_pages or total_pages
    ok_pages = int(summary.get("ok_pages") or 0)
    warn_pages = int(summary.get("warn_pages") or 0)
    fail_pages = int(summary.get("fail_pages") or 0)
    issue_pages = warn_pages + fail_pages

    sidecar = payload.get("sidecar") or {}
    sc_tables = len(sidecar.get("tables") or ())
    sc_figs = len(sidecar.get("figures") or ())
    sc_scripts = len(sidecar.get("scripts") or ())
    sc_verified = sidecar.get("verified")
    if not sidecar.get("present"):
        sc_headline = "未启用"
        sc_sub = "运行 qimen manifest collect 可冻结防篡改指纹"
    elif sc_verified is True:
        sc_headline = f"{sc_tables + sc_figs + sc_scripts} 项已锁"
        sc_sub = f"表 {sc_tables} · 图 {sc_figs} · 脚本 {sc_scripts}（SHA-256 零漂移）"
    elif sc_verified is False:
        sc_headline = "发现漂移"
        sc_sub = f"改动 {len(sidecar.get('drifted') or ())} · 缺失 {len(sidecar.get('missing') or ())} · 新增 {len(sidecar.get('added') or ())}"
    else:
        sc_headline = f"{sc_tables + sc_figs + sc_scripts} 项已记"
        sc_sub = f"表 {sc_tables} · 图 {sc_figs} · 脚本 {sc_scripts}"
    if sidecar.get("present") and sc_tables == 0:
        sc_sub = f"{sc_sub}（未登记数据表，请人工核对正文数值）"

    delivery = payload.get("delivery") or {}
    if delivery:
        deliv_headline = str(delivery.get("status") or "PASS")
        deliv_sub = f"支撑包 {len(delivery.get('zip_contents') or ())} 项 · 排除 {len(delivery.get('excluded_files') or ())} 项"
    else:
        deliv_headline = "待封卷"
        deliv_sub = "运行 qimen delivery pack 生成正式提交包"

    denom = max(1, total_pages)
    ok_pct = round(ok_pages * 100.0 / denom, 1)
    warn_pct = round(warn_pages * 100.0 / denom, 1)
    fail_pct = round(fail_pages * 100.0 / denom, 1)

    safe_json = _safe_json_for_script(payload)
    findings_total = len(payload.get("findings") or ())

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>QIMEN 论文体检驾驶舱 · {project_name}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-row">
      <div class="logo-mark">奇</div>
      <div class="title-block">
        <h1>QIMEN 论文交卷体检驾驶舱 · {project_name}</h1>
        <div class="title-meta">
          <span>文档：{pdf_name}</span>
          <span>生成时间：{generated_at}</span>
          <span>离线单文件 · 零外链</span>
        </div>
      </div>
    </div>
    <div class="verdict-area">
      <div class="verdict-pill verdict-{status}"><span class="dot"></span><span>{verdict_label}</span></div>
      <button id="btn-theme" class="btn" type="button">深色模式</button>
      <button id="btn-print" class="btn" type="button">打印 / 导出 PDF</button>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">论文逐页体检</div>
      <div class="kpi-value">{total_pages} 页</div>
      <div class="kpi-sub">通过 {ok_pages} · 警告 {warn_pages} · 阻断 {fail_pages}</div>
      <div class="status-bar">
        <div class="seg-ok" style="width:{ok_pct}%"></div>
        <div class="seg-warn" style="width:{warn_pct}%"></div>
        <div class="seg-fail" style="width:{fail_pct}%"></div>
      </div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">问题拦截雷达</div>
      <div class="kpi-value">{err_cnt} 阻断 / {warn_cnt} 警告</div>
      <div class="kpi-sub">点击右侧问题项可直接定位到对应页码</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">数据账本（Sidecar）</div>
      <div class="kpi-value">{html.escape(sc_headline)}</div>
      <div class="kpi-sub">{html.escape(sc_sub)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">封卷交付状态</div>
      <div class="kpi-value">{html.escape(deliv_headline)}</div>
      <div class="kpi-sub">{html.escape(deliv_sub)}</div>
    </div>
  </section>

  <main class="workspace">
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">论文逐页可视化巡检（支持键盘 ← / → 翻页）</h2>
        <div class="toolbar">
          <button type="button" class="btn active" data-page-filter="ALL">全部 ({all_filter_count})</button>
          <button type="button" class="btn" data-page-filter="ISSUES">异常 ({issue_pages})</button>
          <button type="button" class="btn" data-page-filter="OK">通过 ({ok_pages})</button>
          <button type="button" id="btn-toggle-overlay" class="btn active">标注框：开</button>
          <button type="button" id="btn-prev-page" class="btn">← 上一页</button>
          <button type="button" id="btn-next-page" class="btn">下一页 →</button>
        </div>
      </div>
      <div id="page-stage" class="stage-wrap"></div>
      <div id="filmstrip" class="filmstrip"></div>
    </section>

    <section class="panel">
      <nav class="tabs">
        <button type="button" class="tab-btn active" data-tab="findings">问题清单 ({findings_total})</button>
        <button type="button" class="tab-btn" data-tab="ledger">数据账本 ({sc_tables + sc_figs + sc_scripts})</button>
        <button type="button" class="tab-btn" data-tab="fonts">字体与科研图</button>
        <button type="button" class="tab-btn" data-tab="delivery">封卷与规范</button>
      </nav>
      <div id="tab-body" class="tab-body"></div>
    </section>
  </main>

  <footer class="footer-note">
    Generated by QIMEN · Apache-2.0 Open-Source Scientific Modeling &amp; Verification Suite
  </footer>
</div>
<script id="qimen-report-data" type="application/json">{safe_json}</script>
<script>{_JS}</script>
</body>
</html>
"""


def build_dashboard_from_visual_report(visual_report: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a standalone ``paper_visual_audit`` JSON report into a dashboard payload."""
    from .core.io import utc_now

    pages = list(visual_report.get("pages") or ())
    ok_pages = sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "OK")
    warn_pages = sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "WARN")
    fail_pages = sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "FAIL")
    findings: list[dict[str, Any]] = []
    for item in visual_report.get("findings") or ():
        if isinstance(item, Mapping):
            findings.append({
                "source": "visual-audit",
                "code": item.get("code", "VISUAL_ISSUE"),
                "severity": item.get("severity", "warning"),
                "page": item.get("page"),
                "message": item.get("message", ""),
            })
    findings.sort(
        key=lambda f: (
            0 if f.get("severity") == "error" else 1,
            f.get("page") if isinstance(f.get("page"), int) else 999999,
            str(f.get("code") or ""),
        )
    )
    pdf_raw = str(visual_report.get("pdf_path") or "")
    pdf_name = Path(pdf_raw).name if pdf_raw else "paper.pdf"
    summary = visual_report.get("summary") or {}
    raw_status = str(visual_report.get("status") or "PASS")
    return {
        "schema_version": 1,
        "status": raw_status,
        "submission_ready": False,
        "files_verified": False,
        "content_verified": False,
        "readiness_state": "BLOCKED" if raw_status.upper() == "FAIL" else "INCOMPLETE",
        "project_name": Path(pdf_raw).stem if pdf_raw else "Visual Audit",
        "pdf_name": pdf_name,
        "generated_at": utc_now(),
        "strict": bool(visual_report.get("strict")),
        "summary": {
            "page_count": int(visual_report.get("page_count") or len(pages)),
            "ok_pages": ok_pages,
            "warn_pages": warn_pages,
            "fail_pages": fail_pages,
            "error_count": int(summary.get("error_count") or 0),
            "warning_count": int(summary.get("warning_count") or 0),
        },
        "findings": findings,
        "visual_audit": dict(visual_report),
        "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
        "figure_audit": None,
        "delivery": None,
        "paper_check": None,
    }


def write_html_report(
    data: Mapping[str, Any],
    output_path: Path,
    *,
    embed_images: bool = True,
    max_page_width: int = 920,
    allowed_preview_roots: Sequence[Path] | None = None,
) -> Path:
    """Atomically render and write the single-file HTML dashboard."""
    target = Path(output_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_html_report(
        data,
        embed_images=embed_images,
        max_page_width=max_page_width,
        allowed_preview_roots=allowed_preview_roots,
    )
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target
