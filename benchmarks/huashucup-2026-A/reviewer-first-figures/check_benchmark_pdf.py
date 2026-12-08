"""Validate the assembled benchmark PDF and bind it to a page-by-page visual review."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from PIL import Image
from pypdf import PdfReader


EXPECTED_PAGE_MARKERS = (
    "Reviewer-First Scientific Figure Capability",
    "Reviewer-first 图形规划",
    "Q1 证书优先",
    "Q2 结论与不确定性",
    "Q3 阈值与异质性",
    "Q4 候选与边界",
    "旧版与 Reviewer-first 版",
    "可复现性、自动 QA 与声明边界",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--rendered-pages", type=Path, required=True)
    parser.add_argument("--visual-review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def check_pdf(pdf: Path, rendered_pages: Path, visual_review_path: Path) -> dict[str, Any]:
    pdf_hash = sha256_file(pdf)
    reader = PdfReader(str(pdf))
    findings: list[dict[str, str]] = []
    if len(reader.pages) != 8:
        findings.append({"code": "PAGE_COUNT", "severity": "error", "message": f"expected 8 pages, found {len(reader.pages)}"})

    page_metrics = []
    for index, page in enumerate(reader.pages, start=1):
        width_mm = float(page.mediabox.width) * 25.4 / 72.0
        height_mm = float(page.mediabox.height) * 25.4 / 72.0
        text = page.extract_text() or ""
        expected = EXPECTED_PAGE_MARKERS[index - 1] if index <= len(EXPECTED_PAGE_MARKERS) else ""
        if expected and expected not in text:
            findings.append({"code": "TEXT_MARKER", "severity": "error", "message": f"page {index} lacks marker {expected!r}"})
        if abs(width_mm - 210.0) > 0.5 or abs(height_mm - 297.0) > 0.5:
            findings.append({"code": "PAGE_SIZE", "severity": "error", "message": f"page {index} is {width_mm:.2f} x {height_mm:.2f} mm"})
        page_metrics.append({"page": index, "width_mm": round(width_mm, 3), "height_mm": round(height_mm, 3), "text_characters": len(text)})

    rendered = sorted(rendered_pages.glob("page-*.png"))
    if len(rendered) != len(reader.pages):
        findings.append({"code": "RENDER_COUNT", "severity": "error", "message": f"expected {len(reader.pages)} rendered pages, found {len(rendered)}"})
    render_metrics = []
    for path in rendered:
        with Image.open(path) as image:
            width, height = image.size
        if width < 1100 or height < 1600:
            findings.append({"code": "RENDER_RESOLUTION", "severity": "error", "message": f"{path.name} is only {width} x {height} px"})
        render_metrics.append({"path": str(path.resolve()), "pixels": [width, height], "bytes": path.stat().st_size})

    visual = json.loads(visual_review_path.read_text(encoding="utf-8"))
    if visual.get("pdf_sha256") != pdf_hash:
        findings.append({"code": "VISUAL_REVIEW_HASH", "severity": "error", "message": "visual review is not bound to this PDF hash"})
    visual_pages = visual.get("pages", [])
    if len(visual_pages) != len(reader.pages) or not all(item.get("passed") is True for item in visual_pages):
        findings.append({"code": "VISUAL_REVIEW_INCOMPLETE", "severity": "error", "message": "all PDF pages require an explicit passing visual review"})

    return {
        "schema_version": 1,
        "pdf": str(pdf.resolve()),
        "pdf_sha256": pdf_hash,
        "pdf_bytes": pdf.stat().st_size,
        "passed": not any(item["severity"] == "error" for item in findings),
        "findings": findings,
        "page_metrics": page_metrics,
        "render_metrics": render_metrics,
        "visual_review": visual,
    }


def main() -> int:
    args = parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite QA report: {args.output}")
    report = check_pdf(args.pdf.resolve(), args.rendered_pages.resolve(), args.visual_review.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PDF_QA_PASSED={str(report['passed']).lower()}")
    print(f"REPORT={args.output.resolve()}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
