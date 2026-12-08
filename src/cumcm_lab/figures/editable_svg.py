"""Build semantic, editable SVG objects from source content and a composition.

Compositions contain placement only. Labels, geometry and plot data are always
read from the hash-bound science document. No raster tracing or image wrapper.
"""
from __future__ import annotations

import copy
import shutil
from pathlib import Path

from .composition_style import (
    NS,
    _font_runs,
    _geometry,
    _line_width,
    _plot,
    add,
    dock,
    draw_regions,
    load_intent,
    read_json,
    render_scene,
    tag,
    text,
    write_json,
)
from .figure_candidates import fingerprint, snapshot_selection, verify_selection
from .spec import sha256_file
from .style import PROFILES, SEMANTIC_COLORS, publication_style


def build(intent_path: Path, concept_path: Path, output: Path) -> dict:
    intent, science, source = load_intent(intent_path)
    concept = read_json(concept_path)
    evidence = verify_selection(concept, concept_path, intent, science)
    svg = render_scene(intent, science, concept)
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source, output / "science.json")
    snapshot = copy.deepcopy(intent)
    snapshot["science_source"]["path"] = "science.json"
    write_json(output / "intent.json", snapshot)
    reference_files = snapshot_selection(evidence, output) if evidence else []
    if evidence:
        concept["candidate_binding"]["path"] = "reference/selection.json"
    write_json(output / "concept.json", concept)
    (output / "figure.svg").write_text(svg, encoding="utf-8")
    manifest = {
        "schema_version": 1, "status": "CANDIDATE", "image_model_called": False,
        "inputs": {name: sha256_file(output / name) for name in ["science.json", "intent.json", "concept.json", *reference_files]},
        "svg_sha256": sha256_file(output / "figure.svg"), "raster_components": [],
        "editable_groups": [{"id": f"object-{key}", "source_pointer": f"/objects/{key}",
                             "source_sha256": sha256_file(source), "provenance": value["provenance"]}
                            for key, value in science["objects"].items()],
        "relations": [{"id": f"relation-{key}", "source_pointer": f"/relations/{key}", **value}
                      for key, value in science.get("relations", {}).items()],
        "limit": "Local figure candidate; existing FigureSpec/evidence/delivery approval still required.",
    }
    if evidence:
        selected = evidence["selected"]
        candidate_index = evidence["catalog"]["candidates"].index(selected)
        manifest["candidate"] = {
            "candidate_id": selected["candidate_id"],
            "origin": selected["origin"], "reference_usage": concept["reference_usage"],
            "image": selected.get("image"), "image_model_called_by_pipeline": False,
            "host_image_generation_reported": selected["origin"]["kind"] == "host-image-tool",
            "comparison": evidence["selection"]["decision"],
            "layout_sha256": fingerprint(selected["layout"]),
            "element_origins": {
                key: {"content": f"science.json#/objects/{key}",
                      "placement": f"reference/candidates.json#/candidates/{candidate_index}/layout/elements/{key}"}
                for key in science["objects"]},
            "relation_authority": "science.json#/relations; candidate supplies routing only",
        }
    write_json(output / "build.json", manifest)
    return manifest

