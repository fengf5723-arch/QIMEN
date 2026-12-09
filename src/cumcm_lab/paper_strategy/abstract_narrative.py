"""Host-written abstracts: source checks, independent review, adoption and export."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from typing import Any


def build_narrative_candidate(sheet: dict[str, Any], paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    from .abstract_factsheet import abstract_units, select_abstract_material
    units = abstract_units(sheet)
    original = copy.deepcopy(sheet)
    plan = paragraphs
    if "complete_facts" in sheet:
        current = select_abstract_material(sheet["complete_facts"], question_id=sheet.get("question_id"),
                                          contribution_synthesis=sheet.get("contribution_synthesis"))
        if current != sheet.get("selection"):
            raise ValueError("NARRATIVE_SELECTION_STALE")
    source = {u["fact_id"]: u for u in units}
    covered = set()
    paragraphs = []
    for row in plan:
        ids = row.get("source_ids") or []
        if not ids or set(ids) - source.keys() or not row.get("text", "").strip():
            raise ValueError("NARRATIVE_SOURCE_LINK_MISSING")
        covered.update(ids)
        paragraphs.append({"text": row["text"].strip(), "source_ids": ids,
                           "source_units": [copy.deepcopy(source[i]) for i in ids]})
    if covered != source.keys():
        raise ValueError("NARRATIVE_REQUIRED_MATERIAL_UNCOVERED")
    text = "\n\n".join(p["text"] for p in paragraphs)
    forbidden = ("Claim ID", "WHY/WHAT", "已有分析指出", "来源待核验", "检查通过")
    if any(word in text for word in forbidden):
        raise ValueError("NARRATIVE_INTERNAL_LANGUAGE")
    return {"text": text, "paragraphs": paragraphs,
            "source_sheet": original, "coverage_status": "COMPLETE_SOURCE_LINKS",
            "fidelity_status": "REQUIRES_INDEPENDENT_SEMANTIC_REVIEW",
            "quality_status": "REQUIRES_READING_REVIEW",
            "accepted": False}


# Host-agent workflow. The host supplies actual isolated agent responses; this
# module verifies freshness/structure/numbers and consumes, never invents, review.
import hashlib
import re
import uuid
from datetime import datetime, timezone
from ..paper_agent.evidence_freshness import REVIEW_DIMENSIONS, abstract_host_receipt, digest as _digest


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _save(path, value):
    from .config import atomic_write_object
    atomic_write_object(Path(path), value)


def _materials(path):
    from .abstract_factsheet import fact_sheet_from_ledger, build_abstract_fact_sheet
    from .contribution_synthesis import build_contribution_synthesis
    path = Path(path).resolve()
    data = _read(path)
    sources = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()}
    for name in data.get("source_files", []):
        source = Path(name).resolve()
        sources[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    trace_packet = {}
    if "trace_pack_path" in data:
        from ..paper_agent.project_pack import is_b_task_pack
        from ..paper_agent.longform_generic import build_generic_longform, _eq_registry
        from .abstract_factsheet import trace_abstract_fact_sheet
        source = Path(data["trace_pack_path"]).resolve()
        pack = _read(source)
        if is_b_task_pack(pack):
            raise ValueError("TRACE_ABSTRACT_REQUIRES_GENERIC_PACK")
        sources[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
        canonical = build_generic_longform(pack=pack,
            insight={"raw_user_insight": str(pack.get("user_insight") or "")},
            formal=pack.get("formalization") or {}, numbers=pack.get("numbers") or {}, equations=_eq_registry(pack))
        baseline = json.loads(canonical["_abstract_review"])
        if not baseline["passed"]:
            raise ValueError("TRACE_ABSTRACT_SOURCE_INCOMPLETE")
        selection = json.loads(canonical["_abstract_selection"])
        units = [u for u in json.loads(canonical["_content_provenance"]) if u["section"] == "abstract"]
        sheet = trace_abstract_fact_sheet(units, selection, baseline["diagnostic_messages"])
        trace_packet = {"trace_pack": pack, "trace_selection": selection,
                        "trace_units": units, "canonical_abstract": canonical["abstract"]}
    elif "ledger" in data:
        ledger = data["ledger"]
        project = Path(data["contribution_project"])
        # Bind concrete evidence even when the host omitted it from source_files.
        for claim in ledger["claims"]:
            artifact = claim.get("source_artifact")
            if artifact and artifact != "unknown":
                target = Path(artifact)
                if not target.is_absolute(): target = project / target
                if not target.is_file():
                    raise ValueError("ABSTRACT_SOURCE_MISSING: " + str(target))
                sources[str(target.resolve())] = hashlib.sha256(target.read_bytes()).hexdigest()
        from .config import semantic_gate_enabled, load_manifest_question, semantic_binding_context
        from .claim_ledger import claim_semantics_gate_enabled, claim_epistemic_readiness, semantic_binding_readiness, validate_claim_ledger
        semantic = semantic_gate_enabled(project)
        managed = claim_semantics_gate_enabled(project, ledger)
        if semantic or managed:
            question = load_manifest_question(project, data.get("question_id", "Q1"))
            if question != data["question"] or validate_claim_ledger(ledger):
                raise ValueError("ABSTRACT_MANAGED_SOURCE_INVALID")
            if not claim_epistemic_readiness(ledger, semantic_gate_enabled=managed, question=question)["passed"]:
                raise ValueError("ABSTRACT_CLAIM_NOT_READY")
            if semantic:
                context = semantic_binding_context(project, data.get("question_id", "Q1"), question)
                if not semantic_binding_readiness(ledger, semantic_gate_enabled=True,
                    current_semantic_contract_hash=context["semantic_contract_hash"],
                    current_source_result_hash=context["result_hash"], current_evidence_hashes=context["evidence_hashes"])["passed"]:
                    raise ValueError("ABSTRACT_SEMANTIC_SOURCE_STALE")
        syn = build_contribution_synthesis(project, data.get("question_id", "Q1"), ledger)
        sheet = fact_sheet_from_ledger(problem=data["question"]["problem"], ledger=ledger,
                                      question=data["question"], contribution_synthesis=syn)
        if sheet["selection"].get("missing_evidence"):
            raise ValueError("ABSTRACT_SELECTION_GAPS: " + str(sheet["selection"]["missing_evidence"]))
    elif data.get("kind") in ("public_historical_reexpression", "synthetic_fixture"):
        if data.get("kind") == "synthetic_fixture" and not data.get("fixture_only"):
            raise ValueError("SYNTHETIC_FIXTURE_MARKER_REQUIRED")
        # Historical notes are original source material, not a generated abstract.
        notes = Path(data["notes_path"]).resolve()
        sources[str(notes)] = hashlib.sha256(notes.read_bytes()).hexdigest()
        parts = notes.read_text(encoding="utf-8").split("\n## ")[1:]
        sheet = build_abstract_fact_sheet(problem=data["problem"], core_methods="",
            questions={str(i): {"statement": t, "result": t,
                "status": "saved_published_case_not_new_experiment", "result_source": str(notes)}
                for i, t in enumerate(parts)}, key_innovations=[], key_metrics={},
            validated_strengths=[], limitations=[], forbidden_claims=[])
    else:
        raise ValueError("ABSTRACT_MATERIALS_REQUIRE_EXISTING_FACTS")
    return {"materials": data, "sheet": sheet, "source_hashes": sources, **trace_packet}


def prepare_abstract(project, materials, writer_id, reviewer_id):
    from .abstract_factsheet import abstract_units
    if not writer_id or not reviewer_id or writer_id == reviewer_id:
        raise ValueError("DISTINCT_HOST_AGENTS_REQUIRED")
    packet = _materials(materials)
    run = Path(project) / "paper" / "abstract-runs" / uuid.uuid4().hex
    run.mkdir(parents=True)
    request = {"run_id": run.name, "created_at": datetime.now(timezone.utc).isoformat(),
        "materials_path": str(Path(materials).resolve()), "input_digest": _digest(packet),
        "writer_id": writer_id, "reviewer_id": reviewer_id, "packet": packet,
        "units": abstract_units(packet["sheet"]),
        "instructions": "Read original facts and existing selection. Generate your own paragraph plan and Chinese abstract; do not read old abstracts. Preserve scope and adverse outcomes. Return paragraphs with source_ids. Review is a separate agent call.",
        "adoption_scope": "process adoption only; not human approval, experiment certification or award certification"}
    _save(run / "request.json", request)
    return {"status": "WRITING_REQUIRED", "run": str(run), "request": str(run / "request.json")}


def _current(run):
    from .abstract_factsheet import abstract_units
    request = _read(Path(run) / "request.json")
    current = _materials(request["materials_path"])
    if _digest(current) != request["input_digest"]:
        raise ValueError("ABSTRACT_INPUT_STALE")
    if (request.get("packet") != current
            or request.get("units") != abstract_units(current["sheet"])):
        raise ValueError("ABSTRACT_REQUEST_SOURCE_CHANGED")
    return request


from .number_lint import extract_numbers, lint_text_numbers, source_number_ledger, traced_numbers, _normalized_number


def _number_options(unit):
    options = {token: {token} for token, _ in extract_numbers(unit["text"], equivalent=True)}
    original = source_number_ledger({"text": unit["text"]})
    for row in traced_numbers(original):
        disp_nums = extract_numbers(str(row["display_value"]), equivalent=True)
        if not disp_nums:
            continue
        token = disp_nums[0][0]
        options.setdefault(token, {token})
        for evidence in traced_numbers(_unit_number_ledger(unit)):
            ledger = {"claims": [{"number_evidence": [evidence]}]}
            text = str(row["display_value"]) + " " + str(row.get("unit", ""))
            if lint_text_numbers(text, ledger)["traced_count"]:
                src_nums = extract_numbers(str(evidence.get("source_value", "")), equivalent=True)
                if src_nums:
                    options[token].update(src_nums[0][:1])
                ev_disp_nums = extract_numbers(str(evidence.get("display_value", "")), equivalent=True)
                if ev_disp_nums:
                    options[token].update(ev_disp_nums[0][:1])
    return options


def _unit_number_ledger(unit):
    evidence = unit.get("number_evidence") or []
    original = source_number_ledger({"text": unit["text"]})
    if not evidence:
        return original
    items = []
    for item in evidence:
        if "display_value" in item:
            items.append(item)
            continue
        value = item.get("source_value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        precision = item.get("display_precision")
        rounded = type(precision) is int and 0 <= precision <= 20
        matching = {}
        for row in traced_numbers(original):
            percentage = str(row["display_value"]).rstrip().endswith(("%", "％"))
            display = f"{value * (100 if percentage else 1):.{precision}f}" + ("%" if percentage else "") if rounded else str(value)
            if (_normalized_number(str(row["source_value"])) == _normalized_number(str(value))
                    or _normalized_number(str(row["source_value"])) == _normalized_number(display)):
                matching = row
                break
        bound = {**item, "display_value": str(value), "rounding_rule": "exact",
                 "unit": item.get("unit", matching.get("unit", ""))}
        items.append(bound)
        if rounded:
            percentage = str(matching.get("display_value", "")).rstrip().endswith(("%", "％"))
            display = f"{value * (100 if percentage else 1):.{precision}f}" + ("%" if percentage else "")
            items.append({**bound, "display_value": display, "rounding_rule": f".{precision}f"})
    return {"claims": [{"claim_id": unit["fact_id"], "number_evidence": items}]}


def numeric_review(request, candidate):
    units = {u["fact_id"]: u for u in request["units"]}
    findings = []
    realized = {key: set() for key in units}
    for i, paragraph in enumerate(candidate["paragraphs"]):
        ledger = {"claims": [claim for key in paragraph["source_ids"]
                             for claim in _unit_number_ledger(units[key])["claims"]]}
        checked = lint_text_numbers(paragraph["text"], ledger)
        for item in checked["findings"]:
            if item["status"] == "UNTRACED_NUMBER":
                findings.append({"code": "UNSUPPORTED_NUMBER", "paragraph": i,
                                 "number": item["token"], "unit": item["unit"]})
        for key in paragraph["source_ids"]:
            own = lint_text_numbers(paragraph["text"], _unit_number_ledger(units[key]))
            for item in own["findings"]:
                if item["status"] == "traced":
                    item_nums = extract_numbers(item["token"], equivalent=True)
                    if item_nums:
                        realized[key].add(item_nums[0][0])
    # Claims selected as necessary retain their numeric information. Historical
    # notes contain auxiliary tables; semantic review decides relevant coverage.
    if "complete_facts" in request["packet"]["sheet"]:
        for key, unit in units.items():
            for original, variants in _number_options(unit).items():
                if not variants & realized[key]:
                    findings.append({"code": "REQUIRED_NUMBER_MISSING", "source_id": key, "number": original})
    return {"findings": findings, "scope": "source links, units, selected numeric presence and allowed exact/declared-rounded values; meaning and conditions require independent AI review"}


def submit_candidate(run, response, actor):
    run = Path(run)
    request = _current(run)
    if actor != request["writer_id"]:
        raise ValueError("WRITER_ID_MISMATCH")
    if (run / "candidate.json").exists():
        raise ValueError("IMMUTABLE_CANDIDATE_USE_NEW_RUN")
    raw = _read(response)
    candidate = build_narrative_candidate(request["packet"]["sheet"], raw["paragraphs"])
    candidate.update(writer_id=actor, input_digest=request["input_digest"],
                     organization=raw.get("organization"), response_hash=hashlib.sha256(Path(response).read_bytes()).hexdigest())
    candidate["candidate_digest"] = _digest(candidate)
    _save(run / "candidate.json", candidate)
    (run / "candidate.md").write_text(candidate["text"], encoding="utf-8")
    deterministic = numeric_review(request, candidate)
    _save(run / "automatic-check.json", deterministic)
    review_request = {"input_digest": request["input_digest"], "candidate_digest": candidate["candidate_digest"],
        "reviewer_id": request["reviewer_id"], "original_request": request,
        "candidate": candidate, "automatic_check": deterministic,
        "required_dimensions": REVIEW_DIMENSIONS,
        "instructions": "Independently read original facts and candidate. Each dimension needs decision accept/reject and specific evidence. Give overall decision accept/reject and remaining limitations. Source IDs and numbers alone are not semantic proof. Do not alter facts or candidate. This is AI review, not human approval."}
    _save(run / "review-request.json", review_request)
    return {"status": "INDEPENDENT_REVIEW_REQUIRED", "run": str(run), "review_request": str(run / "review-request.json")}


def _check_review(request, candidate, review, actor):
    check = dict(candidate); identity = check.pop("candidate_digest")
    if _digest(check) != identity:
        raise ValueError("ABSTRACT_CANDIDATE_CHANGED")
    if actor != request["reviewer_id"] or actor == candidate["writer_id"] or review.get("reviewer_id") != actor:
        raise ValueError("INDEPENDENT_REVIEWER_REQUIRED")
    if review.get("input_digest") != request["input_digest"] or review.get("candidate_digest") != identity:
        raise ValueError("ABSTRACT_REVIEW_STALE")
    dimensions = review.get("dimensions", {})
    if any(not isinstance(dimensions.get(k), dict) or not dimensions[k].get("evidence")
           or dimensions[k].get("decision") not in ("accept", "reject") for k in REVIEW_DIMENSIONS):
        raise ValueError("INCOMPLETE_SEMANTIC_REVIEW")
    automatic = numeric_review(request, candidate)
    adopted = (not automatic["findings"] and review.get("decision") == "accept"
               and all(dimensions[k]["decision"] == "accept" for k in REVIEW_DIMENSIONS))
    return adopted, automatic


def consume_review(run, response, actor):
    run = Path(run)
    request = _current(run)
    candidate = _read(run / "candidate.json")
    review = _read(response)
    adopted, automatic = _check_review(request, candidate, review, actor)
    identity = candidate["candidate_digest"]
    receipt = {"accepted": adopted, "status": "ADOPTED" if adopted else "REJECTED",
        "input_digest": request["input_digest"], "candidate_digest": identity,
        "writer_id": candidate["writer_id"], "reviewer_id": actor,
        "review": review, "automatic_check": automatic,
        "review_response_hash": hashlib.sha256(Path(response).read_bytes()).hexdigest(),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "trust_boundary": "Host attests actual distinct agent calls. Local JSON is not a cryptographic identity proof. AI review can miss errors; no human or experimental certification.",
        "scope": request["adoption_scope"]}
    (run / "review-response.json").write_bytes(Path(response).read_bytes())
    _save(run / "adoption.json", receipt)
    if adopted:
        (run / "adopted.md").write_text(candidate["text"], encoding="utf-8")
    return {"status": receipt["status"], "run": str(run), "accepted": adopted}


def load_current_adoption(run, *, pack=None):
    """Read and revalidate the existing host decision; never mint a new receipt."""
    run = Path(run)
    request = _current(run)
    state = abstract_host_receipt(run, pack=pack)
    receipt = state["receipt"]
    candidate = state["candidate"]
    rebuilt = build_narrative_candidate(request["packet"]["sheet"], candidate["paragraphs"])
    if rebuilt["text"] != candidate["text"] or rebuilt["paragraphs"] != candidate["paragraphs"]:
        raise ValueError("ABSTRACT_CANDIDATE_SOURCE_CHANGED")
    accepted, _ = _check_review(request, candidate, receipt["review"], request["reviewer_id"])
    if not accepted:
        raise ValueError("CURRENT_ADOPTION_REQUIRED")
    packet = request["packet"]
    if pack is not None:
        from .abstract_factsheet import select_trace_abstract
        if (_digest(pack) != _digest(packet.get("trace_pack"))
                or select_trace_abstract(pack) != packet.get("trace_selection")):
            raise ValueError("ABSTRACT_HOST_SOURCE_MISMATCH")
    if "trace_pack" in packet:
        from ..paper_agent.section_contracts import editorial_key
        # Applies to export too. AI review cannot replace an attributed human
        # review required for a scientific rewrite of the current trace.
        if editorial_key(candidate["text"]) != editorial_key(packet["canonical_abstract"]):
            raise ValueError("ABSTRACT_HOST_SCIENTIFIC_REWRITE_REQUIRES_REVIEW")
    return state


def export_abstract(run, renderer, python):
    import subprocess
    import os
    from ..workflows.failures import ArtifactError, ValidationGateError
    from docx import Document
    from docx.shared import Cm, Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    run = Path(run)
    current = load_current_adoption(run)
    request, candidate = current["request"], current["candidate"]
    identity = candidate["candidate_digest"]
    text = candidate["text"]
    meta = request["packet"]["materials"]
    out = run / ("export-" + uuid.uuid4().hex); out.mkdir()
    log_path = out / "render.log"
    log_path.write_text("render not started\n", encoding="utf-8")

    def failure(stage, reason, exit_code=None, error_type=ArtifactError):
        return error_type(f"stage={stage}; reason={reason}; exit_code={exit_code}; "
                          f"log={log_path}; 正式文件未替换")

    def current_adoption():
        try:
            if load_current_adoption(run) != current:
                raise ValueError("CURRENT_ADOPTION_CHANGED")
        except (ValueError, OSError) as exc:
            raise ValueError(str(failure("adoption", str(exc)))) from exc

    doc = Document(); section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Cm(2.51)
    normal = doc.styles["Normal"]; normal.font.name = "Times New Roman"; normal.font.size = Pt(12)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    pf = normal.paragraph_format; pf.line_spacing = 1.5; pf.space_after = Pt(6); pf.first_line_indent = Pt(24)
    for title, size in ((meta["title"], 16), ("摘  要", 14)):
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Pt(0); p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(12)
        r = p.add_run(title); r.bold = True; r.font.size = Pt(size); r.font.name = "Times New Roman"
        r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "黑体")
    for paragraph in text.split("\n\n"):
        paragraph = re.sub(r"(\d+(?:\.\d+)?)([–—])(\d+(?:\.\d+)?)", lambda m: m[1] + "\u2060" + m[2] + "\u2060" + m[3], paragraph)
        p = doc.add_paragraph(re.sub(r"(?<=\d) (m|s|kg|元)\b", "\u00a0\\1", paragraph))
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY; p.paragraph_format.widow_control = True
    p = doc.add_paragraph(); p.paragraph_format.first_line_indent = Pt(0)
    p.add_run("关键词：").bold = True; p.add_run(meta["keywords"])
    footer = section.footer.paragraphs[0]; footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.first_line_indent = Pt(0)
    field = OxmlElement("w:fldSimple"); field.set(qn("w:instr"), "PAGE"); footer._p.append(field)
    docx = out / "abstract.docx"; doc.save(docx)
    actual = "\n\n".join(p.text.replace("\u00a0", " ").replace("\u2060", "") for p in Document(docx).paragraphs[2:-1])
    if actual != text:
        raise failure("docx_validation", "DOCX_BODY_MISMATCH", error_type=ValidationGateError)
    command = [str(python), str(renderer), str(docx), "--output_dir", str(out / "render"), "--emit_pdf"]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=os.environ.copy(),
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_path.write_text(f"{type(exc).__name__}: {exc}", encoding="utf-8")
        raise failure("render_start", str(exc)) from exc
    log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        reason = (result.stderr or result.stdout or "renderer failed").strip()[-500:]
        cause = subprocess.CalledProcessError(result.returncode, command, result.stdout, result.stderr)
        raise failure("render", reason, result.returncode) from cause
    current_adoption()
    pdf = out / "render" / "abstract.pdf"
    try:
        from pypdf import PdfReader
        pages = PdfReader(pdf).pages
    except Exception as exc:
        raise failure("pdf_read", f"{type(exc).__name__}: {exc}", result.returncode) from exc
    compact = lambda value: re.sub(r"\s+", "", value).replace("\u2060", "")
    if len(pages) != 1:
        raise failure("pdf_validation", f"PDF_PAGE_LIMIT: expected=1 actual={len(pages)}",
                      result.returncode, ValidationGateError)
    if compact(text) not in compact("".join(p.extract_text() for p in pages)):
        raise failure("pdf_validation", "PDF_BODY_MISMATCH", result.returncode, ValidationGateError)
    current_adoption()
    # Publish only a complete verified set. Prior success is kept on any failure.
    generated = run.parents[1] / "generated"; generated.mkdir(exist_ok=True)
    (out / "abstract.md").write_text(text, encoding="utf-8")
    publish = {"abstract.md": out / "abstract.md", "abstract.docx": docx,
               "abstract.pdf": pdf, "abstract-preview.png": out / "render" / "page-1.png"}
    report = {"run": str(run), "accepted": True, "input_digest": request["input_digest"],
        "candidate_digest": identity, "pages": 1, "docx_body_matches": True, "pdf_body_matches": True,
        "files": {name: hashlib.sha256(source.read_bytes()).hexdigest() for name, source in publish.items()},
        "visual_review": "required: host must inspect rendered page"}
    _save(run / "export.json", report)
    publish["abstract-current.json"] = run / "export.json"
    current_adoption()
    try:
        _publish_files(generated, publish)
    except OSError as exc:
        raise failure("publish", str(exc), result.returncode) from exc
    return report


def _publish_files(generated, publish):
    """Commit a complete render set, rolling back a failed replacement."""
    import shutil
    if any((generated / name).exists() for name in publish):
        history = generated / "abstract-history" / uuid.uuid4().hex; history.mkdir(parents=True)
        for name in dict.fromkeys((*publish, "abstract-current.json")):
            if (generated / name).exists(): shutil.copy2(generated / name, history / name)
    staging = next(iter(publish.values())).parent / ("publish-" + uuid.uuid4().hex)
    staging.mkdir()
    for name, source in publish.items():
        shutil.copy2(source, staging / name)
    replaced = []
    try:
        for name in publish:
            (staging / name).replace(generated / name)
            replaced.append(name)
    except OSError:
        # Restore only replacements that succeeded; locked, untouched files do
        # not need to be rewritten. The authoritative pointer remains unchanged.
        for name in reversed(replaced):
            if "history" in locals() and (history / name).exists():
                shutil.copy2(history / name, generated / name)
            else:
                (generated / name).unlink(missing_ok=True)
        raise
