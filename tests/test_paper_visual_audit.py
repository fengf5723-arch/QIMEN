from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image

from cumcm_lab import paper_visual_audit as pva


def _make_png_bytes(width: int, height: int, color: tuple[int, int, int] = (40, 90, 160)) -> bytes:
    buf = io.BytesIO()
    with Image.new("RGB", (width, height), color) as img:
        img.save(buf, format="PNG")
    return buf.getvalue()


def _create_clean_pdf(path: Path, *, num_pages: int = 3) -> Path:
    doc = pymupdf.open()
    high_res_png = _make_png_bytes(360, 240, (30, 80, 140))
    try:
        for idx in range(1, num_pages + 1):
            page = doc.new_page(width=595, height=842)
            page.insert_text(
                (72, 96),
                f"Section {idx}: Mathematical Modeling Results and Verification",
                fontsize=14,
            )
            page.insert_text(
                (72, 130),
                "All margins are clean, equations are well spaced, and figures meet DPI targets.",
                fontsize=11,
            )
            if idx == 1:
                # 360x240 px in 1.5x1.0 in box -> 240 DPI (>= 150 DPI).
                page.insert_image(pymupdf.Rect(72, 180, 180, 252), stream=high_res_png)
        doc.save(path)
    finally:
        doc.close()
    return path


def _create_diagnostic_pdf(path: Path) -> Path:
    """Create a 5-page PDF covering clean, blank, edge-bleed, tofu, and low-DPI cases."""
    doc = pymupdf.open()
    try:
        # Page 1: clean normal text page.
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((72, 96), "Page 1: Clean baseline modeling report.", fontsize=13)
        p1.insert_text(
            (72, 128),
            "Well-bounded paragraph with ample 25mm margins on all four sides.",
            fontsize=11,
        )

        # Page 2: completely blank page.
        doc.new_page(width=595, height=842)

        # Page 3: edge-bleeding black rectangle touching right edge.
        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((72, 96), "Page 3: Overflowing table or figure bleeding to edge.", fontsize=12)
        p3.draw_rect(
            pymupdf.Rect(584, 180, 595, 420),
            color=(0, 0, 0),
            fill=(0, 0, 0),
        )

        # Page 4: missing glyph / U+FFFD tofu page via PDF ActualText marked content.
        p4 = doc.new_page(width=595, height=842)
        p4.insert_text((72, 110), "Page 4 broken glyph sample:", fontname="helv", fontsize=13)
        contents_xref = p4.get_contents()[0]
        stream = doc.xref_stream(contents_xref)
        stream += (
            b"\n/Span << /ActualText <FEFF0054006F00660075003A0020FFFDFFFD> >> BDC "
            b"BT /helv 13 Tf 72 680 Td (XX) Tj ET EMC\n"
        )
        doc.update_stream(contents_xref, stream)

        # Page 5: low-DPI raster image (64x64 stretched to 2x2 in = 32 DPI) + tiny 16x16 icon ignored.
        p5 = doc.new_page(width=595, height=842)
        p5.insert_text((72, 96), "Page 5: Raster figure resolution inspection.", fontsize=12)
        low_res_png = _make_png_bytes(64, 64, (20, 60, 120))
        tiny_icon_png = _make_png_bytes(16, 16, (180, 40, 40))
        p5.insert_image(pymupdf.Rect(72, 140, 216, 284), stream=low_res_png)
        p5.insert_image(pymupdf.Rect(260, 140, 404, 284), stream=tiny_icon_png)

        doc.save(path)
    finally:
        doc.close()
    return path


def _create_markup_leak_pdf(path: Path) -> Path:
    """Create a 3-page PDF with safe math/stars, warn-tier markup leaks, and error-tier broken refs."""
    doc = pymupdf.open()
    try:
        # Page 1: safe math powers & statistical significance stars (must NOT trigger).
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((72, 96), "Page 1: Clean math power x**2 + y**3 and (a+b)**2 = 2**10.", fontsize=11)
        p1.insert_text((72, 124), "Table note: * p < 0.05, ** p < 0.01, *** p < 0.001.", fontsize=11)
        p1.insert_text((72, 152), "Score A = 0.78**, Score B = 0.65**. What is the question?", fontsize=11)

        # Page 2: warn-tier Markdown bold & raw label leaks.
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((72, 96), "Equation label leak: (eq:net_rev) and (eq:hub_milp).", fontsize=11)
        p2.insert_text((72, 124), "Figure/table labels: (fig:roc_ci) and (tab:ablation).", fontsize=11)
        p2.insert_text(
            (72, 156),
            "1. **Enforce Booking Limit B* = 70 Seats on 62-Seat Departures:**",
            fontsize=11,
        )

        # Page 3: error-tier broken refs & raw LaTeX command leaks.
        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((72, 96), "See Figure ?? and Table ?? with citation [?] and [??].", fontsize=11)
        p3.insert_text(
            (72, 124),
            r"Raw LaTeX: \ref{fig:1}, \eqref{eq:2}, \cite{knuth84}, \begin{align}, \end{align}, \includegraphics{a.png}",
            fontsize=10,
        )

        doc.save(path)
    finally:
        doc.close()
    return path


def _create_margin_intrusion_pdf(path: Path) -> Path:
    """Create a 3-page PDF testing header/footer exclusion and left/right body margin intrusions."""
    doc = pymupdf.open()
    # 720x360 px in 300x150 pt (4.17x2.08 in) -> 172.8 DPI (>= 150 DPI).
    high_res_png = _make_png_bytes(720, 360, (50, 90, 140))
    try:
        # Page 1: header & footer near top/bottom extending past 12mm left/right -> MUST be excluded.
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((14, 32), "Running Header Close to Left Edge", fontsize=10)
        p1.insert_text((72, 120), "Clean body paragraph safely inside 25.4mm margins.", fontsize=11)
        p1.insert_text((14, 822), "Footer Page 1", fontsize=10)

        # Page 2: body text intruding into left 12mm margin (x0=18pt ~= 6.35mm).
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((18, 220), "Intruding body line starting at 6.35mm from left edge.", fontsize=11)

        # Page 3: wide image intruding into right 12mm margin (x1=580pt -> 5.3mm from right edge, >2mm).
        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((72, 96), "Page 3: Oversized figure intruding into right safety margin.", fontsize=11)
        p3.insert_image(pymupdf.Rect(280, 180, 580, 330), stream=high_res_png)

        doc.save(path)
    finally:
        doc.close()
    return path


def _create_non_embedded_font_pdf(path: Path) -> Path:
    """Create a PDF referencing a non-embedded CJK font (china-s / Heiti) plus Standard-14 Helvetica."""
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 96), "Standard 14 Helvetica line.", fontname="helv", fontsize=12)
        page.insert_text((72, 130), "Non-embedded CJK font line.", fontname="china-s", fontsize=12)
        doc.save(path)
    finally:
        doc.close()
    return path


class PaperVisualAuditTests(unittest.TestCase):
    def test_clean_pdf_passes_and_writes_report_and_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_clean_pdf(root / "clean.pdf", num_pages=3)
            out_dir = root / "audit_out"

            report = pva.audit_pdf_visual(pdf_path, out_dir, dpi=100, cols=2, rows=2)

            self.assertEqual(report["schema_version"], 1)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["page_count"], 3)
            self.assertEqual(report["audited_pages"], [1, 2, 3])
            self.assertEqual(report["findings"], [])
            self.assertEqual(len(report["pages"]), 3)
            self.assertEqual(len(report["contact_sheets"]), 1)
            self.assertTrue(len(report["vision_review_checklist"]) >= 4)
            self.assertFalse(report["strict"])
            self.assertEqual(report["min_margin_mm"], pva.DEFAULT_MIN_MARGIN_MM)
            self.assertGreaterEqual(report["font_audit"]["total_fonts"], 1)
            self.assertEqual(report["font_audit"]["non_embedded_fonts"], [])
            self.assertIn("Helvetica", report["font_audit"]["standard_14_fonts"])

            expected_pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
            self.assertEqual(report["pdf_sha256"], expected_pdf_sha)

            report_file = out_dir / "visual-audit-report.json"
            self.assertTrue(report_file.is_file())
            persisted = json.loads(report_file.read_text(encoding="utf-8"))
            self.assertEqual(persisted["status"], "PASS")
            self.assertEqual(persisted["pdf_sha256"], expected_pdf_sha)

            for idx, page_rec in enumerate(report["pages"], start=1):
                self.assertEqual(page_rec["page_number"], idx)
                self.assertEqual(page_rec["status"], "OK")
                self.assertTrue(Path(page_rec["png_path"]).is_file())
                self.assertAlmostEqual(page_rec["width_mm"], 209.9, delta=0.5)
                self.assertAlmostEqual(page_rec["height_mm"], 297.04, delta=0.5)
                self.assertEqual(page_rec["tofu_count"], 0)
                self.assertEqual(page_rec["low_dpi_images"], [])
                self.assertEqual(page_rec["margin_intrusions"], [])
                self.assertEqual(page_rec["unrendered_markup_hits"], [])
                self.assertEqual(page_rec["non_embedded_fonts"], [])

            sheet = report["contact_sheets"][0]
            sheet_path = Path(sheet["path"])
            self.assertTrue(sheet_path.is_file())
            self.assertEqual(sheet_path.name, "sheet_01_p01-p03.png")
            self.assertEqual(sheet["pages"], [1, 2, 3])
            self.assertEqual(
                sheet["sha256"], hashlib.sha256(sheet_path.read_bytes()).hexdigest()
            )
            with Image.open(sheet_path) as sheet_img:
                self.assertEqual(sheet_img.size, (sheet["width_px"], sheet["height_px"]))

    def test_detects_blank_edge_bleed_tofu_and_low_dpi_accurately(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_diagnostic_pdf(root / "issues.pdf")
            out_dir = root / "audit_issues"

            report = pva.audit_pdf_visual(pdf_path, out_dir, dpi=120, cols=2, rows=2)

            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["page_count"], 5)
            self.assertEqual(len(report["contact_sheets"]), 2)
            self.assertEqual(
                Path(report["contact_sheets"][0]["path"]).name, "sheet_01_p01-p04.png"
            )
            self.assertEqual(report["contact_sheets"][0]["pages"], [1, 2, 3, 4])
            self.assertEqual(
                Path(report["contact_sheets"][1]["path"]).name, "sheet_02_p05-p05.png"
            )
            self.assertEqual(report["contact_sheets"][1]["pages"], [5])

            pages_by_num = {rec["page_number"]: rec for rec in report["pages"]}

            # Page 1: OK
            self.assertEqual(pages_by_num[1]["status"], "OK")
            self.assertEqual(pages_by_num[1]["findings"], [])

            # Page 2: BLANK_PAGE (error)
            self.assertEqual(pages_by_num[2]["status"], "FAIL")
            self.assertLess(pages_by_num[2]["ink_ratio"], pva.BLANK_INK_RATIO_THRESHOLD)
            self.assertIn(
                "BLANK_PAGE", [item["code"] for item in pages_by_num[2]["findings"]]
            )

            # Page 3: MARGIN_CLIP_RISK (error / FAIL)
            self.assertEqual(pages_by_num[3]["status"], "FAIL")
            self.assertGreater(pages_by_num[3]["edge_ink_ratio"], 0.0)
            self.assertIn("right", pages_by_num[3]["clipped_edges"])
            clip_findings = [
                item for item in pages_by_num[3]["findings"] if item["code"] == "MARGIN_CLIP_RISK"
            ]
            self.assertEqual(len(clip_findings), 1)
            self.assertEqual(clip_findings[0]["severity"], "error")

            # Page 4: MISSING_GLYPH_TOFU (error) + rawdict details
            self.assertEqual(pages_by_num[4]["status"], "FAIL")
            self.assertGreaterEqual(pages_by_num[4]["tofu_count"], 2)
            self.assertGreaterEqual(len(pages_by_num[4]["broken_glyph_details"]), 2)
            self.assertIn(
                "MISSING_GLYPH_TOFU", [item["code"] for item in pages_by_num[4]["findings"]]
            )

            # Page 5: LOW_IMAGE_DPI (warning) for 64x64 image only, ignoring 16x16 icon
            self.assertEqual(pages_by_num[5]["status"], "WARN")
            self.assertEqual(len(pages_by_num[5]["low_dpi_images"]), 1)
            self.assertEqual(pages_by_num[5]["low_dpi_images"][0]["width_px"], 64)
            self.assertAlmostEqual(
                pages_by_num[5]["low_dpi_images"][0]["effective_dpi"], 32.0, delta=0.5
            )
            self.assertIn(
                "LOW_IMAGE_DPI", [item["code"] for item in pages_by_num[5]["findings"]]
            )

            # Verify contact sheets contain slate (OK), crimson (FAIL), and amber (WARN) banners.
            sampled: set[tuple[int, int, int]] = set()
            for sheet_meta in report["contact_sheets"]:
                with Image.open(sheet_meta["path"]) as sheet_img:
                    sampled.update(
                        sheet_img.getpixel((x, y))
                        for y in range(0, sheet_img.height, 8)
                        for x in range(0, sheet_img.width, 8)
                    )
            self.assertIn(pva._STATUS_STYLE["OK"][0], sampled)
            self.assertIn(pva._STATUS_STYLE["WARN"][0], sampled)
            self.assertIn(pva._STATUS_STYLE["FAIL"][0], sampled)

    def test_detects_unrendered_markup_and_broken_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_markup_leak_pdf(root / "markup_leaks.pdf")

            # Standard mode: page 1 OK, page 2 WARN (bold/labels), page 3 FAIL (??/[?]/LaTeX).
            report = pva.audit_pdf_visual(pdf_path, root / "out_std", dpi=96)
            pages_by_num = {rec["page_number"]: rec for rec in report["pages"]}

            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(pages_by_num[1]["status"], "OK")
            self.assertEqual(pages_by_num[1]["unrendered_markup_hits"], [])

            self.assertEqual(pages_by_num[2]["status"], "WARN")
            p2_snippets = [hit["snippet"] for hit in pages_by_num[2]["unrendered_markup_hits"]]
            self.assertIn("(eq:net_rev)", p2_snippets)
            self.assertIn("(eq:hub_milp)", p2_snippets)
            self.assertIn("(fig:roc_ci)", p2_snippets)
            self.assertIn("(tab:ablation)", p2_snippets)
            self.assertTrue(any("**Enforce Booking Limit B* = 70" in s for s in p2_snippets))
            self.assertEqual(pages_by_num[2]["findings"][0]["code"], "UNRENDERED_MARKUP_OR_REF")
            self.assertEqual(pages_by_num[2]["findings"][0]["severity"], "warning")

            self.assertEqual(pages_by_num[3]["status"], "FAIL")
            p3_snippets = " ".join(hit["snippet"] for hit in pages_by_num[3]["unrendered_markup_hits"])
            for expected in ("Figure ??", "Table ??", "[?]", "[??]", r"\ref{", r"\eqref{", r"\cite{", r"\begin{", r"\end{", r"\includegraphics"):
                self.assertIn(expected, p3_snippets)
            p3_findings = [
                f for f in pages_by_num[3]["findings"] if f["code"] == "UNRENDERED_MARKUP_OR_REF"
            ]
            self.assertTrue(any(f["severity"] == "error" for f in p3_findings))

            # Strict mode on page 2 only: WARN escalates to FAIL/error.
            strict_report = pva.audit_pdf_visual(
                pdf_path, root / "out_strict_p2", dpi=96, pages=[2], strict=True
            )
            self.assertEqual(strict_report["status"], "FAIL")
            self.assertEqual(strict_report["pages"][0]["status"], "FAIL")
            self.assertEqual(strict_report["pages"][0]["findings"][0]["severity"], "error")

            # Verify CJK Markdown bold detection and math/footnote false-positive exclusion directly.
            zh_hits = pva._inspect_unrendered_markup_or_refs("中文**关键结论**如下，且 x**2 + y**3 与 0.85** 不误报。")
            self.assertEqual(len(zh_hits), 1)
            self.assertEqual(zh_hits[0]["snippet"], "**关键结论**")
            self.assertEqual(zh_hits[0]["severity"], "warning")

    def test_detects_non_embedded_fonts_and_rawdict_broken_glyphs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_non_embedded_font_pdf(root / "non_embedded.pdf")

            report = pva.audit_pdf_visual(pdf_path, root / "out_font", dpi=96)
            self.assertEqual(report["status"], "WARN")
            self.assertGreaterEqual(report["font_audit"]["total_fonts"], 2)
            self.assertIn("Heiti", report["font_audit"]["non_embedded_fonts"])
            self.assertNotIn("Helvetica", report["font_audit"]["non_embedded_fonts"])
            self.assertIn("Helvetica", report["font_audit"]["standard_14_fonts"])
            self.assertEqual(report["pages"][0]["non_embedded_fonts"], ["Heiti"])
            font_findings = [f for f in report["findings"] if f["code"] == "FONT_NOT_EMBEDDED"]
            self.assertEqual(len(font_findings), 1)
            self.assertEqual(font_findings[0]["severity"], "warning")

            # Strict mode escalates FONT_NOT_EMBEDDED to error / FAIL.
            strict_report = pva.audit_pdf_visual(pdf_path, root / "out_font_strict", dpi=96, strict=True)
            self.assertEqual(strict_report["status"], "FAIL")
            self.assertEqual(strict_report["findings"][0]["severity"], "error")

            # Verify rawdict-only broken glyph detection catches unmapped empty/U+FFFD chars.
            class _FakePage:
                def get_text(self, mode: str) -> object:
                    if mode == "rawdict":
                        return {
                            "blocks": [
                                {
                                    "type": 0,
                                    "lines": [
                                        {
                                            "spans": [
                                                {
                                                    "font": "BrokenFont",
                                                    "chars": [
                                                        {"c": "", "bbox": (10, 10, 20, 20)},
                                                        {"c": "\ufffd", "bbox": (20, 10, 30, 20)},
                                                    ],
                                                }
                                            ]
                                        }
                                    ],
                                }
                            ]
                        }
                    return "clean text layer"

            tofu_count, details = pva._inspect_broken_glyphs(_FakePage(), "clean text layer")
            self.assertEqual(tofu_count, 2)
            self.assertEqual(len(details), 2)
            self.assertEqual(details[0]["codepoint"], "EMPTY")
            self.assertEqual(details[1]["codepoint"], "U+FFFD")

    def test_detects_body_margin_intrusion_and_excludes_headers_footers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_margin_intrusion_pdf(root / "margin_intrusion.pdf")

            report = pva.audit_pdf_visual(pdf_path, root / "out_margin", dpi=96, min_margin_mm=12.0)
            pages_by_num = {rec["page_number"]: rec for rec in report["pages"]}

            self.assertEqual(report["status"], "WARN")
            # Page 1: header & footer excluded -> OK
            self.assertEqual(pages_by_num[1]["status"], "OK")
            self.assertEqual(pages_by_num[1]["margin_intrusions"], [])

            # Page 2: left body text intrusion -> WARN
            self.assertEqual(pages_by_num[2]["status"], "WARN")
            self.assertEqual(len(pages_by_num[2]["margin_intrusions"]), 1)
            self.assertEqual(pages_by_num[2]["margin_intrusions"][0]["kind"], "text")
            self.assertIn("left", pages_by_num[2]["margin_intrusions"][0]["sides"])
            self.assertIn("MARGIN_INTRUSION", [f["code"] for f in pages_by_num[2]["findings"]])

            # Page 3: right image intrusion -> WARN
            self.assertEqual(pages_by_num[3]["status"], "WARN")
            self.assertEqual(len(pages_by_num[3]["margin_intrusions"]), 1)
            self.assertEqual(pages_by_num[3]["margin_intrusions"][0]["kind"], "image")
            self.assertIn("right", pages_by_num[3]["margin_intrusions"][0]["sides"])
            self.assertIn("MARGIN_INTRUSION", [f["code"] for f in pages_by_num[3]["findings"]])

            # Relaxed min_margin_mm=4.0 -> PASS
            relaxed = pva.audit_pdf_visual(pdf_path, root / "out_relaxed", dpi=96, min_margin_mm=4.0)
            self.assertEqual(relaxed["status"], "PASS")

            # Strict mode -> FAIL with error severity on MARGIN_INTRUSION
            strict_report = pva.audit_pdf_visual(
                pdf_path, root / "out_margin_strict", dpi=96, min_margin_mm=12.0, strict=True
            )
            self.assertEqual(strict_report["status"], "FAIL")
            intrusion_findings = [
                f for f in strict_report["findings"] if f["code"] == "MARGIN_INTRUSION"
            ]
            self.assertEqual(len(intrusion_findings), 2)
            self.assertTrue(all(f["severity"] == "error" for f in intrusion_findings))

    def test_exceeding_max_pages_fails_and_supports_optional_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_clean_pdf(root / "three_pages.pdf", num_pages=3)

            # Exceeding max_pages is a blocking error (FAIL)
            out_fail = root / "audit_max_fail"
            report = pva.audit_pdf_visual(pdf_path, out_fail, dpi=96, max_pages=2)
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["audited_pages"], [1, 2, 3])
            self.assertFalse(report["summary"]["render_truncated"])
            self.assertEqual(report["summary"]["skipped_pages_count"], 0)
            self.assertEqual(len(report["findings"]), 1)
            self.assertEqual(report["findings"][0]["code"], "PAGE_LIMIT_EXCEEDED")
            self.assertEqual(report["findings"][0]["severity"], "error")
            self.assertIsNone(report["findings"][0]["page"])

            # Optional truncation caps rendered pages to 1..max_pages while still failing
            out_trunc = root / "audit_max_trunc"
            trunc_report = pva.audit_pdf_visual(
                pdf_path, out_trunc, dpi=96, max_pages=2, truncate_at_max_pages=True
            )
            self.assertEqual(trunc_report["status"], "FAIL")
            self.assertEqual(trunc_report["page_count"], 3)
            self.assertEqual(trunc_report["audited_pages"], [1, 2])
            self.assertEqual(len(trunc_report["pages"]), 2)
            self.assertTrue(trunc_report["summary"]["render_truncated"])
            self.assertEqual(trunc_report["summary"]["skipped_pages_count"], 1)
            self.assertTrue((out_trunc / "pages" / "page_002.png").is_file())
            self.assertFalse((out_trunc / "pages" / "page_003.png").is_file())

    def test_page_subset_selection_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _create_clean_pdf(root / "subset.pdf", num_pages=3)
            out_dir = root / "audit_subset"

            records = pva.render_pdf_pages(pdf_path, out_dir, dpi=96, pages=[3, 1, 3])
            self.assertEqual([rec["page_number"] for rec in records], [3, 1])
            self.assertTrue((out_dir / "pages" / "page_001.png").is_file())
            self.assertTrue((out_dir / "pages" / "page_003.png").is_file())
            self.assertFalse((out_dir / "pages" / "page_002.png").is_file())

            with self.assertRaises(ValueError):
                pva.render_pdf_pages(pdf_path, out_dir, dpi=96, pages=[4])
            with self.assertRaises(ValueError):
                pva.render_pdf_pages(pdf_path, out_dir, dpi=96, pages=[0])

    def test_cli_exit_codes_aliases_strict_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_pdf = _create_clean_pdf(root / "cli_clean.pdf", num_pages=2)
            fail_pdf = _create_diagnostic_pdf(root / "cli_fail.pdf")
            warn_pdf = _create_margin_intrusion_pdf(root / "cli_warn.pdf")

            # PASS via positional pdf + --output-dir -> exit 0
            out_pass = StringIO()
            with redirect_stdout(out_pass):
                rc_pass = pva.main(
                    [
                        str(clean_pdf),
                        "--output-dir",
                        str(root / "out_pass"),
                        "--dpi",
                        "96",
                        "--grid",
                        "2x1",
                        "--json",
                    ]
                )
            self.assertEqual(rc_pass, 0)
            payload = json.loads(out_pass.getvalue())
            self.assertEqual(payload["status"], "PASS")
            self.assertEqual(payload["grid"], {"cols": 2, "rows": 1})

            # PASS via --pdf + --out aliases -> exit 0
            out_alias = StringIO()
            with redirect_stdout(out_alias):
                rc_alias = pva.main(
                    [
                        "--pdf",
                        str(clean_pdf),
                        "--out",
                        str(root / "out_alias"),
                        "--dpi",
                        "96",
                        "--json",
                    ]
                )
            self.assertEqual(rc_alias, 0)
            self.assertEqual(json.loads(out_alias.getvalue())["status"], "PASS")

            # WARN-only (margin intrusion) -> exit 0 without --strict, exit 1 WITH --strict
            out_warn = StringIO()
            with redirect_stdout(out_warn):
                rc_warn = pva.main(
                    [
                        "--pdf",
                        str(warn_pdf),
                        "--out",
                        str(root / "out_warn"),
                        "--dpi",
                        "96",
                        "--min-margin-mm",
                        "12",
                        "--json",
                    ]
                )
            self.assertEqual(rc_warn, 0)
            self.assertEqual(json.loads(out_warn.getvalue())["status"], "WARN")

            out_strict = StringIO()
            with redirect_stdout(out_strict):
                rc_strict = pva.main(
                    [
                        "--pdf",
                        str(warn_pdf),
                        "--out",
                        str(root / "out_strict"),
                        "--dpi",
                        "96",
                        "--min-margin-mm",
                        "12",
                        "--strict",
                        "--json",
                    ]
                )
            self.assertEqual(rc_strict, 1)
            strict_payload = json.loads(out_strict.getvalue())
            self.assertEqual(strict_payload["status"], "FAIL")
            self.assertTrue(strict_payload["strict"])

            # Exceeding --max-pages -> blocking FAIL with exit 1
            out_max = StringIO()
            with redirect_stdout(out_max):
                rc_max = pva.main(
                    [
                        str(clean_pdf),
                        "--output-dir",
                        str(root / "out_max"),
                        "--dpi",
                        "96",
                        "--max-pages",
                        "1",
                        "--truncate-at-max-pages",
                        "--json",
                    ]
                )
            self.assertEqual(rc_max, 1)
            max_payload = json.loads(out_max.getvalue())
            self.assertEqual(max_payload["status"], "FAIL")
            self.assertEqual(max_payload["audited_pages"], [1])
            self.assertTrue(max_payload["summary"]["render_truncated"])

            # FAIL (blank + tofu + edge bleed) -> exit 1
            out_fail = StringIO()
            with redirect_stdout(out_fail):
                rc_fail = pva.main(
                    [
                        str(fail_pdf),
                        "--output-dir",
                        str(root / "out_fail"),
                        "--dpi",
                        "96",
                    ]
                )
            self.assertEqual(rc_fail, 1)
            self.assertIn("[FAIL]", out_fail.getvalue())

            # Missing PDF path argument -> exit 2
            err_nopdf = StringIO()
            with redirect_stderr(err_nopdf):
                rc_nopdf = pva.main(["--out", str(root / "out_nopdf")])
            self.assertEqual(rc_nopdf, 2)

            # Conflicting positional pdf and --pdf -> exit 2
            err_conflict = StringIO()
            with redirect_stderr(err_conflict):
                rc_conflict = pva.main([str(clean_pdf), "--pdf", str(fail_pdf)])
            self.assertEqual(rc_conflict, 2)

            # Missing PDF file -> exit 2
            err_missing = StringIO()
            with redirect_stderr(err_missing):
                rc_missing = pva.main(
                    [str(root / "does_not_exist.pdf"), "--output-dir", str(root / "out_miss")]
                )
            self.assertEqual(rc_missing, 2)
            self.assertIn("not found", err_missing.getvalue().lower())

            # Invalid --grid -> exit 2
            err_grid = StringIO()
            with redirect_stderr(err_grid):
                rc_grid = pva.main(
                    [
                        str(clean_pdf),
                        "--output-dir",
                        str(root / "out_grid"),
                        "--grid",
                        "invalid",
                    ]
                )
            self.assertEqual(rc_grid, 2)

            # Invalid CLI flag -> exit 2
            err_flag = StringIO()
            with redirect_stderr(err_flag):
                rc_flag = pva.main(["--unknown-option"])
            self.assertEqual(rc_flag, 2)

    def test_missing_optional_dependency_reports_graceful_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_pdf = _create_clean_pdf(root / "dep_test.pdf", num_pages=1)
            err_buf = StringIO()
            with patch.object(
                pva,
                "_load_pillow",
                side_effect=ImportError("Pillow is required for PDF visual audit."),
            ), redirect_stderr(err_buf):
                rc = pva.main(
                    [str(clean_pdf), "--output-dir", str(root / "out_dep")]
                )
            self.assertEqual(rc, 2)
            self.assertIn("Pillow", err_buf.getvalue())

            err_pdf = StringIO()
            with patch.object(
                pva,
                "_load_pymupdf",
                side_effect=ImportError("PyMuPDF is required for PDF visual audit."),
            ), redirect_stderr(err_pdf):
                rc_pdf = pva.main(
                    [str(clean_pdf), "--output-dir", str(root / "out_dep_pdf")]
                )
            self.assertEqual(rc_pdf, 2)
            self.assertIn("PyMuPDF", err_pdf.getvalue())

    def test_optional_standard_14_embedded_font_audit_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # PDF using unembedded Standard-14 fonts Helvetica (helv) and Times-Roman (tiro)
            std14_pdf = root / "std14_only.pdf"
            doc = pymupdf.open()
            try:
                page = doc.new_page(width=595, height=842)
                page.insert_text((72, 96), "Standard-14 Helvetica title.", fontname="helv", fontsize=13)
                page.insert_text((72, 130), "Standard-14 Times-Roman body.", fontname="tiro", fontsize=11)
                doc.save(std14_pdf)
            finally:
                doc.close()

            # Default mode (require_embedded_standard_14=False) preserves PASS for draft PDFs
            default_report = pva.audit_pdf_visual(std14_pdf, root / "out_default", dpi=96)
            self.assertEqual(default_report["status"], "PASS")
            self.assertFalse(default_report["require_embedded_standard_14"])
            self.assertEqual(default_report["findings"], [])
            self.assertIn("Helvetica", default_report["pages"][0]["unembedded_standard_14_fonts"])
            self.assertIn("Times-Roman", default_report["pages"][0]["unembedded_standard_14_fonts"])

            # Enabled mode (strict=False) emits STANDARD_14_FONT_NOT_EMBEDDED warning
            req_report = pva.audit_pdf_visual(
                std14_pdf,
                root / "out_req",
                dpi=96,
                require_embedded_standard_14=True,
            )
            self.assertEqual(req_report["status"], "WARN")
            self.assertTrue(req_report["require_embedded_standard_14"])
            std_findings = [
                f for f in req_report["findings"] if f["code"] == "STANDARD_14_FONT_NOT_EMBEDDED"
            ]
            self.assertEqual(len(std_findings), 1)
            self.assertEqual(std_findings[0]["severity"], "warning")
            self.assertIn("Helvetica", std_findings[0]["message"])
            self.assertIn("Times-Roman", std_findings[0]["message"])

            # Enabled mode + strict=True blocks as FAIL with error severity
            strict_report = pva.audit_pdf_visual(
                std14_pdf,
                root / "out_req_strict",
                dpi=96,
                strict=True,
                require_embedded_standard_14=True,
            )
            self.assertEqual(strict_report["status"], "FAIL")
            self.assertEqual(strict_report["findings"][0]["code"], "STANDARD_14_FONT_NOT_EMBEDDED")
            self.assertEqual(strict_report["findings"][0]["severity"], "error")

            # CLI --require-embedded-fonts returns 0 (WARN), and with --strict returns 1 (FAIL)
            cli_warn_buf = StringIO()
            with redirect_stdout(cli_warn_buf):
                rc_warn = pva.main(
                    [
                        str(std14_pdf),
                        "--output-dir",
                        str(root / "cli_req_warn"),
                        "--dpi",
                        "96",
                        "--require-embedded-fonts",
                        "--json",
                    ]
                )
            self.assertEqual(rc_warn, 0)
            warn_payload = json.loads(cli_warn_buf.getvalue())
            self.assertEqual(warn_payload["status"], "WARN")
            self.assertTrue(warn_payload["require_embedded_standard_14"])
            self.assertEqual(warn_payload["findings"][0]["code"], "STANDARD_14_FONT_NOT_EMBEDDED")

            cli_fail_buf = StringIO()
            with redirect_stdout(cli_fail_buf):
                rc_fail = pva.main(
                    [
                        str(std14_pdf),
                        "--output-dir",
                        str(root / "cli_req_fail"),
                        "--dpi",
                        "96",
                        "--require-embedded-fonts",
                        "--strict",
                        "--json",
                    ]
                )
            self.assertEqual(rc_fail, 1)
            fail_payload = json.loads(cli_fail_buf.getvalue())
            self.assertEqual(fail_payload["status"], "FAIL")
            self.assertEqual(fail_payload["findings"][0]["severity"], "error")

            # Fully embedded font PDF passes even with --require-embedded-fonts --strict
            import matplotlib.pyplot as plt

            embedded_pdf = root / "embedded_only.pdf"
            with plt.rc_context({"pdf.fonttype": 42, "font.family": "DejaVu Sans"}):
                fig, ax = plt.subplots(figsize=(595 / 72, 842 / 72))
                ax.axis("off")
                ax.text(
                    0.12,
                    0.85,
                    "Fully embedded TrueType font for IEEE PDF eXpress compliance.",
                    fontsize=12,
                    transform=ax.transAxes,
                )
                fig.savefig(embedded_pdf, format="pdf")
                plt.close(fig)

            emb_report = pva.audit_pdf_visual(
                embedded_pdf,
                root / "out_embedded_strict",
                dpi=96,
                strict=True,
                require_embedded_standard_14=True,
            )
            self.assertEqual(emb_report["status"], "PASS", emb_report["findings"])
            self.assertEqual(emb_report["findings"], [])
            self.assertTrue(emb_report["pages"][0]["fonts"])
            self.assertEqual(emb_report["pages"][0]["unembedded_standard_14_fonts"], [])


if __name__ == "__main__":
    unittest.main()
