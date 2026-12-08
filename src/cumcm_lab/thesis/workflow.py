"""Separate thesis project lifecycle over existing scientific evidence and exporters."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ..runtime.resources import locate_bundle_root
from ..paper_agent.project_pack import load_project_pack, dump_pack
from ..paper_agent.io import write_json, write_text, sha256_file
from ..paper_agent.equations import registry_from_pack
from ..paper_agent.longform_generic import build_generic_longform
from ..paper_agent.fidelity import argument_report
from ..paper_agent.evidence_freshness import (
    evidence_snapshot, evidence_changes, fingerprint, resolved_robustness,
    scientific_review_subject,
)
from ..paper_agent.consistency import write_consistency_report


def external_project(project: Path) -> Path:
    project = project.resolve()
    bundle = locate_bundle_root().resolve()
    if project == bundle or bundle in project.parents:
        raise ValueError("PROJECT_OUTPUT_MUST_BE_OUTSIDE_SOURCE")
    return project


def profile(kind: str) -> dict:
    data = json.loads((locate_bundle_root() / "config/thesis.json").read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or kind not in data["types"]:
        raise ValueError("UNSUPPORTED_THESIS_TYPE_OR_CONFIG")
    return data["types"][kind]


def initialize(project: Path, kind: str) -> dict:
    project = external_project(project)
    profile(kind)
    project.mkdir(parents=True, exist_ok=False)
    template = locate_bundle_root() / "templates/thesis" / (kind + ".json")
    (project / "materials.json").write_bytes(template.read_bytes())
    write_json(project / "thesis-project.json", {"schema_version": 1, "system": "thesis", "thesis_type": kind, "pack": "materials.json"})
    state = {"schema_version": 1, "system": "thesis", "state": "MATERIALS_PENDING", "latest_run": None}
    write_json(project / "thesis-state.json", state)
    return state


def project_pack(project: Path, pack_path: Path | None = None) -> dict:
    project = external_project(project)
    config = json.loads((project / "thesis-project.json").read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("system") != "thesis":
        raise ValueError("NOT_A_THESIS_PROJECT")
    pack = load_project_pack(pack_path or project / config["pack"])
    if pack.get("system") != "thesis" or pack.get("thesis_type") != config["thesis_type"]:
        raise ValueError("THESIS_PROJECT_IDENTITY_MISMATCH")
    if pack.get("problem_type") != "thesis-" + config["thesis_type"]:
        raise ValueError("CONTEST_OR_UNKNOWN_PACK_IN_THESIS")
    profile(pack["thesis_type"])
    return pack


def scientific_obligations(pack: dict) -> list[dict]:
    gaps = []
    def need(condition, code, detail):
        if not condition:
            gaps.append({"priority": "P1", "code": code, "detail": detail})
    form = pack.get("formalization") or {}
    facts = pack.get("problem_facts") or {}
    need(facts.get("objectives"), "RESEARCH_QUESTION_MISSING", "提供研究问题与预期回答")
    need(pack.get("title") and pack["title"] != pack["problem_type"], "TITLE_MISSING", "提供工作题目")
    need(form.get("mathematical_translation"), "FRAMEWORK_MISSING", "明确对象、变量/定义、条件与目标")
    nature = pack.get("research_nature")
    if pack["thesis_type"] == "mathematics":
        need(form.get("definitions") or form.get("symbols"), "DEFINITIONS_MISSING", "定义与记号尚未提供")
        need(nature in {"theoretical", "numerical", "mixed"}, "RESEARCH_NATURE_UNKNOWN", "数学论文类型：theoretical/numerical/mixed")
    else:
        need(nature in {"design", "software", "experimental", "numerical", "mixed"}, "RESEARCH_NATURE_UNKNOWN", "说明设计、软件、实验、数值或混合研究")
        need(facts.get("requirements") or facts.get("constraints"), "DESIGN_REQUIREMENTS_MISSING", "需求及约束未明确")
        need(form.get("design_basis"), "DESIGN_BASIS_MISSING", "说明方案选择依据及适用条件")
        need(form.get("implementation") or form.get("algorithm_steps"), "IMPLEMENTATION_MISSING", "提供设计/实现及其材料引用")
        from ..paper_agent.evidence_freshness import claim_verification_status, proof_reviewed
        analytic = any(t.get("claim_mode") == "PROOF" and t.get("evidence_mode") == "ANALYTIC"
                       and proof_reviewed(pack, str(t.get("claim_id")))
                       and claim_verification_status(pack, str(t.get("claim_id"))) == "VERIFIED"
                       for t in pack.get("idea_argument_trace", []))
        need(pack.get("experiment_records") or analytic, "ACTUAL_VALIDATION_MISSING",
             "需与主张匹配的实际验证记录或已核验解析证明；验证方案不等于结果，局部验证不覆盖其他 Claim")
    if nature in {"numerical", "mixed"}:
        for key in ("parameters", "computational_convention"):
            need(form.get(key), "NUMERICAL_SPECIFICATION_MISSING", key)
    if form.get("task_kind") == "optimization":
        need(form.get("objective_function"), "NUMERICAL_SPECIFICATION_MISSING", "objective_function")
    return gaps


def impact_report(pack: dict, previous: dict | None) -> dict:
    changed = evidence_changes(pack, previous or {}) if previous is not None else []
    traces = pack.get("idea_argument_trace", [])
    sections = {"abstract", "results", "conclusion"} if changed else set()
    sections.update(str(t.get("paper_section")) for t in traces if t.get("claim_id") in changed)
    figures = [f.get("id") or f.get("figure_id") for f in pack.get("figures", []) if f.get("supports_claim") in changed]
    return {"changed_claims": changed, "affected_sections": sorted(sections), "affected_figures": figures,
            "action": "重新核验受影响证据与审查；无关 Claim 不作废" if changed else "No prior changed scientific dependency identified"}


def assemble(pack: dict, sections: dict, figures: list[dict]) -> str:
    layout = profile(pack["thesis_type"])["layout"]
    units = json.loads(sections.get("_content_provenance", "[]"))
    sourced = {u["section"] for u in units}
    required = set(profile(pack["thesis_type"])["required_sections"]) | {"abstract"}
    parts = ["# " + pack["title"]]
    for sid, title in layout:
        if sid not in sourced | required:
            continue
        lim_text = sections.get(sid, "").strip()
        if sid == "limitations" and lim_text and lim_text in sections.get("results", ""):
            continue
        parts += ["## " + title, sections.get(sid, "")]
        for f in figures:
            if f.get("paper_section") == sid:
                parts += [f"![{f.get('id') or f.get('figure_id')}]({f['path']})", str(f.get("caption") or "")]
    return "\n\n".join(parts) + "\n"


def terminology_findings(pack: dict, markdown: str) -> list[dict]:
    findings, meanings = [], {}
    for row in pack.get("terminology", []):
        term, meaning = row.get("term"), row.get("meaning")
        if not term or not meaning or (term in meanings and meanings[term] != meaning):
            findings.append({"priority": "P1", "code": "TERMINOLOGY_CONFLICT", "detail": str(term)})
        meanings[term] = meaning
        for alias in row.get("forbidden_aliases", []):
            if alias and alias in markdown:
                findings.append({"priority": "P1", "code": "TERM_ALIAS_IN_MANUSCRIPT", "detail": str(alias)})
    citations = {r.get("id") for r in (pack.get("literature") or {}).get("records", []) if r.get("verified") is True or r.get("status") == "VERIFIED"}
    for ident in re.findall(r"\[@([^\]]+)\]", markdown):
        if ident not in citations:
            findings.append({"priority": "P1", "code": "UNVERIFIED_CITATION", "detail": ident})
    return findings


def export_documents(run: Path, sections: dict, pack: dict, equations: dict, figures: list[dict]) -> dict:
    import shutil
    from ..paper_agent.package import write_docx
    from ..paper_agent.typeset_formal import (
        markdown_to_latex,
        _escape_text,
        compile_formal_pdf,
        _figure_block,
        _split_top_level_sections,
        _split_markdown_blocks,
    )
    result = {}
    requirements = pack.get("output_requirements") or {}
    if requirements.get("docx", True):
        school = pack.get("school_format") or {}
        supplied = school.get("docx_template") or (school.get("template") if str(school.get("template", "")).endswith(".docx") else None)
        result["docx"] = write_docx(run, sections, run / "paper/candidate.md", figures=figures, title=pack["title"], template=Path(supplied) if supplied else None)
    # The common converter/compiler is shared, the competition preamble is not.
    paper_dir = run / "paper"
    paper_dir.mkdir(parents=True, exist_ok=True)
    for fig in figures:
        # Common exporter resolves explicit figure files; keep paths available locally.
        path = Path(fig["path"])
        if path.is_file():
            dest = paper_dir / path.name
            if path.resolve() != dest.resolve():
                shutil.copy2(path, dest)
    md = (paper_dir / "candidate.md").read_text(encoding="utf-8")
    _preamble_md, parsed_sections = _split_top_level_sections(md)
    inline_rendered_ids: set[str] = set()
    inline_rendered_paths: set[Path] = set()
    body = [r"\begin{document}", r"\title{" + _escape_text(pack["title"]) + r"}\date{}\maketitle"]
    for heading, sec_content in parsed_sections:
        for blk in _split_markdown_blocks(sec_content):
            if re.match(r"^ {0,3}(`{3,}|~{3,})", blk):
                continue
            m_img = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", blk.strip())
            if m_img:
                alt_id = m_img.group(1).strip()
                raw_p = Path(m_img.group(2).strip())
                cand = raw_p if raw_p.is_absolute() else (paper_dir / raw_p)
                if not cand.is_file() and not cand.with_suffix(".pdf").is_file():
                    cand = Path(m_img.group(2).strip())
                if cand.is_file() or cand.with_suffix(".pdf").is_file():
                    if alt_id:
                        inline_rendered_ids.add(alt_id)
                    if cand.is_file():
                        inline_rendered_paths.add(cand.resolve())
                    if cand.with_suffix(".pdf").is_file():
                        inline_rendered_paths.add(cand.with_suffix(".pdf").resolve())
        body += [
            r"\section*{" + _escape_text(heading) + "}",
            markdown_to_latex(sec_content, base_dir=paper_dir, output_dir=paper_dir),
        ]
    remaining_figures = [
        fig
        for fig in figures
        if str(fig.get("id") or fig.get("figure_id") or "") not in inline_rendered_ids
        and (not fig.get("path") or Path(str(fig["path"])).resolve() not in inline_rendered_paths)
    ]
    if remaining_figures:
        body.append(_figure_block(remaining_figures))
    body.append(r"\end{document}")
    preamble = (locate_bundle_root() / "templates/thesis/main.tex").read_text(encoding="utf-8")
    tex = run / "paper/main.tex"
    school = pack.get("school_format") or {}
    custom_tex = school.get("latex_template") or (school.get("template") if str(school.get("template", "")).endswith(".tex") else None)
    if custom_tex:
        template = Path(custom_tex).read_text(encoding="utf-8")
        if "{{TITLE}}" not in template or "{{BODY}}" not in template:
            raise ValueError("SCHOOL_TEX_REQUIRES_TITLE_AND_BODY_MARKERS")
        document = template.replace("{{TITLE}}", _escape_text(pack["title"])).replace("{{BODY}}", "\n\n".join(body[2:-1]))
    else:
        document = preamble + "\n" + "\n\n".join(body)
    write_text(tex, document)
    result["latex"] = {"status": "SUCCESS", "path": str(tex), "sha256": sha256_file(tex)}
    if requirements.get("pdf", True):
        try:
            result["pdf"] = compile_formal_pdf(run, tex)
        except (RuntimeError, OSError, ImportError, ValueError) as exc:
            result["pdf"] = {"status": "UNAVAILABLE", "detail": str(exc)}
    write_json(run / "paper/render-report.json", result)
    return result


def _save_state(project: Path, payload: dict) -> dict:
    previous = project / "thesis-state.json"
    history = project / "thesis-history"
    history.mkdir(exist_ok=True)
    if previous.is_file():
        (history / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") + ".json")).write_bytes(previous.read_bytes())
    write_json(previous, payload)
    return payload


def build(project: Path, *, run_id: str | None = None, author_sections: Path | None = None, render: bool = True) -> dict:
    project = external_project(project)
    pack = project_pack(project)
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id):
        raise ValueError("INVALID_RUN_ID")
    run = project / "thesis-runs" / run_id
    run.mkdir(parents=True, exist_ok=False)
    dump_pack(run, pack)
    write_text(run / "inputs/user-original.txt", pack.get("user_insight", ""))
    old_state = json.loads((project / "thesis-state.json").read_text(encoding="utf-8"))
    previous = None
    if old_state.get("latest_run"):
        p = project / "thesis-runs" / old_state["latest_run"] / "evidence-snapshot.json"
        if p.is_file():
            previous = json.loads(p.read_text(encoding="utf-8"))
    equations = registry_from_pack(pack)
    robustness = resolved_robustness(pack)
    literature = pack.get("literature") or {}
    sections = build_generic_longform(insight={"raw_user_insight": pack.get("user_insight", "")}, formal=pack.get("formalization", {}), numbers=pack.get("numbers", {}), equations=equations, pack=pack, robustness=robustness, literature=literature)
    if author_sections is not None:
        # Consume supplied sections with their existing provenance and contract;
        # do not regenerate a false current contract for edited scientific text.
        sections = json.loads(author_sections.read_text(encoding="utf-8"))
        if not isinstance(sections, dict) or not all(isinstance(v, str) for v in sections.values()):
            raise ValueError("AUTHOR_SECTIONS_MUST_BE_STRING_MAPPING")
    report = argument_report(pack, original=pack.get("user_insight", ""), sections=sections, figures=pack.get("figures", []),
                             source_roots={"literature": literature, "robustness": robustness})
    main = {f["figure_id"] for f in report["figure_alignment"] if f["placement"] == "MAIN"}
    figures = [f for f in pack.get("figures", []) if (f.get("id") or f.get("figure_id")) in main and f.get("path")]
    md = assemble(pack, sections, figures)
    write_text(run / "paper/candidate.md", md)
    write_json(run / "paper/sections.json", sections)
    write_json(run / "paper/equation-registry.json", equations.to_dict())
    write_json(run / "experiments/robustness.json", robustness)
    consistency = write_consistency_report(run, markdown=md, sections=sections, equations=equations.to_dict(), figures=figures)
    gaps = scientific_obligations(pack) + terminology_findings(pack, md)
    if robustness["missing_selected"] or robustness["rejected_rows"]:
        gaps.append({"priority": "P1", "code": "VALIDATION_INCOMPLETE", "detail": robustness["status"]})
    for name in ("equation", "figure_table"):
        gaps += [{"priority": "P1", **f} for f in consistency[name]["findings"] if f.get("severity") == "high"]
    report["findings"] += gaps
    report["ARGUMENT_READY"] = report["ARGUMENT_READY"] and not gaps
    report["SCIENTIFIC_REVIEW_PASSED"] = False
    report["scope"] = "Local content readiness; manuscript review, school format and author delivery remain separate"
    write_json(run / "reviews/scientific.json", report)
    write_json(run / "impact.json", impact_report(pack, previous))
    write_json(run / "evidence-snapshot.json", evidence_snapshot(pack))
    write_json(run / "review-subject.json", document_subject(pack, run))
    write_json(run / "paper/render-report.json", {"status": "NOT_RUN"})
    if pack.get("derivation_requests"):
        from .derivation import derive
        routine = []
        for request in pack["derivation_requests"]:
            try:
                routine.append(derive(request["expression"], variable=request.get("variable")))
            except (ValueError, ImportError, SyntaxError) as exc:
                routine.append({"status": "GAP", "request": request, "detail": str(exc)})
        write_json(run / "derivations/routine.json", routine)
    if render:
        try:
            export_documents(run, sections, pack, equations.to_dict(), figures)
        except (OSError, ValueError, ImportError) as exc:
            write_json(run / "paper/render-report.json", {"status": "ERROR", "detail": str(exc)})
    base_state = {
        "schema_version": 1,
        "system": "thesis",
        "state": "DRAFT_READY",
        "latest_run": run_id,
        "thesis_type": pack["thesis_type"],
    }
    computed_state, subjects_payload = _evaluate_status(project, state_override=base_state)
    if subjects_payload is not None:
        write_json(run / "delivery-subjects.json", subjects_payload)
    return _save_state(project, computed_state)


def document_subject(pack: dict, run: Path) -> dict:
    files = {}
    for row in pack.get("scientific_checks", []):
        for key in ("review_file", "production_file", "verification_file"):
            if row.get(key):
                p = Path(row[key]); files[str(p)] = sha256_file(p) if p.is_file() else "MISSING"
    for f in pack.get("figures", []):
        if f.get("path"):
            p = Path(f["path"]); files[str(p)] = sha256_file(p) if p.is_file() else "MISSING"
    return {"pack_sha256": fingerprint(pack), "markdown_sha256": fingerprint((run / "paper/candidate.md").read_text(encoding="utf-8")),
            "sections_sha256": sha256_file(run / "paper/sections.json"), "evidence": evidence_snapshot(pack), "review_and_figure_files": files}


def _human_accept(path: Path, subject: dict) -> bool:
    if not path.is_file():
        return False
    r = json.loads(path.read_text(encoding="utf-8"))
    return bool(r.get("schema_version") == 1 and r.get("source") == "USER_ORIGINAL" and r.get("identity") and r.get("response")
                and r.get("decision") == "ACCEPT" and r.get("subject_sha256") == fingerprint(subject)
                and r.get("unresolved") == [])


def _evaluate_status(project: Path, *, state_override: dict | None = None) -> tuple[dict, dict | None]:
    from ..paper_agent.consistency import check_equation_consistency, check_figure_table_consistency

    project = external_project(project)
    pack = project_pack(project)
    state = dict(state_override) if state_override is not None else json.loads((project / "thesis-state.json").read_text(encoding="utf-8"))
    if not state.get("latest_run"):
        return state, None
    run = project / "thesis-runs" / state["latest_run"]
    subject = document_subject(pack, run)
    stored = json.loads((run / "review-subject.json").read_text(encoding="utf-8"))
    if subject != stored:
        return {**state, "state": "EVIDENCE_CHANGED", "ready_for_delivery": False, "impact": impact_report(pack, stored.get("evidence"))}, None
    sections = json.loads((run / "paper/sections.json").read_text(encoding="utf-8"))
    md_text = (run / "paper/candidate.md").read_text(encoding="utf-8")
    robust = resolved_robustness(pack)
    review = argument_report(pack, original=pack.get("user_insight", ""), sections=sections, figures=pack.get("figures", []),
                             source_roots={"literature": pack.get("literature", {}), "robustness": robust})
    local_gaps = scientific_obligations(pack) + terminology_findings(pack, md_text)
    consistency_path = run / "reviews/consistency.json"
    if consistency_path.is_file():
        consistency = json.loads(consistency_path.read_text(encoding="utf-8"))
    else:
        eq_path = run / "paper/equation-registry.json"
        eq_data = json.loads(eq_path.read_text(encoding="utf-8")) if eq_path.is_file() else registry_from_pack(pack).to_dict()
        main_ids = {f["figure_id"] for f in review["figure_alignment"] if f["placement"] == "MAIN"}
        main_figs = [f for f in pack.get("figures", []) if (f.get("id") or f.get("figure_id")) in main_ids and f.get("path")]
        consistency = {
            "equation": check_equation_consistency(md_text, eq_data),
            "figure_table": check_figure_table_consistency(md_text, main_figs, sections, run_dir=run),
        }
    for name in ("equation", "figure_table"):
        local_gaps += [
            {"priority": "P1", **f}
            for f in (consistency.get(name) or {}).get("findings", [])
            if f.get("severity") == "high"
        ]
    review["ARGUMENT_READY"] = bool(review["ARGUMENT_READY"] and not local_gaps and not robust["missing_selected"] and not robust["rejected_rows"])
    if any(not Path(f.get("path", "")).is_file() for f in pack.get("figures", [])):
        review["ARGUMENT_READY"] = False
    scientific = bool(review["ARGUMENT_READY"] and _human_accept(run / "reviews/manuscript-review.json", subject))
    outputs = {p.name: sha256_file(p) for p in (run / "paper").iterdir() if p.suffix in {".md", ".docx", ".tex", ".pdf"}}
    school = pack.get("school_format") or {}
    templates = {k: str(school[k]) for k in ("template", "docx_template", "latex_template") if school.get(k)}
    template = bool(templates)
    format_subject = {"outputs": outputs, "school_format": school, "template_hashes": {k: sha256_file(Path(v)) if Path(v).is_file() else None for k, v in templates.items()}}
    formatted = bool(templates and all(format_subject["template_hashes"].values()) and _human_accept(run / "reviews/format-review.json", format_subject))
    delivery_subject = {"science": subject, "format": format_subject}
    approved = _human_accept(run / "reviews/delivery-approval.json", delivery_subject)
    render_report = json.loads((run / "paper/render-report.json").read_text(encoding="utf-8"))
    requested = pack.get("output_requirements") or {"docx": True, "pdf": True}
    def valid_render(kind):
        item = render_report.get(kind, {})
        path = Path(item.get("path") or "")
        return bool(item.get("status") == "SUCCESS" and path.is_file()
                    and path.resolve().is_relative_to(run.resolve()) and item.get("sha256") == sha256_file(path)
                    and not item.get("TYPESETTING_FATAL_WARNINGS"))
    rendered = all(valid_render(k) for k in ("docx", "pdf") if requested.get(k, True))
    # These subjects are prompts for real review, not fabricated approvals.
    subjects_payload = {"manuscript": subject, "format": format_subject, "delivery": delivery_subject}
    state.update(state="READY_FOR_AUTHOR_DELIVERY" if scientific and formatted and approved and rendered else "DRAFT_READY",
                 local_argument_ready=review["ARGUMENT_READY"], scientific_review_passed=scientific,
                 school_format_status="REVIEWED" if formatted else "PENDING_REVIEW" if template else "UNCONFIGURED",
                 author_delivery_approved=approved, rendered=rendered,
                 ready_for_delivery=bool(scientific and formatted and approved and rendered), run_dir=str(run))
    return state, subjects_payload


def status(project: Path) -> dict:
    computed_state, _ = _evaluate_status(project)
    return computed_state


def stage(project: Path) -> dict:
    project = external_project(project)
    state, subjects_payload = _evaluate_status(project)
    if not state.get("ready_for_delivery"):
        raise ValueError("THESIS_DELIVERY_GATES_NOT_MET")
    run = Path(state["run_dir"])
    if subjects_payload is not None:
        write_json(run / "delivery-subjects.json", subjects_payload)
    _save_state(project, state)
    files = {p.name: sha256_file(p) for p in (run / "paper").iterdir() if p.suffix in {".md", ".docx", ".tex", ".pdf"}}
    review_subjects = json.loads((run / "delivery-subjects.json").read_text(encoding="utf-8"))
    dest = run / "delivery-manifest.json"
    if dest.exists():
        existing = json.loads(dest.read_text(encoding="utf-8"))
        if existing.get("files") != files or existing.get("review_subjects") != review_subjects:
            raise ValueError("THESIS_DELIVERY_MANIFEST_STALE")
        return existing
    manifest = {"schema_version": 1, "system": "thesis", "files": files, "submitted": False, "review_subjects": review_subjects}
    write_json(dest, manifest)
    return manifest


def attach_review(pack_path: Path, review_path: Path, output: Path, claim_id: str, kind: str, unit: dict | None = None) -> dict:
    pack = load_project_pack(pack_path)
    subject = scientific_review_subject(pack, claim_id, kind, unit)
    record = json.loads(review_path.read_text(encoding="utf-8"))
    if record.get("subject_sha256") != fingerprint(subject):
        raise ValueError("REVIEW_SUBJECT_MISMATCH")
    external_project(output.parent)
    if output.exists():
        raise ValueError("OUTPUT_EXISTS_USE_NEW_PACK_VERSION")
    check_id = record.get("check_id") or "REVIEW-" + kind + "-" + claim_id
    if any(c.get("check_id") == check_id for c in pack.get("scientific_checks", [])):
        raise ValueError("REVIEW_ID_EXISTS_REUSE_OR_DECLARE_NEW_VERSION")
    check = {"check_id": check_id, "kind": kind, "claim_id": claim_id,
             "subject_sha256": fingerprint(subject), "review_file": str(review_path.resolve()), "review_file_sha256": sha256_file(review_path)}
    pack.setdefault("scientific_checks", []).append(check)
    from ..paper_agent.evidence_freshness import reviewed_subject
    if not reviewed_subject(pack, claim_id, kind, unit):
        raise ValueError("REVIEW_INCOMPLETE_OR_NOT_ATTRIBUTED_HUMAN_REVIEW")
    write_json(output, pack)
    return {"path": str(output), "review_id": check["check_id"], "adoption_changed": False}
