"""End-to-end tests for the APMCM/MCM English paper, typesetting, lint, and QA pipeline."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from cumcm_lab import paper_check
from cumcm_lab.paper_agent.equations import EquationRegistry
from cumcm_lab.paper_agent.fidelity import digest, run_independent_check
from cumcm_lab.paper_agent.longform import assemble_longform, build_longform
from cumcm_lab.paper_agent.longform_generic import (
    build_generic_longform,
    is_english_mode,
    translate_heading_to_english,
)
from cumcm_lab.paper_agent.pipeline import build_paper
from cumcm_lab.paper_agent.typeset_formal import (
    export_markdown_bundle,
    markdown_to_latex,
    write_cumcm_tex,
)
from cumcm_lab.paper_strategy.language_lint import lint_language


REPO_ROOT = Path(__file__).resolve().parents[1]
APMCM_TEMPLATE = (
    REPO_ROOT / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "apmcm.tex"
)
APMCM_GUIDE = (
    REPO_ROOT / ".agents" / "skills" / "qimen-router" / "references" / "apmcm-english-path.md"
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

try:
    import pymupdf as _PYMUPDF  # type: ignore
except ImportError:
    _PYMUPDF = None


def _prod_cost(demand: list[float], unit_cost: float) -> float:
    return sum(demand) * unit_cost


def _verify_cost(demand: list[float], unit_cost: float) -> float:
    total = 0.0
    for d in demand:
        total += float(d)
    return total * float(unit_cost)


def _make_english_plot(path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5.5, 3.2), dpi=150)
    x = [1, 2, 3, 4, 5]
    y_base = [12.0, 14.5, 16.0, 18.2, 20.5]
    y_prop = [10.4, 12.1, 13.5, 15.0, 16.8]
    ax.plot(x, y_base, marker="o", label="Baseline Policy")
    ax.plot(x, y_prop, marker="s", label="Constrained MILP Policy")
    ax.set_xlabel("Planning Period (days)")
    ax.set_ylabel("Total Dispatch Cost (USD)")
    ax.set_title("Dispatch Cost Comparison Across Planning Periods")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


class ApmcmTemplateTests(unittest.TestCase):
    def test_apmcm_template_and_guide_exist_with_required_structure(self) -> None:
        self.assertTrue(APMCM_TEMPLATE.is_file())
        self.assertTrue(APMCM_GUIDE.is_file())
        tex = APMCM_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(r"\documentclass[12pt,a4paper]{article}", tex)
        self.assertIn("margin=1in", tex)
        for pkg in (
            "amsmath",
            "amssymb",
            "booktabs",
            "graphicx",
            "hyperref",
            "fancyhdr",
            "geometry",
            "caption",
            "float",
            "listings",
        ):
            self.assertIn(pkg, tex)
        self.assertNotIn("ctex", tex)
        self.assertNotIn("xeCJK", tex)
        self.assertIn("Summary Sheet", tex)
        self.assertIn("Problem Chosen", tex)
        self.assertIn("Team Control Number", tex)
        self.assertIn(r"\teamcontrolnumber", tex)
        self.assertIn(r"Page \thepage\ of \pageref{LastPage}", tex)
        self.assertIn(r"\section*{AI Usage Declaration}", tex)
        self.assertIn(r"\section*{Appendices}", tex)
        self.assertIn("pdfauthor={}", tex)
        self.assertIsNone(CJK_RE.search(tex))
        self.assertEqual(paper_check.check_source(tex), [])

    @unittest.skipUnless(shutil.which("xelatex"), "xelatex not installed")
    def test_apmcm_template_compiles_cleanly_with_xelatex_and_passes_qa(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-apmcm-tpl-") as tmp:
            work = Path(tmp)
            tex_copy = work / "apmcm.tex"
            shutil.copy2(APMCM_TEMPLATE, tex_copy)
            for _ in range(2):
                proc = subprocess.run(
                    ["xelatex", "-interaction=nonstopmode", tex_copy.name],
                    cwd=str(work),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=90,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout[-1200:])
            pdf_path = work / "apmcm.pdf"
            log_path = work / "apmcm.log"
            self.assertTrue(pdf_path.is_file())
            self.assertEqual(paper_check.check_log(log_path.read_text(encoding="utf-8", errors="replace")), [])
            if _PYMUPDF is not None:
                self.assertEqual(paper_check.check_pdf(pdf_path)[0], [])
                self.assertEqual(paper_check.check_apmcm_layout(pdf_path), [])
                with _PYMUPDF.open(pdf_path) as doc:
                    self.assertGreaterEqual(len(doc), 3)
                    p1 = doc[0].get_text()
                    p2 = doc[1].get_text()
                    self.assertIn("Summary Sheet", p1)
                    self.assertIn("APMCM0000", p1)
                    self.assertIn("Team #APMCM0000", p2)
                    self.assertRegex(p2, r"Page\s+2\s+of\s+\d+")


class ApmcmModeAndLongformTests(unittest.TestCase):
    def test_english_mode_detection_and_cumcm_isolation(self) -> None:
        for contest in ("APMCM", "2026 APMCM", "MCM", "ICM", "MCM/ICM", "apmcm2026"):
            self.assertTrue(is_english_mode({"contest": contest}), contest)
        self.assertTrue(is_english_mode({"contest": "CUMCM", "language": "en"}))
        for contest in ("CUMCM", "2026 CUMCM", "cumcm2026", "MathorCup", ""):
            self.assertFalse(is_english_mode({"contest": contest}), contest)
        self.assertFalse(is_english_mode({"contest": "APMCM", "language": "zh"}))
        self.assertEqual(translate_heading_to_english("问题重述"), "Introduction and Problem Restatement")
        self.assertEqual(translate_heading_to_english("符号说明"), "Notations")
        self.assertEqual(translate_heading_to_english("灵敏度分析"), "Sensitivity Analysis and Validation")

    def test_english_generic_longform_has_zero_chinese_boilerplate(self) -> None:
        pack = {
            "contest": "APMCM",
            "language": "en",
            "problem_code": "A",
            "team_control_number": "2601234",
            "title": "Dynamic Thermal Control of Solar Microgrids",
            "problem_type": "optimization",
            "user_insight": "Decompose daily storage dispatch into a rolling convex subproblem.",
            "problem_facts": {
                "objectives": "minimize total operating cost under peak load bounds",
                "objects": ["solar microgrid", "thermal battery"],
                "variables": ["hourly dispatch power", "storage state of charge"],
                "constraints": ["energy balance", "inverter capacity limit"],
                "assumptions": ["hourly demand profile is piecewise constant"],
            },
            "symbols": [
                {"symbol": "$P_t$", "meaning": "dispatch power at hour $t$ (kW)"},
                {"symbol": "$E_t$", "meaning": "stored thermal energy at hour $t$ (kWh)"},
            ],
            "formalization": {
                "mathematical_translation": "a linear dispatch model coupling storage dynamics with peak caps",
                "algorithm_steps": ["preprocess load series", "solve LP with HiGHS", "verify hourly balance residuals"],
                "limitations": "results apply to the 7-day sample horizon and neglect inverter switching wear",
            },
        }
        eq = EquationRegistry()
        sections = build_generic_longform(
            insight={"raw_user_insight": pack["user_insight"]},
            formal=pack["formalization"],
            numbers={"peak_load_kw": {"value": 420.5, "unit": "kW", "scope": "7-day sample"}},
            equations=eq,
            pack=pack,
        )
        self.assertEqual(sections.get("_language"), "en")
        md = assemble_longform(sections, figures=[], pack=pack)
        self.assertIn("## Summary", md)
        self.assertIn("## Introduction and Problem Restatement", md)
        self.assertIn("## Model Formulation and Solution", md)
        self.assertIn("## Conclusions", md)
        self.assertIsNone(CJK_RE.search(md), f"Unexpected Chinese found in English markdown: {CJK_RE.findall(md)}")

        # Even when an English equation spec omits declared symbols, diagnostics remain English-only.
        gap_pack = {
            **pack,
            "equations": [{"id": "eq:gap", "latex": "y = a x + b"}],
        }
        from cumcm_lab.paper_agent.longform_generic import _eq_registry

        gap_sections = build_generic_longform(
            insight={"raw_user_insight": pack["user_insight"]},
            formal=pack["formalization"],
            numbers={},
            equations=_eq_registry(gap_pack),
            pack=gap_pack,
        )
        gap_md = assemble_longform(gap_sections, figures=[], pack=gap_pack)
        self.assertIn("Draft gap:", gap_md)
        self.assertIsNone(CJK_RE.search(gap_md), f"Chinese leaked via equation gap: {CJK_RE.findall(gap_md)}")

    def test_chinese_cumcm_and_mcm_template_selection_backward_compat(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-compat-") as tmp:
            root = Path(tmp)
            (root / "paper").mkdir()
            (root / "paper" / "candidate.md").write_text(
                "## 摘要\n中文摘要测试。\n## 问题重述\n中文问题内容。\n",
                encoding="utf-8",
            )
            cn_tex = write_cumcm_tex(
                root,
                {"_section_contract": "{}"},
                {},
                title="中文国赛测试",
                competition_pack={"contest": "CUMCM", "problem_code": "A"},
            ).read_text(encoding="utf-8")
            self.assertIn(r"\usepackage{ctex}", cn_tex)
            self.assertIn(r"\section{问题重述}", cn_tex)

            en_root = root / "en_run"
            (en_root / "paper").mkdir(parents=True)
            (en_root / "paper" / "candidate.md").write_text(
                "## Summary\nEnglish summary content.\n## Introduction and Problem Restatement\nProblem context.\n",
                encoding="utf-8",
            )
            mcm_tex = write_cumcm_tex(
                en_root,
                {"_section_contract": "{}"},
                {},
                title="MCM Dispatch Study",
                competition_pack={"contest": "MCM", "problem_code": "C", "team_control_number": "2611111"},
            ).read_text(encoding="utf-8")
            self.assertNotIn("xeCJK", mcm_tex)
            self.assertIn(r"\newcommand{\contestname}{MCM}", mcm_tex)
            self.assertIn(r"\newcommand{\problemchosen}{C}", mcm_tex)
            self.assertIn(r"\newcommand{\teamcontrolnumber}{2611111}", mcm_tex)
            self.assertIsNone(CJK_RE.search(mcm_tex))


class ApmcmEndToEndPipelineTests(unittest.TestCase):
    def test_real_end_to_end_export_markdown_bundle_pdf_and_docx(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory(prefix="qimen-apmcm-bundle-") as tmp:
            root = Path(tmp)
            src_dir = root / "src"
            fig_path = _make_english_plot(src_dir / "figures" / "dispatch_cost.png")
            md_path = src_dir / "apmcm_solution.md"
            md_path.write_text(
                "# Multi-Period Microgrid Dispatch Under Demand Uncertainty\n\n"
                "## Summary\n"
                "This paper formulates a constrained linear dispatch model for an islanded microgrid "
                "over a 5-day horizon. Across five operating periods, the constrained policy reduces "
                "total dispatch cost from 81.20 USD to 67.80 USD while satisfying all hourly balance "
                "constraints with zero residual violation. Results are bounded to the tested 5-day profile "
                "and do not claim global optimality under unmodeled stochastic failures.\n\n"
                "**Keywords:** microgrid dispatch; linear programming; sensitivity analysis; energy storage\n\n"
                "## 1. Introduction and Problem Restatement\n"
                "We study hourly power scheduling for a hybrid solar-storage microgrid [1]. "
                "Our objective is to minimize cumulative dispatch cost subject to generator capacity and storage bounds.\n\n"
                "## 2. Assumptions and Justifications\n"
                "1. Demand and solar generation are piecewise constant within each hourly interval.\n"
                "2. Round-trip storage efficiency remains constant over the 5-day planning window [2].\n\n"
                "## 3. Notations\n"
                "Table 1 summarizes the primary decision variables and parameters.\n\n"
                "Table 1. Primary mathematical notations and units.\n\n"
                "| Symbol | Description | Unit |\n"
                "| --- | --- | --- |\n"
                "| $P_t$ | Generator dispatch power in period $t$ | kW |\n"
                "| $E_t$ | Stored energy level at the end of period $t$ | kWh |\n"
                "| $c_t$ | Marginal generation cost | USD/kWh |\n\n"
                "## 4. Model Formulation and Solution\n"
                "The hourly energy balance and cost objective are given by:\n\n"
                "$$\\min_{P_t, E_t} \\sum_{t=1}^{T} c_t P_t$$\n\n"
                "(eq:obj)\n\n"
                "As illustrated in Figure 1, the constrained schedule stays strictly below the baseline cost across all five days.\n\n"
                "![Figure 1: Dispatch cost comparison across planning periods (USD)](figures/dispatch_cost.png)\n\n"
                "## 5. Sensitivity Analysis and Validation\n"
                "Perturbing storage efficiency by plus or minus 5% shifts total cost within 2.4% while preserving feasibility.\n\n"
                "## 6. Strengths, Weaknesses, and Extensions\n"
                "The linear formulation admits exact verification via independent primal residual checks. "
                "A key limitation is the deterministic demand assumption; multi-stage stochastic programming is left for future work.\n\n"
                "## References\n"
                "[1] Bertsimas D, Tsitsiklis J N. Introduction to Linear Optimization. Athena Scientific, 1997.\n"
                "[2] Boyd S, Vandenberghe L. Convex Optimization. Cambridge University Press, 2004.\n\n"
                "## AI Usage Declaration\n"
                "No AI tools were used to fabricate numerical data or references; formatting checks were verified manually by the team.\n\n"
                "## Appendices\n"
                "```python\n"
                "def total_cost(power, unit_cost):\n"
                "    return sum(p * unit_cost for p in power)\n"
                "```\n",
                encoding="utf-8",
            )
            out_dir = root / "export"
            has_xelatex = bool(shutil.which("xelatex"))
            bundle = export_markdown_bundle(
                md_path,
                out_dir,
                contest="APMCM",
                team_number="2609876",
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
            self.assertIn(r"\newcommand{\teamcontrolnumber}{2609876}", tex)
            self.assertIn(r"\newcommand{\problemchosen}{B}", tex)
            self.assertIn(r"Table~\ref{tab:1}", tex)
            self.assertIn(r"Figure~\ref{fig:1}", tex)
            self.assertIn(r"\cite{ref1}", tex)
            self.assertIn(r"\cite{ref2}", tex)
            self.assertNotIn("xeCJK", tex)
            self.assertIsNone(CJK_RE.search(tex), f"Unexpected Chinese in .tex: {CJK_RE.findall(tex)}")
            self.assertEqual(paper_check.check_source(tex), [])
            self.assertEqual(
                paper_check._reference_errors(tex, paper_check._bibliography_text(tex_path, tex)),
                [],
            )

            # Verify DOCX quality: zero Chinese, Summary Sheet, embedded figure, table, English header
            doc = Document(docx_path)
            all_docx_text = "\n".join(p.text for p in doc.paragraphs)
            for tbl in doc.tables:
                for row in tbl.rows:
                    all_docx_text += "\n" + " ".join(cell.text for cell in row.cells)
            self.assertIn("Summary Sheet", all_docx_text)
            self.assertIn("2609876", all_docx_text)
            self.assertIn("Keywords:", all_docx_text)
            self.assertIn("Introduction and Problem Restatement", all_docx_text)
            self.assertIsNone(CJK_RE.search(all_docx_text), f"Unexpected Chinese in DOCX: {CJK_RE.findall(all_docx_text)}")
            with ZipFile(docx_path) as zf:
                self.assertTrue(any(name.startswith("word/media/") for name in zf.namelist()))
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertGreater(doc_xml.count("<w:drawing>"), 0)
                header_xml = "".join(
                    zf.read(name).decode("utf-8")
                    for name in zf.namelist()
                    if name.startswith("word/header") and name.endswith(".xml")
                )
                self.assertIn("Team #2609876", header_xml)

            if has_xelatex:
                self.assertIsNotNone(bundle["pdf"], bundle.get("compile_report"))
                pdf_path = Path(bundle["pdf"])
                self.assertTrue(pdf_path.is_file())
                if _PYMUPDF is not None:
                    self.assertEqual(paper_check.check_pdf(pdf_path)[0], [])
                    self.assertEqual(paper_check.check_apmcm_layout(pdf_path), [])
                    with _PYMUPDF.open(pdf_path) as pdf_doc:
                        full_text = "\n".join(page.get_text() for page in pdf_doc)
                        p1_text = pdf_doc[0].get_text()
                        self.assertIsNone(CJK_RE.search(full_text), f"Unexpected Chinese in PDF: {CJK_RE.findall(full_text)}")
                        self.assertIn("Team #2609876", full_text)
                        self.assertIn("Summary Sheet", p1_text)
                        self.assertIn("microgrid dispatch", p1_text)
                        self.assertEqual(p1_text.count("Keywords:"), 1, p1_text)
                        self.assertIn("Dispatch cost comparison across planning periods", full_text)

    def test_real_end_to_end_build_paper_apmcm_english(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory(prefix="qimen-apmcm-dag-") as tmp:
            project = Path(tmp)
            fig_png = _make_english_plot(project / "assets" / "fig_cost.png")
            claim_text = "The verified 3-period dispatch cost is 30.0 USD under unit cost 2.0 USD"
            ck = run_independent_check(
                claim_id="C1",
                kind="HAND_CALC_SMALL_CASE",
                production=_prod_cost,
                verifier=_verify_cost,
                inputs={"demand": [4.0, 5.0, 6.0], "unit_cost": 2.0},
            )
            pack = {
                "schema_version": 1,
                "contest": "APMCM",
                "language": "en",
                "year": "2026",
                "problem_code": "A",
                "team_control_number": "2604321",
                "title": "Constrained Dispatch Cost Verification for Hybrid Microgrids",
                "problem_type": "optimization",
                "keywords": ["microgrid dispatch", "cost verification", "linear model"],
                "user_insight": "Separate hourly demand balance verification from cost aggregation.",
                "problem_facts": {
                    "objectives": "compute verified multi-period dispatch cost",
                    "objects": ["hybrid microgrid"],
                    "variables": ["period demand", "dispatch cost"],
                    "constraints": ["non-negative dispatch"],
                    "assumptions": ["constant unit cost over the 3-period test case"],
                },
                "formalization": {
                    "mathematical_translation": "linear cost aggregation over verified hourly demand",
                    "structural_claim": claim_text,
                    "assumptions": [
                        {
                            "text": "hourly unit cost is fixed at 2.0 USD",
                            "source": "benchmark specification",
                            "impact": "keeps total cost linear in demand",
                            "scope": "3-period benchmark",
                        }
                    ],
                    "algorithm_steps": ["aggregate period demand", "multiply by unit cost"],
                },
                "symbols": [
                    {"symbol": "C", "meaning": "total multi-period dispatch cost (USD)"},
                    {"symbol": "d_t", "meaning": "demand in period t (kWh)"},
                    {"symbol": "c", "meaning": "unit dispatch cost (USD/kWh)"},
                    {"symbol": "t", "meaning": "planning period index"},
                ],
                "equations": [
                    {"id": "eq:cost", "latex": r"C = \sum_{t=1}^{3} c \cdot d_t", "symbols": ["C", "c", "d_t", "t"]},
                ],
                "formula_implementation_trace": [
                    {
                        "equation_id": "eq:cost",
                        "data_fields": ["demand", "unit_cost"],
                        "implementation_function": ck["production_path"],
                        "test": ck["verification_path"],
                        "claim_id": "C1",
                        "paper_section": "model",
                        "experiment_id": "EXP1",
                    }
                ],
                "experiment_records": [
                    {
                        "experiment_id": "EXP1",
                        "result": 30.0,
                        "scope": "3-period benchmark case",
                        "comparison": "hand calculation cross-check",
                    }
                ],
                "figures": [
                    {
                        "id": "fig_cost",
                        "figure_id": "fig_cost",
                        "path": str(fig_png),
                        "caption": "Figure 1: Dispatch cost comparison across periods (USD, m-scale baseline)",
                        "supports_claim": "C1",
                        "supports_idea": "I1",
                        "why_needed": "Compares baseline and constrained dispatch costs across periods",
                        "data_source": "EXP1",
                        "paper_section": "figure_notes",
                    }
                ],
                "idea_argument_trace": [
                    {
                        "idea_id": "I1",
                        "source": "AI_SUPPLEMENT",
                        "original_text": "Separate hourly demand balance verification from cost aggregation.",
                        "adoption_status": "ADOPTED_CORE",
                        "reason": "independently verified small-case check",
                        "paper_usage": "results",
                        "evidence_status": "VERIFIED",
                        "formalization": "linear cost aggregation over verified hourly demand",
                        "model_component_changed": "cost aggregation",
                        "claim": claim_text,
                        "mechanism": "direct summation of period costs",
                        "required_evidence": ["EXP1"],
                        "experiment_id": "EXP1",
                        "result": 30.0,
                        "failure_or_limit": "Applies strictly to the 3-period constant-cost benchmark case",
                        "paper_section": "results",
                        "paper_sentence_or_claim_id": "C1",
                        "claim_id": "C1",
                    }
                ],
                "scientific_checks": [ck],
            }
            # Bind author confirmation and scientific check context_sha256 to current pack context
            from cumcm_lab.paper_agent.evidence_freshness import claim_context, fingerprint

            trace = pack["idea_argument_trace"][0]
            ctx_sha = fingerprint(claim_context(pack, "C1"))
            subject = {k: trace.get(k) for k in ("claim_id", "claim", "formalization", "failure_or_limit", "adoption_status")}
            trace["author_confirmation"] = {
                "source": "USER_ORIGINAL",
                "response": "TEST FIXTURE: adopt this bounded English claim",
                "confirmed": True,
                "subject_sha256": digest(subject),
                "context_sha256": ctx_sha,
            }
            pack["scientific_checks"][0]["context_sha256"] = ctx_sha
            pack["scientific_checks"][0]["receipt_sha256"] = digest(
                {k: v for k, v in pack["scientific_checks"][0].items() if k != "receipt_sha256"}
            )

            result = build_paper(
                pack=pack,
                project=project,
                insight_text=pack["user_insight"],
                approvals={"delivery.staging": "apmcm-e2e-approval"},
                run_id="apmcm_e2e",
            )
            self.assertEqual(result["state"], "COMPLETED", result)
            run_dir = Path(result["run_dir"])
            md = (run_dir / "paper" / "candidate.md").read_text(encoding="utf-8")
            tex = (run_dir / "paper" / "main.tex").read_text(encoding="utf-8")
            self.assertIsNone(CJK_RE.search(md), f"Chinese leaked into candidate.md: {CJK_RE.findall(md)}")
            self.assertIsNone(CJK_RE.search(tex), f"Chinese leaked into main.tex: {CJK_RE.findall(tex)}")
            self.assertIn(r"\newcommand{\teamcontrolnumber}{2604321}", tex)
            self.assertIn(r"\newcommand{\contestname}{APMCM}", tex)
            self.assertNotIn("xeCJK", tex)

            docx_path = run_dir / "final" / "paper" / "final.docx"
            self.assertTrue(docx_path.is_file())
            doc = Document(docx_path)
            docx_text = "\n".join(p.text for p in doc.paragraphs)
            for tbl in doc.tables:
                for row in tbl.rows:
                    docx_text += "\n" + " ".join(c.text for c in row.cells)
            self.assertIn("Summary Sheet", docx_text)
            self.assertIn("2604321", docx_text)
            self.assertIsNone(CJK_RE.search(docx_text), f"Chinese leaked into final.docx: {CJK_RE.findall(docx_text)}")

            if shutil.which("xelatex"):
                import json

                render_report = json.loads((run_dir / "paper" / "render-report.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    (render_report.get("formal_typesetting") or {}).get("status"),
                    "SUCCESS",
                    render_report.get("formal_typesetting"),
                )
                pdf_path = run_dir / "final" / "paper" / "final.pdf"
                self.assertTrue(pdf_path.is_file())
                if _PYMUPDF is not None:
                    self.assertEqual(paper_check.check_pdf(pdf_path)[0], [])
                    self.assertEqual(
                        paper_check.check_apmcm_layout(pdf_path, require_references=False),
                        [],
                    )
                    with _PYMUPDF.open(pdf_path) as pdf_doc:
                        pdf_text = "\n".join(p.get_text() for p in pdf_doc)
                        self.assertIn("Summary Sheet", pdf_doc[0].get_text())
                        self.assertIn("Team #2604321", pdf_text)
                        self.assertIsNone(CJK_RE.search(pdf_text), f"Chinese leaked into final.pdf: {CJK_RE.findall(pdf_text)}")


class EnglishLanguageLintTests(unittest.TestCase):
    def test_flags_unverified_english_epistemic_overclaims(self) -> None:
        cases = (
            ("Our heuristic search obtains the globally optimal dispatch plan.", "OPTIMALITY_UPGRADE"),
            ("Simulated annealing reaches the global optimum in 10 seconds.", "OPTIMALITY_UPGRADE"),
            ("The simulation proves that our policy dominates every alternative.", "EXPERIMENT_AS_PROOF"),
            ("The p-value statistically proves that income drives adoption.", "EXPERIMENT_AS_PROOF"),
            ("Regression analysis shows that temperature causes higher demand.", "CAUSAL_UPGRADE"),
            ("Observational survey data establishes a causal effect of price on loyalty.", "CAUSAL_UPGRADE"),
            ("Our neural network is 100% accurate on future load forecasting.", "ACCURACY_OVERCLAIM"),
            (
                "Task 1 achieves MIP Gap = 0.00% via HiGHS. On Task 2, our genetic algorithm finds the globally optimal plan.",
                "OPTIMALITY_UPGRADE",
            ),
            (
                "Although the MILP hit the time limit, we still claim the solution is globally optimal.",
                "OPTIMALITY_UPGRADE",
            ),
        )
        for text, expected_code in cases:
            with self.subTest(text=text):
                codes = {item["code"] for item in lint_language(text)}
                self.assertIn(expected_code, codes, f"Expected {expected_code} for: {text}")

    def test_allows_certified_and_honestly_qualified_english_statements(self) -> None:
        honest_cases = (
            "HiGHS solved the MILP with MIP Gap = 0.00%, yielding a globally optimal schedule for the 24-hour instance.",
            "Due to non-convexity, multi-start SLSQP cannot guarantee a globally optimal solution.",
            "We do not claim a global optimum because the time limit was reached.",
            "Observational correlation does not establish a causal effect between rainfall and ridership.",
            "Omitting the capacity constraint causes schedule infeasibility in peak hours.",
            "Theorem 1 proves that the feasible region is compact and convex.",
            "No empirical forecasting model is 100% accurate under regime shifts.",
        )
        for text in honest_cases:
            with self.subTest(text=text):
                self.assertEqual(lint_language(text), [], f"False positive on: {text}")


@unittest.skipUnless(_PYMUPDF is not None, "pymupdf not installed")
class ApmcmPaperCheckTests(unittest.TestCase):
    def _build_pdf(self, path: Path, pages: list[str], *, author: str = "") -> Path:
        import pymupdf

        with pymupdf.open() as doc:
            for txt in pages:
                page = doc.new_page(width=595.28, height=841.89)
                if txt:
                    page.insert_text((72, 90), txt, fontsize=11)
            if author:
                doc.set_metadata({"author": author})
            doc.save(path)
        return path

    def test_check_apmcm_layout_passes_valid_and_catches_violations(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-apmcm-chk-") as tmp:
            root = Path(tmp)
            good = self._build_pdf(
                root / "good.pdf",
                [
                    "Problem Chosen: A\n2026 APMCM Summary Sheet\nTeam Control Number: 2601111\n"
                    "Summary\nConcise findings.\nKeywords: modeling; optimization",
                    "Team #2601111    Page 2 of 3\n1. Introduction and Problem Restatement\nBody prose.",
                    "Team #2601111    Page 3 of 3\nReferences\n[1] Author, 2024.",
                ],
            )
            self.assertEqual(paper_check.check_apmcm_layout(good), [])

            leak_meta = self._build_pdf(
                root / "meta_leak.pdf",
                [
                    "Problem Chosen: A\n2026 APMCM Summary Sheet\nTeam Control Number: 2601111\n"
                    "Summary\nConcise findings.\nKeywords: modeling",
                    "Team #2601111    Page 2 of 2\nReferences\n[1] Ref.",
                ],
                author="Jane Doe",
            )
            self.assertTrue(any("metadata" in e.lower() for e in paper_check.check_apmcm_layout(leak_meta)))

            identity_leak = self._build_pdf(
                root / "id_leak.pdf",
                [
                    "Problem Chosen: A\nTeam Control Number: 2601111\nStudent Name: Alice\nSummary\nKeywords: k",
                    "Team #2601111    Page 2 of 2\nReferences\n[1] Ref.",
                ],
            )
            self.assertTrue(any("identity" in e.lower() for e in paper_check.check_apmcm_layout(identity_leak)))

            cn_leak = root / "cn_leak.pdf"
            import pymupdf

            with pymupdf.open() as doc:
                p1 = doc.new_page(width=595.28, height=841.89)
                p1.insert_text((72, 90), "Problem Chosen: A\nTeam Control Number: 2601111\nSummary\nKeywords: k")
                p2 = doc.new_page(width=595.28, height=841.89)
                p2.insert_text((72, 90), "Team #2601111 Page 2 of 2\nReferences\n")
                p2.insert_text((72, 160), "表 1 汇总结果", fontname="china-s")
                doc.save(cn_leak)
            self.assertTrue(any("chinese" in e.lower() for e in paper_check.check_apmcm_layout(cn_leak)))

            blank_and_no_ref = self._build_pdf(
                root / "blank.pdf",
                [
                    "Problem Chosen: A\nTeam Control Number: 2601111\nSummary\nKeywords: k\n1. Introduction",
                    "",
                ],
            )
            errs = paper_check.check_apmcm_layout(blank_and_no_ref)
            self.assertTrue(any("blank" in e.lower() for e in errs))
            self.assertTrue(any("page 2" in e.lower() for e in errs))
            self.assertTrue(any("references" in e.lower() for e in errs))


if __name__ == "__main__":
    unittest.main()
