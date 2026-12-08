"""Negative gates on synthetic geometry; no contest strategy is supplied by tests."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cumcm_lab.innovation_structure.derivation import check_derivation_steps, strategy_boundary
from cumcm_lab.innovation_structure.sequential_handoff import canonical_json, compare_strategies, execute_sequential
from cumcm_lab.paper_agent.equations import registry_from_pack
from cumcm_lab.paper_agent.longform_generic import build_generic_longform
from cumcm_lab.paper_agent.pipeline import build_paper


def equation(eid="eq-double"):
    return {"id": eid, "symbols": ["x"], "expression": "2*x", "derivation": {
        "premises": ["x 是实数坐标；这里只检验代数变形"], "domain": {"x": ["real"]},
        "input": "x+x", "rule": "algebraic_equivalence", "depends_on": [],
        "checks": [{"x": 1}, {"x": 2}]}}


def document(expression="2"):
    text = "作者指定：将 step 改为 " + expression + "，其余保持不变。"
    return {"problem_family": "geometry", "problem_statement": "直接做法：step=1，probe=1。",
        "user_insight": text, "symbols": [{"symbol": "x", "meaning": "已观测位置"}],
        "observed": ["x"], "hidden": ["source_x"], "equations": [equation()],
        "comparison_context": {"rules": "synthetic line motion and measurement", "model_version": "v1",
            "scenario": {"id": "synthetic-fixed-source"}, "information": {"visible": ["x"], "hidden": ["source_x"]},
            "metric": {"name": "total_cost", "direction": "min"}, "billing": "one unit per measurement"},
        "formalization": {"strategy_boundary": {"free_decisions": ["step"],
            "baseline": {"source_quote": "直接做法：step=1，probe=1。", "action": {"step": "1", "probe": "1"}},
            "discriminating_experiment": "固定同一源位置和信息条件，比较到达所需测量次数。",
            "author_decision": {"origin": "USER_ORIGINAL", "quote": text, "decision": "step", "expression": expression}}}}


class LineRuntime:
    """Trusted test-only physical rules, with no policy implementation."""
    def initialize(self, data):
        self.source = json.loads(data["scene"])["source_x"]
        return {"x": 0, "source_x": self.source}
    def next_action(self, state):
        raise AssertionError("The scoped runner must not use a runtime's own strategy")
    def observe(self, action):
        return {"consumed_binding_ids": ["scene"]}
    def update(self, state, action, observation):
        return {"x": state["x"] + action["step"], "source_x": state["source_x"]}
    def cost(self, state, action, observation, next_state):
        return 1
    def certificate(self, state, action, observation, next_state):
        return 1 <= action["step"] <= 2 and next_state["x"] <= self.source
    def terminated(self, state):
        return state["x"] == self.source
    def close(self):
        pass


def payload(root, doc):
    scene = root / "scene.json"
    scene.write_text('{"source_x": 4}', encoding="utf-8")
    # Bind the actual fixture implementation, copied into the isolated project.
    code = root / "physical_fixture.py"
    code.write_bytes(Path(__file__).read_bytes())
    bindings = [{"id": key, "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                 "role": role, "provenance": "TEST_FIXTURE"}
                for key, path, role in (("scene", scene, "data"), ("code", code, "implementation"))]
    process = {key: {"description": "supplied geometric " + key, "binding_ids": ["code"]}
               for key in ("state", "observation", "action", "exogenous_input", "update", "constraints", "objective", "termination", "certificate", "data_binding")}
    process.update(max_steps=6, measurement_adapters=[], action_constraints=[
        {"kind": "interval", "field": "step", "lower": 1, "upper": 2},
        {"kind": "interval", "field": "probe", "lower": 1, "upper": 1}])
    return {"schema_version": "2.0", "kind": "SEQUENTIAL_DECISION_PROCESS", "purpose": "TEST_FIXTURE",
            "source_document": doc, "source_document_sha256": hashlib.sha256(canonical_json(doc).encode()).hexdigest(),
            "provenance": {"origin": "TEST_FIXTURE", "source": "synthetic geometry", "original_sha256": "0"*64, "normalization_diff": "none"},
            "bindings": bindings, "process": process}


class FairComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="qimen-three-gates-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.p = payload(self.root, document())

    def test_every_context_mismatch_rejects_before_execution(self):
        for field in ("rules", "model_version", "scenario", "information", "metric", "billing"):
            with self.subTest(field=field):
                other = copy.deepcopy(self.p)
                other["source_document"]["comparison_context"][field] = "changed"
                factory = Mock(side_effect=AssertionError("must not execute"))
                with self.assertRaisesRegex(ValueError, "UNFAIR_COMPARISON:" + field):
                    compare_strategies(self.p, other, project=self.root, run_id="bad", runtime_factory=factory)
                factory.assert_not_called()
        self.assertFalse((self.root / "modeling-handoff").exists())

    def test_same_labels_cannot_hide_changed_physical_process(self):
        other = copy.deepcopy(self.p)
        other["process"]["objective"]["description"] = "free measurements"
        with self.assertRaisesRegex(ValueError, "bound_model_or_inputs"):
            compare_strategies(self.p, other, project=self.root, run_id="bad", runtime_factory=LineRuntime)

    def test_hidden_true_position_is_not_a_policy_input(self):
        p = payload(self.root, document("source_x"))
        factory = Mock()
        with self.assertRaisesRegex(ValueError, "POLICY_INFORMATION_VIOLATION"):
            compare_strategies(p, p, project=self.root, run_id="leak", runtime_factory=factory)
        factory.assert_not_called()

    def test_information_declaration_cannot_expose_model_hidden_state(self):
        doc = document("source_x")
        doc["comparison_context"]["information"] = {"visible": ["x", "source_x"], "hidden": []}
        p = payload(self.root, doc)
        with self.assertRaisesRegex(ValueError, "HIDDEN_INFORMATION_EXPOSED"):
            compare_strategies(p, p, project=self.root, run_id="leak", runtime_factory=LineRuntime)

    def test_actual_shared_runtime_keeps_baseline_and_single_authored_change(self):
        verdict = compare_strategies(self.p, self.p, project=self.root, run_id="fair", runtime_factory=LineRuntime)
        self.assertTrue(verdict["comparable"])
        self.assertEqual(verdict["selected"], "candidate")
        for role, step, count in (("baseline", 1, 4), ("candidate", 2, 2)):
            path = Path(verdict["runs"][role])
            result = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result["total_cost"], count)
            trace = [json.loads(line) for line in (path.parent / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(all(row["action"] == {"step": step, "probe": 1} for row in trace))
        self.assertNotIn("p_value", verdict)

    def test_tie_keeps_baseline_and_failure_reason(self):
        p = payload(self.root, document("1"))
        verdict = compare_strategies(p, p, project=self.root, run_id="tie", runtime_factory=LineRuntime)
        self.assertEqual(verdict["selected"], "baseline")
        self.assertEqual(verdict["failure_reason"], "CANDIDATE_NOT_BETTER")
        self.assertTrue(all(Path(path).is_file() for path in verdict["runs"].values()))

    def test_failed_candidate_preserves_baseline_and_both_run_records(self):
        p = payload(self.root, document("3"))
        verdict = compare_strategies(p, p, project=self.root, run_id="failed", runtime_factory=LineRuntime)
        self.assertFalse(verdict["comparable"])
        self.assertEqual(verdict["selected"], "baseline")
        self.assertEqual(verdict["failure_reason"], "CANDIDATE_EXECUTION_FAILED")
        self.assertTrue(all(Path(path).is_file() for path in verdict["runs"].values()))

    def test_actual_initial_scene_change_cannot_win(self):
        class ChangedScene(LineRuntime):
            def initialize(self, data):
                super().initialize(data)
                self.source += 2
                return {"x": 0, "source_x": self.source}
        verdict = compare_strategies(self.p, self.p, project=self.root, run_id="scene",
                                     runtime_factory=Mock(side_effect=[LineRuntime(), ChangedScene()]))
        self.assertFalse(verdict["comparable"])
        self.assertEqual(verdict["failure_reason"], "SCENARIO_INITIAL_STATE_MISMATCH")
        self.assertEqual(verdict["selected"], "baseline")

    def test_deterministic_geometry_rejects_significance_test(self):
        p = copy.deepcopy(self.p)
        p["source_document"]["comparison_context"]["significance_test"] = "t-test"
        with self.assertRaisesRegex(ValueError, "DETERMINISTIC_RULE_NOT_SIGNIFICANCE_TEST"):
            compare_strategies(p, p, project=self.root, run_id="sig", runtime_factory=LineRuntime)


class DerivationGateTests(unittest.TestCase):
    def test_checked_expression_is_the_competition_paper_source(self):
        doc = document()
        registry = registry_from_pack(doc)
        self.assertTrue(registry.to_dict()["complete"])
        formula = registry.to_dict()["equations"][0]["latex"]
        self.assertEqual(formula, "2 x")
        sections = build_generic_longform(insight={"raw_user_insight": doc["user_insight"]}, formal={}, numbers={}, equations=registry, pack=doc)
        self.assertIn(formula, sections["model"])
        self.assertEqual(doc["equations"][0]["expression"], "2*x")
        self.assertNotIn("latex", doc["equations"][0])

    def test_failed_step_stops_dependent_check_and_paper_citation(self):
        from cumcm_lab.reasoning.symbolic_verifier import verify_equivalence
        doc = document()
        doc["equations"][0]["expression"] = "3*x"
        later = equation("eq-later")
        later["derivation"]["depends_on"] = ["eq-double"]
        doc["equations"].append(later)
        with patch("cumcm_lab.reasoning.symbolic_verifier.verify_equivalence", wraps=verify_equivalence) as check:
            report = check_derivation_steps(doc["equations"])
        self.assertEqual(check.call_count, 1)
        self.assertEqual(report["eq-later"]["reason"], "DERIVATION_DEPENDENCY_BLOCKED")
        registry = registry_from_pack(doc)
        self.assertEqual(registry.to_dict()["equations"], [])
        with self.assertRaisesRegex(ValueError, "UNKNOWN_EQUATION"):
            registry.cite("eq-double", "model")
        with self.assertRaisesRegex(ValueError, "DERIVATION_BLOCKED_FROM_PAPER"):
            build_generic_longform(insight={}, formal={}, numbers={}, equations=registry, pack=doc)

    def test_writer_and_reviewer_use_the_same_missing_derivation_rule(self):
        from cumcm_lab.paper_agent.fidelity import argument_report
        from cumcm_lab.paper_agent.longform import build_longform
        from cumcm_lab.paper_agent.equations import default_b_task_registry
        empty = {"problem_family": "geometry", "equations": []}
        legacy_identity = {"problem_type": "cumcm-2026-b"}
        incomplete = document()
        incomplete["equations"][0]["derivation"].pop("checks")
        for doc in (empty, legacy_identity, incomplete):
            with self.subTest(document=doc):
                registry = registry_from_pack(doc)
                self.assertFalse(registry.to_dict()["complete"])
                with self.assertRaisesRegex(ValueError, "DERIVATION_BLOCKED_FROM_PAPER"):
                    build_generic_longform(insight={}, formal={}, numbers={}, equations=registry, pack=doc)
                with self.assertRaisesRegex(ValueError, "DERIVATION_BLOCKED_FROM_PAPER"):
                    supplied = default_b_task_registry() if doc is legacy_identity else registry
                    build_longform(insight={}, formal={}, numbers={}, equations=supplied, pack=doc)
                review = argument_report(doc, original="", sections={})
                self.assertTrue(any(row["code"] == "MATHEMATICAL_INFORMATION_MISSING"
                                    for row in review["findings"]), review)

    def test_fraction_and_power_render_from_checked_expression(self):
        doc = document()
        row = doc["equations"][0]
        row["derivation"]["input"] = "x*x/2"
        row["expression"] = "x**2/2"
        registry = registry_from_pack(doc)
        self.assertTrue(registry.to_dict()["complete"])
        self.assertEqual(registry.to_dict()["equations"][0]["latex"], r"\frac{x^{2}}{2}")

    def test_existing_formalization_entry_uses_the_same_checked_registry(self):
        from types import SimpleNamespace
        from cumcm_lab.paper_agent.capabilities import handle_formalize
        from cumcm_lab.paper_agent.insight import freeze_raw_user_insight
        doc = document()
        doc["problem_type"] = "cumcm-2026-b"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs").mkdir()
            (root / "inputs/project-pack.json").write_text(json.dumps(doc), encoding="utf-8")
            freeze_raw_user_insight(root, insight_id="authored", original_text=doc["user_insight"])
            request = SimpleNamespace(inputs={"run_dir": str(root)}, capability="model.formalize")
            self.assertEqual(handle_formalize(request)["status"], "SUCCESS")
            formal = json.loads((root / "insight/formalization.json").read_text(encoding="utf-8"))
            registry = json.loads((root / "paper/equation-registry.json").read_text(encoding="utf-8"))
            self.assertEqual(formal["equations"], [row["latex"] for row in registry["equations"]])
            self.assertEqual(formal["algorithm_steps"], [])
            doc["equations"][0]["expression"] = "3*x"
            (root / "inputs/project-pack.json").write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "DERIVATION_BLOCKED_FROM_PAPER"):
                handle_formalize(request)

    def test_matching_three_points_is_not_a_proof(self):
        row = equation()
        row["derivation"].update(input="x*(x-1)*(x-2)", checks=[{"x": 0}, {"x": 1}, {"x": 2}])
        row["expression"] = "0"
        self.assertEqual(check_derivation_steps([row])[row["id"]]["status"], "BLOCKED")

    def test_domain_restriction_and_back_substitution_cannot_be_skipped(self):
        for change in ("domain", "checks", "sample"):
            row = equation()
            if change == "domain":
                row["derivation"]["input"] = "x/x"
                row["expression"] = "1"
            elif change == "checks":
                row["derivation"]["checks"] = []
            else:
                row["derivation"]["domain"] = {"x": ["positive"]}
                row["derivation"]["checks"] = [{"x": -1}]
            with self.subTest(change=change):
                self.assertEqual(check_derivation_steps([row])[row["id"]]["status"], "BLOCKED")

    def test_separate_typesetting_formula_is_rejected(self):
        doc = document()
        doc["equations"][0]["latex"] = "3x"
        self.assertFalse(registry_from_pack(doc).to_dict()["complete"])


class StrategyBoundaryTests(unittest.TestCase):
    def test_no_author_strategy_stops_before_runtime_or_paper(self):
        doc = document()
        del doc["formalization"]["strategy_boundary"]["author_decision"]
        gate = strategy_boundary(doc)
        self.assertEqual(gate["status"], "NEEDS_HUMAN")
        self.assertEqual(set(gate["pause"]), {"已经推出的后果", "仍然自由的决策", "现有基线", "区分高低的实验"})
        self.assertNotIn("policy", gate)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = payload(root, doc)
            factory = Mock()
            self.assertEqual(compare_strategies(p, p, project=root, run_id="pause", runtime_factory=factory)["status"], "NEEDS_HUMAN")
            factory.assert_not_called()
            with patch("cumcm_lab.paper_agent.pipeline.paper_invocation_layer") as invoke:
                result = build_paper(project=root, pack=doc, run_id="paper-pause")
            self.assertEqual(result["state"], "NEEDS_HUMAN")
            invoke.assert_not_called()
            self.assertFalse((Path(result["run_dir"]) / "paper/candidate.md").exists())

    def test_confirmation_of_machine_plan_is_not_an_author_idea(self):
        doc = document()
        doc["user_insight"] = "确认"
        doc["formalization"]["strategy_boundary"]["author_decision"]["quote"] = "确认"
        self.assertEqual(strategy_boundary(doc)["status"], "NEEDS_HUMAN")
        doc = document()
        doc["formalization"]["strategy_boundary"]["author_decision"]["origin"] = "AI_FORMALIZATION"
        self.assertEqual(strategy_boundary(doc)["status"], "NEEDS_HUMAN")

    def test_unquoted_baseline_and_substring_author_rules_are_rejected(self):
        doc = document()
        doc["formalization"]["strategy_boundary"]["baseline"]["action"]["probe"] = "0"
        self.assertEqual(strategy_boundary(doc)["reason"], "PROBLEM_BOUND_BASELINE_REQUIRED")
        doc = document("12")
        doc["formalization"]["strategy_boundary"]["author_decision"]["expression"] = "2"
        self.assertEqual(strategy_boundary(doc)["reason"], "EXPLICIT_AUTHOR_STRATEGY_REQUIRED")

    def test_explicit_author_choice_changes_only_that_decision(self):
        gate = strategy_boundary(document())
        self.assertEqual(gate["status"], "READY")
        self.assertEqual(gate["policy"], {"step": "2", "probe": "1"})
        self.assertEqual(gate["baseline_policy"], {"step": "1", "probe": "1"})

    def test_routine_derivation_is_not_a_human_question(self):
        doc = document()
        doc["formalization"]["strategy_boundary"] = {"free_decisions": []}
        self.assertEqual(strategy_boundary(doc)["status"], "READY")
        doc["equations"][0]["expression"] = "3*x"
        self.assertEqual(strategy_boundary(doc)["status"], "BLOCKED")

    def test_other_task_families_are_untouched(self):
        for family in ("ahp", "evaluation", "time_series", "curve_fitting"):
            self.assertEqual(strategy_boundary({"problem_family": family}), {"status": "NOT_APPLICABLE"})

    def test_sample_task_identities_do_not_activate_legacy_strategies(self):
        from cumcm_lab.paper_agent.project_pack import is_b_task_pack
        for kind in ("huashucup-2026-a", "cumcm-2026-b"):
            doc = document()
            doc.pop("problem_family")
            doc["problem_type"] = kind
            self.assertEqual(strategy_boundary(doc)["status"], "READY")
            self.assertFalse(is_b_task_pack(doc))
            doc["equations"] = []
            self.assertEqual(strategy_boundary(doc)["status"], "BLOCKED")


class PaperEntryGateTests(unittest.TestCase):
    """Entry diagnostics preserve the existing scientific and author gates."""

    def _root(self, doc):
        from cumcm_lab.paper_agent.insight import freeze_raw_user_insight
        from cumcm_lab.paper_agent.io import write_json, write_text
        temporary = tempfile.TemporaryDirectory(prefix="qimen-entry-gate-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        freeze_raw_user_insight(root, insight_id="ENTRY-GATE-TEST",
                               original_text=str(doc.get("user_insight") or "synthetic fixture"))
        write_json(root / "inputs/project-pack.json", doc)
        write_json(root / "inputs/certified/numbers.json", {})
        write_json(root / "paper/sections.json", {"abstract": "previous candidate"})
        write_text(root / "paper/candidate.md", "previous candidate")
        return root

    def _assert_blocked(self, doc, reason, status="PARTIAL"):
        from types import SimpleNamespace
        from cumcm_lab.paper_agent.capabilities import handle_content, handle_review
        root = self._root(doc)
        protected = {path: path.read_bytes() for path in
                     (root / "paper/sections.json", root / "paper/candidate.md")}
        for capability, handler in (("paper.content", handle_content), ("review.findings", handle_review)):
            with self.subTest(capability=capability, reason=reason):
                result = handler(SimpleNamespace(inputs={"run_dir": str(root)}, capability=capability))
                self.assertEqual(result["status"], status, result)
                self.assertEqual(result["stop_reason"], reason, result)
                self.assertEqual(result["strategy_pause"]["status"],
                                 "NEEDS_HUMAN" if status == "NEEDS_HUMAN" else "BLOCKED")
                self.assertTrue(result["evidence"], result)
                for ref in result["evidence"]:
                    path = root / ref["path"]
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), ref["sha256"])
                    diagnostic = json.loads(path.read_text(encoding="utf-8"))
                    self.assertIs(diagnostic["passed"], False)
                    self.assertEqual(diagnostic["stop_reason"], reason)
                    self.assertTrue(any(row["code"] == reason for row in diagnostic["findings"]))
                for path, original in protected.items():
                    self.assertEqual(path.read_bytes(), original)
                self.assertFalse((root / "paper/render-report.json").exists())
                self.assertFalse((root / "final/final-manifest.json").exists())
        return root

    def test_missing_or_invalid_geometry_material_is_structured_at_both_entries(self):
        empty = {"problem_family": "geometry", "equations": []}
        legacy = {"problem_type": "cumcm-2026-b"}
        incomplete = document()
        incomplete["equations"][0]["derivation"].pop("checks")
        invalid = document()
        invalid["equations"][0]["expression"] = "3*x"
        unsupported = document()
        unsupported["equations"][0]["derivation"]["rule"] = "convex_hull_proof"
        missing_boundary = document()
        missing_boundary["formalization"].pop("strategy_boundary")
        missing_baseline = document()
        missing_baseline["formalization"]["strategy_boundary"].pop("baseline")
        for doc, reason in [(empty, "GEOMETRY_PHYSICS_DERIVATION_REQUIRED"),
                            (legacy, "GEOMETRY_PHYSICS_DERIVATION_REQUIRED"),
                            (incomplete, "GEOMETRY_PHYSICS_DERIVATION_REQUIRED"),
                            (invalid, "GEOMETRY_PHYSICS_DERIVATION_REQUIRED"),
                            (unsupported, "GEOMETRY_PHYSICS_DERIVATION_REQUIRED"),
                            (missing_boundary, "FREE_DECISIONS_NOT_DEFINED"),
                            (missing_baseline, "BASELINE_AND_EXPERIMENT_REQUIRED")]:
            with self.subTest(document=doc):
                self._assert_blocked(doc, reason)

    def test_author_strategy_pause_is_preserved_at_both_entries(self):
        doc = document()
        doc["formalization"]["strategy_boundary"].pop("author_decision")
        self._assert_blocked(doc, "AUTHOR_STRATEGY_REQUIRED", "NEEDS_HUMAN")

    def test_argument_report_exposes_existing_strategy_boundary_reason(self):
        from cumcm_lab.paper_agent.fidelity import argument_report
        doc = document()
        doc["formalization"].pop("strategy_boundary")
        report = argument_report(doc, original=doc["user_insight"], sections={})
        self.assertIs(report["ARGUMENT_READY"], False)
        self.assertTrue(any(row["code"] == "FREE_DECISIONS_NOT_DEFINED"
                            and row["priority"] == "P1" for row in report["findings"]), report)

    def test_unrelated_entry_error_is_not_swallowed(self):
        from types import SimpleNamespace
        from cumcm_lab.paper_agent.capabilities import handle_content, handle_review
        root = self._root(document())
        for capability, handler in (("paper.content", handle_content), ("review.findings", handle_review)):
            with self.subTest(capability=capability):
                with patch("cumcm_lab.paper_agent.capabilities._aux", side_effect=RuntimeError("UNRELATED_FAILURE")):
                    with self.assertRaisesRegex(RuntimeError, "UNRELATED_FAILURE"):
                        handler(SimpleNamespace(inputs={"run_dir": str(root)}, capability=capability))


if __name__ == "__main__":
    unittest.main()
