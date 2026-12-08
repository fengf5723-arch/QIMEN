"""Shared bounded execution for registered scientific domain agents.

The shared layer owns quota, checkpoints, immutable input identity, and a finite
baseline-reuse recovery. Domain adapters own computation and independent checks.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from .cost import CostLedger
from .invocation import InternalCapabilityInvoker, ProviderInvocationLayer
from .memory import RunMemory
from .planner import CapabilitySpec, Planner
from .runtime import AgentRuntime
from .types import Budget, Goal, Plan
from ..contracts import InternalProvider, ProviderRegistry
from ..io.tabular import atomic_write_json
from ..workflows.evidence import canonical_json_hash


@dataclass(frozen=True)
class DomainSpec:
    """Trusted adapter; scientific definitions stay outside the shared loop."""

    name: str
    provider: str
    template: str
    baseline_capability: str
    goal_statement: str
    load_config: Callable[[Path], Any]
    prepare: Callable[[dict, dict], tuple[dict, dict]]
    input_files: Callable[[Path, dict], dict[str, Path]]
    run: Callable[[Path, dict, Path], str]
    verify: Callable[[Path, str], dict]
    classify_failure: Callable[[Path, Exception, set[Path]], str]
    summarize: Callable[[Path, dict], dict]
    validation_file: str = "independent-validation.json"
    run_with_context: Callable[[Path, dict, Path, dict], str] | None = None


def _read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("DOMAIN_RECORD_NOT_OBJECT")
    return value


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(project: Path, configured: str) -> Path:
    candidate = (project / configured).resolve()
    candidate.relative_to(project.resolve())
    return candidate


def _ref(project: Path, path: Path, identifier: str) -> dict:
    return {"id": identifier, "path": path.resolve().relative_to(project).as_posix(),
            "sha256": _digest(path), "size_bytes": path.stat().st_size}


def _snapshot(project: Path, index: dict, original: str) -> Path:
    for row in index["artifacts"]:
        if row["original_path"] == original:
            key = "snapshot_path" if row["verification_policy"] == "snapshot_strict" else "original_path"
            return _resolve(project, row[key])
    raise ValueError("DOMAIN_ARTIFACT_SNAPSHOT_MISSING:" + original)


def _config(spec: DomainSpec, path: Path) -> dict:
    loaded = spec.load_config(path)
    return loaded[0] if isinstance(loaded, tuple) else loaded


class DomainPlanner(Planner):
    """Recovery can reuse one trusted baseline; provider patches are refused."""

    def __init__(self, registry, *, spec: DomainSpec):
        self.spec = spec
        capabilities = (
            CapabilitySpec(spec.baseline_capability, verification=spec.name.upper() + "_INDEPENDENT"),
            CapabilitySpec("experiment.evidence", requires=(spec.baseline_capability,),
                           verification=spec.name.upper() + "_INDEPENDENT"),
        )
        super().__init__(registry, templates={spec.template: capabilities})

    def replan(self, goal, plan, *, knowledge, reason, template=None):
        if (set(knowledge) != {"reuse_baseline", "baseline_capability", "baseline_config_path"}
                or knowledge.get("reuse_baseline") is not True
                or knowledge.get("baseline_capability") != self.spec.baseline_capability):
            raise ValueError(self.spec.name.upper() + "_REPLAN_REQUIRES_EXECUTABLE_ACTION")
        revised = Plan.from_dict(plan.to_dict())
        revised.revision += 1
        revised.parent_revision = plan.revision
        revised.plan_id = f"{goal.goal_id}-plan-r{revised.revision}"
        revised.created_reason = reason
        step = revised.steps["experiment.evidence"]
        step.status = "PENDING"
        step.input_overrides = {"mode": "reuse_baseline", "config_path": knowledge["baseline_config_path"]}
        step.decision_rationale.append(
            "candidate execution failed; reuse the independently verified baseline with unchanged scientific configuration")
        return revised


@dataclass
class DomainRuntime(AgentRuntime):
    spec: DomainSpec | None = None

    def _checkpoint(self):
        atomic_write_json(self.checkpoint_path.parent / "cost.json", self.ledger.report())
        super()._checkpoint()

    def _request(self, step):
        request = super()._request(step)
        if step.capability == "experiment.evidence":
            baseline = self.plan.steps[self.spec.baseline_capability]
            paths = [ref["path"] for ref in baseline.evidence if ref["id"].endswith(":detail")]
            request.inputs["baseline_experiment"] = Path(paths[0]).parent.name if paths else ""
        return request

    def _verify(self, step, result):
        if result.status != "SUCCESS":
            return False, result.error or result.status
        try:
            project = Path(self.step_inputs[step.step_id]["project"])
            self.spec.verify(project, result.provenance["experiment_id"])
            for ref in result.evidence:
                if ref["id"] not in self.memory.evidence_index:
                    self.memory.index_evidence(ref["id"], _resolve(project, ref["path"]), verified=True,
                                               sha256=ref["sha256"], size_bytes=ref["size_bytes"])
            return True, "independent computation and immutable registered evidence passed"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return False, str(exc)

    def _decide(self, step, result, verified, plan):
        if verified:
            return "CONTINUE"
        if result.status == "NEEDS_HUMAN":
            return "NEEDS_HUMAN"
        if (result.provenance.get("failure_kind") == "MODEL_EXECUTION_FAILED"
                and self.replans < self.max_replans):
            return "REPLAN"
        return "STOP"

    def _replan_facts(self, step, result):
        return {"reuse_baseline": True, "baseline_capability": self.spec.baseline_capability,
                "baseline_config_path": self.step_inputs[self.spec.baseline_capability]["config_path"]}


def run_domain_agent(*, project: Path, config_path: Path, spec: DomainSpec,
                     runtime_type=DomainRuntime, run_id: str | None = None,
                     resume: bool = False, max_invocations: int = 3,
                     max_wall_seconds: float | None = None) -> dict[str, Any]:
    """Run a baseline first, then candidates, retaining checked answers on failure."""
    project, config_path = project.resolve(), config_path.resolve()
    config_path.relative_to(project)
    supplied = _read(config_path)
    config = _config(spec, config_path)
    baseline, candidate = spec.prepare(config, supplied)
    prefix = spec.name.upper()
    if isinstance(max_invocations, bool) or not isinstance(max_invocations, int) or max_invocations < 1:
        raise ValueError(prefix + "_AGENT_REQUIRES_POSITIVE_INVOCATION_BUDGET")
    if max_wall_seconds is not None and (isinstance(max_wall_seconds, bool)
            or not math.isfinite(max_wall_seconds) or max_wall_seconds <= 0):
        raise ValueError(prefix + "_AGENT_REQUIRES_POSITIVE_TIME_BUDGET")
    if resume and not run_id:
        raise ValueError(prefix + "_RESUME_REQUIRES_RUN_ID")
    run_id = run_id or f"{'PRED' if spec.name == 'prediction' else prefix}-{uuid4().hex[:12]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError(prefix + "_AGENT_INVALID_RUN_ID")
    folder = project / "experiments/agent-runs" / run_id
    inputs = {label: path.resolve() for label, path in spec.input_files(project, config).items()}
    if set(inputs) & {"source-config", "baseline-config", "candidate-config"}:
        raise ValueError(prefix + "_AGENT_RESERVED_INPUT_LABEL")
    for path in inputs.values():
        path.relative_to(project)
    baseline_path, candidate_path = folder / "baseline.json", folder / "candidate.json"
    goal = Goal(goal_id=run_id, statement=spec.goal_statement,
                question_id=config["task"]["question_id"],
                required_capabilities=(spec.baseline_capability, "experiment.evidence"))
    expected_inputs = {"source-config": config_path, **inputs,
                       "baseline-config": baseline_path, "candidate-config": candidate_path}
    if resume:
        memory = RunMemory.resume(folder / "checkpoint.json")
        if memory.run_id != run_id or memory.goal != goal:
            raise ValueError(prefix + "_RESUME_GOAL_CHANGED")
        if memory.check_evidence_files():
            raise ValueError(prefix + "_RESUME_INPUT_OR_EVIDENCE_CHANGED")
        if (_read(candidate_path) != candidate or _read(baseline_path) != baseline
                or any(label not in memory.evidence_index
                       or Path(memory.evidence_index[label]["path"]).resolve() != path
                       for label, path in expected_inputs.items())):
            raise ValueError(prefix + "_RESUME_CONFIG_CHANGED")
        plan = memory.current_plan()
        for step in plan.steps.values():
            if step.status == "PASSED":
                experiment_id = Path(next(ref["path"] for ref in step.evidence
                                          if ref["id"].endswith(":detail"))).parent.name
                spec.verify(project, experiment_id)
            elif step.status in {"RUNNING", "FAILED", "BLOCKED"}:
                memory.set_step_status(step.step_id, "PENDING", rationale="resume from complete capability boundary")
        for step in plan.steps.values():
            overrides = step.input_overrides
            if overrides and (step.step_id != "experiment.evidence" or overrides != {
                    "mode": "reuse_baseline", "config_path": str(baseline_path)}):
                raise ValueError(prefix + "_RESUME_ACTION_CHANGED")
        ledger = CostLedger.from_report(_read(folder / "cost.json"))
        if ledger.total_cost().invocations != len(memory.observations):
            raise ValueError(prefix + "_RESUME_COST_MEMORY_MISMATCH")
    else:
        folder.mkdir(parents=True, exist_ok=False)
        atomic_write_json(baseline_path, baseline)
        atomic_write_json(candidate_path, candidate)
        memory, ledger = RunMemory(goal, run_id=run_id), CostLedger()
        for label, path in expected_inputs.items():
            memory.index_evidence(label, path, verified=True)
    capabilities = (spec.baseline_capability, "experiment.evidence")
    registry = ProviderRegistry()
    registry.register(InternalProvider(spec.provider, capabilities))
    layer = ProviderInvocationLayer(registry)
    invoker = InternalCapabilityInvoker(spec.provider)

    def execute(request):
        for label, source in {"source-config": config_path, **inputs}.items():
            if _digest(source) != memory.evidence_index[label]["sha256"]:
                error = "SOURCE_CONFIG_CHANGED_REAUDIT_REQUIRED" if label == "source-config" else "SOURCE_CHANGED_REAUDIT_REQUIRED"
                return {"status": "NEEDS_HUMAN", "error": error}
        path = Path(request.inputs["config_path"])
        mode = request.inputs.get("mode")
        if request.capability not in capabilities or mode not in {None, "reuse_baseline"}:
            return {"status": "INVALID_EVIDENCE", "error": prefix + "_ACTION_NOT_ALLOWED"}
        expected_path = baseline_path if request.capability == spec.baseline_capability or mode == "reuse_baseline" else candidate_path
        expected_config = baseline if expected_path == baseline_path else candidate
        if path.resolve() != expected_path.resolve():
            return {"status": "INVALID_EVIDENCE", "error": prefix + "_CONFIG_PATH_CHANGED"}
        current = _config(spec, path)
        if current != expected_config:
            return {"status": "INVALID_EVIDENCE", "error": prefix + "_TASK_OR_CONFIG_CHANGED"}
        reuse = mode == "reuse_baseline" or (request.capability == "experiment.evidence" and candidate == baseline)
        prior_runs = set((project / "experiments/runs").glob("EXP-*"))
        try:
            if reuse:
                experiment_id = request.inputs["baseline_experiment"]
                spec.verify(project, experiment_id)
            else:
                experiment_id = (spec.run_with_context(project, current, path, request.inputs)
                                 if spec.run_with_context is not None else spec.run(project, current, path))
        except Exception as exc:
            kind = spec.classify_failure(project, exc, prior_runs) if request.capability == "experiment.evidence" and not reuse else "EVIDENCE_OR_DATA_FAILURE"
            repairable = kind == "MODEL_EXECUTION_FAILED"
            return {"status": "ERROR" if repairable else "INVALID_EVIDENCE", "error": str(exc),
                    "provenance": {"failure_kind": "MODEL_EXECUTION_FAILED" if repairable else "EVIDENCE_OR_DATA_FAILURE",
                                   "configuration_hash": canonical_json_hash(current)}}
        run = project / "experiments/runs" / experiment_id
        reuse = reuse or run in prior_runs
        refs = [_ref(project, run / name, request.capability + ":" + experiment_id + ":" + label)
                for name, label in (("experiment.json", "detail"), ("artifact-index.json", "index"),
                                    (spec.validation_file, "validation"))]
        return {"status": "SUCCESS", "evidence": refs, "artifacts": [ref["path"] for ref in refs],
                "tool_calls": 0 if reuse else 1,
                "provenance": {"experiment_id": experiment_id, "reused_baseline": reuse,
                               "configuration_hash": canonical_json_hash(current)}}

    for capability in capabilities:
        invoker.register(capability, execute)
    layer.register_invoker(invoker)
    planner = DomainPlanner(registry, spec=spec)
    runtime = runtime_type(goal=goal, registry=registry, invocations=layer, planner=planner,
                           memory=memory, ledger=ledger, max_replans=1, run_id=run_id, spec=spec,
                           budget=Budget(max_invocations=max_invocations, max_steps=max_invocations,
                                         max_wall_seconds=max_wall_seconds),
                           checkpoint_path=folder / "checkpoint.json",
                           step_inputs={spec.baseline_capability: {"project": str(project), "config_path": str(baseline_path)},
                                        "experiment.evidence": {"project": str(project), "config_path": str(candidate_path)}})
    result = runtime.run(template=spec.template)
    completed = result.plan.steps
    chosen = completed["experiment.evidence"] if completed["experiment.evidence"].status == "PASSED" else completed[spec.baseline_capability]
    paths = [ref["path"] for ref in chosen.evidence if ref["id"].endswith(":detail")]
    evidence = _read(_resolve(project, paths[0])) if paths else {}
    payload = {**spec.summarize(project, evidence), **result.to_dict(),
               "status": "succeeded" if result.state == "COMPLETED" else "partial",
               "workflow": spec.name + "-agent", "run_dir": str(folder),
               "experiment_id": evidence.get("experiment_id"),
               "baseline_available": (completed[spec.baseline_capability].status == "PASSED"
                                      and evidence.get("scientific_outcome") != "infeasible"),
               "manifest": str(project / "outputs/results-manifest.json"),
               "paper_paths": [], "wall_budget_scope": "checked_between_capabilities"}
    if result.state != "COMPLETED" and "solution_adopted" in payload:
        payload.update(solution_adopted=False, scientific_outcome="unresolved")
    if evidence:
        index = _read(project / "experiments/runs" / evidence["experiment_id"] / "artifact-index.json")
        payload["manifest_snapshot"] = str(_snapshot(project, index, "outputs/results-manifest.json"))
    atomic_write_json(folder / "result.json", payload)
    return payload
