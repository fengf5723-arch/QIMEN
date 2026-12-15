from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.number_lint import lint_text_numbers


class PaperNumberLintTests(unittest.TestCase):
    def test_model_table_values_match_the_recorded_metric(self) -> None:
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger

        ledger = source_number_ledger({"experiment_records": [
            {"model_name": "甲", "primary_metric": "准确率", "result": {"准确率": 0.82}},
            {"model_name": "乙", "primary_metric": "准确率", "metric_value": 0.96},
        ]})
        for text in ("| 模型 | 准确率 |\n| --- | --- |\n| 甲 | 82% |\n| 乙 | 96% |",
                     "模型 & 准确率 \\\\\n甲 & 82\\% \\\\\n乙 & 96\\% \\\\",
                     "甲的准确率为82%，乙的准确率为96%。"):
            good = lint_text_numbers(text, ledger)
            self.assertEqual(good["untraced_count"], 0, good)
            self.assertEqual(good["binding_count"], 2, good)
            swapped = text.replace("82", "XX").replace("96", "82").replace("XX", "96")
            bad = lint_text_numbers(swapped, ledger)
            self.assertEqual(bad["untraced_count"], 2)
            self.assertEqual(bad["findings"][0]["status"], "ENTITY_VALUE_MISMATCH")
        self.assertEqual(lint_text_numbers("82%", ledger)["verification_scope"], "number_presence")

    def test_signed_exponential_numbers_and_declared_precision(self):
        from cumcm_lab.paper_strategy.number_lint import extract_numbers
        from cumcm_lab.paper_strategy.abstract_narrative import numeric_review
        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        for old, new, allowed in (("-0.42", "+0.42", False),
                                  ("1e-3", "1e+3", False),
                                  ("0.001", "1e-3", True),
                                  ("1.23456", "1.235", True)):
            with self.subTest(old=old, new=new):
                request = {"units": [{"fact_id": "f", "text": old,
                    "number_evidence": [{"source_value": float(old), "display_precision": 3}]}],
                    "packet": {"sheet": {"complete_facts": []}}}
                candidate = {"paragraphs": [{"source_ids": ["f"], "text": new}]}
                self.assertEqual(not numeric_review(request, candidate)["findings"], allowed)
                if not allowed:
                    self.assertNotEqual(extract_numbers(old, equivalent=True),
                                        extract_numbers(new, equivalent=True))
                    self.assertFalse(audit_revision(old, new, locked_limitations=[],
                                                    locked_author_views=[]).accepted)
        self.assertEqual(extract_numbers("0.001", equivalent=True),
                         extract_numbers("1e-3", equivalent=True))

    def test_controlled_rounding_is_allowed_and_new_number_is_flagged(self) -> None:
        ledger = {"claims": [{"claim_id": "C", "source_experiment": "EXP-Q1-001", "number_evidence": [{"source_value": 1.23456, "display_value": "1.235", "rounding_rule": "three_decimals"}]}]}
        self.assertEqual(lint_text_numbers("值为 1.235。", ledger)["untraced_count"], 0)
        self.assertEqual(lint_text_numbers("值为 9.9。", ledger)["untraced_count"], 1)


    def test_percentage_rounding_uses_normalized_units(self) -> None:
        ledger = {"claims": [{"claim_id": "RATE", "number_evidence": [
            {"source_value": 0.123, "display_value": "12.3%",
             "rounding_rule": "one_decimal"}]}]}
        for token in ("12.3%", "12.34%", "0.1234"):
            with self.subTest(token=token):
                self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 0)
        for token in ("12.36%", "15%", "0.15"):
            with self.subTest(token=token):
                self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 1)

    def test_exact_display_precedes_a_coarser_rounding_match(self) -> None:
        ledger = {
            "claims": [
                {
                    "claim_id": "COARSE",
                    "source_experiment": "EXP-Q1-001",
                    "number_evidence": [
                        {"source_value": 0.0, "display_value": "0.0", "rounding_rule": "one_decimal"}
                    ],
                },
                {
                    "claim_id": "EXACT",
                    "source_experiment": "EXP-Q1-001",
                    "number_evidence": [
                        {"source_value": 0.01095064014223368, "display_value": "0.01095064", "rounding_rule": "eight_decimals"}
                    ],
                },
            ]
        }
        report = lint_text_numbers("??? 0.01095064?", ledger)
        self.assertEqual(report["untraced_count"], 0)
        self.assertEqual(report["findings"][0]["claim_id"], "EXACT")


    def test_exact_display_must_agree_with_source_value(self) -> None:
        cases = (
            (0.123, "99.9%", "0.999"),
            (0.123, "9.9", "9.90"),
            (-0.123, "12.3%", "0.123"),
            (43, "44", "4.4e1"),
            (0.001, "1e3", "1000"),
        )
        for source, display, equivalent in cases:
            ledger = {"claims": [{"claim_id": "BAD", "number_evidence": [
                {"source_value": source, "display_value": display,
                 "rounding_rule": "five_significant_digits"}]}]}
            for token in (display, equivalent):
                with self.subTest(source=source, display=display, token=token):
                    report = lint_text_numbers(token, ledger)
                    self.assertEqual(report["untraced_count"], 1)
                    self.assertEqual(report["findings"][0]["status"], "UNTRACED_NUMBER")
                    self.assertIsNone(report["findings"][0]["claim_id"])

    def test_inconsistent_exact_match_does_not_steal_valid_claim(self) -> None:
        ledger = {"claims": [
            {"claim_id": "BAD", "number_evidence": [
                {"source_value": 0.999, "display_value": "12.3%",
                 "rounding_rule": "one_decimal"}]},
            {"claim_id": "GOOD", "number_evidence": [
                {"source_value": 0.123, "display_value": "12.3%",
                 "rounding_rule": "one_decimal"}]},
        ]}
        for token in ("12.3%", "0.123", "1.23e-1"):
            with self.subTest(token=token):
                report = lint_text_numbers(token, ledger)
                self.assertEqual(report["untraced_count"], 0)
                self.assertEqual(report["findings"][0]["claim_id"], "GOOD")
        self.assertEqual(lint_text_numbers("0.999", ledger)["untraced_count"], 1)

    def test_generated_ledger_file_report_rejects_corrupted_display(self) -> None:
        from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger, validate_claim_ledger
        from cumcm_lab.paper_strategy.number_lint import lint_files

        ledger = build_claim_ledger("Q1", {"source_experiment": "EXP-Q1-001",
            "selected_model": "m", "metrics": {"rate": 0.123}}, [])
        self.assertEqual(validate_claim_ledger(ledger), [])
        claim = next(item for item in ledger["claims"] if item.get("number_evidence"))
        claim["number_evidence"][0]["display_value"] = "99.9%"
        with tempfile.TemporaryDirectory(prefix="qimen-number-regression-") as directory:
            project = Path(directory)
            body, abstract = project / "body.md", project / "abstract.md"
            body.write_text("Observed rate: 99.9%", encoding="utf-8")
            abstract.write_text("Observed rate: 0.999", encoding="utf-8")
            output, report = lint_files(project, "Q1", ledger, [body, abstract])
            self.assertEqual(report["untraced_number_count"], 2)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
            self.assertEqual([item["untraced_count"] for item in report["documents"]], [1, 1])

    def test_generated_five_significant_digit_evidence_stays_traceable(self) -> None:
        from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger

        ledger = build_claim_ledger("Q1", {"source_experiment": "EXP-Q1-001",
            "selected_model": "m", "metrics": {"count": 43, "elapsed": 251.238719,
                "negative": -0.1234, "small": 1.23456e-8, "large": 1.23456e8,
                "zero": 0}}, [])
        for claim in ledger["claims"]:
            for item in claim.get("number_evidence", []):
                with self.subTest(source=item["source_value"], display=item["display_value"]):
                    report = lint_text_numbers(item["display_value"], ledger)
                    self.assertEqual(report["untraced_count"], 0)
                    self.assertEqual(report["findings"][0]["claim_id"], claim["claim_id"])


    def test_integer_percent_and_three_significant_digits_are_supported(self) -> None:
        cases = (
            (0.124, "12%", "integer", ("12%", "0.12", "1.2e-1")),
            (-0.124, "-12%", "integer", ("-12%", "-0.12", "-1.2e-1")),
            (0.00123456, "1.23e-3", "three_significant_digits", ("1.23e-3", "0.00123", "0.123%")),
            (-0.00123456, "-1.23e-3", "three_significant_digits", ("-1.23e-3", "-0.00123")),
            (1234.56, "1230", "three_significant_digits", ("1230", "1.23e3")),
            (-1234.56, "-1230", "three_significant_digits", ("-1230", "-1.23e3")),
        )
        for source, display, rule, tokens in cases:
            ledger = {"claims": [{"claim_id": "VALID", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": rule}]}]}
            for token in tokens:
                with self.subTest(source=source, display=display, token=token):
                    report = lint_text_numbers(token, ledger)
                    self.assertEqual(report["untraced_count"], 0)
                    self.assertEqual(report["findings"][0]["claim_id"], "VALID")

    def test_scientific_display_uses_declared_mantissa_decimal_places(self) -> None:
        cases = (
            (1.23456e-6, "1.235e-6", "three_decimals", ("1.235e-6", "0.000001235", "0.0001235%"), "1.236e-6"),
            (-1.23456e-6, "-1.235E-6", "three_decimals", ("-1.235e-6", "-0.000001235"), "-1.236e-6"),
            (1234567, "1.23E+6", "two_decimals", ("1.23e6", "1230000"), "1.24e6"),
            (0.00123456, "1.23e-1%", "two_decimals", ("0.123%", "0.00123"), "0.124%"),
        )
        for source, display, rule, tokens, bad in cases:
            ledger = {"claims": [{"claim_id": "SCI", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": rule}]}]}
            for token in tokens:
                with self.subTest(source=source, display=display, token=token):
                    report = lint_text_numbers(token, ledger)
                    self.assertEqual(report["untraced_count"], 0)
                    self.assertEqual(report["findings"][0]["claim_id"], "SCI")
            self.assertEqual(lint_text_numbers(bad, ledger)["untraced_count"], 1)

    def test_integer_sources_can_use_five_significant_scientific_display(self) -> None:
        for source, display, equivalents in (
            (123456789, "1.2346e8", ("1.2346e8", "123460000")),
            (-123456789, "-1.2346E8", ("-1.2346e8", "-123460000")),
            (12345678900, "1.2346e12%", ("1.2346e12%", "12346000000")),
        ):
            ledger = {"claims": [{"claim_id": "ROUNDED", "number_evidence": [
                {"source_value": source, "display_value": display,
                 "rounding_rule": "five_significant_digits"}]}]}
            for token in equivalents:
                with self.subTest(source=source, display=display, token=token):
                    report = lint_text_numbers(token, ledger)
                    self.assertEqual(report["untraced_count"], 0)
                    self.assertEqual(report["findings"][0]["claim_id"], "ROUNDED")
            self.assertEqual(lint_text_numbers("9.9999e8", ledger)["untraced_count"], 1)

    def test_exact_rule_has_no_rounding_or_float_precision_escape(self) -> None:
        for source, display, accepted, rejected in (
            (1.24, "1.240e0", ("1.24", "124%", "1.240e0"), ("1.23", "1.2400000000000001")),
            (-0.1, "-10%", ("-0.1", "-10%"), ("0.1", "-0.10000000000000001")),
            (0, "0", ("0", "-0", "0e10"), ("1e-50", "-1e-50")),
            (9007199254740993, "9007199254740993", ("9007199254740993",), ("9007199254740992",)),
        ):
            ledger = {"claims": [{"claim_id": "EXACT", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": "exact"}]}]}
            for token in accepted:
                with self.subTest(source=source, token=token, expected="traced"):
                    self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 0)
            for token in rejected:
                with self.subTest(source=source, token=token, expected="untraced"):
                    self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 1)
        inconsistent = {"claims": [{"claim_id": "BAD", "number_evidence": [
            {"source_value": 1.24, "display_value": "1.2", "rounding_rule": "exact"}]}]}
        for token in ("1.2", "1.23", "1.24"):
            with self.subTest(inconsistent_display=token):
                self.assertEqual(lint_text_numbers(token, inconsistent)["untraced_count"], 1)

    def test_half_unit_boundaries_and_zero_use_the_display_units(self) -> None:
        cases = (
            (0.12, "12%", "integer", ("11.5%", "12.5%"), ("11.499999%", "12.500001%")),
            (-0.12, "-12%", "integer", ("-12.5%", "-11.5%"), ("-12.500001%", "-11.499999%")),
            (2, "2", "integer", ("1.5", "2.5"), ("1.499999", "2.500001")),
            (-2, "-2", "integer", ("-2.5", "-1.5"), ("-2.500001", "-1.499999")),
            (1240, "1.24e3", "three_significant_digits", ("1235", "1245"), ("1234.999", "1245.001")),
            (-1240, "-1.24e3", "three_significant_digits", ("-1245", "-1235"), ("-1245.001", "-1234.999")),
            (0, "0", "integer", ("-0.5", "0.5"), ("-0.500001", "0.500001")),
            (0, "0.00", "two_decimals", ("0", "-0", "0.0049", "-0.0049"), ("0.0051", "-0.0051")),
        )
        for source, display, rule, accepted, rejected in cases:
            ledger = {"claims": [{"claim_id": "BOUNDARY", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": rule}]}]}
            for token in accepted:
                with self.subTest(source=source, display=display, token=token, expected="traced"):
                    self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 0)
            for token in rejected:
                with self.subTest(source=source, display=display, token=token, expected="untraced"):
                    self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 1)

    def test_source_and_candidate_must_render_to_the_registered_value(self) -> None:
        # Exactly representable ties use the existing format engine's even result.
        for source, bad_display, rule in (
            (2.5, "3", "integer"), (-2.5, "-3", "integer"),
            (0.125, "13%", "integer"), (-0.125, "-13%", "integer"),
            (1250, "1.3e3", "two_significant_digits"),
            (-1250, "-1.3e3", "two_significant_digits"),
        ):
            ledger = {"claims": [{"claim_id": "BAD", "number_evidence": [
                {"source_value": source, "display_value": bad_display, "rounding_rule": rule}]}]}
            with self.subTest(source=source, display=bad_display):
                self.assertEqual(lint_text_numbers(bad_display, ledger)["untraced_count"], 1)
        for source, display, wrong_token in ((0.125, "12%", "13%"), (-0.125, "-12%", "-13%")):
            ledger = {"claims": [{"claim_id": "VALID", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": "integer"}]}]}
            self.assertEqual(lint_text_numbers(display, ledger)["untraced_count"], 0)
            self.assertEqual(lint_text_numbers(wrong_token, ledger)["untraced_count"], 1)

    def test_omitted_rule_uses_literal_decimal_and_exponent_precision(self) -> None:
        # Keep the pre-existing hand-built ledger interface without inventing metadata.
        for source, display, good, bad in (
            (0.124, "12%", "0.12", "13%"),
            (0.00123456, "1.23E-3", "0.00123", "1.24e-3"),
            (1.23456, "1.235", "1.235", "1.236"),
        ):
            ledger = {"claims": [{"claim_id": "LITERAL", "number_evidence": [
                {"source_value": source, "display_value": display}]}]}
            with self.subTest(source=source, display=display):
                self.assertEqual(lint_text_numbers(good, ledger)["untraced_count"], 0)
                self.assertEqual(lint_text_numbers(bad, ledger)["untraced_count"], 1)


    def test_extreme_exponents_are_untraced_without_decimal_context_failure(self) -> None:
        for source, display, rule in ((0.123, "12.3%", "one_decimal"), (0, "0", "exact")):
            ledger = {"claims": [{"claim_id": "NORMAL", "number_evidence": [
                {"source_value": source, "display_value": display, "rounding_rule": rule}]}]}
            for token in ("1e1000000", "-1e1000000", "1e-1000000", "-1e-1000000"):
                with self.subTest(source=source, token=token):
                    self.assertEqual(lint_text_numbers(token, ledger)["untraced_count"], 1)

    def test_source_number_ledger_skips_modeling_strategy_and_supports_scientific_notation(self) -> None:
        from cumcm_lab.paper_strategy.abstract_narrative import _number_options
        from cumcm_lab.paper_strategy.number_lint import extract_numbers, source_number_ledger
        pack = {
            "title": "\u6d4b\u8bd5\u9898\u76ee",
            "modeling_strategy": {
                "question_count": 4,
                "questions": [{"question_id": "Q1", "match_score": 7, "prose_Moves": "\u572895%\u4fe1\u5ea6\u4e0b\u62d2\u653610%"}],
                "data_regime_notes": ["\u96f6\u503c\u5360\u6bd4 50.0% >= 20%"],
            },
            "include_ablation_table": True,
            "experiment_records": [
                {"experiment_id": "EXP_Q1_BASE", "role": "baseline", "status": "NOT_RUN", "result": None, "dataset_id": "D1", "split_id": "S1", "metric_name": "cost"},
            ],
        }
        ledger = source_number_ledger(pack)
        self.assertEqual(lint_text_numbers("95%", ledger)["untraced_count"], 1)
        self.assertEqual(lint_text_numbers("50.0%", ledger)["untraced_count"], 1)
        self.assertEqual(extract_numbers("1.5e-4"), [("1.5e-4", 0)])
        unit = {
            "fact_id": "F1",
            "text": "\u8bef\u5dee\u964d\u81f3 1.5e-4",
            "number_evidence": [{"source_value": "N/A", "display_value": "\u5f85\u8fd0\u884c"}],
        }
        opts = _number_options(unit)
        self.assertIn("0.00015", opts)

    def test_source_number_ledger_blocks_not_run_records_and_bound_traces(self) -> None:
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger, traced_numbers

        pack = {
            "experiment_records": [
                {
                    "experiment_id": "EXP_NR",
                    "claim_id": "C_NR",
                    "role": "candidate",
                    "result": 42.5,
                    "max_violation": 0.125,
                    "status": "NOT_RUN",
                }
            ],
            "idea_argument_trace": [
                {
                    "idea_id": "I_NR",
                    "claim_id": "C_NR",
                    "adoption_status": "ADOPTED_CORE",
                    "claim": "误差降至 42.5",
                    "experiment_id": "EXP_NR",
                    "result": 42.5,
                    "number_evidence": [{"source_path": "result", "source_value": 99.75, "display_value": "99.75", "rounding_rule": "exact"}],
                }
            ],
            "questions": [
                {
                    "question_id": "Q1",
                    "status": "NOT_RUN",
                    "conclusion": "未运行结论 77.25",
                    "key_metrics": {"score": 77.25},
                }
            ],
        }
        ledger = source_number_ledger(pack)
        tokens = {str(entry.get("display_value")) for entry in traced_numbers(ledger)}
        self.assertEqual(tokens & {"42.5", "0.125", "77.25", "99.75"}, set())
        report = lint_text_numbers("本研究将误差降至 42.5，违约度 0.125，得分 77.25，证据 99.75。", ledger)
        self.assertEqual(report["untraced_count"], 4)

    def test_structural_markdown_and_latex_numbers_are_not_flagged_as_untraced(self) -> None:
        ledger = {
            "claims": [
                {
                    "claim_id": "C_MAIN",
                    "number_evidence": [
                        {"source_value": 12456.78, "display_value": "12456.78", "rounding_rule": "two_decimals"}
                    ],
                }
            ]
        }
        doc = (
            "## 3.1.1 模型的建立与求解\n"
            "1. 第一步：参见表 1、图 2 与式 (8)，针对问题 1(b) 的阶段 2 算法 1 进行求解，"
            "总目标值为 12456.78（见 `\\ref{tab:1}` 与 `\\eqref{eq:8}`、`\\cite{ref1}`）。\n"
            "(8)\n\n"
            "```python\n"
            "SEED = 2022058\n"
            "MAX_ITER = 9999\n"
            "```\n\n"
            "## 参考文献\n"
            "[1] Kuhn H W. The Hungarian Method for the Assignment Problem. Naval Research Logistics Quarterly, 1955, 2(1-2): 83-97.\n"
        )
        report = lint_text_numbers(doc, ledger)
        self.assertEqual(report["untraced_count"], 0, report["findings"])
        self.assertEqual(report["traced_count"], 1)
        self.assertEqual(report["findings"][0]["token"], "12456.78")

        from cumcm_lab.paper_strategy.number_lint import extract_numbers
        zero_ledger = {
            "claims": [
                {
                    "claim_id": "ZERO",
                    "number_evidence": [
                        {"source_value": 0, "display_value": "0", "rounding_rule": "exact", "unit": "min"}
                    ],
                }
            ]
        }
        for txt, expected_tok in (
            ("该加工阶段120 min内完成。", "120"),
            ("该加工阶段20 min内完成。", "20"),
            ("该加工阶段2 min内完成。", "2"),
            ("表 1 100 次重复实验的统计结果", "100"),
            ("如图 1\n\n120 是本次实验的耗时。", "120"),
        ):
            with self.subTest(text=txt):
                self.assertEqual([tok for tok, _ in extract_numbers(txt)], [expected_tok])
                res = lint_text_numbers(txt, zero_ledger)
                self.assertEqual(res["traced_count"], 0)
                self.assertEqual(res["untraced_count"], 1)

        from cumcm_lab.paper_strategy.revision_audit import audit_revision
        for old_txt, new_txt in (
            ("表 1 100 次重复实验的统计结果", "表 1 200 次重复实验的统计结果"),
            ("如图 1\n\n120 是本次实验的耗时。", "如图 1\n\n900 是本次实验的耗时。"),
        ):
            with self.subTest(old=old_txt, new=new_txt):
                rev = audit_revision(old_txt, new_txt, locked_limitations=[], locked_author_views=[])
                self.assertFalse(rev.accepted)

        numbered_ref_doc = (
            "## 6. 结论\n总目标值为 12456.78。\n\n"
            "~~~python\nMAX_ITER = 9999\n~~~\n\n"
            "## 七、参考文献\n[1] Wang L. Scheduling[J]. EJOR, 2023, 305(2): 412-428.\n"
        )
        numbered_report = lint_text_numbers(numbered_ref_doc, ledger)
        self.assertEqual(numbered_report["untraced_count"], 0, numbered_report["findings"])
        self.assertEqual(numbered_report["traced_count"], 1)

    def test_multidot_identifiers_spaced_structural_refs_and_relative_lint_files(self) -> None:
        from cumcm_lab.paper_strategy.number_lint import extract_numbers, lint_files

        ledger = {
            "claims": [
                {
                    "claim_id": "C_MAIN",
                    "number_evidence": [
                        {"source_value": 0.95, "display_value": "0.95", "rounding_rule": "two_decimals"}
                    ],
                }
            ]
        }
        prose = (
            "参见第 2.1.1 节、第 3 章、图 1 与表 2；在 Python 3.11.5 与 v1.2.3 环境下，"
            "章节 2.1.1 的模型得分为 0.95。"
        )
        self.assertEqual([tok for tok, _ in extract_numbers(prose)], ["0.95"])
        report = lint_text_numbers(prose, ledger)
        self.assertEqual(report["untraced_count"], 0, report["findings"])
        self.assertEqual(report["traced_count"], 1)

        with tempfile.TemporaryDirectory(prefix="qimen-number-relpath-") as directory:
            project = Path(directory) / "proj"
            (project / "paper").mkdir(parents=True)
            (project / "paper" / "draft.md").write_text(prose, encoding="utf-8")
            output, file_report = lint_files(project, "Q1", ledger, [Path("paper/draft.md")])
            self.assertTrue(output.is_file())
            self.assertEqual(file_report["untraced_number_count"], 0)
            self.assertEqual(file_report["documents"][0]["path"], "paper/draft.md")

    def test_canonical_metrics_bilingual_bindings_and_proprietary_metric_swap_mismatch(self) -> None:
        from cumcm_lab.paper_strategy.number_lint import _canonical_metric, labeled_numbers, source_number_ledger

        expected_map = {
            "准确率": "accuracy",
            "正确率": "accuracy",
            "training set accuracy": "accuracy",
            "精确率": "precision",
            "查准率": "precision",
            "Precision": "precision",
            "召回率": "recall",
            "查全率": "recall",
            "Recall": "recall",
            "F1-score": "f1",
            "F1值": "f1",
            "Macro-F1": "macro_f1",
            "宏平均F1": "macro_f1",
            "ROC-AUC": "roc_auc",
            "均方根误差": "rmse",
            "out-of-sample RMSE": "rmse",
            "平均绝对误差": "mae",
            "平均绝对百分比误差": "mape",
            "均方误差": "mse",
            "决定系数": "r2",
            "R^2": "r2",
        }
        for raw_metric, canon in expected_map.items():
            with self.subTest(raw_metric=raw_metric):
                self.assertEqual(_canonical_metric(raw_metric), canon)
        # Generic Chinese '预测精度' must NOT be conflated with binary classification accuracy
        self.assertNotEqual(_canonical_metric("预测精度"), "accuracy")

        en_labels = list(labeled_numbers("Model A achieved an accuracy of 82.4%.").values())
        self.assertEqual(len(en_labels), 1)
        self.assertEqual(en_labels[0][0], "model a")
        self.assertEqual(_canonical_metric(en_labels[0][1]), "accuracy")

        zh_labels = list(labeled_numbers("在测试集上，模型甲取得了 82.4% 的召回率。").values())
        self.assertEqual(len(zh_labels), 1)
        self.assertEqual(zh_labels[0][0], "模型甲")
        self.assertEqual(_canonical_metric(zh_labels[0][1]), "recall")

        ledger = source_number_ledger(
            {
                "experiment_records": [
                    {"model_name": "Model A", "primary_metric": "accuracy", "metric_value": 0.824},
                    {"model_name": "模型甲", "primary_metric": "准确率", "metric_value": 0.824},
                ]
            }
        )
        ok_en = lint_text_numbers("Model A achieved an accuracy of 82.4%.", ledger)
        self.assertEqual(ok_en["untraced_count"], 0, ok_en)
        self.assertEqual(ok_en["verification_scope"], "entity_value")

        bad_en = lint_text_numbers("Model A achieved a recall of 82.4%.", ledger)
        self.assertEqual(bad_en["untraced_count"], 1, bad_en)
        self.assertEqual(bad_en["findings"][0]["status"], "ENTITY_VALUE_MISMATCH")

        bad_zh = lint_text_numbers("模型甲的召回率为 82.4%。", ledger)
        self.assertEqual(bad_zh["untraced_count"], 1, bad_zh)
        self.assertEqual(bad_zh["findings"][0]["status"], "ENTITY_VALUE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
