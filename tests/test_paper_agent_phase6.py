"""Phase 6: live literature refusals, covering experiment, equations, long-form, revision cap."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_agent.equations import EquationRegistry, default_b_task_registry
from cumcm_lab.paper_agent.experiment_live import covering_experiment, detect_gaps
from cumcm_lab.paper_agent.literature_live import refuse_pretty_text_without_evidence, verify_doi
from cumcm_lab.paper_agent.longform import abstract_consistency_check, assemble_longform, build_longform
from cumcm_lab.paper_agent.pipeline import build_paper
from cumcm_lab.paper_agent.review import MAX_REVISION_ROUNDS, revise_bounded
from cumcm_lab.paper_agent.robustness_live import run_robustness


INSIGHT = (
    "我最想把固定密集扫点改成“少量保证覆盖的骨架点 + 根据信息自适应加点”，"
    "并且某频道的定位区域一旦能被 20 m 清除圆完全覆盖，就立即停止继续测向。"
)


class EquationRegistryTests(unittest.TestCase):
    def test_duplicate_id_refused(self) -> None:
        registry = EquationRegistry()
        registry.define_symbol("a", "radius")
        registry.add("eq:a", "a=1", used_symbols=["a"], cited_in=["m"])
        with self.assertRaises(ValueError):
            registry.add("eq:a", "a=2", used_symbols=["a"], cited_in=["m"])

    def test_symbol_must_be_defined_first(self) -> None:
        registry = EquationRegistry()
        with self.assertRaises(ValueError) as ctx:
            registry.add("eq:x", "x=1", used_symbols=["x"], cited_in=["m"])
        self.assertIn("SYMBOL_USED_BEFORE_DEFINITION", str(ctx.exception))


class LiteratureContractTests(unittest.TestCase):
    def test_pretty_text_without_citation_is_refused(self) -> None:
        self.assertEqual(
            refuse_pretty_text_without_evidence("elegant prose", None),
            "NATURE_RECORD_WITHOUT_CITATION",
        )

    def test_empty_doi_is_unverified(self) -> None:
        row = verify_doi("")
        self.assertFalse(row["verified"])
        self.assertEqual(row["reason"], "DOI_MISSING")

    def test_fake_doi_does_not_enter_verified_set(self) -> None:
        row = verify_doi("10.0000/this-doi-does-not-exist-qimen-phase6")
        self.assertFalse(row["verified"])


class ExperimentTests(unittest.TestCase):
    def test_covering_at_1123_is_computed(self) -> None:
        result = covering_experiment(a=1123.0)
        self.assertTrue(result["effective_input_changed"])
        self.assertGreater(result["worst_nearest_m"], 0)
        self.assertTrue(result["covers_1000"])

    def test_gaps_when_q1_missing(self) -> None:
        self.assertIn("q1_validation", detect_gaps({"q1_cases": None, "q2_scenarios": [1], "q3_seed0_pooled_sec_per_source": 1}))

    def test_robustness_rows_all_change_input(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-rob-"))
        (root / "experiments").mkdir()
        (root / "tables").mkdir()
        payload = run_robustness(root, {})
        self.assertTrue(payload["all_effective"])
        self.assertGreaterEqual(len(payload["rows"]), 2)


class LongformTests(unittest.TestCase):
    def test_required_sections_and_abstract_numbers(self) -> None:
        registry = default_b_task_registry()
        pack = {
                "problem_type": "cumcm-2026-b", "fixture_kind": "synthetic/test",
                "symbols": [{"symbol": "x", "meaning": "平面点横坐标"},
                            {"symbol": "y", "meaning": "平面点纵坐标"}],
                "equations": [{"id": "eq-distance", "symbols": ["x", "y"],
                    "expression": "x**2+y**2", "derivation": {
                        "premises": ["x、y为实数；只核对欧氏距离平方的代数变形"],
                        "domain": {"x": ["real"], "y": ["real"]},
                        "input": "x*x+y*y", "rule": "algebraic_equivalence",
                        "depends_on": [], "checks": [{"x": 3, "y": 4}, {"x": -3, "y": 4}]}}],
            }
        sections = build_longform(
            pack=pack,
            insight={"raw_user_insight": INSIGHT},
            formal={"symbols": [{"symbol": "P", "meaning": "可行集"}], "mathematical_translation": "形式化",
                    "structural_claim": "证书", "delta_from_baseline": "稀疏", "algorithm_steps": ["更新P"]},
            numbers={"q1_cases": 207, "q3_seed0_pooled_sec_per_source": 292.4177929767803,
                     "q3_practice_pooled": 276.381104, "q3_version": "q3_count_h4_v1",
                     "q3_algorithm": {"horizon": 4, "worlds": 3, "beam": 2, "particles": 96}},
            equations=registry,
            generated={"covers_1000": True, "worst_nearest_m": 999.0, "analytic_h_a": 999.9, "gaps": []},
        )
        markdown = assemble_longform(sections, figures=[], pack=pack)
        self.assertIn("eq-distance", markdown)
        self.assertIn("_section_contract", sections)
        self.assertIn("eq-distance", sections["model"])
        self.assertIn("x^{2} + y^{2}", sections["model"])
        self.assertNotIn("eq:skeleton", sections["model"])
        self.assertIn("尚未核验", sections["abstract"])
        for unsupported in ("207", "292.418", "999.000", "组通过"):
            self.assertNotIn(unsupported, sections["results"])
            self.assertNotIn(unsupported, sections["abstract"])
        check = abstract_consistency_check(sections, {}, {"claims": []})
        self.assertTrue(check["passed"], check)

    def test_revision_budget_stops(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-rev-"))
        (root / "paper").mkdir()
        (root / "revisions").mkdir()
        registry = default_b_task_registry()
        result = revise_bounded(
            root,
            sections={"abstract": "x"},
            review={"findings": [{"code": "INSIGHT_NOT_IN_PAPER", "severity": "high"}]},
            numbers={},
            insight={"raw_user_insight": INSIGHT},
            formal={"symbols": [], "algorithm_steps": []},
            figures=[],
            equations=registry,
            round_index=MAX_REVISION_ROUNDS + 1,
        )
        self.assertEqual(result["report"]["needs_human"], [])
        self.assertEqual(result["report"]["stop_reason"], "REVISION_BUDGET")


class MissingResultsPipelineTests(unittest.TestCase):
    def test_missing_b_derivation_blocks_before_experiments(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-p6-") as directory:
            result = build_paper(
                pack={"problem_type": "cumcm-2026-b"},
                project=Path(directory), insight_text=INSIGHT,
                approvals={"delivery.staging": "phase6-experiment-copy"},
                run_id="missing-q1", drop_certified=["Q1_VALIDATION_SUMMARY.json"],
            )
            self.assertEqual(result["state"], "BLOCKED", result)
            self.assertEqual(result["stop_reason"], "GEOMETRY_PHYSICS_DERIVATION_REQUIRED")
            self.assertEqual(result["completed_steps"], [])
            self.assertEqual(result["final_paper_level"], "INCOMPLETE")
            root = Path(result["run_dir"])
            for path in ("experiments/experiment-plan.json", "paper/candidate.md", "final/MANIFEST.json"):
                self.assertFalse((root / path).exists(), path)

    def test_valid_synthetic_evidence_and_author_input_can_complete_candidate(self):
        from tests.test_paper_fidelity_closeout import fixture
        from cumcm_lab.paper_agent.evidence_freshness import claim_verification_status
        pack,_=fixture()
        self.assertEqual(claim_verification_status(pack,"C1"),"VERIFIED")
        project=Path(tempfile.mkdtemp(prefix="qimen-valid-fixture-"))
        result=build_paper(project=project,pack=pack,run_id="valid-evidence",
            approvals={"delivery.staging":"synthetic-test-candidate-only"})
        self.assertEqual(result["state"],"COMPLETED",result)
        self.assertIn("paper.revise",result["completed_steps"])
        self.assertIn("delivery.staging",result["completed_steps"])
        self.assertNotEqual(result["final_paper_level"],"SUBMISSION_READY")
        self.assertTrue(Path(result["docx"]).is_file())
        self.assertTrue(Path(result["pdf"]).is_file())



class Phase61CloseoutTests(unittest.TestCase):
    def test_experiment_token_never_auto_submission_ready(self) -> None:
        from cumcm_lab.paper_agent.pipeline import classify_paper_level

        root = Path(tempfile.mkdtemp(prefix="qimen-level-"))
        paper = root / "paper"
        paper.mkdir(parents=True)
        (paper / "candidate.md").write_text("x" * 25000, encoding="utf-8")
        reviews = root / "reviews"
        reviews.mkdir()
        (reviews / "review.json").write_text(
            '{"math_ok": true, "numeric_ok": true, "evidence_ok": true}', encoding="utf-8"
        )
        (paper / "render-report.json").write_text(
            '{"formal_typesetting": {"status": "SUCCESS"}}', encoding="utf-8"
        )
        final = root / "final" / "paper"
        final.mkdir(parents=True)
        (final / "final.pdf").write_bytes(b"%PDF")
        (final / "final.docx").write_bytes(b"PK")
        self.assertEqual(classify_paper_level(root, "COMPLETED", {}), "DRAFT_READY")
        from cumcm_lab.paper_agent.evidence_freshness import review_subject
        import json
        (reviews / "review.json").write_text(json.dumps({
            "passed": True, "math_ok": True, "numeric_ok": True, "evidence_ok": True,
            "subject_snapshot": review_subject(root),
        }), encoding="utf-8")
        level = classify_paper_level(
            root, "COMPLETED", {"delivery.staging": "phase6-experiment-copy-not-submission"}
        )
        self.assertEqual(level, "SUBMISSION_CANDIDATE")

    def test_section_index_records_required_fields(self) -> None:
        from cumcm_lab.paper_agent.longform import write_section_index

        root = Path(tempfile.mkdtemp(prefix="qimen-idx-"))
        (root / "paper").mkdir()
        sections = {key: "正文" * 20 for key in (
            "abstract", "problem", "analysis", "assumptions", "symbols", "data", "model",
            "derivation", "solve", "experiment_design", "results", "figure_notes",
            "sensitivity", "robustness", "advantages", "limitations", "improvements",
            "conclusion", "references",
        )}
        path = write_section_index(
            root,
            sections,
            equations={"equations": [{"id": "eq:clear", "cited_in": ["model"]}]},
            figures=[{"id": "fig_skeleton"}],
        )
        payload = __import__("json").loads(path.read_text(encoding="utf-8"))
        row = payload["sections"][0]
        for key in ("section_id", "purpose", "claims", "evidence", "equations", "figures", "results", "references", "word_count", "review_status"):
            self.assertIn(key, row)

    def test_tex_uses_available_fonts_and_all_sections(self) -> None:
        from cumcm_lab.paper_agent.equations import default_b_task_registry
        from cumcm_lab.paper_agent.typeset_formal import write_cumcm_tex

        root = Path(tempfile.mkdtemp(prefix="qimen-tex-"))
        (root / "paper").mkdir()
        sections = {key: "段落一。\n\n段落二。" for key in (
            "abstract", "problem", "analysis", "assumptions", "symbols", "data", "model",
            "derivation", "solve", "experiment_design", "results", "figure_notes",
            "sensitivity", "robustness", "advantages", "limitations", "improvements",
            "conclusion", "references", "original_insight",
        )}
        tex = write_cumcm_tex(root, sections, default_b_task_registry().to_dict())
        text = tex.read_text(encoding="utf-8")
        self.assertIn("AutoFakeBold", text)
        self.assertNotIn("\\heiti\\bfseries", text)
        self.assertIn("\\section{数学推导}", text)
        self.assertIn("\\section{灵敏度分析}", text)
        self.assertIn("\\label{body:start}", text)

    def test_copy_risk_labels(self) -> None:
        from cumcm_lab.paper_agent.compare import _copy_risk

        self.assertEqual(_copy_risk(0.0, False), "NONE")
        self.assertEqual(_copy_risk(0.10, False), "LOW")
        self.assertEqual(_copy_risk(0.25, False), "MEDIUM")
        self.assertEqual(_copy_risk(0.5, False), "HIGH")
        self.assertEqual(_copy_risk(0.0, True), "HIGH")


if __name__ == "__main__":
    unittest.main()
