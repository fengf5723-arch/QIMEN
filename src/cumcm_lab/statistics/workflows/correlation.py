"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any

import numpy as np
import pandas as pd

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..correlations import correlation_matrix, correlation_test
from ..multicollinearity import diagnose_multicollinearity
from ..multiple_testing import adjust_pvalues


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _correlation_task(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    names = list(config["analysis"]["predictors"])
    numeric = (
        prepared.analysis_frame[names]
        .apply(pd.to_numeric, errors="coerce")
        .dropna()
    )
    matrix = numeric.to_numpy(dtype=float)
    methods = [
        method
        for method in ("pearson", "spearman", "kendall")
        if method in config["models"]["candidates"]
    ]
    if not methods:
        raise ValueError("No configured correlation candidate was executed.")
    alpha = float(config["hypotheses"]["alpha"])
    correction = str(config["hypotheses"]["multiple_testing"])
    family = str(config["hypotheses"]["family_id"])
    method_matrices = {
        method: correlation_matrix(
            matrix,
            names,
            method=method,
            alternative="two-sided",
            correction=correction,
            alpha=alpha,
            family_id=f"{family}:{method}",
        )
        for method in methods
    }
    configured = config["models"].get("selected")
    selected = str(configured or ("pearson" if "pearson" in methods else methods[0]))
    pair_hypotheses: dict[frozenset[str], Any] = {}
    for hypothesis in prepared.hypotheses:
        if len(hypothesis.variables) != 2:
            raise ValueError(
                f"Correlation hypothesis {hypothesis.hypothesis_id!r} must "
                "declare its two target variables."
            )
        if hypothesis.primary_test != selected:
            raise ValueError(
                f"Correlation hypothesis {hypothesis.hypothesis_id!r} "
                f"pre-specifies {hypothesis.primary_test!r}, but the selected "
                f"method is {selected!r}."
            )
        pair = frozenset(hypothesis.variables)
        if not pair.issubset(set(names)):
            raise ValueError(
                f"Correlation hypothesis {hypothesis.hypothesis_id!r} "
                "references a variable outside analysis.predictors."
            )
        if pair in pair_hypotheses:
            raise ValueError(
                "Multiple hypotheses target the same correlation pair."
            )
        pair_hypotheses[pair] = hypothesis
    coefficient_rows: list[dict[str, Any]] = []
    hypothesis_rows: list[dict[str, Any]] = []
    effect_rows: list[dict[str, Any]] = []
    pair_records: list[dict[str, Any]] = []
    for left in range(len(names)):
        for right in range(left + 1, len(names)):
            hypothesis = pair_hypotheses.get(
                frozenset((names[left], names[right]))
            )
            alternative = (
                hypothesis.alternative.value
                if hypothesis is not None
                else "two-sided"
            )
            single = correlation_test(
                matrix[:, left],
                matrix[:, right],
                method=selected,
                alternative=alternative,
                confidence=1 - alpha,
                bootstrap_iterations=int(config["validation"]["bootstrap_iterations"]),
                random_seed=int(config["validation"]["random_seed"]),
            )
            interval = single.confidence_interval
            coefficient_rows.append(
                {
                    "term": f"{names[left]}~{names[right]}",
                    "estimate": single.coefficient,
                    "standard_error": None,
                    "statistic": single.coefficient,
                    "p_value": single.p_value,
                    "ci_lower": interval.lower if interval else None,
                    "ci_upper": interval.upper if interval else None,
                    "confidence": 1 - alpha,
                    "n": single.n,
                    "source_model": selected,
                }
            )
            pair_records.append(
                {
                    "left": names[left],
                    "right": names[right],
                    "hypothesis": hypothesis,
                    "result": single,
                }
            )
            effect_rows.append(
                {
                    "effect": f"{selected}_correlation",
                    "term": f"{names[left]}~{names[right]}",
                    "estimate": single.coefficient,
                    "source_model": selected,
                    "interpretation": "association strength; not a causal effect",
                }
            )
    unexecuted = [
        hypothesis.hypothesis_id
        for pair, hypothesis in pair_hypotheses.items()
        if not any(
            pair == frozenset((record["left"], record["right"]))
            for record in pair_records
        )
    ]
    if unexecuted:
        raise ValueError(
            "Registered correlation hypotheses were not executed: "
            + ", ".join(unexecuted)
        )
    registered_indices = [
        index
        for index, record in enumerate(pair_records)
        if record["hypothesis"] is not None
    ]
    exploratory_indices = [
        index
        for index, record in enumerate(pair_records)
        if record["hypothesis"] is None
    ]
    adjustment_by_index: dict[int, dict[str, Any]] = {}
    declared_families: list[str] = []
    for role, indices, family_id in (
        ("primary", registered_indices, family),
        ("exploratory", exploratory_indices, f"{family}:exploratory"),
    ):
        if not indices:
            continue
        adjusted = adjust_pvalues(
            [float(pair_records[index]["result"].p_value) for index in indices],
            method=correction,
            alpha=alpha,
            family_id=family_id,
        )
        declared_families.append(adjusted.family_id)
        for position, index in enumerate(indices):
            adjustment_by_index[index] = {
                "adjusted_p_value": float(
                    adjusted.adjusted_p_values[position]
                ),
                "rejected": bool(adjusted.rejected[position]),
                "method": adjusted.method,
                "family_id": adjusted.family_id,
                "multiplicity_role": role,
            }
    correlation_rows: list[dict[str, Any]] = []
    for index, record in enumerate(pair_records):
        hypothesis = record["hypothesis"]
        single = record["result"]
        adjusted_evidence = adjustment_by_index[index]
        adjusted_p = float(adjusted_evidence["adjusted_p_value"])
        rejected = bool(adjusted_evidence["rejected"])
        term = f"{record['left']}~{record['right']}"
        interval = single.confidence_interval
        hypothesis_rows.append(
            {
                "hypothesis_id": (
                    hypothesis.hypothesis_id
                    if hypothesis is not None
                    else f"EXPLORATORY-CORR-{index + 1}"
                ),
                "evidence_id": (
                    hypothesis.hypothesis_id
                    if hypothesis is not None
                    else f"EXPLORATORY:{term}"
                ),
                "test": selected,
                "term": term,
                "statistic": single.coefficient,
                "p_value": single.p_value,
                "adjusted_p_value": adjusted_p,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "confidence": 1 - alpha,
                "rejected": rejected,
                "alternative": single.alternative,
                "alpha": hypothesis.alpha if hypothesis is not None else alpha,
                "family_id": adjusted_evidence["family_id"],
                "multiple_testing_method": adjusted_evidence["method"],
                "method_role": "primary" if hypothesis is not None else "exploratory",
                "multiplicity_role": adjusted_evidence["multiplicity_role"],
                "prespecified": (
                    hypothesis.prespecified if hypothesis is not None else False
                ),
                "declared_effect_size": (
                    hypothesis.effect_size if hypothesis is not None else None
                ),
            }
        )
        correlation_rows.append(
            {
                "first": record["left"],
                "second": record["right"],
                "method": selected,
                "alternative": single.alternative,
                "coefficient": single.coefficient,
                "p_value": single.p_value,
                "adjusted_p_value": adjusted_p,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "confidence": 1 - alpha,
                "rejected": rejected,
                "n": single.n,
                "multiple_testing_method": adjusted_evidence["method"],
                "family_id": adjusted_evidence["family_id"],
                "prespecified": hypothesis is not None,
                "method_role": (
                    "primary" if hypothesis is not None else "exploratory"
                ),
            }
        )
    fallback_families: list[str] = []
    fallback_methods = sorted(
        {
            str(hypothesis.fallback_test)
            for hypothesis in prepared.hypotheses
            if hypothesis.fallback_test is not None
        }
    )
    for method_offset, fallback_method in enumerate(fallback_methods, start=1):
        fallback_records: list[dict[str, Any]] = []
        for hypothesis_index, hypothesis in enumerate(prepared.hypotheses):
            if hypothesis.fallback_test != fallback_method:
                continue
            first_name, second_name = hypothesis.variables
            first_index = names.index(first_name)
            second_index = names.index(second_name)
            result = correlation_test(
                matrix[:, first_index],
                matrix[:, second_index],
                method=fallback_method,
                alternative=hypothesis.alternative.value,
                confidence=1 - alpha,
                bootstrap_iterations=int(
                    config["validation"]["bootstrap_iterations"]
                ),
                random_seed=(
                    int(config["validation"]["random_seed"])
                    + 10_000 * method_offset
                    + hypothesis_index
                ),
            )
            fallback_records.append(
                {
                    "hypothesis": hypothesis,
                    "first": first_name,
                    "second": second_name,
                    "result": result,
                }
            )
        if not fallback_records:
            continue
        fallback_adjusted = adjust_pvalues(
            [float(record["result"].p_value) for record in fallback_records],
            method=correction,
            alpha=alpha,
            family_id=f"{family}:{fallback_method}:robustness",
        )
        fallback_families.append(fallback_adjusted.family_id)
        for index, record in enumerate(fallback_records):
            hypothesis = record["hypothesis"]
            result = record["result"]
            term = f"{record['first']}~{record['second']}"
            interval = result.confidence_interval
            adjusted_p = float(fallback_adjusted.adjusted_p_values[index])
            rejected = bool(fallback_adjusted.rejected[index])
            evidence_id = (
                f"{hypothesis.hypothesis_id}:{fallback_method}"
            )
            coefficient_rows.append(
                {
                    "term": term,
                    "estimate": result.coefficient,
                    "standard_error": None,
                    "statistic": result.coefficient,
                    "p_value": result.p_value,
                    "adjusted_p_value": adjusted_p,
                    "ci_lower": interval.lower if interval else None,
                    "ci_upper": interval.upper if interval else None,
                    "confidence": 1 - alpha,
                    "n": result.n,
                    "source_model": fallback_method,
                    "method_role": "fallback",
                    "evidence_id": evidence_id,
                }
            )
            hypothesis_rows.append(
                {
                    "hypothesis_id": hypothesis.hypothesis_id,
                    "evidence_id": evidence_id,
                    "test": fallback_method,
                    "term": term,
                    "statistic": result.coefficient,
                    "p_value": result.p_value,
                    "adjusted_p_value": adjusted_p,
                    "ci_lower": interval.lower if interval else None,
                    "ci_upper": interval.upper if interval else None,
                    "confidence": 1 - alpha,
                    "rejected": rejected,
                    "alternative": result.alternative,
                    "alpha": hypothesis.alpha,
                    "family_id": fallback_adjusted.family_id,
                    "multiple_testing_method": fallback_adjusted.method,
                    "method_role": "fallback",
                    "multiplicity_role": "robustness",
                    "prespecified": hypothesis.prespecified,
                    "declared_effect_size": hypothesis.effect_size,
                }
            )
            effect_rows.append(
                {
                    "effect": f"{fallback_method}_correlation",
                    "term": term,
                    "estimate": result.coefficient,
                    "source_model": fallback_method,
                    "method_role": "fallback",
                    "evidence_id": evidence_id,
                    "interpretation": (
                        "robustness association estimate; not a causal effect"
                    ),
                }
            )
            correlation_rows.append(
                {
                    "first": record["first"],
                    "second": record["second"],
                    "method": fallback_method,
                    "alternative": result.alternative,
                    "coefficient": result.coefficient,
                    "p_value": result.p_value,
                    "adjusted_p_value": adjusted_p,
                    "ci_lower": interval.lower if interval else None,
                    "ci_upper": interval.upper if interval else None,
                    "confidence": 1 - alpha,
                    "rejected": rejected,
                    "n": result.n,
                    "multiple_testing_method": fallback_adjusted.method,
                    "family_id": fallback_adjusted.family_id,
                    "prespecified": hypothesis.prespecified,
                    "method_role": "fallback",
                    "evidence_id": evidence_id,
                }
            )
    multicollinearity = diagnose_multicollinearity(matrix, names)
    vif_rows = _vif_rows(multicollinearity)
    model_rows = [
        {
            "model": "intercept_only",
            "role": "baseline",
            "status": "succeeded",
            "validation_status": "passed",
            "mean_absolute_correlation": 0.0,
            "notes": "Null association reference.",
        }
    ]
    for method, result in method_matrices.items():
        upper = result.coefficients[np.triu_indices(len(names), 1)]
        model_rows.append(
            {
                "model": method,
                "role": "candidate",
                "status": "succeeded",
                "validation_status": "passed",
                "mean_absolute_correlation": float(np.mean(np.abs(upper))),
                "maximum_absolute_correlation": float(np.max(np.abs(upper))),
                "parameter_count": len(upper),
                "notes": (
                    "Matrix-wide method summary only; pre-specified, exploratory, "
                    "and fallback pair tests use separate multiplicity families."
                ),
            }
        )
    bootstrap_values = _correlation_bootstrap_draws(
        matrix[:, 0],
        matrix[:, 1],
        method=selected,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    bootstrap_interval = np.quantile(
        bootstrap_values,
        [alpha / 2, 1 - alpha / 2],
    )
    diagnostic_payload = {
        "sample_size": len(matrix),
        "variable_count": len(names),
        "selected_method": selected,
        "maximum_vif": _finite_max(multicollinearity.vif),
        "condition_number": multicollinearity.condition_number,
        "near_linear_dependence": multicollinearity.near_linear_dependence,
        "causal_interpretation_allowed": False,
    }
    method_warnings = _warning_rows(
        multicollinearity.warnings,
        code_prefix="CORRELATION_DIAGNOSTIC",
        category="correlation_diagnostics",
    )
    return StatisticsEvidence(
        task_type="correlation",
        selected_model=selected,
        baseline_type="intercept_only",
        estimation_method=f"{selected}_correlation",
        decision_reason=(
            "The configured correlation measure was used for all pre-specified "
            "pairs; coefficient magnitude and adjusted p-values are reported together."
        ),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model=selected,
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected,
            "pair_count": len(pair_records),
            "maximum_absolute_correlation": _model_row(
                model_rows,
                selected,
            )["maximum_absolute_correlation"],
            "conclusion_level": "sample_association",
        },
        robustness={
            "methods_compared": {
                method: {
                    "mean_absolute_correlation": _model_row(
                        model_rows,
                        method,
                    )["mean_absolute_correlation"]
                }
                for method in methods
            },
            "bootstrap_first_pair": {
                "iterations": len(bootstrap_values),
                "ci_lower": float(bootstrap_interval[0]),
                "ci_upper": float(bootstrap_interval[1]),
            },
            "multiplicity_families": {
                "selected_method": declared_families,
                "fallback_methods": fallback_families,
            },
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=all(row["ci_lower"] is not None for row in coefficient_rows),
            effect=bool(effect_rows),
            diagnostics=True,
            multicollinearity=True,
            sample_out=False,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=correction,
        ),
        correlation_rows=correlation_rows,
        vif_rows=vif_rows,
        bootstrap_rows=[
            {
                "statistic": f"{selected}_correlation_first_pair",
                "estimate": float(np.mean(bootstrap_values)),
                "ci_lower": float(bootstrap_interval[0]),
                "ci_upper": float(bootstrap_interval[1]),
                "confidence": 1 - alpha,
                "iterations": len(bootstrap_values),
                "resampling_unit": "paired_row",
            }
        ],
        bootstrap_values=bootstrap_values,
        warnings=method_warnings,
    )
