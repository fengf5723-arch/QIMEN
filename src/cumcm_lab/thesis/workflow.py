"""Graduation thesis lifecycle over Markdown/materials.json and multi-target exporters."""
from __future__ import annotations

import json, re, shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..core.io import digest, sha256_file, utc_now, write_json, write_text
from ..paper_agent._common import split_top_level_sections
from ..paper_agent._typeset_docx import export_markdown_to_docx
from ..paper_agent._typeset_latex import compile_latex_pdf, escape_latex, markdown_to_latex
from ..runtime.resources import locate_bundle_root

THESIS_PROFILES: dict[str, dict[str, Any]] = {
    "engineering": {
        "required_sections": ("problem", "analysis", "model", "results", "conclusion"),
        "layout": (("abstract", "摘要"), ("problem", "研究目标、需求与约束"), ("analysis", "方案比较与选择依据"),
                   ("assumptions", "设计前提"), ("symbols", "符号与术语"), ("model", "模型与设计方案"),
                   ("derivation", "关键关系与推导"), ("solve", "实现与计算方法"), ("data", "材料与数据"),
                   ("experiment_design", "验证设计"), ("results", "结果与分析"), ("robustness", "适用性验证"),
                   ("limitations", "局限与适用条件"), ("references", "参考文献"), ("conclusion", "结论与展望")),
        "natures": frozenset({"design", "software", "experimental", "numerical", "mixed"}),
    },
    "mathematics": {
        "required_sections": ("problem", "symbols", "results", "conclusion"),
        "layout": (("abstract", "摘要"), ("problem", "研究问题与范围"), ("analysis", "研究思路与命题关系"),
                   ("symbols", "定义与记号"), ("assumptions", "前提与适用域"), ("model", "数学框架"),
                   ("derivation", "命题、引理与证明"), ("experiment_design", "验证与反例检查"),
                   ("results", "主要结论及其意义"), ("data", "计算材料"), ("solve", "计算方法"),
                   ("robustness", "数值验证"), ("limitations", "适用边界与未解决问题"),
                   ("references", "参考文献"), ("conclusion", "结论与展望")),
        "natures": frozenset({"theoretical", "numerical", "mixed"}),
    },
}
_THESIS_TEX_PREAMBLE = (
    "\\documentclass[UTF8,a4paper,12pt]{ctexart}\n"
    "\\usepackage{amsmath,amssymb,graphicx,float,booktabs,longtable,tabularx,array,listings,hyperref}\n"
    "\\usepackage[margin=2.5cm]{geometry}\n"
    "\\lstset{basicstyle=\\ttfamily\\small,breaklines=true,columns=fullflexible,showstringspaces=false}\n"
    "% Generic thesis draft; school format review remains a separate human step.\n"
)


def external_project(project: Path) -> Path:
    resolved = Path(project).expanduser().resolve()
    try:
        bundle = locate_bundle_root().resolve()
    except Exception:
        bundle = None
    if bundle is not None and (resolved == bundle or bundle in resolved.parents):
        raise ValueError("PROJECT_OUTPUT_MUST_BE_OUTSIDE_SOURCE")
    return resolved


def profile(kind: str) -> dict[str, Any]:
    if kind not in THESIS_PROFILES:
        raise ValueError(f"UNSUPPORTED_THESIS_TYPE: {kind}")
    return THESIS_PROFILES[kind]


def _default_materials(kind: str) -> dict[str, Any]:
    return {
        "schema_version": 1, "system": "thesis", "thesis_type": kind, "problem_type": f"thesis-{kind}",
        "title": "", "research_nature": "theoretical" if kind == "mathematics" else "design",
        "abstract": "", "keywords": [], "problem_facts": {"objectives": [], "constraints": []},
        "formalization": {"definitions": [], "symbols": [], "assumptions": [], "mathematical_translation": "", "design_basis": "", "implementation": ""},
        "sections": {}, "figures": [], "derivation_requests": [], "terminology": [], "literature": {"records": []},
        "output_requirements": {"docx": True, "pdf": False},
        "school_format": {"docx_template": None, "latex_template": None},
    }


def initialize(project: Path, kind: str) -> dict[str, Any]:
    proj = external_project(project)
    profile(kind)
    proj.mkdir(parents=True, exist_ok=False)
    (proj / "chapters").mkdir(exist_ok=True)
    write_json(proj / "materials.json", _default_materials(kind))
    write_json(proj / "thesis-project.json", {"schema_version": 1, "system": "thesis", "thesis_type": kind, "pack": "materials.json"})
    state = {"schema_version": 1, "system": "thesis", "thesis_type": kind, "state": "MATERIALS_PENDING", "latest_run": None, "ready_for_delivery": False}
    write_json(proj / "thesis-state.json", state)
    return state


def load_materials(project: Path, pack_path: Path | None = None) -> dict[str, Any]:
    proj = external_project(project)
    cfg = json.loads((proj / "thesis-project.json").read_text(encoding="utf-8"))
    if cfg.get("schema_version") != 1 or cfg.get("system") != "thesis":
        raise ValueError("NOT_A_THESIS_PROJECT")
    pack = json.loads((pack_path or proj / cfg["pack"]).read_text(encoding="utf-8"))
    if not isinstance(pack, dict) or pack.get("system") != "thesis" or pack.get("thesis_type") != cfg["thesis_type"]:
        raise ValueError("THESIS_PROJECT_IDENTITY_MISMATCH")
    profile(pack["thesis_type"])
    return pack


def scientific_obligations(pack: dict[str, Any], md_text: str) -> list[dict[str, str]]:
    gaps: list[dict[str, str]] = []
    def need(cond: Any, code: str, detail: str) -> None:
        if not cond:
            gaps.append({"priority": "P1", "code": code, "detail": detail})
    prof = profile(pack["thesis_type"])
    form, facts, nat = pack.get("formalization") or {}, pack.get("problem_facts") or {}, pack.get("research_nature")
    need(str(pack.get("title") or "").strip(), "TITLE_MISSING", "请填写论文题目")
    need(facts.get("objectives") or md_text.strip(), "RESEARCH_QUESTION_MISSING", "请提供研究问题与预期回答")
    need(nat in prof["natures"], "RESEARCH_NATURE_UNKNOWN", f"研究类型需为 {sorted(prof['natures'])} 之一")
    if pack["thesis_type"] == "mathematics":
        need(form.get("definitions") or form.get("symbols") or "定义" in md_text, "DEFINITIONS_MISSING", "数学论文需明确定义与记号")
    else:
        need(facts.get("constraints") or facts.get("requirements") or form.get("design_basis") or md_text.strip(), "DESIGN_BASIS_MISSING", "工科论文需说明需求约束或方案选择依据")
    for row in pack.get("terminology") or []:
        if isinstance(row, dict):
            for alias in row.get("forbidden_aliases") or []:
                if alias and alias in md_text:
                    gaps.append({"priority": "P1", "code": "TERM_ALIAS_IN_MANUSCRIPT", "detail": str(alias)})
    return gaps


def _assemble_markdown(proj: Path, pack: dict[str, Any], author_sections: Path | None) -> tuple[str, dict[str, str]]:
    title = str(pack.get("title") or "").strip() or f"毕业论文草稿（{pack['thesis_type']}）"
    if author_sections is not None:
        ap = Path(author_sections).expanduser().resolve()
        if ap.is_dir():
            md_files = sorted(ap.glob("*.md"))
            if not md_files:
                raise ValueError(f"NO_MARKDOWN_CHAPTERS_IN_DIR: {ap}")
            sec_map = {p.stem: p.read_text(encoding="utf-8").strip() for p in md_files}
            body = "\n\n".join(v if v.startswith("#") else f"## {k}\n\n{v}" for k, v in sec_map.items())
            return (body if body.lstrip().startswith("# ") else f"# {title}\n\n{body}") + "\n", sec_map
        if ap.suffix.lower() == ".md":
            raw = ap.read_text(encoding="utf-8").strip()
            return (raw if raw.lstrip().startswith("# ") else f"# {title}\n\n{raw}") + "\n", {"markdown": raw}
        loaded = json.loads(ap.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict) or not all(isinstance(v, str) for v in loaded.values()):
            raise ValueError("AUTHOR_SECTIONS_MUST_BE_STRING_MAPPING")
        sec_map = dict(loaded)
    else:
        chap_mds = sorted((proj / "chapters").glob("*.md")) if (proj / "chapters").is_dir() else []
        if chap_mds:
            sec_map = {p.stem: p.read_text(encoding="utf-8").strip() for p in chap_mds}
            body = "\n\n".join(v if v.startswith("#") else f"## {k}\n\n{v}" for k, v in sec_map.items())
            return (body if body.lstrip().startswith("# ") else f"# {title}\n\n{body}") + "\n", sec_map
        sec_map = {str(k): str(v) for k, v in (pack.get("sections") or {}).items() if str(v).strip()}
        if pack.get("abstract") and "abstract" not in sec_map:
            sec_map["abstract"] = str(pack["abstract"])
            if pack.get("keywords"):
                sec_map["abstract"] += "\n\n关键词：" + "；".join(str(k) for k in pack["keywords"])
    parts = [f"# {title}"]
    prof = profile(pack["thesis_type"])
    req = set(prof["required_sections"]) | {"abstract"}
    figs = [f for f in (pack.get("figures") or []) if isinstance(f, dict) and f.get("path")]
    for sid, heading in prof["layout"]:
        txt = sec_map.get(sid, "").strip()
        if not txt and sid not in req:
            continue
        parts.extend([f"## {heading}", txt or f"[待作者补写：{heading}]"])
        for fg in figs:
            if fg.get("paper_section") == sid:
                parts.append(f"![{fg.get('caption') or fg.get('id') or '图'}]({fg['path']})")
    return "\n\n".join(parts) + "\n", sec_map


def _export_documents(run: Path, md_path: Path, pack: dict[str, Any]) -> dict[str, Any]:
    paper_dir = run / "paper"
    res: dict[str, Any] = {}
    reqs = pack.get("output_requirements") or {}
    school = pack.get("school_format") or {}
    title = str(pack.get("title") or "").strip() or md_path.stem
    for fg in pack.get("figures") or []:
        if isinstance(fg, dict) and fg.get("path") and Path(str(fg["path"])).is_file():
            src = Path(str(fg["path"])).resolve()
            dst = paper_dir / src.name
            if src != dst.resolve():
                shutil.copy2(src, dst)
    if reqs.get("docx", True):
        docx_tpl = school.get("docx_template") or (school.get("template") if str(school.get("template") or "").endswith(".docx") else None)
        res["docx"] = export_markdown_to_docx(md_path, output_path=paper_dir / "thesis.docx", title=title, language="zh", docx_template=docx_tpl)
    _, parsed_secs = split_top_level_sections(md_path.read_text(encoding="utf-8"))
    body_chunks = [f"\\section*{{{escape_latex(h)}}}\n\n" + markdown_to_latex(c, base_dir=paper_dir, output_dir=paper_dir) for h, c in parsed_secs]
    custom_tex = school.get("latex_template") or (school.get("template") if str(school.get("template") or "").endswith(".tex") else None)
    if custom_tex:
        tpl = Path(str(custom_tex)).read_text(encoding="utf-8")
        if "{{TITLE}}" not in tpl or "{{BODY}}" not in tpl:
            raise ValueError("SCHOOL_TEX_REQUIRES_TITLE_AND_BODY_MARKERS")
        tex_doc = tpl.replace("{{TITLE}}", escape_latex(title)).replace("{{BODY}}", "\n\n".join(body_chunks))
    else:
        tex_doc = _THESIS_TEX_PREAMBLE + "\n\\begin{document}\n\\title{" + escape_latex(title) + "}\\date{}\\maketitle\n\n" + "\n\n".join(body_chunks) + "\n\\end{document}\n"
    tex_p = write_text(paper_dir / "main.tex", tex_doc)
    res["latex"] = {"status": "SUCCESS", "path": str(tex_p), "sha256": sha256_file(tex_p), "template_used": str(custom_tex) if custom_tex else "default"}
    if reqs.get("pdf", False):
        res["pdf"] = compile_latex_pdf(tex_p, paper_dir)
    write_json(paper_dir / "render-report.json", res)
    return res


def _review_queue(pack: dict[str, Any], md_path: Path, run: Path) -> dict[str, Any]:
    md_sha = sha256_file(md_path)
    pack_sha = digest(pack)
    items = [
        {"review_id": "HUMAN_PROOF_REVIEW", "required": pack["thesis_type"] == "mathematics", "status": "PENDING_HUMAN_REVIEW",
         "approved": False, "subject_sha256": md_sha, "note": "推导、证明与边界条件须由作者人工核验签字，工具不伪造批准。"},
        {"review_id": "HUMAN_REWRITE_REVIEW", "required": True, "status": "PENDING_HUMAN_REVIEW",
         "approved": False, "subject_sha256": md_sha, "note": "人工改写与去 AI 痕复核须由作者本人确认。"},
        {"review_id": "SCHOOL_FORMAT_REVIEW", "required": True, "status": "PENDING_HUMAN_REVIEW",
         "approved": False, "subject_sha256": pack_sha, "note": "请对照本校学位论文格式规范核查最终 .docx/.tex/.pdf。"},
    ]
    payload = {"schema_version": 1, "system": "thesis", "generated_at": utc_now(), "pack_sha256": pack_sha,
               "markdown_sha256": md_sha, "all_human_reviews_approved": False, "items": items}
    write_json(run / "reviews/human-review-queue.json", payload)
    return payload


def _human_approved(path: Path, expected_sha: str) -> bool:
    if not path.is_file():
        return False
    rec = json.loads(path.read_text(encoding="utf-8"))
    return bool(rec.get("schema_version") == 1 and rec.get("source") == "USER_ORIGINAL" and rec.get("decision") == "ACCEPT"
                and rec.get("identity") and rec.get("subject_sha256") == expected_sha and not rec.get("unresolved"))


def build(project: Path, *, run_id: str | None = None, author_sections: Path | None = None, render: bool = True) -> dict[str, Any]:
    proj = external_project(project)
    pack = load_materials(proj)
    rid = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", rid):
        raise ValueError("INVALID_RUN_ID")
    run = proj / "thesis-runs" / rid
    run.mkdir(parents=True, exist_ok=False)
    md_text, sec_map = _assemble_markdown(proj, pack, author_sections)
    md_p = write_text(run / "paper/candidate.md", md_text)
    write_json(run / "paper/sections.json", sec_map)
    gaps = scientific_obligations(pack, md_text)
    write_json(run / "reviews/scientific.json", {"schema_version": 1, "gaps": gaps, "local_ready": not gaps, "human_review_passed": False})
    queue = _review_queue(pack, md_p, run)
    if pack.get("derivation_requests"):
        from .derivation import derive
        routine = []
        for req in pack["derivation_requests"]:
            try:
                routine.append(derive(req["expression"], variable=req.get("variable")))
            except (ValueError, ImportError, SyntaxError) as exc:
                routine.append({"status": "GAP", "request": req, "detail": str(exc)})
        write_json(run / "derivations/routine.json", routine)
    render_res = _export_documents(run, md_p, pack) if render else {"status": "SKIPPED"}
    if not render:
        write_json(run / "paper/render-report.json", render_res)
    state = {"schema_version": 1, "system": "thesis", "thesis_type": pack["thesis_type"], "state": "DRAFT_READY",
             "latest_run": rid, "run_dir": str(run), "local_ready": not gaps, "gap_count": len(gaps),
             "review_queue": str(run / "reviews/human-review-queue.json"), "pending_human_reviews": len(queue["items"]),
             "render_outputs": {k: v.get("path") for k, v in render_res.items() if isinstance(v, dict) and v.get("path")},
             "ready_for_delivery": False}
    write_json(proj / "thesis-state.json", state)
    return state


def status(project: Path) -> dict[str, Any]:
    proj = external_project(project)
    pack = load_materials(proj)
    state = json.loads((proj / "thesis-state.json").read_text(encoding="utf-8"))
    if not state.get("latest_run"):
        return state
    run = proj / "thesis-runs" / state["latest_run"]
    q_path = run / "reviews/human-review-queue.json"
    queue = json.loads(q_path.read_text(encoding="utf-8")) if q_path.is_file() else {}
    cur_pack_sha = digest(pack)
    if queue.get("pack_sha256") and queue["pack_sha256"] != cur_pack_sha:
        return {**state, "state": "MATERIALS_CHANGED", "ready_for_delivery": False}
    md_sha = queue.get("markdown_sha256", "")
    approved = _human_approved(run / "reviews/delivery-approval.json", md_sha) and bool(state.get("local_ready"))
    return {**state, "state": "READY_FOR_AUTHOR_DELIVERY" if approved else "DRAFT_READY",
            "author_delivery_approved": approved, "ready_for_delivery": approved, "run_dir": str(run)}
