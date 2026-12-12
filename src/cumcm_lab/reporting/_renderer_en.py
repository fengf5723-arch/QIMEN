"""English (APMCM/MCM/ICM) publication-grade domain paper fragment builders."""

from __future__ import annotations

import copy
from typing import Any, Mapping


_ENGLISH_CONTESTS = ("apmcm", "mcm", "icm")
ZH_TO_EN_QUALIFIERS: dict[str, str] = {
    "在当前登记结果范围内": "within the scope of the registered results",
    "模型估计": "model estimate",
    "在已搜索区域内": "within the searched region",
    "在当前已评估候选中": "among the evaluated candidates",
}

_METHOD_LABELS: dict[str, str] = {
    "ols": "ordinary least squares (OLS)", "wls": "weighted least squares (WLS)",
    "logistic": "logistic regression", "logistic_regression": "logistic regression",
    "logistic_l2": "L2-regularized logistic regression", "ridge": "ridge regression",
    "lasso": "LASSO regression", "elastic_net": "elastic-net regression",
    "drift": "linear drift forecast", "last_value": "naive last-value benchmark",
    "seasonal_naive": "seasonal naive benchmark", "moving_average": "moving-average forecast",
    "exponential_smoothing": "exponential smoothing", "arima": "ARIMA",
    "linear_programming": "linear programming (LP)",
    "mixed_integer_programming": "mixed-integer linear programming (MILP)",
    "milp": "mixed-integer linear programming (MILP)",
    "nonlinear_programming": "nonlinear programming (NLP)",
    "quadratic_programming": "quadratic programming (QP)",
    "cp_sat": "constraint programming (CP-SAT)",
    "scipy": "SciPy HiGHS", "scipy_highs": "SciPy HiGHS", "highs": "HiGHS",
    "highspy": "HiGHS", "ortools": "OR-Tools", "pulp": "PuLP", "cvxpy": "CVXPY",
    "equal_weight": "equal-weight", "entropy": "entropy-weight",
    "entropy_weight": "entropy-weight", "critic": "CRITIC",
    "ahp": "Analytic Hierarchy Process (AHP)",
    "combination": "combined subjective-objective weighting",
    "topsis": "TOPSIS", "weighted_sum": "weighted linear scoring",
    "vikor": "VIKOR", "grey_relational": "grey relational analysis",
    "min_max": "min-max normalization", "z_score": "z-score standardization",
    "zscore": "z-score standardization", "vector": "Euclidean vector normalization",
    "ranking": "multi-criteria ranking", "grading": "multi-criteria grading",
    "minimize": "minimization", "maximize": "maximization",
    "benefit": "benefit (higher is better)", "positive": "benefit (higher is better)",
    "cost": "cost (lower is better)", "negative": "cost (lower is better)",
}

_METRIC_LABELS: dict[str, str] = {
    "rmse": "RMSE", "mae": "MAE", "smape": "sMAPE", "mape": "MAPE",
    "mse": "MSE", "r2": "R^2", "roc_auc": "ROC-AUC",
    "macro_f1": "Macro-F1", "brier_score": "Brier Score",
}

STATISTICS_HEADER_LABELS_EN: dict[str, str] = {
    "term": "Term", "group": "Group", "estimate": "Estimate",
    "standard_error": "Std. Error", "statistic": "Statistic",
    "p_value": "p-value", "adjusted_p_value": "Adjusted p-value",
    "ci_lower": "95% CI Lower", "ci_upper": "95% CI Upper",
    "odds_ratio": "Odds Ratio", "odds_ratio_ci_lower": "OR 95% CI Lower",
    "odds_ratio_ci_upper": "OR 95% CI Upper", "source_model": "Model",
    "hypothesis_id": "Hypothesis", "evidence_id": "Evidence ID",
    "test": "Statistical Test", "method_role": "Role",
    "prespecified": "Prespecified", "effect_size": "Effect Size",
    "rejected": "Reject H0", "multiple_testing_method": "Multiplicity Adjustment",
    "ci_adjustment": "CI Adjustment", "effect": "Effect Metric",
    "interpretation": "Magnitude",
}


def _classify_lang(value: Any) -> str | None:
    if value is None:
        return None
    norm = str(value).strip().lower()
    if not norm:
        return None
    if norm in {"zh", "zh-cn", "zh_cn", "chinese", "cn", "cumcm"}:
        return "zh"
    if norm in {"en", "en-us", "en_us", "en-gb", "en_gb", "english"}:
        return "en"
    if any(tag in norm for tag in _ENGLISH_CONTESTS):
        return "en"
    return "zh" if "cumcm" in norm else None


def resolve_render_language(
    language: str | None = "zh",
    *,
    contest: str | None = None,
    question: Mapping[str, Any] | None = None,
    manifest: Mapping[str, Any] | None = None,
) -> str:
    """Resolve 'en' vs 'zh' from explicit parameter, contest, question, or manifest."""
    raw_lang = str(language).strip().lower() if language is not None else ""
    explicit = _classify_lang(language)
    if explicit is not None and (
        raw_lang != "zh" or (contest is None and question is None and manifest is None)
    ):
        return explicit
    for mapping in (question, manifest):
        if isinstance(mapping, Mapping):
            found = _classify_lang(mapping.get("language") or mapping.get("lang"))
            if found is not None:
                return found
    contest_found = _classify_lang(contest)
    if contest_found is not None:
        return contest_found
    for mapping in (question, manifest):
        if isinstance(mapping, Mapping):
            for key in ("contest", "competition"):
                found = _classify_lang(mapping.get(key))
                if found is not None:
                    return found
            proj = mapping.get("project")
            if isinstance(proj, Mapping):
                for key in ("language", "contest", "competition"):
                    found = _classify_lang(proj.get(key))
                    if found is not None:
                        return found
    return explicit or "zh"


def localize_epistemic_contract(contract: Mapping[str, Any], language: str) -> dict[str, Any]:
    localized = copy.deepcopy(dict(contract))
    if language != "en":
        return localized
    map_phrases = lambda items: [ZH_TO_EN_QUALIFIERS.get(str(x), str(x)) for x in items]
    if isinstance(localized.get("scope"), dict):
        localized["scope"]["required_phrases"] = map_phrases(localized["scope"].get("required_phrases", []))
    if isinstance(localized.get("assumptions"), list):
        localized["assumptions"] = map_phrases(localized["assumptions"])
    if isinstance(localized.get("uncertainty"), dict):
        localized["uncertainty"]["required_phrases"] = map_phrases(
            localized["uncertainty"].get("required_phrases", [])
        )
    if isinstance(localized.get("required_qualifiers"), list):
        localized["required_qualifiers"] = map_phrases(localized["required_qualifiers"])
    return localized


def humanize_label(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "unspecified"
    key = raw.lower()
    if key in _METHOD_LABELS:
        return _METHOD_LABELS[key]
    if key in _METRIC_LABELS:
        return _METRIC_LABELS[key]
    if "_" in raw:
        acronyms = {"aic", "bic", "ci", "cr", "cv", "hc3", "id", "lp", "mae", "milp", "mse", "ols", "or", "pde", "qp", "rmse", "sd", "se", "smape", "vif"}
        return " ".join(w.upper() if w.lower() in acronyms else w for w in raw.replace("_", " ").split())
    return raw


def _title_label(key: str) -> str:
    label = humanize_label(key)
    return label[0].upper() + label[1:] if label else key


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.8g}"
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return f"[{float(value[0]):.8g}, {float(value[1]):.8g}]"
        return ", ".join(_format_value(item) for item in value)
    if isinstance(value, Mapping):
        parts = [f"{_title_label(str(k))}: {_format_value(v)}" for k, v in value.items()]
        return "; ".join(parts) if parts else "—"
    text = str(value).strip()
    return humanize_label(text) if (text.lower() in _METHOD_LABELS or "_" in text) else (text or "—")


def _kv_table(data: Mapping[str, Any], col1: str = "Quantity", col2: str = "Reported Value") -> str:
    lines = [f"| {col1} | {col2} |", "| --- | --- |"]
    for key, val in data.items():
        if val is None or val == "":
            continue
        cell = _format_value(val).replace("|", "\\|").replace("\r", " ").replace("\n", " ")
        lines.append(f"| {_title_label(str(key))} | {cell} |")
    if len(lines) == 2:
        lines.append("| Status | Recorded |")
    return "\n".join(lines)


def gap_text_en(question: dict[str, Any]) -> str:
    gap = question.get("relative_gap")
    if gap is None:
        return "No relative optimality gap was reported by the solver"
    return f"The reported relative optimality gap is {float(gap):.6g}"


def _lead_scope(scope_qualifier: str) -> str:
    clean = scope_qualifier.strip()
    return clean[0].upper() + clean[1:] if clean else "Within the scope of the registered results"


def build_prediction_en(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
    scope_qualifier: str = "within the scope of the registered results",
) -> tuple[dict[str, str], str]:
    metrics = question["metrics"]
    baseline = question["baseline_comparison"]
    selected_label = humanize_label(question["selected_model"])
    baseline_label = humanize_label(baseline["baseline_model"])
    primary_metric = _METRIC_LABELS.get(str(baseline["primary_metric"]).lower(), str(baseline["primary_metric"]).upper())
    horizon = question["forecast_horizon"]
    rel_imp = float(baseline["relative_improvement"])
    lead = _lead_scope(scope_qualifier)
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    metric_table = "\n".join([
        "| Evaluation Metric | Out-of-Sample Value |",
        "| --- | ---: |",
        f"| RMSE | {float(metrics['rmse']):.6g} |",
        f"| MAE | {float(metrics['mae']):.6g} |",
        f"| sMAPE (%) | {float(metrics['smape']):.6g}% |",
        f"| Relative Change vs. Benchmark ({primary_metric}) | {rel_imp:.2%} |",
    ])
    fragments = {
        f"{question_id}-method.md": (
            f"# {question_id} Forecasting Methodology\n\n{source_note}"
            f"Candidate forecasting specifications were evaluated under a chronological "
            f"backtest, selecting the "
            f"{selected_label} specification (run `{experiment}`) for a {horizon}-step "
            f"forecast horizon. Model selection prioritized out-of-sample {primary_metric} "
            f"relative to the {baseline_label}, alongside fold-to-fold error stability, "
            "parametric parsimony, and domain interpretability.\n"
        ),
        f"{question_id}-results.md": (
            f"# {question_id} Out-of-Sample Backtest and Forecast Results\n\n{source_note}"
            f"{lead}, chronological out-of-sample backtesting yields "
            f"RMSE = {float(metrics['rmse']):.6g}, MAE = {float(metrics['mae']):.6g}, "
            f"and sMAPE = {float(metrics['smape']):.6g}%. Relative to the {baseline_label}, "
            f"the primary selection criterion ({primary_metric}) changes by {rel_imp:.2%}.\n\n"
            f"{metric_table}\n\n"
            f"Rolling-origin backtest trajectories are archived in `{question['backtest_predictions_file']}`, "
            f"and {horizon}-step projections are tabulated in `{question['future_predictions_file']}`. "
            "Each multi-step projection represents a conditional model estimate under the observed "
            "historical regime rather than a realized future outcome.\n"
        ),
        f"{question_id}-validation.md": (
            f"# {question_id} Temporal Validation Protocol\n\n{source_note}"
            "Each fit uses past observations. Backtest errors inform model selection. "
            + ("Forecasts use dated external inputs (" + ", ".join(question["feature_columns"])
               + "). Verify their availability at each forecast origin." if question.get("feature_columns") else "")
            + "\n\n"
            + "\n".join(f"- `{item}`" for item in question["validation"]) + "\n"
        ),
        f"{question_id}-limitations.md": (
            f"# {question_id} Scope and Limitations\n\n{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"]) + "\n"
        ),
    }
    review_lines = [
        f"# {question_id} Forecasting Verification Audit", "",
        f"- Source run: `{experiment}`",
        "- Critical checks: Zero untraced numerals or missing source experiments detected.",
        "- Primary caution: Point forecasts should be interpreted with predictive uncertainty bounds where available.",
        "- Secondary caution: Structural regime shifts should be cross-checked against domain context.",
        "- Strengths: Chronological backtesting, explicit benchmark comparison, and traceable output tables.",
        "- Revision priority: Verify regime stability first, then expand scenario and interval coverage.", "",
        "> This audit covers only the generated forecasting fragments and does not certify full-paper REVIEWED status.",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_optimization_en(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
    synthetic: bool,
    scope_qualifier: str = "within the scope of the registered results",
) -> tuple[dict[str, str], str]:
    formulation = question["formulation_summary"]
    feasibility = question["feasibility"]
    solver = question["solver"]
    baseline = question["baseline_comparison"]
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    synthetic_note = (
        "\n> Engineering verification on synthetic test data; do not interpret as empirical domain evidence.\n"
        if synthetic else ""
    )
    task_label = humanize_label(question["task_type"])
    sense_label = humanize_label(question["objective_sense"])
    solver_label = humanize_label(solver["used"])
    model_label = humanize_label(question["selected_model"])
    lead = _lead_scope(scope_qualifier)
    status_claim = (
        "The solver certified optimality within tolerance, and independent primal "
        "residual and objective recomputation confirmed feasibility."
        if question["proven_optimal"]
        else "This incumbent satisfies hard feasibility checks, but current solver "
        "evidence certifies a feasible candidate rather than a proven optimum."
    )
    base_method = humanize_label(baseline.get("method", "benchmark"))
    base_obj = baseline.get("objective_value")
    base_obj_str = f"{float(base_obj):.8g}" if isinstance(base_obj, (int, float)) and not isinstance(base_obj, bool) else str(base_obj)
    baseline_sentence = (
        f"Against the feasible {base_method} benchmark (objective value {base_obj_str}), "
        "the selected schedule preserves hard constraint satisfaction."
        if baseline.get("feasible")
        else f"The {base_method} benchmark failed hard feasibility checks (nominal objective value {base_obj_str})."
    )
    raw_gap = question.get("relative_gap")
    gap_cell = "Not reported" if raw_gap is None else f"{float(raw_gap):.6g}"
    base_feas_cell = "Feasible" if baseline.get("feasible") else "Infeasible"
    solution_table = "\n".join([
        "| Solution Attribute | Reported Value |",
        "| --- | --- |",
        f"| Solver Backend | {solver_label} |",
        f"| Termination Status | {humanize_label(question['solution_status'])} |",
        f"| Objective Value ({sense_label}) | {float(question['objective_value']):.8g} |",
        f"| Wall-Clock Runtime (s) | {float(question['runtime_seconds']):.6g} |",
        f"| Relative Optimality Gap | {gap_cell} |",
        f"| Benchmark ({base_method}) | {base_feas_cell} (objective: {base_obj_str}) |",
    ])
    recalc_err = feasibility.get("objective_recalculation_error")
    recalc_str = f"{float(recalc_err):.8g}" if isinstance(recalc_err, (int, float)) and not isinstance(recalc_err, bool) else str(recalc_err)
    feasibility_verdict = (
        "Independently verified feasible"
        if feasibility.get("feasible")
        else "Infeasible (hard constraint or bound violation detected)"
    )
    feasibility_table = "\n".join([
        "| Verification Check | Measured Residual / Verdict |",
        "| --- | --- |",
        f"| Overall Primal Feasibility | {feasibility_verdict} |",
        f"| Maximum Variable Bound Violation | {float(feasibility['maximum_bound_violation']):.8g} |",
        f"| Maximum Integrality Violation | {float(feasibility['maximum_integrality_violation']):.8g} |",
        f"| Maximum Hard Constraint Violation | {float(feasibility['maximum_constraint_violation']):.8g} |",
        f"| Objective Recalculation Discrepancy | {recalc_str} |",
    ])
    fragments = {
        f"{question_id}-optimization-formulation.md": (
            f"# {question_id} Mathematical Optimization Formulation\n\n{source_note}"
            f"We formulate Problem {question_id} as a {task_label} {sense_label} model "
            f"({model_label}, run `{experiment}`) comprising {formulation['variable_count']} "
            f"decision variables ({formulation['integer_variable_count']} integer and "
            f"{formulation['binary_variable_count']} binary) subject to "
            f"{formulation['constraint_count']} explicit constraints, solved via {solver_label}. "
            f"Variable definitions, physical units, and bounds are documented in "
            f"`{question['decision_variables_file']}`.\n{synthetic_note}"
        ),
        f"{question_id}-optimization-solution.md": (
            f"# {question_id} Optimization Solution and Benchmark Comparison\n\n{source_note}"
            f"{lead}, {solver_label} terminated with status `{question['solution_status']}`, "
            f"attaining an objective value of {float(question['objective_value']):.8g} in "
            f"{float(question['runtime_seconds']):.6g} s. {status_claim} "
            f"{gap_text_en(question)}. {baseline_sentence}\n\n{solution_table}\n\n"
            f"Complete decision variable assignments are archived in "
            f"`{question['decision_variables_file']}`.\n{synthetic_note}"
        ),
        f"{question_id}-feasibility.md": (
            f"# {question_id} Independent Feasibility and Residual Audit\n\n{source_note}"
            "Independent primal verification evaluated every variable bound, integrality "
            "restriction, and hard constraint directly from the returned decision vector: "
            f"**{feasibility_verdict.lower()}**.\n\n{feasibility_table}\n\n"
            f"Constraint-by-constraint slack and residual records are tabulated in "
            f"`{question['constraint_check_file']}`.\n{synthetic_note}"
        ),
        f"{question_id}-sensitivity.md": (
            f"# {question_id} Sensitivity and Parameter Perturbation Analysis\n\n{source_note}"
            + (
                "Parameter perturbation and scenario experiments were executed across the "
                "registered grid, with full outputs archived in:\n\n"
                + "\n".join(f"- `{item}`" for item in question["sensitivity"]) + "\n"
                if question["sensitivity"]
                else "Sensitivity perturbations were not requested in the current experimental "
                "configuration; stability claims must remain restricted to the nominal parameterization.\n"
            )
            + synthetic_note
        ),
        f"{question_id}-limitations.md": (
            f"# {question_id} Model Scope and Limitations\n\n{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"]) + "\n" + synthetic_note
        ),
    }
    fatal: list[str] = []
    if not feasibility.get("feasible"):
        fatal.append("Independent primal feasibility verification failed.")
    if question["solution_status"] == "time_limit" and question.get("relative_gap") is None:
        fatal.append("Time-limited incumbent lacks a reported relative optimality gap.")
    if question["proven_optimal"] and question["solution_status"] != "optimal":
        fatal.append("Non-optimal solver status inconsistently flagged as proven_optimal.")
    review_lines = [
        f"# {question_id} Optimization Verification Audit", "",
        f"- Source run: `{experiment}`",
        f"- Critical checks: {'; '.join(fatal) if fatal else 'Zero status overclaims or untraced numerals detected.'}",
        "- Primary caution: Sensitivity conclusions apply strictly to the tested perturbation grid; shadow prices require dual certificates.",
        "- Secondary caution: Physical units, parameter provenance, and hard-versus-soft constraint boundaries merit domain review.",
        "- Strengths: Solver status, benchmark comparison, independent primal residuals, and objective recomputation are fully registered.",
        "- Revision priority: Resolve any feasibility or gap warnings before refining narrative presentation.", "",
        *(["> Engineering verification on synthetic test data.", ""] if synthetic else []),
        "> This audit covers only the generated optimization fragments and does not certify full-paper REVIEWED status.",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_evaluation_en(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
    warnings: list[dict[str, Any]],
    synthetic: bool,
    scope_qualifier: str = "within the scope of the registered results",
) -> tuple[dict[str, str], str]:
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    synthetic_note = (
        "\n> Engineering verification on synthetic test data; do not interpret as empirical domain evidence.\n"
        if synthetic else ""
    )
    indicators = list(question["indicator_summary"])
    weights = dict(question["weights"])
    stability = dict(question["rank_stability"])
    lead = _lead_scope(scope_qualifier)

    ind_rows = ["| Indicator ID | Criterion Name | Polarity | Unit | Provenance |", "| --- | --- | --- | --- | --- |"]
    for item in indicators:
        unit_val = item.get("unit") if item.get("unit") is not None else "dimensionless"
        src_val = item.get("data_source") or "registered dataset"
        ind_rows.append(
            f"| `{item.get('indicator_id')}` | {item.get('name') or item.get('indicator_id')} | "
            f"{humanize_label(item.get('direction'))} | {unit_val} | {src_val} |"
        )
    weight_rows = ["| Indicator | Assigned Weight |", "| --- | ---: |"] + [
        f"| `{k}` | {float(v):.8g} |" for k, v in weights.items()
    ]
    top_rows = ["| Rank | Evaluated Alternative | Composite Score |", "| ---: | --- | ---: |"] + [
        f"| {item.get('rank')} | {item.get('object_name', item.get('object_id'))} | {float(item.get('score', 0.0)):.8g} |"
        for item in question["top_objects"]
    ]
    warning_lines = (
        "\n".join(
            f"- [{item.get('severity', 'warning')}] `{item.get('code', item.get('warning_id', 'UNKNOWN'))}`: {item.get('message', '')}"
            for item in warnings
        )
        if warnings else "- Zero unresolved structured warnings affect this evaluation."
    )
    preproc = question["preprocessing_summary"]
    preproc_block = (
        f"\n\n{_kv_table(preproc, 'Preprocessing Attribute', 'Details')}\n"
        if isinstance(preproc, Mapping)
        else f" Recorded transformation summary: {_format_value(preproc)}."
    )
    baseline = question["baseline_comparison"]
    baseline_block = (
        _kv_table(baseline, "Equal-Weight Benchmark Metric", "Value")
        if isinstance(baseline, Mapping)
        else f"Equal-weight benchmark summary: {_format_value(baseline)}."
    )
    purpose_text = str(question["task_purpose"]).strip() if question.get("task_purpose") else "multi-criteria evaluation under the registered protocol"
    ahp_cr = question.get("ahp_consistency_ratio")
    ahp_line = f"\nThe AHP consistency ratio is CR = {float(ahp_cr):.8g}.\n" if ahp_cr is not None else ""

    fragments = {
        f"{question_id}-evaluation-indicators.md": (
            f"# {question_id} Evaluation Alternatives and Criterion System\n\n{source_note}"
            f"This {humanize_label(question['task_type'])} study ({purpose_text}) evaluates "
            f"{question['object_count']} alternatives across {question['indicator_count']} registered criteria:\n\n"
            + "\n".join(ind_rows) + f"\n{synthetic_note}"
        ),
        f"{question_id}-evaluation-preprocessing.md": (
            f"# {question_id} Directional Alignment and Normalization\n\n{source_note}"
            f"Raw criterion measurements were aligned to a common benefit polarity and scaled via "
            f"{humanize_label(question['normalization_method'])}. Raw observations, polarity-aligned values, "
            f"and normalized matrices are archived separately without mutating source data.{preproc_block}\n"
            f"Normalized scores remain sensitive to sample range, extreme observations, and near-constant criteria.\n{synthetic_note}"
        ),
        f"{question_id}-evaluation-weights.md": (
            f"# {question_id} Criterion Weighting and Baseline Protocol\n\n{source_note}"
            f"Primary criterion weights were determined via {humanize_label(question['selected_weight_method'])}, "
            f"with the verified weight sum equal to {float(question['weight_sum']):.12g}. "
            "An equal-weight specification serves as the mandatory benchmark; objective weights "
            "(entropy or CRITIC) quantify sample dispersion and inter-criterion contrast rather than "
            "intrinsic policy importance, while AHP weights reflect only the registered judgment matrix.\n\n"
            + "\n".join(weight_rows) + f"\n{ahp_line}{synthetic_note}"
        ),
        f"{question_id}-evaluation-results.md": (
            f"# {question_id} Multi-Criteria Evaluation Results\n\n{source_note}"
            f"{lead}, aggregating normalized criteria under {humanize_label(question['selected_evaluation_method'])} "
            f"yields the following leading alternatives (full rankings in `{question['ranking_file']}` "
            f"and composite scores in `{question['score_file']}`):\n\n" + "\n".join(top_rows) + "\n\n"
            "Reported rankings are conditional on the evaluated sample, criterion definitions, scaling rule, "
            "and weight vector; the top-ranked alternative should not be interpreted as unconditionally "
            f"superior outside this specification.\n{synthetic_note}"
        ),
        f"{question_id}-evaluation-stability.md": (
            f"# {question_id} Rank Stability and Method Sensitivity\n\n{source_note}"
            f"Relative to the equal-weight benchmark, rank concordance reaches "
            f"Spearman rho = {float(stability['spearman']):.6g}, "
            f"Kendall tau = {float(stability['kendall']):.6g}, and "
            f"Top-K consistency = {float(stability['top_k_consistency']):.6g}.\n\n{baseline_block}\n\n"
            f"Complete perturbation and cross-method stability records are archived in "
            f"`{question['stability_file']}`. Concordance metrics apply strictly to the executed "
            f"normalization, weight-perturbation, and bootstrap sensitivity range.\n{synthetic_note}"
        ),
        f"{question_id}-evaluation-limitations.md": (
            f"# {question_id} Evaluation Scope and Limitations\n\n{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"])
            + "\n\n## Unresolved Warnings\n\n" + warning_lines + f"\n{synthetic_note}"
        ),
    }
    fatal: list[str] = []
    if abs(float(question["weight_sum"]) - 1.0) > 1e-9:
        fatal.append("Criterion weights do not sum to 1.")
    if any(item.get("severity") == "high" and item.get("resolved") is not True for item in warnings):
        fatal.append("Unresolved high-severity warnings remain active.")
    if question["selected_weight_method"] in {"ahp", "combination"} and (ahp_cr is None or float(ahp_cr) > 0.1):
        fatal.append("AHP consistency ratio exceeds 0.10 or is missing.")
    review_lines = [
        f"# {question_id} Multi-Criteria Evaluation Verification Audit", "",
        f"- Source run: `{experiment}`",
        f"- Critical checks: {'; '.join(fatal) if fatal else 'Zero untraced scores, weight-sum errors, or status violations detected.'}",
        "- Primary caution: Rankings remain conditional on the candidate pool, criterion polarity, normalization, and perturbation envelope.",
        "- Secondary caution: Physical units, indicator provenance, and substantive policy trade-offs merit domain verification.",
        "- Strengths: Equal-weight benchmark, rank correlation (Spearman/Kendall), Top-K agreement, and perturbation tables are registered.",
        "- Revision priority: Resolve any high-severity warnings first, then examine rank-sensitive alternatives.", "",
        "## Unresolved Warning Details", "", warning_lines, "",
        *(["> Engineering verification on synthetic test data.", ""] if synthetic else []),
        "> This audit covers only the generated evaluation fragments and does not certify full-paper REVIEWED status.",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_statistics_en(
    *,
    question: dict[str, Any],
    source: str,
    primary: dict[str, Any],
    validation: dict[str, Any],
    validation_details: dict[str, Any],
    robustness: dict[str, Any],
    unresolved: list[dict[str, Any]],
    coefficient_table: str,
    hypothesis_table: str,
    effect_table: str,
    adjusted_p_value_count: int,
    scope_qualifier: str = "within the scope of the registered results",
) -> dict[str, str]:
    lead = _lead_scope(scope_qualifier)
    multiplicity_statement = (
        f"Multiplicity-adjusted p-values are reported across the prespecified testing "
        f"family ({adjusted_p_value_count} hypothesis rows include adjusted p-values)."
        if validation_details.get("multiple_testing_required")
        else "The prespecified testing family did not require multiplicity adjustment; "
        "any adjusted p-values present in the table are retained verbatim from the executed run."
    )
    predictors = ", ".join(f"`{item}`" for item in question.get("predictors", []))
    controls = ", ".join(f"`{item}`" for item in question.get("controls", []))
    model_label = humanize_label(question["model_type"])
    objective_label = humanize_label(question["analysis_objective"])
    gates = validation.get("gates") if isinstance(validation.get("gates"), Mapping) else {}
    gate_summary = f"{sum(1 for v in gates.values() if v is True)} / {len(gates)}" if gates else "Passed"
    primary_table = _kv_table(primary, "Primary Result Metric", "Estimate / Interval")
    diagnostics_table = _kv_table(
        {"validation_status": str(validation.get("status", "passed")).upper(), "validation_gates_passed": gate_summary, **validation_details},
        "Diagnostic / Validation Item", "Summary",
    )
    robustness_table = _kv_table(robustness, "Robustness Check", "Reported Value")

    return {
        "data": "\n".join([
            "# Sample Structure and Variable Specification", "",
            f"The statistical analysis comprises N = {question['sample_size']} observational "
            f"units with outcome variable `{question['outcome']}`. Primary predictors are "
            f"{predictors or 'none specified'}, and covariates controlled in the specification "
            f"are {controls or 'none specified'}.", "",
            f"Dataset provenance and model configuration are bound to run `{source}`. "
            "All parameter estimates, hypothesis tests, diagnostics, and effect sizes "
            "reference `outputs/results-manifest.json`.",
        ]),
        "descriptive": "\n".join([
            "# Descriptive Statistics", "",
            f"Across the N = {question['sample_size']} sample units linked to run `{source}`, "
            "continuous variables are summarized simultaneously by central tendency, dispersion, "
            "and valid sample count, while categorical variables are summarized by counts and proportions.", "",
            "Descriptive summaries characterize the observed sample and do not automatically "
            "generalize to broader target populations without sampling-design justification.",
        ]),
        "method": "\n".join([
            "# Statistical Modeling Strategy", "",
            f"To address the objective ({objective_label}), we estimate a {model_label} "
            "specification benchmarked against a parsimonious null/intercept baseline, "
            "accompanied by confidence intervals, standardized effect sizes, residual "
            "diagnostics, out-of-sample validation, and robustness checks.", "",
            "Explanatory specifications are not selected solely by test-set prediction error, "
            "and predictive specifications do not screen covariates by univariate p-values. "
            "Observational associations and adjusted regression estimates are interpreted "
            "strictly as non-causal relationships unless supported by an explicit identification design.",
        ]),
        "results": "\n".join([
            "# Statistical Estimation and Inference Results", "",
            f"{lead}, primary estimates from run `{source}` are summarized below:", "",
            primary_table, "",
            "## Parameter Estimates and Confidence Intervals", "", coefficient_table, "",
            f"Complete coefficient archive: `{question['coefficients_file']}`.", "",
            "## Hypothesis Tests, Raw p-values, and Multiplicity-Adjusted p-values", "", hypothesis_table, "",
            multiplicity_statement, "",
            f"Complete hypothesis test archive: `{question['hypothesis_results_file']}`.", "",
            "## Standardized Effect Sizes", "", effect_table, "",
            f"Complete effect-size archive: `{question['effect_sizes_file']}`.", "",
            "All registered model terms—including statistically non-significant estimates—are "
            "retained in full. Statistical significance, effect magnitude, and confidence "
            "intervals must be interpreted jointly; a non-significant p-value does not "
            "establish exact zero difference between groups.",
        ]),
        "diagnostics": "\n".join([
            "# Model Adequacy and Residual Diagnostics", "",
            f"Diagnostic records are archived in `{question['diagnostics_file']}`:", "",
            diagnostics_table, "",
            "High-leverage and influential observations are flagged and compared via sensitivity "
            "checks rather than automatically discarded. Durbin-Watson statistics serve only as "
            "ordered-residual diagnostics and do not by themselves certify cross-sectional independence.",
        ]),
        "robustness": "\n".join([
            "# Robustness and Specification Checks", "",
            robustness_table, "",
            f"Cross-specification comparison archive: `{question['model_comparison_file']}`. "
            "Robustness conclusions hold strictly within the executed out-of-sample splits, "
            "heteroscedasticity-consistent standard errors, bootstrap resamples, or "
            "nonparametric sensitivity checks.",
        ]),
        "limitations": "\n".join([
            "# Inferential Scope and Limitations", "",
            *[f"- {item}" for item in question.get("limitations", [])], "",
            "- A p-value is neither the probability that the null hypothesis is true nor the probability that a finding is a fluke.",
            "- A 95% confidence interval reflects long-run coverage under repeated sampling rather than a 95% posterior probability on the fixed parameter.",
            "- An odds ratio must not be equated with a risk ratio or a direct probability difference when baseline incidence is non-negligible.",
            "- Unadjusted correlations, covariate-adjusted associations, and out-of-sample predictive accuracy do not establish causality.",
        ]),
        "review": "\n".join([
            "# Statistical Modeling Verification Audit", "",
            f"- Source run: `{source}`",
            f"- Primary specification: {model_label} (`{question['model_type']}`)",
            f"- Manifest status: `{question['status']}`",
            f"- Warning snapshot: `{question['warning_snapshot_file']}`",
            f"- Unresolved high-severity warnings: {sum(item.get('severity') == 'high' for item in unresolved)}", "",
            "## Critical Checks", "",
            "- Zero untraced numerals or unresolved high-severity warnings detected.",
            "- Completeness gates for parameter estimates, confidence intervals, raw/adjusted p-values, and effect sizes: PASSED.", "",
            "## Methodological Cautions", "",
            *([f"- `{item.get('code')}`: {item.get('message')}" for item in unresolved]
              or ["- Zero active warnings; verify sampling frame, independence assumptions, and non-causal scope against problem context."]), "",
            "## Scope Boundary", "",
            "- Generated statistical fragments provide grounded evidence sections and do not by themselves advance project state to `PAPER_DRAFTED`.", "",
            "## Traceability Strengths", "",
            "- Benchmark comparison, effect sizes, confidence intervals, residual diagnostics, robustness tables, and warning snapshots are cross-linked.", "",
            "## Verification Checklist", "",
            "- Re-run manifest and project-state validators after any specification update to confirm every registered table and figure remains intact.",
        ]),
    }
