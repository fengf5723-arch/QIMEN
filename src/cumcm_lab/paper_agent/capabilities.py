"""Internal provider and capability handlers for the one-click paper template."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..agent.invocation import InternalCapabilityInvoker, ProviderInvocationLayer
from ..agent.planner import CapabilitySpec
from ..contracts.capability import (
    Capability,
    ProviderAvailability,
    ProviderDescription,
    ProviderRegistry,
)
from .equations import default_b_task_registry
from .experiment_live import run_missing_experiments
from .extract import PROBLEM_FACTS, load_certified_numbers, snapshot_btask_inputs, snapshot_project_inputs
from .figures import render_figures
from .insight import freeze_raw_user_insight, load_frozen_insight, write_formalization
from .io import evidence_ref, sha256_file, write_json, write_text
from .literature_live import search_and_verify
from .longform import assemble_longform, build_longform, write_paper_plan, write_section_index
from .longform_generic import _eq_registry as generic_eq_registry
from .project_pack import is_b_task_pack
from .package import stage_final_package, write_docx, write_pdf_matplotlib
from .review import MAX_REVISION_ROUNDS, available_revision_repairs, finding_disposition, review_paper, revise_bounded
from .robustness_live import run_robustness
from .typeset_formal import compile_formal_pdf, write_cumcm_tex
from .writers import write_claim_ledger, write_markdown

PROVIDER_ID = "qimen-paper-agent"
TEMPLATE_NAME = "one-click-paper"

ONE_CLICK_SPECS = (
    CapabilitySpec("problem.structure", produces=("problem-map",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("insight.freeze", requires=("problem.structure",), produces=("raw-insight",),
                   verification="EVIDENCE_PRESENT"),
    CapabilitySpec("model.formalize", requires=("insight.freeze",), produces=("formal-model",),
                   verification="EVIDENCE_PRESENT"),
    CapabilitySpec(
        "literature.search",
        requires=("model.formalize",),
        produces=("literature-record",),
        verification="EVIDENCE_PRESENT",
        retry_attempts=2,
        fallback_capability="literature.context",
        optional=True,
    ),
    CapabilitySpec(
        "experiment.evidence",
        requires=("model.formalize",),
        produces=("artifact-index",),
        verification="EVIDENCE_PRESENT",
        retry_attempts=2,
    ),
    CapabilitySpec("analysis.robustness", requires=("experiment.evidence",),
                   produces=("robustness-note",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("figure.artifact", requires=("experiment.evidence",),
                   produces=("figure-outputs",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("paper.claims", requires=("experiment.evidence", "insight.freeze"),
                   produces=("claim-ledger",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec(
        "paper.content",
        requires=("paper.claims", "figure.artifact", "literature.search"),
        produces=("draft-section",),
        verification="EVIDENCE_PRESENT",
    ),
    CapabilitySpec("review.findings", requires=("paper.content",),
                   produces=("review-report",), verification="EVIDENCE_PRESENT"),
    CapabilitySpec("paper.revise", requires=("review.findings",),
                   produces=("revised-draft",), verification="PAPER_REVISION_CURRENT", retry_attempts=MAX_REVISION_ROUNDS),
    CapabilitySpec("typesetter.render", requires=("paper.revise",),
                   produces=("docx", "pdf"), verification="EVIDENCE_PRESENT"),
    CapabilitySpec(
        "delivery.staging",
        requires=("typesetter.render",),
        produces=("delivery-candidate",),
        verification="HUMAN_APPROVAL",
        human_gate=True,
    ),
)

CAPABILITY_NAMES = tuple(spec.capability for spec in ONE_CLICK_SPECS) + ("literature.context",)


class PaperAgentProvider:
    def describe(self) -> ProviderDescription:
        return ProviderDescription(
            provider_id=PROVIDER_ID,
            kind="internal",
            capabilities=CAPABILITY_NAMES,
            version="1",
            optional=False,
            source="cumcm_lab.paper_agent",
        )

    def availability(self) -> ProviderAvailability:
        return ProviderAvailability(provider_id=PROVIDER_ID, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        if name not in CAPABILITY_NAMES:
            return None
        return Capability(name=name, version="1", description="one-click paper step", produces=())


def paper_registry() -> ProviderRegistry:
    # A dedicated registry: the default one also declares paper.content on
    # qimen-argument, which would win the planner's name sort and then fail
    # because this layer does not invoke argument.
    registry = ProviderRegistry()
    registry.register(PaperAgentProvider())
    return registry


def _run_dir(request: Any) -> Path:
    raw = request.inputs.get("run_dir")
    if not raw:
        raise ValueError("RUN_DIR_REQUIRED")
    return Path(raw)


def _ok(request: Any, path: Path, evidence_id: str, **extra: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    ref = evidence_ref(path, run_dir, evidence_id)
    payload = {
        "status": "SUCCESS",
        "evidence": [ref],
        "artifacts": [ref["path"]],
        "outputs": [ref["path"]],
        "tool_calls": 1,
        "provenance": {"provider": PROVIDER_ID, "capability": request.capability},
    }
    payload.update(extra)
    return payload


def _nature_availability() -> dict[str, Any]:
    try:
        from ..contracts.nature_provider import nature_provider

        availability = nature_provider().availability()
        return {"status": availability.status, "reason": getattr(availability, "reason", "")}
    except Exception as exc:  # Nature must never crash QIMEN
        return {"status": "UNAVAILABLE", "reason": type(exc).__name__ + ":" + str(exc)}


def _pack(run_dir: Path) -> dict[str, Any]:
    path = Path(run_dir) / "inputs" / "project-pack.json"
    if path.is_file():
        return __import__("json").loads(path.read_text(encoding="utf-8"))
    raw = {}
    return raw


def handle_problem_structure(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    pack = request.inputs.get("pack") if isinstance(request.inputs.get("pack"), dict) else {}
    for name in request.inputs.get("drop_certified") or []:
        if not isinstance(name, str) or name in {"", ".", ".."} or "/" in name or "\\" in name or Path(name).is_absolute():
            raise ValueError("INVALID_DROP_CERTIFIED_NAME")
    extra = Path(request.inputs["problem"]) if request.inputs.get("problem") else None
    if not is_b_task_pack(pack):
        snapshot_project_inputs(run_dir, pack, extra_problem=extra)
        facts = dict(pack.get("problem_facts") or {})
        path = run_dir / "problem" / "structured.json"
        write_json(path, {**facts, "solved": False, "problem_type": pack.get("problem_type")})
        return _ok(request, path, "problem-structure")
    if extra is None and pack.get("problem_source"):
        extra = Path(pack["problem_source"])
    snapshot_btask_inputs(run_dir, extra_problem=extra,
        user_insight=str(request.inputs.get("insight_text") or pack.get("user_insight") or ""),
        insight_source=str(request.inputs.get("insight_source") or pack.get("insight_file") or ""))
    write_json(run_dir / "inputs" / "project-pack.json", pack)
    dropped = []
    for name in request.inputs.get("drop_certified") or []:
        target = run_dir / "inputs" / "certified" / str(name)
        if target.is_file():
            target.unlink()
            dropped.append(str(name))
    path = run_dir / "problem" / "structured.json"
    write_json(path, {**PROBLEM_FACTS, "solved": False, "dropped_certified": dropped})
    return _ok(request, path, "problem-structure")


def handle_insight_freeze(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    index = __import__("json").loads((run_dir / "inputs" / "INPUT_INDEX.json").read_text(encoding="utf-8"))
    text = str(request.inputs.get("insight_text") or index.get("insight_text") or "")
    pack = _pack(run_dir)
    insight_id = str(request.inputs.get("insight_id") or pack.get("insight_id") or "INSIGHT-CORE")
    payload = freeze_raw_user_insight(
        run_dir,
        insight_id=insight_id,
        original_text=text,
        source_path=str(request.inputs.get("insight_source") or pack.get("insight_file") or ""),
        allow_empty=not is_b_task_pack(pack),
    )
    path = run_dir / "insight" / "RAW_USER_INSIGHT.json"
    return _ok(request, path, "raw-user-insight", provenance={"original_sha256": payload["original_sha256"]})


def handle_formalize(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    load_frozen_insight(run_dir)
    pack = _pack(run_dir)
    form = dict((pack.get("formalization") or {}) if not is_b_task_pack(pack) else {})
    if not is_b_task_pack(pack):
        from ..innovation_structure.derivation import geometry_physics
        registry = generic_eq_registry(pack)
        if geometry_physics(pack) and not registry.to_dict()["complete"]:
            raise ValueError("DERIVATION_BLOCKED_FROM_PAPER")
        equation_texts = ([row["latex"] for row in registry.to_dict()["equations"]]
                          if geometry_physics(pack) else [
                              str(item.get("latex") if isinstance(item, dict) else item)
                              for item in (form.get("equations") or pack.get("equations") or [])])
        payload = write_formalization(
            run_dir,
            mathematical_translation=str(form.get("mathematical_translation") or ""),
            structural_claim=str(form.get("structural_claim") or ""),
            delta_from_baseline=str(form.get("delta_from_baseline") or ""),
            symbols=list(form.get("symbols") or []),
            equations=equation_texts,
            algorithm_steps=list(form.get("algorithm_steps") or []),
            assumptions=list(form.get("assumptions") or []),
        )
    else:
        payload = write_formalization(
            run_dir,
            mathematical_translation=(
                "把用户的骨架覆盖写成七点集S（冻结实施取a=1123 m，使Ω被半径1000 m闭圆盘覆盖），"
                "把自适应加点写成对可行外包络P的测向更新，把20 m清除圆覆盖写成证书域"
                "C_20(P)=∩_{g∈P} B̄(g,20)，非空当且仅当最小包围半径ρ(P)≤20。"
            ),
            structural_claim="发现义务与清除证书分离；定位服务于可证明的清除，而不是点估计。",
            delta_from_baseline="用有几何保证的稀疏骨架和证书停测，替换固定密集扫点。",
            symbols=[
                {"symbol": "Omega", "meaning": "半径1800 m的源域"},
                {"symbol": "S", "meaning": "七点发现骨架"},
                {"symbol": "P", "meaning": "由历史测向构成的位置可行外包络"},
                {"symbol": "C_20(P)", "meaning": "20 m清除证书域"},
                {"symbol": "T", "meaning": "虚拟时间 L/5+5N_m+N_sw+5N_ok+3N_fail"},
            ],
            equations=[
                "S={(0,0)} ∪ {a(cos(kπ/3),sin(kπ/3)): k=0..5}, a=1123 m（冻结实施）",
                "P_c^{bearing} = Ω ∩ ∩_i W_i,  W_i 为 ±1° 测向楔",
                "C_20(P) ≠ ∅  ⇔  ρ(P) ≤ 20",
            ],
            algorithm_steps=[
                "维护骨架节点×未解决频道的发现义务",
                "用全部历史测向更新外包络P，不用单次点估计替换历史",
                "当C_20(P)非空且落点合法时申请clear；value_clear是无证书试探，必须分开计数",
                "在有限根动作上做depth=4/worlds=3/beam=2的determinized rollout",
            ],
            assumptions=[
                "Q3全向接收、误差同源同点固定",
                "在线决策不得读取隐藏真值",
                "冻结实施不是精确POMDP",
            ],
        )
        registry = default_b_task_registry()
    if payload.get("needs_human"):
        return {"status": "NEEDS_HUMAN", "error": "MODEL_DIRECTION_FORK", "evidence": [], "artifacts": []}
    registry.dump(run_dir)
    path = run_dir / "insight" / "formalization.json"
    return _ok(request, path, "formal-model")


def handle_literature(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    cache_kwargs = {}
    if request.inputs.get("efficiency_cache"):
        from ..agent.efficiency import ArtifactCache
        cache_kwargs["cache"] = ArtifactCache(Path(request.inputs["efficiency_cache"]))
    src = run_dir / "inputs" / "certified" / "REFERENCES_VERIFIED.md"
    dest = run_dir / "literature" / "REFERENCES_VERIFIED.md"
    nature = _nature_availability()
    write_json(run_dir / "literature" / "nature-availability.json", nature)
    if src.is_file():
        dest.write_bytes(src.read_bytes())
    else:
        write_text(dest, "NO_CERTIFIED_REFERENCES\n")
    pack = _pack(run_dir)
    live = None
    if not is_b_task_pack(pack):
        queries = tuple(pack.get("literature_queries") or ())
        if queries:
            live = search_and_verify(run_dir, queries=queries, **cache_kwargs)
        else:
            supplied_recs = [
                dict(rec)
                for rec in (pack.get("literature_records") or [])
                if isinstance(rec, dict) and (rec.get("verified") is True or rec.get("status") == "VERIFIED")
            ]
            live = {
                "schema_version": 1,
                "live_search": False,
                "verified_count": len(supplied_recs),
                "unverified_count": 0,
                "records": supplied_recs,
                "status": "VERIFIED" if supplied_recs else "PARTIAL",
                "searches": [],
                "empty_queries": [],
            }
            write_json(run_dir / "literature" / "live-search.json", live)
    else:
        live = search_and_verify(run_dir, **cache_kwargs)
    write_json(run_dir / "literature" / "literature-note.json", {
        "nature": nature,
        "live_search": bool(live.get("live_search")),
        "live_status": live.get("status"),
        "verified_count": live.get("verified_count"),
        "unverified_count": live.get("unverified_count"),
        "reused_verified_bibliography": src.is_file(),
        "empty_queries": live.get("empty_queries"),
        "pretty_text_without_citation": live.get("pretty_text_without_citation"),
    })
    path = run_dir / "literature" / "live-search.json"
    if not path.is_file():
        path = dest
    status = "SUCCESS" if live.get("verified_count") else "PARTIAL"
    ref = evidence_ref(path, run_dir, "literature-live")
    return {
        "status": status,
        "evidence": [ref],
        "artifacts": [ref["path"]],
        "outputs": [ref["path"]],
        "tool_calls": 1 + int(live.get("verified_count") or 0),
        "provenance": {"nature": nature, "live": {"status": live.get("status"), "verified": live.get("verified_count")}},
    }


def handle_experiment(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    pack = _pack(run_dir)
    numbers = load_certified_numbers(run_dir)
    if not is_b_task_pack(pack):
        write_json(run_dir / "experiments" / "certified-numbers.json", numbers)
        plan = {
            "schema_version": 1,
            "gaps": [] if pack.get("experiment_records") else ["EXPERIMENT_NOT_RUN"],
            "generated": [],
            "reused_certified": False,
            "classification": "REGISTERED_UNREVIEWED" if pack.get("experiment_records") else "NOT_RUN",
            "validation_plan": [t.get("validation_plan") for t in pack.get("idea_argument_trace", []) if t.get("validation_plan")],
            "covers_1000": None,
            "will_not_run": ["contest_simulator_replay"],
        }
        path = run_dir / "experiments" / "experiment-plan.json"
        write_json(path, plan)
        return _ok(request, path, "experiment-plan", provenance={"reused": bool(pack.get("experiment_records")), "scientific_status": plan["classification"]})
    write_json(run_dir / "experiments" / "certified-numbers.json", numbers)
    insight = load_frozen_insight(run_dir)
    if bool(request.inputs.get("insight_conflict")):
        return {"status": "NEEDS_HUMAN", "error": "RESULT_CONFLICTS_WITH_INSIGHT", "evidence": [], "artifacts": []}
    generated = run_missing_experiments(run_dir)
    path = run_dir / "experiments" / "experiment-plan.json"
    ref = evidence_ref(path, run_dir, "experiment-plan")
    return {
        "status": "SUCCESS",
        "evidence": [ref],
        "artifacts": [ref["path"]],
        "outputs": [ref["path"]],
        "tool_calls": 1,
        "provenance": {
            "reused": not generated.get("gaps"),
            "gaps": generated.get("gaps"),
            "covers_1000": generated.get("covers_1000"),
            "insight_sha256": insight["original_sha256"],
        },
    }


def handle_robustness(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    pack = _pack(run_dir)
    if not is_b_task_pack(pack):
        from .evidence_freshness import resolved_robustness
        payload = resolved_robustness(pack)
        path = run_dir / "experiments" / "robustness.json"
        write_json(path, payload)
        return _ok(request, path, "robustness", provenance={"all_effective": payload["all_effective"], "status": payload["status"]})
    payload = run_robustness(run_dir, load_certified_numbers(run_dir))
    path = run_dir / "experiments" / "robustness.json"
    return _ok(request, path, "robustness", provenance={"all_effective": payload.get("all_effective")})


def handle_figures(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    numbers = load_certified_numbers(run_dir)
    pack = _pack(run_dir)
    if not is_b_task_pack(pack):
        path = run_dir / "figures" / "figure-index.json"
        raw_figures = pack.get("figures") if isinstance(pack, dict) else None
        registered: list[dict[str, Any]] = []
        if isinstance(raw_figures, list) and raw_figures:
            fig_dir = run_dir / "figures"
            fig_dir.mkdir(parents=True, exist_ok=True)
            search_bases = [run_dir, run_dir.parent, run_dir.parent.parent]
            for idx, item in enumerate(raw_figures, start=1):
                if not isinstance(item, dict):
                    continue
                raw_path_str = str(item.get("path") or item.get("tex_graphic") or "").strip()
                if not raw_path_str:
                    continue
                src_candidate = Path(raw_path_str)
                resolved_src: Path | None = None
                if src_candidate.is_file():
                    resolved_src = src_candidate.resolve()
                else:
                    for base in search_bases:
                        cand = (base / src_candidate).resolve()
                        if cand.is_file():
                            resolved_src = cand
                            break
                if resolved_src is None:
                    continue
                dest_file = fig_dir / resolved_src.name
                if resolved_src != dest_file.resolve():
                    dest_file.write_bytes(resolved_src.read_bytes())
                for ext in (".pdf", ".png"):
                    sibling = resolved_src.with_suffix(ext)
                    if sibling.is_file():
                        sib_dest = fig_dir / sibling.name
                        if sibling.resolve() != sib_dest.resolve():
                            sib_dest.write_bytes(sibling.read_bytes())
                entry = dict(item)
                fig_id = str(entry.get("figure_id") or entry.get("id") or f"fig_{idx}")
                entry["id"] = fig_id
                entry["figure_id"] = fig_id
                entry["path"] = f"figures/{dest_file.name}"
                registered.append(entry)
        if registered:
            write_json(
                path,
                {
                    "figures": registered,
                    "status": "EXECUTED",
                    "reason": "Registered verified pack figures",
                },
            )
            refs = [evidence_ref(run_dir / item["path"], run_dir, item["id"]) for item in registered]
            return {
                "status": "SUCCESS",
                "evidence": refs,
                "artifacts": [item["path"] for item in refs],
                "outputs": [item["path"] for item in refs],
                "tool_calls": 1,
                "provenance": {"scientific_status": "EXECUTED", "n_figures": len(registered)},
            }
        write_json(path, {"figures": [], "status": "NOT_RUN", "reason": "No executed figure specification"})
        return _ok(request, path, "figure-index", provenance={"scientific_status": "NOT_RUN"})
    robustness = None
    rob_path = run_dir / "experiments" / "robustness.json"
    if rob_path.is_file():
        robustness = __import__("json").loads(rob_path.read_text(encoding="utf-8"))
    try:
        if request.inputs.get("only_figures") is not None:
            from .official_figures import render_official_figures
            index = render_official_figures(run_dir, numbers, robustness, only_figures=set(request.inputs["only_figures"]))
        else:
            index = render_figures(run_dir, numbers, robustness=robustness)
    except Exception as exc:
        from ..figures.consistency import FigureConsistencyError

        if isinstance(exc, FigureConsistencyError) or "CONFLICT" in str(exc) or "NOT_RUN" in str(exc):
            return {
                "status": "INVALID_EVIDENCE",
                "error": str(exc),
                "evidence": [],
                "artifacts": [],
                "outputs": [],
            }
        raise
    path = run_dir / "figures" / "figure-index.json"
    blocked = False
    if path.is_file():
        payload = __import__("json").loads(path.read_text(encoding="utf-8"))
        blocked = payload.get("status") == "NOT_RUN_BLOCKED"
    refs = [evidence_ref(run_dir / item["path"], run_dir, item["id"]) for item in index] or [
        evidence_ref(path, run_dir, "figure-index")
    ]
    return {
        "status": "SUCCESS" if index or blocked else "PARTIAL",
        "evidence": refs,
        "artifacts": [item["path"] for item in refs],
        "outputs": [item["path"] for item in refs],
        "tool_calls": 1,
    }


def handle_claims(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    ledger = write_claim_ledger(run_dir, load_certified_numbers(run_dir), load_frozen_insight(run_dir), pack=_pack(run_dir))
    path = run_dir / "claims" / "claim-ledger.json"
    return _ok(request, path, "claim-ledger", provenance={"n_claims": len(ledger["claims"])})


from .material import _aux


def _paper_input_gate(request: Any) -> dict[str, Any] | None:
    """Expose the one-click scientific/author gate at direct paper entries."""
    from ..innovation_structure.derivation import strategy_boundary
    run_dir = _run_dir(request)
    gate = strategy_boundary(_pack(run_dir))
    if gate["status"] in {"READY", "NOT_APPLICABLE"}:
        return None
    reason = gate.get("reason", "AUTHOR_STRATEGY_REQUIRED")
    diagnostic = {
        "passed": False, "status": gate["status"], "stop_reason": reason,
        "strategy_pause": gate,
        "findings": [{"category": "R1", "code": reason, "severity": "high",
                      "detail": __import__("json").dumps(gate, ensure_ascii=False)}],
    }
    filename = "review.json" if request.capability == "review.findings" else "paper-input-gate.json"
    path = write_json(run_dir / "reviews" / filename, diagnostic)
    return _ok(request, path, "paper-input-gate",
               status="NEEDS_HUMAN" if gate["status"] == "NEEDS_HUMAN" else "PARTIAL",
               error=reason, stop_reason=reason, strategy_pause=gate)


def handle_content(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    blocked = _paper_input_gate(request)
    if blocked is not None:
        return blocked
    aux = _aux(run_dir)
    write_paper_plan(run_dir)
    sections = build_longform(
        insight=aux["insight"],
        formal=aux["formal"],
        numbers=aux["numbers"],
        equations=aux["equations"],
        literature=aux["literature"],
        robustness=aux["robustness"],
        generated=aux["generated"],
        figures=aux["figures"],
        pack=aux.get("pack") or {},
        run_dir=run_dir,
        only_sections=set(request.inputs["only_sections"]) if request.inputs.get("only_sections") is not None else None,
    )
    if request.inputs.get("only_sections") is not None:
        previous = __import__("json").loads((run_dir / "paper" / "sections.json").read_text(encoding="utf-8"))
        sections = {**previous, **sections}
    if "_section_contract" in sections:
        write_json(run_dir / "paper/section-plan.json", __import__("json").loads(sections["_section_contract"]))
    aux["equations"].dump(run_dir)
    markdown = assemble_longform(sections, figures=aux["figures"], pack=aux.get("pack") or {})
    written = write_markdown(run_dir, markdown)
    write_json(run_dir / "paper" / "sections.json", sections)
    write_section_index(
        run_dir,
        sections,
        equations=aux["equations"].to_dict(),
        figures=aux["figures"],
        review_status="drafted",
        literature=aux["literature"],
    )
    path = run_dir / "paper" / "candidate.md"
    existing = run_dir / "inputs" / "INPUT_INDEX.json"
    if existing.is_file():
        index = __import__("json").loads(existing.read_text(encoding="utf-8"))
        for row in index.get("existing_paper") or []:
            if row.get("sha256") and row["sha256"] == written["sha256"]:
                return {"status": "INVALID_EVIDENCE", "error": "COPIED_EXISTING_PAPER", "evidence": [], "artifacts": []}
    return _ok(request, path, "paper-candidate")


def handle_review(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    blocked = _paper_input_gate(request)
    if blocked is not None:
        return blocked
    aux = _aux(run_dir)
    sections = __import__("json").loads((run_dir / "paper" / "sections.json").read_text(encoding="utf-8"))
    markdown = (run_dir / "paper" / "candidate.md").read_text(encoding="utf-8")
    report = review_paper(
        run_dir,
        markdown=markdown,
        sections=sections,
        numbers=aux["numbers"],
        insight=aux["insight"],
        equations=aux["equations"].to_dict(),
        literature=aux["literature"],
        robustness=aux["robustness"],
        formal=aux["formal"],
    )
    path = run_dir / "reviews" / "review.json"
    status = "SUCCESS" if report.get("passed") else "PARTIAL"
    ref = evidence_ref(path, run_dir, "review")
    return {"status": status, "evidence": [ref], "artifacts": [ref["path"]], "outputs": [ref["path"]], "tool_calls": 1}


def handle_revise(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    sections = __import__("json").loads((run_dir / "paper" / "sections.json").read_text(encoding="utf-8"))
    review = __import__("json").loads((run_dir / "reviews" / "review.json").read_text(encoding="utf-8"))
    from .evidence_freshness import review_is_current
    if not review_is_current(run_dir, review):
        return {"status": "INVALID_EVIDENCE", "error": "REVISION_REVIEW_STALE", "evidence": [], "artifacts": []}
    aux = _aux(run_dir)
    result = revise_bounded(
        run_dir,
        sections=sections,
        review=review,
        numbers=aux["numbers"],
        insight=aux["insight"],
        formal=aux["formal"],
        figures=aux["figures"],
        equations=aux["equations"],
        literature=aux["literature"],
        robustness=aux["robustness"],
        generated=aux["generated"],
    )
    if result["report"].get("stop_reason") == "REVISION_BUDGET":
        return {"status": "PARTIAL", "error": "REVISION_BUDGET", "evidence": [], "artifacts": []}
    write_json(run_dir / "paper" / "sections.json", result["sections"])
    write_section_index(
        run_dir,
        result["sections"],
        equations=aux["equations"].to_dict(),
        figures=aux["figures"],
        review_status="revised",
        literature=aux["literature"],
    )
    path = run_dir / "paper" / "candidate.md"
    handle_review(request)
    verified = __import__("json").loads((run_dir / "reviews" / "review.json").read_text(encoding="utf-8"))
    remaining = {(item["code"], item.get("detail")) for item in verified.get("findings", [])}
    for entry in result["report"].get("log", []):
        entry["verification"] = "unresolved" if (entry["finding"], entry.get("reason")) in remaining else "resolved"
    write_json(run_dir / "revisions" / f"r{result['report']['round']:04d}.json", result["report"])
    unresolved = [f for f in verified.get("findings", []) if f.get("severity") != "info"]
    needs = [f["code"] for f in unresolved if finding_disposition(f) == "AUTHOR_DECISION"]
    repairs = available_revision_repairs(run_dir, result["sections"], verified, aux["numbers"], aux.get("pack") or {})
    report = result["report"]
    report["needs_human"] = ["NEEDS_HUMAN:" + code for code in needs]
    report["remaining"] = [{**f, "disposition": finding_disposition(f)} for f in unresolved]
    report["evidence_required"] = [f["code"] for f in unresolved
        if finding_disposition(f) == "EVIDENCE_REQUIRED" or (f["code"] == "ARGUMENT_TRACE_INCOMPLETE"
            and any(field and field != "author_confirmation" for field in str(f.get("detail", "")).partition(":")[2].split(",")))]
    report["available_repairs"] = repairs
    report["resolved"] = not unresolved and verified.get("passed") is True
    if report["resolved"]:
        status, reason = "SUCCESS", ""
    elif needs:
        status, reason = "NEEDS_HUMAN", "REVISION_AUTHOR_DECISION:" + ",".join(needs)
    elif report["round"] >= MAX_REVISION_ROUNDS:
        status, reason = "PARTIAL", "REVISION_BUDGET"
    elif not report["changed"]:
        status, reason = "PARTIAL", "REVISION_NO_PROGRESS"
    elif repairs:
        status, reason = "PARTIAL", "REVISION_CONTINUE"
    elif any(finding_disposition(f) == "EVIDENCE_REQUIRED" for f in unresolved):
        status, reason = "INVALID_EVIDENCE", "REVISION_EVIDENCE_REQUIRED"
    else:
        status, reason = "PARTIAL", "REVISION_NO_IMPLEMENTED_REPAIR"
    # A technical evidence error remains distinguishable even without progress.
    if not needs and not repairs and any(finding_disposition(f) == "EVIDENCE_REQUIRED" for f in unresolved):
        status, reason = "INVALID_EVIDENCE", "REVISION_EVIDENCE_REQUIRED"
    report["stop_reason"] = reason
    report["can_retry"] = reason == "REVISION_CONTINUE"
    write_json(run_dir / "revisions" / f"r{report['round']:04d}.json", report)
    return _ok(request, path, "revised-draft", status=status, error=reason or None,
               provenance={"provider": PROVIDER_ID, "revision": report})


def _paper_number_check(run_dir: Path, sections: dict[str, str]) -> dict[str, Any]:
    from ..paper_strategy.number_lint import lint_text_numbers
    from ..paper_strategy.abstract_factsheet import lint_abstract_numbers
    from .longform import SECTION_ORDER
    ledger_path = run_dir / "claims/claim-ledger.json"
    ledger = __import__("json").loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {}
    body = (run_dir / "paper/candidate.md").read_text(encoding="utf-8")
    reports = {"body": lint_text_numbers(body, ledger),
               "sections": lint_text_numbers("\n".join(sections.get(name, "") for name in SECTION_ORDER if name != "abstract"), ledger),
               "abstract": lint_abstract_numbers(sections.get("abstract", ""), ledger)}
    return {"untraced_count": sum(report["untraced_count"] for report in reports.values()), "documents": reports}


def handle_typesetter(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    sections = __import__("json").loads((run_dir / "paper" / "sections.json").read_text(encoding="utf-8"))
    markdown_path = run_dir / "paper" / "candidate.md"
    number_check = _paper_number_check(run_dir, sections)
    if number_check["untraced_count"]:
        return {"status": "INVALID_EVIDENCE", "error": "UNTRACED_NUMBER", "number_lint": number_check, "evidence": [], "artifacts": []}
    aux = _aux(run_dir)
    pack = aux.get("pack") or {}
    from .longform_generic import is_english_mode
    english = is_english_mode(pack, language=sections.get("_language"))
    candidate_only = bool(request.inputs.get("candidate_only"))
    title = str(pack.get("title") or ("Mathematical Modeling Paper" if english else "论文"))
    if candidate_only:
        title = (
            "Candidate Draft (Unreviewed, Not for Submission) - "
            if english
            else "候选草稿（审阅未通过，不可提交）— "
        ) + title
    eq_path = run_dir / "paper" / "equation-registry.json"
    if eq_path.is_file():
        equations = __import__("json").loads(eq_path.read_text(encoding="utf-8"))
    else:
        equations = aux["equations"].to_dict()
    try:
        tex = write_cumcm_tex(
            run_dir,
            sections,
            equations,
            figures=aux["figures"],
            literature=aux["literature"],
            title=title,
            competition_pack=pack,
        )
        docx = write_docx(
            run_dir,
            sections,
            markdown_path,
            figures=aux["figures"],
            title=title,
            competition_pack=pack,
        )
        formal = compile_formal_pdf(run_dir, tex)
    except Exception as exc:
        tex = run_dir / "paper" / "main.tex"
        docx = write_docx(
            run_dir,
            sections,
            markdown_path,
            figures=aux["figures"],
            title=title,
            competition_pack=pack,
        )
        formal = {"status": "ERROR", "reason": type(exc).__name__ + ":" + str(exc), "path": None}
    pdf = dict(formal)
    if pdf.get("status") != "SUCCESS":
        fallback = write_pdf_matplotlib(run_dir, sections, title=title)
        pdf = {**fallback, "status": "PREVIEW" if fallback.get("status") == "SUCCESS" else fallback.get("status"), "formal": formal, "fallback": "matplotlib", "output_kind": "preview_pdf"}
    write_json(run_dir / "paper" / "render-report.json", {"docx": docx, "pdf": pdf, "formal_typesetting": formal, "candidate_only": candidate_only})
    evidence = []
    if docx.get("path"):
        evidence.append(evidence_ref(Path(docx["path"]), run_dir, "docx"))
    if pdf.get("path"):
        evidence.append(evidence_ref(Path(pdf["path"]), run_dir, "pdf"))
    if not evidence:
        evidence.append(evidence_ref(tex, run_dir, "tex-only"))
        return {"status": "PARTIAL", "error": "RENDER_PARTIAL", "evidence": evidence, "artifacts": [e["path"] for e in evidence], "outputs": []}
    status = "SUCCESS" if docx.get("status") == "SUCCESS" and pdf.get("status") == "SUCCESS" else "PARTIAL"
    return {"status": status, "evidence": evidence, "artifacts": [item["path"] for item in evidence], "outputs": [item["path"] for item in evidence], "tool_calls": 1}


def handle_delivery(request: Any) -> dict[str, Any]:
    run_dir = _run_dir(request)
    sections = __import__("json").loads((run_dir / "paper" / "sections.json").read_text(encoding="utf-8"))
    render = __import__("json").loads((run_dir / "paper" / "render-report.json").read_text(encoding="utf-8"))
    from .evidence_freshness import review_is_current
    report_path = run_dir / "reviews/review.json"
    review = __import__("json").loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    if not review_is_current(run_dir, review) or not review.get("passed"):
        return {"status": "INVALID_EVIDENCE", "error": "CURRENT_PASSED_REVIEW_REQUIRED", "evidence": [], "artifacts": []}
    number_check = _paper_number_check(run_dir, sections)
    if number_check["untraced_count"]:
        return {"status": "INVALID_EVIDENCE", "error": "UNTRACED_NUMBER", "number_lint": number_check, "evidence": [], "artifacts": []}
    staged = stage_final_package(
        run_dir,
        sections=sections,
        markdown_path=run_dir / "paper" / "candidate.md",
        docx=render.get("docx") or {},
        pdf=render.get("pdf") or {},
    )
    compare = {}
    compare_path = run_dir / "reviews" / "existing-paper-compare.json"
    if compare_path.is_file():
        compare = __import__("json").loads(compare_path.read_text(encoding="utf-8"))
    typeset = (render.get("formal_typesetting") or {}).get("warnings") or {}
    abs_cons = {}
    abs_path = run_dir / "paper" / "abstract-consistency.json"
    if abs_path.is_file():
        abs_cons = __import__("json").loads(abs_path.read_text(encoding="utf-8"))
    fig_cons = {}
    fig_cons_path = run_dir / "FIGURE_CONSISTENCY.json"
    if fig_cons_path.is_file():
        fig_cons = __import__("json").loads(fig_cons_path.read_text(encoding="utf-8"))
    audit = {
        "copied_existing_paper": False,
        "insight_sha256": sha256_file(run_dir / "insight" / "original.txt") if (run_dir / "insight" / "original.txt").is_file() else None,
        "docx": render.get("docx"),
        "pdf": render.get("pdf"),
        "FORMAL_ABSTRACT_SOURCE": abs_cons.get("FORMAL_ABSTRACT_SOURCE"),
        "FIGURE_PIPELINE": fig_cons.get("pipeline"),
        "TYPESETTING_FATAL_WARNINGS": (render.get("formal_typesetting") or {}).get("TYPESETTING_FATAL_WARNINGS"),
        "BODY_PAGE_COUNT": typeset.get("body_page_count"),
        "TOTAL_PAGE_COUNT": typeset.get("total_page_count"),
        "EXISTING_PAPER_COPY_RISK": compare.get("EXISTING_PAPER_COPY_RISK", "NONE"),
        "existing_paper_sha256": compare.get("existing_docx_sha256"),
    }
    write_json(run_dir / "final" / "FINAL_AUDIT.json", audit)
    write_text(
        run_dir / "final" / "FINAL_AUDIT.md",
        "# FINAL_AUDIT\n\n"
        f"- copied_existing_paper: {audit['copied_existing_paper']}\n"
        f"- FORMAL_ABSTRACT_SOURCE: {audit.get('FORMAL_ABSTRACT_SOURCE')}\n"
        f"- EXISTING_PAPER_COPY_RISK: {audit['EXISTING_PAPER_COPY_RISK']}\n"
        f"- existing_paper_sha256: {audit['existing_paper_sha256']}\n"
        f"- insight_sha256: {audit['insight_sha256']}\n"
        f"- BODY_PAGE_COUNT: {audit['BODY_PAGE_COUNT']}\n"
        f"- TOTAL_PAGE_COUNT: {audit['TOTAL_PAGE_COUNT']}\n"
        f"- TYPESETTING_FATAL_WARNINGS: {audit['TYPESETTING_FATAL_WARNINGS']}\n"
        f"- docx: {audit['docx']}\n"
        f"- pdf: {audit['pdf']}\n",
    )
    path = run_dir / "final" / "MANIFEST.json"
    return _ok(request, path, "delivery-manifest", provenance={"final_dir": staged["final_dir"]})


HANDLERS = {
    "problem.structure": handle_problem_structure,
    "insight.freeze": handle_insight_freeze,
    "model.formalize": handle_formalize,
    "literature.search": handle_literature,
    "literature.context": handle_literature,
    "experiment.evidence": handle_experiment,
    "analysis.robustness": handle_robustness,
    "figure.artifact": handle_figures,
    "paper.claims": handle_claims,
    "paper.content": handle_content,
    "review.findings": handle_review,
    "paper.revise": handle_revise,
    "typesetter.render": handle_typesetter,
    "delivery.staging": handle_delivery,
}


def paper_invocation_layer(*, efficiency_mode: str | None = None) -> ProviderInvocationLayer:
    registry = paper_registry()
    layer = ProviderInvocationLayer(registry)
    invoker = InternalCapabilityInvoker(PROVIDER_ID)
    for name, fn in HANDLERS.items():
        if efficiency_mode:
            from .incremental_cache import memoized_handler
            fn = memoized_handler(name, fn, mode=efficiency_mode)
        invoker.register(name, fn)
    layer.register_invoker(invoker)
    return layer
