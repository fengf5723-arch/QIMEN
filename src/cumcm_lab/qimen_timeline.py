"""奇门流程可视化：技能记录(qimen-trace.jsonl) + 项目文件 + DeepSeek 会话 -> 阶段进度。

只用标准库，可以直接 `python qimen_timeline.py ...` 运行，也可以 `qimen timeline/trace`。
只读项目内容；唯一写入是 trace 追加一行和 timeline.html（可用 --out 指定位置）。

写作、排版、交付以及整条流程的「完成」不能只凭 end 记录变绿：工作目录里要有结果文件、
论文源（.tex 或 .md）和最终 PDF，缺任何一项就显示「已结束但缺少」。
审查默认在排版之后。没有最终 PDF，或当前 PDF 新于这次审查记录时，审查记「缺少最终 PDF」，不能标完成。
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import decimal
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from . import _timeline_ext
except ImportError:
    import _timeline_ext  # type: ignore[no-redef]

JST = _dt.timezone(_dt.timedelta(hours=9))
STAGES = ["读题", "建模", "实验", "出图", "写作", "排版", "审查", "交付"]
SKILL_STAGE = {
    "qimen-router": "读题", "qimen-selection": "读题", "qimen-analysis": "读题",
    "qimen-modeling": "建模", "qimen-insight": "建模",
    "qimen-experiment": "实验", "qimen-figure": "出图",
    "qimen-argument": "写作", "qimen-trust": "写作",
    "qimen-review": "审查", "qimen-typesetter": "排版", "qimen-delivery": "交付",
}
TRACE = "qimen-trace.jsonl"
SKIP_DIRS = {"qimen", ".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}
IMG = {".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp"}
# 交付和论文阶段宣称完成时，这三类都要在工作目录里真有文件。
GATED_STAGES = ("写作", "审查", "排版", "交付")
_RESULT_EXT = {".csv", ".json", ".xlsx", ".xls", ".tsv", ".parquet"}
_RESULT_DIRS = {"results", "result", "结果", "outputs", "output", "tables"}
_RESULT_NAME_KEYS = ("result", "baseline", "结果", "metrics", "answer")
_EXTRA_AUDIT_JSON_NAMES = {
    "delivery-manifest.json", "visual-audit-report.json", "figure-audit.json", "conversion-audit.json",
}
_PAPER_SRC_EXT = {".tex", ".md", ".docx"}


def _is_audit_json_or_dir(parts: list[str], name: str) -> bool:
    if name in _timeline_ext.AUDIT_JSON_NAMES or name in _EXTRA_AUDIT_JSON_NAMES:
        return True
    return any(p in {"delivery", "visual-audit"} or p.endswith("-visual-audit") for p in parts[:-1])


def now_iso() -> str:
    return _dt.datetime.now(JST).isoformat(timespec="seconds")


def fmt_ms(ms) -> str:
    try:
        return _dt.datetime.fromtimestamp(ms / 1000, JST).strftime("%m-%d %H:%M")
    except (TypeError, ValueError, OSError):
        return ""


def fmt_iso(value) -> str:
    try:
        return _dt.datetime.fromisoformat(str(value)).astimezone(JST).strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)[:16]


# ---------------------------------------------------------------- 阶段判断
def stage_of_path(rel: str) -> str | None:
    """按文件位置和名字猜阶段；猜不出返回 None。"""
    p = rel.replace("\\", "/").lower()
    name = p.rsplit("/", 1)[-1]
    ext = os.path.splitext(name)[1]
    if name == TRACE or name.startswith("timeline"):
        return None
    if p.startswith(("data/", "problem/", "题目/", "inputs/")) or "/raw/" in p:
        return "读题"
    if p.count("/") == 0 and name in ("summary.md", "readme.md") or "/delivery/" in "/" + p or any(
            k in name for k in ("submission", "提交", "交付")):
        return "交付"
    if re.search(r"(^|[_\-.])(review|check|certificates?)([_\-.]|$)", name) or "审查" in name or "audit_paper" in name:
        return "审查"
    if ext == ".pdf" or ext in {".log", ".aux", ".toc"} and "paper" in p or "typeset" in p:
        return "排版"
    if p.startswith("paper/") or "/paper/" in p or ext in {".tex", ".docx", ".bib"} or "论文" in name:
        return "写作"
    if ext in IMG or p.startswith("figures/") or "/figures/" in p or "figure" in name:
        return "出图"
    if any(k in name for k in ("model", "innovation", "ideas", "建模", "plan", "方案")):
        return "建模"
    if (p.startswith(("code/", "src/", "scripts/", "results/", "outputs/tables/", "tables/", "logs/"))
            or (p.startswith(("outputs/", "output/")) and not _is_audit_json_or_dir(p.split("/"), name))
            or ext in {".py", ".m", ".csv", ".tsv", ".ipynb"}
            or any(k in name for k in ("experiment", "result", "baseline", "ablation", "registry", "manifest"))):
        return "实验"
    if p.startswith(("data/", "problem/", "题目/")) or any(k in name for k in ("analysis", "selection", "题面", "读题", "problem")):
        return "读题"
    return None


def walk_files(project: Path, limit: int = 20000) -> list[Path]:
    out: list[Path] = []
    for root, dirs, files in os.walk(project):
        # data/raw 这类输入目录可能有几千个文件，放到最后走，避免挤掉真正的产出
        dirs[:] = sorted((d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")),
                         key=lambda d: (d.lower() in ("data", "raw", "inputs"), d))
        for f in files:
            out.append(Path(root) / f)
            if len(out) >= limit:
                return out
    return out


# ---------------------------------------------------------------- 记录读取
def read_trace(project: Path) -> list[dict]:
    path = project / TRACE
    rows = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line:
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        rows.append(row)
                except ValueError:
                    rows.append({"skill": "?", "stage": "", "status": "损坏", "note": line[:80]})
    return rows


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def scalar_numbers(obj, prefix="", out=None, limit=12):
    """取 JSON 里的数值标量（关键数字候选）。"""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            scalar_numbers(v, f"{prefix}.{k}" if prefix else str(k), out, limit)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:3]):
            scalar_numbers(v, f"{prefix}[{i}]", out, limit)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        leaf = prefix.rsplit(".", 1)[-1].lower()
        if (obj not in (0, 1) and len(out) < limit and "span" not in prefix
                and not _timeline_ext.NOISY_JSON_KEYS.search(leaf)):
            out.append((prefix, obj))
    return out


# 完整数字，左右不能再粘着数字或小数点。12 不会落到 312 或 12.35 里面。
_NUM_TOKEN = re.compile(r"(?<![\d.])([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(%)?(?![\d.])")
_STATUS_CANON = {
    "完成": "完成", "done": "完成", "ok": "完成", "success": "完成", "succeeded": "完成",
    "complete": "完成", "completed": "完成",
    "未产出": "未产出", "no-output": "未产出", "no_output": "未产出", "nooutput": "未产出",
    "失败": "失败", "failed": "失败", "fail": "失败", "failure": "失败",
    "进行中": "进行中", "running": "进行中", "in-progress": "进行中", "in_progress": "进行中",
    "started": "进行中",
}


def canon_status(raw, event: str) -> str:
    """把 trace 里的状态收成 完成 / 未产出 / 失败 / 进行中。`--status failed` 算失败。"""
    key = str(raw or "").strip()
    if not key:
        return "进行中" if event == "start" else "完成"
    return _STATUS_CANON.get(key) or _STATUS_CANON.get(key.lower()) or key


def _as_decimal(value: float | int) -> decimal.Decimal:
    if isinstance(value, float):
        return decimal.Decimal(str(value))
    return decimal.Decimal(int(value))


def _rounded_equal(target: decimal.Decimal, shown_text: str) -> bool:
    """论文里的写法等于目标值按同样小数位四舍五入的结果。

    整数写法只认本身是整数的值，所以 12 对得上 12，对不上 12.345，更对不上 312。
    """
    cleaned = shown_text.replace(",", "")
    try:
        shown = decimal.Decimal(cleaned)
    except decimal.InvalidOperation:
        return False
    if "." not in cleaned and target != target.to_integral_value():
        return False
    digits = len(cleaned.partition(".")[2])
    quantum = decimal.Decimal(1).scaleb(-digits)
    try:
        rounded = target.quantize(quantum, rounding=decimal.ROUND_HALF_UP)
    except decimal.InvalidOperation:
        return False
    return rounded == shown


def number_in_text(text: str, value) -> bool:
    """数字按边界匹配，并认四舍五入、千分位和小于等于 1 的百分数写法。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not text:
        return False
    try:
        target = _as_decimal(value)
    except decimal.InvalidOperation:
        return False
    percent_target = target * 100 if abs(value) <= 1 else None
    for match in _NUM_TOKEN.finditer(text):
        body, pct = match.group(1), match.group(2)
        if pct:
            if percent_target is not None and _rounded_equal(percent_target, body):
                return True
        elif _rounded_equal(target, body):
            return True
    return False


def value_in_paper(val, text: str) -> bool:
    if not text or isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return number_in_text(text, val)
    raw = str(val).strip()
    if not raw:
        return False
    if re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?", raw):
        pct = raw.endswith("%")
        clean_num = raw[:-1].replace(",", "") if pct else raw.replace(",", "")
        if pct:
            try:
                pct_target = decimal.Decimal(clean_num)
                ratio_target = pct_target / decimal.Decimal(100)
            except decimal.InvalidOperation:
                return False
            for match in _NUM_TOKEN.finditer(text):
                body, token_pct = match.group(1), match.group(2)
                if token_pct:
                    if _rounded_equal(pct_target, body):
                        return True
                elif _rounded_equal(ratio_target, body):
                    return True
            return False
        return number_in_text(text, float(clean_num))
    return raw in text


def row_kind(row: dict) -> tuple[str, str]:
    """最新一条算数：event 优先，没有 event 时看 status。"""
    event = str(row.get("event") or "").strip().lower()
    if event == "start":
        return "start", canon_status(row.get("status"), "start")
    if event == "end":
        return "end", canon_status(row.get("status"), "end")
    if not str(row.get("status") or "").strip():
        return "note", ""
    status = canon_status(row.get("status"), "end")
    if status == "进行中":
        return "start", status
    if status in ("完成", "失败", "未产出"):
        return "end", status
    return "note", status


def note_trace_row(state: dict, row: dict) -> None:
    """按文件顺序折叠一个阶段。end 之后再 start，尝试次数加一，结束状态清掉。"""
    stage = row.get("stage") if row.get("stage") in STAGES else SKILL_STAGE.get(str(row.get("skill") or ""))
    if stage not in state:
        return
    slot = state[stage]
    kind, status = row_kind(row)
    if kind == "start":
        open_now = bool(slot["trace_start"]) and slot["trace_end"] is None
        if not open_now:
            slot["attempt"] = int(slot.get("attempt") or 0) + 1
        slot["trace_start"] = True
        slot["trace_end"] = None
        slot["trace_end_time"] = ""
    elif kind == "end":
        if not slot.get("attempt"):
            slot["attempt"] = 1
        slot["trace_start"] = True
        slot["trace_end"] = status
        slot["trace_end_time"] = str(row.get("time") or "")


def paper_value_label(found: bool) -> str:
    return "论文中找到同值" if found else "论文中没找到同值"


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size if path.is_file() else 0
    except OSError:
        return 0


def is_result_file(rel: str) -> bool:
    """结果表或结果数据：results/outputs/tables/结果目录，或文件名标明 result/baseline/结果。输入数据不算。"""
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    ext = os.path.splitext(name)[1]
    if ext not in _RESULT_EXT or name == TRACE or name.startswith("timeline"):
        return False
    parts = low.split("/")
    if _is_audit_json_or_dir(parts, name):
        return False
    if stage_of_path(rel) == "读题":
        return False
    if any(part in _RESULT_DIRS for part in parts[:-1]):
        return True
    stem = os.path.splitext(name)[0]
    return any(key in stem for key in _RESULT_NAME_KEYS)


def is_paper_source(rel: str) -> bool:
    """论文源文件认写作阶段的 .tex / .md / .docx。交付说明、模板和审查稿不算。"""
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    ext = os.path.splitext(name)[1]
    if name.startswith("~$") or "template" in name or "模板" in name:
        return False
    if any(p in low.split("/")[:-1] for p in ("templates", "template")):
        return False
    return ext in _PAPER_SRC_EXT and stage_of_path(rel) == "写作"


def is_final_pdf(rel: str) -> bool:
    """最终 PDF。题面、原始附件和插图 pdf 不算。"""
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    if not name.endswith(".pdf"):
        return False
    parts = low.split("/")
    if any(part in {"figures", "figure"} for part in parts[:-1]):
        return False
    if name.startswith("fig") or "figure" in name:
        return False
    return stage_of_path(rel) in {"排版", "交付"}


def is_final_docx(rel: str) -> bool:
    """最终 Word 论文。模板、临时锁文件和原始附件不算。"""
    return _timeline_ext.is_final_docx(rel, stage_of_path)


def deliverable_gaps(project: Path, files: list[Path]) -> list[str]:
    """按固定顺序返回还没在目录里看到的成果名称。空文件不算。"""
    has_result = has_paper = has_pdf = False
    for f in files:
        if _file_size(f) <= 0:
            continue
        rel = f.relative_to(project).as_posix()
        has_result = has_result or is_result_file(rel)
        has_paper = has_paper or is_paper_source(rel)
        has_pdf = has_pdf or is_final_pdf(rel) or is_final_docx(rel)
    missing = []
    if not has_result:
        missing.append("结果文件")
    if not has_paper:
        missing.append("论文源文件")
    if not has_pdf:
        missing.append("最终 PDF")
    return missing


def review_covers_current_pdf(project: Path, files: list[Path], end_time) -> bool:
    """这次审查结束不早于当前最终成品（优先 PDF，纯 Word 项目看最终 .docx）。"""
    pdf_targets = [f for f in files if _file_size(f) > 0 and is_final_pdf(f.relative_to(project).as_posix())]
    targets = pdf_targets or [f for f in files if _file_size(f) > 0 and is_final_docx(f.relative_to(project).as_posix())]
    latest = None
    for f in targets:
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        latest = mtime if latest is None else max(latest, mtime)
    if latest is None or not end_time:
        return False
    try:
        ended = _dt.datetime.fromisoformat(str(end_time)).timestamp()
    except ValueError:
        return False
    # 1 秒只吸收先写出 PDF、随即写入审查记录时的时钟差。PDF 明显更新仍算未覆盖。
    return ended + 1.0 >= latest


def paper_text(project: Path, files: list[Path]) -> str:
    parts = []
    for f in files:
        rel = f.relative_to(project).as_posix()
        suf = f.suffix.lower()
        if suf in {".tex", ".md"} and stage_of_path(rel) == "写作" and _file_size(f) < 3_000_000:
            try:
                parts.append(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        elif suf == ".docx" and is_final_docx(rel):
            docx_txt = _timeline_ext.read_docx_text(f)
            if docx_txt:
                parts.append(docx_txt)
    return "\n".join(parts)


def read_registry(project: Path) -> list[dict]:
    rows = []
    for path in list(project.glob("experiment-registry.csv")) + list(project.glob("*/experiment-registry.csv")):
        try:
            with path.open(encoding="utf-8-sig", newline="") as fh:
                rows += [dict(r) for r in csv.DictReader(fh)]
        except (OSError, csv.Error):
            pass
    return rows


def qimen_status(project: Path):
    if not (project / "qimen-project.json").is_file():
        return None
    try:
        from cumcm_lab.qimen_project import status  # type: ignore
        return status(project)
    except Exception as exc:  # 状态读取失败不影响时间线
        return {"错误": str(exc)}


# ---------------------------------------------------------------- 多宿主会话支持（DeepSeek / Codex / Antigravity）
def find_zstd() -> str | None:
    return _timeline_ext._find_zstd()


def session_lines(session: Path) -> list[str]:
    """读取会话（DeepSeek / Codex / Antigravity）：原文件只读。"""
    return _timeline_ext.read_session_lines(session)


def find_session(project: Path, sessions_root: Path | None = None) -> Path | None:
    """在 DeepSeek / Codex / Antigravity 会话目录里找匹配当前项目的最新会话。"""
    return _timeline_ext.find_any_session(project, sessions_root)


def parse_session(lines: list[str], project: Path) -> dict:
    return _timeline_ext.parse_multi_session(lines, project, SKILL_STAGE, stage_of_path)


# ---------------------------------------------------------------- 汇总
def collect(project: Path, session_dir: Path | None = None, out_dir: Path | None = None) -> dict:
    project = project.resolve()
    out_dir = (out_dir or project).resolve()
    files = walk_files(project)
    trace = read_trace(project)
    stages = {s: {"name": s, "files": [], "images": [], "skills": [], "events": [], "numbers": [],
                  "trace_start": False, "trace_end": None, "trace_end_time": "", "attempt": 0,
                  "missing": []} for s in STAGES}

    def link(p: Path) -> str:
        try:
            return Path(os.path.relpath(p, out_dir)).as_posix()
        except ValueError:
            return p.as_uri()

    for f in files:
        rel = f.relative_to(project).as_posix()
        st = stage_of_path(rel)
        if not st:
            continue
        item = {"rel": rel, "href": link(f), "mtime": f.stat().st_mtime}
        stages[st]["files"].append(item)
        if f.suffix.lower() in IMG and st != STAGES[0]:
            stages[st]["images"].append(item)
    text = paper_text(project, files)
    manifest_nums, paper_audit = _timeline_ext.collect_authoritative_evidence(project, text, value_in_paper)
    manifest_srcs = {n["src"] for n in manifest_nums if n.get("src")}
    for mn in manifest_nums[:16]:
        stages["实验"]["numbers"].append(mn)
    # 关键数字：优先权威 results-manifest，其余从 results/*.json 和创新记录补充
    for f in files:
        rel = f.relative_to(project).as_posix()
        if rel in manifest_srcs or f.name.lower() in _timeline_ext.AUDIT_JSON_NAMES:
            continue
        if f.suffix.lower() == ".json" and stage_of_path(rel) in ("实验", "建模") and f.stat().st_size < 2_000_000:
            obj = load_json(f)
            for key, val in scalar_numbers(obj, limit=4):
                stg = stages[stage_of_path(rel)]
                if len(stg["numbers"]) < 14:
                    stg["numbers"].append({"src": rel, "key": key, "value": val,
                                           "in_paper": value_in_paper(val, text)})
    for row in trace:
        st = row.get("stage") if row.get("stage") in STAGES else SKILL_STAGE.get(str(row.get("skill")))
        if not st:
            continue
        s = stages[st]
        if row.get("skill") and row["skill"] not in s["skills"]:
            s["skills"].append(row["skill"])
        ev = str(row.get("event") or "")
        note_trace_row(stages, row)
        for key, val in (row.get("numbers") or {}).items() if isinstance(row.get("numbers"), dict) else []:
            s["numbers"].insert(0, {"src": TRACE, "key": key, "value": val,
                                    "in_paper": value_in_paper(val, text)})
        s["events"].append({"when": fmt_iso(row.get("time", "")), "sort": str(row.get("time", "")),
                            "text": f"【记录】{row.get('skill', '')} {ev or ''} {row.get('status', '')}：{row.get('note', '')}".strip(),
                            "kind": "trace"})
    sess = None
    if session_dir:
        try:
            sess = parse_session(session_lines(session_dir), project)
        except Exception as exc:
            sess = {"error": str(exc), "harness": "会话", "events": [], "skills": [], "subagents": 0}
        sess_harness = sess.get("harness") or "DeepSeek"
        for ev in sess["events"]:
            st = ev.get("stage")
            if st:
                s = stages[st]
                if ev.get("skill") and ev["skill"] not in s["skills"]:
                    s["skills"].append(ev["skill"])
                when_str = ev.get("when") or fmt_ms(ev.get("time"))
                s["events"].append({"when": when_str, "sort": when_str,
                                    "text": f"【{sess_harness}】" + ev["text"], "kind": "session"})
    questions = _timeline_ext.collect_questions(project, files, text, stage_of_path, value_in_paper)
    registry = read_registry(project)
    if registry:
        stages["实验"]["events"].append({"when": "", "sort": "", "kind": "trace",
                                        "text": f"实验登记表 {len(registry)} 行"})
    # 状态。有 qimen-trace.jsonl 时，没写 end 的阶段只能是进行中或未开始，文件只作证据。
    # 完全没有 trace 时，按文件猜的阶段标成推测，不用 ✅。
    has_trace = (project / TRACE).is_file()
    last = -1
    for i, s in enumerate(STAGES):
        st = stages[s]
        st["events"].sort(key=lambda e: e["sort"])
        st["files"].sort(key=lambda x: x["mtime"])
        if st["trace_end"]:
            te = canon_status(st["trace_end"], "end")
            st["status"] = te if te in ("未产出", "失败") else "完成"
        elif st["trace_start"]:
            st["status"] = "进行中"
        elif st["files"] and not has_trace:
            st["status"] = "有产出"
        else:
            st["status"] = "未开始"
        if st["status"] != "未开始":
            last = i
    if not has_trace:
        for i, s in enumerate(STAGES):
            st = stages[s]
            if i == last and st["status"] == "有产出":
                st["status"] = "推测"
            elif i < last and st["status"] == "未开始":
                st["status"] = "无证据"
            elif i < last and st["status"] == "有产出":
                st["status"] = "推测"
    # 写作、排版、交付的「完成」必须对得上目录里的三类成果，不能只凭 end。
    # 审查默认在最终 PDF 之后：没有 PDF，或当前 PDF 新于这次审查，都记「缺少最终 PDF」。
    gaps = deliverable_gaps(project, files)
    for s in GATED_STAGES:
        st = stages[s]
        if st["status"] == "完成" and gaps:
            st["status"] = "缺成果"
            st["missing"] = list(gaps)
    review = stages["审查"]
    if review["status"] == "完成" and not review_covers_current_pdf(project, files, review.get("trace_end_time")):
        review["status"] = "缺成果"
        missing = list(review.get("missing") or [])
        if "最终 PDF" not in missing:
            missing.append("最终 PDF")
        review["missing"] = missing
    if any(stages[s]["status"] == "缺成果" for s in GATED_STAGES):
        shown = list(gaps)
        for name in stages["审查"].get("missing") or []:
            if name not in shown:
                shown.append(name)
        overall, missing_artifacts = "缺成果", shown
    elif all(stages[s]["status"] == "完成" for s in STAGES):
        overall, missing_artifacts = "完成", []
    else:
        overall, missing_artifacts = "未完成", []
    for s in STAGES:
        stages[s]["no_skill"] = not stages[s]["skills"] and stages[s]["status"] != "未开始"
    return {"project": str(project), "generated": now_iso(), "stages": [stages[s] for s in STAGES],
            "trace_count": len(trace), "registry_rows": len(registry), "session": sess,
            "status": qimen_status(project), "has_paper_text": bool(text), "has_trace_file": has_trace,
            "overall_status": overall, "missing_artifacts": missing_artifacts,
            "questions": questions, "paper_audit": paper_audit}


ICON = {"完成": "✅", "进行中": "▶", "有产出": "❔", "未开始": "⬜", "无证据": "❔",
        "未产出": "⚠", "失败": "❌", "推测": "❔", "缺成果": "⚠"}


def stage_status_text(stage: dict) -> str:
    if stage.get("status") == "缺成果":
        text = "已结束但缺少：" + "、".join(stage.get("missing") or [])
    else:
        text = stage["status"]
    attempt = int(stage.get("attempt") or 0)
    if attempt > 1:
        text += f" · 第{attempt}次"
    return text


def stage_bar(data: dict) -> str:
    return " ".join(ICON[s["status"]] + s["name"] for s in data["stages"])


def _question_line(q: dict) -> str:
    checks = (("基线", q.get("baseline")), ("结果", q.get("result")), ("验证", q.get("validation")),
              ("配图", q.get("figure")), ("入文", q.get("in_paper")))
    tags = " ".join(f"{name}{'✓' if ok else '·'}" for name, ok in checks)
    head = f" ({q['headline']})" if q.get("headline") else ""
    return f"{q['id']} [{tags}]{head}"


def render_text(data: dict) -> str:
    lines = [f"奇门进度 · {data['project']}", stage_bar(data)]
    if data.get("overall_status") == "缺成果" and data.get("missing_artifacts"):
        lines.append("⚠ 已结束但缺少：" + "、".join(data["missing_artifacts"]))
    lines.append("")
    sess = data.get("session")
    for i, s in enumerate(data["stages"], 1):
        files = s["files"]
        skills = "、".join(s["skills"]) if s["skills"] else ("未调用奇门技能" if s["status"] != "未开始" else "-")
        shown = stage_status_text(s)
        if s["status"] == "缺成果":
            shown = "⚠ " + shown
        lines.append(f"{i}/8 {s['name']}  [{shown}]  技能：{skills}  产出：{len(files)} 个文件")
        for f in files[-3:]:
            lines.append(f"    · {f['rel']}")
        for n in s["numbers"][:3]:
            lines.append(f"    # {n['key']} = {n['value']}  ({paper_value_label(n['in_paper'])})")
    if data.get("questions"):
        lines.append("")
        lines.append("分问闭环：" + "  |  ".join(_question_line(q) for q in data["questions"]))
    audit = data.get("paper_audit") or {}
    if audit.get("present"):
        lines.append("论文核验：" + "；".join(audit.get("items") or []))
    lines.append("")
    lines.append(f"技能记录 {data['trace_count']} 条；实验登记 {data['registry_rows']} 行")
    if sess:
        h_name = sess.get("harness") or "DeepSeek"
        if sess.get("error"):
            lines.append(f"{h_name} 会话读取失败：" + sess["error"])
        else:
            sk = sorted(set(sess["skills"]))
            lines.append(f"{h_name} 会话：调用技能 {('、'.join(sk)) or '无'}；子代理 {sess['subagents']} 个；工具事件 {len(sess['events'])} 条")
    if not data.get("has_trace_file"):
        lines.append("⚠ 没有 qimen-trace.jsonl：说明 agent 没按奇门流程记录，阶段是按文件猜的。")
    return "\n".join(lines)


CSS = """
body{font-family:"Microsoft YaHei","PingFang SC",sans-serif;margin:0;background:#f5f6f8;color:#222}
header{background:#1f2a44;color:#fff;padding:16px 24px}header h1{margin:0;font-size:20px}
header .sub{opacity:.75;font-size:13px;margin-top:4px}.bar{font-size:18px;margin-top:10px;letter-spacing:1px}
.warn{background:#fff4e5;border-left:4px solid #f59e0b;padding:10px 16px;margin:12px 24px;border-radius:4px}
.panel{background:#fff;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,.08);padding:12px 16px;margin:12px 24px}
.panel h2{font-size:15px;margin:0 0 8px;color:#1f2a44}.qgrid{display:flex;flex-wrap:wrap;gap:10px}
.qcard{border:1px solid #e5e7eb;border-radius:6px;padding:8px 12px;background:#fafbfc;min-width:210px}
.qtitle{font-weight:bold;font-size:14px;margin-bottom:6px;color:#111827}.qtitle span{font-weight:normal;font-size:12px;color:#2563eb;margin-left:6px}
.qpills{display:flex;gap:4px;flex-wrap:wrap}.qpill{font-size:12px;padding:2px 6px;border-radius:4px}
.qpill.ok{background:#dcfce7;color:#166534}.qpill.no{background:#f3f4f6;color:#6b7280}
.audit-list{display:flex;flex-wrap:wrap;gap:10px;font-size:13px}.audit-item{background:#f8fafc;border:1px solid #e2e8f0;border-radius:4px;padding:4px 10px}
.lanes{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;padding:14px 24px}
@media(max-width:1200px){.lanes{grid-template-columns:repeat(2,1fr)}}
.card{background:#fff;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,.1);padding:12px 14px;border-top:5px solid #ccc}
.card.完成{border-color:#16a34a}.card.进行中{border-color:#2563eb}.card.无证据,.card.推测,.card.有产出{border-color:#9ca3af}
.card.未产出,.card.缺成果{border-color:#d97706}.card.失败{border-color:#991b1b}.card h2{font-size:17px;margin:0 0 6px}.tag{font-size:12px;padding:2px 8px;border-radius:10px;background:#eee;margin-left:6px}
.skill{color:#2563eb;font-size:13px}.noskill{color:#b45309;font-size:13px;font-weight:bold}
ul{padding-left:18px;margin:4px 0;font-size:13px}li{margin:2px 0;word-break:break-all}
.num.ok{color:#16a34a}.num.no{color:#b91c1c}.thumbs img{max-width:31%;max-height:90px;margin:2px;border:1px solid #ddd}
details{font-size:13px;margin-top:6px}summary{cursor:pointer;color:#555}.ev{color:#444}.ev small{color:#888}
h3{font-size:13px;margin:8px 0 2px;color:#555}
"""


def render_html(data: dict, watch_seconds: int = 0) -> str:
    e = html.escape
    sess = data.get("session")
    warn = []
    if not data.get("has_trace_file"):
        warn.append("没有技能记录（qimen-trace.jsonl）：这一轮 agent 没有按奇门流程留痕，下面的阶段是按文件位置推测的。")
    if sess and not sess.get("error"):
        h_name = sess.get("harness") or "DeepSeek"
        sk = sorted(set(sess["skills"]))
        q = [s for s in sk if s.startswith("qimen-")]
        warn.append(f"{h_name} 会话里调用过的技能：{'、'.join(sk) or '无'}（奇门技能 {len(q)} 个），子代理 {sess['subagents']} 个。")
    elif sess:
        h_name = sess.get("harness") or "DeepSeek"
        warn.append(f"{h_name} 会话读取失败：" + sess["error"])
    if data.get("overall_status") == "缺成果" and data.get("missing_artifacts"):
        warn.append("⚠ 已结束但缺少：" + "、".join(data["missing_artifacts"]))
    q_html = ""
    if data.get("questions"):
        q_cards = []
        for q in data["questions"]:
            checks = (("基线", q.get("baseline")), ("结果", q.get("result")), ("验证", q.get("validation")),
                      ("配图", q.get("figure")), ("入文", q.get("in_paper")))
            pills = "".join(f'<span class="qpill {"ok" if ok else "no"}">{name}{"✓" if ok else "·"}</span>' for name, ok in checks)
            hl = f'<span>{e(q["headline"])}</span>' if q.get("headline") else ""
            q_cards.append(f'<div class="qcard"><div class="qtitle">{e(q["id"])}{hl}</div><div class="qpills">{pills}</div></div>')
        q_html = f'<div class="panel"><h2>分问闭环看板</h2><div class="qgrid">{"".join(q_cards)}</div></div>'
    audit = data.get("paper_audit") or {}
    audit_html = ""
    if audit.get("present"):
        items = "".join(f'<div class="audit-item">{e(it)}</div>' for it in audit.get("items") or [])
        audit_html = f'<div class="panel"><h2>论文保真与核验</h2><div class="audit-list">{items}</div></div>'
    cards = []
    for i, s in enumerate(data["stages"], 1):
        sk = (f'<div class="skill">技能：{e("、".join(s["skills"]))}</div>' if s["skills"] else
              ('<div class="noskill">⚠ 未调用奇门技能</div>' if s["no_skill"] else '<div class="skill">-</div>'))
        files = "".join(f'<li><a href="{e(f["href"])}">{e(f["rel"])}</a></li>' for f in s["files"][-12:])
        more = f"<li>……共 {len(s['files'])} 个</li>" if len(s["files"]) > 12 else ""
        nums = "".join(
            f'<li class="num {"ok" if n["in_paper"] else "no"}">{e(str(n["key"]))} = {e(str(n["value"]))} '
            f'{e(paper_value_label(n["in_paper"]))}<br><small>{e(n["src"])}</small></li>'
            for n in s["numbers"][:8])
        thumbs = "".join(f'<a href="{e(m["href"])}"><img src="{e(m["href"])}" title="{e(m["rel"])}"></a>'
                         for m in s["images"][-6:])
        evs = "".join(f'<li class="ev"><small>{e(v["when"])}</small> {e(v["text"])}</li>' for v in s["events"][-40:])
        cards.append(
            f'<div class="card {e(s["status"])}"><h2>{i}. {e(s["name"])}<span class="tag">{ICON[s["status"]]} {e(stage_status_text(s))}</span></h2>'
            f'{sk}<h3>产出文件（{len(s["files"])}）</h3><ul>{files or "<li>无</li>"}{more}</ul>'
            + (f'<h3>关键数字</h3><ul>{nums}</ul>' if nums else "")
            + (f'<div class="thumbs">{thumbs}</div>' if thumbs else "")
            + f'<details><summary>过程记录（{len(s["events"])} 条）</summary><ul>{evs or "<li>无</li>"}</ul></details></div>')
    status = data.get("status")
    st_html = (f'<details style="margin:0 24px 24px"><summary>qimen status</summary><pre>{e(json.dumps(status, ensure_ascii=False, indent=1))}</pre></details>'
               if status else "")
    refresh_meta = f'<meta http-equiv="refresh" content="{int(watch_seconds)}">' if watch_seconds and watch_seconds > 0 else ""
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">{refresh_meta}<title>奇门时间线</title><style>{CSS}</style></head><body>'
            f'<header><h1>奇门流程时间线</h1><div class="sub">{e(data["project"])} · 生成于 {e(data["generated"])}（日本时间）</div>'
            f'<div class="bar">{e(stage_bar(data))}</div></header>'
            + "".join(f'<div class="warn">{e(w)}</div>' for w in warn)
            + q_html + audit_html
            + f'<div class="lanes">{"".join(cards)}</div>{st_html}</body></html>')


# ---------------------------------------------------------------- trace 写入
def record_cli_trace(
    project: Path, skill: str, event: str = "end", status: str = "完成", note: str = "",
    outputs: list[str] | None = None, numbers: dict | None = None,
) -> None:
    """供 qimen CLI 在真实项目执行后静默写入留痕并刷新 timeline.html（不向 stdout 输出）。"""
    try:
        project = project.resolve()
        if not project.is_dir():
            return
        stage = SKILL_STAGE.get(skill) or "实验"
        canon = canon_status(status, event)
        row = {
            "time": now_iso(), "skill": skill, "stage": stage, "event": event,
            "inputs": [], "outputs": list(outputs or []), "numbers": dict(numbers or {}),
            "status": canon, "note": note, "next": "",
        }
        with (project / TRACE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        data = collect(project)
        (project / "timeline.html").write_text(render_html(data), encoding="utf-8")
    except Exception:
        return


def progress_block(skill: str, stage: str, event: str, note: str, outputs, numbers, next_step: str, bar: str,
                   status: str = "完成", attempt: int = 1, missing: list | None = None) -> str:
    idx = STAGES.index(stage) + 1 if stage in STAGES else "?"
    canon = canon_status(status, event)
    if event == "start":
        nth = f"（第{attempt}次）" if attempt > 1 else ""
        head = f"【奇门 {idx}/8 · {stage} · {skill}】开始{nth}：{note}"
    elif missing:
        head = f"【奇门 {idx}/8 · {stage}】⚠ 已结束但缺少：{'、'.join(missing)}"
    elif canon == "失败":
        head = f"【奇门 {idx}/8 · {stage}】失败：{note or '未说明'}"
    else:
        if outputs:
            out = "、".join(outputs)
        elif canon == "未产出":
            out = "无（原因：" + (note or "未说明") + "）"
        else:
            out = "无文件产出"
        nums = "；".join(f"{k}={v}" for k, v in numbers.items()) if numbers else "无"
        head = f"【奇门 {idx}/8 · {stage}】完成：产出 {out} / 关键数字 {nums}；下一步：{next_step or '未定'}"
    return head + "\n" + bar


def cmd_trace(argv) -> int:
    ap = argparse.ArgumentParser(prog="qimen trace", description="追加一条技能记录并打印聊天进度块")
    ap.add_argument("project", type=Path)
    ap.add_argument("--skill", required=True)
    ap.add_argument("--stage", choices=STAGES)
    ap.add_argument("--event", choices=["start", "end"], default="end")
    ap.add_argument("--status", default=None, help="完成 / 未产出 / 失败（也接受 failed）；start 时可省略")
    ap.add_argument("--note", default="")
    ap.add_argument("--inputs", default="", help="逗号分隔")
    ap.add_argument("--outputs", default="", help="逗号分隔，相对项目目录")
    ap.add_argument("--number", action="append", default=[], help="关键数字 名称=值，可重复")
    ap.add_argument("--next", default="")
    ap.add_argument("--no-html", action="store_true", help="只追加记录，不自动刷新 timeline.html")
    a = ap.parse_args(argv)
    stage = a.stage or SKILL_STAGE.get(a.skill) or "读题"
    nums = {}
    for item in a.number:
        k, _, v = item.partition("=")
        try:
            nums[k.strip()] = float(v) if "." in v or "e" in v.lower() else int(v)
        except ValueError:
            nums[k.strip()] = v.strip()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    status = canon_status(a.status, a.event) if a.status else ("进行中" if a.event == "start" else "完成")
    if a.event == "end" and status not in ("完成", "未产出", "失败"):
        status = "完成"
    warnings = []
    # A typesetting completion is earned by checking the current source and PDF.
    if stage == "排版" and a.event == "end" and status == "完成":
        try:
            from cumcm_lab.paper_check import check_paper
        except ModuleNotFoundError:
            from paper_check import check_paper
        output_items = split(a.outputs)
        tex_outputs = [a.project / name for name in output_items if Path(name).suffix.lower() == ".tex"]
        pdf_outputs = [a.project / name for name in output_items if Path(name).suffix.lower() == ".pdf"]
        if tex_outputs:
            tex = tex_outputs[0]
        elif pdf_outputs and pdf_outputs[0].with_suffix(".tex").is_file():
            tex = pdf_outputs[0].with_suffix(".tex")
        else:
            tex = a.project / "paper" / "main.tex"
        report = check_paper(tex, pdf=pdf_outputs[0]) if pdf_outputs else check_paper(tex)
        if report["status"] == "failed":
            status = "失败"
            a.note = "排版检查失败：" + "；".join(
                error for check in report["checks"] for error in check["errors"])
        warnings = report["warnings"]
    row = {"time": now_iso(), "skill": a.skill, "stage": stage, "event": a.event, "inputs": split(a.inputs),
           "outputs": split(a.outputs), "numbers": nums, "status": status, "note": a.note, "next": a.next}
    project = a.project.resolve()
    project.mkdir(parents=True, exist_ok=True)
    with (project / TRACE).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    data = collect(project)
    if not a.no_html:
        try:
            (project / "timeline.html").write_text(render_html(data), encoding="utf-8")
        except OSError:
            pass
    info = next((s for s in data["stages"] if s["name"] == stage), None)
    attempt = int(info.get("attempt") or 1) if info else 1
    missing = list(info.get("missing") or []) if info and info.get("status") == "缺成果" else None
    _print(progress_block(a.skill, stage, a.event, a.note, row["outputs"], nums, a.next, stage_bar(data), status, attempt, missing))
    for warning in warnings:
        _print(warning)
    return 1 if status == "失败" else 0


def _print(s: str) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    print(s)


def cmd_timeline(argv) -> int:
    ap = argparse.ArgumentParser(prog="qimen timeline", description="生成奇门流程时间线")
    ap.add_argument("project", type=Path)
    ap.add_argument("--session", "--dsh-session", dest="session", type=Path,
                    help="会话目录或文件（支持 DeepSeek / Codex / Antigravity）；auto=自动匹配")
    ap.add_argument("--out", type=Path, help="HTML 输出路径，默认 <项目>/timeline.html")
    ap.add_argument("--text", action="store_true", help="只在终端打印进度条和各阶段摘要")
    ap.add_argument("--watch", nargs="?", const=5, default=0, type=int,
                    help="在 HTML 中写入自动刷新秒数（默认 5 秒，纯 HTML 无脚本）")
    ap.add_argument("--open", action="store_true", help="生成后用浏览器打开")
    a = ap.parse_args(argv)
    project = a.project.resolve()
    if not project.is_dir():
        _print(f"找不到项目目录：{project}")
        return 2
    session = a.session
    if session is not None and str(session) == "auto":
        session = find_session(project)
    out = (a.out or project / "timeline.html").resolve()
    data = collect(project, session, out.parent)
    if a.text:
        _print(render_text(data))
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data, watch_seconds=max(0, int(a.watch or 0))), encoding="utf-8")
    _print(stage_bar(data) + "\n已生成：" + str(out))
    if a.open:
        os.startfile(str(out)) if hasattr(os, "startfile") else None  # type: ignore[attr-defined]
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "trace":
        return cmd_trace(argv[1:])
    if argv and argv[0] == "timeline":
        argv = argv[1:]
    return cmd_timeline(argv)


if __name__ == "__main__":
    raise SystemExit(main())
