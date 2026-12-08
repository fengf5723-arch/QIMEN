"""Restrained academic mechanism diagrams as deterministic editable SVG."""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any, Mapping

from .spec import sha256_file
from .style import SEMANTIC_COLORS


def _point(node: Mapping[str, Any], width: float, height: float) -> tuple[float, float]:
    return float(node["x"]) * width, (1.0 - float(node["y"])) * height


def render_academic_svg(
    scene: Mapping[str, Any],
    output: Path,
    *,
    width_mm: float = 183.0,
    height_mm: float = 85.0,
) -> dict[str, Any]:
    """Render a node-edge scene without decorative cards or raster content."""

    if output.exists():
        raise FileExistsError(f"Refusing to overwrite academic SVG: {output}")
    nodes = list(scene.get("nodes", []))
    edges = list(scene.get("edges", []))
    if not nodes or not edges:
        raise ValueError("academic SVG scene requires nodes and edges")
    by_id = {str(item["id"]): item for item in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("academic SVG node IDs must be unique")
    width = width_mm / 25.4 * 96
    height = height_mm / 25.4 * 96
    roles = {
        "input": SEMANTIC_COLORS["neutral_mid"],
        "assumption": SEMANTIC_COLORS["secondary"],
        "calculation": SEMANTIC_COLORS["primary"],
        "evidence": SEMANTIC_COLORS["feasible"],
        "limitation": SEMANTIC_COLORS["infeasible"],
    }
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_mm}mm" '
            f'height="{height_mm}mm" viewBox="0 0 {width:.3f} {height:.3f}">'
        ),
        '<defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" fill="#67737D"/></marker></defs>',
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
    ]
    for edge in edges:
        source_id, target_id = str(edge["source"]), str(edge["target"])
        if source_id not in by_id or target_id not in by_id:
            raise ValueError(f"unknown academic SVG edge endpoint: {source_id}, {target_id}")
        x1, y1 = _point(by_id[source_id], width, height)
        x2, y2 = _point(by_id[target_id], width, height)
        lines.append(
            f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="#67737D" stroke-width="1.3" marker-end="url(#arrow)"/>'
        )
        if edge.get("label"):
            lines.append(
                f'<text x="{(x1 + x2) / 2:.3f}" y="{(y1 + y2) / 2 - 7:.3f}" text-anchor="middle" font-family="Arial, Microsoft YaHei, sans-serif" font-size="9" fill="#67737D">{html.escape(str(edge["label"]))}</text>'
            )
    for node_id, node in by_id.items():
        x, y = _point(node, width, height)
        color = roles.get(str(node.get("role", "calculation")), SEMANTIC_COLORS["primary"])
        lines.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="7" fill="{color}"/>')
        lines.append(
            f'<text x="{x:.3f}" y="{y + 22:.3f}" text-anchor="middle" font-family="Arial, Microsoft YaHei, sans-serif" font-size="10" fill="#27313A">{html.escape(str(node.get("label", node_id)))}</text>'
        )
    if scene.get("limitation"):
        lines.append(
            f'<text x="{width / 2:.3f}" y="{height - 8:.3f}" text-anchor="middle" font-family="Arial, Microsoft YaHei, sans-serif" font-size="9" fill="#B84C43">{html.escape(str(scene["limitation"]))}</text>'
        )
    lines.append("</svg>")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "schema_version": 1,
        "backend": "academic_svg",
        "width_mm": width_mm,
        "height_mm": height_mm,
        "output": output.name,
        "sha256": sha256_file(output),
        "scene_sha256": hashlib.sha256(
            json.dumps(scene, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
    }
