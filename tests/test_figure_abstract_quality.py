"""Figure data consistency, abstract fact sheet, and incremental number sync."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.figures.caption import build_caption
from cumcm_lab.figures.consistency import (
    FigureConsistencyError,
    audit_formal_figure,
    check_claim_against_data,
)
from cumcm_lab.figures.export import export_figure
from cumcm_lab.figures.rendering_fixture import FIXTURES as DEMO_FIXTURES
from cumcm_lab.figures.rendering_fixture import render_fixture_pack, write_fixture_docx_pdf
from cumcm_lab.figures.style import PNG_DPI_PREVIEW, rc_params
from cumcm_lab.figures.templates import render_template
from cumcm_lab.paper_agent.figures import render_figures
from cumcm_lab.paper_strategy.abstract_factsheet import (
    build_abstract_fact_sheet,
    check_abstract_against_fact_sheet,
    compose_abstract,
    reviewer_polish_abstract,
)
from cumcm_lab.paper_strategy.language_lint import lint_language
from cumcm_lab.paper_strategy.number_lint import lint_text_numbers


class PurposeAndConsistencyTests(unittest.TestCase):
    def test_generic_purpose_is_rejected(self) -> None:
        with self.assertRaises(FigureConsistencyError):
            audit_formal_figure(purpose="画一个轨迹图。", values=[1.0, 2.0], caption="图1 轨迹")

    def test_caption_number_must_match_series(self) -> None:
        with self.assertRaises(FigureConsistencyError):
            audit_formal_figure(
                purpose="展示覆盖半径增大后最坏距离下降",
                values=[900.0, 950.0, 999.0],
                caption="图2 最坏距离为 250.9 m",
            )

    def test_claim_conflict_blocks(self) -> None:
        with self.assertRaises(FigureConsistencyError):
            check_claim_against_data(251.239, 250.9)

    def test_not_run_cannot_enter_formal_figure(self) -> None:
        with self.assertRaises(FigureConsistencyError):
            audit_formal_figure(
                purpose="展示尚未运行的对照实验时间",
                values=[1.0],
                caption="图3 时间为 1.000 s",
                source_status="DESIGNED_NOT_RUN",
            )


class AbstractFactSheetTests(unittest.TestCase):
    def test_numbers_come_from_sheet_and_skip_not_run(self) -> None:
        sheet = build_abstract_fact_sheet(
            problem="干扰源搜索与清除",
            core_methods="骨架覆盖与清除证书",
            questions={
                "Q1": {"method": "独立几何核验", "result": 207, "result_source": "Q1_FORMAL", "status": "formal"},
                "Q3": {
                    "method": "离线18场景",
                    "result": 292.4177929767803,
                    "result_source": "Q3_FORMAL_RESULT",
                    "status": "formal",
                },
                "QX": {"method": "未跑对照", "result": 12.3, "result_source": "planned", "status": "DESIGNED_NOT_RUN"},
            },
            key_innovations=["候选点压缩为覆盖边界"],
            key_metrics={"q3": 292.4177929767803},
            validated_strengths=["覆盖在 a=1123 m 成立"],
            limitations=["练习/离线口径，非正式竞赛成绩"],
            forbidden_claims=["全局最优"],
            metric_sources={"q3": "Q3_FORMAL_RESULT"},
            innovation_confirmed=True,
        )
        text = compose_abstract(sheet, digits=3)
        self.assertIn("207", text)
        self.assertIn("292.418", text)
        self.assertNotIn("12.3", text)
        self.assertNotIn("首先", text)
        self.assertNotIn("确认创新", text)
        report = check_abstract_against_fact_sheet(text, sheet)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["quality"]["status"], "PARTIAL")
        self.assertEqual(report["source_status"], "INPUT_ONLY_NOT_INDEPENDENTLY_VERIFIED")

    def test_reviewer_cannot_change_digits(self) -> None:
        sheet = build_abstract_fact_sheet(
            problem="定位",
            core_methods="几何可行集",
            questions={"Q1": {"method": "核验", "result": 207, "result_source": "Q1", "status": "formal"}},
            key_innovations=[],
            key_metrics={"n": 207},
            validated_strengths=[],
            limitations=["有限样本"],
            forbidden_claims=[],
        )
        draft = compose_abstract(sheet)
        with self.assertRaises(ValueError):
            reviewer_polish_abstract(draft.replace("207", "208"), sheet)
        polished = reviewer_polish_abstract(draft + "效果良好", sheet)
        self.assertIn("207", polished)
        self.assertNotIn("效果良好", polished)

    def test_empty_praise_is_linted(self) -> None:
        findings = lint_language("该方法性能优异，具有较好推广价值。")
        codes = {item["code"] for item in findings}
        self.assertIn("EMPTY_PRAISE", codes)

    def test_untraced_abstract_number_fails_ledger_lint(self) -> None:
        ledger = {
            "claims": [
                {
                    "claim_id": "Q1-N",
                    "source_experiment": "EXP-Q1-001",
                    "number_evidence": [{"display_value": "207", "source_value": 207}],
                }
            ]
        }
        report = lint_text_numbers("摘要结果为 207。", ledger)
        self.assertEqual(report["number_count"], 1)
        self.assertEqual(report["traced_count"], 1)
        self.assertEqual(report["untraced_count"], 0)
        self.assertEqual(
            [(item["token"], item["status"], item["claim_id"]) for item in report["findings"]],
            [("207", "traced", "Q1-N")],
        )
        leaked = lint_text_numbers("摘要结果为 999。", ledger)
        self.assertEqual(leaked["number_count"], 1)
        self.assertEqual(leaked["traced_count"], 0)
        self.assertEqual(leaked["untraced_count"], 1)
        self.assertEqual(
            [(item["token"], item["status"], item["claim_id"]) for item in leaked["findings"]],
            [("999", "UNTRACED_NUMBER", None)],
        )
        mixed = lint_text_numbers("已登记 207，未登记 999。", ledger)
        self.assertEqual((mixed["number_count"], mixed["traced_count"], mixed["untraced_count"]), (2, 1, 1))
        self.assertEqual(
            [(item["token"], item["status"], item["claim_id"]) for item in mixed["findings"]],
            [("207", "traced", "Q1-N"), ("999", "UNTRACED_NUMBER", None)],
        )


class NotRunGateTests(unittest.TestCase):
    def test_paper_agent_skips_not_run_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            produced = render_figures(Path(directory), {"status": "DESIGNED_NOT_RUN", "q1_cases": 207})
            self.assertEqual(produced, [])


class ThemeAndExportTests(unittest.TestCase):
    def test_theme_uses_serif_times_stack(self) -> None:
        params = rc_params("competition_double_column")
        self.assertIn("Times New Roman", params["font.family"])
        self.assertIn("Times New Roman", params["font.serif"])

    def test_repeat_render_is_stable(self) -> None:
        data = DEMO_FIXTURES["bar-chart"]
        fig1 = render_template("bar-chart", data, "single_column")
        fig2 = render_template("bar-chart", data, "single_column")
        y1 = [bar.get_height() for bar in fig1.axes[0].patches]
        y2 = [bar.get_height() for bar in fig2.axes[0].patches]
        self.assertEqual(y1, y2)

    def test_export_svg_pdf_png(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            figure = render_template("bar-chart", DEMO_FIXTURES["bar-chart"], "single_column")
            manifest = export_figure(figure, Path(directory) / "bar", profile="single_column", png_dpi=PNG_DPI_PREVIEW)
            formats = {item["format"] for item in manifest["outputs"]}
            self.assertEqual({"svg", "pdf", "png"}, formats)

    def test_fixture_pack_is_marked_synthetic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report = render_fixture_pack(Path(directory) / "pack")
            self.assertTrue(report["synthetic"])
            self.assertGreaterEqual(report["n"], 6)
            payload = json.loads((Path(directory) / "pack" / "INDEX.json").read_text(encoding="utf-8"))
            self.assertTrue(payload["synthetic"])


class CaptionBuilderTests(unittest.TestCase):
    def test_caption_is_more_than_a_title(self) -> None:
        caption = build_caption(
            figure_id="图5",
            purpose="展示随着观测增加可行域缩小，并在清除证书非空后停止测向",
            xlabel="观测次数",
            ylabel="可行域面积 / m^2",
            series=["baseline", "proposed"],
            comparison="与均匀网格对照",
            trend="提出方法更早触发停止",
            units="m^2",
            numbers={"stop_at": 12},
            limitations="仅在已登记场景成立",
        )
        self.assertIn("可行域", caption["text"])
        self.assertIn("观测次数", caption["text"])
        self.assertIn("stop_at=12.000", caption["text"])
        self.assertGreater(len(caption["text"]), 40)


class DocxPdfFixtureTests(unittest.TestCase):
    def test_png_enters_docx_and_pdf_renders(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pack = root / "pack"
            render_fixture_pack(pack)
            pngs = list(pack.glob("*.png"))
            self.assertTrue(pngs)
            figures = [{"id": "fig_demo", "path": pngs[0], "caption": "图1 夹具图（synthetic/demo）"}]
            (root / "paper").mkdir()
            (root / "paper" / "body.md").write_text("见图 fig_demo。中文 English 12.0 −α_1。", encoding="utf-8")
            result = write_fixture_docx_pdf(root, "见图 fig_demo。中文 English 12.0。", figures)
            self.assertEqual(result["docx"].get("status"), "SUCCESS")
            self.assertTrue(Path(result["docx"]["path"]).is_file())
            self.assertEqual(result["pdf"].get("status"), "SUCCESS")
            svg = list(pack.glob("*.svg"))
            self.assertTrue(svg)
            self.assertIn("<svg", svg[0].read_text(encoding="utf-8")[:200].lower())


if __name__ == "__main__":
    unittest.main()
