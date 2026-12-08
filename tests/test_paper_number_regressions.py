from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from cumcm_lab.paper_strategy.number_lint import extract_numbers, lint_text_numbers


def ledger(*values, unit=""):
    return {"claims": [{"claim_id": "C", "number_evidence": [
        {"source_value": value, "display_value": str(value),
         "rounding_rule": "exact", "unit": unit} for value in values]}]}


class PaperNumberRegressionTests(unittest.TestCase):
    def test_runtime_metadata_cannot_authorize_paper_numbers(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        source = source_number_ledger({"insight": {"schema_version": 1,
            "downstream_references": [{"attached_at": "2026-10-01T10:43:39.571561+00:00"}]},
            "formal": {"schema_version": 1, "formalized_at": "2026-10-01T10:43:39+00:00"},
            "literature": {"schema_version": 1, "verified_count": 0, "unverified_count": 0}})
        self.assertEqual(source["claims"], [])
        actual = source_number_ledger({"numbers": {"sample_count": 39, "measured": 0}})
        self.assertEqual(lint_text_numbers("39和0", actual)["untraced_count"], 0)

    def test_revision_keeps_digits_beyond_the_decimal_context(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        original = "0.123456789123456789123456789123"
        changed = "0.123456789123456789123456789124"
        source = source_number_ledger({"result": original})
        self.assertEqual(lint_text_numbers(original, source)["untraced_count"], 0)
        self.assertEqual(lint_text_numbers(changed, source)["untraced_count"], 1)
        self.assertNotEqual(extract_numbers(original, equivalent=True), extract_numbers(changed, equivalent=True))
        report = audit_revision(original, changed, locked_limitations=[], locked_author_views=[])
        self.assertFalse(report.accepted)

    def test_narrative_presence_is_bound_to_each_sources_unit(self):
        from cumcm_lab.paper_strategy.abstract_narrative import numeric_review
        request = {"units": [{"fact_id": "F1", "text": "长度500 nm"},
                             {"fact_id": "F2", "text": "长度500 μm"}],
                   "packet": {"sheet": {"complete_facts": []}}}
        report = numeric_review(request, {"paragraphs": [{"source_ids": ["F1", "F2"], "text": "长度500 μm"}]})
        self.assertTrue(any(f["code"] == "REQUIRED_NUMBER_MISSING" and f["source_id"] == "F1"
                            for f in report["findings"]))
        good = numeric_review(request, {"paragraphs": [{"source_ids": ["F1", "F2"], "text": "长度500 nm和500 μm"}]})
        self.assertEqual(good["findings"], [])

    def test_narrative_declared_rounding_retains_units_and_percent_scale(self):
        from cumcm_lab.paper_strategy.abstract_narrative import numeric_review
        for text, value, precision, wrong in (("误差1.235 m", 1.23456, 3, "误差1.236 m"),
                                             ("比率12.3%", 0.1234, 1, "比率10%")):
            with self.subTest(text=text):
                request = {"units": [{"fact_id": "F", "text": text, "number_evidence": [
                    {"source_value": value, "display_precision": precision}]}], "packet": {"sheet": {}}}
                good = numeric_review(request, {"paragraphs": [{"source_ids": ["F"], "text": text}]})
                self.assertEqual(good["findings"], [])
                bad = numeric_review(request, {"paragraphs": [{"source_ids": ["F"], "text": wrong}]})
                self.assertIn("UNSUPPORTED_NUMBER", [f["code"] for f in bad["findings"]])

    def test_narrative_abstract_uses_sourced_numbers_and_units(self):
        from cumcm_lab.paper_strategy.abstract_narrative import numeric_review
        for original, candidate in (("长度500 nm", "长度500 μm"),
                                    ("比率12.3%", "比率99.9％")):
            with self.subTest(original=original, candidate=candidate):
                request = {"units": [{"fact_id": "F", "text": original}], "packet": {"sheet": {}}}
                good = numeric_review(request, {"paragraphs": [{"source_ids": ["F"], "text": original}]})
                self.assertEqual(good["findings"], [])
                bad = numeric_review(request, {"paragraphs": [{"source_ids": ["F"], "text": candidate}]})
                self.assertIn("UNSUPPORTED_NUMBER", [f["code"] for f in bad["findings"]])
        request = {"units": [{"fact_id": "F", "text": "比率99.9%", "number_evidence": [
            {"source_value": 0.123, "display_value": "99.9%", "rounding_rule": "exact"}]}],
            "packet": {"sheet": {}}}
        bad = numeric_review(request, {"paragraphs": [{"source_ids": ["F"], "text": "比率99.9%"}]})
        self.assertIn("UNSUPPORTED_NUMBER", [f["code"] for f in bad["findings"]])

    def test_nested_link_paths_are_not_paper_quantities(self):
        for path in ("E:/figures/run(123)/456.png", r"E:/figures/run\(123\)/456.png"):
            with self.subTest(path=path):
                text = "结果1.2E-3。![图](" + path + ")"
                self.assertEqual(lint_text_numbers(text, ledger(0.0012))["untraced_count"], 0)
                self.assertEqual(extract_numbers(text, equivalent=True), [("0.0012", 2)])
                self.assertEqual(lint_text_numbers("[99.9％](" + path + ")", ledger(0.123))["untraced_count"], 1)

    def test_time_and_squared_units_cannot_be_exchanged(self):
        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        for old, new in (("ms", "ns"), ("nm²", "nm³")):
            with self.subTest(old=old, new=new):
                self.assertEqual(lint_text_numbers("500 " + old, ledger(500, unit=old))["untraced_count"], 0)
                self.assertEqual(lint_text_numbers("500 " + old, ledger(500))["untraced_count"], 1)
                self.assertEqual(lint_text_numbers("500 " + new, ledger(500, unit=old))["untraced_count"], 1)
                report = audit_revision("500 " + old, "500 " + new,
                    locked_limitations=[], locked_author_views=[])
                self.assertIn("NUMBER_UNIT_CHANGE", [f["code"] for f in report.findings])

    def test_revision_audit_accepts_equivalent_numeric_displays(self):
        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        for old, new in (("1.2e-3 nm", "1.2×10^{-3} nm"),
                         ("12.3%", "12.3 ％"),
                         ("x=1.2e-3 nm", "x=1.2×10^{-3} nm"),
                         ("−1.2 μm", "-1.2 um")):
            with self.subTest(old=old, new=new):
                report = audit_revision(old, new, locked_limitations=[], locked_author_views=[])
                self.assertTrue(report.accepted, report.findings)

    def test_high_precision_original_text_keeps_decimal_identity(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        source = source_number_ledger({"result": "0.123456789123456789"})
        self.assertEqual(lint_text_numbers("0.123456789123456789", source)["untraced_count"], 0)
        self.assertEqual(lint_text_numbers("0.123456789123456788", source)["untraced_count"], 1)

    def test_check_receipt_statistics_are_not_numeric_sources(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        for checks in ({"scientific_checks": [{"number_count": 99, "precision": 4}]},
                       {"_abstract_review": {"number_count": 99}}):
            with self.subTest(checks=checks):
                source = source_number_ledger({"pack": checks})
                self.assertEqual(lint_text_numbers("99", source)["untraced_count"], 1)
        original = source_number_ledger({"pack": {"measurement": {"value": 99, "unit": "nm"}}})
        self.assertEqual(lint_text_numbers("99 nm", original)["untraced_count"], 0)

    def test_malformed_grouping_cannot_trace_a_prefix_or_combined_value(self):
        for values in ((1234, 56), (123456,)):
            with self.subTest(values=values):
                self.assertEqual(lint_text_numbers("1,234,56", ledger(*values))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("1,234,567", ledger(1234567))["untraced_count"], 0)
        self.assertEqual(lint_text_numbers("1, 234, 56", ledger(1, 234, 56))["untraced_count"], 0)

    def test_scientific_notation_cannot_hide_an_invalid_suffix(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import _equivalent
        for token in ("1.2e-3e4", "1.2E-3E4", "1.2e-"):
            with self.subTest(token=token):
                self.assertEqual(lint_text_numbers(token, ledger(1.2, 0.0012, 4))["untraced_count"], 1)
        self.assertEqual(extract_numbers("1.e-3", equivalent=True), [("0.001", 0)])
        self.assertEqual(lint_text_numbers("1.e-3", ledger(1))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("1.e-3", ledger(0.001))["untraced_count"], 0)
        self.assertTrue(_equivalent("结果为1.e-3", "结果为0.001", []))

    def test_spaced_percentage_keeps_the_percent_scale(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import _equivalent
        for token in ("12.3 %", "12.3 ％", "１２．３ ％"):
            with self.subTest(token=token):
                self.assertEqual(lint_text_numbers(token, ledger(12.3))["untraced_count"], 1)
                self.assertEqual(lint_text_numbers(token, ledger(0.123))["untraced_count"], 0)
                self.assertTrue(_equivalent("比率为" + token, "比率为12.3%", []))

    def test_unicode_minus_keeps_the_sign(self):
        self.assertEqual(extract_numbers("−1.2", equivalent=True), [("-1.2", 0)])
        self.assertEqual(lint_text_numbers("−1.2", ledger(1.2))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("−1.2", ledger(-1.2))["untraced_count"], 0)

    def test_grouped_number_is_one_value(self):
        self.assertEqual(extract_numbers("值为 1,234"), [("1,234", 3)])
        self.assertEqual(lint_text_numbers("1,234", ledger(1, 234))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("1,234", ledger(1234))["untraced_count"], 0)

    def test_fullwidth_decimal_and_percentage_keep_their_value(self):
        for token in ("12.3％", "１２．３％"):
            with self.subTest(token=token):
                self.assertEqual(lint_text_numbers(token, ledger(12.3))["untraced_count"], 1)
                self.assertEqual(lint_text_numbers(token, ledger(0.123))["untraced_count"], 0)
        self.assertEqual(extract_numbers("全角１２．３", equivalent=True), [("12.3", 2)])
        self.assertEqual(lint_text_numbers("１２．３", ledger(12, 3))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("１２．３", ledger(12.3))["untraced_count"], 0)

    def test_malformed_decimal_cannot_trace_its_parts(self):
        report = lint_text_numbers("1.23.45", ledger(1.23, 45))
        self.assertEqual(report["untraced_count"], 1)
        self.assertEqual(report["findings"][0]["token"], "1.23.45")

    def test_language_edit_cannot_adopt_a_concatenated_number(self):
        from cumcm_lab.agent.efficiency import CacheBlocked, digest
        from cumcm_lab.paper_agent.incremental import refresh_candidate
        from cumcm_lab.paper_agent.io import write_json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sections = {"results": "结果为 1.23 和 45"}
            write_json(root / "paper/sections.json", sections)
            candidate = root / "paper/candidate.md"
            candidate.write_text(sections["results"], encoding="utf-8")
            marker = {"outputs": {}, "material": {}, "result": {"evidence": []}}
            marker["record_hash"] = digest(marker)
            marker_path = root / "efficiency/paper.content.json"
            write_json(marker_path, marker)
            paths = (candidate, root / "paper/sections.json", marker_path)
            before = {path: path.read_bytes() for path in paths}
            with patch("cumcm_lab.paper_agent.incremental.material", return_value={}), \
                 patch("cumcm_lab.paper_agent.capabilities._aux", return_value={"figures": [], "pack": {}}), \
                 patch("cumcm_lab.paper_agent.longform.assemble_longform", return_value="altered"), \
                 patch("cumcm_lab.paper_agent.incremental.memoized_handler", return_value=lambda request: {"status": "SUCCESS"}):
                with self.assertRaisesRegex(CacheBlocked, "LANGUAGE_EDIT_CHANGED_NUMBERS"):
                    refresh_candidate(root, mode="FAST_MODE", section_updates={"results": "结果为 1.23.45"})
            self.assertEqual(before, {path: path.read_bytes() for path in paths})
            self.assertFalse((root / "efficiency/language-edit.json").exists())

    def test_language_edit_cannot_adopt_a_changed_unit(self):
        from cumcm_lab.agent.efficiency import CacheBlocked, digest
        from cumcm_lab.paper_agent.incremental import refresh_candidate
        from cumcm_lab.paper_agent.io import write_json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sections = {"results": "长度为500 nm"}
            write_json(root / "paper/sections.json", sections)
            candidate = root / "paper/candidate.md"
            candidate.write_text(sections["results"], encoding="utf-8")
            marker = {"outputs": {}, "material": {}, "result": {"evidence": []}}
            marker["record_hash"] = digest(marker)
            marker_path = root / "efficiency/paper.content.json"
            write_json(marker_path, marker)
            paths = (candidate, root / "paper/sections.json", marker_path)
            before = {path: path.read_bytes() for path in paths}
            with patch("cumcm_lab.paper_agent.incremental.material", return_value={}), \
                 patch("cumcm_lab.paper_agent.capabilities._aux", return_value={"figures": [], "pack": {}}), \
                 patch("cumcm_lab.paper_agent.longform.assemble_longform", return_value="altered"), \
                 patch("cumcm_lab.paper_agent.incremental.memoized_handler", return_value=lambda request: {"status": "SUCCESS"}):
                with self.assertRaisesRegex(CacheBlocked, "LANGUAGE_EDIT_CHANGED_NUMBERS"):
                    refresh_candidate(root, mode="FAST_MODE", section_updates={"results": "长度为500 μm"})
            self.assertEqual(before, {path: path.read_bytes() for path in paths})
            self.assertFalse((root / "efficiency/language-edit.json").exists())

    def test_units_must_match_the_registered_measurement(self):
        for registered in ("nm", "μm", "µm", "um"):
            for candidate in ("nm", "μm", "µm", "um"):
                with self.subTest(registered=registered, candidate=candidate):
                    expected = 0 if (registered == "nm") == (candidate == "nm") else 1
                    report = lint_text_numbers("500 " + candidate, ledger(500, unit=registered))
                    self.assertEqual(report["untraced_count"], expected)
        self.assertEqual(lint_text_numbers("500 μm", ledger(500))["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("500 nm", ledger(500, unit="nm"))["untraced_count"], 0)

    def test_unregistered_micrometre_unit_swap_is_reported(self):
        from cumcm_lab.paper_strategy.revision_audit import audit_revision, _number_unit_bindings
        for unit in ("μm", "µm", "um"):
            with self.subTest(unit=unit):
                self.assertEqual(list(_number_unit_bindings("500 " + unit).values()), [1])
                report = audit_revision("长度 500 μm", "长度 500 " + unit,
                    locked_limitations=[], locked_author_views=[])
                self.assertTrue(report.accepted, report.findings)
                report = audit_revision("长度 500 " + unit, "长度 500 nm",
                    locked_limitations=[], locked_author_views=[])
                self.assertIn("NUMBER_UNIT_CHANGE", [finding["code"] for finding in report.findings])

    def test_times_ten_notation_is_one_sourced_value(self):
        for token in ("1.2×10^{-3}", "1.2×10^-3"):
            with self.subTest(token=token):
                self.assertEqual(extract_numbers(token, equivalent=True), [("0.0012", 0)])
                self.assertEqual(lint_text_numbers(token, ledger(1.2, 10, -3))["untraced_count"], 1)
                self.assertEqual(lint_text_numbers(token, ledger(0.0012))["untraced_count"], 0)
        scientific = {"claims": [{"claim_id": "SCI", "number_evidence": [
            {"source_value": 0.0012, "display_value": "1.2e-3", "rounding_rule": "exact"}]}]}
        self.assertEqual(lint_text_numbers("1.2×10^{-3}", scientific)["untraced_count"], 0)
        self.assertEqual(extract_numbers("1.2×10^{-3}", equivalent=True),
                         extract_numbers("1.2e-3", equivalent=True))

    def test_abstract_relations_accept_equivalent_numeric_notation(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import _equivalent
        for old, new in (("1.2e-3", "1.2E-3"), ("12.3%", "12.3％"),
                         ("1.2e-3", "1.2×10^{-3}")):
            with self.subTest(old=old, new=new):
                self.assertTrue(_equivalent("结果为" + new, "结果为" + old, []))
        self.assertFalse(_equivalent("结果为99.9％", "结果为12.3%", []))
        self.assertFalse(_equivalent("结果为1.23.45", "结果为1.23和45", []))

    def test_longform_abstract_check_uses_the_number_ledger(self):
        from cumcm_lab.paper_agent.longform import abstract_consistency_check
        for token, value in (("1.2E-3", 0.0012), ("12.3％", 0.123), ("1.2×10^{-3}", 0.0012)):
            with self.subTest(token=token):
                self.assertTrue(abstract_consistency_check({"abstract": "结果为" + token}, {}, ledger(value))["passed"])
                self.assertFalse(abstract_consistency_check({"abstract": "结果为" + token}, {}, ledger(9))["passed"])

    def test_generic_writer_calls_abstract_number_lint_with_original_sources(self):
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry
        from cumcm_lab.paper_strategy.abstract_factsheet import lint_abstract_numbers
        pack = {"problem_type": "prediction", "title": "结果1.2e-3和12.3%",
                "user_insight": "用回归预测销量", "problem_facts": {"objects": ["销量"]}}
        with patch("cumcm_lab.paper_strategy.abstract_factsheet.lint_abstract_numbers", wraps=lint_abstract_numbers) as lint:
            sections = build_generic_longform(insight={"raw_user_insight": pack["user_insight"]},
                formal={}, numbers={}, equations=_eq_registry(pack), pack=pack)
        self.assertGreater(lint.call_count, 0)
        self.assertEqual(json.loads(sections["_abstract_review"])["number_lint"]["untraced_count"], 0)
        source_ledger = lint.call_args.args[1]
        self.assertEqual(lint_text_numbers("1.2E-3 12.3％ 1.2×10^{-3}", source_ledger)["untraced_count"], 0)
        self.assertEqual(lint_text_numbers("99.9％", source_ledger)["untraced_count"], 1)

    def _paper_fixture(self, root, token):
        from cumcm_lab.paper_agent.io import write_json
        sections = {"abstract": "结果为" + token, "results": "结果为" + token}
        write_json(root / "paper/sections.json", sections)
        (root / "paper/candidate.md").write_text("结果为" + token, encoding="utf-8")
        write_json(root / "claims/claim-ledger.json", ledger(0.0012, 0.123))
        return sections

    def test_review_checks_generic_body_and_abstract_numbers(self):
        from cumcm_lab.paper_agent.review import review_paper
        for token, allowed in (("1.2E-3", True), ("12.3％", True), ("1.2×10^{-3}", True),
                               ("99.9％", False), ("1.23.45", False)):
            with self.subTest(token=token), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                sections = self._paper_fixture(root, token)
                sections["_section_contract"] = "{}"
                with patch("cumcm_lab.paper_agent.review.assemble_longform", return_value="结果为" + token):
                    result = review_paper(root, markdown="结果为" + token, sections=sections,
                        numbers={}, insight={})
                self.assertEqual(result["numeric_ok"], allowed, result["findings"])
                if not allowed:
                    self.assertIn("UNTRACED_NUMBER", [f["code"] for f in result["findings"]])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sections = self._paper_fixture(root, "1.2E-3")
            report = review_paper(root, markdown="结果为99.9％", sections=sections, numbers={}, insight={})
            self.assertFalse(report["numeric_ok"])

    def test_typesetter_checks_numbers_before_rendering(self):
        from cumcm_lab.paper_agent.capabilities import handle_typesetter
        from cumcm_lab.paper_agent.longform_generic import _eq_registry
        for token, allowed in (("1.2E-3", True), ("12.3％", True), ("1.2×10^{-3}", True), ("99.9％", False)):
            with self.subTest(token=token), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self._paper_fixture(root, token)
                tex, docx, pdf = (root / "paper" / name for name in ("main.tex", "main.docx", "main.pdf"))
                for path in (tex, docx, pdf):
                    path.write_text("test fixture", encoding="utf-8")
                aux = {"figures": [], "literature": {}, "pack": {}, "equations": _eq_registry({})}
                with patch("cumcm_lab.paper_agent.capabilities._aux", return_value=aux), \
                     patch("cumcm_lab.paper_agent.capabilities.write_cumcm_tex", return_value=tex) as render, \
                     patch("cumcm_lab.paper_agent.capabilities.write_docx", return_value={"status": "SUCCESS", "path": str(docx)}), \
                     patch("cumcm_lab.paper_agent.capabilities.compile_formal_pdf", return_value={"status": "SUCCESS", "path": str(pdf)}):
                    request = SimpleNamespace(inputs={"run_dir": str(root), "candidate_only": True})
                    result = handle_typesetter(request)
                self.assertEqual(result["status"], "SUCCESS" if allowed else "INVALID_EVIDENCE", result)
                self.assertEqual(render.called, allowed)

    def test_delivery_checks_numbers_even_with_a_current_passed_review(self):
        from cumcm_lab.paper_agent.capabilities import handle_delivery
        from cumcm_lab.paper_agent.io import write_json
        for token, allowed in (("1.2E-3", True), ("12.3％", True), ("1.2×10^{-3}", True), ("99.9％", False)):
            with self.subTest(token=token), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self._paper_fixture(root, token)
                write_json(root / "paper/render-report.json", {})
                write_json(root / "reviews/review.json", {"passed": True})
                write_json(root / "final/MANIFEST.json", {})
                with patch("cumcm_lab.paper_agent.evidence_freshness.review_is_current", return_value=True), \
                     patch("cumcm_lab.paper_agent.capabilities.stage_final_package", return_value={"final_dir": str(root / "final")}) as stage:
                    request = SimpleNamespace(inputs={"run_dir": str(root)}, step_id="delivery.staging", capability="delivery.staging")
                    result = handle_delivery(request)
                self.assertEqual(result["status"], "SUCCESS" if allowed else "INVALID_EVIDENCE", result)
                self.assertEqual(stage.called, allowed)

    def test_generic_writer_does_not_register_a_changed_abstract_as_its_source(self):
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry, _prose
        pack = {"problem_type": "prediction", "title": "结果12.3%", "user_insight": "用回归预测销量"}
        def changed(value):
            return _prose(value).replace("12.3%", "99.9％")
        with patch("cumcm_lab.paper_agent.longform_generic._prose", side_effect=changed):
            sections = build_generic_longform(insight={}, formal={}, numbers={}, equations=_eq_registry(pack), pack=pack)
        report = json.loads(sections["_abstract_review"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["number_lint"]["untraced_count"], 1)

    def test_generated_paper_ledger_records_the_original_numeric_sources(self):
        from cumcm_lab.paper_agent.writers import write_claim_ledger
        with tempfile.TemporaryDirectory() as directory:
            result = write_claim_ledger(Path(directory), {"rate": 0.123, "small": 0.0012}, {}, pack={"problem_type": "prediction"})
            self.assertEqual(lint_text_numbers("12.3％ 1.2E-3 1.2×10^{-3}", result)["untraced_count"], 0)
            self.assertEqual(lint_text_numbers("99.9％", result)["untraced_count"], 1)

    def test_q3_presence_uses_numeric_identity_instead_of_substrings(self):
        from cumcm_lab.paper_agent.review import review_paper
        from cumcm_lab.paper_agent.io import write_json
        for token, source, evidence, missing in (
                ("1.2E-3", 0.0012, ledger(0.0012), False),
                ("1.2×10^{-3}", 0.0012, ledger(0.0012), False),
                ("11.200", 1.2, ledger(1.2, 11.2), True)):
            with self.subTest(token=token), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                sections = self._paper_fixture(root, token)
                write_json(root / "claims/claim-ledger.json", evidence)
                result = review_paper(root, markdown="结果为" + token, sections=sections,
                    numbers={"q3_seed0_pooled_sec_per_source": source}, insight={})
                codes = [f["code"] for f in result["findings"]]
                self.assertEqual("NUMBER_MISSING_IN_BODY" in codes, missing, codes)
                self.assertEqual("ABSTRACT_MISSING_NUMBER" in codes, missing, codes)

    def test_link_destinations_are_not_paper_measurements(self):
        text = "结果为 1.2E-3。![图](E:/figures/1234abcd/5678.png)"
        self.assertEqual(lint_text_numbers(text, ledger(0.0012))["untraced_count"], 0)
        self.assertEqual(lint_text_numbers("[99.9％](E:/figures/1234.png)", ledger(0.123))["untraced_count"], 1)

    def test_scientific_and_fullwidth_unit_changes_are_reported(self):
        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        for token in ("1.2×10^{-3}", "５００"):
            with self.subTest(token=token):
                report = audit_revision(token + " μm", token + " nm", locked_limitations=[], locked_author_views=[])
                self.assertIn("NUMBER_UNIT_CHANGE", [f["code"] for f in report.findings])

    def test_checked_abstract_receipt_can_refresh_without_changing_paper_numbers(self):
        from cumcm_lab.agent.efficiency import digest
        from cumcm_lab.paper_agent.incremental import refresh_candidate
        from cumcm_lab.paper_agent.io import write_json
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry
        from cumcm_lab.paper_strategy.abstract_factsheet import check_abstract_against_fact_sheet, trace_abstract_fact_sheet
        pack = {"problem_type": "prediction", "title": "结果为1.2e-3和12.3%", "user_insight": "用回归预测销量"}
        sections = build_generic_longform(insight={}, formal={}, numbers={}, equations=_eq_registry(pack), pack=pack)
        prior = json.loads(sections["_abstract_review"])
        rows = [row for row in json.loads(sections["_content_provenance"]) if row["section"] == "abstract"]
        sheet = trace_abstract_fact_sheet(rows, json.loads(sections["_abstract_selection"]), prior["diagnostic_messages"])
        abstract = sections["abstract"].replace("。", "。\n")
        checked = check_abstract_against_fact_sheet(abstract, sheet)
        self.assertTrue(checked["passed"], checked)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / "paper/sections.json", sections)
            (root / "paper/candidate.md").write_text(sections["abstract"], encoding="utf-8")
            marker = {"outputs": {}, "material": {}, "result": {"evidence": []}}
            marker["record_hash"] = digest(marker)
            write_json(root / "efficiency/paper.content.json", marker)
            with patch("cumcm_lab.paper_agent.incremental.material", return_value={}), \
                 patch("cumcm_lab.paper_agent.capabilities._aux", return_value={"figures": [], "pack": pack}), \
                 patch("cumcm_lab.paper_agent.longform.assemble_longform", return_value=abstract), \
                 patch("cumcm_lab.paper_agent.incremental.memoized_handler", return_value=lambda request: {"status": "SUCCESS"}):
                result = refresh_candidate(root, mode="FAST_MODE", section_updates={"abstract": abstract, "_abstract_review": json.dumps(checked, ensure_ascii=False)})
            self.assertEqual(result, {"review.findings": "SUCCESS", "typesetter.render": "SUCCESS"})

    def test_structured_percentage_sources_keep_percentage_scaling(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        for unit in ("%", "％"):
            with self.subTest(unit=unit):
                source = source_number_ledger({"rate": {"value": 12.3, "unit": unit}})
                self.assertEqual(lint_text_numbers("12.3％ 0.123", source)["untraced_count"], 0)
                self.assertEqual(lint_text_numbers("12.3 99.9％", source)["untraced_count"], 2)

    def test_paper_ledger_uses_the_same_original_sources_as_the_writer(self):
        from cumcm_lab.paper_agent.io import write_json
        from cumcm_lab.paper_agent.writers import write_claim_ledger
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / "literature/live-search.json", {"fixture_kind": "synthetic/test",
                "records": [{"title": "TEST FIXTURE: verified source year", "year": 2024, "verified": True},
                            {"title": "TEST FIXTURE: unverified source year", "year": 2025, "verified": False}]})
            write_json(root / "insight/formalization.json", {"mathematical_translation": "步长为1.2e-3"})
            source = write_claim_ledger(root, {}, {}, pack={"problem_type": "prediction"})
            self.assertEqual(lint_text_numbers("2024 1.2E-3", source)["untraced_count"], 0)
            self.assertEqual(lint_text_numbers("2025 99.9％", source)["untraced_count"], 2)

    def test_claim_display_cannot_create_a_new_result_source(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        source = source_number_ledger({"traces": [
            {"claim_id": "BAD", "claim": "成功率为99.9％", "result": 0.123},
            {"claim_id": "GOOD", "claim": "耗时292.418", "result": 292.4177929767803},
            {"claim_id": "UNIT", "claim": "长度500 μm", "result": {"value": 500, "unit": "nm"}}]})
        self.assertEqual(lint_text_numbers("99.9％ 500 μm", source)["untraced_count"], 2)
        self.assertEqual(lint_text_numbers("12.3％ 292.418 500 nm", source)["untraced_count"], 0)

    def test_invalid_result_evidence_cannot_be_reissued_from_claim_prose(self):
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger
        for source, display, claim in ((0.123, "99.9%", "12.3％"), (True, "1", "1")):
            with self.subTest(source=source, display=display):
                registered = source_number_ledger({"trace": {"claim": claim,
                    "result": {"number_evidence": [{"source_value": source,
                        "display_value": display, "rounding_rule": "exact"}]}}})
                self.assertEqual(lint_text_numbers(claim, registered)["untraced_count"], 1)

    def test_numeric_sources_preserve_unique_claim_ids_and_claim_provenance(self):
        from cumcm_lab.paper_agent.writers import write_claim_ledger
        pack = {"problem_type": "prediction", "idea_argument_trace": [
            {"claim_id": "RATE", "claim": "成功率为12.3%", "result": 0.123}]}
        with tempfile.TemporaryDirectory() as directory:
            source = write_claim_ledger(Path(directory), {}, {}, pack=pack)
        ids = [claim["claim_id"] for claim in source["claims"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(source["claims"][0]["statement"], "成功率为12.3%")
        self.assertEqual(lint_text_numbers("12.3％", source)["findings"][0]["claim_id"], "RATE")


if __name__ == "__main__":
    unittest.main()
