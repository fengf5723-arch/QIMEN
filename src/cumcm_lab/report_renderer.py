"""Zero-CDN single-file interactive HTML audit dashboard renderer for QIMEN."""
from __future__ import annotations

import base64, html, io, json, math, os, tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from .core.io import utc_now
from .core.optional_deps import load_pillow

_PT_PER_MM, _PNG_MAGIC, _JPEG_MAGIC = 72.0 / 25.4, b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"

def encode_page_preview_data_uri(image_path: Path, *, max_width: int = 920, jpeg_quality: int = 82, allowed_roots: tuple[Path, ...] | None = None) -> str | None:
    try: src = Path(image_path).resolve()
    except OSError: return None
    if not src.is_file() or (allowed_roots is not None and not any(src.is_relative_to(r.resolve()) for r in allowed_roots)): return None
    if (loaded := load_pillow(required=False)) is not None:
        Image = loaded[0]
        try:
            with Image.open(src) as img:
                rgb = img.convert("RGB")
                if max_width > 0 and rgb.width > max_width:
                    rgb = rgb.resize((max_width, max(1, int(round(rgb.height * (max_width / rgb.width))))), resample=getattr(Image, "Resampling", Image).LANCZOS)
                buf = io.BytesIO(); rgb.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        except Exception: return None
    try:
        with src.open("rb") as fh:
            head = fh.read(12)
            mime = "image/png" if head.startswith(_PNG_MAGIC) else ("image/jpeg" if head.startswith(_JPEG_MAGIC) else None)
            return None if mime is None else f"data:{mime};base64,{base64.b64encode(head + fh.read()).decode('ascii')}"
    except OSError: return None

def _sanitize_json_value(obj: Any) -> Any:
    if isinstance(obj, bool): return obj
    if isinstance(obj, float): return obj if math.isfinite(obj) else None
    if isinstance(obj, Mapping): return {k: _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list): return [_sanitize_json_value(v) for v in obj]
    if isinstance(obj, tuple): return tuple(_sanitize_json_value(v) for v in obj)
    return obj

def _safe_json_for_script(payload: Any) -> str:
    text = json.dumps(_sanitize_json_value(payload), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

def _derive_preview_roots(data: Mapping[str, Any], visual: Mapping[str, Any], *, explicit_roots: Sequence[Path] | None = None) -> tuple[Path, ...] | None:
    if explicit_roots is not None: return tuple(Path(r).resolve() for r in explicit_roots)
    r_scope: Path | None = None
    if isinstance(raw := visual.get("report_path"), str) and raw.strip():
        try:
            rdir = Path(raw).resolve().parent
            r_scope = (rdir / "pages") if (rdir / "pages").is_dir() else rdir
        except OSError: pass
    if isinstance(praw := data.get("project_root"), str) and praw.strip():
        proj = Path(praw).resolve()
        return (r_scope,) if (r_scope is not None and r_scope.is_relative_to(proj)) else (proj,)
    return (r_scope,) if r_scope is not None else None

def _safe_mm(val: Any, default: float) -> float:
    try: v = float(val); return v if (math.isfinite(v) and v > 0) else default
    except (TypeError, ValueError): return default

def _prepare_client_payload(data: Mapping[str, Any], *, embed_images: bool, max_page_width: int, allowed_preview_roots: Sequence[Path] | None = None) -> dict[str, Any]:
    payload = dict(data)
    if isinstance(visual := data.get("visual_audit"), Mapping):
        roots, out_pages = _derive_preview_roots(data, visual, explicit_roots=allowed_preview_roots), []
        for rp in visual.get("pages") or ():
            if not isinstance(rp, Mapping): continue
            pg, png_raw = dict(rp), rp.get("png_path")
            if embed_images and isinstance(png_raw, str) and png_raw:
                if uri := encode_page_preview_data_uri(Path(png_raw), max_width=max_page_width, allowed_roots=roots): pg["preview_uri"] = uri
            elif isinstance(png_raw, str) and png_raw and "preview_uri" not in pg:
                try:
                    rpng = Path(png_raw).resolve()
                    if roots is None or any(rpng.is_relative_to(r) for r in roots): pg["preview_uri"] = rpng.as_uri()
                except (OSError, ValueError): pass
            pg["width_pt"], pg["height_pt"] = round(_safe_mm(pg.get("width_mm"), 210.0) * _PT_PER_MM, 2), round(_safe_mm(pg.get("height_mm"), 297.0) * _PT_PER_MM, 2)
            out_pages.append(pg)
        payload["visual_audit"] = {**visual, "pages": out_pages}
    return payload

_CSS = """:root{--bg:#f6f8fb;--surface:#fff;--surface-2:#f1f5f9;--ink:#0f172a;--ink-muted:#475569;--ink-subtle:#64748b;--border:#e2e8f0;--border-strong:#cbd5e1;--accent:#4f46e5;--accent-soft:#eef2ff;--pass:#059669;--pass-bg:#ecfdf5;--pass-border:#a7f3d0;--warn:#d97706;--warn-bg:#fffbeb;--warn-border:#fde68a;--fail:#dc2626;--fail-bg:#fef2f2;--fail-border:#fecaca;--shadow:0 1px 3px rgba(15,23,42,.06),0 8px 24px rgba(15,23,42,.04);--radius:14px;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;--sans:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Segoe UI",sans-serif}
[data-theme="dark"]{--bg:#0b1120;--surface:#111827;--surface-2:#1e293b;--ink:#f8fafc;--ink-muted:#cbd5e1;--ink-subtle:#94a3b8;--border:#1f2937;--border-strong:#334155;--accent:#818cf8;--accent-soft:rgba(99,102,241,.16);--pass:#34d399;--pass-bg:rgba(16,185,129,.14);--pass-border:rgba(52,211,153,.35);--warn:#fbbf24;--warn-bg:rgba(245,158,11,.14);--warn-border:rgba(251,191,36,.35);--fail:#f87171;--fail-bg:rgba(239,68,68,.15);--fail-border:rgba(248,113,113,.35)}
*{box-sizing:border-box}body{margin:0;font-family:var(--sans);background:var(--bg);color:var(--ink);line-height:1.55}.shell{max-width:1480px;margin:0 auto;padding:20px 24px 48px}
.topbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:18px 22px;box-shadow:var(--shadow)}
.brand-row,.verdict-area,.toolbar,.tabs,.search-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.brand-row{gap:14px}
.logo-mark{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,#0ea5e9,#4f46e5);color:#fff;font-weight:800;font-size:19px;display:grid;place-items:center;flex-shrink:0}
.title-block h1{margin:0;font-size:20px;font-weight:700}.title-meta{font-size:13px;color:var(--ink-subtle);display:flex;gap:10px;flex-wrap:wrap;margin-top:2px}
.verdict-pill{display:inline-flex;align-items:center;gap:8px;padding:7px 14px;border-radius:999px;font-size:13.5px;font-weight:700;border:1px solid transparent}
.verdict-PASS{background:var(--pass-bg);color:var(--pass);border-color:var(--pass-border)}.verdict-WARN{background:var(--warn-bg);color:var(--warn);border-color:var(--warn-border)}.verdict-FAIL{background:var(--fail-bg);color:var(--fail);border-color:var(--fail-border)}
.dot{width:8px;height:8px;border-radius:50%;background:currentColor}.btn{border:1px solid var(--border);background:var(--surface-2);color:var(--ink);border-radius:9px;padding:7px 12px;font-size:13px;font-weight:600;cursor:pointer}.btn:hover,.btn.active{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.kpi-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-top:16px}.kpi-card,.panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow)}
.kpi-card{padding:15px 18px}.kpi-label{font-size:12px;font-weight:600;color:var(--ink-subtle)}.kpi-value{font-size:24px;font-weight:800;margin:4px 0 2px}.kpi-sub{font-size:12.5px;color:var(--ink-muted)}
.status-bar{display:flex;height:7px;border-radius:999px;overflow:hidden;background:var(--surface-2);margin-top:10px}.seg-ok{background:var(--pass)}.seg-warn{background:var(--warn)}.seg-fail{background:var(--fail)}
.workspace{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(360px,1fr);gap:16px;margin-top:16px;align-items:start}
.panel-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:13px 16px;border-bottom:1px solid var(--border)}.panel-title{margin:0;font-size:15px;font-weight:700}
.stage-wrap{padding:16px;display:flex;flex-direction:column;align-items:center;gap:12px;min-height:420px}.page-canvas-box{position:relative;display:inline-block;max-width:100%;border:1px solid var(--border-strong);border-radius:8px;overflow:hidden;background:#fff}
.page-canvas-box.flash{outline:3px solid var(--accent)}.page-canvas-box img{display:block;max-width:100%;height:auto}.page-overlay{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.page-overlay.hidden{display:none}
.page-meta-ribbon{width:100%;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:12.5px;color:var(--ink-muted);padding:8px 12px;border-radius:10px;background:var(--surface-2)}
.filmstrip{display:flex;gap:8px;overflow-x:auto;padding:12px 16px;border-top:1px solid var(--border)}.thumb{flex:0 0 86px;border:2px solid var(--border);border-radius:8px;background:var(--surface-2);padding:5px;cursor:pointer;text-align:center}.thumb.selected,.thumb:hover{border-color:var(--accent);background:var(--accent-soft)}.thumb img{width:100%;height:96px;object-fit:cover;border-radius:4px;display:block}.thumb-foot{display:flex;justify-content:space-between;margin-top:5px;font-size:11px;font-weight:700}
.badge{display:inline-flex;align-items:center;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;border:1px solid transparent}.badge-OK,.badge-PASS{background:var(--pass-bg);color:var(--pass);border-color:var(--pass-border)}.badge-WARN,.badge-warning{background:var(--warn-bg);color:var(--warn);border-color:var(--warn-border)}.badge-FAIL,.badge-error{background:var(--fail-bg);color:var(--fail);border-color:var(--fail-border)}.badge-info{background:var(--accent-soft);color:var(--accent)}
.tabs{padding:10px 14px 0;border-bottom:1px solid var(--border);gap:4px}.tab-btn{border:none;background:transparent;color:var(--ink-subtle);font-size:13.5px;font-weight:700;padding:9px 12px 11px;border-bottom:2px solid transparent;cursor:pointer}.tab-btn.active{color:var(--accent);border-bottom-color:var(--accent)}
.tab-body{padding:14px 16px 18px;max-height:820px;overflow-y:auto}.search-input{flex:1;min-width:0;padding:8px 12px;border-radius:10px;border:1px solid var(--border);background:var(--surface-2);color:var(--ink);font-size:13px}
.card-list,.page-findings-box{display:flex;flex-direction:column;gap:10px;width:100%}.finding-card,.ledger-item{border:1px solid var(--border);border-radius:10px;padding:11px 13px;background:var(--surface)}
.finding-card{border-left:4px solid var(--border-strong)}.finding-card.sev-error{border-left-color:var(--fail)}.finding-card.sev-warning{border-left-color:var(--warn)}.finding-card.clickable{cursor:pointer}
.finding-top,.ledger-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.finding-code,.path-mono{font-family:var(--mono);font-size:12px;font-weight:700;word-break:break-all}.finding-msg{margin:6px 0 0;font-size:13px;color:var(--ink-muted)}
.hash-pill{font-family:var(--mono);font-size:11.5px;color:var(--ink-subtle);background:var(--surface-2);padding:2px 7px;border-radius:6px;cursor:pointer;border:1px solid var(--border)}
.empty-box{text-align:center;padding:36px 18px;color:var(--ink-subtle);font-size:13.5px;border:1px dashed var(--border-strong);border-radius:12px}.footer-note{margin-top:22px;text-align:center;font-size:12px;color:var(--ink-subtle)}
@media(max-width:1040px){.kpi-grid{grid-template-columns:repeat(2,1fr)}.workspace{grid-template-columns:1fr}}
@media print{.btn,.toolbar,.filmstrip,.search-row{display:none!important}.workspace{grid-template-columns:1fr}.tab-body{max-height:none;overflow:visible}}"""

_JS = r"""(function(){
const rawEl=document.getElementById("qimen-report-data"),DATA=JSON.parse(rawEl?rawEl.textContent:"{}");
const visual=DATA.visual_audit||null,pages=(visual&&Array.isArray(visual.pages))?visual.pages:[],findings=Array.isArray(DATA.findings)?DATA.findings:[];
const sidecar=DATA.sidecar||null,delivery=DATA.delivery||null,figAudit=DATA.figure_audit||null,paperCheck=DATA.paper_check||null;
const firstIssue=pages.find(p=>p.status&&p.status!=="OK");
let currentPageNum=firstIssue?firstIssue.page_number:(pages.length?pages[0].page_number:null),pageFilter="ALL",showOverlay=true,activeTab="findings",findingSeverity="ALL",findingQuery="",ledgerQuery="";
const $=id=>document.getElementById(id),clear=n=>{while(n&&n.firstChild)n.removeChild(n.firstChild);};
const el=(tag,attrs,text)=>{const n=document.createElement(tag);if(attrs)for(const[k,v]of Object.entries(attrs)){if(k==="className")n.className=v;else if(k==="title")n.title=v;else n.setAttribute(k,v);}if(text!==undefined&&text!==null)n.textContent=String(text);return n;};
const svgEl=(tag,attrs)=>{const n=document.createElementNS("http://www.w3.org/2000/svg",tag);if(attrs)for(const[k,v]of Object.entries(attrs))n.setAttribute(k,String(v));return n;};
const filteredPages=()=>pageFilter==="ISSUES"?pages.filter(p=>p.status!=="OK"):(pageFilter==="OK"?pages.filter(p=>p.status==="OK"):pages);
function renderPageInspector(flash){
  const stage=$("page-stage");clear(stage);
  if(!pages.length){stage.appendChild(el("div",{className:"empty-box"},"本次报告未包含 PDF 逐页视觉扫描结果（使用 qimen report --run --pdf <paper.pdf> 可一键生成）。"));return;}
  const vis=filteredPages();if(!vis.length){stage.appendChild(el("div",{className:"empty-box"},"当前筛选条件下无匹配页面。"));return;}
  let page=vis.find(p=>p.page_number===currentPageNum)||vis[0];currentPageNum=page.page_number;
  const box=el("div",{className:"page-canvas-box"+(flash?" flash":"")});
  box.appendChild(page.preview_uri?el("img",{src:page.preview_uri,alt:"Page "+page.page_number}):el("div",{className:"empty-box"},"未嵌入第 "+page.page_number+" 页预览图"));
  const wPt=page.width_pt||595.28,hPt=page.height_pt||841.89,minMm=(visual&&typeof visual.min_margin_mm==="number")?visual.min_margin_mm:12.0,mPt=minMm*(72.0/25.4);
  const svg=svgEl("svg",{class:"page-overlay"+(showOverlay?"":" hidden"),viewBox:"0 0 "+wPt+" "+hPt,preserveAspectRatio:"none"});
  if(minMm>0){svg.appendChild(svgEl("line",{x1:mPt,y1:0,x2:mPt,y2:hPt,stroke:"#4f46e5","stroke-width":1.2,"stroke-dasharray":"5,4",opacity:0.55}));svg.appendChild(svgEl("line",{x1:wPt-mPt,y1:0,x2:wPt-mPt,y2:hPt,stroke:"#4f46e5","stroke-width":1.2,"stroke-dasharray":"5,4",opacity:0.55}));}
  (Array.isArray(page.clipped_edges)?page.clipped_edges:[]).forEach(side=>{const c=side==="top"?[0,0,wPt,8]:side==="bottom"?[0,hPt-8,wPt,8]:side==="left"?[0,0,8,hPt]:[wPt-8,0,8,hPt];svg.appendChild(svgEl("rect",{class:"hit-box",x:c[0],y:c[1],width:c[2],height:c[3],fill:"rgba(220,38,38,0.45)",stroke:"#dc2626","stroke-width":1.5}));});
  (Array.isArray(page.margin_intrusions)?page.margin_intrusions:[]).forEach(it=>{const b=it.bbox_pt;if(Array.isArray(b)&&b.length===4)svg.appendChild(svgEl("rect",{class:"hit-box",x:Math.max(0,b[0]),y:Math.max(0,b[1]),width:Math.max(4,b[2]-b[0]),height:Math.max(4,b[3]-b[1]),fill:"rgba(220,38,38,0.18)",stroke:"#dc2626","stroke-width":2}));});
  box.appendChild(svg);stage.appendChild(box);
  const rib=el("div",{className:"page-meta-ribbon"}),lm=el("div");
  lm.appendChild(el("span",{className:"badge badge-"+(page.status||"OK")},page.status||"OK"));
  const totalDoc=(visual&&typeof visual.page_count==="number"&&visual.page_count>0)?Math.max(visual.page_count, pages.length):pages.length;
  lm.appendChild(document.createTextNode("  第 "+page.page_number+" / "+totalDoc+" 页"));rib.appendChild(lm);
  rib.appendChild(el("div",null,(page.width_mm||"?")+"×"+(page.height_mm||"?")+"mm · 字符 "+(page.text_length||0)+" · 墨水率 "+((page.ink_ratio||0)*100).toFixed(2)+"%"));stage.appendChild(rib);
  const pf=Array.isArray(page.findings)?page.findings:[];
  if(pf.length){const fbox=el("div",{className:"page-findings-box"});pf.forEach(f=>{const card=el("div",{className:"finding-card sev-"+(f.severity||"warning")}),top=el("div",{className:"finding-top"});top.appendChild(el("span",{className:"finding-code"},f.code||"ISSUE"));top.appendChild(el("span",{className:"badge badge-"+(f.severity||"warning")},(f.severity||"warn").toUpperCase()));card.appendChild(top);card.appendChild(el("p",{className:"finding-msg"},f.message||""));fbox.appendChild(card);});stage.appendChild(fbox);}
  if(flash)setTimeout(()=>box.classList.remove("flash"),850);
}
function renderFilmstrip(){
  const strip=$("filmstrip");clear(strip);const list=filteredPages();
  if(!list.length){strip.appendChild(el("div",{className:"kpi-sub"},"当前筛选下无页面。"));return;}
  list.forEach(p=>{const b=el("button",{type:"button",className:"thumb"+(p.page_number===currentPageNum?" selected":"")});if(p.preview_uri)b.appendChild(el("img",{src:p.preview_uri,alt:"P"+p.page_number,loading:"lazy"}));const ft=el("div",{className:"thumb-foot"});ft.appendChild(el("span",null,"P"+p.page_number));ft.appendChild(el("span",{className:"badge badge-"+(p.status||"OK")},p.status||"OK"));b.appendChild(ft);b.addEventListener("click",()=>{currentPageNum=p.page_number;renderPageInspector(false);renderFilmstrip();});strip.appendChild(b);});
}
function jumpToPage(pno){if(!pno)return;currentPageNum=pno;if(pageFilter!=="ALL"&&!filteredPages().some(p=>p.page_number===pno)){pageFilter="ALL";updateFilterBtns();}renderPageInspector(true);renderFilmstrip();}
function renderFindingsList(wrap){
  clear(wrap);
  const items=findings.filter(f=>(findingSeverity==="ALL"||f.severity===findingSeverity)&&(!findingQuery||((f.code||"")+" "+(f.message||"")+" "+(f.source||"")+" p."+(f.page||"")).toLowerCase().includes(findingQuery)));
  if(!items.length){wrap.appendChild(el("div",{className:"empty-box"},findings.length?"没有匹配的问题项。":"全部检查通过，未发现异常项！"));return;}
  items.forEach(f=>{const hasP=typeof f.page==="number"&&pages.some(p=>p.page_number===f.page),card=el("div",{className:"finding-card sev-"+(f.severity||"warning")+(hasP?" clickable":"")}),top=el("div",{className:"finding-top"}),l=el("div"),r=el("div");l.appendChild(el("span",{className:"finding-code"},f.code||"ISSUE"));if(f.source){l.appendChild(document.createTextNode(" "));l.appendChild(el("span",{className:"badge badge-info"},f.source));}if(typeof f.page==="number"){r.appendChild(el("span",{className:"badge badge-info"},"第 "+f.page+" 页 →"));r.appendChild(document.createTextNode(" "));}r.appendChild(el("span",{className:"badge badge-"+(f.severity||"warning")},(f.severity||"warn").toUpperCase()));top.appendChild(l);top.appendChild(r);card.appendChild(top);card.appendChild(el("p",{className:"finding-msg"},f.message||""));if(hasP)card.addEventListener("click",()=>jumpToPage(f.page));wrap.appendChild(card);});
}
function renderLedgerItems(wrap){
  clear(wrap);
  const all=[...(sidecar.tables||[]).map(t=>({k:"TABLE",i:t})),...(sidecar.figures||[]).map(f=>({k:"FIGURE",i:f})),...(sidecar.scripts||[]).map(s=>({k:"SCRIPT",i:s}))];
  const matched=all.filter(({k,i})=>!ledgerQuery||(k+" "+JSON.stringify(i)).toLowerCase().includes(ledgerQuery));
  if(!matched.length){wrap.appendChild(el("div",{className:"empty-box"},"没有匹配的账本记录。"));return;}
  matched.forEach(({k,i})=>{
    const box=el("div",{className:"ledger-item"}),hd=el("div",{className:"ledger-head"}),l=el("div");
    l.appendChild(el("span",{className:"badge badge-info"},k));l.appendChild(document.createTextNode(" "));l.appendChild(el("span",{className:"path-mono"},i.path||""));hd.appendChild(l);
    if(i.sha256){const hp=el("button",{type:"button",className:"hash-pill"},"SHA256 "+String(i.sha256).slice(0,12));hp.addEventListener("click",()=>{if(navigator.clipboard)navigator.clipboard.writeText(String(i.sha256));hp.textContent="已复制 ✓";});hd.appendChild(hp);}
    box.appendChild(hd);
    if(i.parse_error)box.appendChild(el("div",{className:"badge badge-WARN",style:"margin-top:6px;display:block;border-radius:8px;padding:5px 8px;"},"⚠ 解析失败: "+i.parse_error));
    (Array.isArray(i.data_quality_warnings)?i.data_quality_warnings:[]).forEach(w=>box.appendChild(el("div",{className:"badge badge-WARN",style:"margin-top:6px;display:block;border-radius:8px;padding:5px 8px;"},"⚠ "+w)));
    wrap.appendChild(box);
  });
}
function renderRightTab(){
  document.querySelectorAll(".tab-btn").forEach(b=>b.classList.toggle("active",b.getAttribute("data-tab")===activeTab));
  const body=$("tab-body");clear(body);
  if(activeTab==="findings"){
    const row=el("div",{className:"search-row"}),inp=el("input",{className:"search-input",type:"search",placeholder:"搜索问题代码、页码或说明…"});
    inp.value=findingQuery;inp.addEventListener("input",()=>{findingQuery=inp.value.trim().toLowerCase();renderFindingsList(lw);});row.appendChild(inp);
    [["ALL","全部"],["error","阻断"],["warning","警告"]].forEach(([sv,lb])=>{const b=el("button",{type:"button",className:"btn"+(findingSeverity===sv?" active":"")},lb);b.addEventListener("click",()=>{findingSeverity=sv;renderRightTab();});row.appendChild(b);});
    body.appendChild(row);const lw=el("div",{className:"card-list"});body.appendChild(lw);renderFindingsList(lw);
  }else if(activeTab==="ledger"){
    if(!sidecar||!sidecar.present){body.appendChild(el("div",{className:"empty-box"},"未检测到 outputs/results-manifest.json 冻结数据账本。"));return;}
    const row=el("div",{className:"search-row"}),inp=el("input",{className:"search-input",type:"search",placeholder:"输入数字、列名或文件名溯源…"});
    inp.value=ledgerQuery;inp.addEventListener("input",()=>{ledgerQuery=inp.value.trim().toLowerCase();renderLedgerItems(lw);});row.appendChild(inp);body.appendChild(row);const lw=el("div",{className:"card-list"});body.appendChild(lw);renderLedgerItems(lw);
  }else if(activeTab==="fonts"){
    const wrap=el("div",{className:"card-list"});
    if(visual&&visual.font_audit&&(visual.font_audit.fonts||[]).length){const c=el("div",{className:"ledger-item"});c.appendChild(el("div",{className:"panel-title"},"PDF 字体嵌入审查 ("+visual.font_audit.fonts.length+")"));wrap.appendChild(c);}
    if(figAudit&&(figAudit.figures||[]).length){const c=el("div",{className:"ledger-item"});c.appendChild(el("div",{className:"panel-title"},"科研图片质量体检 ("+figAudit.figures.length+")"));wrap.appendChild(c);}
    if(!wrap.children.length)wrap.appendChild(el("div",{className:"empty-box"},"暂无字体或图片审计明细。"));body.appendChild(wrap);
  }else{
    const wrap=el("div",{className:"card-list"});
    if(delivery){const c=el("div",{className:"ledger-item"});c.appendChild(el("div",{className:"panel-title"},"封卷交付状态："+(delivery.status||"PASS")+"（压缩包 "+(delivery.zip_contents||[]).length+" 项）"));wrap.appendChild(c);}
    if(paperCheck&&Array.isArray(paperCheck.checks)){const c=el("div",{className:"ledger-item"});c.appendChild(el("div",{className:"panel-title"},"LaTeX / 规范检查 ("+paperCheck.checks.length+")"));wrap.appendChild(c);}
    if(!wrap.children.length)wrap.appendChild(el("div",{className:"empty-box"},"尚未检测到封卷清单。"));body.appendChild(wrap);
  }
}
function updateFilterBtns(){document.querySelectorAll("[data-page-filter]").forEach(b=>b.classList.toggle("active",b.getAttribute("data-page-filter")===pageFilter));}
document.querySelectorAll(".tab-btn").forEach(b=>b.addEventListener("click",()=>{activeTab=b.getAttribute("data-tab");renderRightTab();}));
document.querySelectorAll("[data-page-filter]").forEach(b=>b.addEventListener("click",()=>{pageFilter=b.getAttribute("data-page-filter");updateFilterBtns();const list=filteredPages();if(list.length&&!list.some(p=>p.page_number===currentPageNum))currentPageNum=list[0].page_number;renderPageInspector(false);renderFilmstrip();}));
const step=d=>{const list=filteredPages();if(!list.length)return;currentPageNum=list[(list.findIndex(p=>p.page_number===currentPageNum)+d+list.length)%list.length].page_number;renderPageInspector(false);renderFilmstrip();};
if($("btn-prev-page"))$("btn-prev-page").addEventListener("click",()=>step(-1));
if($("btn-next-page"))$("btn-next-page").addEventListener("click",()=>step(1));
document.addEventListener("keydown",e=>{if(document.activeElement&&document.activeElement.tagName==="INPUT")return;if(e.key==="ArrowLeft")step(-1);if(e.key==="ArrowRight")step(1);});
if($("btn-toggle-overlay"))$("btn-toggle-overlay").addEventListener("click",()=>{showOverlay=!showOverlay;$("btn-toggle-overlay").textContent=showOverlay?"标注框：开":"标注框：关";const ov=document.querySelector(".page-overlay");if(ov)ov.classList.toggle("hidden",!showOverlay);});
if($("btn-theme"))$("btn-theme").addEventListener("click",()=>{const dk=document.documentElement.getAttribute("data-theme")==="dark";document.documentElement.setAttribute("data-theme",dk?"light":"dark");$("btn-theme").textContent=dk?"深色模式":"浅色模式";});
if($("btn-print"))$("btn-print").addEventListener("click",()=>window.print());
renderPageInspector(false);renderFilmstrip();renderRightTab();
})();"""

def render_html_report(data: Mapping[str, Any], *, embed_images: bool = True, max_page_width: int = 920, allowed_preview_roots: Sequence[Path] | None = None) -> str:
    payload = _prepare_client_payload(data, embed_images=embed_images, max_page_width=max_page_width, allowed_preview_roots=allowed_preview_roots)
    status = st if (st := str(payload.get("status") or "PASS").upper()) in {"PASS", "WARN", "FAIL"} else "WARN"
    verdict = "文件检查通过，内容待核对 · VERIFY CONTENT" if (status != "FAIL" and payload.get("files_verified") and not payload.get("content_verified")) else {"PASS": "可交卷 · READY" if payload.get("submission_ready") else "单项检查通过 · PASS", "WARN": "建议复核 · REVIEW", "FAIL": "已拦截 · BLOCKED"}[status]
    pname, raw_g = html.escape(str(payload.get("project_name") or "QIMEN Project")), str(payload.get("generated_at") or "")
    gen_at = html.escape(raw_g.split(".", 1)[0].replace("T", " ").replace("+00:00", "").rstrip("Z") + (" UTC" if raw_g.endswith(("+00:00", "Z")) else ""))
    pdf_name, s = html.escape(str(payload.get("pdf_name") or "未指定 PDF")), (payload.get("summary") or {})
    ec, wc, tp = int(s.get("error_count") or 0), int(s.get("warning_count") or 0), int(s.get("page_count") or 0)
    ok_p, warn_p, fail_p = int(s.get("ok_pages") or 0), int(s.get("warn_pages") or 0), int(s.get("fail_pages") or 0)
    all_cnt, sc = len((payload.get("visual_audit") or {}).get("pages") or ()) or tp, (payload.get("sidecar") or {})
    st_n, sf_n, ss_n = len(sc.get("tables") or ()), len(sc.get("figures") or ()), len(sc.get("scripts") or ())
    if not sc.get("present"): sc_h, sc_s = "未启用", "运行 qimen manifest collect 可冻结防篡改指纹"
    elif sc.get("verified") is True: sc_h, sc_s = f"{st_n + sf_n + ss_n} 项已锁", f"表 {st_n} · 图 {sf_n} · 脚本 {ss_n}（SHA-256 零漂移）"
    elif sc.get("verified") is False: sc_h, sc_s = "发现漂移", f"改动 {len(sc.get('drifted') or ())} · 缺失 {len(sc.get('missing') or ())} · 新增 {len(sc.get('added') or ())}"
    else: sc_h, sc_s = f"{st_n + sf_n + ss_n} 项已记", f"表 {st_n} · 图 {sf_n} · 脚本 {ss_n}"
    if sc.get("present") and st_n == 0: sc_s = f"{sc_s}（未登记数据表，请人工核对正文数值）"
    dlv = payload.get("delivery") or {}
    dlv_h, dlv_s, den = (str(dlv.get("status") or "PASS") if dlv else "待封卷"), (f"支撑包 {len(dlv.get('zip_contents') or ())} 项 · 排除 {len(dlv.get('excluded_files') or ())} 项" if dlv else "运行 qimen delivery pack 生成正式提交包"), max(1, tp)
    return f"""<!DOCTYPE html><html lang="zh-CN" data-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>QIMEN 论文体检驾驶舱 · {pname}</title><style>{_CSS}</style></head><body><div class="shell">
<header class="topbar"><div class="brand-row"><div class="logo-mark">奇</div><div class="title-block"><h1>QIMEN 论文交卷体检驾驶舱 · {pname}</h1>
<div class="title-meta"><span>文档：{pdf_name}</span><span>生成时间：{gen_at}</span><span>离线单文件 · 零外链</span></div></div></div>
<div class="verdict-area"><div class="verdict-pill verdict-{status}"><span class="dot"></span><span>{verdict}</span></div>
<button id="btn-theme" class="btn" type="button">深色模式</button><button id="btn-print" class="btn" type="button">打印 / 导出 PDF</button></div></header>
<section class="kpi-grid">
<div class="kpi-card"><div class="kpi-label">论文逐页体检</div><div class="kpi-value">{tp} 页</div><div class="kpi-sub">通过 {ok_p} · 警告 {warn_p} · 阻断 {fail_p}</div>
<div class="status-bar"><div class="seg-ok" style="width:{round(ok_p*100/den,1)}%"></div><div class="seg-warn" style="width:{round(warn_p*100/den,1)}%"></div><div class="seg-fail" style="width:{round(fail_p*100/den,1)}%"></div></div></div>
<div class="kpi-card"><div class="kpi-label">问题拦截雷达</div><div class="kpi-value">{ec} 阻断 / {wc} 警告</div><div class="kpi-sub">点击右侧问题项可直接定位到对应页码</div></div>
<div class="kpi-card"><div class="kpi-label">数据账本（Sidecar）</div><div class="kpi-value">{html.escape(sc_h)}</div><div class="kpi-sub">{html.escape(sc_s)}</div></div>
<div class="kpi-card"><div class="kpi-label">封卷交付状态</div><div class="kpi-value">{html.escape(dlv_h)}</div><div class="kpi-sub">{html.escape(dlv_s)}</div></div>
</section>
<main class="workspace"><section class="panel"><div class="panel-head"><h2 class="panel-title">论文逐页可视化巡检（← / → 翻页）</h2>
<div class="toolbar"><button type="button" class="btn active" data-page-filter="ALL">全部 ({all_cnt})</button><button type="button" class="btn" data-page-filter="ISSUES">异常 ({warn_p + fail_p})</button><button type="button" class="btn" data-page-filter="OK">通过 ({ok_p})</button><button type="button" id="btn-toggle-overlay" class="btn active">标注框：开</button><button type="button" id="btn-prev-page" class="btn">← 上一页</button><button type="button" id="btn-next-page" class="btn">下一页 →</button></div></div>
<div id="page-stage" class="stage-wrap"></div><div id="filmstrip" class="filmstrip"></div></section>
<section class="panel"><nav class="tabs"><button type="button" class="tab-btn active" data-tab="findings">问题清单 ({len(payload.get("findings") or ())})</button><button type="button" class="tab-btn" data-tab="ledger">数据账本 ({st_n + sf_n + ss_n})</button><button type="button" class="tab-btn" data-tab="fonts">字体与科研图</button><button type="button" class="tab-btn" data-tab="delivery">封卷与规范</button></nav><div id="tab-body" class="tab-body"></div></section></main>
<footer class="footer-note">Generated by QIMEN · Apache-2.0 Open-Source Scientific Modeling &amp; Verification Suite</footer></div>
<script id="qimen-report-data" type="application/json">{_safe_json_for_script(payload)}</script><script>{_JS}</script></body></html>"""

def build_dashboard_from_visual_report(visual_report: Mapping[str, Any]) -> dict[str, Any]:
    pages = list(visual_report.get("pages") or ())
    findings = sorted(
        [{"source": "visual-audit", "code": i.get("code", "VISUAL_ISSUE"), "severity": i.get("severity", "warning"), "page": i.get("page"), "message": i.get("message", "")} for i in (visual_report.get("findings") or ()) if isinstance(i, Mapping)],
        key=lambda f: (0 if f.get("severity") == "error" else 1, f["page"] if isinstance(f.get("page"), int) else 999999, str(f.get("code") or "")),
    )
    pdf_raw, s, st = str(visual_report.get("pdf_path") or ""), (visual_report.get("summary") or {}), str(visual_report.get("status") or "PASS")
    return {
        "schema_version": 1, "status": st, "submission_ready": False, "files_verified": False, "content_verified": False,
        "readiness_state": "BLOCKED" if st.upper() == "FAIL" else "INCOMPLETE",
        "project_name": Path(pdf_raw).stem if pdf_raw else "Visual Audit", "pdf_name": Path(pdf_raw).name if pdf_raw else "paper.pdf",
        "generated_at": utc_now(), "strict": bool(visual_report.get("strict")),
        "summary": {"page_count": int(visual_report.get("page_count") or len(pages)), "ok_pages": sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "OK"), "warn_pages": sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "WARN"), "fail_pages": sum(1 for p in pages if isinstance(p, Mapping) and p.get("status") == "FAIL"), "error_count": int(s.get("error_count") or 0), "warning_count": int(s.get("warning_count") or 0)},
        "findings": findings, "visual_audit": dict(visual_report), "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
        "figure_audit": None, "delivery": None, "paper_check": None,
    }

def write_html_report(data: Mapping[str, Any], output_path: Path, *, embed_images: bool = True, max_page_width: int = 920, allowed_preview_roots: Sequence[Path] | None = None) -> Path:
    target = Path(output_path).resolve(); target.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_html_report(data, embed_images=embed_images, max_page_width=max_page_width, allowed_preview_roots=allowed_preview_roots)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh: fh.write(rendered)
        os.replace(tmp, target)
    except Exception: tmp.unlink(missing_ok=True); raise
    return target
