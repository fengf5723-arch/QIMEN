"""Source-bound host modeling, independent semantic review, and domain execution.

The host supplies declarative JSON receipts. This adapter does not call a model
service, execute response code, or authenticate a receipt author's identity.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from .cost import CostLedger
from .invocation import InternalCapabilityInvoker, ProviderInvocationLayer
from .memory import RunMemory
from .planner import CapabilitySpec, Planner
from .runtime import AgentRuntime
from .types import Budget, Goal
from ..contracts import InternalProvider, ProviderRegistry
from ..io.tabular import atomic_write_json
from ..runtime.resources import bundle_resource
from ..optimization.agent import run_optimization_agent, verify_registered_optimization
from ..prediction.agent import run_prediction_agent, verify_registered_prediction

CAPABILITIES = ("semantic.model", "semantic.review", "domain.solve")
PROVIDER = "qimen-host-modeling"
TEMPLATE = "source-bound-modeling"


def _read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda x: _invalid("NONFINITE_JSON"))
    if not isinstance(value, dict):
        _invalid("RECORD_NOT_OBJECT")
    return value


def _invalid(reason: str):
    raise ValueError("MODELING_" + reason)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _inside(project: Path, path: Path | str) -> Path:
    result = (project / path).resolve()
    try:
        result.relative_to(project)
    except ValueError:
        _invalid("PATH_OUTSIDE_PROJECT")
    return result


def _strings(value, field, *, nonempty=False):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        _invalid("INVALID_" + field)
    if nonempty and not value:
        _invalid("EMPTY_" + field)
    return value


def _identity(value, field):
    if not isinstance(value, str) or not value.strip():
        _invalid("INVALID_" + field)
    return value.strip()


def _pointer(document: dict, pointer: str):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        _invalid("INVALID_MODEL_POINTER")
    value: Any = document
    try:
        for key in pointer[1:].split("/"):
            key = key.replace("~1", "/").replace("~0", "~")
            value = value[int(key)] if isinstance(value, list) else value[key]
    except (KeyError, ValueError, IndexError, TypeError):
        _invalid("MODEL_POINTER_NOT_FOUND:" + pointer)
    return value


def _request(project, sources, run_id):
    rows = [{"source_id": name, "path": path.relative_to(project).as_posix(),
             "sha256": _hash(path), "size_bytes": path.stat().st_size}
            for name, path in sources.items()]
    return {
        "schema_version": 1, "request_id": run_id + ":model", "run_id": run_id,
        "kind": "host_modeling_request", "source_digest": _digest(rows), "sources": rows,
        "supported_domains": {
            "prediction": "univariate time_series; untransformed data; MAE or RMSE; explicit forecast_horizon",
            "optimization": "explicit single-objective linear/MILP model; hard constraints; preserve invalid baseline; feasible initialization or certified linear infeasibility; solve only",
        },
        "config_schemas": {name: str(bundle_resource("schemas", name + "-config.schema.json"))
                           for name in ("prediction", "optimization")},
        "response_contract": {
            "schema_version": 1, "request_id": "copy request_id", "source_digest": "copy source_digest",
            "author": "actual host/agent identity (recorded, not authenticated)",
            "domain": "prediction|optimization, or null when required information is missing",
            "config": "existing domain configuration object, or null with unresolved_questions",
            "source_bindings": [{"source_id": "problem|data:0|...", "quote": "exact source substring",
                                 "model_paths": ["existing JSON Pointer into config"]}],
            "business_outputs": [{"name": "business meaning", "variables": ["optimization variable names; prediction may be empty"],
                                  "linear_expression": "optional optimization object: finite numeric coefficients keyed by bound variables, optional finite numeric constant"}],
            "assumptions": ["explicit justified modeling assumptions"],
            "unresolved_questions": ["required missing information; never invent a value"],
        },
        "instructions": [
            "Read every source. Bind scientific task/data/constraints/models to exact source text and config pointers.",
            "Use only listed original data paths. Return declarative JSON, never executable code.",
            "Separate candidate model choice from independent review. Do not invent a human reviewer or approval.",
            "Optimization sensitivity/scenarios use separate source-bound runs; this adapter does not execute analysis.scenarios.",
        ],
    }


def _validate_model(response, request, project):
    try:
        return _validate_model_payload(response, request, project)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("MODELING_INVALID_RESPONSE_SHAPE:" + str(exc)) from exc
    except Exception as exc:
        if type(exc).__module__.startswith("jsonschema"):
            raise ValueError("MODELING_INVALID_CONFIG_SCHEMA:" + str(exc).split("\n")[0]) from exc
        raise


def _validate_model_payload(response, request, project):
    if response.get("schema_version") != 1 or response.get("request_id") != request["request_id"]:
        _invalid("MODEL_REQUEST_MISMATCH")
    if response.get("source_digest") != request["source_digest"]:
        _invalid("MODEL_SOURCE_MISMATCH")
    _identity(response.get("author"), "AUTHOR")
    unresolved = _strings(response.get("unresolved_questions"), "UNRESOLVED_QUESTIONS")
    _strings(response.get("assumptions"), "ASSUMPTIONS")
    if unresolved:
        return
    domain, config = response.get("domain"), response.get("config")
    if domain not in {"prediction", "optimization"} or not isinstance(config, dict):
        _invalid("UNSUPPORTED_DOMAIN_OR_CONFIG")
    sources = {row["source_id"]: row for row in request["sources"]}
    bindings = response.get("source_bindings")
    if not isinstance(bindings, list) or not bindings:
        _invalid("SOURCE_BINDINGS_REQUIRED")
    covered, roots = set(), set()
    for binding in bindings:
        if not isinstance(binding, dict) or binding.get("source_id") not in sources:
            _invalid("UNKNOWN_BINDING_SOURCE")
        source = sources[binding["source_id"]]
        quote = _identity(binding.get("quote"), "SOURCE_QUOTE")
        try:
            source_text = _inside(project, source["path"]).read_text(encoding="utf-8-sig")
        except UnicodeError:
            _invalid("SOURCE_BINDING_REQUIRES_UTF8_TEXT")
        if quote not in source_text:
            _invalid("SOURCE_QUOTE_NOT_FOUND:" + source["source_id"])
        pointers = _strings(binding.get("model_paths"), "MODEL_PATHS", nonempty=True)
        for pointer in pointers:
            _pointer(config, pointer)
            roots.add(pointer.split("/")[1])
        covered.add(source["source_id"])
    required = {"task", "data", "models", "split", "selection"} if domain == "prediction" else {
        "task", "data", "variables", "objectives", "constraints", "baseline"}
    if set(sources) - covered or required - roots:
        _invalid("INCOMPLETE_SOURCE_OR_SCIENTIFIC_FIELD_BINDING")
    outputs = response.get("business_outputs")
    if not isinstance(outputs, list) or not outputs:
        _invalid("BUSINESS_OUTPUTS_REQUIRED")
    names = {row.get("name") for row in config.get("variables", [])}
    for output in outputs:
        if not isinstance(output, dict):
            _invalid("INVALID_BUSINESS_OUTPUT")
        _identity(output.get("name"), "BUSINESS_OUTPUT_NAME")
        variables = _strings(output.get("variables"), "BUSINESS_VARIABLES", nonempty=domain == "optimization")
        if domain == "optimization" and set(variables) - names:
            _invalid("UNKNOWN_BUSINESS_VARIABLE")
        if "linear_expression" in output:
            expression = output["linear_expression"]
            if (domain != "optimization" or not isinstance(expression, dict)
                    or set(expression) - {"coefficients", "constant"}
                    or not isinstance(expression.get("coefficients"), dict)):
                _invalid("INVALID_BUSINESS_EXPRESSION")
            coefficients = expression["coefficients"]
            if set(coefficients) - names or set(coefficients) - set(variables):
                _invalid("UNKNOWN_BUSINESS_EXPRESSION_VARIABLE")
            for value in [expression.get("constant", 0), *coefficients.values()]:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    _invalid("INVALID_BUSINESS_EXPRESSION_NUMBER")
                try:
                    finite = math.isfinite(value)
                except OverflowError:
                    finite = False
                if not finite:
                    _invalid("NONFINITE_BUSINESS_EXPRESSION_NUMBER")
    # Public loaders and adapters validate normalized configuration; the receipt
    # remains unchanged and is the object the independent reviewer sees.
    with tempfile.TemporaryDirectory(prefix="qimen-model-validation-") as temporary:
        config_path = Path(temporary) / "config.json"
        atomic_write_json(config_path, config)
        if domain == "prediction":
            from ..prediction.config import load_prediction_config
            from ..prediction.agent import _prepare_prediction
            normalized, _ = load_prediction_config(config_path, Path(request["config_schemas"][domain]))
            _prepare_prediction(normalized, config)
            files = [normalized["data"]["file"]]
            if normalized["data"].get("future_feature_file"):
                files.append(normalized["data"]["future_feature_file"])
        else:
            from ..optimization.config import load_optimization_config
            from ..optimization.agent import _prepare
            normalized, _ = load_optimization_config(config_path, Path(request["config_schemas"][domain]))
            _prepare(normalized, config)
            files = normalized["data"]["files"]
            analysis = config.get("analysis", {})
            if analysis.get("scenarios") or analysis.get("sensitivity") or analysis.get("multiobjective"):
                _invalid("ANALYSIS_REQUIRES_SEPARATE_RUN")
    allowed = {_inside(project, row["path"]) for row in request["sources"] if row["source_id"] != "problem"}
    if any(_inside(project, path) not in allowed for path in files):
        _invalid("CONFIG_DATA_NOT_IN_REQUEST")


def _review_request(request, candidate):
    return {
        "schema_version": 1, "request_id": request["run_id"] + ":review", "kind": "independent_semantic_review_request",
        "source_digest": request["source_digest"], "candidate_digest": _digest(candidate),
        "sources": request["sources"], "candidate_file": "model-response.json",
        "response_contract": {
            "schema_version": 1, "request_id": "copy request_id", "source_digest": "copy source_digest",
            "candidate_digest": "copy candidate_digest", "reviewer": "actual independent identity, different from author",
            "decision": "ACCEPT|REVISE|NEEDS_HUMAN", "source_coverage": [{"source_id": "each source", "rationale": "how read and checked"}],
            "rationale": "check objective, units, bounds, time ordering, baseline, data and requested answers",
            "issues": ["unresolved correctness issues"],
        },
        "instructions": ["Read original statements and raw data, independently compare every numerical relation with config.",
                         "Source quote matching is not semantic proof. Reject omissions, time errors and unjustified constants.",
                         "ACCEPT requires no unresolved issues. This AI review is not human authorization.",
                         "REVISE preserves this receipt and stops; the corrected candidate requires a new run."],
    }


def _validate_review(response, request, candidate):
    for key in ("schema_version", "request_id", "source_digest", "candidate_digest"):
        if response.get(key) != request[key]:
            _invalid("REVIEW_BINDING_MISMATCH:" + key)
    reviewer = _identity(response.get("reviewer"), "REVIEWER")
    if reviewer.casefold() == candidate["author"].strip().casefold():
        _invalid("REVIEWER_MUST_DIFFER_FROM_AUTHOR")
    decision = response.get("decision")
    if decision not in {"ACCEPT", "REVISE", "NEEDS_HUMAN"}:
        _invalid("INVALID_REVIEW_DECISION")
    issues = _strings(response.get("issues"), "REVIEW_ISSUES")
    _identity(response.get("rationale"), "REVIEW_RATIONALE")
    if decision == "ACCEPT" and issues:
        _invalid("ACCEPT_WITH_UNRESOLVED_ISSUES")
    coverage = response.get("source_coverage")
    if not isinstance(coverage, list) or any(not isinstance(row, dict) for row in coverage):
        _invalid("REVIEW_SOURCE_COVERAGE_REQUIRED")
    for row in coverage:
        _identity(row.get("rationale"), "SOURCE_REVIEW_RATIONALE")
        _identity(row.get("source_id"), "SOURCE_REVIEW_ID")
    if {row.get("source_id") for row in coverage} != {row["source_id"] for row in request["sources"]}:
        _invalid("INCOMPLETE_REVIEW_SOURCE_COVERAGE")


def _accept_file(source, destination, value):
    if destination.exists():
        if _read(destination) != value:
            _invalid("HISTORICAL_RESPONSE_CANNOT_BE_REPLACED")
    else:
        atomic_write_json(destination, value)


def _ref(project, path, name):
    return {"id": name, "path": path.relative_to(project).as_posix(), "sha256": _hash(path),
            "size_bytes": path.stat().st_size}


@dataclass
class ModelingRuntime(AgentRuntime):
    child_cost_path: Path | None = None

    def _budget_verdict(self):
        allowed, reason = super()._budget_verdict()
        if allowed and self.child_cost_path is not None and self.child_cost_path.exists():
            child_used = _read(self.child_cost_path)["totals"]["invocations"]
            if self.budget.max_invocations is not None and self.ledger.total_cost().invocations + child_used >= self.budget.max_invocations:
                return False, "BUDGET_EXCEEDED:combined_runtime_invocations"
        return allowed, reason

    def _checkpoint(self):
        atomic_write_json(self.checkpoint_path.parent / "cost.json", self.ledger.report())
        super()._checkpoint()

    def _decide(self, step, result, verified, plan):
        if result.status == "WAITING_INPUT":
            return "WAIT"
        if verified:
            return "CONTINUE"
        return "NEEDS_HUMAN" if result.status == "NEEDS_HUMAN" else "STOP"


def _verify_domain(project, child, *, config_path, domain, run_id):
    expected_checkpoint = project / "experiments/agent-runs" / run_id / "checkpoint.json"
    if (child.get("run_id") != run_id or child.get("workflow") != domain + "-agent"
            or Path(child.get("checkpoint_path", "")).resolve() != expected_checkpoint.resolve()):
        _invalid("DOMAIN_IDENTITY_MISMATCH")
    if child.get("state") != "COMPLETED" or not child.get("experiment_id"):
        _invalid("DOMAIN_NOT_COMPLETED")
    verify = verify_registered_prediction if domain == "prediction" else verify_registered_optimization
    verified = verify(project, child["experiment_id"])
    if verified.get("scientific_outcome") == "infeasible":
        if (domain != "optimization" or child.get("scientific_outcome") != "infeasible"
                or child.get("solution_adopted") is not False or child.get("baseline_available") is not False):
            _invalid("DOMAIN_INFEASIBILITY_STATUS_MISMATCH")
    elif not child.get("baseline_available") or child.get("scientific_outcome") == "infeasible":
        _invalid("DOMAIN_NOT_COMPLETED")
    memory = RunMemory.resume(Path(child["checkpoint_path"]))
    source_config = memory.evidence_index.get("source-config", {})
    if (Path(source_config.get("path", "")).resolve() != config_path.resolve()
            or source_config.get("sha256") != _hash(config_path)):
        _invalid("DOMAIN_SOURCE_CONFIG_MISMATCH")
    plan = memory.current_plan()
    chosen = plan.steps["experiment.evidence"]
    expected_experiments = {Path(ref["path"]).parent.name for ref in chosen.evidence if ref["id"].endswith(":detail")}
    if memory.run_id != child["run_id"] or chosen.status != "PASSED" or expected_experiments != {child["experiment_id"]}:
        _invalid("DOMAIN_RESULT_CHECKPOINT_MISMATCH")
    if memory.check_evidence_files():
        _invalid("DOMAIN_EVIDENCE_CHANGED")


def _answer(project, folder, candidate, child):
    experiment = project / "experiments/runs" / child["experiment_id"]
    lines = ["# 建模结果", "", f"题目：{candidate['config']['task']['question_id']}",
             f"领域：{candidate['domain']}", f"实验：{child['experiment_id']}",
             "", "题面转换由宿主模型完成，独立 AI 审阅通过；下列数值来自领域 Agent 已核验的实验。", ""]
    if candidate["domain"] == "optimization":
        solution = _read(experiment / "solver-result.json")
        if solution["status"] == "infeasible":
            verdict = _read(experiment / "scientific-verdict.json")
            recovery = _read(experiment / "baseline-recovery.json")
            old = recovery["configured_baseline"]
            validation = _read(experiment / "agent-independent-validation.json")
            proof = validation["baseline_recovery"]["certificate_validation"]
            lines += ["科学结论：原业务模型不可行，所有必要数据齐全。",
                      "没有可采用的服务方案；没有原目标最优值或可行初始化。",
                      f"旧方案算术目标值：{old['objective_arithmetic_value']}（不可行，禁止作为有效比较基线）。",
                      "旧方案违约：" + ", ".join(old["violations"]), "",
                      "独立证书把原约束与变量界作非负有理数组合，所有变量系数精确抵消，得到负的右端，形成矛盾。",
                      "证书精确核验：", "```json", json.dumps(proof, ensure_ascii=False, indent=2), "```",
                      "可直接重放的证书（行对应原模型约束和变量界）：", "```json",
                      json.dumps(verdict["certificate"], ensure_ascii=False, indent=2), "```", "",
                      "旧方案逐项重放：", "```json", json.dumps(old["validation"], ensure_ascii=False, indent=2), "```"]
        else:
            lines += [f"目标值：{solution['objective_value']}", f"求解状态：{solution['status']}",
                      f"求解器声明最优且已核验一致性：{bool(solution.get('proven_optimal'))}", ""]
            output_values = []
            for item in candidate["business_outputs"]:
                components = {name: solution["values"][name] for name in item["variables"]}
                values = ", ".join(f"{name}={value}" for name, value in components.items())
                row = {"name": item["name"], "variables": components}
                if "linear_expression" in item:
                    expression = item["linear_expression"]
                    try:
                        value = math.fsum([expression.get("constant", 0), *(
                            coefficient * components[name]
                            for name, coefficient in expression["coefficients"].items())])
                    except (OverflowError, ValueError):
                        _invalid("NONFINITE_BUSINESS_OUTPUT_VALUE")
                    if not math.isfinite(value):
                        _invalid("NONFINITE_BUSINESS_OUTPUT_VALUE")
                    row.update(linear_expression=expression, value=value)
                    lines.append(f"- {item['name']}：{value}（组成变量：{values}）")
                else:
                    lines.append(f"- {item['name']}：{values}")
                output_values.append(row)
            _accept_file(None, folder / "business-output-values.json", {
                "schema_version": 1, "domain": "optimization", "candidate_digest": _digest(candidate),
                "experiment_id": child["experiment_id"],
                "solver_result": _ref(project, experiment / "solver-result.json", "solver-result"),
                "outputs": output_values,
            })
    else:
        prefix = child["experiment_id"] + "-" + candidate["config"]["task"]["question_id"]
        table = project / "outputs/tables" / (prefix + "-future-predictions.csv")
        with table.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        lines += [f"选择模型：{child['selected_model']}", "评估范围：时间回测用于模型选择，尚不是独立未来样本检验。", "",
                  "```json", json.dumps(rows, ensure_ascii=False, indent=2), "```"]
    lines += ["", f"基线、实验及独立核验：{experiment.relative_to(project).as_posix()}",
              f"结果清单快照：{child.get('manifest_snapshot', child.get('manifest'))}",
              "", ("该报告完成不可行性判断与独立证书核验，没有采用任何方案。"
                       if child.get("scientific_outcome") == "infeasible"
                       else "该报告完成数值求解链；优化扰动分析采用独立的新运行。")]

    answer = folder / "answer.md"
    text = "\n".join(lines) + "\n"
    if answer.exists() and answer.read_text(encoding="utf-8") != text:
        _invalid("ANSWER_ALREADY_EXISTS_WITH_DIFFERENT_CONTENT")
    if not answer.exists():
        answer.write_text(text, encoding="utf-8")
    manifest = folder / "answer-manifest.json"
    payload = {"schema_version": 1, "domain": candidate["domain"], "candidate_digest": _digest(candidate),
               "experiment_id": child["experiment_id"], "baseline_available": child["baseline_available"],
               "semantic_review": "independent_ai_receipt_not_authenticated_identity",
               "domain_result": child, "answer": _ref(project, answer, "answer")}
    payload.update(scientific_outcome=child.get("scientific_outcome", "feasible_solution"),
                   solution_adopted=child.get("solution_adopted", True))
    business_path = folder / "business-output-values.json"
    if business_path.exists():
        payload["business_output_values"] = _ref(project, business_path, "business-output-values")
    if child.get("scientific_outcome") == "infeasible":
        payload["scientific_verdict"] = _ref(project, experiment / "scientific-verdict.json", "scientific-verdict")
    _accept_file(None, manifest, payload)
    return answer, manifest


def run_modeling_agent(*, project: Path, problem_path: Path | None = None,
                       data_paths=(), run_id: str | None = None, resume: bool = False,
                       model_response: Path | None = None, review_response: Path | None = None,
                       max_invocations: int = 12, max_wall_seconds: float | None = None) -> dict[str, Any]:
    """Advance the source-bound plan until host input, a real blocker, or completion."""
    project = Path(project).resolve()
    if isinstance(max_invocations, bool) or not isinstance(max_invocations, int) or max_invocations < 1:
        _invalid("POSITIVE_INVOCATION_BUDGET_REQUIRED")
    if max_wall_seconds is not None and (isinstance(max_wall_seconds, bool) or not math.isfinite(max_wall_seconds) or max_wall_seconds <= 0):
        _invalid("POSITIVE_TIME_BUDGET_REQUIRED")
    if resume and not run_id:
        _invalid("RESUME_REQUIRES_RUN_ID")
    run_id = run_id or "MODEL-" + uuid4().hex[:12]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        _invalid("INVALID_RUN_ID")
    folder = project / "experiments/modeling-runs" / run_id
    request_path = folder / "model-request.json"
    goal = Goal(goal_id=run_id, statement="translate bound problem sources into a reviewed model and independently verified answer",
                question_id="QMODEL", required_capabilities=CAPABILITIES)
    if resume:
        request = _read(request_path)
        memory = RunMemory.resume(folder / "checkpoint.json")
        if memory.run_id != run_id or memory.goal != goal or memory.check_evidence_files():
            _invalid("RESUME_INPUT_OR_EVIDENCE_CHANGED")
        original = {row["source_id"]: _inside(project, row["path"]) for row in request["sources"]}
        if problem_path is not None and _inside(project, problem_path) != original["problem"]:
            _invalid("RESUME_PROBLEM_CHANGED")
        if data_paths and [_inside(project, path) for path in data_paths] != [p for k, p in original.items() if k != "problem"]:
            _invalid("RESUME_DATA_CHANGED")
        ledger = CostLedger.from_report(_read(folder / "cost.json"))
        if ledger.total_cost().invocations != len(memory.observations):
            _invalid("RESUME_COST_MEMORY_MISMATCH")
    else:
        if problem_path is None:
            _invalid("PROBLEM_REQUIRED")
        original = {"problem": _inside(project, problem_path),
                    **{f"data:{i}": _inside(project, path) for i, path in enumerate(data_paths)}}
        request = _request(project, original, run_id)
        # All sources must be readable before creating a run.
        for source in original.values():
            source.read_text(encoding="utf-8-sig")
        if not original["problem"].read_text(encoding="utf-8-sig").strip():
            _invalid("EMPTY_PROBLEM")
        if model_response is not None:
            incoming = _read(Path(model_response).resolve())
            _validate_model(incoming, request, project)
            if review_response is not None:
                if incoming["unresolved_questions"]:
                    _invalid("REVIEW_REQUIRES_COMPLETE_CANDIDATE")
                _validate_review(_read(Path(review_response).resolve()), _review_request(request, incoming), incoming)
        elif review_response is not None:
            _invalid("REVIEW_REQUIRES_COMPLETE_CANDIDATE")
        folder.mkdir(parents=True, exist_ok=False)
        atomic_write_json(request_path, request)
        memory, ledger = RunMemory(goal, run_id=run_id), CostLedger()
        for name, source in original.items():
            memory.index_evidence("source:" + name, source, verified=True)
        memory.index_evidence("model-request", request_path, verified=True)
    model_path, review_path = folder / "model-response.json", folder / "review-response.json"
    config_path, review_request_path = folder / "model-config.json", folder / "review-request.json"
    candidate = _read(model_path) if model_path.exists() else None
    if model_response is not None:
        supplied = _read(Path(model_response).resolve())
        _validate_model(supplied, request, project)
        _accept_file(model_response, model_path, supplied)
        candidate = supplied
    if candidate is not None:
        _validate_model(candidate, request, project)
        if not candidate["unresolved_questions"]:
            _accept_file(None, config_path, candidate["config"])
            expected_review = _review_request(request, candidate)
            _accept_file(None, review_request_path, expected_review)
    if review_response is not None:
        if candidate is None or candidate["unresolved_questions"]:
            _invalid("REVIEW_REQUIRES_COMPLETE_CANDIDATE")
        supplied = _read(Path(review_response).resolve())
        _validate_review(supplied, _read(review_request_path), candidate)
        _accept_file(review_response, review_path, supplied)
    if review_path.exists():
        _validate_review(_read(review_path), _read(review_request_path), candidate)
    # Receipts are immutable evidence, including non-accepting reviews. Record
    # before running so interruptions cannot replace an already submitted model.
    for name, path in (("model-response", model_path), ("model-config", config_path),
                       ("review-request", review_request_path), ("review-response", review_path)):
        if path.exists() and name not in memory.evidence_index:
            memory.index_evidence(name, path, verified=True)
    if resume:
        for step in memory.current_plan().steps.values():
            available = (step.step_id == "semantic.model" and model_path.exists()) or (step.step_id == "semantic.review" and review_path.exists())
            if step.status == "WAITING_INPUT" and available:
                memory.set_step_status(step.step_id, "PENDING", rationale="source-bound external receipt validated")
            elif step.status in {"RUNNING", "FAILED", "BLOCKED"}:
                memory.set_step_status(step.step_id, "PENDING", rationale="resume incomplete capability boundary")
        if memory.current_plan().steps["domain.solve"].status == "PASSED":
            _verify_domain(project, _read(folder / "domain-result.json"), config_path=config_path,
                           domain=candidate["domain"], run_id=run_id + "-domain")
    if resume and any(step.status == "NEEDS_HUMAN" for step in memory.current_plan().steps.values()):
        # Missing business facts or rejected models require a newly bound run;
        # an ordinary resume is neither a human answer nor an approval.
        return _read(folder / "result.json")
    registry = ProviderRegistry()
    registry.register(InternalProvider(PROVIDER, CAPABILITIES))
    layer = ProviderInvocationLayer(registry)
    invoker = InternalCapabilityInvoker(PROVIDER)

    def success(paths):
        refs = [_ref(project, path, name) for name, path in paths]
        return {"status": "SUCCESS", "evidence": refs, "artifacts": [ref["path"] for ref in refs]}

    def execute(invocation):
        if memory.check_evidence_files():
            return {"status": "INVALID_EVIDENCE", "error": "MODELING_INPUT_OR_EVIDENCE_CHANGED"}
        capability = invocation.capability
        if capability == "semantic.model":
            if candidate is None:
                return {"status": "WAITING_INPUT", "error": "HOST_MODEL_RESPONSE_REQUIRED"}
            if candidate["unresolved_questions"]:
                return {"status": "NEEDS_HUMAN", "error": "MISSING_BUSINESS_INFORMATION:" + "; ".join(candidate["unresolved_questions"])}
            return success([("model-response", model_path), ("model-config", config_path)])
        if capability == "semantic.review":
            if not review_path.exists():
                return {"status": "WAITING_INPUT", "error": "INDEPENDENT_SEMANTIC_REVIEW_REQUIRED"}
            review = _read(review_path)
            if review["decision"] != "ACCEPT":
                return {"status": "NEEDS_HUMAN", "error": "SEMANTIC_" + review["decision"] + "_NEW_RUN_REQUIRED:" + review["rationale"]}
            return success([("review-response", review_path), ("review-request", review_request_path)])
        # The child shares the invocation ceiling with its enclosing run. Host
        # inference/token costs are external and are deliberately not claimed.
        remaining = max_invocations - int(ledger.total_cost().invocations) - 1
        if remaining < 1:
            return {"status": "ERROR", "error": "MODELING_DOMAIN_INVOCATION_BUDGET_EXHAUSTED"}
        child_id = run_id + "-domain"
        child_folder = project / "experiments/agent-runs" / child_id
        child_resume = (child_folder / "checkpoint.json").exists()
        runner = run_prediction_agent if candidate["domain"] == "prediction" else run_optimization_agent
        cached_child = _read(child_folder / "result.json") if (child_folder / "result.json").exists() else None
        if cached_child and cached_child.get("state") == "COMPLETED":
            _verify_domain(project, cached_child, config_path=config_path, domain=candidate["domain"], run_id=child_id)
            child = cached_child
        else:
            wall_remaining = None if max_wall_seconds is None else max_wall_seconds - ledger.total_cost().wall_seconds
            if wall_remaining is not None and wall_remaining <= 0:
                return {"status": "ERROR", "error": "MODELING_DOMAIN_WALL_BUDGET_EXHAUSTED"}
            child = runner(project=project, config_path=config_path, run_id=child_id, resume=child_resume,
                           max_invocations=remaining, max_wall_seconds=wall_remaining)
        if child["state"] != "COMPLETED":
            return {"status": "NEEDS_HUMAN" if child["state"] == "NEEDS_HUMAN" else "ERROR",
                    "error": "DOMAIN_" + child["state"] + ":" + child["stop_reason"], "provenance": {"child_run_id": child_id}}
        _verify_domain(project, child, config_path=config_path, domain=candidate["domain"], run_id=child_id)
        if memory.check_evidence_files():
            return {"status": "INVALID_EVIDENCE", "error": "MODELING_INPUT_CHANGED_DURING_EXECUTION"}
        child_path = folder / "domain-result.json"
        _accept_file(None, child_path, child)
        answer, manifest = _answer(project, folder, candidate, child)
        outputs = [("domain-result", child_path), ("answer", answer), ("answer-manifest", manifest)]
        if (folder / "business-output-values.json").exists():
            outputs.append(("business-output-values", folder / "business-output-values.json"))
        return success(outputs)

    for capability in CAPABILITIES:
        invoker.register(capability, execute)
    layer.register_invoker(invoker)
    planner = Planner(registry, templates={TEMPLATE: (
        CapabilitySpec("semantic.model", verification="EVIDENCE_PRESENT"),
        CapabilitySpec("semantic.review", requires=("semantic.model",), verification="EVIDENCE_PRESENT"),
        CapabilitySpec("domain.solve", requires=("semantic.review",), verification="EVIDENCE_PRESENT"))})

    def verify(step, result, runtime):
        if result.status != "SUCCESS":
            return False, result.error or result.status
        if memory.check_evidence_files():
            return False, "MODELING_INPUT_OR_EVIDENCE_CHANGED_DURING_EXECUTION"
        for ref in result.evidence:
            path = _inside(project, ref["path"])
            if _hash(path) != ref["sha256"]:
                return False, "MODELING_EVIDENCE_CHANGED"
            if ref["id"] not in memory.evidence_index:
                memory.index_evidence(ref["id"], path, verified=True)
        return True, "source-bound receipts and domain evidence verified; semantics independently reviewed by host"

    runtime = ModelingRuntime(goal=goal, registry=registry, invocations=layer, planner=planner,
                              memory=memory, ledger=ledger, budget=Budget(max_invocations=max_invocations,
                              max_steps=max_invocations, max_wall_seconds=max_wall_seconds), max_replans=0,
                              verifiers={"EVIDENCE_PRESENT": verify}, run_id=run_id,
                              checkpoint_path=folder / "checkpoint.json",
                              child_cost_path=project / "experiments/agent-runs" / (run_id + "-domain") / "cost.json")
    result = runtime.run(template=TEMPLATE)
    runtime._checkpoint()
    pending = result.waiting_steps
    child_path = folder / "domain-result.json"
    partial_child_path = project / "experiments/agent-runs" / (run_id + "-domain") / "result.json"
    child = _read(child_path) if child_path.exists() else (_read(partial_child_path) if partial_child_path.exists() else None)
    child_ledger_path = project / "experiments/agent-runs" / (run_id + "-domain") / "cost.json"
    child_cost = _read(child_ledger_path)["totals"]["invocations"] if child_ledger_path.exists() else 0
    payload = {**result.to_dict(), "workflow": "source-bound-modeling-agent", "run_dir": str(folder),
               "status": "succeeded" if result.state == "COMPLETED" else "partial",
               "source_digest": request["source_digest"], "domain": candidate.get("domain") if candidate else None,
               "next_request": str(request_path if "semantic.model" in pending else review_request_path) if pending else None,
               "answer_path": str(folder / "answer.md") if result.state == "COMPLETED" else None,
               "manifest": str(folder / "answer-manifest.json") if result.state == "COMPLETED" else None,
               "domain_result": child,
               "scientific_outcome": child.get("scientific_outcome") if child and result.state == "COMPLETED" else None,
               "scientific_outcome_verified": result.state == "COMPLETED",
               "solution_adopted": result.state == "COMPLETED" and bool(child and child.get("solution_adopted", True)),
               "domain_result_adopted": result.state == "COMPLETED" and bool(child and child.get("solution_adopted", True)),
               "invocation_totals": {"bridge": int(ledger.total_cost().invocations),
                   "domain": child_cost, "combined": int(ledger.total_cost().invocations) + child_cost},
               "budget_scope": "runtime invocations; host LLM inference and token usage are external",
               "semantic_review_scope": "recorded independent AI review; reviewer identities are not authenticated",
               "wall_budget_scope": "checked_between_capabilities"}
    atomic_write_json(folder / "result.json", payload)
    return payload
