"""Simple baselines that an innovation must beat — not a previous complex variant."""

from __future__ import annotations

from typing import Any


CATEGORY_BASELINES: dict[str, list[str]] = {
    "A_search_coverage": ["uniform_grid_scan", "nearest_neighbor", "no_early_stop", "dense_fixed_sites"],
    "B_path_schedule": ["greedy_nearest", "fixed_order", "shortest_path_only", "random_feasible"],
    "C_geometry_resource": ["independent_rows", "no_identity_edges", "linear_interpolation", "pure_greedy"],
    "none": ["naive_enumeration"],
}


def propose_baselines(category: str, insight: str) -> dict[str, Any]:
    names = list(CATEGORY_BASELINES.get(category) or CATEGORY_BASELINES["none"])
    return {
        "schema_version": 1,
        "status": "DESIGNED_NOT_RUN",
        "design_status": "PASS",
        "execution_status": "NOT_RUN",
        "baselines": [
            {
                "id": name,
                "role": "simple_reasonable_method",
                "must_compare": True,
                "not_previous_complex_variant": True,
            }
            for name in names
        ],
        "user_method_label": "user_insight_policy",
        "comparison": "user_method vs simplest reasonable method",
        "insight_preserved": True,
    }
