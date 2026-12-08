"""Formal One-Click wiring: fact sheet abstract + official figures."""

from __future__ import annotations

import json
import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.agent.efficiency import CacheBlocked
from cumcm_lab.figures.consistency import FigureConsistencyError
from cumcm_lab.paper_agent.evidence_freshness import review_is_current
from cumcm_lab.paper_agent.figures import render_figures
from cumcm_lab.paper_agent.incremental import refresh_candidate
from cumcm_lab.paper_agent.insight import freeze_raw_user_insight
from cumcm_lab.paper_agent.io import write_json
from cumcm_lab.paper_agent.longform import abstract_consistency_check, build_longform
from cumcm_lab.paper_agent.official_abstract import write_official_abstract
from cumcm_lab.paper_agent.official_figures import render_official_figures
from cumcm_lab.paper_agent.equations import default_b_task_registry


INSIGHT = {
    "raw_user_insight": (
        "我最想把固定密集扫点改成“少量保证覆盖的骨架点 + 根据信息自适应加点”，"
        "并且某频道的定位区域一旦能被 20 m 清除圆完全覆盖，就立即停止继续测向。"
    )
}


def _numbers(**extra):
    payload = {
        "q1_cases": 207,
        "q3_seed0_pooled_sec_per_source": 292.4177929767803,
        "q3_practice_pooled": 276.381104,
        "q2_scenarios": [
            {"scenario": "S1", "area_ratio": 1.0},
            {"scenario": "S2", "area_ratio": 0.86},
        ],
        "skeleton_a_m": 1123.0,
    }
    payload.update(extra)
    return payload


def _geometry_cases(cases):
    from cumcm_lab.paper_agent.experiment_live import nearest_distance
    return sum(abs(nearest_distance(tuple(row["point"]), [(0.0, 0.0)]) - row["radius"]) < 1e-10
               for row in cases)


def _geometry_independent(cases):
    import math
    accepted = 0
    for row in cases:
        x, y = row["point"]
        if math.isclose(math.sqrt(x*x + y*y), row["radius"], abs_tol=1e-10):
            accepted += 1
    return accepted


def _pooled_time(times):
    return sum(times) / len(times)


def _pooled_independent(times):
    import statistics
    return statistics.mean(times)


def _bind_fixture_checks(root):
    from cumcm_lab.paper_agent.fidelity import run_independent_check
    from cumcm_lab.paper_agent.evidence_freshness import claim_context
    pack_path = root / "inputs/project-pack.json"
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    value = json.loads((root / "inputs/certified/freeze.json").read_text(encoding="utf-8"))["evidence"]["fixed_seed0_pooled_sec_per_source"]
    cases = [{"point": [3*i, 4*i], "radius": 5*i} for i in range(207)]
    times = [value - 1, value + 1] * 9
    pack["data_files"] = [str(root / "inputs/certified/Q1_VALIDATION_SUMMARY.json"),
                          str(root / "inputs/certified/freeze.json")]
    pack["idea_argument_trace"] = [
        {"claim_id": "Q1-C04", "claim": "synthetic/test: finite geometric distance cases",
         "result": 207, "experiment_id": "Q1-fixture"},
        {"claim_id": "Q3-C-OFFLINE", "claim": "synthetic/test: pooled offline time",
         "result": value, "experiment_id": "Q3-fixture"}]
    pack["experiment_records"] = [
        {"experiment_id": "Q1-fixture", "cases": cases},
        {"experiment_id": "Q3-fixture", "times": times}]
    pack["scientific_checks"] = [
        run_independent_check(claim_id=cid, kind="INDEPENDENT_IMPLEMENTATION",
            production=production, verifier=verifier, inputs=inputs,
            scientific_context=claim_context(pack, cid))
        for cid, production, verifier, inputs in (
            ("Q1-C04", _geometry_cases, _geometry_independent, {"cases": cases}),
            ("Q3-C-OFFLINE", _pooled_time, _pooled_independent, {"times": times}))]
    write_json(pack_path, pack)


class OfficialAbstractTests(unittest.TestCase):
    def test_fact_sheet_is_the_source(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-abs-"))
        result = write_official_abstract(
            root,
            insight=INSIGHT,
            numbers=_numbers(),
            generated={"covers_1000": True, "worst_nearest_m": 999.98},
        )
        self.assertEqual(result["source"], "FACT_SHEET")
        self.assertTrue((root / "paper" / "abstract-fact-sheet.json").is_file())
        self.assertTrue((root / "paper" / "abstract-final.md").is_file())
        text = result["text"]
        self.assertNotIn("207", text)
        self.assertEqual(result["sheet"]["questions"]["Q1"]["result"], 207)
        self.assertIn("Q1", result["sheet"]["selection"]["omitted"])
        self.assertIn("292.418", text)
        self.assertIn("骨架", text)
        self.assertIn("20 m", text)
        self.assertIn("清除", text)
        self.assertNotIn("12.3", text)

    def test_not_run_blocked_from_abstract(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-absnr-"))
        result = write_official_abstract(
            root,
            insight=INSIGHT,
            numbers=_numbers(status="DESIGNED_NOT_RUN"),
        )
        self.assertEqual(result.get("source"), "BLOCKED_NOT_RUN")
        self.assertEqual(result.get("FORMAL_ABSTRACT_SOURCE"), "BLOCKED_NOT_RUN")
        text = result.get("text") or ""
        self.assertNotIn("207", text)
        self.assertNotIn("292.418", text)
        self.assertIn(
            "BLOCKED_NOT_RUN",
            json.loads((root / "paper" / "abstract-consistency.json").read_text(encoding="utf-8"))[
                "FORMAL_ABSTRACT_SOURCE"
            ],
        )

    def test_not_run_blocked_from_conclusion(self) -> None:
        sections = build_longform(
            pack={
                "problem_type": "cumcm-2026-b", "fixture_kind": "synthetic/test",
                "symbols": [{"symbol": "x", "meaning": "平面点横坐标"},
                            {"symbol": "y", "meaning": "平面点纵坐标"}],
                "equations": [{"id": "eq-distance", "symbols": ["x", "y"],
                    "expression": "x**2+y**2", "derivation": {
                        "premises": ["x、y为实数；只核对欧氏距离平方的代数变形"],
                        "domain": {"x": ["real"], "y": ["real"]},
                        "input": "x*x+y*y", "rule": "algebraic_equivalence",
                        "depends_on": [], "checks": [{"x": 3, "y": 4}, {"x": -3, "y": 4}]}}],
            },
            insight=INSIGHT,
            formal={"symbols": [{"symbol": "P", "meaning": "可行集"}], "mathematical_translation": "形式化",
                    "structural_claim": "证书", "delta_from_baseline": "稀疏", "algorithm_steps": ["更新P"]},
            numbers=_numbers(status="DESIGNED_NOT_RUN"),
            equations=default_b_task_registry(),
            generated={"covers_1000": True, "worst_nearest_m": 999.0, "analytic_h_a": 999.9},
        )
        self.assertIn("尚未核验", sections["abstract"])
        self.assertIn("eq-distance", sections["model"])
        self.assertNotIn("292.418", sections["abstract"])
        self.assertNotIn("207", sections["abstract"])
        self.assertNotIn("292.418", sections["conclusion"])
        self.assertNotIn("207", sections["conclusion"])

    def test_longform_keeps_source_equations_separate_from_legacy_results(self) -> None:
        sections = build_longform(
            pack={
                "problem_type": "cumcm-2026-b", "fixture_kind": "synthetic/test",
                "symbols": [{"symbol": "x", "meaning": "平面点横坐标"},
                            {"symbol": "y", "meaning": "平面点纵坐标"}],
                "equations": [{"id": "eq-distance", "symbols": ["x", "y"],
                    "expression": "x**2+y**2", "derivation": {
                        "premises": ["x、y为实数；只核对欧氏距离平方的代数变形"],
                        "domain": {"x": ["real"], "y": ["real"]},
                        "input": "x*x+y*y", "rule": "algebraic_equivalence",
                        "depends_on": [], "checks": [{"x": 3, "y": 4}, {"x": -3, "y": 4}]}}],
            },
            insight=INSIGHT,
            formal={"symbols": [{"symbol": "P", "meaning": "可行集"}], "mathematical_translation": "形式化",
                    "structural_claim": "证书", "delta_from_baseline": "稀疏", "algorithm_steps": ["更新P"]},
            numbers=_numbers(),
            equations=default_b_task_registry(),
            generated={"covers_1000": True, "worst_nearest_m": 999.0, "analytic_h_a": 999.9},
        )
        self.assertIn("_section_contract", sections)
        self.assertIn("eq-distance", sections["model"])
        self.assertIn("x^{2} + y^{2}", sections["model"])
        self.assertNotIn("eq:skeleton", sections["model"])
        self.assertIn("尚未核验", sections["abstract"])
        for unsupported in ("18 场景", "292.418", "207", "999.000"):
            self.assertNotIn(unsupported, sections["abstract"])
            self.assertNotIn(unsupported, sections["results"])
        check = abstract_consistency_check(sections, {}, {"claims": []})
        self.assertTrue(check["passed"], check)


class OfficialFigureTests(unittest.TestCase):
    def test_official_pipeline_writes_svg_pdf_png_and_specs(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-fig-"))
        rows = render_official_figures(
            root,
            _numbers(),
            robustness={"rows": [{"a_m": 1000.0, "worst_nearest_m": 1100.0}, {"a_m": 1123.0, "worst_nearest_m": 999.9}]},
        )
        ids = {item["id"] for item in rows}
        self.assertIn("fig_skeleton", ids)
        self.assertIn("fig_q3_times", ids)
        self.assertIn("fig_sensitivity", ids)
        self.assertTrue((root / "figures" / "svg" / "fig_skeleton.svg").is_file())
        self.assertTrue((root / "figures" / "pdf" / "fig_skeleton.pdf").is_file())
        self.assertTrue((root / "figures" / "png" / "fig_skeleton.png").is_file())
        self.assertTrue((root / "figures" / "figure-specs" / "fig_skeleton.json").is_file())
        spec = json.loads((root / "figures" / "figure-specs" / "fig_skeleton.json").read_text(encoding="utf-8"))
        self.assertTrue(spec["purpose"])
        self.assertEqual(spec["pipeline"], "official_figure_spec")
        cons = json.loads((root / "FIGURE_CONSISTENCY.json").read_text(encoding="utf-8"))
        self.assertEqual(cons["pipeline"], "official")

    def test_conflict_blocks(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-conf-"))
        with self.assertRaises(FigureConsistencyError):
            render_official_figures(root, _numbers(conflict_claim_q3=251.239))

    def test_not_run_skips_figures(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="qimen-nr-"))
        rows = render_figures(root, {"status": "DESIGNED_NOT_RUN", "q1_cases": 207})
        self.assertEqual(rows, [])
        payload = json.loads((root / "figures" / "figure-index.json").read_text(encoding="utf-8"))
        self.assertEqual(payload.get("status"), "NOT_RUN_BLOCKED")

class IncrementalProductionTests(unittest.TestCase):
    """Real generic geometry paper stages with independently checked test material."""

    @staticmethod
    def _sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    @staticmethod
    def _load(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def _events(self, root: Path) -> list[dict]:
        path = root / "efficiency/events.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    def _assert_cache_events(self, events: list[dict], expected: dict[str, str]) -> None:
        self.assertEqual([item["node"] for item in events], list(expected))
        for item in events:
            self.assertEqual(item["cache"], expected[item["node"]], item["node"])
            self.assertEqual(item["provider_calls"], 0 if item["cache"] == "HIT" else 1, item["node"])

    def _fixture(self, *, independent: bool = False) -> tuple[Path, Path]:
        from unittest.mock import patch
        bundle = patch.dict(os.environ, {"QIMEN_BUNDLE_ROOT": str(Path(__file__).resolve().parents[1])})
        bundle.start()
        self.addCleanup(bundle.stop)
        evidence_root = os.environ.get("QIMEN_T1_ARTIFACT_ROOT")
        if evidence_root:
            Path(evidence_root).mkdir(parents=True, exist_ok=True)
        base = Path(tempfile.mkdtemp(prefix="qimen-t1-synthetic-test-", dir=evidence_root))
        if not evidence_root:
            self.addCleanup(shutil.rmtree, base)
        root = base / "mutable-candidate"
        root.mkdir()
        original = "比较合成平面点到原点的距离，并报告登记耗时样本的均值。"
        freeze_raw_user_insight(root, insight_id="SYNTHETIC-TEST-IDEA", original_text=original)
        pack = {
            "problem_family": "geometry", "problem_type": "synthetic-geometry",
            "title": "合成几何与耗时核验", "fixture_kind": "synthetic/test",
            "user_insight": original,
            "problem_facts": {"objects": ["合成平面点", "登记耗时样本"],
                              "objectives": ["核对欧氏距离", "计算样本均值"]},
            "symbols": [{"symbol": "x", "meaning": "合成点横坐标"},
                        {"symbol": "y", "meaning": "合成点纵坐标"}],
            "equations": [{"id": "eq-distance", "symbols": ["x", "y"],
                "expression": "x**2+y**2", "derivation": {
                    "premises": ["x、y为实数；这里只核对欧氏距离平方表达式的代数变形"],
                    "domain": {"x": ["real"], "y": ["real"]},
                    "input": "x*x+y*y", "rule": "algebraic_equivalence",
                    "depends_on": [], "checks": [{"x": 3, "y": 4}, {"x": -3, "y": 4}]}}],
            "formalization": {
                "mathematical_translation": "按欧氏距离核对合成点，再计算登记样本耗时均值。",
                # This fixture checks fixed definitions; it makes no strategy choice.
                "strategy_boundary": {"free_decisions": []},
            },
        }
        write_json(root / "inputs/project-pack.json", pack)
        write_json(root / "insight/formalization.json", pack["formalization"])
        cases = [{"point": [3*i, 4*i], "radius": 5*i} for i in range(207)]
        write_json(root / "inputs/certified/geometry.json", {"cases": cases, "result": 207})
        source = root / "inputs/certified/times.json"
        self._write_result(root, 292.4177929767803, independent=independent)
        return root, source

    def _write_result(self, root: Path, value: float, *, independent: bool = True) -> None:
        """Explicit new synthetic evidence and fixture author adoption, never a stale re-sign."""
        from cumcm_lab.paper_agent.evidence_freshness import claim_context, fingerprint
        from cumcm_lab.paper_agent.fidelity import run_independent_check, digest
        cases = self._load(root / "inputs/certified/geometry.json")["cases"]
        times = [value - 1, value + 1] * 9
        write_json(root / "inputs/certified/times.json", {"times": times, "result": value})
        write_json(root / "inputs/certified/numbers.json", {"geometry_count": 207, "sample_mean": value})
        pack = self._load(root / "inputs/project-pack.json")
        common = dict(source="AI_SUPPLEMENT", adoption_status="ADOPTED_CORE",
            reason="TEST FIXTURE: adopt bounded independently calculated examples",
            paper_usage="results", evidence_status="FINITE_CHECK", paper_section="results",
            failure_or_limit="仅限登记的合成样本，不外推总体或最优性。")
        pack["idea_argument_trace"] = [
            {**common, "idea_id": "GEOMETRY", "claim_id": "G1", "question_id": "Q1",
             "paper_sentence_or_claim_id": "G1", "formalization": "由坐标计算欧氏距离",
             "model_component_changed": "距离计算", "mechanism": "坐标平方和开方",
             "claim": "登记的合成几何算例207组通过", "required_evidence": ["GEOMETRY-EXP"],
             "experiment_id": "GEOMETRY-EXP", "result": 207},
            {**common, "idea_id": "MEAN", "claim_id": "M1", "question_id": "Q2",
             "paper_sentence_or_claim_id": "M1", "formalization": "对登记耗时求算术均值",
             "model_component_changed": "耗时汇总", "mechanism": "样本和除以样本数",
             "claim": f"登记的合成样本平均耗时为{value:.3f}秒", "required_evidence": ["TIME-EXP"],
             "experiment_id": "TIME-EXP", "result": value}]
        pack["experiment_records"] = [
            {"experiment_id": "GEOMETRY-EXP", "cases": cases, "result": 207},
            {"experiment_id": "TIME-EXP", "times": times, "result": value}]
        pack["formula_implementation_trace"] = [{"equation_id": "eq-distance", "claim_id": "G1",
            "paper_section": "model", "data_fields": ["point", "radius"],
            "implementation_function": __name__ + ":_geometry_cases",
            "test": __name__ + ":_geometry_independent", "experiment_id": "GEOMETRY-EXP"}]
        pack["data_files"] = [str(root / "inputs/certified/geometry.json"),
                              str(root / "inputs/certified/times.json")]
        pack["numbers"] = {"geometry_count": 207, "sample_mean": value}
        for trace in pack["idea_argument_trace"]:
            subject = {k: trace.get(k) for k in ("claim_id", "claim", "formalization", "failure_or_limit", "adoption_status")}
            trace["author_confirmation"] = {"source": "USER_ORIGINAL",
                "response": "TEST FIXTURE: adopt only this bounded supplied claim", "confirmed": True,
                "subject_sha256": digest(subject), "context_sha256": fingerprint(claim_context(pack, trace["claim_id"]))}
        pack["scientific_checks"] = [run_independent_check(claim_id=cid, kind="INDEPENDENT_IMPLEMENTATION",
            production=production, verifier=verifier, inputs=inputs, scientific_context=claim_context(pack, cid))
            for cid, production, verifier, inputs in (
                ("G1", _geometry_cases, _geometry_independent, {"cases": cases}),
                ("M1", _pooled_time, _pooled_independent, {"times": times}))
            if independent or cid != "G1"]
        write_json(root / "inputs/project-pack.json", pack)

    @staticmethod
    def _render_fixture_figure(request) -> dict:
        """A registered synthetic figure producer using the existing checked renderer."""
        from cumcm_lab.figures.runner import render_from_spec
        from cumcm_lab.paper_agent.io import evidence_ref
        from tests.test_claim_semantics_failure_driven import _claim, _contract, _ledger
        root = Path(request.inputs["run_dir"])
        pack = json.loads((root / "inputs/project-pack.json").read_text(encoding="utf-8"))
        trace = next(t for t in pack["idea_argument_trace"] if t["claim_id"] == "M1")
        source = json.loads((root / "inputs/certified/times.json").read_text(encoding="utf-8"))
        panel = {"labels": ["Registered mean"], "values": [_pooled_time(source["times"])], "ylabel": "Time / s"}
        panel_path = root / "figures/panel.json"
        write_json(panel_path, panel)
        contract = _contract(evidence_mode="EMPIRICAL", claim_kind="OBSERVATION", causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["登记的合成样本"]}, required_qualifiers=["登记的合成样本"])
        claim = _claim(trace["claim"], contract)
        claim.update(claim_id="M1", question_id="Q2", claim_type="numerical_result",
                     source_experiment="TIME-EXP", source_data="inputs/certified/times.json",
                     source_artifact="inputs/certified/times.json", source_table="figures/panel.json")
        ledger = _ledger(claim)
        ledger["question_id"] = "Q2"
        write_json(root / "paper/strategy/Q2-claim-ledger.json", ledger)
        spec = {"schema_version": 1, "figure_id": "fig_sample_mean", "question_id": "Q2",
            "core_conclusion": trace["claim"], "reviewer_question": "What is the registered sample mean?",
            "why_figure": "Show the actual registered mean and its unit.", "evidence_role": "conclusion",
            "modality": "bar_chart", "backend": "matplotlib", "claim_ids": ["M1"],
            "source_evidence": [{"source_id": "panel", "path": "figures/panel.json",
                "sha256": hashlib.sha256(panel_path.read_bytes()).hexdigest(), "evidence_type": "frozen_panel_snapshot"}],
            "epistemic_boundary": {"allowed_claims": [trace["claim"]],
                "required_qualifiers": ["登记的合成样本"], "forbidden_claims": ["总体均值或全局最优"]},
            "panels": [{"panel_id": "a", "question": "What is the sample mean?",
                "visual": "One registered mean in seconds.", "source_ids": ["panel"]}],
            "layout": {"profile": "single_column", "width_mm": 89, "height_mm": 62, "minimum_text_pt": 5.5},
            "caption": {"lead": trace["claim"], "methods": "由登记耗时样本计算，单位为秒。",
                        "limitations": trace["failure_or_limit"]},
            "qa": {"required_checks": ["source_hash", "paper_scale"]}, "status": "planned"}
        spec_path = root / "figures/sample-mean-spec.json"
        write_json(spec_path, spec)
        revision = hashlib.sha256(panel_path.read_bytes()).hexdigest()[:12]
        result = render_from_spec(project=root, spec_path=spec_path, panel_data_path=panel_path,
                                  output_directory=root / "figures" / revision)
        if not result["automated_qa_passed"]:
            raise AssertionError("Synthetic source-backed FigureSpec failed QA")
        image = next(p for p in result["outputs"] if p.suffix == ".png")
        row = {"id": "fig_sample_mean", "path": image.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(image.read_bytes()).hexdigest(), "caption": trace["claim"] + "，单位为秒。",
            "supports_claim": "M1", "supports_idea": "MEAN", "why_needed": spec["why_figure"],
            "data_source": "inputs/certified/times.json", "paper_section": "results",
            "output_hashes": {p.suffix[1:]: hashlib.sha256(p.read_bytes()).hexdigest() for p in result["outputs"]}}
        index_path = root / "figures/figure-index.json"
        write_json(index_path, {"figures": [row], "status": "EXECUTED", "figure_spec": str(result["rendered_spec"])})
        ref = evidence_ref(index_path, root, "figure-index")
        return {"status": "SUCCESS", "evidence": [ref], "artifacts": [ref["path"]], "outputs": [ref["path"]], "tool_calls": 1}

    def _refresh(self, root: Path, **kwargs) -> dict:
        from unittest.mock import patch
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        with patch.dict(HANDLERS, {"figure.artifact": self._render_fixture_figure}):
            return refresh_candidate(root, mode="FAST_MODE", **kwargs)

    def _figure(self, root: Path) -> tuple[dict, Path]:
        row = self._load(root / "figures/figure-index.json")["figures"][0]
        image = root / row["path"]
        self.assertEqual(row["sha256"], self._sha(image))
        for kind, expected in row["output_hashes"].items():
            self.assertEqual(self._sha(image.with_suffix("." + kind)), expected)
        return row, image

    def test_real_refresh_replaces_old_result_figure_binding_and_review(self) -> None:
        root, source = self._fixture(independent=True)
        first = self._refresh(root)
        self.assertEqual(list(first.values()), ["SUCCESS"] * 5, first)
        old_sections = self._load(root / "paper/sections.json")
        old_review = self._load(root / "reviews/review.json")
        old_claims = self._load(root / "claims/claim-ledger.json")
        old_row, old_image = self._figure(root)
        old_hash = self._sha(old_image)
        kept = {p: p.read_bytes() for p in (root / "insight/original.txt", root / "insight/formalization.json",
                                         root / "inputs/certified/geometry.json")}
        baseline = root.parent / "old-times-snapshot.json"
        baseline.write_bytes(source.read_bytes())
        self.assertTrue(review_is_current(root, old_review))
        self._write_result(root, 251.239)
        self.assertFalse(review_is_current(root, old_review))
        before = len(self._events(root))
        second = self._refresh(root)
        self.assertEqual(list(second.values()), ["SUCCESS"] * 5, second)
        self._assert_cache_events(self._events(root)[before:], {node: "MISS" for node in second})
        sections = self._load(root / "paper/sections.json")
        row, image = self._figure(root)
        for text in (sections["abstract"], sections["results"], sections["conclusion"],
                     (root / "paper/candidate.md").read_text(encoding="utf-8"), row["caption"]):
            self.assertIn("251.239", text)
            self.assertNotIn("292.418", text)
        self.assertNotEqual(old_hash, self._sha(image))
        self.assertEqual(kept, {p: p.read_bytes() for p in kept})
        self.assertEqual(old_sections["model"], sections["model"])
        self.assertEqual(old_sections["original_insight"], sections["original_insight"])
        self.assertEqual(old_claims["claims"][0], self._load(root / "claims/claim-ledger.json")["claims"][0])
        self.assertIn("292.4177929767803", baseline.read_text(encoding="utf-8"))
        review = self._load(root / "reviews/review.json")
        self.assertTrue(review["passed"], review["findings"])
        self.assertTrue(review_is_current(root, review))
        self.assertNotEqual(old_review["subject_snapshot"], review["subject_snapshot"])
        science = [root / "paper/sections.json", root / "paper/candidate.md", root / "figures/figure-index.json", image]
        hashes = {p: self._sha(p) for p in science}
        before = len(self._events(root))
        third = self._refresh(root)
        self._assert_cache_events(self._events(root)[before:], {node: "HIT" for node in third})
        self.assertEqual(hashes, {p: self._sha(p) for p in science})
        self.assertFalse((root / "final/MANIFEST.json").exists())

    def test_abstract_wording_refresh_does_not_run_experiments(self) -> None:
        from unittest.mock import patch
        from cumcm_lab.paper_agent.capabilities import HANDLERS
        root, _ = self._fixture(independent=True)
        self._refresh(root)
        sections = self._load(root / "paper/sections.json")
        kept = {p: p.read_bytes() for folder in ("inputs", "experiments", "figures")
                for p in (root / folder).rglob("*") if p.is_file()}
        def forbidden(request):
            raise AssertionError("Wording edits must not rerun science or figures")
        with patch.dict(HANDLERS, {key: forbidden for key in ("experiment.evidence", "analysis.robustness",
                                                               "figure.artifact", "paper.claims", "paper.content")}):
            from cumcm_lab.paper_strategy.abstract_factsheet import (
                check_abstract_against_fact_sheet, trace_abstract_fact_sheet)
            prior_review = json.loads(sections["_abstract_review"])
            rows = [row for row in json.loads(sections["_content_provenance"]) if row["section"] == "abstract"]
            sheet = trace_abstract_fact_sheet(rows, json.loads(sections["_abstract_selection"]),
                                             prior_review["diagnostic_messages"])
            # Preserve each sourced sentence; the actual checker authorizes the
            # new formatting before the real review/render stages consume it.
            abstract = sections["abstract"].replace("。", "。\n")
            checked = check_abstract_against_fact_sheet(abstract, sheet)
            self.assertTrue(checked["passed"], checked)
            checked.update(coverage_status=prior_review["coverage_status"],
                           diagnostic_messages=prior_review["diagnostic_messages"])
            result = refresh_candidate(root, mode="FAST_MODE", section_updates={
                "abstract": abstract, "_abstract_review": json.dumps(checked, ensure_ascii=False)})
            self.assertEqual(result, {"review.findings": "SUCCESS", "typesetter.render": "SUCCESS"})
            review = self._load(root / "reviews/review.json")
            self.assertTrue(review["passed"], review["findings"])
            self.assertTrue(review_is_current(root, review))
            # A scientific change without a newly checked receipt still fails.
            with self.assertRaisesRegex(ValueError, "ABSTRACT_REVIEW_STALE_TEXT"):
                refresh_candidate(root, mode="FAST_MODE",
                    section_updates={"abstract": "在所述实验范围内，" + abstract})
        self.assertEqual(kept, {p: p.read_bytes() for p in kept})

    def test_real_review_rejection_stops_typesetting_and_delivery(self) -> None:
        root, _ = self._fixture(independent=True)
        first = self._refresh(root)
        self.assertEqual(first["review.findings"], "SUCCESS")
        self.assertEqual(first["typesetter.render"], "SUCCESS")
        original_review = self._load(root / "reviews/review.json")
        report = root / "paper/render-report.json"
        original_report = report.read_bytes()
        rendered = {Path(row["path"]): self._sha(Path(row["path"]))
                    for row in (self._load(report)["docx"], self._load(report)["pdf"])}
        sections = self._load(root / "paper/sections.json")
        before = len(self._events(root))
        result = self._refresh(root, section_updates={"conclusion": sections["conclusion"] + "本方案保证全局最优。"})
        review = self._load(root / "reviews/review.json")
        self.assertFalse(review["passed"])
        self.assertTrue(review_is_current(root, review))
        self.assertFalse(review_is_current(root, original_review))
        self.assertEqual(result, {"review.findings": "PARTIAL"})
        self._assert_cache_events(self._events(root)[before:], {"review.findings": "MISS"})
        self.assertTrue(any(f["code"] in {"SOURCE_REALIZATION_REVIEW_REQUIRED", "SECTION_UNBOUND_ASSERTION_REVIEW_REQUIRED"}
                            for f in review["findings"]), review["findings"])
        self.assertEqual(report.read_bytes(), original_report)
        self.assertEqual(rendered, {p: self._sha(p) for p in rendered})
        self.assertFalse((root / "final/MANIFEST.json").exists())

    def test_legacy_fixture_without_independent_q1_validation_is_rejected(self) -> None:
        root, _ = self._fixture()
        result = self._refresh(root)
        self.assertEqual(result, {"paper.claims": "SUCCESS", "figure.artifact": "SUCCESS",
                                  "paper.content": "SUCCESS", "review.findings": "PARTIAL"})
        review = self._load(root / "reviews/review.json")
        self.assertFalse(review["passed"])
        self.assertTrue(review_is_current(root, review))
        self.assertIn("INDEPENDENT_CHECK_REQUIRED", [f["code"] for f in review["findings"]])
        self.assertEqual(self._load(root / "claims/claim-ledger.json")["claims"][0]["status"], "NOT_EVALUATED")
        self.assertFalse((root / "paper/render-report.json").exists())
        self.assertFalse((root / "final/MANIFEST.json").exists())

    def test_registered_output_corruption_is_rejected_before_reuse(self) -> None:
        root, _ = self._fixture()
        self.assertEqual(self._refresh(root)["paper.content"], "SUCCESS")
        candidate = root / "paper/candidate.md"
        original = candidate.read_bytes()
        candidate.write_bytes(original + b"\nsynthetic/test corruption")
        with self.assertRaisesRegex(CacheBlocked, "STALE_CACHE_OUTPUT:paper/candidate.md"):
            self._refresh(root)
        candidate.write_bytes(original)
        _, image = self._figure(root)
        image.write_bytes(image.read_bytes() + b"synthetic/test corruption")
        with self.assertRaisesRegex(CacheBlocked, "STALE_CACHE_OUTPUT:"):
            self._refresh(root)


if __name__ == "__main__":
    unittest.main()
