"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any

import numpy as np
import pandas as pd

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..descriptive import describe_categorical, describe_continuous
from ..intervals import proportion_confidence_interval
from ..types import VariableType


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _descriptive_task(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    rows: list[dict[str, Any]] = []
    effects: list[dict[str, Any]] = []
    interval_present = False
    for spec in prepared.specs:
        if spec.name not in prepared.analysis_frame:
            continue
        series = prepared.analysis_frame[spec.name]
        if spec.variable_type in {VariableType.CONTINUOUS, VariableType.COUNT}:
            result = describe_continuous(
                pd.to_numeric(series, errors="coerce").to_numpy(),
                confidence=1 - float(config["hypotheses"]["alpha"]),
            )
            interval = result.mean_confidence_interval
            interval_present = interval_present or interval is not None
            rows.append(
                {
                    "term": spec.name,
                    "estimate": result.mean,
                    "standard_error": (
                        result.standard_deviation / np.sqrt(result.n)
                        if result.n > 1
                        else None
                    ),
                    "statistic": None,
                    "p_value": None,
                    "ci_lower": interval.lower if interval else None,
                    "ci_upper": interval.upper if interval else None,
                    "confidence": 1 - float(config["hypotheses"]["alpha"]),
                    "n": result.n,
                    "source_model": "descriptive_mean",
                }
            )
            effects.append(
                {
                    "effect": "standard_deviation",
                    "term": spec.name,
                    "estimate": result.standard_deviation,
                    "source_model": "descriptive",
                    "interpretation": "sample dispersion, not an inferential effect",
                }
            )
        else:
            result = describe_categorical(series.to_numpy())
            for category in result.categories:
                category_interval = proportion_confidence_interval(
                    category.count,
                    result.n,
                    confidence=1 - float(config["hypotheses"]["alpha"]),
                )
                interval_present = True
                rows.append(
                    {
                        "term": f"{spec.name}[{category.category}]",
                        "estimate": category.proportion,
                        "standard_error": None,
                        "statistic": None,
                        "p_value": None,
                        "ci_lower": category_interval.lower,
                        "ci_upper": category_interval.upper,
                        "confidence": category_interval.confidence,
                        "n": result.n,
                        "source_model": "descriptive_proportion",
                    }
                )
                effects.append(
                    {
                        "effect": "category_proportion",
                        "term": f"{spec.name}[{category.category}]",
                        "estimate": category.proportion,
                        "source_model": "descriptive",
                        "interpretation": "observed sample share",
                    }
                )
    diagnostic_payload = {
        "sample_size": len(prepared.analysis_frame),
        "variable_count": len(prepared.specs),
        "audit_passed": prepared.audit.passed,
        "missing_strategy": config["missing"]["strategy"],
    }
    model_rows = [
        {
            "model": "simple_mean",
            "role": "baseline",
            "status": "succeeded",
            "validation_status": "passed",
            "n": len(prepared.analysis_frame),
            "notes": "Descriptive reference summaries; no hypothesis search.",
        }
    ]
    return StatisticsEvidence(
        task_type="descriptive",
        selected_model="descriptive_summary",
        baseline_type=str(config["models"]["baseline"][0]),
        estimation_method="type_aware_descriptive_statistics",
        decision_reason="Variable types determine the pre-specified descriptive summaries.",
        coefficient_rows=rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model="descriptive_summary",
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=[
            {
                "hypothesis_id": "DESCRIPTIVE_ONLY",
                "test": "none",
                "statistic": None,
                "p_value": None,
                "adjusted_p_value": None,
                "rejected": None,
                "prespecified": True,
                "note": "This task reports descriptions rather than a null-hypothesis test.",
            }
        ],
        effect_size_rows=effects,
        primary_results={
            "sample_size": len(prepared.analysis_frame),
            "summary_count": len(rows),
            "conclusion_level": "descriptive",
        },
        robustness={
            "type_aware_summaries": True,
            "dispersion_and_sample_size_reported": True,
            "raw_data_modified": False,
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=interval_present,
            effect=bool(effects),
            diagnostics=True,
            multicollinearity=False,
            sample_out=False,
            robustness=True,
            hypothesis_rows=[],
            correction="none",
        ),
    )
