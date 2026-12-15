"""QIMEN offline 8-stage timeline dashboard and ``qimen trace`` ledger (stdlib-only)."""
from __future__ import annotations

import argparse, datetime as _dt, html, json, os, re, sys, webbrowser, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from typing import Any

JST = _dt.timezone(_dt.timedelta(hours=9))
STAGES = ["读题", "建模", "实验", "出图", "写作", "排版", "审查", "交付"]
SKILL_STAGE = {
    "qimen-router": "读题", "qimen-selection": "读题", "qimen-analysis": "读题",
    "qimen-modeling": "建模", "qimen-insight": "建模", "qimen-experiment": "实验",
    "qimen-figure": "出图", "qimen-argument": "写作", "qimen-trust": "写作",
    "qimen-review": "审查", "qimen-typesetter": "排版", "qimen-delivery": "交付",
}
TRACE = "qimen-trace.jsonl"
SKIP_DIRS = {"qimen", ".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}
IMG_EXTS, GATED_STAGES = {".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp"}, ("写作", "审查", "排版", "交付")
_RESULT_EXTS = {".csv", ".json", ".xlsx", ".xls", ".tsv", ".parquet"}
_RESULT_DIRS = {"results", "result", "结果", "outputs", "output", "tables"}
_RESULT_KEYS, _PAPER_EXTS = ("result", "baseline", "结果", "metrics", "answer"), {".tex", ".md", ".docx"}
AUDIT_JSON_NAMES = frozenset({
    "results-manifest.json", "visual-audit-report.json", "delivery-manifest.json", "figure-audit.json",
    "paper-qa.json", "paper-fidelity.json", "claim-evidence-ledger.json", "review.json",
    "artifact-index.json", "warnings.json", "qimen-project.json", "qimen-latest.json",
    "conversion-audit.json", "contest-profile.json",
})
ICON = {"完成": "✅", "进行中": "🔄", "失败": "❌", "未开始": "⬜", "未产出": "⚠", "缺成果": "⚠"}
_CSS = "body{font-family:-apple-system,BlinkMacSystemFont,'Microsoft YaHei',sans-serif;background:#f5f7fb;color:#111827;margin:0;padding:20px}header{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:16px 20px;margin-bottom:16px}.bar{margin-top:8px;font-weight:700}.lanes{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}.card{background:#fff;border:1px solid #e5e7eb;border-left:4px solid #9ca3af;border-radius:10px;padding:12px 14px}.card.完成{border-left-color:#10b981}.card.进行中{border-left-color:#3b82f6}.card.失败{border-left-color:#ef4444}.card.缺成果,.card.未产出{border-left-color:#f59e0b}h2{margin:0 0 8px;font-size:15px;display:flex;justify-content:space-between}ul{margin:4px 0;padding-left:18px;font-size:13px}.warn{background:#fffbeb;border:1px solid #fcd34d;border-radius:8px;padding:8px 12px;margin-bottom:10px;font-size:13px}"

def now_iso() -> str: return _dt.datetime.now(JST).isoformat(timespec="seconds")

def _is_audit_json_or_dir(parts: list[str], name: str) -> bool:
    return name in AUDIT_JSON_NAMES or any(p in {"delivery", "visual-audit"} or p.endswith("-visual-audit") for p in parts[:-1])

def stage_of_path(rel: str) -> str | None:
    p = rel.replace("\\", "/").lower()
    name = p.rsplit("/", 1)[-1]
    ext = os.path.splitext(name)[1]
    if name == TRACE or name.startswith("timeline"): return None
    if p.startswith(("data/", "problem/", "题目/", "inputs/")) or "/raw/" in p: return "读题"
    if (p.count("/") == 0 and name in ("summary.md", "readme.md")) or "/delivery/" in "/" + p or any(k in name for k in ("submission", "提交", "交付")): return "交付"
    if re.search(r"(^|[_\-.])(review|check|certificates?)([_\-.]|$)", name) or "审查" in name or "audit_paper" in name: return "审查"
    if ext == ".pdf" or (ext in {".log", ".aux", ".toc"} and "paper" in p) or "typeset" in p: return "排版"
    if ext in IMG_EXTS or any(k in p for k in ("figures/", "figure/", "figs/", "plots/", "图")): return "出图"
    if ext in {".tex", ".bib"} or (ext in {".md", ".docx"} and any(k in p for k in ("paper/", "draft", "论文", "manuscript"))): return "写作"
    if ext in _RESULT_EXTS and any(k in p.split("/")[:-1] for k in _RESULT_DIRS): return "实验"
    if ext in {".py", ".m", ".r", ".jl", ".ipynb"}: return "建模" if any(k in p for k in ("model", "formulat", "plan")) else "实验"
    return None

def walk_files(project: Path, limit: int = 20000) -> list[Path]:
    found: list[Path] = []
    for cur, dirs, names in os.walk(project):
        dirs[:] = [d for d in sorted(dirs) if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(names):
            if fn.startswith("."): continue
            found.append(Path(cur) / fn)
            if len(found) >= limit: return found
    return found

def read_trace(project: Path) -> list[dict[str, Any]]:
    tp = project / TRACE
    if not tp.is_file(): return []
    rows = []
    for ln in tp.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.strip():
            try:
                if isinstance(obj := json.loads(ln), dict): rows.append(obj)
            except json.JSONDecodeError: pass
    return rows

def canon_status(raw: Any, event: str) -> str:
    s = str(raw or "").strip().lower()
    if s in {"失败", "fail", "failed", "error", "blocked"}: return "失败"
    if s in {"未产出", "empty", "skipped"}: return "未产出"
    if s in {"进行中", "running", "start", "started"} or (not s and event == "start"): return "进行中"
    return "完成"

def _file_size(path: Path) -> int:
    try: return path.stat().st_size if path.is_file() else 0
    except OSError: return 0

def is_result_file(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    ext = os.path.splitext(name)[1]
    if ext not in _RESULT_EXTS or name == TRACE or name.startswith("timeline"): return False
    parts = low.split("/")
    if _is_audit_json_or_dir(parts, name) or stage_of_path(rel) == "读题": return False
    if any(p in _RESULT_DIRS for p in parts[:-1]): return True
    return any(k in os.path.splitext(name)[0] for k in _RESULT_KEYS)

def is_paper_source(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    if name.startswith("~$") or "template" in name or "模板" in name or any(p in ("templates", "template") for p in low.split("/")[:-1]): return False
    return os.path.splitext(name)[1] in _PAPER_EXTS and stage_of_path(rel) == "写作"

def is_final_pdf(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    return name.endswith(".pdf") and not (any(p in {"figures", "figure"} for p in low.split("/")[:-1]) or name.startswith("fig") or "figure" in name) and stage_of_path(rel) in {"排版", "交付"}

def is_final_docx(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    return name.endswith(".docx") and not (name.startswith("~$") or "template" in name or "模板" in name) and stage_of_path(rel) in {"写作", "排版", "交付"}

def read_docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf: root = ET.fromstring(zf.read("word/document.xml"))
        return "\n".join(t for el in root.iter() if el.tag.endswith("}t") and (t := (el.text or "").strip()))
    except Exception: return ""

def deliverable_gaps(project: Path, files: list[Path]) -> list[str]:
    has_res = has_src = has_pdf = False
    for f in files:
        if _file_size(f) <= 0: continue
        rel = f.relative_to(project).as_posix()
        has_res, has_src, has_pdf = has_res or is_result_file(rel), has_src or is_paper_source(rel), has_pdf or is_final_pdf(rel) or is_final_docx(rel)
    return [lb for ok, lb in ((has_res, "结果文件"), (has_src, "论文源文件"), (has_pdf, "最终 PDF")) if not ok]

def collect(project: Path, session: Path | None = None, out_dir: Path | None = None) -> dict[str, Any]:
    project = project.resolve()
    files, rows = walk_files(project), read_trace(project)
    gaps = deliverable_gaps(project, files)
    buckets: dict[str, dict[str, Any]] = {s: {"name": s, "status": "未开始", "files": [], "events": [], "attempt": 0, "missing": []} for s in STAGES}
    for f in files:
        rel = f.relative_to(project).as_posix()
        if (st := stage_of_path(rel)) in buckets: buckets[st]["files"].append(rel)
    for row in rows:
        st = row.get("stage") or SKILL_STAGE.get(str(row.get("skill") or "")) or "实验"
        if st not in buckets: continue
        b = buckets[st]; b["events"].append(row)
        ev = str(row.get("event") or "end"); cs = canon_status(row.get("status"), ev)
        if ev == "start": b["attempt"] += 1; b["status"] = "进行中"
        else:
            b["attempt"] = max(1, b["attempt"])
            if cs == "完成" and st in GATED_STAGES and gaps: b["status"], b["missing"] = "缺成果", list(gaps)
            else: b["status"] = cs
    for b in buckets.values():
        if b["status"] == "未开始" and b["files"]: b["status"] = "完成" if (b["name"] not in GATED_STAGES or not gaps) else "进行中"
    man_path, questions = project / "outputs" / "results-manifest.json", {}
    if man_path.is_file():
        try:
            obj = json.loads(man_path.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and isinstance(obj.get("questions"), dict): questions = obj["questions"]
        except (OSError, json.JSONDecodeError): pass
    return {"project": str(project), "generated": now_iso(), "gaps": gaps, "stages": [buckets[s] for s in STAGES], "questions": questions}

def stage_bar(data: dict[str, Any]) -> str: return " · ".join(f"{ICON.get(s['status'], '⬜')}{s['name']}" for s in data["stages"])

def render_text(data: dict[str, Any]) -> str:
    lines = [f"奇门流程时间线 · {data['project']}", stage_bar(data)]
    if data.get("gaps"): lines.append("⚠ 尚缺成果：" + "、".join(data["gaps"]))
    lines.extend(f"  {ICON.get(s['status'], '⬜')} {s['name']} [{s['status']}] 文件={len(s['files'])} 记录={len(s['events'])}" for s in data["stages"])
    return "\n".join(lines)

def render_html(data: dict[str, Any], watch_seconds: int = 0) -> str:
    e, cards = html.escape, []
    for i, s in enumerate(data["stages"], 1):
        fl = "".join(f"<li>{e(p)}</li>" for p in s["files"][:12]) or "<li>无</li>"
        evs = "".join(f"<li>{e(str(r.get('time',''))[:16])} [{e(str(r.get('status','')))}] {e(str(r.get('note') or r.get('skill') or ''))}</li>" for r in s["events"][-10:]) or "<li>无</li>"
        cards.append(f'<div class="card {e(s["status"])}"><h2>{i}. {e(s["name"])}<span>{ICON.get(s["status"],"⬜")} {e(s["status"])}</span></h2><div>产出文件（{len(s["files"])}）</div><ul>{fl}</ul><details><summary>过程记录（{len(s["events"])} 条）</summary><ul>{evs}</ul></details></div>')
    meta = f'<meta http-equiv="refresh" content="{int(watch_seconds)}">' if watch_seconds > 0 else ""
    warn = f'<div class="warn">⚠ 尚缺核心交付物：{e("、".join(data["gaps"]))}</div>' if data.get("gaps") else ""
    return f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">{meta}<title>奇门时间线</title><style>{_CSS}</style></head><body><header><h1>奇门流程时间线</h1><div>{e(data["project"])} · {e(data["generated"])}</div><div class="bar">{e(stage_bar(data))}</div></header>{warn}<div class="lanes">{"".join(cards)}</div></body></html>'

def record_cli_trace(project: Path, skill: str, event: str = "end", status: str = "完成", note: str = "", outputs: list[str] | None = None, numbers: dict | None = None) -> None:
    try:
        proj = project.resolve()
        if not proj.is_dir(): return
        row = {"time": now_iso(), "skill": skill, "stage": SKILL_STAGE.get(skill) or "实验", "event": event, "inputs": [], "outputs": list(outputs or []), "numbers": dict(numbers or {}), "status": canon_status(status, event), "note": note, "next": ""}
        with (proj / TRACE).open("a", encoding="utf-8") as fh: fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        (proj / "timeline.html").write_text(render_html(collect(proj)), encoding="utf-8")
    except Exception: return

def _print(s: str) -> None:
    try: sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception: pass
    print(s)

def cmd_trace(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="qimen trace", description="追加一条技能记录并打印聊天进度块")
    ap.add_argument("project", type=Path); ap.add_argument("--skill", required=True); ap.add_argument("--stage", choices=STAGES)
    ap.add_argument("--event", choices=["start", "end"], default="end"); ap.add_argument("--status", default=None)
    ap.add_argument("--note", default=""); ap.add_argument("--inputs", default=""); ap.add_argument("--outputs", default="")
    ap.add_argument("--number", action="append", default=[]); ap.add_argument("--next", default=""); ap.add_argument("--no-html", action="store_true")
    a = ap.parse_args(argv)
    stage, nums = (a.stage or SKILL_STAGE.get(a.skill) or "读题"), {}
    for item in a.number:
        k, _, v = item.partition("=")
        try: nums[k.strip()] = float(v) if ("." in v or "e" in v.lower()) else int(v)
        except ValueError: nums[k.strip()] = v.strip()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    status, warnings = (canon_status(a.status, a.event) if a.status else ("进行中" if a.event == "start" else "完成")), []
    if stage == "排版" and a.event == "end" and status == "完成":
        from .paper_check import check_paper
        outs = split(a.outputs)
        texs, pdfs = [a.project / n for n in outs if Path(n).suffix.lower() == ".tex"], [a.project / n for n in outs if Path(n).suffix.lower() == ".pdf"]
        tex = texs[0] if texs else (pdfs[0].with_suffix(".tex") if pdfs and pdfs[0].with_suffix(".tex").is_file() else a.project / "paper" / "main.tex")
        rep = check_paper(tex, pdf=pdfs[0]) if pdfs else check_paper(tex)
        if rep["status"] == "failed":
            status, a.note = "失败", "排版检查失败：" + "；".join(e for c in rep["checks"] for e in c["errors"])
        warnings = list(rep.get("warnings") or ())
    row = {"time": now_iso(), "skill": a.skill, "stage": stage, "event": a.event, "inputs": split(a.inputs), "outputs": split(a.outputs), "numbers": nums, "status": status, "note": a.note, "next": a.next}
    proj = a.project.resolve(); proj.mkdir(parents=True, exist_ok=True)
    with (proj / TRACE).open("a", encoding="utf-8") as fh: fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    data = collect(proj)
    if not a.no_html:
        try: (proj / "timeline.html").write_text(render_html(data), encoding="utf-8")
        except OSError: pass
    idx = STAGES.index(stage) + 1 if stage in STAGES else "?"
    _print(f"【奇门 {idx}/8 · {stage}】{status}：{a.note or '已记录'}\n" + stage_bar(data))
    for w in warnings: _print(w)
    return 1 if status == "失败" else 0

def cmd_timeline(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="qimen timeline", description="生成奇门流程时间线")
    ap.add_argument("project", type=Path); ap.add_argument("--session", "--dsh-session", dest="session", type=Path)
    ap.add_argument("--out", type=Path); ap.add_argument("--text", action="store_true")
    ap.add_argument("--watch", nargs="?", const=5, default=0, type=int); ap.add_argument("--open", action="store_true")
    a = ap.parse_args(argv)
    proj = a.project.resolve()
    if not proj.is_dir(): _print(f"找不到项目目录：{proj}"); return 2
    out = (a.out or proj / "timeline.html").resolve()
    data = collect(proj, a.session, out.parent)
    if a.text: _print(render_text(data)); return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data, watch_seconds=a.watch), encoding="utf-8")
    _print(f"已生成时间线：{out}\n" + stage_bar(data))
    if a.open: webbrowser.open(out.as_uri())
    return 0

def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "trace": return cmd_trace(args[1:])
    if args and args[0] == "timeline": return cmd_timeline(args[1:])
    return cmd_timeline(args)

if __name__ == "__main__":
    raise SystemExit(main())
