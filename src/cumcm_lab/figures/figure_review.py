"""Structural checks, actual SVG rendering and paper-size review evidence.

Automated checks cannot certify scientific truth or visual quality. A reviewer
must inspect rendered outputs and bind explicit observations to their hashes.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .composition_style import load_intent, read_json, write_json
from .editable_svg import _line_width, render_scene, tag, text
from .qa import _inspect_single_export_bundle
from .spec import sha256_file
from .style import resolve_language


def _page_text(
    root: ET.Element,
    label: str,
    y: float,
    *,
    size: int = 10,
    language: str = "zh",
) -> float:
    """Wrap page prose, retaining the same tested CJK/math text runs as the SVG."""
    lines = []
    for paragraph in label.split("\n"):
        if language == "en" and " " in paragraph:
            words = paragraph.split(" ")
            line = ""
            for word in words:
                candidate = f"{line} {word}".strip() if line else word
                if line and _line_width(candidate, size) > 511:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            lines.append(line)
            continue
        line, advance = "", 0.0
        for char in paragraph:
            width = _line_width(char, size)
            if line and advance + width > 511:
                lines.append(line)
                line, advance = "", 0.0
            line += char
            advance += width
        lines.append(line)
    text(root, "\n".join(lines), 42, y, size=size, anchor="start")
    return y + (len(lines) - 1) * size * 1.35 + size * .3


def review(
    intent_path: Path,
    output: Path,
    *,
    language: str | None = None,
    contest: str | None = None,
) -> dict:
    import cairosvg
    import pymupdf

    # The caller-supplied current intent is checked as well as the build snapshot.
    current, _, _ = load_intent(intent_path)
    intent, science, _ = load_intent(output / "intent.json")
    current["science_source"]["path"] = "science.json"
    if current != intent:
        raise ValueError("Review intent differs from the current build intent")
    concept = read_json(output / "concept.json")
    manifest = read_json(output / "build.json")
    from .figure_candidates import verify_selection
    verify_selection(concept, output / "concept.json", intent, science)
    findings = []
    for name, digest in manifest["inputs"].items():
        if sha256_file(output / name) != digest:
            findings.append(f"BUILD_INPUT_CHANGED:{name}")
    svg_path = output / "figure.svg"
    svg = svg_path.read_text(encoding="utf-8")
    if sha256_file(svg_path) != manifest["svg_sha256"]:
        findings.append("SVG_CHANGED_AFTER_BUILD")
    root = ET.fromstring(svg)
    if root.findall(".//" + tag("image")):
        findings.append("RASTER_CONTENT_UNSUPPORTED_IN_V1")
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    if len(ids) != len(set(ids)):
        findings.append("DUPLICATE_EDITABLE_ID")
    for key in intent["required_objects"]:
        if f"object-{key}" not in ids:
            findings.append(f"MISSING_OBJECT:{key}")
    for key in intent["required_relations"]:
        if f"relation-{key}" not in ids or f"arrow-{key}" not in ids:
            findings.append(f"MISSING_RELATION:{key}")
    if svg != render_scene(intent, science, concept):
        findings.append("SVG_DIFFERS_FROM_SCIENTIFIC_SOURCE_AND_COMPOSITION")
    boxes = list(concept["elements"].items())
    for index, (key, a) in enumerate(boxes):
        for other, b in boxes[index + 1:]:
            if min(a[0]+a[2],b[0]+b[2]) > max(a[0],b[0]) and min(a[1]+a[3],b[1]+b[3]) > max(a[1],b[1]):
                findings.append(f"OBJECT_BOX_OVERLAP:{key}:{other}")
    report = {"schema_version": 1, "automated_passed": not findings,
              "findings": findings, "scientific_scope": "source fidelity and declared relationships, not a proof audit",
              "visual_review": "PENDING_RENDERED_INSPECTION", "status": "CANDIDATE"}
    if findings:
        write_json(output / "review.json", report)
        return report
    pdf_path, png_path = output / "figure.pdf", output / "preview.png"
    cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), write_to=str(pdf_path))
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png_path), scale=2)
    with pymupdf.open(pdf_path) as figure_pdf:
        width_pt = concept["width_mm"] * 72 / 25.4
        height_pt = width_pt * concept["height"] / concept["width"]
        target = pymupdf.Rect(42, 173, 42 + width_pt, 173 + height_pt)
        if target.x1 > 553 or target.y1 > 750:
            raise ValueError("Figure exceeds the declared A4 preview area")
        page_svg = ET.Element(tag("svg"), {"viewBox": "0 0 595.276 841.89",
                                           "width": "595.276pt", "height": "841.89pt"})
        lang = resolve_language(language, contest=contest, context=intent)
        if lang == "zh" and language is None and contest is None and "language" not in intent and "contest" not in intent:
            lang = resolve_language(None, context=science)
        sheet_title = (
            "QIMEN / Scientific Figure Workflow Review"
            if lang == "en"
            else "QIMEN / 科研图表流程验收"
        )
        sheet_subtitle = (
            "Candidate preview sheet for paper-scale inspection; not formal publication approval."
            if lang == "en"
            else "候选示例页；用于最终尺寸检查，不代表正式论文批准。"
        )
        _page_text(page_svg, sheet_title, 47, size=14, language=lang)
        _page_text(page_svg, sheet_subtitle, 76, language=lang)
        if _page_text(page_svg, intent["reader_task"], 111, language=lang) > 157:
            raise ValueError("Reader task does not fit the paper preview")
        if _page_text(page_svg, science["caption"], target.y1 + 28, language=lang) > 806:
            raise ValueError("Caption does not fit the paper preview")
        # Reuse the SVG font runs: the built-in PDF CJK font drops math glyphs.
        page_bytes = cairosvg.svg2pdf(bytestring=ET.tostring(page_svg))
        page_doc = pymupdf.open(stream=page_bytes, filetype="pdf")
        page = page_doc[0]
        page.show_pdf_page(target, figure_pdf, 0)
        page_doc.save(output / "page.pdf", deflate=True)
        page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(output / "page.png")
        # Measure actual rendered figure text at the final embedded scale.
        spans = [span for block in figure_pdf[0].get_text("dict")["blocks"]
                 for line in block.get("lines", []) for span in line["spans"] if span["text"].strip()]
        scale = target.width / figure_pdf[0].rect.width
        minimum = min((span["size"] * scale for span in spans), default=0)
        clipped = [span["text"] for span in spans
                   if not (figure_pdf[0].rect + (-1, -1, 1, 1)).contains(pymupdf.Rect(span["bbox"]))]
        if minimum < intent["page_target"]["minimum_text_pt"] - 0.05:
            findings.append(f"PAPER_TEXT_TOO_SMALL:{minimum:.2f}pt")
        if clipped:
            findings.append("TEXT_OUTSIDE_FIGURE:" + ",".join(clipped))
        if not spans:
            findings.append("NO_EXTRACTABLE_RENDERED_TEXT")
        page_doc.close()
    bundle = _inspect_single_export_bundle([svg_path, pdf_path, png_path]).to_dict()
    if not bundle["passed"]:
        findings.extend(item["code"] for item in bundle["findings"] if item["severity"] == "error")
    report.update({"automated_passed": not findings, "findings": findings,
                   "page": {"width_mm": concept["width_mm"], "minimum_text_pt": minimum,
                            "text_spans": len(spans), "clipped_text": clipped},
                   "export_qa": bundle,
                   "artifacts": {name: sha256_file(output / name) for name in
                                 ("figure.svg", "figure.pdf", "preview.png", "page.pdf", "page.png")}})
    write_json(output / "review.json", report)
    return report


def record_rendered_review(output: Path, *, reviewer: str, observations: dict) -> dict:
    """Call only after inspecting figure AND page, never to auto-approve a render."""
    report = read_json(output / "review.json")
    if not report["automated_passed"]:
        raise ValueError("Fix automated findings before recording rendered acceptance")
    manifest = read_json(output / "build.json")
    for name, digest in manifest["inputs"].items():
        if sha256_file(output / name) != digest:
            raise ValueError(f"Build input changed: {name}")
    for name, digest in report["artifacts"].items():
        if sha256_file(output / name) != digest:
            raise ValueError(f"Rendered evidence changed: {name}")
    for key in ("science", "visual", "editability", "paper_page"):
        if not observations.get(key):
            raise ValueError(f"Missing review observation: {key}")
    report["visual_review"] = {"reviewer": reviewer, "observations": observations,
                               "artifact_hashes": report["artifacts"]}
    report["status"] = "REVIEWED_CANDIDATE"
    write_json(output / "review.json", report)
    return report
