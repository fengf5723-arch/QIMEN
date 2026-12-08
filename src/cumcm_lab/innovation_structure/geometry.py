"""GEOMETRIC_CONSTRAINT_TRANSLATOR: domain phrases → geometric objects."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional

RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("检测到", "有信号", "接收到", "detected", "in range"), "disk_or_annulus", "positive detection → inclusion in a range set"),
    (("未检测", "无信号", "not detected", "no signal"), "exclusion_region", "negative detection → remove a range set"),
    (("方向", "方位", "±1", "bearing", "wedge"), "sector_or_wedge", "bearing with error → angular wedge"),
    (("清除", "20 m", "执行范围", "clear", "within"), "closed_disk_certificate", "executable region covering the feasible set"),
    (("覆盖", "接收半径", "coverage", "reception"), "covering_disks", "sensor footprint as disks"),
    (("距离", "阈值", "1.8", "distance threshold"), "offset_body", "finite-body distance ≤ threshold"),
    (("可行", "定位区域", "feasible"), "feasible_set", "intersection of constraints"),
    (("影子", "杆", "shadow"), "ray_or_segment", "shadow tip as geometric measurement"),
    (("路径", "最短路", "route", "交通网络"), "path_on_graph", "motion as a path"),
    (("Voronoi", "最近", "nearest", "管辖"), "voronoi_cell", "nearest-site partition"),
    (("3分钟", "出警", "到达事发"), "covering_disks", "response ball on the road metric"),
)


def _candidate_translate_geometry(problem: str, insight: str) -> dict[str, Any]:
    blob = problem + "\n" + insight
    translations: list[dict[str, str]] = []
    for keys, geom, meaning in RULES:
        if any(key in blob for key in keys):
            translations.append(
                {
                    "trigger": next(key for key in keys if key in blob),
                    "geometry": geom,
                    "meaning": meaning,
                }
            )
    status = "PASS" if translations else "NOT_APPLICABLE"
    if translations and not any(
        item["geometry"] in {"feasible_set", "closed_disk_certificate", "covering_disks", "sector_or_wedge"}
        for item in translations
    ):
        status = "PARTIAL"
    return {
        "schema_version": 1,
        "status": status,
        "translations": translations,
        "note": "Geometric objects are candidates for formalization; they do not replace the user insight.",
    }


def translate_geometry(problem: str, insight: str, *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_translate_geometry(problem, insight), 'geometry', model, ('translations',))
