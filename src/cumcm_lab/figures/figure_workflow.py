"""Intent and composition planning for candidate scientific SVGs.

This workflow prepares figure candidates; it does not grant scientific approval.
Reference metadata affects composition descriptions only, never source content.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .composition_style import FIGURE_TYPES, load_intent, read_json, write_json
from .spec import sha256_file
from .style import resolve_language


def _concept_description(figure_type: str, language: str) -> str:
    if language == "en":
        if figure_type == "overview":
            return "Branching layout highlighting mathematical and experimental verification paths"
        if figure_type == "mathematical":
            return "Centered mathematical domain preserving boundary and vertex annotations"
        return "Schematic panel explaining update dynamics paired with empirical data panel"
    if figure_type == "overview":
        return "以关系分支突出数学检查和实验检查"
    if figure_type == "mathematical":
        return "数学主体居中、保留边界和顶点标注"
    return "示意解释更新过程，数据面板展示实际运行结果"


def propose_concepts(
    intent: dict,
    science: dict,
    reference: dict | None = None,
    *,
    language: str | None = None,
    contest: str | None = None,
) -> list[dict]:
    """Produce one or two concrete layouts; an external image model is never implied."""
    lang = resolve_language(language, contest=contest, context=intent)
    if lang == "zh" and language is None and contest is None and "language" not in intent and "contest" not in intent:
        lang = resolve_language(None, context=science)
    layers = intent["layout_hints"]["layers"]
    concepts = []
    extra_geometry = [key for key, obj in science["objects"].items() if obj["kind"] == "geometry"] if intent["figure_type"] == "overview" else []
    orientations = ("horizontal",) if extra_geometry else ("horizontal", "vertical")
    if reference and reference.get("preferred_orientation") == "vertical":
        orientations = tuple(reversed(orientations))
    for orientation in orientations:
        width, height = (1000, 570) if orientation == "horizontal" else (800, 860)
        positions = {}
        if intent["figure_type"] == "composite":
            panels = [k for k, o in science["objects"].items() if o["kind"] != "node"]
            nodes = [k for k in intent["required_objects"] if k not in panels]
            if orientation == "horizontal":
                for i, key in enumerate(nodes):
                    positions[key] = [48, 120 + i * 108, 280, 76]
                for i, key in enumerate(panels):
                    positions[key] = [405, 110 + i * 390 / len(panels), 550, 350 / len(panels)]
            else:
                for i, key in enumerate(nodes):
                    positions[key] = [32 + i * 750 / len(nodes), 120, 690 / len(nodes), 90]
                for i, key in enumerate(panels):
                    positions[key] = [65, 290 + i * 460 / len(panels), 670, 430 / len(panels)]
        elif intent["figure_type"] == "mathematical":
            for i, key in enumerate(intent["required_objects"]):
                positions[key] = [80, 115 + i * (height - 190) / len(science["objects"]),
                                  width - 160, (height - 220) / len(science["objects"])]
        else:
            node_layers = [[key for key in layer if key not in extra_geometry] for layer in layers]
            node_layers = [layer for layer in node_layers if layer]
            if extra_geometry:
                height = 750
                for index, key in enumerate(extra_geometry):
                    positions[key] = [110 + index * 780 / len(extra_geometry), 470, 750 / len(extra_geometry), 210]
            for layer_index, layer in enumerate(node_layers):
                for row, key in enumerate(layer):
                    if orientation == "horizontal":
                        cell = 920 / len(node_layers)
                        positions[key] = [40 + layer_index * cell, 155 + row * 150,
                                          cell - 32, 96]
                        if len(layer) == 1:
                            positions[key][1] += 75
                    else:
                        cell = 720 / len(layer)
                        positions[key] = [40 + row * cell, 135 + layer_index * 145,
                                          cell - 26, 90]
        concepts.append({
            "schema_version": 1, "id": orientation,
            "figure_id": intent["figure_id"], "figure_type": intent["figure_type"],
            "description": _concept_description(intent["figure_type"], lang),
            "reading_direction": "left-to-right" if orientation == "horizontal" else "top-to-bottom",
            "visual_focus": intent["reader_task"],
            "width": width, "height": height, "width_mm": intent["page_target"]["width_mm"],
            "elements": positions, "relations": {},
            "reference": copy.deepcopy(reference),
            "reference_usage": "composition-description-only" if reference else "none",
            "image_model_called": False,
        })
    return concepts


def prepare(
    intent_path: Path,
    output: Path,
    reference_path: Path | None = None,
    *,
    language: str | None = None,
    contest: str | None = None,
) -> list[dict]:
    intent, science, _ = load_intent(intent_path)
    reference = read_json(reference_path) if reference_path else None
    if reference is not None:
        if not reference.get("description") or not reference.get("borrow"):
            raise ValueError("Reference metadata requires description and borrowed visual aspects")
        reference = {"description": reference["description"], "borrow": reference["borrow"],
                     "metadata_sha256": sha256_file(reference_path),
                     "preferred_orientation": reference.get("preferred_orientation")}
    output.mkdir(parents=True, exist_ok=True)
    concepts = propose_concepts(
        intent,
        science,
        reference,
        language=language,
        contest=contest,
    )
    write_json(output / "concepts.json", concepts)
    return concepts


def main() -> int:
    import argparse
    from .editable_svg import build
    from .figure_review import review

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("concept", "build", "review"))
    parser.add_argument("--intent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--concept", type=Path, help="One selected/authored composition JSON")
    parser.add_argument("--language", default=None, help="Output language ('zh' or 'en')")
    parser.add_argument("--contest", default=None, help="Contest code (e.g. CUMCM, APMCM, MCM)")
    args = parser.parse_args()
    if args.stage == "concept":
        prepare(
            args.intent,
            args.output,
            args.reference,
            language=args.language,
            contest=args.contest,
        )
    elif args.stage == "build":
        if args.concept is None:
            parser.error("build requires --concept")
        build(args.intent, args.concept, args.output)
    else:
        report = review(
            args.intent,
            args.output,
            language=args.language,
            contest=args.contest,
        )
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report["automated_passed"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
