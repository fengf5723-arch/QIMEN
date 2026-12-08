"""Generate deterministic synthetic fixtures for the evaluation closed loop."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evals" / "fixtures" / "evaluation"
LABEL = "基于合成测试数据的工程验证结果。"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


def _indicator(
    indicator_id: str,
    name: str,
    direction: str,
    unit: str,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "indicator_id": indicator_id,
        "name": name,
        "direction": direction,
        "unit": unit,
        "data_type": "numeric",
        "data_source": LABEL,
        "allow_missing": False,
        "include": True,
        **extra,
    }


def _config(
    *,
    question_id: str,
    data_file: str,
    indicator_file: str,
    weighting_methods: list[str],
    selected_weight: str,
    evaluation_methods: list[str],
    selected_evaluation: str,
    ahp: dict[str, Any] | None = None,
    fuzzy: dict[str, Any] | None = None,
    bootstrap_iterations: int = 120,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "task": {
            "question_id": question_id,
            "type": "comprehensive_ranking",
            "output": "ranking",
            "purpose": "验证综合评价纵向闭环的工程行为",
        },
        "data": {
            "file": data_file,
            "object_id_column": "object_id",
            "object_name_column": "object_name",
            "group_columns": [],
            "synthetic": True,
            "source": LABEL,
            "time_scope": "synthetic cross-section",
        },
        "indicators": {"metadata_file": indicator_file},
        "preprocessing": {
            "missing_strategy": "report",
            "outlier_strategy": "report",
            "default_normalization": "minmax",
            "constant_column_strategy": "reject",
        },
        "weighting": {
            "methods": weighting_methods,
            "selected_method": selected_weight,
            "combination": None,
            "ahp": ahp,
        },
        "evaluation": {
            "methods": evaluation_methods,
            "selected_method": selected_evaluation,
            "fuzzy": fuzzy,
            "pca": None,
        },
        "stability": {
            "normalization_comparison": True,
            "weight_perturbation": True,
            "perturbation_iterations": 120,
            "perturbation_scale": 0.08,
            "bootstrap": True,
            "bootstrap_iterations": bootstrap_iterations,
            "top_k": 3,
            "random_seed": 20260726,
        },
        "output": {
            "save_tables": True,
            "save_figures": True,
            "update_manifest": True,
            "render_paper": True,
            "update_state": True,
        },
    }


def generate(output: Path) -> None:
    """Create all seven fixture families and their manifest."""
    output.mkdir(parents=True, exist_ok=True)
    fixtures: list[dict[str, Any]] = []

    a_indicators = [
        _indicator("innovation", "创新能力", "positive", "index"),
        _indicator("service", "服务质量", "positive", "index"),
        _indicator("cost", "单位成本", "negative", "yuan"),
        _indicator("emissions", "排放强度", "negative", "kg"),
        _indicator("resilience", "韧性", "positive", "index"),
    ]
    a_rows = [
        ("A01", "方案一", 82, 75, 44, 31, 77),
        ("A02", "方案二", 76, 88, 48, 27, 81),
        ("A03", "方案三", 91, 70, 58, 35, 73),
        ("A04", "方案四", 68, 79, 39, 22, 69),
        ("A05", "方案五", 85, 83, 52, 29, 88),
        ("A06", "方案六", 73, 74, 35, 25, 72),
        ("A07", "方案七", 79, 86, 47, 33, 84),
        ("A08", "方案八", 88, 77, 55, 24, 80),
    ]
    _write_csv(
        output / "fixture-a-data.csv",
        ["object_id", "object_name", *[item["indicator_id"] for item in a_indicators]],
        a_rows,
    )
    _write_json(output / "fixture-a-indicators.json", {"indicators": a_indicators})
    _write_json(
        output / "fixture-a-config.json",
        _config(
            question_id="Q1",
            data_file="data/raw/fixture-a-data.csv",
            indicator_file="fixture-a-indicators.json",
            weighting_methods=["equal", "entropy", "critic"],
            selected_weight="entropy",
            evaluation_methods=["weighted_score", "topsis"],
            selected_evaluation="topsis",
        ),
    )
    fixtures.append(
        {
            "id": "A",
            "purpose": "entropy TOPSIS with positive and negative indicators",
            "expected": "success",
        }
    )

    b_indicators = [
        _indicator("gdp", "发展规模", "positive", "index"),
        _indicator("income", "收入水平", "positive", "index"),
        _indicator("income_copy", "收入高度相关指标", "positive", "index"),
        _indicator("pollution", "污染负荷", "negative", "index"),
    ]
    b_rows = [
        ("B01", "地区一", 60, 62, 124, 45),
        ("B02", "地区二", 72, 74, 148, 39),
        ("B03", "地区三", 81, 83, 166, 52),
        ("B04", "地区四", 69, 70, 140, 35),
        ("B05", "地区五", 90, 92, 184, 48),
        ("B06", "地区六", 77, 79, 158, 41),
    ]
    _write_csv(
        output / "fixture-b-data.csv",
        ["object_id", "object_name", *[item["indicator_id"] for item in b_indicators]],
        b_rows,
    )
    _write_json(output / "fixture-b-indicators.json", {"indicators": b_indicators})
    _write_json(
        output / "fixture-b-config.json",
        _config(
            question_id="QB",
            data_file="data/raw/fixture-b-data.csv",
            indicator_file="fixture-b-indicators.json",
            weighting_methods=["equal", "critic"],
            selected_weight="critic",
            evaluation_methods=["weighted_score"],
            selected_evaluation="weighted_score",
        ),
    )
    fixtures.append(
        {
            "id": "B",
            "purpose": "CRITIC redundancy and high-correlation warning",
            "expected": "success_with_warning",
        }
    )

    c_indicators = [
        _indicator("quality", "质量", "positive", "index"),
        _indicator("cost", "成本", "negative", "yuan"),
        _indicator("speed", "响应速度", "positive", "index"),
        _indicator("risk", "风险", "negative", "index"),
    ]
    c_rows = [
        ("C01", "候选一", 90, 65, 72, 25),
        ("C02", "候选二", 84, 55, 80, 32),
        ("C03", "候选三", 78, 45, 88, 38),
        ("C04", "候选四", 86, 60, 76, 22),
        ("C05", "候选五", 82, 50, 83, 28),
        ("C06", "候选六", 75, 42, 91, 44),
    ]
    _write_csv(
        output / "fixture-c-data.csv",
        ["object_id", "object_name", *[item["indicator_id"] for item in c_indicators]],
        c_rows,
    )
    _write_json(output / "fixture-c-indicators.json", {"indicators": c_indicators})
    c_weights = [0.50, 0.25, 0.15, 0.10]
    c_matrix = [
        [left / right for right in c_weights] for left in c_weights
    ]
    _write_csv(
        output / "fixture-c-ahp-matrix.csv",
        ["indicator_id", *[item["indicator_id"] for item in c_indicators]],
        [
            [indicator["indicator_id"], *row]
            for indicator, row in zip(c_indicators, c_matrix)
        ],
    )
    _write_json(
        output / "fixture-c-config.json",
        _config(
            question_id="Q2",
            data_file="data/raw/fixture-c-data.csv",
            indicator_file="fixture-c-indicators.json",
            weighting_methods=["equal", "ahp"],
            selected_weight="ahp",
            evaluation_methods=["weighted_score", "topsis"],
            selected_evaluation="weighted_score",
            ahp={
                "matrix_file": "data/raw/fixture-c-ahp-matrix.csv",
                "source": "Synthetic engineering-test judgment matrix supplied by fixture C.",
                "method": "eigenvector",
                "consistency_threshold": 0.1,
                "confirmed_by_human": True,
            },
        ),
    )
    fixtures.append(
        {
            "id": "C",
            "purpose": "AHP perfectly consistent reciprocal matrix",
            "expected": "success_cr_zero",
        }
    )

    d_indicators = [
        _indicator("d1", "指标一", "positive", "index"),
        _indicator("d2", "指标二", "positive", "index"),
        _indicator("d3", "指标三", "negative", "index"),
    ]
    d_rows = [
        ("D01", "对象一", 72, 80, 30),
        ("D02", "对象二", 80, 73, 35),
        ("D03", "对象三", 76, 77, 28),
        ("D04", "对象四", 85, 68, 42),
        ("D05", "对象五", 69, 86, 25),
    ]
    _write_csv(
        output / "fixture-d-data.csv",
        ["object_id", "object_name", *[item["indicator_id"] for item in d_indicators]],
        d_rows,
    )
    _write_json(output / "fixture-d-indicators.json", {"indicators": d_indicators})
    _write_csv(
        output / "fixture-d-ahp-matrix.csv",
        ["indicator_id", "d1", "d2", "d3"],
        [
            ("d1", 1, 9, 1 / 9),
            ("d2", 1 / 9, 1, 9),
            ("d3", 9, 1 / 9, 1),
        ],
    )
    _write_json(
        output / "fixture-d-config.json",
        _config(
            question_id="Q4",
            data_file="data/raw/fixture-d-data.csv",
            indicator_file="fixture-d-indicators.json",
            weighting_methods=["equal", "ahp"],
            selected_weight="ahp",
            evaluation_methods=["weighted_score"],
            selected_evaluation="weighted_score",
            ahp={
                "matrix_file": "data/raw/fixture-d-ahp-matrix.csv",
                "source": "Synthetic deliberately inconsistent matrix for failure testing.",
                "method": "eigenvector",
                "consistency_threshold": 0.1,
                "confirmed_by_human": True,
            },
        ),
    )
    fixtures.append(
        {
            "id": "D",
            "purpose": "AHP inconsistent matrix must be rejected without repair",
            "expected": "failure",
        }
    )

    e_indicators = [
        _indicator("reliability", "可靠性", "positive", "index"),
        _indicator("comfort", "舒适度", "positive", "index"),
        _indicator("complaints", "投诉率", "negative", "%"),
    ]
    e_rows = [
        ("E01", "服务一", 88, 82, 3.0),
        ("E02", "服务二", 80, 90, 4.5),
        ("E03", "服务三", 75, 78, 6.0),
        ("E04", "服务四", 92, 70, 2.5),
        ("E05", "服务五", 84, 85, 3.8),
    ]
    _write_csv(
        output / "fixture-e-data.csv",
        ["object_id", "object_name", *[item["indicator_id"] for item in e_indicators]],
        e_rows,
    )
    _write_json(output / "fixture-e-indicators.json", {"indicators": e_indicators})
    membership_rows = [
        ("E01", "reliability", 0.65, 0.25, 0.08, 0.02),
        ("E01", "comfort", 0.50, 0.35, 0.12, 0.03),
        ("E01", "complaints", 0.70, 0.20, 0.08, 0.02),
        ("E02", "reliability", 0.40, 0.40, 0.15, 0.05),
        ("E02", "comfort", 0.70, 0.20, 0.08, 0.02),
        ("E02", "complaints", 0.45, 0.35, 0.15, 0.05),
        ("E03", "reliability", 0.25, 0.40, 0.25, 0.10),
        ("E03", "comfort", 0.30, 0.45, 0.20, 0.05),
        ("E03", "complaints", 0.20, 0.35, 0.30, 0.15),
        ("E04", "reliability", 0.75, 0.18, 0.05, 0.02),
        ("E04", "comfort", 0.25, 0.40, 0.25, 0.10),
        ("E04", "complaints", 0.75, 0.18, 0.05, 0.02),
        ("E05", "reliability", 0.50, 0.35, 0.12, 0.03),
        ("E05", "comfort", 0.55, 0.32, 0.10, 0.03),
        ("E05", "complaints", 0.55, 0.30, 0.12, 0.03),
    ]
    _write_csv(
        output / "fixture-e-fuzzy-membership.csv",
        ["object_id", "indicator_id", "excellent", "good", "fair", "poor"],
        membership_rows,
    )
    _write_json(
        output / "fixture-e-config.json",
        _config(
            question_id="Q3",
            data_file="data/raw/fixture-e-data.csv",
            indicator_file="fixture-e-indicators.json",
            weighting_methods=["equal", "entropy"],
            selected_weight="equal",
            evaluation_methods=["weighted_score", "fuzzy"],
            selected_evaluation="fuzzy",
            fuzzy={
                "grades": ["excellent", "good", "fair", "poor"],
                "grade_scores": [100, 80, 60, 40],
                "membership_file": "data/raw/fixture-e-fuzzy-membership.csv",
                "operator": "weighted_average",
            },
        ),
    )
    fixtures.append(
        {
            "id": "E",
            "purpose": "explicit fuzzy membership and grade set",
            "expected": "success",
        }
    )

    f_indicators = [
        _indicator("f1", "维度一", "positive", "index"),
        _indicator("f2", "维度二", "positive", "index"),
    ]
    f_rows = [
        ("F01", "脆弱候选一", 100.0, 80.0),
        ("F02", "脆弱候选二", 80.2, 100.0),
        ("F03", "稳定候选三", 88.0, 87.0),
        ("F04", "稳定候选四", 70.0, 72.0),
    ]
    _write_csv(
        output / "fixture-f-data.csv",
        ["object_id", "object_name", "f1", "f2"],
        f_rows,
    )
    _write_json(output / "fixture-f-indicators.json", {"indicators": f_indicators})
    _write_json(
        output / "fixture-f-config.json",
        _config(
            question_id="QF",
            data_file="data/raw/fixture-f-data.csv",
            indicator_file="fixture-f-indicators.json",
            weighting_methods=["equal", "entropy"],
            selected_weight="equal",
            evaluation_methods=["weighted_score"],
            selected_evaluation="weighted_score",
        ),
    )
    fixtures.append(
        {
            "id": "F",
            "purpose": "small weight changes swap the first two objects",
            "expected": "unstable_warning",
        }
    )

    g_indicators = [
        _indicator(
            "midpoint_without_target",
            "缺少最优值的中间型指标",
            "midpoint",
            "index",
        )
    ]
    g_rows = [
        ("G01", "非法一", 10),
        ("G02", "非法二", 20),
        ("G03", "非法三", 30),
    ]
    _write_csv(
        output / "fixture-g-data.csv",
        ["object_id", "object_name", "midpoint_without_target"],
        g_rows,
    )
    _write_json(output / "fixture-g-indicators.json", {"indicators": g_indicators})
    _write_json(
        output / "fixture-g-config.json",
        _config(
            question_id="QG",
            data_file="data/raw/fixture-g-data.csv",
            indicator_file="fixture-g-indicators.json",
            weighting_methods=["equal"],
            selected_weight="equal",
            evaluation_methods=["weighted_score"],
            selected_evaluation="weighted_score",
        ),
    )
    fixtures.append(
        {
            "id": "G",
            "purpose": "midpoint indicator missing target_value",
            "expected": "failure",
        }
    )

    _write_json(
        output / "fixtures-manifest.json",
        {
            "fixture_version": 1,
            "random_seed": 20260726,
            "label": LABEL,
            "fixtures": fixtures,
        },
    )
    (output / "README.md").write_text(
        "# 综合评价合成夹具\n\n"
        f"> {LABEL}\n\n"
        "A：熵权 TOPSIS；B：CRITIC 高相关；C：AHP 一致；"
        "D：AHP 不一致失败；E：显式模糊隶属；F：排名不稳定；"
        "G：中间型指标缺少最优值失败。\n"
        "这些夹具只验证工程和数值契约，不代表真实竞赛数据或方法优劣。\n",
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    generate(args.output.resolve())
    print(f"[OK] Generated evaluation fixtures in {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
