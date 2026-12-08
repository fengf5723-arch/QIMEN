"""Grounded bilingual paper fragments and strict automated reviews."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from ..semantics import (
    epistemic_contract_ceiling_findings,
    epistemic_realization_findings,
)
from ._renderer_en import (
    STATISTICS_HEADER_LABELS_EN,
    ZH_TO_EN_QUALIFIERS,
    build_evaluation_en,
    build_optimization_en,
    build_prediction_en,
    build_statistics_en,
    gap_text_en,
    localize_epistemic_contract,
    resolve_render_language,
)
from ._renderer_zh import (
    build_evaluation_zh,
    build_optimization_zh,
    build_prediction_zh,
    build_statistics_zh,
    gap_text_zh,
)


PLACEHOLDER = re.compile(r"\{\{([A-Za-z0-9_.-]+)\}\}")
STATISTICS_VALIDATION_GATES = {
    "baseline_present", "interval_present", "effect_size_present",
    "diagnostics_present", "multicollinearity_checked", "sample_out_validation",
    "robustness_present", "multiple_testing_completed",
    "no_unresolved_high_warnings", "artifacts_registered",
}


def _lookup(context: dict[str, Any], dotted: str) -> Any:
    current: Any = context
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(f"Missing paper placeholder: {dotted}")
        current = current[part]
    if current is None or current == "":
        raise KeyError(f"Paper placeholder has no value: {dotted}")
    return current


def render_template(
    template: str,
    context: dict[str, Any],
    *,
    paper_eligible: bool = False,
    epistemic_contract: Mapping[str, Any] | None = None,
) -> str:
    """Render placeholders; paper-eligible prose additionally needs a Claim ceiling."""
    rendered = PLACEHOLDER.sub(lambda match: str(_lookup(context, match.group(1))), template)
    if paper_eligible:
        if epistemic_contract is None:
            raise ValueError("Paper-eligible template requires an epistemic contract")
        findings = epistemic_realization_findings(epistemic_contract, rendered)
        if findings:
            raise ValueError(
                "Rendered assertion exceeds its epistemic contract: " + ", ".join(findings)
            )
    return rendered


def realize_approved_content(
    *,
    source: Path,
    source_key: str,
    output: Path,
    approval: Mapping[str, Any],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Realize approved self-contained LaTeX without authoring scientific content."""
    from ..paper_strategy.authority import (
        CANONICAL_PAPER_AUTHORITY,
        assert_realization_backend_config,
        validate_approved_artifact_hashes,
        validate_paper_strategy_approval,
    )

    assert_realization_backend_config(config)
    if config.get("backend", "paper_realization") != "paper_realization":
        raise ValueError("PAPER_AUTHORITY_VIOLATION: unsupported realization backend")
    validate_paper_strategy_approval(approval)
    if source.suffix.lower() != ".tex":
        raise ValueError("Approved realization input must be a self-contained LaTeX document")
    content = source.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    validate_approved_artifact_hashes(approval, actual_sha256={source_key: digest})
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite realized content: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(content)
    return {
        "backend": "paper_realization",
        "canonical_paper_authority": CANONICAL_PAPER_AUTHORITY,
        "final_content_authority": "paper_strategy_technical_author_refined",
        "canonical_content_written": False,
        "submission_ready": False,
        "source": source_key,
        "output": "论文/main.tex",
        "sha256": digest,
    }


def result_fragment_findings(
    question: Mapping[str, Any],
    text: str,
    *,
    epistemic_contract: Mapping[str, Any] | None = None,
    language: str = "zh",
    contest: str | None = None,
) -> list[str]:
    """Audit a paper-facing Result fragment against a domain-neutral Claim ceiling."""
    from ..paper_strategy.claim_ledger import result_epistemic_contract

    kind = str(question.get("result_type") or "prediction")
    if (
        kind == "optimization"
        and question.get("proven_optimal") is True
        and question.get("solution_status") not in {None, "optimal"}
    ):
        return ["RESULT_STATUS_INCONSISTENT", "RESULT_CONTRACT_EXCEEDS_EVIDENCE"]
    lang = resolve_render_language(language, contest=contest, question=question)
    raw_source_contract, _ = result_epistemic_contract(dict(question))
    source_contract = localize_epistemic_contract(raw_source_contract, lang)
    contract = epistemic_contract or source_contract
    ceiling_findings = (
        epistemic_contract_ceiling_findings(contract, source_contract)
        if epistemic_contract is not None
        else []
    )
    realization_findings = epistemic_realization_findings(contract, text)
    return list(
        dict.fromkeys([
            *(("RESULT_CONTRACT_EXCEEDS_EVIDENCE",) if ceiling_findings else ()),
            *ceiling_findings,
            *realization_findings,
        ])
    )


def _assert_result_fragment(
    question: Mapping[str, Any],
    text: str,
    *,
    language: str = "zh",
) -> None:
    findings = result_fragment_findings(question, text, language=language)
    if findings:
        raise ValueError(
            "Paper renderer exceeded the Result epistemic ceiling: " + ", ".join(findings)
        )


def _english_scope_prefix(question: Mapping[str, Any]) -> str:
    from ..paper_strategy.claim_ledger import result_epistemic_contract

    _, zh_prefix = result_epistemic_contract(dict(question))
    return ZH_TO_EN_QUALIFIERS.get(zh_prefix, zh_prefix)


def _question(manifest: dict[str, Any], question_id: str) -> dict[str, Any]:
    questions = manifest.get("questions")
    if not isinstance(questions, dict) or question_id not in questions:
        raise KeyError(f"Manifest has no prediction result for {question_id}.")
    question = questions[question_id]
    for key in (
        "selected_model", "source_experiment", "forecast_horizon", "metrics",
        "baseline_comparison", "future_predictions_file",
        "backtest_predictions_file", "validation", "limitations",
    ):
        _lookup(question, key)
    for metric in ("rmse", "mae", "smape"):
        _lookup(question, f"metrics.{metric}")
    return question


def _paper_manifest(manifest_path: Path, question_id: str) -> dict[str, Any]:
    """Load a paper source after canonical reasoning/publication authorization."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Result manifest root must be an object.")
    project = manifest_path.resolve().parent.parent
    questions = manifest.get("questions")
    question = questions.get(question_id) if isinstance(questions, dict) else None
    if not isinstance(question, dict):
        raise KeyError(f"Manifest has no result for {question_id}.")
    from ..reasoning import evaluate_modeling_reasoning_gate

    reasoning = evaluate_modeling_reasoning_gate(
        project, question_id, question, require_independent_validation=True
    )
    if not reasoning["can_publish"]:
        codes = sorted({item["code"] for item in reasoning.get("findings", [])})
        raise ValueError(
            f"Modeling Reasoning gate blocks paper rendering for {question_id}: " + ", ".join(codes)
        )
    from ..paper_strategy.claim_ledger import (
        claim_epistemic_readiness,
        claim_semantics_gate_enabled,
        validate_claim_ledger,
    )
    from ..paper_strategy.config import load_manifest_question, semantic_gate_enabled

    ledger_path = project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    ledger = None
    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(ledger, dict):
            raise ValueError("Claim Ledger root must be an object")
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    if semantic_managed or claim_managed:
        question = load_manifest_question(project, question_id)
        if claim_managed and ledger is None:
            raise ValueError("Managed paper renderer requires a Claim Ledger")
        if claim_managed:
            assert ledger is not None
            epistemic = claim_epistemic_readiness(
                ledger, semantic_gate_enabled=True, question=question
            )
            if validate_claim_ledger(ledger) or not epistemic["passed"]:
                raise ValueError("Managed paper renderer Claim Ledger is not consumable")
        managed = dict(manifest)
        managed["questions"] = {question_id: question}
        return managed
    return manifest


def render_prediction_fragments(
    *,
    manifest_path: Path,
    question_id: str,
    output_directory: Path,
    review_directory: Path,
    language: str = "zh",
    contest: str | None = None,
) -> list[Path]:
    """Render method/results/validation/limitations using manifest values only."""
    manifest = _paper_manifest(manifest_path, question_id)
    question = _question(manifest, question_id)
    lang = resolve_render_language(language, contest=contest, question=question, manifest=manifest)
    experiment = str(question["source_experiment"])
    output_directory.mkdir(parents=True, exist_ok=True)
    review_directory.mkdir(parents=True, exist_ok=True)
    if lang == "en":
        fragments, review_text = build_prediction_en(
            question_id=question_id, question=question,
            experiment=experiment, scope_qualifier=_english_scope_prefix(question),
        )
    else:
        fragments, review_text = build_prediction_zh(
            question_id=question_id, question=question, experiment=experiment,
        )
    _assert_result_fragment(question, fragments[f"{question_id}-results.md"], language=lang)
    paths: list[Path] = []
    for filename, content in fragments.items():
        path = output_directory / filename
        path.write_text(content, encoding="utf-8")
        paths.append(path)
    review_path = review_directory / f"{question_id}-prediction-review.md"
    review_path.write_text(review_text, encoding="utf-8")
    paths.append(review_path)
    return paths


def _optimization_question(manifest: dict[str, Any], question_id: str) -> dict[str, Any]:
    questions = manifest.get("questions")
    if not isinstance(questions, dict) or question_id not in questions:
        raise KeyError(f"Manifest has no optimization result for {question_id}.")
    question = questions[question_id]
    if question.get("result_type") != "optimization":
        raise ValueError(f"{question_id} is not an optimization result.")
    for key in (
        "selected_model", "source_experiment", "task_type", "objective_sense",
        "objective_value", "solver", "solution_status", "proven_optimal",
        "runtime_seconds", "formulation_summary", "feasibility",
        "decision_variables_file", "constraint_check_file",
        "baseline_comparison", "sensitivity", "validation", "limitations",
    ):
        _lookup(question, key)
    return question


def _gap_text(question: dict[str, Any], *, language: str = "zh") -> str:
    return gap_text_en(question) if resolve_render_language(language, question=question) == "en" else gap_text_zh(question)


def render_optimization_fragments(
    *,
    manifest_path: Path,
    question_id: str,
    output_directory: Path,
    review_directory: Path,
    synthetic: bool = False,
    language: str = "zh",
    contest: str | None = None,
) -> list[Path]:
    """Render optimization prose using only validated manifest values."""
    manifest = _paper_manifest(manifest_path, question_id)
    question = _optimization_question(manifest, question_id)
    lang = resolve_render_language(language, contest=contest, question=question, manifest=manifest)
    experiment = str(question["source_experiment"])
    output_directory.mkdir(parents=True, exist_ok=True)
    review_directory.mkdir(parents=True, exist_ok=True)
    if lang == "en":
        fragments, review_text = build_optimization_en(
            question_id=question_id, question=question, experiment=experiment,
            synthetic=synthetic, scope_qualifier=_english_scope_prefix(question),
        )
    else:
        fragments, review_text = build_optimization_zh(
            question_id=question_id, question=question,
            experiment=experiment, synthetic=synthetic,
        )
    _assert_result_fragment(
        question, fragments[f"{question_id}-optimization-solution.md"], language=lang
    )
    paths: list[Path] = []
    for filename, content in fragments.items():
        path = output_directory / filename
        path.write_text(content.rstrip() + "\n", encoding="utf-8")
        paths.append(path)
    review_path = review_directory / f"{question_id}-optimization-review.md"
    review_path.write_text(review_text, encoding="utf-8")
    paths.append(review_path)
    return paths


def _evaluation_question(manifest: dict[str, Any], question_id: str) -> dict[str, Any]:
    questions = manifest.get("questions")
    if not isinstance(questions, dict) or question_id not in questions:
        raise KeyError(f"Manifest has no evaluation result for {question_id}.")
    question = questions[question_id]
    if question.get("result_type") != "evaluation":
        raise ValueError(f"{question_id} is not an evaluation result.")
    for key in (
        "source_experiment", "task_type", "task_purpose", "indicator_summary",
        "preprocessing_summary", "selected_weight_method", "selected_evaluation_method",
        "normalization_method", "object_count", "indicator_count", "weights",
        "weight_sum", "baseline_comparison", "rank_stability", "ranking_file",
        "score_file", "weight_file", "stability_file", "top_objects",
        "unresolved_warnings", "limitations",
    ):
        _lookup(question, key)
    return question


def _warning_records(
    question: dict[str, Any],
    *,
    experiment_id: str,
    question_id: str,
    warnings_path: Path | None,
) -> list[dict[str, Any]]:
    records = [
        dict(item) for item in question.get("unresolved_warnings", [])
        if isinstance(item, dict)
        and item.get("experiment_id") == experiment_id
        and item.get("question_id") == question_id
        and item.get("resolved") is not True
    ]
    if warnings_path is not None and warnings_path.is_file():
        payload = json.loads(warnings_path.read_text(encoding="utf-8"))
        for item in payload.get("warnings", []):
            if (
                isinstance(item, dict)
                and item.get("experiment_id") == experiment_id
                and item.get("question_id") == question_id
                and item.get("resolved") is not True
            ):
                records.append(dict(item))
    unique: dict[str, dict[str, Any]] = {}
    for item in records:
        key = str(item.get("warning_id") or item.get("code") or item.get("message"))
        unique[key] = item
    return list(unique.values())


def render_evaluation_fragments(
    *,
    manifest_path: Path,
    question_id: str,
    output_directory: Path,
    review_directory: Path,
    warnings_path: Path | None = None,
    synthetic: bool = False,
    language: str = "zh",
    contest: str | None = None,
) -> list[Path]:
    """Render six evaluation fragments and one strict review from manifest facts."""
    manifest = _paper_manifest(manifest_path, question_id)
    question = _evaluation_question(manifest, question_id)
    lang = resolve_render_language(language, contest=contest, question=question, manifest=manifest)
    experiment = str(question["source_experiment"])
    output_directory.mkdir(parents=True, exist_ok=True)
    review_directory.mkdir(parents=True, exist_ok=True)
    warnings = _warning_records(
        question, experiment_id=experiment, question_id=question_id, warnings_path=warnings_path
    )
    if lang == "en":
        fragments, review_text = build_evaluation_en(
            question_id=question_id, question=question, experiment=experiment,
            warnings=warnings, synthetic=synthetic, scope_qualifier=_english_scope_prefix(question),
        )
    else:
        fragments, review_text = build_evaluation_zh(
            question_id=question_id, question=question, experiment=experiment,
            warnings=warnings, synthetic=synthetic,
        )
    _assert_result_fragment(
        question, fragments[f"{question_id}-evaluation-results.md"], language=lang
    )
    paths: list[Path] = []
    for filename, content in fragments.items():
        path = output_directory / filename
        path.write_text(content.rstrip() + "\n", encoding="utf-8")
        paths.append(path)
    review_path = review_directory / f"{question_id}-evaluation-review.md"
    review_path.write_text(review_text, encoding="utf-8")
    paths.append(review_path)
    return paths


def _statistics_question(manifest: dict[str, Any], question_id: str) -> dict[str, Any]:
    """Return one validated statistics question without accepting another workflow."""
    questions = manifest.get("questions")
    if not isinstance(questions, dict) or question_id not in questions:
        raise KeyError(f"Manifest has no statistics result for {question_id}.")
    question = questions[question_id]
    if question.get("result_type") != "statistics":
        raise ValueError(f"{question_id} is not a statistics result.")
    if question.get("status") != "validated":
        raise ValueError(f"{question_id} statistics result is not validated.")
    source = question.get("source_experiment")
    if not isinstance(source, str) or not source:
        raise ValueError(f"{question_id} statistics result lacks source_experiment.")
    for key in (
        "analysis_objective", "model_type", "sample_size", "outcome", "predictors",
        "controls", "coefficients_file", "diagnostics_file", "model_comparison_file",
        "hypothesis_results_file", "effect_sizes_file", "primary_results",
        "validation", "robustness", "warning_snapshot_file", "limitations",
    ):
        _lookup(question, key)
    return question


def _statistics_csv_rows(
    *,
    project: Path,
    question: dict[str, Any],
    field: str,
    source_experiment: str,
) -> list[dict[str, str]]:
    """Load one manifest-registered CSV without accepting cross-run evidence."""
    relative = question.get(field)
    if not isinstance(relative, str) or not relative:
        raise ValueError(f"Statistics result lacks {field}.")
    path = (project / relative).resolve()
    try:
        path.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError(f"Statistics {field} escapes the project workspace.") from exc
    if not path.name.startswith(f"{source_experiment}-"):
        raise ValueError(f"Statistics {field} is not tied to source experiment {source_experiment}.")
    if not path.is_file():
        raise FileNotFoundError(f"Statistics evidence file does not exist: {relative}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Statistics {field} has no header.")
        rows = [
            {str(key): "" if value is None else str(value).strip() for key, value in row.items()}
            for row in reader
        ]
    if not rows:
        raise ValueError(f"Statistics {field} contains no evidence rows.")
    return rows


def _reported(value: Any) -> bool:
    return str(value).strip().lower() not in {"", "nan", "none", "null"}


def _has_complete_interval(rows: list[dict[str, str]]) -> bool:
    interval_pairs = (("ci_lower", "ci_upper"), ("odds_ratio_ci_lower", "odds_ratio_ci_upper"))
    return any(
        _reported(row.get(lower)) and _reported(row.get(upper))
        for row in rows for lower, upper in interval_pairs
    )


def _markdown_evidence_table(
    rows: list[dict[str, str]],
    preferred_columns: tuple[str, ...],
    *,
    header_labels: Mapping[str, str] | None = None,
) -> str:
    """Render every evidence row while keeping the registered numeric fields."""
    columns = [col for col in preferred_columns if any(_reported(row.get(col)) for row in rows)]
    if not columns:
        raise ValueError("Statistics evidence has no reportable registered fields.")

    def cell(value: Any) -> str:
        text = str(value).strip() if _reported(value) else "—"
        return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    headers = [header_labels.get(col, col) if header_labels else col for col in columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines.extend("| " + " | ".join(cell(row.get(col, "")) for col in columns) + " |" for row in rows)
    return "\n".join(lines)


def _statistics_paper_evidence(
    *,
    project: Path,
    question: dict[str, Any],
    source_experiment: str,
    multiple_testing_required: bool,
    inferential_p_value_required: bool = True,
) -> dict[str, Any]:
    """Load and gate the registered coefficient, hypothesis, and effect evidence."""
    coefficients = _statistics_csv_rows(
        project=project, question=question, field="coefficients_file", source_experiment=source_experiment
    )
    hypotheses = _statistics_csv_rows(
        project=project, question=question, field="hypothesis_results_file", source_experiment=source_experiment
    )
    effects = _statistics_csv_rows(
        project=project, question=question, field="effect_sizes_file", source_experiment=source_experiment
    )
    if not any(_reported(row.get("estimate")) for row in coefficients):
        raise ValueError("Statistics paper completeness gate requires a coefficient or group-estimate value.")
    if inferential_p_value_required and not any(_reported(row.get("p_value")) for row in hypotheses):
        raise ValueError("Statistics paper completeness gate requires an actual p-value.")
    if not any(_reported(row.get("estimate")) for row in effects):
        raise ValueError("Statistics paper completeness gate requires an actual effect size.")
    if not _has_complete_interval([*coefficients, *hypotheses, *effects]):
        raise ValueError("Statistics paper completeness gate requires a complete confidence interval.")
    adjusted_count = sum(_reported(row.get("adjusted_p_value")) for row in hypotheses)
    if multiple_testing_required and adjusted_count == 0:
        raise ValueError(
            "Statistics paper completeness gate requires adjusted p-values for the registered multiple-testing family."
        )
    return {
        "coefficients": coefficients,
        "hypotheses": hypotheses,
        "effects": effects,
        "adjusted_p_value_count": adjusted_count,
    }


def render_statistics_fragments(
    *,
    manifest_path: Path,
    question_id: str,
    output_directory: Path,
    review_directory: Path,
    warnings_path: Path,
    synthetic: bool = False,
    language: str = "zh",
    contest: str | None = None,
) -> list[Path]:
    """Render seven grounded statistics fragments and a strict review."""
    manifest = _paper_manifest(manifest_path, question_id)
    question = _statistics_question(manifest, question_id)
    lang = resolve_render_language(language, contest=contest, question=question, manifest=manifest)
    source = str(question["source_experiment"])
    primary = question.get("primary_results")
    validation = question.get("validation")
    robustness = question.get("robustness")
    if not isinstance(primary, dict) or not isinstance(validation, dict):
        raise ValueError("Statistics rendering requires primary_results and validation.")
    if not isinstance(robustness, dict):
        raise ValueError("Statistics rendering requires robustness evidence.")
    if validation.get("status") != "passed":
        raise ValueError("Statistics paper rendering requires validation.status='passed'.")
    gates = validation.get("gates")
    if not isinstance(gates, dict) or set(gates) != STATISTICS_VALIDATION_GATES:
        raise ValueError("Statistics paper rendering requires the complete registered validation gate set.")
    failed_gates = sorted(name for name, passed in gates.items() if passed is not True)
    if failed_gates:
        raise ValueError("Failed statistics validation gate(s) block paper rendering: " + ", ".join(failed_gates))
    if not isinstance(validation.get("details"), dict):
        raise ValueError("Statistics paper rendering requires validation.details.")
    validation_details = validation["details"]
    snapshot_relative = question.get("warning_snapshot_file")
    if not isinstance(snapshot_relative, str) or not snapshot_relative:
        raise ValueError("Statistics result lacks warning_snapshot_file.")
    project = manifest_path.resolve().parent.parent
    if warnings_path.resolve() != (project / snapshot_relative).resolve():
        raise ValueError("Statistics warning snapshot path does not match the result manifest.")
    try:
        snapshot = json.loads(warnings_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Statistics warning snapshot contains invalid JSON.") from exc
    records = snapshot.get("warnings") if isinstance(snapshot, dict) else None
    if not isinstance(records, list):
        raise ValueError("Statistics warning snapshot has an invalid root contract.")
    if any(
        not isinstance(item, dict) or item.get("experiment_id") != source or item.get("question_id") != question_id
        for item in records
    ):
        raise ValueError("Statistics warning snapshot contains another experiment or question.")
    unresolved = [item for item in records if isinstance(item, dict) and item.get("resolved") is not True]
    if any(item.get("severity") == "high" for item in unresolved):
        raise ValueError("Unresolved high warnings block statistics paper rendering.")
    paper_evidence = _statistics_paper_evidence(
        project=project,
        question=question,
        source_experiment=source,
        multiple_testing_required=bool(validation_details.get("multiple_testing_required")),
        inferential_p_value_required=(primary.get("conclusion_level") != "descriptive"),
    )
    headers = STATISTICS_HEADER_LABELS_EN if lang == "en" else None
    coefficient_table = _markdown_evidence_table(
        paper_evidence["coefficients"],
        ("term", "group", "estimate", "standard_error", "statistic", "p_value", "adjusted_p_value",
         "ci_lower", "ci_upper", "odds_ratio", "odds_ratio_ci_lower", "odds_ratio_ci_upper", "source_model"),
        header_labels=headers,
    )
    hypothesis_table = _markdown_evidence_table(
        paper_evidence["hypotheses"],
        ("hypothesis_id", "evidence_id", "test", "term", "method_role", "prespecified", "statistic",
         "estimate", "effect_size", "p_value", "adjusted_p_value", "rejected", "ci_lower", "ci_upper",
         "multiple_testing_method", "ci_adjustment"),
        header_labels=headers,
    )
    effect_table = _markdown_evidence_table(
        paper_evidence["effects"],
        ("effect", "term", "estimate", "ci_lower", "ci_upper", "source_model", "interpretation"),
        header_labels=headers,
    )

    output_directory.mkdir(parents=True, exist_ok=True)
    review_directory.mkdir(parents=True, exist_ok=True)
    files = {
        "data": output_directory / f"{question_id}-statistics-data.md",
        "descriptive": output_directory / f"{question_id}-statistics-descriptive.md",
        "method": output_directory / f"{question_id}-statistics-method.md",
        "results": output_directory / f"{question_id}-statistics-results.md",
        "diagnostics": output_directory / f"{question_id}-statistics-diagnostics.md",
        "robustness": output_directory / f"{question_id}-statistics-robustness.md",
        "limitations": output_directory / f"{question_id}-statistics-limitations.md",
        "review": review_directory / f"{question_id}-statistics-review.md",
    }
    if lang == "en":
        section_map = build_statistics_en(
            question=question, source=source, primary=primary, validation=validation,
            validation_details=validation_details, robustness=robustness, unresolved=unresolved,
            coefficient_table=coefficient_table, hypothesis_table=hypothesis_table,
            effect_table=effect_table, adjusted_p_value_count=paper_evidence["adjusted_p_value_count"],
            scope_qualifier=_english_scope_prefix(question),
        )
        marker = (
            "\n\n> Engineering verification on synthetic test data; do not extrapolate as empirical contest performance."
            if synthetic else ""
        )
    else:
        section_map = build_statistics_zh(
            question=question, source=source, primary=primary, validation=validation,
            validation_details=validation_details, robustness=robustness, unresolved=unresolved,
            coefficient_table=coefficient_table, hypothesis_table=hypothesis_table,
            effect_table=effect_table, adjusted_p_value_count=paper_evidence["adjusted_p_value_count"],
        )
        marker = "\n\n> 基于合成测试数据的工程验证结果；不得外推为真实赛题表现。" if synthetic else ""
    trace = f"\n\n<!-- source_experiment: {source} -->"
    _assert_result_fragment(question, section_map["results"], language=lang)
    paths: list[Path] = []
    for key, path in files.items():
        path.write_text(section_map[key].rstrip() + marker + trace + "\n", encoding="utf-8")
        paths.append(path)
    return paths
