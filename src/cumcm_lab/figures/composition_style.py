"""Optional visual regions; headings remain bound to the science document."""
from __future__ import annotations

import io
import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from typing import Any

from .spec import sha256_file
from .style import PROFILES, SEMANTIC_COLORS, publication_style

FIGURE_TYPES = {"overview", "mathematical", "composite"}

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_intent(path: Path) -> tuple[dict, dict, Path]:
    intent = read_json(path)
    if intent.get("schema_version") != 1 or intent.get("figure_type") not in FIGURE_TYPES:
        raise ValueError("Expected figure workflow v1: overview, mathematical or composite")
    for key in ("figure_id", "message", "reader_task", "original_idea", "acceptance"):
        if not intent.get(key):
            raise ValueError(f"Missing intent: {key}")
    source = (path.parent / intent["science_source"]["path"]).resolve()
    if sha256_file(source) != intent["science_source"]["sha256"]:
        raise ValueError("Scientific source changed: refresh intent after reviewing the change")
    science = read_json(source)
    objects, relations = science["objects"], science.get("relations", {})
    required = intent["required_objects"]
    if not required or set(required) != set(objects):
        raise ValueError("Required objects must exactly describe the selected scientific content")
    if set(intent["required_relations"]) != set(relations):
        raise ValueError("Required relations differ from selected scientific content")
    for key, relation in relations.items():
        if relation["source"] not in objects or relation["target"] not in objects:
            raise ValueError(f"Unknown endpoint in relation {key}")
    for key, obj in objects.items():
        if obj["kind"] not in {"node", "geometry", "plot"}:
            raise ValueError(f"Unsupported v1 object {key}: {obj['kind']}")
        if not obj.get("label") or not obj.get("provenance"):
            raise ValueError(f"Missing label/source explanation: {key}")
    layers = intent["layout_hints"]["layers"]
    flattened = [key for layer in layers for key in layer]
    if sorted(flattened) != sorted(required):
        raise ValueError("Composition layers must contain each required object exactly once")
    return intent, science, source


def tag(name: str) -> str:
    return f"{{{NS}}}{name}"


def add(parent: ET.Element, name: str, **attrs) -> ET.Element:
    return ET.SubElement(parent, tag(name), {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def _font_runs(label):
    # CairoSVG does not apply Matplotlib's per-glyph font fallback. Keep CJK and
    # mathematical Unicode in explicit text runs instead of emitting tofu.
    runs = []
    for char in label:
        family = "Microsoft YaHei" if ord(char) >= 0x2E80 else "DejaVu Sans"
        if runs and runs[-1][0] == family:
            runs[-1] = (family, runs[-1][1] + char)
        else:
            runs.append((family, char))
    return runs


def _line_width(label, size):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextToPath
    measure = TextToPath()
    return sum(measure.get_text_width_height_descent(value, FontProperties(family=family, size=size), False)[0]
               for family, value in _font_runs(label))


def text(parent: ET.Element, label: str, x: float, y: float, *, size=18, anchor="middle", **attrs):
    element = add(parent, "text", x=x, y=y, font_size=size, text_anchor="start", **attrs)
    for index, line in enumerate(label.split("\n")):
        cursor = x - _line_width(line, size) / 2 if anchor == "middle" else x
        for family, value in _font_runs(line):
            span = add(element, "tspan", x=cursor, y=y + index * size * 1.35, font_family=family)
            span.text = value
            cursor += _line_width(value, size)
    return element


def dock(box, toward):
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == dy == 0:
        raise ValueError("Connected object centers coincide")
    scale = 1 / max(abs(dx) / (w / 2), abs(dy) / (h / 2))
    return cx + dx * scale, cy + dy * scale


def draw_regions(root, science: dict, concept: dict) -> None:
    seen, ids = [], set()
    for region in concept.get("regions", []):
        if set(region) != {"id", "box", "members", "heading_key", "role"}:
            raise ValueError("Region contains unsupported fields")
        key = region["id"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key) or key in ids:
            raise ValueError("Region IDs must be stable and unique")
        ids.add(key)
        box = region["box"]
        if len(box) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in box):
            raise ValueError("Invalid region bounds")
        x, y, w, h = box
        if w <= 0 or h <= 0 or x < 0 or y < 95 or x + w > concept["width"] or y + h > concept["height"] - 45:
            raise ValueError("Region outside content area")
        if region["role"] not in SEMANTIC_COLORS:
            raise ValueError("Unknown region palette role")
        heading = science.get("section_titles", {}).get(region["heading_key"])
        if not isinstance(heading, str) or not heading:
            raise ValueError("Region heading must come from scientific display content")
        if _line_width(heading, 18) > w - 28:
            raise ValueError("Region heading exceeds available width")
        for member in region["members"]:
            if member not in concept["elements"]:
                raise ValueError("Region names unknown scientific object")
            bx, by, bw, bh = concept["elements"][member]
            if bx < x or by < y + 42 or bx + bw > x + w or by + bh > y + h:
                raise ValueError(f"Region does not contain member below its heading: {member}")
            seen.append(member)
        group = add(root, "g", id=f"region-{key}", data_layout_source="selected-composition",
                    data_source_pointer=f"/section_titles/{region['heading_key']}")
        color = SEMANTIC_COLORS[region["role"]]
        add(group, "rect", x=x, y=y, width=w, height=h, rx=12, fill=color, fill_opacity=.075)
        add(group, "line", x1=x+14, y1=y+39, x2=x+w-14, y2=y+39, stroke=color, stroke_width=1)
        text(group, heading, x+14, y+27, size=18, anchor="start", fill=color)
    if seen and (len(seen) != len(set(seen)) or set(seen) != set(science["objects"])):
        raise ValueError("Visual regions must partition scientific objects")


def _geometry(parent, obj, box):
    x, y, w, h = box
    xmin, xmax, ymin, ymax = obj["domain"]
    scale = min((w - 100) / (xmax - xmin), (h - 100) / (ymax - ymin))
    ox, oy = x + (w - scale * (xmax - xmin)) / 2, y + (h - scale * (ymax - ymin)) / 2

    def project(point):
        return ox + (point[0] - xmin) * scale, oy + (ymax - point[1]) * scale

    for index, item in enumerate(obj["primitives"]):
        group = add(parent, "g", id=f"{parent.get('id')}--{item['id']}",
                    data_source_pointer=f"{parent.get('data-source-pointer')}/primitives/{index}")
        color = SEMANTIC_COLORS.get(item.get("role", "primary"), SEMANTIC_COLORS["primary"])
        common = {"stroke": color, "stroke_width": 2}
        if item["kind"] in {"polygon", "polyline"}:
            points = " ".join(f"{a:.4f},{b:.4f}" for a, b in map(project, item["points"]))
            add(group, item["kind"], points=points,
                fill=SEMANTIC_COLORS["primary_light"] if item["kind"] == "polygon" else "none", **common)
        elif item["kind"] == "line":
            a, b = project(item["start"]), project(item["end"])
            add(group, "line", x1=a[0], y1=a[1], x2=b[0], y2=b[1], **common)
        elif item["kind"] == "circle":
            a = project(item["center"])
            add(group, "circle", cx=a[0], cy=a[1], r=item["radius"] * scale, fill="white" if item.get("open_endpoint") else "none", **common)
        elif item["kind"] == "point":
            a = project(item["at"])
            add(group, "circle", cx=a[0], cy=a[1], r=5, fill=color, **common)
        elif item["kind"] != "label":
            raise ValueError(f"Unsupported mathematical primitive: {item['kind']}")
        if item.get("label"):
            a = project(item["label_at"])
            text(group, item["label"], *a, size=18, fill=SEMANTIC_COLORS["neutral_dark"])


def _plot(parent, obj, box, page_width, page_mm):
    import matplotlib.pyplot as plt
    from .templates import render_template

    x, y, w, h = box
    profile = replace(PROFILES["single_column"], width_mm=page_mm * w / page_width,
                      height_mm=page_mm * h / page_width, font_size_pt=8.5)
    with publication_style(profile):
        figure = render_template(obj["template"], obj["data"], profile)
        buffer = io.BytesIO()
        try:
            figure.savefig(buffer, format="svg", metadata={"Date": None, "Creator": "QIMEN"})
        finally:
            plt.close(figure)
    panel = ET.fromstring(buffer.getvalue())
    prefix = parent.get("id") + "--"
    ids = {e.get("id"): prefix + e.get("id") for e in panel.iter() if e.get("id")}
    for element in panel.iter():
        for key, value in list(element.attrib.items()):
            if key == "id":
                element.set(key, ids[value])
            else:
                for old, new in ids.items():
                    value = value.replace(f"url(#{old})", f"url(#{new})")
                    if value == f"#{old}":
                        value = f"#{new}"
                element.set(key, value)
    for label in panel.iter(tag("text")):
        if label.text:
            original = label.text
            label.text = None
            for family, value in _font_runs(original):
                span = add(label, "tspan", font_family=family)
                span.text = value
    for metadata in list(panel.findall(tag("metadata"))):
        panel.remove(metadata)
    panel.set("x", str(x)); panel.set("y", str(y))
    panel.set("width", str(w)); panel.set("height", str(h))
    parent.append(panel)


def render_scene(intent: dict, science: dict, concept: dict) -> str:
    if concept.get("schema_version") != 1 or concept.get("figure_id") != intent["figure_id"]:
        raise ValueError("Composition does not belong to this figure intent")
    if concept.get("figure_type", intent["figure_type"]) != intent["figure_type"]:
        raise ValueError("Composition figure type differs from intent")
    placements = concept["elements"]
    if set(placements) != set(science["objects"]):
        raise ValueError("Composition must place every scientific object exactly once")
    if set(concept.get("relations", {})) - set(science.get("relations", {})):
        raise ValueError("Composition introduces unknown scientific relations")
    width, height = concept["width"], concept["height"]
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in (width, height, concept["width_mm"])):
        raise ValueError("Canvas and paper dimensions must be finite and positive")
    for key, box in placements.items():
        if len(box) != 4 or not all(math.isfinite(v) for v in box):
            raise ValueError(f"Invalid object bounds: {key}")
        x, y, w, h = box
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
            raise ValueError(f"Object outside canvas: {key}")
    for key in (*science["objects"], *science.get("relations", {})):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key):
            raise ValueError(f"Expected a named SVG object ID: {key}")
    root = ET.Element(tag("svg"), {
        "viewBox": f"0 0 {width} {height}", "width": f"{concept['width_mm']}mm",
        "height": f"{concept['width_mm'] * height / width}mm",
        "font-family": "Microsoft YaHei, DejaVu Sans, sans-serif",
        "fill": SEMANTIC_COLORS["neutral_dark"],
    })
    title = add(root, "title"); title.text = intent["message"]
    desc = add(root, "desc"); desc.text = intent["reader_task"]
    add(root, "rect", width=width, height=height, fill="white")
    defs = add(root, "defs")
    marker = add(defs, "marker", id="relation-arrow", markerWidth=8, markerHeight=8,
                 refX=7, refY=4, orient="auto", markerUnits="userSpaceOnUse")
    add(marker, "path", d="M0,0 L8,4 L0,8 Z", fill=SEMANTIC_COLORS["neutral_mid"])
    text(root, science["title"], 40, 43, size=25, anchor="start", font_weight=600, id="figure-title")
    text(root, science["subtitle"], 40, 77, size=17, anchor="start", fill=SEMANTIC_COLORS["neutral_mid"], id="figure-subtitle")
    draw_regions(root, science, concept)
    for key, relation in science.get("relations", {}).items():
        start, end = placements[relation["source"]], placements[relation["target"]]
        via = concept.get("relations", {}).get(key, {}).get("via", [])
        route = concept.get("relations", {}).get(key, {})
        if set(route) - {"via", "label_at"}:
            raise ValueError("Arrow layout cannot supply scientific content")
        for point in [*via, *([route["label_at"]] if "label_at" in route else [])]:
            if len(point) != 2 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in point):
                raise ValueError("Invalid arrow coordinates")
            if not (0 <= point[0] <= width and 0 <= point[1] <= height):
                raise ValueError("Arrow waypoint outside canvas")
        a = dock(start, via[0] if via else (end[0] + end[2] / 2, end[1] + end[3] / 2))
        b = dock(end, via[-1] if via else (start[0] + start[2] / 2, start[1] + start[3] / 2))
        group = add(root, "g", id=f"relation-{key}", data_source=relation["source"],
                    data_target=relation["target"], data_source_pointer=f"/relations/{key}")
        points = [a, *via, b]
        path = "M " + " L ".join(f"{p[0]:.4f},{p[1]:.4f}" for p in points)
        add(group, "path", id=f"arrow-{key}", d=path, fill="none", stroke=SEMANTIC_COLORS["neutral_mid"],
            stroke_width=2, marker_end="url(#relation-arrow)")
        if relation.get("label"):
            label_at = concept.get("relations", {}).get(key, {}).get("label_at",
                       [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 12])
            text(group, relation["label"], *label_at, size=16, id=f"label-{key}")
    for key, obj in science["objects"].items():
        group = add(root, "g", id=f"object-{key}", data_source_pointer=f"/objects/{key}", data_kind=obj["kind"])
        x, y, w, h = placements[key]
        if obj["kind"] == "node":
            color = SEMANTIC_COLORS.get(obj.get("role", "primary"), SEMANTIC_COLORS["primary"])
            add(group, "rect", id=f"shape-{key}", x=x, y=y, width=w, height=h, rx=8,
                fill="white", stroke=color, stroke_width=2)
            add(group, "rect", x=x, y=y + 10, width=4, height=h - 20, fill=color)
            lines = len(obj["label"].split("\n"))
            if max(_line_width(line, 18) for line in obj["label"].split("\n")) > w - 12:
                raise ValueError(f"Node label exceeds its box: {key}; revise line breaks or composition")
            text(group, obj["label"], x + w / 2, y + h / 2 - (lines - 1) * 12 + 6,
                 size=18, id=f"label-{key}")
        elif obj["kind"] == "geometry":
            _geometry(group, obj, placements[key])
        else:
            _plot(group, obj, placements[key], width, concept["width_mm"])
    text(root, science["footer"], 40, height - 28, size=16, anchor="start", id="figure-footer")
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"

