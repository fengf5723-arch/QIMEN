"""Evidence-gated CUMCM topic selection without automatic confirmation or solving."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from .history.competition import CompetitionGroup, is_group_eligible


RUBRIC_WEIGHTS = {
    "attachment_completeness": 8,
    "skill_coverage": 12,
    "author_reachability": 10,
    "feasibility_72h": 12,
    "baseline": 7,
    "validation": 10,
    "innovation": 8,
    "paper": 8,
    "dependency": 5,
    "fallback": 6,
    "data_quality": 5,
    "compute_risk": 4,
    "domain_risk": 5,
}

RISK_DEDUCTIONS = {
    "missing_required_attachment": 8,
    "ambiguous_task": 6,
    "unsupported_core": 15,
    "no_baseline": 10,
    "no_validation": 12,
    "complex_pde_or_professional_software": 15,
    "too_large_data": 7,
    "subjective_core": 6,
    "broken_paper_chain": 7,
    "many_new_plugins": 8,
    "unverified_score_saturation": 5,
}

SELECTION_MODES = ("training", "competition")

SELECTION_MODE_WEIGHTS = {
    "training": {
        "readiness": 0.60,
        "technical_depth": 0.15,
        "capability_gap_exposure": 0.20,
        "validation": 0.05,
    },
    "competition": {
        "readiness": 0.55,
        "completion_safety": 0.20,
        "validation": 0.15,
        "paper": 0.10,
    },
}

SUPPORTED_TAGS = {
    "descriptive_statistics",
    "statistical_inference",
    "regression",
    "parameter_estimation",
    "forecasting",
    "time_series",
    "classification",
    "clustering",
    "dimension_reduction",
    "comprehensive_evaluation",
    "decision",
    "linear_programming",
    "integer_programming",
    "mixed_integer_programming",
    "binary_programming",
    "assignment",
    "transportation",
    "shortest_path",
    "graph_theory",
    "optimization",
    "scheduling",
    "multi_objective",
    "monte_carlo",
    "reliability",
    "multi_stage_hybrid",
}

HIGH_DOMAIN_TAGS = {
    "inverse_problem",
    "differential_equation",
    "dynamic_system",
    "physical_modeling",
    "image_processing",
    "signal_processing",
    "spatial_analysis",
    "control",
    "game_theory",
}


def rubric_contract() -> dict[str, Any]:
    """Return the public 100-point contract and its honesty boundary."""

    features = {
        "rubric_id": "CUMCM-TOPIC-SELECTION-100",
        "version": "1.1",
        "score_total": sum(RUBRIC_WEIGHTS.values()),
        "hard_gate": {
            "field": "competition_group",
            "rule": "actual group must equal requested group; unknown and historical_mixed fail closed",
        },
        "dimensions": [
            {"id": name, "weight": weight} for name, weight in RUBRIC_WEIGHTS.items()
        ],
        "risk_deductions": RISK_DEDUCTIONS,
        "selection_modes": {
            "training": {
                "objective": "在可完成前提下暴露能力缺口并检验新的能力组合",
                "weights": SELECTION_MODE_WEIGHTS["training"],
            },
            "competition": {
                "objective": "优先完成度、正确性、可验证性与72小时论文闭环",
                "weights": SELECTION_MODE_WEIGHTS["competition"],
            },
            "ranking_rule": "selection_score descending; no problem-code preference",
        },
        "outputs": [
            "readiness_score",
            "technical_depth",
            "completion_risk",
            "validation_value",
            "innovation_value",
            "paper_value",
            "author_fit",
            "system_fit",
            "fallback_quality",
        ],
        "prohibited_claims": [
            "award_probability",
            "official_score",
            "guaranteed_ranking",
            "automatic_topic_confirmation",
        ],
    }
    return features


def load_team_profile(path: Path) -> dict[str, Any]:
    """Load the project's JSON-compatible YAML profile and enforce separation."""

    if not path.is_file():
        raise FileNotFoundError(f"Team profile does not exist: {path}")
    profile = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(profile, dict):
        raise ValueError("Team profile must be an object.")
    required = {"author_understanding", "system_execution", "combined_capability"}
    missing = sorted(required - set(profile))
    if missing:
        raise ValueError(f"Team profile lacks separated capability sections: {missing}")
    if any(not isinstance(profile[name], dict) for name in required):
        raise ValueError("Each capability section must be an object.")
    return profile


def load_problem_set(root: Path) -> dict[str, dict[str, Any]]:
    """Load A-E metadata from a year directory or one metadata file."""

    if root.is_file():
        candidates = [root]
    elif root.is_dir():
        candidates = sorted(root.glob("*/problem-metadata.json"))
        if not candidates and (root / "problem-metadata.json").is_file():
            candidates = [root / "problem-metadata.json"]
    else:
        raise FileNotFoundError(
            f"HISTORY_DATASET_NOT_INSTALLED: Problem root does not exist: {root}"
        )
    if not candidates:
        raise ValueError(
            "Problem root must contain <code>/problem-metadata.json structured evidence."
        )
    result: dict[str, dict[str, Any]] = {}
    for path in candidates:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Problem metadata is not an object: {path}")
        code = str(payload.get("problem_code", "")).upper()
        if code not in {"A", "B", "C", "D", "E", "F"}:
            raise ValueError(f"Invalid problem code in {path}: {code!r}")
        if code in result:
            raise ValueError(f"Duplicate problem code below root: {code}")
        payload["_metadata_path"] = str(path.resolve())
        result[code] = payload
    return result


def analyze_topic(
    problem: Mapping[str, Any],
    profile: Mapping[str, Any],
    requested_group: str = CompetitionGroup.UNDERGRADUATE.value,
) -> dict[str, Any]:
    """Analyze one topic using the group gate, shared rubric, and code-specific gates."""

    code = str(problem.get("problem_code", "")).upper()
    actual_group = str(problem.get("competition_group", CompetitionGroup.UNKNOWN.value))
    group_pass = is_group_eligible(actual_group, requested_group)
    features = _features(problem, profile)
    dimensions = _dimension_scores(problem, features)
    deductions = _deductions(problem, features)
    raw_score = round(sum(item["score"] for item in dimensions.values()), 2)
    deductions.extend(_saturation_deductions(problem, dimensions, raw_score))
    deduction_total = sum(item["points"] for item in deductions)
    readiness = round(max(0.0, raw_score - deduction_total), 2) if group_pass else 0.0
    technical_depth = _technical_depth(problem, features)
    completion_risk_score = _completion_risk(problem, features, deductions)
    completion_risk = (
        "high" if completion_risk_score >= 65 else "medium" if completion_risk_score >= 35 else "low"
    )
    specialized = (
        _a_gates(problem, profile, features)
        if code == "A"
        else _b_gates(problem, profile, features)
        if code == "B"
        else _c_gates(problem, profile, features)
    )
    level = _readiness_level(code, group_pass, readiness, specialized, completion_risk)
    risks = [item["id"] for item in deductions]
    risks.extend(specialized["blocking_or_conditional_risks"])
    return {
        "analysis_version": "1.0",
        "problem_id": problem.get("stable_id", f"CUMCM-{problem.get('year', '')}-{code}"),
        "year": str(problem.get("year", "")),
        "problem_code": code,
        "title": str(problem.get("title", "")),
        "requested_group": requested_group,
        "competition_group": actual_group,
        "competition_group_evidence": problem.get("competition_group_evidence", {}),
        "group_gate": {
            "passed": group_pass,
            "reason": (
                "actual competition group matches the requested formal selection scope"
                if group_pass
                else f"{actual_group!r} is ineligible for requested group {requested_group!r}"
            ),
        },
        "readiness_level": level,
        "readiness_score": readiness,
        "raw_score": raw_score,
        "risk_deduction": deduction_total,
        "technical_depth": technical_depth,
        "completion_risk": completion_risk,
        "completion_risk_score": completion_risk_score,
        "validation_value": _percent(dimensions["validation"]),
        "innovation_value": _percent(dimensions["innovation"]),
        "paper_value": _percent(dimensions["paper"]),
        "author_fit": _percent(dimensions["author_reachability"]),
        "system_fit": _percent(dimensions["skill_coverage"]),
        "fallback_quality": _percent(dimensions["fallback"]),
        "capability_gap_exposure": features["capability_gap_exposure"],
        "score_confidence": (
            "verified"
            if _evidence_verified(problem)
            else "provisional_saturated"
            if any(item["id"] == "unverified_score_saturation" for item in deductions)
            else "catalogue_estimate"
        ),
        "dimension_scores": dimensions,
        "risk_deductions": deductions,
        "specialized_gate": specialized,
        "task_profile": features["task_profile"],
        "risks": sorted(set(risks)),
        "evidence": {
            "metadata_path": problem.get("_metadata_path", ""),
            "source_paths": problem.get("source_paths", []),
            "taxonomy_tags": problem.get("taxonomy_tags", []),
            "baseline_methods": problem.get("baseline_methods", []),
            "validation_methods": problem.get("validation_methods", []),
            "attachment_count": problem.get("attachment_count", 0),
            "data_scale": problem.get("data_scale", {}),
        },
        "honesty_boundary": {
            "award_probability_estimated": False,
            "problem_solved": False,
            "topic_confirmed": False,
            "requires_author_confirmation": True,
        },
    }


def select_topics(
    *,
    project: Path,
    problem_root: Path,
    group: str,
    profile_path: Path,
    selection_mode: str = "competition",
) -> dict[str, Any]:
    """Compare A/B/C without choosing; validate reuse of an existing author decision."""

    if group not in {item.value for item in CompetitionGroup}:
        raise ValueError(f"Unsupported competition group: {group}")
    if selection_mode not in SELECTION_MODES:
        raise ValueError(
            f"Unsupported selection mode: {selection_mode!r}; expected one of {SELECTION_MODES}"
        )
    profile = load_team_profile(profile_path)
    problems = load_problem_set(problem_root)
    output = project / "analysis" / "topic-selection"
    output.mkdir(parents=True, exist_ok=True)
    analyses: dict[str, dict[str, Any]] = {}
    for code in ("A", "B", "C"):
        if code in problems:
            analyses[code] = analyze_topic(problems[code], profile, group)
        else:
            analyses[code] = _missing_analysis(code, group)
        analyses[code].update(selection_metrics(analyses[code], selection_mode))
        _atomic_json(output / f"{code}-analysis.json", analyses[code])
    ranking, first, second, fallback = _rank(analyses)
    _write_comparison(output, ranking, selection_mode)
    _atomic_text(output / "risks.md", _risks_md(analyses))
    _atomic_text(
        output / "score-saturation-audit.md",
        _score_saturation_audit_md(analyses, selection_mode),
    )
    scope = _confirmation_scope(problems, group, selection_mode)
    confirmation = {
        "schema_version": 1,
        "status": "awaiting_author_confirmation",
        "confirmation_scope": scope,
        "confirmed": False,
        "selected_problem": None,
        "selection_mode": selection_mode,
        "allowed_choices": [item["problem_code"] for item in ranking if item["group_gate"]["passed"]],
        "recommended_first": first["problem_code"] if first else None,
        "recommended_second": second["problem_code"] if second else None,
        "risk_fallback": fallback["problem_code"] if fallback else None,
        "author_decision": "",
        "author_reason": "",
        "warning": "程序不得代替作者确认；填写后再进入求解阶段。",
    }
    confirmation_path = output / "author-confirmation.yaml"
    # Exclusive creation also preserves a record created concurrently or a symlink.
    try:
        with confirmation_path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(confirmation, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError:
        pass
    validation = _validate_author_confirmation(
        confirmation_path, scope, confirmation["allowed_choices"], selection_mode
    )
    _atomic_text(
        output / "recommendation.md",
        _recommendation_md(first, second, fallback, selection_mode, validation),
    )
    evidence_map = {
        "generated_at": _utc_now(),
        "requested_group": group,
        "selection_mode": selection_mode,
        "profile": str(profile_path.resolve()),
        "problem_root": str(problem_root.resolve()),
        "analysis_files": {code: f"{code}-analysis.json" for code in ("A", "B", "C")},
        "source_metadata": {
            code: item.get("evidence", {}).get("metadata_path", "")
            for code, item in analyses.items()
        },
        "group_evidence": {
            code: item.get("competition_group_evidence", {}) for code, item in analyses.items()
        },
        "confirmation_scope": scope,
        "confirmation_validation": validation,
        "rubric": "evals/rubrics/topic-selection-rubric.yaml",
        "papers_or_answers_used": False,
    }
    _atomic_json(output / "evidence-map.json", evidence_map)
    return {
        "status": "author_confirmation_reused" if validation["valid"] else "awaiting_author_confirmation",
        "workflow": "topic_selection",
        "requested_group": group,
        "selection_mode": selection_mode,
        "output_directory": str(output.resolve()),
        "first_recommendation": _recommendation_summary(first),
        "second_recommendation": _recommendation_summary(second),
        "risk_fallback": _recommendation_summary(fallback),
        "author_confirmation_required": not validation["valid"],
        "confirmation_validation": validation,
        "problem_solved": False,
    }


def _confirmation_scope(
    problems: Mapping[str, Mapping[str, Any]], group: str, selection_mode: str
) -> dict[str, Any] | None:
    """Bind the CUMCM metadata being reviewed, independent of machine paths or scores."""
    identities: dict[str, Any] = {}
    years: set[str] = set()
    for code, problem in sorted(problems.items()):
        if code not in {"A", "B", "C"}:
            continue
        year = str(problem.get("year", ""))
        stable_id = problem.get("stable_id")
        if not year.isdigit() or stable_id != f"CUMCM-{year}-{code}":
            return None
        metadata = {key: value for key, value in problem.items() if key != "_metadata_path"}
        try:
            encoded = json.dumps(metadata, ensure_ascii=False, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError):
            return None
        identities[code] = {
            "stable_id": stable_id,
            "competition_group": problem.get("competition_group"),
            "metadata_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        }
        years.add(year)
    if not identities or len(years) != 1:
        return None
    return {
        "competition": "CUMCM", "year": next(iter(years)),
        "requested_group": group, "selection_mode": selection_mode,
        "problems": identities,
    }


def _unique_confirmation_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous duplicate JSON fields instead of silently choosing one."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate confirmation field: {key}")
        result[key] = value
    return result


def _validate_author_confirmation(
    path: Path, scope: Mapping[str, Any] | None,
    allowed_choices: Sequence[str], selection_mode: str,
) -> dict[str, Any]:
    """Fail closed for selection reuse only; never repair or rewrite author input."""
    def outcome(reason: str, selected: str | None = None) -> dict[str, Any]:
        valid = reason == "scope_matched_author_confirmation"
        return {
            "valid": valid, "reason": reason,
            "formal_selection_blocked": not valid, "selected_problem": selected,
            "unconfirmed_candidate_policy": "provisional/draft; no freeze, formal Claim, final model or submission-ready promotion",
            "scope_limit": "CUMCM problem metadata binding; not a signature or a substitute for downstream evidence/hash gates",
        }

    try:
        if path.is_symlink():
            return outcome("unverifiable_record_path")
        record = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_confirmation_fields)
    except (OSError, UnicodeError, ValueError):
        return outcome("invalid_record")
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        return outcome("invalid_record")
    if type(record.get("confirmed")) is not bool:
        return outcome("invalid_record")
    if scope is None or not isinstance(record.get("confirmation_scope"), dict):
        return outcome("scope_unverifiable")
    if record["confirmation_scope"] != scope or record.get("selection_mode") != selection_mode:
        return outcome("scope_mismatch")
    if record["confirmed"] is not True:
        return outcome("not_confirmed")
    selected = record.get("selected_problem")
    if not isinstance(selected, str) or selected not in allowed_choices:
        return outcome("selected_problem_not_eligible")
    if not isinstance(record.get("author_decision"), str) or not record["author_decision"].strip():
        return outcome("invalid_record")
    return outcome("scope_matched_author_confirmation", selected)


def _features(problem: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    text = json.dumps(problem, ensure_ascii=False).lower()
    tags = {str(item) for item in problem.get("taxonomy_tags", [])}
    data = problem.get("data_scale", {}) if isinstance(problem.get("data_scale"), dict) else {}
    rows = int(data.get("data_rows", 0) or 0)
    columns = int(data.get("data_columns", 0) or 0)
    attachment_count = int(problem.get("attachment_count", 0) or 0)
    author = profile.get("author_understanding", {})
    system = profile.get("system_execution", {})
    author_tags = set(map(str, author.get("reachable_task_tags", [])))
    system_tags = set(map(str, system.get("supported_task_tags", list(SUPPORTED_TAGS))))
    pde = any(term in text for term in ("偏微分", "pde", "有限元", "流体力学"))
    ode = any(term in text for term in ("常微分", "ode", "微分方程", "dynamic_system"))
    professional = any(term in text for term in ("comsol", "fluent", "ansys", "matlab simulink"))
    inverse = "inverse_problem" in tags or any(term in text for term in ("反问题", "反演"))
    task_profile = {
        name: name in tags
        for name in (
            "forecasting",
            "classification",
            "clustering",
            "image_processing",
            "signal_processing",
            "optimization",
            "spatial_analysis",
            "graph_theory",
            "statistical_inference",
            "physical_modeling",
        )
    }
    features = {
        "text": text,
        "tags": tags,
        "rows": rows,
        "columns": columns,
        "attachment_count": attachment_count,
        "attachment_referenced": "附件" in text or "attachment" in text,
        "pde": pde,
        "ode": ode,
        "professional_software": professional,
        "inverse_problem": inverse,
        "unsupported_tags": sorted(tags - system_tags),
        "author_unreachable_tags": sorted(tags - author_tags) if author_tags else sorted(tags & HIGH_DOMAIN_TAGS),
        "task_profile": task_profile,
        "physical_mechanism_cue": any(
            term in text for term in ("重力", "运动学", "弹道", "物理量", "physical")
        ),
        "spatial_geometry_cue": any(
            term in text for term in ("坐标", "三维", "空间", "几何", "遮挡", "区域")
        ),
        "multi_stage_cue": int(problem.get("question_count", 0) or 0) >= 3,
    }
    features["capability_gap_exposure"] = _capability_gap_exposure(features)
    return features


def _capability_gap_exposure(features: Mapping[str, Any]) -> int:
    cue_count = sum(
        bool(features.get(name))
        for name in ("physical_mechanism_cue", "spatial_geometry_cue", "multi_stage_cue")
    )
    value = 20 * cue_count
    value += 15 * len(features.get("unsupported_tags", []))
    value += 10 * len(features.get("author_unreachable_tags", []))
    return min(100, value)


def _dimension_scores(
    problem: Mapping[str, Any], features: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    support = str(problem.get("overall_skill_support", "unsupported"))
    support_factor = {
        "fully_supported": 1.0,
        "partially_supported": 0.68,
        "requires_domain_expert": 0.35,
        "requires_new_plugin": 0.25,
        "unsupported": 0.18,
    }.get(support, 0.18)
    risk = str(problem.get("competition_72h_risk", "high"))
    risk_factor = {"low": 1.0, "medium": 0.68, "high": 0.28}.get(risk, 0.28)
    question_count = int(problem.get("question_count", 0) or 0)
    baselines = list(problem.get("baseline_methods", []))
    validation = list(problem.get("validation_methods", []))
    innovation = list(problem.get("real_innovation_opportunities", []))
    attachment_factor = 1.0
    if features["attachment_referenced"] and features["attachment_count"] == 0:
        attachment_factor = 0.0
    author_factor = max(0.15, 1.0 - 0.2 * len(features["author_unreachable_tags"]))
    compute_factor = 1.0 if features["rows"] <= 500_000 else 0.65 if features["rows"] <= 3_000_000 else 0.25
    data_factor = 1.0 if features["columns"] <= 500 else 0.7 if features["columns"] <= 2_000 else 0.35
    domain_factor = 1.0
    if features["pde"] or features["professional_software"]:
        domain_factor = 0.2
    elif features["unsupported_tags"]:
        domain_factor = max(0.35, 1 - 0.15 * len(features["unsupported_tags"]))
    factors = {
        "attachment_completeness": attachment_factor,
        "skill_coverage": support_factor,
        "author_reachability": author_factor,
        "feasibility_72h": risk_factor,
        "baseline": 1.0 if baselines else 0.0,
        "validation": min(1.0, len(validation) / 2) if validation else 0.0,
        "innovation": min(1.0, len(innovation) / 2) if innovation else 0.55,
        "paper": min(1.0, 0.45 + 0.12 * question_count),
        "dependency": 0.75 if problem.get("dependency_edges") else 1.0,
        "fallback": min(support_factor, 1.0 if baselines else 0.0),
        "data_quality": data_factor,
        "compute_risk": compute_factor,
        "domain_risk": domain_factor,
    }
    return {
        name: {
            "weight": RUBRIC_WEIGHTS[name],
            "factor": round(factor, 3),
            "score": round(RUBRIC_WEIGHTS[name] * factor, 2),
        }
        for name, factor in factors.items()
    }


def _deductions(problem: Mapping[str, Any], features: Mapping[str, Any]) -> list[dict[str, Any]]:
    flags: list[tuple[str, str]] = []
    if features["attachment_referenced"] and features["attachment_count"] == 0:
        flags.append(("missing_required_attachment", "题面引用附件但结构化记录未发现附件"))
    if int(problem.get("question_count", 0) or 0) <= 1 or not problem.get("title"):
        flags.append(("ambiguous_task", "任务结构过少或标题缺失"))
    if problem.get("overall_skill_support") == "unsupported":
        flags.append(("unsupported_core", "核心标签超出现有执行闭环"))
    if not problem.get("baseline_methods"):
        flags.append(("no_baseline", "没有可执行的简单基线"))
    if not problem.get("validation_methods"):
        flags.append(("no_validation", "没有独立验证路径"))
    if features["pde"] or features["professional_software"]:
        flags.append(("complex_pde_or_professional_software", "依赖复杂PDE或专业平台"))
    if features["rows"] > 3_000_000 or features["columns"] > 2_000:
        flags.append(("too_large_data", "数据规模对72小时流程构成风险"))
    if "comprehensive_evaluation" in features["tags"] and features["rows"] == 0:
        flags.append(("subjective_core", "评价核心缺少可审计数据"))
    if int(problem.get("question_count", 0) or 0) < 2 or not problem.get("validation_methods"):
        flags.append(("broken_paper_chain", "结果—验证—论文链不完整"))
    if len(features["unsupported_tags"]) >= 3:
        flags.append(("many_new_plugins", "需要多个尚未具备的能力或插件"))
    return [
        {"id": name, "points": RISK_DEDUCTIONS[name], "reason": reason}
        for name, reason in flags
    ]


def _a_gates(
    problem: Mapping[str, Any], profile: Mapping[str, Any], features: Mapping[str, Any]
) -> dict[str, Any]:
    text = features["text"]
    validation = bool(problem.get("validation_methods"))
    baseline = bool(problem.get("baseline_methods"))
    explainable = not features["author_unreachable_tags"]
    gates = {
        "mechanism_identified": bool(features["tags"] & {"physical_modeling", "mechanistic_model", "optimization", "time_series"}),
        "ode_required": features["ode"],
        "pde_required": features["pde"],
        "inverse_problem": features["inverse_problem"],
        "discretization_required": any(term in text for term in ("离散化", "有限差分", "有限元")),
        "professional_software_required": features["professional_software"],
        "validation_available": validation,
        "simple_baseline_available": baseline,
        "units_auditable": any(term in text for term in ("单位", "量纲", "米", "秒", "kg")),
        "initial_boundary_conditions_auditable": not features["pde"] or any(term in text for term in ("初始条件", "边界条件")),
        "author_explainable": explainable,
        "feasible_in_72h": problem.get("competition_72h_risk") != "high",
        "fallback_available": baseline and not features["professional_software"],
    }
    risks = []
    if gates["pde_required"] and not gates["initial_boundary_conditions_auditable"]:
        risks.append("A_PDE_BOUNDARY_GAP")
    if gates["professional_software_required"]:
        risks.append("A_PROFESSIONAL_SOFTWARE_DEPENDENCY")
    if not gates["author_explainable"]:
        risks.append("A_AUTHOR_EXPLAINABILITY_GAP")
    if not gates["validation_available"]:
        risks.append("A_NO_VALIDATION")
    if not gates["fallback_available"]:
        risks.append("A_NO_FALLBACK")
    return {"topic_type": "A", "gates": gates, "blocking_or_conditional_risks": risks}


def _b_gates(
    problem: Mapping[str, Any], profile: Mapping[str, Any], features: Mapping[str, Any]
) -> dict[str, Any]:
    tags = features["tags"]
    validation = list(problem.get("validation_methods", []))
    baselines = list(problem.get("baseline_methods", []))
    gates = {
        "data_complete": not (features["attachment_referenced"] and features["attachment_count"] == 0),
        "data_scale_manageable": features["rows"] <= 3_000_000 and features["columns"] <= 2_000,
        "labels_required": bool(tags & {"classification"}),
        "time_structure": bool(tags & {"forecasting", "time_series"}),
        "spatial_structure": "spatial_analysis" in tags,
        "network_structure": bool(tags & {"graph_theory", "shortest_path"}),
        "prediction_task": bool(tags & {"forecasting", "time_series"}),
        "classification_task": "classification" in tags,
        "clustering_task": "clustering" in tags,
        "image_task": "image_processing" in tags,
        "signal_task": "signal_processing" in tags,
        "optimization_task": bool(tags & {"optimization", "scheduling", "decision"}),
        "leakage_control_available": bool(validation) or not bool(tags & {"forecasting", "classification"}),
        "simple_baseline_available": bool(baselines),
        "out_of_sample_validation": any("回测" in str(item) or "留出" in str(item) or "交叉" in str(item) for item in validation),
        "stat_prediction_decision_chain": len(tags & {"statistical_inference", "forecasting", "classification", "decision", "optimization"}) >= 2,
        "model_piling_controlled": len(problem.get("candidate_models", [])) <= 8,
        "evidence_chain_available": bool(problem.get("source_paths")) and bool(validation),
        "fallback_available": bool(baselines),
    }
    risks = []
    if not gates["data_complete"]:
        risks.append("B_DATA_INCOMPLETE")
    if not gates["data_scale_manageable"]:
        risks.append("B_DATA_SCALE_HIGH")
    if not gates["leakage_control_available"]:
        risks.append("B_LEAKAGE_CONTROL_GAP")
    if (gates["prediction_task"] or gates["classification_task"]) and not gates["out_of_sample_validation"]:
        risks.append("B_OUT_OF_SAMPLE_GAP")
    if gates["image_task"] or gates["signal_task"]:
        risks.append("B_SPECIAL_MEDIA_DEPENDENCY")
    if not gates["fallback_available"]:
        risks.append("B_NO_FALLBACK")
    return {"topic_type": "B", "gates": gates, "blocking_or_conditional_risks": risks}


def _c_gates(
    problem: Mapping[str, Any], profile: Mapping[str, Any], features: Mapping[str, Any]
) -> dict[str, Any]:
    gates = {
        "completion_oriented": problem.get("competition_72h_risk") != "high",
        "stable_skill_path": problem.get("overall_skill_support") in {"fully_supported", "partially_supported"},
        "baseline_available": bool(problem.get("baseline_methods")),
        "validation_available": bool(problem.get("validation_methods")),
        "manageable_compute": features["rows"] <= 3_000_000,
        "may_outrank_ab_on_completion_fit": True,
    }
    risks = [f"C_{name.upper()}_GAP" for name, passed in gates.items() if passed is False]
    return {"topic_type": "C", "gates": gates, "blocking_or_conditional_risks": risks}


def _readiness_level(
    code: str,
    group_pass: bool,
    readiness: float,
    specialized: Mapping[str, Any],
    completion_risk: str,
) -> str:
    prefix = code if code in {"A", "B", "C"} else "TOPIC"
    if not group_pass:
        return f"{prefix}_REJECT"
    risks = list(specialized.get("blocking_or_conditional_risks", []))
    if readiness < 45:
        return f"{prefix}_REJECT"
    if readiness < 60 or completion_risk == "high" or any("PDE" in item or "DATA_INCOMPLETE" in item for item in risks):
        return f"{prefix}_HIGH_RISK"
    if readiness < 78 or risks:
        return f"{prefix}_CONDITIONAL"
    return f"{prefix}_READY"


def _technical_depth(problem: Mapping[str, Any], features: Mapping[str, Any]) -> int:
    value = 35 + 6 * len(features["tags"]) + 5 * int(problem.get("question_count", 0) or 0)
    if features["pde"] or features["inverse_problem"]:
        value += 15
    return min(100, value)


def _completion_risk(
    problem: Mapping[str, Any], features: Mapping[str, Any], deductions: Sequence[Mapping[str, Any]]
) -> int:
    base = {"low": 20, "medium": 45, "high": 72}.get(str(problem.get("competition_72h_risk")), 65)
    base += min(20, sum(int(item["points"]) for item in deductions) // 2)
    if features["pde"] or features["professional_software"]:
        base += 15
    return min(100, base)


def _percent(item: Mapping[str, Any]) -> int:
    weight = float(item["weight"])
    return round(100 * float(item["score"]) / weight) if weight else 0


def _evidence_verified(problem: Mapping[str, Any]) -> bool:
    return bool(problem.get("real_precheck_completed")) or str(
        problem.get("evidence_maturity", "")
    ) in {"real_precheck", "verified", "verified_inputs"}


def _saturation_deductions(
    problem: Mapping[str, Any],
    dimensions: Mapping[str, Mapping[str, Any]],
    raw_score: float,
) -> list[dict[str, Any]]:
    perfect = sum(float(item["factor"]) >= 0.999 for item in dimensions.values())
    if raw_score >= 99.5 and perfect >= 12 and not _evidence_verified(problem):
        return [{
            "id": "unverified_score_saturation",
            "points": RISK_DEDUCTIONS["unverified_score_saturation"],
            "reason": (
                "目录元数据给出近乎全维满分，但尚无真实题面预检、已运行基线或已运行验证证据"
            ),
        }]
    return []


def selection_metrics(
    analysis: Mapping[str, Any], selection_mode: str
) -> dict[str, Any]:
    if selection_mode == "training":
        components = {
            "readiness": float(analysis.get("readiness_score", 0)),
            "technical_depth": float(analysis.get("technical_depth", 0)),
            "capability_gap_exposure": float(
                analysis.get("capability_gap_exposure", 0)
            ),
            "validation": float(analysis.get("validation_value", 0)),
        }
    else:
        components = {
            "readiness": float(analysis.get("readiness_score", 0)),
            "completion_safety": max(
                0.0, 100.0 - float(analysis.get("completion_risk_score", 100))
            ),
            "validation": float(analysis.get("validation_value", 0)),
            "paper": float(analysis.get("paper_value", 0)),
        }
    weights = SELECTION_MODE_WEIGHTS[selection_mode]
    score = round(sum(components[key] * weights[key] for key in weights), 2)
    if not analysis.get("group_gate", {}).get("passed"):
        score = 0.0
    return {
        "selection_mode": selection_mode,
        "selection_score": score,
        "selection_components": {
            key: {"value": round(value, 2), "weight": weights[key]}
            for key, value in components.items()
        },
        "problem_code_bias": 0,
    }


def _rank(
    analyses: Mapping[str, Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    eligible = [dict(item) for item in analyses.values() if item["group_gate"]["passed"]]
    eligible.sort(
        key=lambda item: (
            -float(item.get("selection_score", 0)),
            -float(item.get("readiness_score", 0)),
            item["problem_code"],
        )
    )
    first = eligible[0] if eligible else None
    second = eligible[1] if len(eligible) > 1 else None
    c = next((item for item in eligible if item["problem_code"] == "C"), None)
    fallback = c if c is not first and c is not second else (
        eligible[2] if len(eligible) > 2 else None
    )
    return eligible, first, second, fallback


def _write_comparison(
    output: Path,
    ranking: Sequence[Mapping[str, Any]],
    selection_mode: str,
) -> None:
    fields = [
        "rank", "problem_code", "year", "title", "competition_group", "readiness_level",
        "selection_mode", "selection_score", "readiness_score", "score_confidence",
        "technical_depth", "completion_risk", "validation_value",
        "innovation_value", "paper_value", "author_fit", "system_fit", "fallback_quality",
    ]
    rows = []
    for index, item in enumerate(ranking, 1):
        rows.append({key: item.get(key, "") for key in fields} | {"rank": index})
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    _atomic_text(output / "comparison.csv", "\ufeff" + buffer.getvalue())
    lines = [
        "# A/B/C选题对照", "",
        f"- selection_mode：`{selection_mode}`",
        "- 排序只使用公开的模式指标，不包含题号偏好。",
        "- 评分仅表示准备度，不是官方评分或获奖概率。", "",
        "|顺位|题目|门禁|选择分|准备度|置信度|技术深度|完成风险|作者匹配|系统匹配|",
        "|---:|---|---|---:|---:|---|---:|---|---:|---:|",
    ]
    for row in rows:
        lines.append(f"|{row['rank']}|{row['year']}-{row['problem_code']} {row['title']}|{row['readiness_level']}|{row['selection_score']}|{row['readiness_score']}|{row['score_confidence']}|{row['technical_depth']}|{row['completion_risk']}|{row['author_fit']}|{row['system_fit']}|")
    _atomic_text(output / "comparison.md", "\n".join(lines) + "\n")


def _recommendation_md(
    first: Mapping[str, Any] | None,
    second: Mapping[str, Any] | None,
    fallback: Mapping[str, Any] | None,
    selection_mode: str,
    confirmation_validation: Mapping[str, Any],
) -> str:
    valid = confirmation_validation["valid"]
    lines = [
        "# 选题建议（复用有效作者确认）" if valid else "# 选题建议（等待有效作者确认）",
        "",
        "> 本文件不自动选题、不预测奖项、不求解赛题；确认有效性见 evidence-map.json 的 confirmation_validation。",
        f"> 确认检查：{confirmation_validation['reason']}；原确认文件保持不变。",
        f"> 当前模式：`{selection_mode}`；排序不含题号偏好。",
        "",
    ]
    for title, item in (("第一推荐", first), ("第二推荐", second), ("风险备选", fallback)):
        if item:
            lines += [
                f"## {title}：{item['problem_code']}题 {item['title']}",
                "",
                f"- 准备度：{item['readiness_score']}/100（{item['readiness_level']}）",
                f"- 模式选择分：{item['selection_score']}/100",
                f"- 完成风险：{item['completion_risk']}",
                f"- 系统/作者匹配：{item['system_fit']}/{item['author_fit']}",
                f"- 主要风险：{'、'.join(item['risks']) if item['risks'] else '未识别到阻断风险'}",
                "",
            ]
    next_step = (
        f"复用作者已确认的 {confirmation_validation['selected_problem']} 题；不重复询问。后续工作仍按当前授权及原有科学、状态和哈希门禁执行。"
        if valid else
        "依赖选题的正式分支保持阻塞；核对已有决定及范围，确需新作者判断时才询问。独立工作可在当前授权内继续，相关候选保持 provisional/draft，不得冻结、进入正式 Claim、最终模型选择或 submission-ready 产物。"
    )
    lines += ["## 下一步", "", next_step, ""]
    return "\n".join(lines)


def _score_saturation_audit_md(
    analyses: Mapping[str, Mapping[str, Any]], selection_mode: str
) -> str:
    lines = [
        "# 评分饱和审计", "",
        f"- selection_mode：`{selection_mode}`",
        "- 排序题号偏置：0",
        "- 审计目的：识别默认满分、目录计划冒充已运行证据和能力缺口漏标。", "",
        "|题目|原始分|扣分后准备度|满分维度|置信度|饱和扣分|",
        "|---|---:|---:|---:|---|---:|",
    ]
    for code in ("A", "B", "C"):
        item = analyses[code]
        dimensions = item.get("dimension_scores", {})
        perfect = sum(
            float(value.get("factor", 0)) >= 0.999
            for value in dimensions.values()
        )
        saturation = sum(
            int(value["points"])
            for value in item.get("risk_deductions", [])
            if value["id"] == "unverified_score_saturation"
        )
        lines.append(
            f"|{code}|{item.get('raw_score', 0)}|{item.get('readiness_score', 0)}|"
            f"{perfect}|{item.get('score_confidence', 'unknown')}|{saturation}|"
        )
    lines += [
        "", "## 结论", "",
        "- 旧目录中仅列出基线和验证计划，不代表这些步骤已经真实运行。",
        "- 原始满分且缺少真实预检时，增加 `unverified_score_saturation` 显式扣分。",
        "- 该审计只校准准备度，不会撤销已由作者确认的选题。",
        "- 正式题面预检结果应写入独立实战工作区，不反向伪造历史证据。", "",
    ]
    return "\n".join(lines)


def _risks_md(analyses: Mapping[str, Mapping[str, Any]]) -> str:
    lines = ["# 选题风险", "", "以下风险来自题面元数据、能力档案与门禁，不是求解结论。", ""]
    for code in ("A", "B", "C"):
        item = analyses[code]
        lines += [f"## {code}题", "", f"- 门禁：{item['readiness_level']}", f"- 完成风险：{item['completion_risk']}"]
        lines += [f"- {risk}" for risk in item.get("risks", [])] or ["- 暂无额外风险"]
        lines.append("")
    return "\n".join(lines)


def _missing_analysis(code: str, group: str) -> dict[str, Any]:
    return {
        "analysis_version": "1.0",
        "problem_id": "",
        "year": "",
        "problem_code": code,
        "title": "未提供",
        "requested_group": group,
        "competition_group": CompetitionGroup.UNKNOWN.value,
        "competition_group_evidence": {},
        "group_gate": {"passed": False, "reason": "problem metadata is missing"},
        "readiness_level": f"{code}_REJECT",
        "readiness_score": 0,
        "technical_depth": 0,
        "completion_risk": "high",
        "completion_risk_score": 100,
        "validation_value": 0,
        "innovation_value": 0,
        "paper_value": 0,
        "author_fit": 0,
        "system_fit": 0,
        "fallback_quality": 0,
        "capability_gap_exposure": 0,
        "score_confidence": "missing",
        "dimension_scores": {},
        "risk_deductions": [],
        "specialized_gate": {"topic_type": code, "gates": {}, "blocking_or_conditional_risks": ["PROBLEM_MISSING"]},
        "task_profile": {},
        "risks": ["PROBLEM_MISSING"],
        "evidence": {},
        "honesty_boundary": {"award_probability_estimated": False, "problem_solved": False, "topic_confirmed": False, "requires_author_confirmation": True},
    }


def _recommendation_summary(item: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not item:
        return None
    return {
        "problem_code": item["problem_code"],
        "title": item["title"],
        "readiness_score": item["readiness_score"],
        "readiness_level": item["readiness_level"],
        "completion_risk": item["completion_risk"],
        "selection_score": item.get("selection_score", 0),
        "selection_mode": item.get("selection_mode"),
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _atomic_json(path: Path, value: Mapping[str, Any] | Sequence[Any]) -> None:
    _atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")
