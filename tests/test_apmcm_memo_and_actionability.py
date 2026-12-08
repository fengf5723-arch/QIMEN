"""Tests for APMCM/MCM framed Policy Memo typesetting and anti-hollow recommendation checks."""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from cumcm_lab import paper_check
from cumcm_lab.paper_agent._typeset_latex import (
    extract_memo_metadata,
    is_english_memo_heading,
    wrap_latex_apmcm_memo,
)
from cumcm_lab.paper_agent.typeset_formal import (
    compile_formal_pdf,
    export_markdown_bundle,
    write_cumcm_tex,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
APMCM_TEMPLATE = (
    REPO_ROOT / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "apmcm.tex"
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

try:
    import pymupdf as _PYMUPDF  # type: ignore
except ImportError:
    _PYMUPDF = None


class ApmcmMemoEnvironmentAndMetadataTests(unittest.TestCase):
    def test_template_defines_zero_extra_package_apmcmmemo_environment(self) -> None:
        tex = APMCM_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(r"\newenvironment{apmcmmemo}[3]", tex)
        self.assertIn("MEMORANDUM", tex)
        self.assertIn(r"Team \#\teamcontrolnumber", tex)
        self.assertNotIn("tcolorbox", tex)
        self.assertNotIn("mdframed", tex)
        self.assertIsNone(CJK_RE.search(tex))

    def test_memo_heading_matching_and_metadata_defaults(self) -> None:
        positive_headings = (
            "Policy Memo",
            "7. Policy Memo",
            "Policy Memorandum: Regional Overbooking",
            "Memorandum",
            "Executive Memo",
            "Decision Memo",
            "Letter to the Airline Operations Director",
            "Open Letter to City Transit Planners",
            "Management Recommendations",
        )
        for heading in positive_headings:
            self.assertTrue(is_english_memo_heading(heading), heading)

        negative_headings = (
            "Introduction and Problem Restatement",
            "Model Formulation and Solution",
            "Strengths, Weaknesses, and Extensions",
            "Conclusions",
            "References",
        )
        for heading in negative_headings:
            self.assertFalse(is_english_memo_heading(heading), heading)

        meta_letter, body_letter = extract_memo_metadata(
            "Set Flight J1 booking limit to 71 seats (+$1,612.73 net gain).",
            heading="Letter to the Airline Operations Director",
        )
        self.assertEqual(meta_letter["to"], "Airline Operations Director")
        self.assertEqual(meta_letter["subject"], "Actionable Policy and Operational Recommendations")
        self.assertEqual(meta_letter["date"], r"\contestyear")
        self.assertIn("71 seats", body_letter)

        meta_explicit, body_explicit = extract_memo_metadata(
            "**To:** Vice President of Network Operations\n"
            "**From:** Alice Zhang\n"
            "**Subject:** Calibrated Booking Caps for Flights J1-J3\n"
            "**Date:** November 2026\n"
            "---\n\n"
            "Adopt 71, 89, and 90 seat caps across legs J1, J2, and J3.",
            heading="Policy Memo",
        )
        self.assertEqual(meta_explicit["to"], "Vice President of Network Operations")
        self.assertEqual(meta_explicit["subject"], "Calibrated Booking Caps for Flights J1-J3")
        self.assertEqual(meta_explicit["date"], "November 2026")
        self.assertNotIn("from", meta_explicit)
        self.assertNotIn("Alice Zhang", body_explicit)
        wrapped = wrap_latex_apmcm_memo("Body text.", meta_explicit)
        self.assertIn(r"\begin{apmcmmemo}{Vice President of Network Operations}{Calibrated Booking Caps for Flights J1-J3}{November 2026}", wrapped)
        self.assertNotIn("Alice Zhang", wrapped)


class ActionableRecommendationsCheckTests(unittest.TestCase):
    def test_catches_hollow_code_delegation_strings_in_en_and_zh(self) -> None:
        hollow_cases = (
            ("优先采用 B，并使用函数返回的最优上限", "zh"),
            ("优先采用 B，并使用函数返回的最优上限", "en"),
            ("建议采用函数返回的阈值执行动态调度", "zh"),
            ("对于高峰航线，具体超售上限见程序输出。", "zh"),
            ("We advise management to adopt the optimal booking limit returned by the function.", "en"),
            ("Operations should adopt the optimal limit returned by solve() for peak departures.", "en"),
            ("Dispatchers should use the optimal value from code during peak hours.", "en"),
            ("Apply the output of the function directly to set regional reserve caps.", "en"),
        )
        for snippet, lang in hollow_cases:
            with self.subTest(snippet=snippet, lang=lang):
                errs = paper_check.check_actionable_recommendations(snippet, language=lang)
                self.assertTrue(errs, f"Expected hollow recommendation error for: {snippet}")

    def test_catches_number_free_memos_even_with_section_or_question_labels(self) -> None:
        qualitative_only = (
            "## 7. Policy Memo\n"
            "To: Airline Operations Director\n"
            "Date: 2026\n\n"
            "1. For Q3 and Flight J1 (see Table 1 and [1]), coordinate closely across gate agents in Phase 2.\n"
            "2. Establish flexible standby communication protocols and review qualitative feedback regularly.\n"
        )
        errs = paper_check.check_actionable_recommendations(qualitative_only, language="en")
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("zero concrete quantitative figures", errs[0])

    def test_passes_concrete_quantitative_recommendations_and_ignores_non_memo_papers(self) -> None:
        concrete_memo = (
            "Set Flight J1 booking limit to 71 seats (+$1,612.73 net gain over the no-overbooking baseline), "
            "Flight J2 to 89 seats, and Flight J3 to 90 seats when historical no-show rates stay within "
            "8.0%-12.0%. Trigger a fallback cap of 68 seats if storm cancellation risk exceeds 15%; "
            "unmeasured long-term passenger goodwill erosion should be audited quarterly."
        )
        self.assertEqual(paper_check.check_actionable_recommendations(concrete_memo, language="en"), [])

        non_memo_paper = (
            "# Dispatch Study\n\n"
            "## Summary\n"
            "Total cost drops from 80.0 USD to 65.0 USD.\n\n"
            "## 1. Introduction and Problem Restatement\n"
            "General qualitative problem background without any memo section.\n"
        )
        self.assertEqual(paper_check.check_actionable_recommendations(non_memo_paper, language="en"), [])

    def test_check_paper_and_layout_flag_hollow_memo_without_breaking_regular_papers(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-hollow-chk-") as tmp:
            root = Path(tmp)
            tex = root / "apmcm_hollow.tex"
            tex.write_text(
                r"\newcommand{\teamcontrolnumber}{2607788}" "\n"
                r"\begin{document}" "\n"
                r"\section{Introduction}See \cite{ref1}." "\n"
                r"\section{Policy Memo}" "\n"
                r"\begin{apmcmmemo}{Operations Director}{Booking Policy}{2026}" "\n"
                r"We recommend that staff adopt the optimal booking limit returned by the function for all legs." "\n"
                r"\end{apmcmmemo}" "\n"
                r"\begin{thebibliography}{9}\bibitem{ref1}Author, 2024.\end{thebibliography}" "\n"
                r"\section*{AI Usage Declaration}No AI tools were used." "\n"
                r"\end{document}",
                encoding="utf-8",
            )
            tex.with_suffix(".log").write_text("Output written on apmcm_hollow.pdf (2 pages).", encoding="utf-8")
            tex.with_suffix(".pdf").write_bytes(b"stub")

            orig_run = paper_check.subprocess.run
            orig_check_pdf = paper_check.check_pdf
            orig_layout = paper_check.check_apmcm_layout
            try:
                paper_check.subprocess.run = lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")
                paper_check.check_pdf = lambda *a, **k: ([], 2)
                paper_check.check_apmcm_layout = lambda *a, **k: []
                report = paper_check.check_paper(tex)
            finally:
                paper_check.subprocess.run = orig_run
                paper_check.check_pdf = orig_check_pdf
                paper_check.check_apmcm_layout = orig_layout

            self.assertEqual(report["status"], "failed", report)
            rec_check = next(c for c in report["checks"] if c["name"] == "Actionable Recommendations")
            self.assertEqual(rec_check["status"], "failed")
            self.assertTrue(any("returned by the function" in e for e in rec_check["errors"]))

            if _PYMUPDF is not None:
                pdf_hollow = root / "hollow_memo.pdf"
                with _PYMUPDF.open() as doc:
                    p1 = doc.new_page(width=595.28, height=841.89)
                    p1.insert_text(
                        (72, 90),
                        "Problem Chosen: B\n2026 APMCM Summary Sheet\nTeam Control Number: 2607788\n"
                        "Summary\nVerified model summary.\nKeywords: overbooking; optimization",
                    )
                    p2 = doc.new_page(width=595.28, height=841.89)
                    p2.insert_text(
                        (72, 90),
                        "Team #2607788    Page 2 of 2\n"
                        "1. Introduction and Problem Restatement\nContext.\n"
                        "2. Policy Memo\nMEMORANDUM\nTO:\nDirector\nFROM:\nTeam #2607788\nDATE:\n2026\nSUBJECT:\nPolicy\n"
                        "Please adopt the optimal limit returned by solve() across all departures.\n"
                        "References\n[1] Author, 2024.",
                    )
                    doc.save(pdf_hollow)
                layout_errs = paper_check.check_apmcm_layout(pdf_hollow)
                self.assertTrue(any("returned by solve" in e for e in layout_errs), layout_errs)


class ApmcmFramedMemoCompilationTests(unittest.TestCase):
    def test_real_xelatex_pdf_and_docx_compilation_with_framed_policy_memo(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory(prefix="qimen-apmcm-memo-") as tmp:
            root = Path(tmp)
            md_path = root / "apmcm_memo_paper.md"
            md_path.write_text(
                "# Stochastic Overbooking Control for Regional Airframe Fleets\n\n"
                "## Summary\n"
                "We formulate a discrete binomial overbooking optimization model for regional flights. "
                "Across calibrated demand scenarios, setting booking limits to 71, 89, and 90 seats "
                "increases expected net revenue by 1,612.73 USD per flight cycle while bounding involuntary "
                "denied-boarding probability below 1.8%. Results apply to single-cabin regional routes.\n\n"
                "**Keywords:** revenue management; discrete optimization; overbooking threshold; sensitivity analysis\n\n"
                "## 1. Introduction and Problem Restatement\n"
                "Regional carriers balance empty-seat spoilage against denied-boarding compensation [1].\n\n"
                "## 2. Model Formulation and Solution\n"
                "Table 1 reports verified optimal booking thresholds across three cabin capacities.\n\n"
                "Table 1. Verified discrete booking limits and expected net revenue gains.\n\n"
                "| Flight Leg | Physical Capacity | Booking Limit | Net Gain (USD) |\n"
                "| --- | --- | --- | --- |\n"
                "| J1 | 64 | 71 | 1612.73 |\n"
                "| J2 | 80 | 89 | 1945.10 |\n"
                "| J3 | 80 | 90 | 2018.40 |\n\n"
                "As shown in Table 1, exact discrete evaluation avoids continuous-rounding drift [2].\n\n"
                "## 3. Policy Memo\n"
                "To: Airline Operations Director\n"
                "From: Jane Doe, Operations Analyst\n"
                "Subject: Verified Overbooking Caps and Risk Triggers for Flights J1-J3\n"
                "Date: November 2026\n\n"
                "Based on our verified discrete optimization results, we recommend the following immediate actions:\n\n"
                "- Set Flight J1 booking limit to 71 seats (+$1,612.73 expected net gain over the 64-seat cap), "
                "Flight J2 to 89 seats (+$1,945.10), and Flight J3 to 90 seats (+$2,018.40).\n"
                "- Switch to a conservative cap of 68 seats on Flight J1 whenever 7-day rolling show-up rates "
                "exceed 92.5% or severe weather advisories raise misconnection costs above $450 per passenger.\n"
                "- Account for unmeasured factors: repeated involuntary bumping erodes frequent-flyer goodwill "
                "and gate turnaround slack, so involuntary bumping must be capped at 2 passengers per departure.\n\n"
                "## References\n"
                "[1] Talluri K T, Van Ryzin G J. The Theory and Practice of Revenue Management. Springer, 2004.\n"
                "[2] Phillips R L. Pricing and Revenue Optimization. Stanford Business Books, 2005.\n\n"
                "## AI Usage Declaration\n"
                "No AI tools were used to generate unverified numerical claims; all thresholds were verified independently.\n",
                encoding="utf-8",
            )

            out_dir = root / "bundle"
            has_xelatex = bool(shutil.which("xelatex"))
            bundle = export_markdown_bundle(
                md_path,
                out_dir,
                contest="APMCM",
                team_number="2607788",
                problem_code="B",
                contest_year="2026",
                compile_pdf=has_xelatex,
                build_docx=True,
            )

            tex_path = Path(bundle["tex"])
            docx_path = Path(bundle["docx"])
            self.assertTrue(tex_path.is_file())
            self.assertTrue(docx_path.is_file())

            tex = tex_path.read_text(encoding="utf-8")
            self.assertIn(
                r"\begin{apmcmmemo}{Airline Operations Director}{Verified Overbooking Caps and Risk Triggers for Flights J1-J3}{November 2026}",
                tex,
            )
            self.assertIn(r"\end{apmcmmemo}", tex)
            self.assertNotIn("Jane Doe", tex)
            self.assertIsNone(CJK_RE.search(tex), f"Unexpected CJK in tex: {CJK_RE.findall(tex)}")
            self.assertEqual(paper_check.check_source(tex), [])
            self.assertEqual(paper_check.check_actionable_recommendations(tex, language="en"), [])

            # Verify DOCX framed MEMORANDUM header block and strict anonymity
            doc = Document(docx_path)
            docx_text = "\n".join(p.text for p in doc.paragraphs)
            for tbl in doc.tables:
                for row in tbl.rows:
                    docx_text += "\n" + " ".join(c.text for c in row.cells)
            self.assertIn("MEMORANDUM", docx_text)
            self.assertIn("TO: Airline Operations Director", docx_text)
            self.assertIn("FROM: Team #2607788", docx_text)
            self.assertIn("SUBJECT: Verified Overbooking Caps and Risk Triggers for Flights J1-J3", docx_text)
            self.assertNotIn("Jane Doe", docx_text)
            self.assertIsNone(CJK_RE.search(docx_text), f"Unexpected CJK in DOCX: {CJK_RE.findall(docx_text)}")
            with ZipFile(docx_path) as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertIn("E9EEF4", doc_xml)
                self.assertIn("2C3E50", doc_xml)

            if has_xelatex:
                self.assertIsNotNone(bundle["pdf"], bundle.get("compile_report"))
                pdf_path = Path(bundle["pdf"])
                self.assertTrue(pdf_path.is_file())
                log_path = out_dir / "apmcm_memo_paper.log"
                if log_path.is_file():
                    self.assertEqual(
                        paper_check.check_log(log_path.read_text(encoding="utf-8", errors="replace")),
                        [],
                    )
                if _PYMUPDF is not None:
                    self.assertEqual(paper_check.check_pdf(pdf_path)[0], [])
                    self.assertEqual(paper_check.check_apmcm_layout(pdf_path), [])
                    with _PYMUPDF.open(pdf_path) as pdf_doc:
                        pdf_text = "\n".join(page.get_text() for page in pdf_doc)
                        self.assertIn("MEMORANDUM", pdf_text)
                        self.assertIn("Airline Operations Director", pdf_text)
                        self.assertIn("Team #2607788", pdf_text)
                        self.assertIn("1,612.73", pdf_text)
                        self.assertNotIn("Jane Doe", pdf_text)
                        self.assertIsNone(CJK_RE.search(pdf_text), f"Unexpected CJK in PDF: {CJK_RE.findall(pdf_text)}")

                    # Also verify write_cumcm_tex + compile_formal_pdf path
                    run_dir = root / "formal_run"
                    (run_dir / "paper").mkdir(parents=True)
                    (run_dir / "paper" / "candidate.md").write_text(
                        md_path.read_text(encoding="utf-8"),
                        encoding="utf-8",
                    )
                    formal_tex = write_cumcm_tex(
                        run_dir,
                        {"_section_contract": "{}"},
                        {},
                        title="Stochastic Overbooking Control",
                        competition_pack={
                            "contest": "MCM",
                            "year": "2026",
                            "problem_code": "B",
                            "team_control_number": "2607788",
                        },
                    )
                    self.assertIn(r"\begin{apmcmmemo}", formal_tex.read_text(encoding="utf-8"))
                    formal_rep = compile_formal_pdf(run_dir, formal_tex)
                    self.assertEqual(formal_rep["status"], "SUCCESS", formal_rep)
                    self.assertEqual(paper_check.check_apmcm_layout(Path(formal_rep["path"])), [])

    def test_generic_longform_renders_pack_policy_memo_and_verified_references(self) -> None:
        from cumcm_lab.paper_agent.longform import assemble_longform
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry
        from cumcm_lab.paper_strategy.language_lint import lint_language

        pack = {
            "contest": "APMCM",
            "language": "en",
            "title": "Overbooking Control",
            "user_insight": "Use exact rational tie-breaking.",
            "problem_facts": {
                "objectives": "maximize expected net revenue",
                "assumptions": ["independent binomial show-ups within daily bank"],
            },
            "symbols": [{"symbol": "B", "meaning": "integer booking limit (seats)"}],
            "formalization": {
                "mathematical_translation": "exact rational discrete overbooking verification",
                "derivation": "Marginal expected revenue vanishes at B=70 under exact rational penalty v.",
                "algorithm_steps": ["evaluate exact Fraction net revenue across candidate limits"],
                "limitations": "Applies strictly to independent binomial show-ups.",
            },
            "experiment_records": [
                {
                    "experiment_id": "EXP_MEMO_1",
                    "result": 14329.16,
                    "scope": "62-seat regional cabin",
                    "comparison": "exact Fraction vs IEEE-754 lgamma",
                }
            ],
            "idea_argument_trace": [
                {
                    "idea_id": "I1",
                    "claim_id": "C1",
                    "source": "AI_SUPPLEMENT",
                    "adoption_status": "ADOPTED_CORE",
                    "evidence_status": "VERIFIED",
                    "paper_section": "results",
                    "experiment_id": "EXP_MEMO_1",
                    "result": 14329.16,
                    "claim": "Exact rational verification confirms booking cap 70 achieves 14329.16 USD expected net revenue",
                    "failure_or_limit": "Applies strictly to independent binomial show-ups",
                }
            ],
            "policy_memo": {
                "to": "Director of Operations",
                "subject": "Certified Booking Limit",
                "date": "November 23, 2026",
                "intro": "Recommended actions:",
                "recommendations": [
                    "1. Cap Regional Commuter bookings at 70 seats (expected net revenue 14329.16 USD; recalibrate on >= 2.0% shift)."
                ],
            },
        }
        lit = {
            "records": [
                {"authors": "Rothstein M.", "title": "An airline overbooking model", "year": "1971", "doi": "10.1287/trsc.5.2.180", "verified": True}
            ]
        }
        sections = build_generic_longform(
            insight={"raw_user_insight": pack["user_insight"]},
            formal=pack["formalization"],
            numbers={"verified_optimal_limit": 70, "expected_net_usd": 14329.16},
            equations=_eq_registry(pack),
            literature=lit,
            pack=pack,
            language="en",
        )
        md = assemble_longform(sections, figures=[], pack=pack)
        self.assertIn("## Policy Memo", md)
        self.assertIn("To: Director of Operations", md)
        self.assertIn("## References", md)
        self.assertNotIn("Pending Materials", md)
        self.assertEqual(paper_check.check_actionable_recommendations(md, language="en"), [])
        self.assertEqual(lint_language(md), [])


if __name__ == "__main__":
    unittest.main()
