"""Thesis context for the existing Nature provider, handoff and return audit."""
from __future__ import annotations
import json
import shutil
from pathlib import Path
from ..contracts.nature_provider import nature_provider, nature_handoff, nature_registry, CAPABILITY_SKILLS, nature_handoff_location
from ..contracts.handoff import verify_handoff
from ..paper_strategy.nature_adapter import create_handoff, load_handoff
from ..paper_strategy.revision_audit import import_nature_result, _verify_handoff_lock
from ..paper_agent.evidence_freshness import claim_verification_status, fingerprint
from ..paper_agent.fidelity import argument_report
from ..paper_agent.io import write_json
from .workflow import project_pack, status, assemble


def discovery() -> dict:
    provider = nature_provider()
    return {"provider": provider.availability().status,
            "capabilities": {cap: {"discovered": bool(provider.resolve_skill(cap)), "skill": provider.resolve_skill(cap).name if provider.resolve_skill(cap) else None,
                                   "interface": "existing-provider-handoff-and-return-audit", "actual_call": "NOT_RUN"} for cap in CAPABILITY_SKILLS}}


def prepare(project: Path, capability: str) -> dict:
    pack = project_pack(project)
    state = status(project)
    if not state.get("run_dir") or state["state"] == "EVIDENCE_CHANGED":
        raise ValueError("BUILD_CURRENT_DRAFT_FIRST")
    run = Path(state["run_dir"])
    provider = nature_provider()
    skill = provider.resolve_skill(capability)
    if skill is None:
        result = {"status": "UNAVAILABLE", "capability": capability, "actual_call": "NOT_RUN"}
        write_json(run / "nature-unavailable.json", result)
        return result
    # A derived projection for the EXISTING handoff contract, never a second authority.
    claims = []
    human = []
    for t in pack.get("idea_argument_trace", []):
        cid = t.get("claim_id") or t.get("paper_sentence_or_claim_id")
        claims.append({"claim_id": cid, "claim_text": t.get("claim", ""), "claim_type": "result",
                       "verification_status": "verified" if claim_verification_status(pack, str(cid)) == "VERIFIED" else "unverified",
                       "source_experiment": t.get("experiment_id"), "adoption_status": t.get("adoption_status"), "number_evidence": []})
        if t.get("failure_or_limit"):
            claims.append({"claim_id": str(cid) + "-boundary", "claim_text": t["failure_or_limit"], "claim_type": "limitation"})
        decision = t.get("author_confirmation") or {}
        if decision.get("source") == "USER_ORIGINAL" and decision.get("confirmed"):
            human.append({"confirmed": True, "author_response": decision.get("response", "")})
    context = {"system": "thesis", "thesis_type": pack["thesis_type"], "capability": capability,
               "school_format": pack.get("school_format"), "author_instructions": pack.get("author_instructions", []),
               "proof_correctness": "Never certified by polishing or general peer review", "pack_sha256": fingerprint(pack),
               "return": "Writing: existing sections/provenance JSON. Other outputs: producer handoff metadata and untouched files.",
               "unavailable_policy": "Continue independent work; no simulated provider output"}
    ident, directory, request = create_handoff(project=run, question_id="THESIS", skill_name=skill.name,
        author_draft=run / "paper/candidate.md", ledger={"schema_version": 1, "claims": claims}, human_entries=human,
        figure_contracts=[], task_context=context)
    return {"status": "HANDOFF_PREPARED", "handoff_id": ident, "path": str(directory), "resolved_skill": request.get("resolved_location"), "actual_call": "NOT_RUN", "invocation": "Host reads installed SKILL.md with instructions.md; CLI does not pretend to execute a declarative Skill"}


def receive(project: Path, handoff_id: str, result_path: Path, *, metadata: Path | None = None) -> dict:
    pack = project_pack(project)
    state = status(project)
    if not state.get("run_dir") or state["state"] == "EVIDENCE_CHANGED":
        raise ValueError("NATURE_RETURN_CONTEXT_STALE")
    run = Path(state["run_dir"])
    directory, request = load_handoff(run, handoff_id)
    _verify_handoff_lock(project=run, directory=directory, request=request)
    context = json.loads((directory / "task-context.json").read_text(encoding="utf-8"))
    if context.get("pack_sha256") != fingerprint(pack):
        raise ValueError("NATURE_RETURN_PACK_CHANGED")
    capability = context["capability"]
    raw = directory / ("returned-raw" + result_path.suffix)
    if raw.exists():
        raise FileExistsError("RETURN_ALREADY_RECORDED_USE_NEW_HANDOFF")
    shutil.copy2(result_path, raw)
    if capability in {"writing.compose", "writing.polish"}:
        sections = json.loads(raw.read_text(encoding="utf-8"))
        if not isinstance(sections, dict) or not all(isinstance(v, str) for v in sections.values()):
            raise ValueError("SOURCE_BOUND_SECTIONS_REQUIRED")
        robustness = json.loads((run / "experiments/robustness.json").read_text(encoding="utf-8"))
        report = argument_report(pack, original=pack.get("user_insight", ""), sections=sections, figures=pack.get("figures", []),
                                source_roots={"literature": pack.get("literature", {}), "robustness": robustness})
        # Content findings cannot be waived by the external provider.
        extra = [{"code": f["code"], "detail": f["detail"], "classification": "scientific_review_required"}
                 for f in report["findings"] if f["priority"] in {"P0", "P1"}]
        revised = directory / "returned-rendered.md"
        revised.write_text(assemble(pack, sections, []), encoding="utf-8")
        audit_path, refined, result = import_nature_result(project=run, handoff_id=handoff_id, result_path=revised, additional_findings=extra)
        return {"status": "REFINED_CANDIDATE" if result.accepted else "REVIEW_REQUIRED", "audit": str(audit_path),
                "refined": str(refined) if refined else None, "author_overwritten": False,
                "scientific_approval_changed": False, "actual_call": "RETURN_RECEIVED; execution provenance must be supplied by host"}
    if metadata is None:
        return {"status": "RAW_RETURN_RETAINED", "path": str(raw), "normalized_import": "NOT_RUN: metadata required", "scientific_approval_changed": False}
    info = json.loads(metadata.read_text(encoding="utf-8"))
    provider = nature_provider()
    skill = provider.resolve_skill(capability)
    if skill is None:
        return {"status": "UNAVAILABLE", "raw": str(raw)}
    manifest = nature_handoff(run, capability=capability, skill=skill, raw_output=raw,
                              records=info.get("records", []), claims=info.get("claims", []),
                              uncertainties=info.get("uncertainties", []), conflicts=info.get("conflicts", []),
                              output_artifacts=[run / p for p in info.get("artifacts", [])], human_review=info.get("human_review"), handoff_id=handoff_id + "-return")
    target = nature_handoff_location(run, manifest)
    write_json(target, manifest)
    result = verify_handoff(run, target, purpose="review", registry=nature_registry())
    return {"status": "CANDIDATE_EVIDENCE" if result["passed"] else result["verification_status"], "handoff": str(target), "review": result,
            "scientific_approval_changed": False, "automatic_pack_merge": False}
