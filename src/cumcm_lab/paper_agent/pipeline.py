"""One-click paper build: Goal → Agent Runtime → paper-run artefacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from ..agent.cost import CostLedger
from ..agent.memory import RunMemory
from ..agent.planner import TEMPLATES, Planner
from ..agent.runtime import AgentRuntime
from ..agent.types import Budget, Goal
from .capabilities import (
    ONE_CLICK_SPECS,
    TEMPLATE_NAME,
    paper_invocation_layer,
    paper_registry,
)
from .compare import compare_with_existing
from .io import write_json
from .layout import create_run, record_intervention, update_state


class OneClickPlanner(Planner):
    """Keep replans on the one-click template; do not fall back to Phase 3 defaults."""

    def replan(self, goal, plan, *, knowledge, reason, template=TEMPLATE_NAME):
        return super().replan(goal, plan, knowledge=knowledge, reason=reason, template=template)


class OneClickRuntime(AgentRuntime):
    """Use the existing loop with paper-specific completion and retry policy."""

    def _verify(self, step, result):
        if step.capability != "paper.revise":
            return super()._verify(step, result)
        if result.status != "SUCCESS":
            return False, result.error or "revision not complete"
        import json
        from .evidence_freshness import review_is_current
        try:
            run = Path(self.step_inputs[step.step_id]["run_dir"])
            review = json.loads((run / "reviews/review.json").read_text(encoding="utf-8"))
            passed = (review.get("passed") is True and review_is_current(run, review)
                      and not any(f.get("severity") != "info" for f in review.get("findings", [])))
        except (OSError, KeyError, ValueError, TypeError):
            passed = False
        return passed, "current revision review passed" if passed else "CURRENT_REVISION_REVIEW_REQUIRED"

    def _decide(self, step, result, verified, plan):
        if step.capability != "paper.revise" or verified:
            return super()._decide(step, result, verified, plan)
        if result.status == "NEEDS_HUMAN":
            return "NEEDS_HUMAN"
        revision = result.provenance.get("revision", {})
        if (result.status == "PARTIAL" and revision.get("can_retry") is True
                and revision.get("changed") is True and revision.get("available_repairs")
                and step.attempts < step.retry_policy.max_attempts):
            return "RETRY"
        return "STOP"

    def _act(self, step, result, verified, decision, plan):
        if step.capability == "paper.revise" and decision == "STOP":
            reason = result.error or "CURRENT_REVISION_REVIEW_REQUIRED"
            self._set_step_status(step, "BLOCKED", reason)
            self.machine.transition("BLOCKED", reason)
            return reason
        return super()._act(step, result, verified, decision, plan)


def classify_paper_level(run_dir: Path, result_state: str, tokens: Mapping[str, str]) -> str:
    markdown = run_dir / "paper" / "candidate.md"
    review_path = run_dir / "reviews" / "review.json"
    render_path = run_dir / "paper" / "render-report.json"
    final_pdf = run_dir / "final" / "paper" / "final.pdf"
    final_docx = run_dir / "final" / "paper" / "final.docx"
    if not markdown.is_file():
        return "INCOMPLETE"
    review = {}
    if review_path.is_file():
        review = __import__("json").loads(review_path.read_text(encoding="utf-8"))
    render = {}
    if render_path.is_file():
        render = __import__("json").loads(render_path.read_text(encoding="utf-8"))
    if render.get("candidate_only") or (result_state != "COMPLETED" and any(
            f.get("severity") != "info" for f in review.get("findings", []))):
        return "DRAFT_READY"
    fidelity_path = run_dir / "paper" / "paper-fidelity.json"
    if fidelity_path.is_file():
        fidelity = __import__("json").loads(fidelity_path.read_text(encoding="utf-8"))
        if not fidelity.get("ARGUMENT_READY"):
            return "DRAFT_READY"
    from .evidence_freshness import review_is_current
    if not review_is_current(run_dir, review) or not review.get("passed"):
        return "DRAFT_READY"
    math_ok = bool(review.get("math_ok", False) and review.get("numeric_ok", False) and review.get("evidence_ok", False))
    typeset = render.get("formal_typesetting") or {}
    has_fatal_warnings = bool(
        typeset.get("TYPESETTING_FATAL_WARNINGS")
        or typeset.get("fatal_warnings")
        or (typeset.get("warnings") or {}).get("fatal_warnings")
    )
    formal = typeset.get("status") in {"SUCCESS", "COMPILED"} and not has_fatal_warnings
    # This run produces a candidate package, not the Strategy delivery protocol.
    # validate_delivery_candidate(require_ready=True) certifies frozen staging
    # and explicitly requires submission_ready=False. Neither that receipt nor
    # an AgentRuntime approval token confers formal submission authority.
    # Until this entry consumes a formal submission proof, it cannot return READY.
    if final_docx.is_file() and final_pdf.is_file() and math_ok:
        return "SUBMISSION_CANDIDATE" if formal else "REVIEW_READY"
    if math_ok:
        return "REVIEW_READY"
    return "DRAFT_READY"


def _candidate_output_path(run_dir: Path, result: dict, kind: str) -> str | None:
    # Use the actual renderer output: formal LaTeX and fallback use different names.
    for item in result.get("evidence", []):
        if item.get("id") == kind:
            path = Path(item["path"])
            if not path.is_absolute():
                path = run_dir / path
            if path.is_file():
                return str(path)
    return None


def existing_results(run_dir: Path) -> dict[str, list[str]]:
    """Present existing user artefacts in reading order; keep logs in place."""
    root = Path(run_dir).resolve()
    outputs = {"结果表": [], "关键图": [], "可修改稿": [], "导出文件": []}
    for label, folder, suffixes in (
        ("结果表", "tables", {".csv", ".tsv", ".xlsx", ".md", ".json"}),
        ("结果表", "experiments", {".csv", ".tsv", ".xlsx"}),
        ("结果表", "inputs/certified", {".csv", ".tsv", ".xlsx"}),
        ("关键图", "figures", {".png", ".svg", ".pdf", ".jpg", ".jpeg"}),
        ("可修改稿", "paper", {".md", ".tex", ".docx"}),
        ("导出文件", "paper", {".docx", ".pdf"}),
        ("导出文件", "final", {".docx", ".pdf", ".zip"}),
    ):
        for path in sorted((root / folder).rglob("*")):
            if not path.is_file() or not path.resolve().is_relative_to(root) or path.suffix.lower() not in suffixes:
                continue
            if folder == "paper" and path.suffix == ".md" and path.stem not in {"candidate", "paper", "final", "abstract-final"}:
                continue
            outputs[label].append(str(path))
    return outputs


def _resume_memory(run_dir: Path) -> tuple[RunMemory, dict]:
    """Resume at complete capability boundaries using the existing checkpoint."""
    import json
    from .io import sha256_file
    from .incremental_cache import validate_outputs

    memory = RunMemory.resume(run_dir / "checkpoints/checkpoint.json")
    state = json.loads((run_dir / "state/run.json").read_text(encoding="utf-8"))
    if memory.run_id != run_dir.name:
        raise ValueError("RESUME_RUN_ID_MISMATCH")
    pack = json.loads((run_dir / "inputs/project-pack.json").read_text(encoding="utf-8"))
    index_path = run_dir / "inputs/INPUT_INDEX.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    # Reconstruct requests from the existing input snapshots, not another state file.
    saved = {"run_dir": str(run_dir), "pack": pack, "problem": state.get("problem") or "",
             "insight_text": index.get("insight_text", ""), "insight_source": "",
             "insight_id": str(pack.get("insight_id") or "INSIGHT-CORE"),
             "metric": 1.0, "threshold": 1.0, "drop_certified": []}
    state["build_inputs"] = saved
    if index_path.is_file():
        for row in index.get("catalog", []):
            source = Path(str(row.get("source") or ""))
            if source.is_absolute() and row.get("sha256"):
                if not source.is_file() or sha256_file(source) != (row.get("source_sha256") or row["sha256"]):
                    raise ValueError("SOURCE_CHANGED_REAUDIT_DATA:" + str(source))
    plan = memory.current_plan()
    if plan is None:
        raise ValueError("RESUME_PLAN_UNAVAILABLE")
    completed = memory.plan_passed_step_ids()
    verified = {observation.step_id for observation in memory.observations if observation.verified}
    if not completed <= verified:
        raise ValueError("RESUME_UNVERIFIED_COMPLETED_STEP")
    # A later completed step may replace a working draft from an earlier step.
    # Validate the latest recorded output for each path, not historical versions.
    outputs = {}
    for observation in memory.observations:
        if observation.verified and observation.step_id in completed:
            for ref in plan.steps[observation.step_id].evidence:
                if ref.get("path") and ref.get("sha256"):
                    outputs[ref["path"]] = ref["sha256"]
    if "insight.freeze" in completed:
        from .insight import load_frozen_insight
        frozen = load_frozen_insight(run_dir)
        if frozen["raw_user_insight"] != saved["insight_text"]:
            raise ValueError("RESUME_INSIGHT_CHANGED")
        # This record appends downstream references as later steps complete.
        outputs.pop("insight/RAW_USER_INSIGHT.json", None)
    validate_outputs(run_dir, outputs)
    for step in plan.steps.values():
        if step.status == "RUNNING":
            memory.set_step_status(step.step_id, "PENDING", rationale="Restart incomplete capability from last completed step; no solver-internal checkpoint")
    return memory, state


def build_paper(
    *,
    project: Path,
    problem: Path | None = None,
    insight: Path | None = None,
    insight_text: str | None = None,
    approvals: Mapping[str, str] | None = None,
    run_id: str | None = None,
    existing_paper: Path | None = None,
    drop_certified: list[str] | None = None,
    pack: Path | dict | None = None,
    efficiency_mode: str | None = None,
    efficiency_cache: Path | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    """Run the one-click paper DAG into ``project/paper-run/<run_id>/``."""

    project = Path(project).resolve()
    resumed_memory = None
    saved_state = {}
    if resume:
        if not run_id or run_id in {".", ".."} or Path(run_id).name != run_id:
            raise ValueError("RESUME_REQUIRES_RUN_ID")
        if insight is not None and insight_text is not None:
            raise ValueError("RESUME_AMBIGUOUS_INSIGHT_INPUT")
        if insight is not None and not Path(insight).is_file():
            raise ValueError("RESUME_INSIGHT_FILE_MISSING")
        if insight_text is not None and not insight_text.strip():
            raise ValueError("RESUME_INSIGHT_TEXT_EMPTY")
        if existing_paper is not None:
            raise ValueError("RESUME_EXISTING_PAPER_REQUIRES_NEW_RUN")
        run_dir = project / "paper-run" / run_id
        resumed_memory, saved_state = _resume_memory(run_dir)
    else:
        project.mkdir(parents=True, exist_ok=True)
    pack_obj: dict = {}
    if isinstance(pack, dict):
        from .project_pack import normalize_pack
        pack_obj = normalize_pack(pack, base=project)
    elif pack is not None:
        from .project_pack import load_project_pack

        pack_obj = load_project_pack(Path(pack))
    if pack_obj.get("system") == "thesis":
        raise ValueError("THESIS_PACK_REQUIRES_THESIS_ENTRY")
    supplied_text = ""
    insight_source = ""
    if insight_text:
        supplied_text = insight_text
    elif insight is not None and Path(insight).is_file():
        supplied_text = Path(insight).read_text(encoding="utf-8")
        insight_source = str(Path(insight).resolve())
    elif pack_obj.get("user_insight"):
        supplied_text = str(pack_obj["user_insight"])
        insight_source = str(pack_obj.get("insight_file") or "")
    if resume:
        saved = saved_state["build_inputs"]
        if ((pack is not None and pack_obj != saved["pack"])
                or (supplied_text and supplied_text != saved["insight_text"])
                or (problem is not None and str(problem) != saved["problem"])
                or (drop_certified is not None and drop_certified != saved["drop_certified"])):
            raise ValueError("RESUME_INPUTS_CHANGED_REAUDIT_REQUIRED")
        pack_obj = saved["pack"]
        if efficiency_mode is None and (run_dir / "efficiency/events.jsonl").is_file():
            efficiency_mode = "FAST_MODE"
    else:
        run_dir = create_run(project, run_id=run_id, goal="one-click paper from user insight")
    from ..innovation_structure.derivation import geometry_physics, strategy_boundary
    if geometry_physics(pack_obj):
        gate = strategy_boundary(pack_obj)
        if gate["status"] != "READY":
            state = "NEEDS_HUMAN" if gate["status"] == "NEEDS_HUMAN" else "BLOCKED"
            reason = gate.get("reason", "AUTHOR_STRATEGY_REQUIRED")
            update_state(run_dir, status=state, stop_reason=reason, strategy_pause=gate.get("pause"))
            return {"artifacts": existing_results(run_dir), "run_dir": str(run_dir),
                    "state": state, "stop_reason": reason, "strategy_pause": gate.get("pause"),
                    "completed_steps": [], "final_paper_level": "INCOMPLETE"}
    update_state(run_dir, status="RUNNING", problem=str(problem) if problem else saved_state.get("problem"))

    tokens = {item["gate"]: item["token"] for item in saved_state.get("interventions", []) if item.get("token")}
    tokens.update(approvals or {})
    for step_id, token in (approvals or {}).items():
        record_intervention(run_dir, gate=step_id, reason="cli approval token", token=token)

    registry = paper_registry()
    invocations = paper_invocation_layer(efficiency_mode=efficiency_mode)
    planner = OneClickPlanner(registry, templates={**TEMPLATES, TEMPLATE_NAME: ONE_CLICK_SPECS})
    goal = Goal(
        goal_id=run_dir.name,
        statement="produce a traceable paper from frozen user insight and certified results",
        question_id=str(pack_obj.get("problem_code") or "paper"),
        required_capabilities=("insight.freeze", "paper.content", "delivery.staging"),
        success_criteria=("raw insight preserved", "docx", "pdf", "supporting package"),
    )
    memory = resumed_memory or RunMemory(goal, run_id=run_dir.name)
    if resumed_memory is not None:
        goal = memory.goal
    ledger = CostLedger()
    common_inputs = {
        "run_dir": str(run_dir),
        "problem": str(problem) if problem else "",
        "insight_text": supplied_text,
        "insight_source": insight_source,
        "insight_id": str(pack_obj.get("insight_id") or "INSIGHT-CORE"),
        "pack": pack_obj,
        "metric": 1.0,
        "threshold": 1.0,
        "drop_certified": list(drop_certified or []),
    }
    if resume:
        common_inputs = dict(saved_state["build_inputs"])
    step_inputs = {spec.capability: dict(common_inputs) for spec in ONE_CLICK_SPECS}
    if efficiency_mode:
        # Large user inputs are carried once, then consumed as local artifacts.
        step_inputs = {spec.capability: {"run_dir": str(run_dir)} for spec in ONE_CLICK_SPECS}
        for key in ("problem", "pack", "drop_certified", "insight_text", "insight_source"):
            step_inputs["problem.structure"][key] = common_inputs[key]
        for key in ("insight_text", "insight_source", "insight_id"):
            step_inputs["insight.freeze"][key] = common_inputs[key]
        step_inputs["literature.search"]["efficiency_cache"] = str(efficiency_cache or run_dir / "efficiency" / "nature-cache")
    runtime = OneClickRuntime(
        goal=goal,
        registry=registry,
        invocations=invocations,
        planner=planner,
        memory=memory,
        ledger=ledger,
        budget=Budget(max_steps=40, max_invocations=40, max_tool_calls=120, max_total_retries=8),
        human_approvals=dict(tokens),
        step_inputs=step_inputs,
        checkpoint_path=run_dir / "checkpoints" / "checkpoint.json",
        max_replans=2,
        run_id=run_dir.name,
    )
    result = runtime.run(template=TEMPLATE_NAME)
    write_json(run_dir / "plan" / "plan.json", result.plan.to_dict())
    write_json(run_dir / "state" / "run-result.json", result.to_dict())
    write_json(run_dir / "cost" / "cost.json", result.cost_report)

    # Export an explicitly labelled candidate after a revision stop without
    # changing the failed step, granting delivery, or staging a final package.
    candidate_export = None
    if (run_dir / "paper/candidate.md").is_file() and "typesetter.render" not in result.completed_steps:
        from ..agent.invocation import CapabilityRequest
        from .capabilities import handle_typesetter
        try:
            candidate_export = handle_typesetter(CapabilityRequest(
                capability="typesetter.render", step_id="candidate.preview",
                inputs={"run_dir": str(run_dir), "candidate_only": True}))
        except Exception as exc:
            candidate_export = {"status": "ERROR", "error": type(exc).__name__ + ":" + str(exc)}
        write_json(run_dir / "paper/candidate-export.json", {
            "candidate_only": True, "run_state": result.state,
            "stop_reason": result.stop_reason, "render": candidate_export})

    markdown = ""
    candidate = run_dir / "paper" / "candidate.md"
    if candidate.is_file():
        markdown = candidate.read_text(encoding="utf-8")
        compare_with_existing(run_dir, markdown)

    n_steps = len(result.plan.steps)
    interventions = __import__("json").loads((run_dir / "state" / "run.json").read_text(encoding="utf-8"))
    count = int(interventions.get("user_intervention_count") or 0)
    if result.state == "NEEDS_HUMAN" and not tokens.get("delivery.staging"):
        count = max(count, 1)
    ratio = None if n_steps == 0 else max(0.0, min(1.0, (n_steps - count) / n_steps))
    level = classify_paper_level(run_dir, result.state, tokens)
    update_state(
        run_dir,
        status=result.state,
        stop_reason=result.stop_reason,
        user_intervention_count=count,
        automation_ratio=ratio,
        completed_steps=result.completed_steps,
        existing_paper=str(existing_paper) if existing_paper else None,
        final_paper_level=level,
    )
    outputs = existing_results(run_dir)
    return {
        "artifacts": outputs,
        "completion_note": "以下是实际存在的成果；程序拼接和导出成功不代表论文写完或科学核验通过，缺项保留为空。",
        **({"resume_note": "已完成步骤不重跑；未完成求解从最近完整步骤重新执行，不支持任意计算位置续算。"} if resume else {}),
        "run_dir": str(run_dir),
        "state": result.state,
        "stop_reason": result.stop_reason,
        "completed_steps": result.completed_steps,
        "blocked_steps": result.blocked_steps,
        "human_required": result.human_required,
        "user_intervention_count": count,
        "automation_ratio": ratio,
        "cost": result.cost_report,
        "docx": _candidate_output_path(run_dir, candidate_export, "docx") if candidate_export is not None else next((p for p in reversed(outputs["导出文件"]) if Path(p).suffix == ".docx"), None),
        "pdf": _candidate_output_path(run_dir, candidate_export, "pdf") if candidate_export is not None else next((p for p in reversed(outputs["导出文件"]) if Path(p).suffix == ".pdf"), None),
        "candidate_export": candidate_export,
        "final_paper_level": level,
    }
