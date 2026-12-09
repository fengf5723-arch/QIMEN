"""Stdlib-only extensions for QIMEN timeline: multi-harness sessions, DOCX, manifests, and per-question matrix."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Callable

JST = _dt.timezone(_dt.timedelta(hours=9))
CN_NUM_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
NUM_CN_MAP = {v: k for k, v in CN_NUM_MAP.items()}
NOISY_JSON_KEYS = re.compile(
    r"(^|_)(id|seq|index|idx|rank|start|end|line|version|schema|count|page|seed|random_state|"
    r"fold|folds|n_splits|max_iter|epochs|port|timeout|timestamp|year|month|day)s?($|_)|\[",
    re.I,
)
AUDIT_JSON_NAMES = {
    "paper-fidelity.json", "claim-evidence-ledger.json", "review.json",
    "artifact-index.json", "warnings.json", "qimen-project.json", "qimen-latest.json",
}
_Q_FILE_RE = re.compile(r"(?:^|[/_\-.])(?:q|prob|question|问|问题)[_\-]?([1-6])(?:$|[/_\-.])", re.I)
_Q_CN_FILE_RE = re.compile(r"问题([一二三四五六])")
_SKILL_PATH_RE = re.compile(r"[/\\](qimen-[a-z0-9-]+)[/\\]SKILL\.md\b", re.I)
_SKILL_TOKEN_RE = re.compile(
    r"\b(qimen-(?:router|selection|analysis|modeling|insight|experiment|figure|argument|trust|review|typesetter|delivery|coach))\b"
)
_APPLY_PATCH_FILE_RE = re.compile(r"\*\*\*\s+(?:Update|Add)\s+File:\s+([^\r\n]+)")
_DSH_HEX_RE = re.compile(r"~([0-9A-Fa-f]{4})")
_SKELETON_STRIP_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")


def read_docx_text(path: Path) -> str:
    """Extract plain text from a .docx archive using stdlib zipfile + ElementTree."""
    try:
        if not path.is_file() or path.stat().st_size <= 0 or path.stat().st_size > 15_000_000:
            return ""
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
        paragraphs: list[str] = []
        for elem in root.iter():
            if elem.tag.rsplit("}", 1)[-1] == "p":
                chunks = [t.text for t in elem.iter() if t.tag.rsplit("}", 1)[-1] == "t" and t.text]
                if chunks:
                    paragraphs.append("".join(chunks))
        return "\n".join(paragraphs)
    except Exception:
        return ""


def is_final_docx(rel: str, stage_of_path_fn: Callable[[str], str | None]) -> bool:
    """True when rel is a non-template, non-raw Word paper deliverable."""
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    if not name.endswith(".docx") or name.startswith("~$"):
        return False
    if any(p in low.split("/")[:-1] for p in ("data", "raw", "templates", "template", "inputs")):
        return False
    if "template" in name or "模板" in name:
        return False
    return stage_of_path_fn(rel) in {"写作", "排版", "交付"} or low.startswith("outputs/")


def _canon_qid(raw: str) -> str | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if s in CN_NUM_MAP:
        return f"Q{CN_NUM_MAP[s]}"
    m = re.fullmatch(r"(?:q|prob|question|问|问题)?[_\-\s]*([1-6])", s, re.I)
    if m:
        return f"Q{m.group(1)}"
    m2 = re.fullmatch(r"问题([一二三四五六])", s)
    if m2:
        return f"Q{CN_NUM_MAP[m2.group(1)]}"
    if re.fullmatch(r"[A-Za-z0-9_-]{1,16}", s):
        return s.upper() if s.lower().startswith("q") else s
    return None


def _load_json_safe(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _first_existing_json(project: Path, candidates: list[str]) -> tuple[str | None, dict | None]:
    for rel in candidates:
        p = project / rel
        if p.is_file():
            obj = _load_json_safe(p)
            if isinstance(obj, dict):
                return rel, obj
    return None, None


def _latest_glob_json(project: Path, pattern: str) -> tuple[str | None, dict | None]:
    matches = sorted((p for p in project.glob(pattern) if p.is_file()), key=lambda item: item.stat().st_mtime, reverse=True)
    for p in matches:
        obj = _load_json_safe(p)
        if isinstance(obj, dict):
            return p.relative_to(project).as_posix(), obj
    return None, None


def _is_num(val: object) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _extract_q_nums(q_val: dict) -> list[tuple[str, int | float]]:
    """Extract authoritative numeric pairs across prediction/optimization/statistics/evaluation schemas."""
    out: list[tuple[str, int | float]] = []
    seen: set[str] = set()

    def push(k: str, v: object) -> None:
        if _is_num(v) and k not in seen and not NOISY_JSON_KEYS.search(k.rsplit(".", 1)[-1]):
            seen.add(k)
            out.append((k, v))  # type: ignore[arg-type]

    for dict_key in ("metrics", "headline_metrics", "key_metrics"):
        d = q_val.get(dict_key)
        if isinstance(d, dict):
            for mk, mv in d.items():
                push(str(mk), mv)
    for dk in ("objective_value", "objective", "best_value", "relative_gap", "ahp_consistency_ratio", "p_value", "effect_size"):
        push(dk, q_val.get(dk))
    for dict_key in ("key_results", "primary_results"):
        d = q_val.get(dict_key)
        if isinstance(d, dict):
            for k, v in d.items():
                if _is_num(v):
                    push(str(k), v)
                elif isinstance(v, dict):
                    for sk, sv in v.items():
                        push(f"{k}.{sk}", sv)
    top_objs = q_val.get("top_objects")
    if isinstance(top_objs, list) and top_objs and isinstance(top_objs[0], dict):
        top0 = top_objs[0]
        for tk in ("score", "closeness", "value", "composite_score"):
            if _is_num(top0.get(tk)):
                push(f"top1_{tk}", top0[tk])
                break
    rs = q_val.get("rank_stability")
    if isinstance(rs, dict):
        for rk in ("spearman", "kendall", "min_spearman", "mean_spearman"):
            push(f"rank_{rk}", rs.get(rk))
    return out


def collect_authoritative_evidence(
    project: Path, paper_text: str, value_in_paper_fn: Callable[[object, str], bool],
) -> tuple[list[dict], dict]:
    """Extract authoritative manifest numbers and paper fidelity/audit status."""
    manifest_nums: list[dict] = []
    m_rel, manifest = _first_existing_json(project, ["outputs/results-manifest.json", "results-manifest.json"])
    if isinstance(manifest, dict) and isinstance(manifest.get("questions"), dict):
        for qid, q_val in manifest["questions"].items():
            if not isinstance(q_val, dict):
                continue
            cq = _canon_qid(str(qid)) or str(qid)
            for mk, mv in _extract_q_nums(q_val)[:6]:
                manifest_nums.append({"src": m_rel, "key": f"{cq}.{mk}", "value": mv,
                                      "in_paper": value_in_paper_fn(mv, paper_text), "authoritative": True})

    f_rel, fidelity = _first_existing_json(project, ["outputs/paper-fidelity.json", "paper/paper-fidelity.json"])
    if fidelity is None:
        f_rel, fidelity = _latest_glob_json(project, "paper-run/*/paper/paper-fidelity.json")
    l_rel, ledger = _first_existing_json(project, ["outputs/claim-evidence-ledger.json", "claim-evidence-ledger.json"])
    if ledger is None:
        l_rel, ledger = _latest_glob_json(project, "paper-run/*/audits/claim-evidence-ledger.json")
    r_rel, review = _latest_glob_json(project, "paper-run/*/reviews/review.json")

    audit_items: list[str] = []
    untraced: int | None = None
    overclaims: int | None = None
    fidelity_ok: bool | None = None

    if isinstance(fidelity, dict):
        if any(k in fidelity for k in ("passed", "argument_ready", "ARGUMENT_READY")):
            flag = fidelity.get("passed", fidelity.get("argument_ready", fidelity.get("ARGUMENT_READY")))
            if isinstance(flag, bool):
                fidelity_ok = flag
                audit_items.append(f"保真门禁：{'通过' if flag else '未通过'}（{f_rel}）")
        for uk in ("untraced_numbers", "untraced_count"):
            uv = fidelity.get(uk)
            if isinstance(uv, list):
                untraced = len(uv)
            elif isinstance(uv, int):
                untraced = uv
        if untraced is not None:
            audit_items.append(f"数字核对：{untraced} 处无来源数字")
        lang = fidelity.get("language_findings") or fidelity.get("overclaim_findings")
        if isinstance(lang, list):
            overclaims = len(lang)
            audit_items.append(f"措辞核对：{overclaims} 处风险表述")

    if isinstance(ledger, dict) and isinstance(ledger.get("claims"), list):
        audit_items.append(f"证据台账：{len(ledger['claims'])} 条登记结论（{l_rel}）")
    if isinstance(review, dict) and isinstance(review.get("passed"), bool):
        audit_items.append(f"科学审查：{'通过' if review['passed'] else '未通过'}（{r_rel}）")

    return manifest_nums, {
        "present": bool(audit_items),
        "fidelity_ok": fidelity_ok,
        "untraced_count": untraced,
        "overclaim_count": overclaims,
        "items": audit_items,
    }


_UNRUN_STATUS_TOKENS = {
    "planned",
    "pending",
    "todo",
    "not_run",
    "not_started",
    "draft",
    "false",
    "failed",
    "rejected",
    "blocked",
    "empty",
    "running",
    "skipped",
    "unrun",
}
_PLANNED_ONLY_TOKENS = {"planned", "pending", "todo", "not_run", "not_started", "draft", "unrun"}
_POSITIVE_EXEC_TOKENS = {"passed", "pass", "ok", "verified", "validated", "completed", "complete", "done", "true", "selected", "optimal", "feasible", "success", "succeeded"}
_LATEX_HEADING_LEVELS = {
    "part": 0,
    "chapter": 1,
    "section": 2,
    "subsection": 3,
    "subsubsection": 4,
    "paragraph": 5,
}
_MD_HEADING_LINE_RE = re.compile(r"^\s*(#{1,5})\s+(.+?)\s*$")
_TEX_HEADING_RE = re.compile(r"\\(part|chapter|(?:sub)*section|paragraph)\*?\{([^}]*)\}", re.I)
_NUM_HEADING_LINE_RE = re.compile(
    r"^\s*(?:第[一二三四五六七八九十\d]+[章节部分]|[一二三四五六七八九十]+[、.．]|(\d+(?:\.\d+){0,3})[\s、.．])\s*([^\n]{1,66}?)\s*$"
)
_MIN_SUBSTANTIVE_BODY_CHARS = 20


def _is_unrun_status(val: object) -> bool:
    if isinstance(val, bool):
        return val is False
    s = str(val or "").strip().lower()
    return s in _UNRUN_STATUS_TOKENS


def _is_planned_status(val: object) -> bool:
    return str(val or "").strip().lower() in _PLANNED_ONLY_TOKENS


def _is_positive_status(val: object) -> bool:
    if isinstance(val, bool):
        return val is True
    return str(val or "").strip().lower() in _POSITIVE_EXEC_TOKENS


def _validation_passed(val: object) -> bool:
    """True only when validation represents completed/passed evidence, never planned/pending/failed."""
    if val is None or isinstance(val, bool):
        return val is True
    if isinstance(val, str):
        s = val.strip().lower()
        if not s or s in _UNRUN_STATUS_TOKENS:
            return False
        return s in _POSITIVE_EXEC_TOKENS
    if isinstance(val, dict):
        if not val:
            return False
        if val.get("passed") is False or val.get("verified") is False or val.get("ok") is False:
            return False
        if _is_unrun_status(val.get("status")) or _is_unrun_status(val.get("state")):
            return False
        for k, v in val.items():
            if k in {"status", "state"}:
                if _is_positive_status(v):
                    return True
            elif isinstance(v, bool):
                if v is True:
                    return True
            elif _is_num(v):
                return True
            elif isinstance(v, (dict, list)):
                if v:
                    return True
            elif isinstance(v, str) and v.strip() and not _is_unrun_status(v):
                return True
        return False
    if isinstance(val, list):
        return any(_validation_passed(item) for item in val)
    return False


def _has_executed_model_evidence(model: dict) -> bool:
    """True when a model entry inside pack.questions carries real execution evidence rather than a plan stub."""
    if _is_unrun_status(model.get("status")) or _is_unrun_status(model.get("state")):
        return False
    if _is_positive_status(model.get("status")) or _is_positive_status(model.get("state")):
        return True
    if _extract_q_nums(model):
        return True
    for k in ("metrics", "result", "results", "key_results", "primary_results", "output_files"):
        v = model.get(k)
        if isinstance(v, (dict, list)) and v:
            return True
        if _is_num(v):
            return True
    return False


def _q_token_pattern(n: int) -> str:
    cn = NUM_CN_MAP.get(n, "")
    return rf"(?:问题\s*(?:{cn}|{n})(?!\d)|Question\s+{n}\b|\bQ{n}\b|模型\s*(?:{cn}|{n})(?!\d))"


def _iter_headings(text: str) -> list[tuple[int, int, int, str]]:
    """Return sorted (start, end, level, title) spans for Markdown, LaTeX, and numbered headings."""
    headings: list[tuple[int, int, int, str]] = []
    pos = 0
    in_fence = ""
    for line in text.splitlines(keepends=True):
        ln_start = pos
        ln_end = pos + len(line)
        pos = ln_end
        stripped = line.strip()
        if not in_fence:
            mf = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if mf:
                in_fence = mf.group(1)[0]
                continue
        else:
            if stripped.startswith(in_fence * 3):
                in_fence = ""
            continue
        m_md = _MD_HEADING_LINE_RE.match(line)
        if m_md:
            headings.append((ln_start, ln_end, len(m_md.group(1)), m_md.group(2).strip()))
            continue
        tex_matches = list(_TEX_HEADING_RE.finditer(line))
        if tex_matches:
            for mt in tex_matches:
                lvl = _LATEX_HEADING_LEVELS.get(mt.group(1).lower(), 2)
                headings.append((ln_start + mt.start(), ln_start + mt.end(), lvl, mt.group(2).strip()))
            continue
        if stripped and not stripped.endswith(("。", ".", "!", "！", "?", "？")):
            m_num = _NUM_HEADING_LINE_RE.match(line)
            if m_num:
                num_prefix = m_num.group(1) or ""
                lvl = min(5, num_prefix.count(".") + 1) if num_prefix else 1
                headings.append((ln_start, ln_end, lvl, stripped))
    return headings


def _clean_section_body(body: str) -> str:
    """Strip child headings, code fences, and horizontal rules before counting substantive prose."""
    cleaned_lines: list[str] = []
    in_fence = ""
    for line in body.splitlines():
        st = line.strip()
        if not st:
            continue
        if not in_fence:
            mf = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if mf:
                in_fence = mf.group(1)[0]
                continue
        else:
            if st.startswith(in_fence * 3):
                in_fence = ""
            continue
        if _MD_HEADING_LINE_RE.match(line):
            continue
        if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", st):
            continue
        line_no_tex = _TEX_HEADING_RE.sub("", line).strip()
        if not line_no_tex:
            continue
        cleaned_lines.append(line_no_tex)
    return "".join(re.sub(r"\s+", "", ln) for ln in cleaned_lines)


def _q_heading_bodies(n: int, text: str) -> list[str]:
    """Extract raw body text under each heading belonging to question n."""
    tok_re = re.compile(_q_token_pattern(n), re.I)
    headings = _iter_headings(text)
    bodies: list[str] = []
    for idx, (_start, end, level, title) in enumerate(headings):
        if not tok_re.search(title):
            continue
        next_start = len(text)
        for nxt_start, _nxt_end, nxt_lvl, _nxt_title in headings[idx + 1 :]:
            if nxt_lvl <= level:
                next_start = nxt_start
                break
        bodies.append(text[end:next_start])
    return bodies


def _q_has_substantive_heading(
    n: int,
    text: str,
    q_values: list[int | float] | None = None,
    value_in_paper_fn: Callable[[object, str], bool] | None = None,
) -> bool:
    """True when question n has a heading backed by substantive body prose or a matched verified number."""
    for body in _q_heading_bodies(n, text):
        if len(_clean_section_body(body)) >= _MIN_SUBSTANTIVE_BODY_CHARS:
            return True
        if value_in_paper_fn is not None and q_values:
            norm_body = re.sub(r"(\d)\.(?=\s|$)", r"\1 ", body)
            if any(value_in_paper_fn(v, body) or value_in_paper_fn(v, norm_body) for v in q_values):
                return True
    return False


def _q_has_heading(n: int, text: str) -> bool:
    return bool(_q_heading_bodies(n, text))


def _q_mentioned(n: int, text: str) -> bool:
    return bool(re.search(_q_token_pattern(n), text, re.I))


def collect_questions(
    project: Path,
    files: list[Path],
    paper_text: str,
    stage_of_path_fn: Callable[[str], str | None],
    value_in_paper_fn: Callable[[object, str], bool] | None = None,
) -> list[dict]:
    """Build a per-question 5-checkpoint progress matrix (Q1..Qn)."""
    slots: dict[str, dict] = {}
    q_nums: dict[str, list[int | float]] = {}

    def ensure(qid: str) -> dict:
        if qid not in slots:
            slots[qid] = {
                "id": qid,
                "planned": False,
                "baseline": False,
                "result": False,
                "validation": False,
                "figure": False,
                "in_paper": False,
                "headline": "",
            }
            q_nums[qid] = []
        return slots[qid]

    def record_num(slot: dict, qid: str, k: str, v: object) -> None:
        if _is_num(v):
            q_nums[qid].append(v)  # type: ignore[arg-type]
            if not slot["headline"]:
                slot["headline"] = f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}"

    _, manifest = _first_existing_json(project, ["outputs/results-manifest.json", "results-manifest.json"])
    if isinstance(manifest, dict) and isinstance(manifest.get("questions"), dict):
        for raw_qid, qdata in manifest["questions"].items():
            qid = _canon_qid(str(raw_qid))
            if not qid or not isinstance(qdata, dict):
                continue
            raw_status = qdata.get("status")
            if _is_unrun_status(raw_status):
                if _is_planned_status(raw_status):
                    ensure(qid)["planned"] = True
                continue
            extracted = _extract_q_nums(qdata)
            val_obj = qdata.get("validation")
            has_non_plan_evidence = (
                _is_positive_status(raw_status)
                or bool(extracted)
                or bool(qdata.get("top_objects"))
                or bool(qdata.get("baseline_comparison"))
                or bool(qdata.get("baseline_metrics"))
                or bool(qdata.get("metrics"))
                or bool(qdata.get("key_results"))
                or bool(qdata.get("primary_results"))
                or _validation_passed(val_obj)
            )
            if not has_non_plan_evidence and (_is_unrun_status(val_obj) or val_obj is None):
                if _is_planned_status(val_obj):
                    ensure(qid)["planned"] = True
                continue
            slot = ensure(qid)
            slot["result"] = True
            val_gates = (val_obj.get("gates") or {}) if isinstance(val_obj, dict) else {}
            if (qdata.get("baseline") or qdata.get("baseline_model") or qdata.get("baseline_metrics")
                    or qdata.get("baseline_comparison") or qdata.get("model_comparison_file")
                    or val_gates.get("baseline_present")):
                slot["baseline"] = True
            val_ok = _validation_passed(val_obj)
            feas = qdata.get("feasibility")
            if (val_ok or str(raw_status or "").strip().lower() == "validated"
                    or (isinstance(feas, dict) and feas.get("feasible") is True)
                    or any(_validation_passed(qdata.get(k)) for k in ("sensitivity", "independent_check", "rank_stability", "robustness"))):
                slot["validation"] = True
            if qdata.get("figures"):
                slot["figure"] = True
            for mk, mv in extracted:
                record_num(slot, qid, mk, mv)
            if not slot["headline"] and isinstance(qdata.get("top_objects"), list) and qdata["top_objects"]:
                t0 = qdata["top_objects"][0]
                if isinstance(t0, dict) and (t0.get("name") or t0.get("object")):
                    slot["headline"] = f"top1={t0.get('name') or t0.get('object')}"

    _, pack = _first_existing_json(project, ["pack.json", "materials.json", "outputs/pack.json", "inputs/project-pack.json"])
    if pack is None:
        _, pack = _latest_glob_json(project, "paper-run/*/inputs/project-pack.json")
    if isinstance(pack, dict):
        # modeling_strategy.questions is planning metadata ONLY; never light up executed checkpoints.
        strategy = pack.get("modeling_strategy")
        if isinstance(strategy, dict) and isinstance(strategy.get("questions"), list):
            for item in strategy["questions"]:
                if not isinstance(item, dict):
                    continue
                qid = _canon_qid(str(item.get("id") or item.get("question_id") or ""))
                if qid:
                    ensure(qid)["planned"] = True

        pack_questions = pack.get("questions")
        if isinstance(pack_questions, list):
            for item in pack_questions:
                if not isinstance(item, dict):
                    continue
                qid = _canon_qid(str(item.get("id") or item.get("question_id") or ""))
                if not qid:
                    continue
                item_status = item.get("status")
                if _is_unrun_status(item_status):
                    if _is_planned_status(item_status):
                        ensure(qid)["planned"] = True
                    continue
                slot = ensure(qid)
                models = item.get("models") or item.get("experiments") or []
                exec_models = [m for m in models if isinstance(m, dict) and _has_executed_model_evidence(m)] if isinstance(models, list) else []
                item_nums = _extract_q_nums(item)
                if exec_models or item_nums or _is_positive_status(item_status):
                    slot["result"] = True
                    if (
                        any(m.get("is_baseline") or m.get("role") == "baseline" for m in exec_models)
                        or item.get("baseline_comparison")
                        or item.get("baseline_metrics")
                        or item.get("baseline_result")
                    ):
                        slot["baseline"] = True
                    for mk, mv in item_nums:
                        record_num(slot, qid, mk, mv)
                    for m in exec_models:
                        for mk, mv in _extract_q_nums(m):
                            record_num(slot, qid, mk, mv)
                elif isinstance(models, list) and models:
                    slot["planned"] = True
                if item.get("figures"):
                    slot["figure"] = True
                if _validation_passed(item.get("validation")) or _validation_passed(item.get("sensitivity")):
                    slot["validation"] = True
                elif _is_planned_status(item.get("validation")):
                    slot["planned"] = True

        for rec in pack.get("experiment_records") or []:
            if not isinstance(rec, dict):
                continue
            qid = _canon_qid(str(rec.get("question_id") or rec.get("id") or ""))
            rec_status = rec.get("status")
            if _is_unrun_status(rec_status):
                if qid and _is_planned_status(rec_status):
                    ensure(qid)["planned"] = True
                continue
            if not qid:
                continue
            rec_nums = _extract_q_nums(rec)
            has_rec_exec = (
                _is_positive_status(rec_status)
                or bool(rec_nums)
                or bool(rec.get("metrics"))
                or bool(rec.get("result"))
                or bool(rec.get("results"))
                or bool(rec.get("baseline_result"))
                or bool(rec.get("output_files"))
                or _validation_passed(rec.get("validation"))
            )
            if not has_rec_exec and (rec_status is None or _is_unrun_status(rec.get("validation"))):
                ensure(qid)["planned"] = True
                continue
            slot = ensure(qid)
            slot["result"] = True
            if (rec.get("is_baseline") or rec.get("role") == "baseline" or rec.get("baseline_or_candidate") == "baseline"
                    or rec.get("baseline_method") or rec.get("baseline_result")):
                slot["baseline"] = True
            if (
                _validation_passed(rec.get("validation"))
                or _validation_passed(rec.get("sensitivity"))
                or rec.get("sensitivity_completed") is True
                or _validation_passed(rec.get("feasibility_check"))
            ):
                slot["validation"] = True
            for mk, mv in rec_nums:
                record_num(slot, qid, mk, mv)
        for fig in pack.get("figures") or []:
            fq = _canon_qid(str(fig.get("question_id") or "")) if isinstance(fig, dict) else None
            fpath = str(fig.get("path") or fig.get("file") or fig.get("id") or "") if isinstance(fig, dict) else str(fig)
            q_set = {fq} if fq else {f"Q{n}" for n in _Q_FILE_RE.findall(fpath)} | {f"Q{CN_NUM_MAP[c]}" for c in _Q_CN_FILE_RE.findall(fpath)}
            for qid in q_set:
                if qid:
                    ensure(qid)["figure"] = True

    runs_dir = project / "experiments" / "runs"
    if runs_dir.is_dir():
        for exp_file in runs_dir.glob("*/experiment.json"):
            exp = _load_json_safe(exp_file)
            if not isinstance(exp, dict):
                continue
            exp_status = exp.get("status")
            qid = _canon_qid(str(exp.get("question_id") or ""))
            if _is_unrun_status(exp_status):
                if qid and _is_planned_status(exp_status):
                    ensure(qid)["planned"] = True
                continue
            if qid:
                slot = ensure(qid)
                slot["result"] = True
                mrs = exp.get("model_results")
                has_mr_base = isinstance(mrs, list) and (
                    len(mrs) >= 2 or any(isinstance(m, dict) and m.get("model") in {"last_value", "seasonal_naive", "moving_average"} for m in mrs)
                )
                if (exp.get("baseline_or_candidate") == "baseline" or exp.get("baseline") or exp.get("baseline_model")
                        or exp.get("baseline_method") or exp.get("baseline_result") or has_mr_base):
                    slot["baseline"] = True
                if (exp.get("feasibility_check") is True or exp.get("sensitivity_completed") is True
                        or any(_validation_passed(exp.get(k)) for k in ("validation", "diagnostics", "diagnostic", "sensitivity"))):
                    slot["validation"] = True
                if any(isinstance(of, dict) and of.get("kind") == "figure" for of in (exp.get("output_files") or [])):
                    slot["figure"] = True
                for mk, mv in _extract_q_nums(exp):
                    record_num(slot, qid, mk, mv)
                if isinstance(mrs, list) and mrs and isinstance(mrs[0], dict):
                    for mk, mv in _extract_q_nums(mrs[0]):
                        record_num(slot, qid, mk, mv)

    for f in files:
        try:
            sz = f.stat().st_size if f.is_file() else 0
        except OSError:
            sz = 0
        if sz <= 0:
            continue
        rel = f.relative_to(project).as_posix()
        st = stage_of_path_fn(rel)
        if st in (None, "读题"):
            continue
        q_set = set(_Q_FILE_RE.findall(rel))
        q_set.update(str(CN_NUM_MAP[c]) for c in _Q_CN_FILE_RE.findall(rel))
        low = rel.lower()
        obj_nums: list[tuple[str, int | float]] = []
        if q_set and st == "实验" and f.suffix.lower() == ".json" and sz < 500_000:
            obj = _load_json_safe(f)
            if isinstance(obj, dict):
                obj_nums = _extract_q_nums(obj)
                if not obj_nums:
                    for k, v in list(obj.items())[:6]:
                        if _is_num(v) and not NOISY_JSON_KEYS.search(str(k)):
                            obj_nums.append((str(k), v))  # type: ignore[arg-type]
        for qn in q_set:
            qid = f"Q{qn}"
            slot = ensure(qid)
            if st == "出图" or f.suffix.lower() in {".png", ".jpg", ".jpeg", ".svg", ".webp"}:
                slot["figure"] = True
            if st == "实验" and f.suffix.lower() in {".csv", ".json", ".xlsx", ".tsv", ".parquet"}:
                slot["result"] = True
            if any(k in low for k in ("baseline", "bench", "naive", "equal_weight", "基线", "对照")):
                slot["baseline"] = True
            if any(k in low for k in ("valid", "check", "sensitiv", "robust", "ablat", "backtest", "验证", "灵敏", "稳健", "消融")):
                slot["validation"] = True
            for mk, mv in obj_nums[:4]:
                record_num(slot, qid, mk, mv)

    if paper_text:
        heading_qs = [
            n
            for n in range(1, 7)
            if _q_has_substantive_heading(n, paper_text, q_nums.get(f"Q{n}"), value_in_paper_fn)
        ]
        for n in heading_qs:
            qid = f"Q{n}"
            if qid in slots or len(heading_qs) >= 2:
                ensure(qid)["in_paper"] = True
        if value_in_paper_fn is not None:
            for qid, slot in slots.items():
                if not slot["in_paper"] and qid.startswith("Q") and qid[1:].isdigit():
                    n = int(qid[1:])
                    if _q_mentioned(n, paper_text) and any(value_in_paper_fn(v, paper_text) for v in q_nums.get(qid, [])):
                        slot["in_paper"] = True

    return [slots[k] for k in sorted(slots, key=lambda k: (0, int(k[1:])) if k.startswith("Q") and k[1:].isdigit() else (1, k))]


def _fmt_any_time(val) -> str:
    if isinstance(val, (int, float)):
        try:
            ts = val / 1000.0 if val > 1e11 else float(val)
            return _dt.datetime.fromtimestamp(ts, JST).strftime("%m-%d %H:%M")
        except (ValueError, OSError):
            return ""
    s = str(val or "").strip()
    if not s:
        return ""
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(JST).strftime("%m-%d %H:%M")
    except ValueError:
        return s[:16]


def _find_zstd() -> str | None:
    cand = shutil.which("zstd")
    if cand:
        return cand
    for p in (Path.home() / "miniconda3/Library/bin/zstd.exe", Path.home() / "anaconda3/Library/bin/zstd.exe"):
        if p.is_file():
            return str(p)
    return None


def read_session_lines(session: Path) -> list[str]:
    """Read JSONL lines from DeepSeek (.jsonl/.zst), Codex (.jsonl), or Antigravity (transcript.jsonl)."""
    if session.is_dir():
        cands = sorted(session.glob("session*.jsonl*")) or sorted(session.glob("*.jsonl"))
        if not cands:
            raise FileNotFoundError(f"会话目录里没有 session*.jsonl: {session}")
        session = cands[0]
    if session.suffix == ".jsonl":
        return session.read_text(encoding="utf-8", errors="replace").splitlines()
    tmp_root = os.environ.get("QIMEN_TMP") or None
    with tempfile.TemporaryDirectory(dir=tmp_root) as td:
        copy = Path(td) / "s.zst"
        shutil.copyfile(session, copy)
        try:
            import zstandard  # type: ignore
            with copy.open("rb") as fh:
                data = zstandard.ZstdDecompressor().stream_reader(fh).read()
        except ImportError:
            exe = _find_zstd()
            if not exe:
                raise RuntimeError("找不到 zstd，无法解压会话")
            out = Path(td) / "s.jsonl"
            subprocess.run(
                [exe, "-d", "-q", "-f", str(copy), "-o", str(out)],
                check=True,
                timeout=120,
            )
            data = out.read_bytes()
    return data.decode("utf-8", errors="replace").splitlines()


def _rel(path: str, project: Path, cwd: str) -> str:
    p = path.replace("\\", "/")
    for base in (str(project), cwd):
        b = base.replace("\\", "/").rstrip("/")
        if b and p.lower().startswith(b.lower() + "/"):
            return p[len(b) + 1:]
    return p


def detect_session_harness(lines: list[str]) -> str:
    for line in lines[:12]:
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("type") in {"session_meta", "turn_context", "response_item"}:
            return "Codex"
        if "step_index" in d or ("source" in d and d.get("type") in {"USER_INPUT", "PLANNER_RESPONSE"}):
            return "Antigravity"
        if d.get("type") in {"session", "tool/call"}:
            return "DeepSeek"
    return "DeepSeek"


def parse_multi_session(
    lines: list[str], project: Path, skill_stage: dict[str, str], stage_of_path_fn: Callable[[str], str | None],
) -> dict:
    """Parse DeepSeek Harness, Codex, or Antigravity session logs into a unified structure."""
    harness = detect_session_harness(lines)
    events: list[dict] = []
    skills: list[str] = []
    subagents = 0
    cwd, sid = "", ""

    def record_skill(sk: str, when) -> None:
        if sk:
            skills.append(sk)
            events.append({"time": when, "when": _fmt_any_time(when), "tool": "skill",
                           "stage": skill_stage.get(sk), "text": f"加载技能 {sk}", "skill": sk})

    def record_cmd(cmd: str, when) -> None:
        for sk in _SKILL_PATH_RE.findall(cmd) + _SKILL_TOKEN_RE.findall(cmd):
            if sk not in skills:
                skills.append(sk)
        for patched in _APPLY_PATCH_FILE_RE.findall(cmd):
            relp = _rel(patched.strip(), project, cwd)
            events.append({"time": when, "when": _fmt_any_time(when), "tool": "apply_patch",
                           "stage": stage_of_path_fn(relp), "text": f"改 {relp}", "file": relp})
        m = re.search(r"([\w./\\-]+\.py)", cmd)
        rel = _rel(m.group(1), project, cwd) if m else ""
        low = cmd.lower()
        if m or "latex" in low or "xelatex" in low:
            st = "排版" if ("latex" in low or "xelatex" in low) else (stage_of_path_fn(rel) or "实验")
            events.append({"time": when, "when": _fmt_any_time(when), "tool": "shell",
                           "stage": st, "text": "运行 " + (rel or cmd.strip()[:50])})

    if harness == "DeepSeek":
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            typ = d.get("type")
            if typ == "session":
                cwd, sid = d.get("cwd", ""), d.get("id", "")
                continue
            if typ != "tool/call":
                continue
            data = d.get("data", {})
            name = data.get("name", "")
            try:
                args = json.loads(data.get("arguments") or "{}")
            except ValueError:
                args = {}
            t = d.get("time")
            ev = {"time": t, "when": _fmt_any_time(t), "tool": name, "stage": None, "text": ""}
            fp = str(args.get("file_path") or args.get("path") or "")
            if name == "skill":
                sk = str(args.get("name", ""))
                ev.update(stage=skill_stage.get(sk), text=f"调用技能 {sk}", skill=sk)
                skills.append(sk)
            elif name == "read" and fp.replace("\\", "/").endswith("SKILL.md"):
                sk = fp.replace("\\", "/").split("/")[-2]
                ev.update(stage=skill_stage.get(sk), text=f"读取技能 {sk}", skill=sk)
                skills.append(sk)
            elif name in ("write", "edit", "multi_edit", "apply_patch"):
                rel = _rel(fp, project, cwd)
                ev.update(stage=stage_of_path_fn(rel), text=("写 " if name == "write" else "改 ") + rel, file=rel)
            elif name in ("subagent", "subagent_fork"):
                subagents += 1
                desc = str(args.get("description") or args.get("prompt") or args.get("task") or "")[:60]
                ev.update(text=f"派出子代理：{desc}")
            elif name in ("pwsh", "bash", "shell"):
                cmd = str(args.get("command") or args.get("script") or "")
                m = re.search(r"([\w./\\-]+\.py)", cmd)
                rel = _rel(m.group(1), project, cwd) if m else ""
                if m or "latex" in cmd.lower() or "xelatex" in cmd.lower():
                    ev.update(stage=("排版" if "latex" in cmd.lower() else stage_of_path_fn(rel) or "实验"),
                              text="运行 " + (rel or cmd[:50]))
                else:
                    continue
            else:
                continue
            events.append(ev)

    elif harness == "Codex":
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            typ = d.get("type")
            payload = d.get("payload") if isinstance(d.get("payload"), dict) else {}
            when = d.get("timestamp") or payload.get("timestamp") or ""
            if typ == "session_meta":
                sid = str(payload.get("id") or payload.get("session_id") or sid)
                cwd = str(payload.get("cwd") or cwd)
            elif typ == "turn_context" and not cwd:
                cwd = str(payload.get("cwd") or "")
            elif typ == "response_item":
                ptyp = payload.get("type")
                name = str(payload.get("name") or "")
                raw_in = str(payload.get("arguments") or payload.get("input") or "")
                if name in ("spawn_agent", "subagent"):
                    subagents += 1
                    events.append({"time": when, "when": _fmt_any_time(when), "tool": name,
                                   "stage": None, "text": f"派出子代理：{raw_in[:60]}"})
                elif ptyp in ("custom_tool_call", "function_call", "local_shell_call"):
                    for sk_m in _SKILL_PATH_RE.findall(raw_in):
                        record_skill(sk_m, when)
                    record_cmd(raw_in, when)

    elif harness == "Antigravity":
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            when = d.get("created_at") or ""
            for tc in d.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                name = str(tc.get("name") or "")
                args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                fp = str(args.get("Path") or args.get("path") or args.get("file_path") or "")
                if name == "read_file" and fp.replace("\\", "/").endswith("SKILL.md"):
                    record_skill(fp.replace("\\", "/").split("/")[-2], when)
                elif name in ("write_file", "edit_file") and fp:
                    rel = _rel(fp, project, str(project))
                    events.append({"time": when, "when": _fmt_any_time(when), "tool": name,
                                   "stage": stage_of_path_fn(rel),
                                   "text": ("写 " if name == "write_file" else "改 ") + rel, "file": rel})
                elif name == "run_command":
                    record_cmd(str(args.get("CommandLine") or ""), when)
                elif name in ("invoke_subagent", "swarm"):
                    subagents += 1
                    role = str(args.get("Role") or args.get("brief") or args.get("name") or "")[:60]
                    events.append({"time": when, "when": _fmt_any_time(when), "tool": name,
                                   "stage": None, "text": f"派出子代理：{role}"})

    return {"id": sid, "cwd": cwd, "harness": harness, "events": events, "skills": skills, "subagents": subagents}


def _dsh_first_cwd(f: Path) -> str:
    if f.suffix == ".jsonl":
        with f.open("rb") as fh:
            head = fh.readline(8192)
    else:
        try:
            import zstandard  # type: ignore
            with f.open("rb") as fh:
                head = zstandard.ZstdDecompressor().stream_reader(fh).read(8192)
        except ImportError:
            exe = _find_zstd()
            if not exe:
                return ""
            proc = subprocess.Popen([exe, "-d", "-q", "-c", str(f)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                head = proc.stdout.readline(8192) if proc.stdout else b""
            finally:
                proc.kill()
                proc.wait()
    first_line = head.decode("utf-8", errors="replace").splitlines()
    return str(json.loads(first_line[0]).get("cwd", "")) if first_line else ""


def _codex_cwd(f: Path) -> str:
    with f.open("r", encoding="utf-8", errors="replace") as fh:
        for _ in range(25):
            line = fh.readline()
            if not line:
                break
            if '"cwd"' not in line:
                continue
            d = json.loads(line)
            p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
            if p.get("cwd"):
                return str(p["cwd"])
    return ""


def _path_in_target(raw_path: str, target_prefixes: tuple[str, ...]) -> bool:
    norm = raw_path.replace("\\", "/").rstrip("/").lower()
    if any(norm == pref or norm.startswith(pref + "/") for pref in target_prefixes):
        return True
    try:
        resolved = str(Path(raw_path).resolve()).replace("\\", "/").rstrip("/").lower()
    except OSError:
        return False
    return any(resolved == pref or resolved.startswith(pref + "/") for pref in target_prefixes)


def _ag_matches_project(f: Path, target_prefixes: tuple[str, ...], tokens: tuple[str, ...]) -> bool:
    sz = f.stat().st_size
    if sz <= 1_572_864:
        chunk = f.read_text(encoding="utf-8", errors="replace")
    else:
        with f.open("rb") as fh:
            head = fh.read(524_288).decode("utf-8", errors="replace")
            fh.seek(max(0, sz - 1_048_576))
            tail = fh.read().decode("utf-8", errors="replace")
        chunk = head + "\n" + tail[tail.find("\n") + 1:]
    low_chunk = chunk.lower()
    if not any(tok in low_chunk for tok in tokens):
        return False
    has_skill = False
    has_proj_read = False
    for line in chunk.splitlines():
        if '"tool_calls"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        for tc in (d.get("tool_calls") if isinstance(d, dict) else None) or []:
            if not isinstance(tc, dict):
                continue
            name = str(tc.get("name") or "")
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
            fp = str(args.get("Path") or args.get("path") or args.get("file_path") or "")
            if name == "read_file" and "qimen-" in fp.lower() and fp.replace("\\", "/").endswith("SKILL.md"):
                has_skill = True
            if fp and _path_in_target(fp, target_prefixes):
                if name in ("write_file", "edit_file"):
                    return True
                if name == "read_file":
                    has_proj_read = True
            elif name == "run_command":
                cmd = str(args.get("CommandLine") or "").lower()
                if any(tok in cmd for tok in tokens):
                    if not re.search(r"\bqimen(?:[_\-]timeline|\s+(?:timeline|doctor|smoke))\b|health_check", cmd):
                        if re.search(r"\b(?:qimen|python|pytest|matlab|xelatex|pdflatex|latexmk)\b", cmd):
                            return True
    return has_skill and has_proj_read


def find_any_session(project: Path, sessions_root: Path | None = None) -> Path | None:
    """Locate the newest matching session across DeepSeek Harness, Codex, and Antigravity."""
    target_resolved = project.resolve()
    target = os.path.normcase(str(target_resolved))
    raw_abs = project.expanduser().absolute()
    candidate_roots = [target_resolved]
    if raw_abs != target_resolved:
        candidate_roots.append(raw_abs)
    prefix_list: list[str] = []
    token_list: list[str] = []
    for root_cand in candidate_roots:
        p_posix = str(root_cand).replace("\\", "/").rstrip("/").lower()
        p_bslash = str(root_cand).rstrip("\\").lower()
        if p_posix not in prefix_list:
            prefix_list.append(p_posix)
        for tok in (p_posix, p_bslash, p_bslash.replace("\\", "\\\\")):
            if tok not in token_list:
                token_list.append(tok)
    target_posix = prefix_list[0]
    target_prefixes = tuple(prefix_list)
    tokens = tuple(token_list)
    target_skel = _SKELETON_STRIP_RE.sub("", target_posix)
    indexed: list[tuple[float, str, Path]] = []

    def add_dsh(root: Path, global_scan: bool) -> None:
        if not root.is_dir():
            return
        rows: list[tuple[float, Path]] = []
        for bucket in root.iterdir():
            if not bucket.is_dir():
                continue
            if global_scan and re.match(r"^--[A-Za-z]-", bucket.name):
                decoded = _DSH_HEX_RE.sub(lambda m: chr(int(m.group(1), 16)), bucket.name.strip("-")).lower()
                if _SKELETON_STRIP_RE.sub("", decoded) != target_skel:
                    continue
            for f in bucket.glob("*/session*.jsonl*"):
                try:
                    rows.append((f.stat().st_mtime, f))
                except OSError:
                    continue
        rows.sort(key=lambda x: x[0], reverse=True)
        for mtime, f in (rows[:80] if global_scan else rows):
            indexed.append((mtime, "dsh", f))

    def add_codex(root: Path, global_scan: bool) -> None:
        if not root.is_dir():
            return
        rows = []
        for f in root.rglob("*.jsonl"):
            if f.name.startswith("session") or f.name == "transcript.jsonl":
                continue
            try:
                rows.append((f.stat().st_mtime, f))
            except OSError:
                continue
        rows.sort(key=lambda x: x[0], reverse=True)
        for mtime, f in (rows[:80] if global_scan else rows):
            indexed.append((mtime, "codex", f))

    def add_ag(root: Path, global_scan: bool) -> None:
        if not root.is_dir():
            return
        rows = []
        for f in root.glob("*/.system_generated/logs/transcript.jsonl"):
            try:
                rows.append((f.stat().st_mtime, f))
            except OSError:
                continue
        rows.sort(key=lambda x: x[0], reverse=True)
        for mtime, f in (rows[:40] if global_scan else rows):
            indexed.append((mtime, "ag", f))

    if sessions_root is not None:
        add_dsh(sessions_root, False)
        add_codex(sessions_root, False)
        add_ag(sessions_root, False)
    else:
        home = Path.home()
        add_dsh(home / ".dsh" / "sessions", True)
        add_codex(home / ".codex" / "sessions", True)
        add_ag(home / ".gemini" / "antigravity" / "brain", True)

    indexed.sort(key=lambda item: item[0], reverse=True)
    for _, kind, f in indexed:
        try:
            if kind == "dsh" and os.path.normcase(_dsh_first_cwd(f)) == target:
                return f.parent
            if kind == "codex":
                cwd = _codex_cwd(f)
                if cwd and os.path.normcase(str(Path(cwd).resolve())) == target:
                    return f
            if kind == "ag" and _ag_matches_project(f, target_prefixes, tokens):
                return f
        except Exception:
            continue
    return None
