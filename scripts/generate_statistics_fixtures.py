"""Generate deterministic synthetic fixtures for the statistics closed loop."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path
from typing import Any, Callable, Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evals" / "fixtures" / "statistics"
SEED = 20260726
LABEL = "基于合成测试数据的工程验证结果。"


def _write_csv(path: Path, rows: Iterable[dict[str, object]]) -> int:
    """Write non-empty rows with a stable header order and return their count."""
    materialized = list(rows)
    if not materialized:
        raise ValueError(f"Fixture cannot be empty: {path.name}")
    fieldnames = list(materialized[0])
    if any(list(row) != fieldnames for row in materialized):
        raise ValueError(f"Fixture rows have inconsistent columns: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(materialized)
    return len(materialized)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def _variable(
    name: str,
    variable_type: str,
    role: str,
    *,
    unit: str | None = "synthetic_unit",
    levels: list[object] | None = None,
    reference_level: object | None = None,
    include: bool = True,
    exclusion_reason: str | None = None,
) -> dict[str, Any]:
    encoding = "numeric"
    if variable_type == "binary":
        encoding = "binary"
    elif variable_type in {"nominal", "ordinal"}:
        encoding = "one_hot" if include else "none"
    return {
        "name": name,
        "display_name": name,
        "type": variable_type,
        "role": role,
        "unit": unit,
        "source": "deterministic synthetic engineering fixture",
        "reasonable_range": None,
        "levels": levels or [],
        "reference_level": reference_level,
        "encoding": encoding,
        "missing_strategy": "report",
        "transformation": "none",
        "include_in_model": include,
        "exclusion_reason": exclusion_reason,
    }


def _hypothesis(
    hypothesis_id: str,
    null_hypothesis: str,
    alternative_hypothesis: str,
    primary_test: str,
    *,
    fallback_test: str | None = None,
    effect_size: str | None = None,
    adjustment: str = "holm",
    term: str | None = None,
    variables: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "hypothesis_id": hypothesis_id,
        "null_hypothesis": null_hypothesis,
        "alternative_hypothesis": alternative_hypothesis,
        "alternative": "two_sided",
        "alpha": 0.05,
        "primary_test": primary_test,
        "fallback_test": fallback_test,
        "effect_size": effect_size,
        "multiple_testing": adjustment,
        "prespecified": True,
        "term": term,
        "variables": variables or [],
    }


def _config(
    fixture_id: str,
    *,
    task_type: str,
    objective: str,
    outcome: str | None,
    predictors: list[str] | None = None,
    group: str | None = None,
    paired_columns: list[str] | None = None,
    pair_id_column: str | None = None,
    baselines: list[str],
    candidates: list[str],
    selected: str | None,
    correction: str = "holm",
) -> dict[str, Any]:
    lower = fixture_id.lower()
    return {
        "schema_version": 1,
        "task": {
            "question_id": f"Q{fixture_id}",
            "type": task_type,
            "objective": objective,
            "research_question": (
                f"Synthetic fixture {fixture_id} engineering-contract verification"
            ),
            "sample_unit": "one deterministic synthetic observation",
            "causal_claim_supported": False,
        },
        "data": {
            "file": f"data/processed/fixture-{lower}-data.csv",
            "id_column": (
                "pair_id" if fixture_id == "E" else "sample_id"
            ),
            "weight_column": None,
            "pair_id_column": pair_id_column,
            "synthetic": True,
            "source": "deterministic synthetic engineering fixture",
        },
        "variables": {
            "metadata_file": f"data/processed/fixture-{lower}-variables.json"
        },
        "analysis": {
            "outcome": outcome,
            "predictors": predictors or [],
            "controls": [],
            "group": group,
            "population_mean": None,
            "paired_columns": paired_columns or [],
            "interactions": [],
            "polynomial_terms": [],
            "transformations": {},
        },
        "hypotheses": {
            "file": f"data/processed/fixture-{lower}-hypotheses.json",
            "alpha": 0.05,
            "alternative": "two_sided",
            "multiple_testing": correction,
            "family_id": f"fixture_{lower}_prespecified",
        },
        "models": {
            "baseline": baselines,
            "candidates": candidates,
            "selected": selected,
            "regularization_alphas": [0.01, 0.1, 1.0, 10.0],
            "classification_threshold": 0.5,
        },
        "missing": {
            "strategy": "report",
            "group_column": None,
            "user_values": {},
        },
        "validation": {
            "holdout": task_type in {"linear_relationship", "binary_relationship"},
            "test_size": 0.25,
            "cross_validation_folds": 5,
            "bootstrap_iterations": 500,
            "robust_standard_errors": "hc3",
            "random_seed": SEED,
        },
        "output": {
            "save_tables": True,
            "save_figures": True,
            "update_manifest": True,
            "render_paper": True,
            "update_state": True,
        },
    }


def _linear_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(220):
        x1 = randomizer.gauss(0.0, 1.0)
        x2 = randomizer.gauss(0.0, 1.0)
        x3 = randomizer.uniform(-1.5, 1.5)
        noise_scale = 0.45 + 0.12 * abs(x1)
        y = 4.0 + 2.3 * x1 - 1.4 * x2 + 0.65 * x3
        y += randomizer.gauss(0.0, noise_scale)
        rows.append(
            {
                "sample_id": f"A{index + 1:03d}",
                "x1": round(x1, 8),
                "x2": round(x2, 8),
                "x3": round(x3, 8),
                "y": round(y, 8),
            }
        )
    return rows


def _collinear_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(180):
        latent = randomizer.gauss(0.0, 1.0)
        x1 = latent + randomizer.gauss(0.0, 0.025)
        x2 = 0.995 * latent + randomizer.gauss(0.0, 0.025)
        x3 = randomizer.gauss(0.0, 1.0)
        y = 2.0 + 1.5 * latent + 0.8 * x3 + randomizer.gauss(0.0, 0.7)
        rows.append(
            {
                "sample_id": f"B{index + 1:03d}",
                "x1": round(x1, 8),
                "x2": round(x2, 8),
                "x3": round(x3, 8),
                "y": round(y, 8),
            }
        )
    return rows


def _logistic_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(360):
        x1 = randomizer.gauss(0.0, 1.0)
        x2 = 1 if randomizer.random() < 0.42 else 0
        x3 = randomizer.uniform(-1.0, 1.0)
        linear_predictor = -0.35 + 1.1 * x1 - 0.8 * x2 + 0.45 * x3
        probability = 1.0 / (1.0 + math.exp(-linear_predictor))
        outcome = 1 if randomizer.random() < probability else 0
        rows.append(
            {
                "sample_id": f"C{index + 1:03d}",
                "x1": round(x1, 8),
                "x2": x2,
                "x3": round(x3, 8),
                "outcome": outcome,
            }
        )
    return rows


def _group_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    settings = (("A", 10.0, 0.8), ("B", 12.0, 1.6), ("C", 15.0, 3.0))
    index = 0
    for group, mean, standard_deviation in settings:
        for _ in range(60):
            index += 1
            rows.append(
                {
                    "sample_id": f"D{index:03d}",
                    "group": group,
                    "outcome": round(
                        randomizer.gauss(mean, standard_deviation), 8
                    ),
                }
            )
    return rows


def _paired_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(120):
        before = randomizer.gauss(50.0, 7.5)
        subject_shift = randomizer.gauss(3.2, 2.1)
        after = before + subject_shift
        rows.append(
            {
                "pair_id": f"E{index + 1:03d}",
                "before": round(before, 8),
                "after": round(after, 8),
            }
        )
    return rows


def _multiple_testing_rows(randomizer: random.Random) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(180):
        treated = index % 2
        shared = randomizer.gauss(0.0, 0.35)
        rows.append(
            {
                "sample_id": f"F{index + 1:03d}",
                "treated": treated,
                "effect_strong": round(
                    1.4 * treated + shared + randomizer.gauss(0.0, 0.8), 8
                ),
                "effect_moderate": round(
                    0.65 * treated + shared + randomizer.gauss(0.0, 0.9), 8
                ),
                "null_one": round(shared + randomizer.gauss(0.0, 1.0), 8),
                "null_two": round(shared + randomizer.gauss(0.0, 1.0), 8),
            }
        )
    return rows


def _assumption_violation_rows(
    randomizer: random.Random,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(179):
        x = randomizer.uniform(-3.0, 3.0)
        z = randomizer.gauss(0.0, 1.0)
        noise_scale = 0.25 + 0.85 * abs(x)
        y = 1.0 + 1.8 * x + 0.4 * z + randomizer.gauss(0.0, noise_scale)
        rows.append(
            {
                "sample_id": f"G{index + 1:03d}",
                "x": round(x, 8),
                "z": round(z, 8),
                "y": round(y, 8),
            }
        )
    rows.append(
        {
            "sample_id": "G180",
            "x": 8.0,
            "z": 4.0,
            "y": 42.0,
        }
    )
    return rows


def _separated_logistic_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(120):
        signed_index = index - 60
        x = (signed_index - 0.5) / 12.0
        outcome = 1 if x > 0 else 0
        rows.append(
            {
                "sample_id": f"H{index + 1:03d}",
                "x": round(x, 8),
                "outcome": outcome,
            }
        )
    return rows


def _contracts() -> dict[str, dict[str, Any]]:
    identifier = _variable(
        "sample_id",
        "nominal",
        "identifier",
        unit=None,
        include=False,
        exclusion_reason="tracking identifier only",
    )
    pair_identifier = _variable(
        "pair_id",
        "nominal",
        "identifier",
        unit=None,
        include=False,
        exclusion_reason="paired-observation identifier only",
    )
    continuous = lambda name, role: _variable(name, "continuous", role)
    return {
        "A": {
            "slug": "linear",
            "title": "Known-coefficient linear regression with mild heteroscedasticity",
            "generator": _linear_rows,
            "variables": [
                identifier,
                continuous("x1", "predictor"),
                continuous("x2", "predictor"),
                continuous("x3", "predictor"),
                continuous("y", "outcome"),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-A1",
                    "The adjusted x1 coefficient is zero.",
                    "The adjusted x1 coefficient is non-zero.",
                    "linear_regression",
                    effect_size="adjusted_regression_coefficient",
                    term="x1",
                )
            ],
            "config": _config(
                "A",
                task_type="linear_relationship",
                objective="explanation",
                outcome="y",
                predictors=["x1", "x2", "x3"],
                baselines=["simple_mean"],
                candidates=["linear_regression", "ridge", "lasso"],
                selected="linear_regression",
            ),
            "expected": {
                "coefficient_signs": {"x1": "positive", "x2": "negative", "x3": "positive"},
                "data_generating_coefficients": {
                    "intercept": 4.0,
                    "x1": 2.3,
                    "x2": -1.4,
                    "x3": 0.65,
                },
                "diagnostic": "mild heteroscedasticity; HC3 inference is appropriate",
            },
        },
        "B": {
            "slug": "collinearity",
            "title": "Strong predictor collinearity for VIF and Ridge checks",
            "generator": _collinear_rows,
            "variables": [
                identifier,
                continuous("x1", "predictor"),
                continuous("x2", "predictor"),
                continuous("x3", "predictor"),
                continuous("y", "outcome"),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-B1",
                    "The pre-specified predictor set has no adjusted association with y.",
                    "At least one pre-specified predictor is associated with y.",
                    "linear_regression",
                    effect_size="adjusted_regression_coefficient",
                    term="x1",
                )
            ],
            "config": _config(
                "B",
                task_type="linear_relationship",
                objective="prediction",
                outcome="y",
                predictors=["x1", "x2", "x3"],
                baselines=["simple_mean"],
                candidates=["linear_regression", "ridge"],
                selected="ridge",
            ),
            "expected": {
                "diagnostic": "high VIF for x1 and x2",
                "comparison": "Ridge should be reported as a stability/prediction comparator",
            },
        },
        "C": {
            "slug": "logistic",
            "title": "Binary outcome from a known logistic probability mechanism",
            "generator": _logistic_rows,
            "variables": [
                identifier,
                continuous("x1", "predictor"),
                _variable("x2", "binary", "predictor", levels=[0, 1], reference_level=0),
                continuous("x3", "predictor"),
                _variable(
                    "outcome",
                    "binary",
                    "outcome",
                    levels=[0, 1],
                    reference_level=0,
                ),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-C1",
                    "The adjusted odds ratio for x1 equals one.",
                    "The adjusted odds ratio for x1 differs from one.",
                    "logistic_regression",
                    effect_size="odds_ratio",
                    term="x1",
                )
            ],
            "config": _config(
                "C",
                task_type="binary_relationship",
                objective="prediction",
                outcome="outcome",
                predictors=["x1", "x2", "x3"],
                baselines=["majority_class"],
                candidates=["logistic_regression"],
                selected="logistic_regression",
            ),
            "expected": {
                "coefficient_signs": {"x1": "positive", "x2": "negative", "x3": "positive"},
                "data_generating_log_odds": {
                    "intercept": -0.35,
                    "x1": 1.1,
                    "x2": -0.8,
                    "x3": 0.45,
                },
                "diagnostic": "both outcome classes present without complete separation",
            },
        },
        "D": {
            "slug": "groups",
            "title": "Three-group comparison with unequal variances",
            "generator": _group_rows,
            "variables": [
                identifier,
                _variable(
                    "group",
                    "nominal",
                    "group",
                    unit=None,
                    levels=["A", "B", "C"],
                    reference_level="A",
                ),
                continuous("outcome", "outcome"),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-D1",
                    "All three group means are equal.",
                    "At least one group mean differs.",
                    "welch_anova",
                    fallback_test="kruskal_wallis",
                    effect_size="eta_squared",
                )
            ],
            "config": _config(
                "D",
                task_type="group_comparison",
                objective="difference",
                outcome="outcome",
                group="group",
                baselines=["zero_difference"],
                candidates=["one_way_anova", "welch_anova", "kruskal_wallis"],
                selected="welch_anova",
            ),
            "expected": {
                "group_means": {"A": 10.0, "B": 12.0, "C": 15.0},
                "group_standard_deviations": {"A": 0.8, "B": 1.6, "C": 3.0},
                "diagnostic": "unequal variance; Welch and non-parametric checks required",
            },
        },
        "E": {
            "slug": "paired",
            "title": "Paired before-and-after observations",
            "generator": _paired_rows,
            "variables": [
                pair_identifier,
                continuous("before", "outcome"),
                continuous("after", "outcome"),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-E1",
                    "The mean paired change is zero.",
                    "The mean paired change is non-zero.",
                    "paired_t",
                    fallback_test="wilcoxon",
                    effect_size="paired_cohens_d",
                )
            ],
            "config": _config(
                "E",
                task_type="paired_comparison",
                objective="difference",
                outcome=None,
                paired_columns=["before", "after"],
                pair_id_column="pair_id",
                baselines=["zero_difference"],
                candidates=["paired_t", "wilcoxon"],
                selected="paired_t",
            ),
            "expected": {
                "mean_change": 3.2,
                "direction": "after minus before is positive",
                "diagnostic": "pair identifiers are unique and complete",
            },
        },
        "F": {
            "slug": "multiple-testing",
            "title": "Multiple-test family containing real and null effects",
            "generator": _multiple_testing_rows,
            "variables": [
                identifier,
                _variable(
                    "treated",
                    "binary",
                    "predictor",
                    levels=[0, 1],
                    reference_level=0,
                ),
                continuous("effect_strong", "predictor"),
                continuous("effect_moderate", "predictor"),
                continuous("null_one", "predictor"),
                continuous("null_two", "predictor"),
            ],
            "hypotheses": [
                _hypothesis(
                    f"H-F{index}",
                    f"The group difference for {outcome} is zero.",
                    f"The group difference for {outcome} is non-zero.",
                    "pearson",
                    fallback_test="spearman",
                    effect_size="correlation_coefficient",
                    adjustment="benjamini_hochberg",
                    variables=["treated", outcome],
                )
                for index, outcome in enumerate(
                    ("effect_strong", "effect_moderate", "null_one", "null_two"),
                    start=1,
                )
            ],
            "config": _config(
                "F",
                task_type="correlation",
                objective="association",
                outcome=None,
                predictors=[
                    "treated",
                    "effect_strong",
                    "effect_moderate",
                    "null_one",
                    "null_two",
                ],
                baselines=["intercept_only"],
                candidates=["pearson", "spearman"],
                selected="pearson",
                correction="benjamini_hochberg",
            ),
            "expected": {
                "true_effects": ["effect_strong", "effect_moderate"],
                "null_effects": ["null_one", "null_two"],
                "diagnostic": (
                    "explicit treated/outcome pairs retain raw and "
                    "Benjamini-Hochberg adjusted p-values"
                ),
            },
        },
        "G": {
            "slug": "assumption-violation",
            "title": "Strong heteroscedasticity and a declared influential observation",
            "generator": _assumption_violation_rows,
            "variables": [
                identifier,
                continuous("x", "predictor"),
                continuous("z", "predictor"),
                continuous("y", "outcome"),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-G1",
                    "The adjusted x coefficient is zero.",
                    "The adjusted x coefficient is non-zero.",
                    "linear_regression",
                    effect_size="adjusted_regression_coefficient",
                    term="x",
                )
            ],
            "config": _config(
                "G",
                task_type="linear_relationship",
                objective="explanation",
                outcome="y",
                predictors=["x", "z"],
                baselines=["simple_mean"],
                candidates=["linear_regression", "ridge"],
                selected="linear_regression",
            ),
            "expected": {
                "diagnostic": (
                    "strong heteroscedasticity and influential G180; do not delete it "
                    "automatically, use HC3 and sensitivity analysis"
                ),
                "declared_influential_id": "G180",
            },
        },
        "H": {
            "slug": "complete-separation",
            "title": "Invalid logistic sample with deterministic complete separation",
            "generator": lambda _: _separated_logistic_rows(),
            "variables": [
                identifier,
                continuous("x", "predictor"),
                _variable(
                    "outcome",
                    "binary",
                    "outcome",
                    levels=[0, 1],
                    reference_level=0,
                ),
            ],
            "hypotheses": [
                _hypothesis(
                    "H-H1",
                    "The adjusted odds ratio for x equals one.",
                    "The adjusted odds ratio for x differs from one.",
                    "logistic_regression",
                    effect_size="odds_ratio",
                    term="x",
                )
            ],
            "config": _config(
                "H",
                task_type="binary_relationship",
                objective="prediction",
                outcome="outcome",
                predictors=["x"],
                baselines=["majority_class"],
                candidates=["logistic_regression"],
                selected="logistic_regression",
            ),
            "expected": {
                "failure": "complete separation must produce a non-zero run exit",
                "manifest": "must not replace the last successful result",
                "warning_severity": "high",
            },
        },
    }


def _validate_generated(rows_by_id: dict[str, list[dict[str, object]]]) -> None:
    """Check the structural signals the fixtures claim to contain."""
    if set(rows_by_id) != set("ABCDEFGH"):
        raise AssertionError("All eight statistical fixture families must be generated.")
    if len({row["sample_id"] for row in rows_by_id["A"]}) != len(rows_by_id["A"]):
        raise AssertionError("Fixture A identifiers must be unique.")
    logistic_classes = {int(row["outcome"]) for row in rows_by_id["C"]}
    if logistic_classes != {0, 1}:
        raise AssertionError("Fixture C must contain both binary outcome classes.")
    groups = {str(row["group"]) for row in rows_by_id["D"]}
    if groups != {"A", "B", "C"}:
        raise AssertionError("Fixture D must contain exactly three groups.")
    if any(row["pair_id"] == "" for row in rows_by_id["E"]):
        raise AssertionError("Fixture E must retain all pair identifiers.")
    separated = rows_by_id["H"]
    if not all((float(row["x"]) > 0) == bool(row["outcome"]) for row in separated):
        raise AssertionError("Fixture H must remain completely separated.")


def generate(output_directory: Path) -> dict[str, int]:
    """Generate A-H datasets, metadata, hypotheses, configs, and descriptions."""
    contracts = _contracts()
    rows_by_id: dict[str, list[dict[str, object]]] = {}
    for offset, (fixture_id, contract) in enumerate(contracts.items()):
        generator: Callable[[random.Random], list[dict[str, object]]] = contract[
            "generator"
        ]
        rows_by_id[fixture_id] = generator(random.Random(SEED + offset))
    _validate_generated(rows_by_id)

    output_directory.mkdir(parents=True, exist_ok=True)
    fixture_summaries: list[dict[str, Any]] = []
    row_counts: dict[str, int] = {}
    for fixture_id, contract in contracts.items():
        lower = fixture_id.lower()
        data_name = f"fixture-{lower}-data.csv"
        variables_name = f"fixture-{lower}-variables.json"
        hypotheses_name = f"fixture-{lower}-hypotheses.json"
        config_name = f"fixture-{lower}-config.json"
        row_count = _write_csv(output_directory / data_name, rows_by_id[fixture_id])
        row_counts[fixture_id] = row_count
        _write_json(
            output_directory / variables_name,
            {
                "version": 1,
                "synthetic_notice": LABEL,
                "variables": contract["variables"],
            },
        )
        _write_json(
            output_directory / hypotheses_name,
            {
                "version": 1,
                "synthetic_notice": LABEL,
                "hypotheses": contract["hypotheses"],
            },
        )
        _write_json(output_directory / config_name, contract["config"])
        fixture_summaries.append(
            {
                "id": fixture_id,
                "slug": contract["slug"],
                "title": contract["title"],
                "row_count": row_count,
                "data_file": data_name,
                "variables_file": variables_name,
                "hypotheses_file": hypotheses_name,
                "config_file": config_name,
                "expected": contract["expected"],
            }
        )

    _write_json(
        output_directory / "fixtures-manifest.json",
        {
            "fixture_version": 1,
            "random_seed": SEED,
            "generated_at": "2026-07-27T00:00:00+08:00",
            "synthetic_notice": LABEL,
            "fixture_count": len(fixture_summaries),
            "fixtures": fixture_summaries,
        },
    )
    readme_lines = [
        "# 统计推断合成测试夹具",
        "",
        f"> {LABEL}",
        "",
        "这些小型确定性数据只用于验证统计工作流、诊断、失败门控和结果溯源，",
        "不得作为真实竞赛数据、真实模型能力或因果效应的证据。",
        "",
        "| 夹具 | 行数 | 用途 |",
        "| --- | ---: | --- |",
    ]
    for summary in fixture_summaries:
        readme_lines.append(
            f"| {summary['id']} | {summary['row_count']} | {summary['title']} |"
        )
    readme_lines.extend(
        [
            "",
            f"固定随机种子：`{SEED}`。H 为故意构造的完全分离失败样本。",
            "",
        ]
    )
    (output_directory / "README.md").write_text(
        "\n".join(readme_lines),
        encoding="utf-8",
    )
    return row_counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        "--output",
        dest="output_dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Directory receiving fixture CSV and contract files.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output = args.output_dir.resolve()
    try:
        row_counts = generate(output)
    except (OSError, ValueError, AssertionError) as exc:
        print(f"[ERROR] {exc}")
        return 1
    counts = ", ".join(
        f"{fixture_id}={row_count}" for fixture_id, row_count in row_counts.items()
    )
    print(f"[OK] Generated 8 deterministic statistics fixtures with seed {SEED}.")
    print(f"[OK] Rows: {counts}")
    print(f"[OK] Fixture directory: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
