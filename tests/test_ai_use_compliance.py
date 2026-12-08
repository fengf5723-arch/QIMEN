from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.ai_use_compliance import generate_ai_use_delivery


class AiUseComplianceTests(unittest.TestCase):
    def _project(self, root: Path) -> tuple[Path, dict]:
        project = root / "project"
        (project / "compliance").mkdir(parents=True)
        (project / "compliance" / "ai-assistance-log.md").write_text(
            "# AI辅助记录\n\n"
            "| 时间 | 工具 | 阶段 | 用途 | 原始输出 | 采纳内容 | 人工修改 | 人工确认 |\n"
            "|---|---|---|---|---|---|---|---|\n"
            "| t | Codex | 建模形式化 | 形式化作者直觉 | raw | 公式定义 | 作者修改符号 | confirmed |\n"
            "| t | Codex | 备选探索 | 尝试路线 | raw | None; not adopted | 无 | no |\n",
            encoding="utf-8",
        )
        ledger = {"claims": [{
            "claim_id": "Q1-INSIGHT-I1", "verification_status": "verified",
            "source_experiment": "EXP-1",
            "source_artifact": "analysis/math-intuition/Q1/I1.json",
            "human_reasoning_entry": "H5-1",
        }]}
        insight = project / "analysis" / "math-intuition" / "Q1" / "I1.json"
        insight.parent.mkdir(parents=True)
        insight.write_text(json.dumps({
            "insight_id": "I1", "raw_user_insight": "作者原话",
            "mathematical_translation": "形式化表达",
            "provenance": {
                "origin": "USER_ORIGINATED",
                "formalization": "AGENT_FORMALIZED_USER_INSIGHT",
                "final_selection": "USER_FINAL_JUDGMENT",
            },
        }, ensure_ascii=False), encoding="utf-8")
        return project, ledger

    def test_unconfirmed_generates_review_but_does_not_modify_paper(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, ledger = self._project(Path(temporary))
            paper = project / "paper.md"
            paper.write_text("# 正文\n\n## 参考文献\n", encoding="utf-8")
            outputs, status = generate_ai_use_delivery(
                project=project, ledger=ledger, output_dir=project / "delivery",
                paper_path=paper, create_confirmation_template=True,
            )
            self.assertEqual(status, "HUMAN_CONFIRMATION_REQUIRED")
            self.assertNotIn("人工智能工具使用声明", paper.read_text(encoding="utf-8"))
            self.assertTrue((project / "human" / "ai-use-confirmation.json").is_file())
            self.assertEqual(len(outputs), 2)

    def test_confirmed_selection_inserts_statement_after_references_and_before_appendix(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, ledger = self._project(Path(temporary))
            output = project / "delivery"
            generate_ai_use_delivery(project=project, ledger=ledger, output_dir=output, create_confirmation_template=True)
            review = json.loads((output / "ai-use-review.json").read_text(encoding="utf-8"))
            use_id = review["candidate_uses"][0]["use_id"]
            (project / "human" / "ai-use-confirmation.json").write_text(json.dumps({
                "confirmation_version": 1, "confirmed": True,
                "confirmed_by": "author", "confirmed_at": "2026-09-08T00:00:00+08:00",
                "included_use_ids": [use_id],
            }), encoding="utf-8")
            paper = project / "paper.md"
            paper.write_text(
                "# 正文\n\n## 人工智能工具使用声明\n\n旧声明占位。\n\n## 参考文献\n[1] 文献条目\n\n## 附录\n```python\n# script\nx = 1\n```\n",
                encoding="utf-8",
            )
            outputs, status = generate_ai_use_delivery(project=project, ledger=ledger, output_dir=output, paper_path=paper)
            rendered = paper.read_text(encoding="utf-8")
            self.assertEqual(status, "HUMAN_CONFIRMED")
            self.assertEqual(rendered.count("人工智能工具使用声明"), 1)
            self.assertNotIn("旧声明占位", rendered)
            self.assertGreater(rendered.index("人工智能工具使用声明"), rendered.index("[1] 文献条目"))
            self.assertLess(rendered.index("人工智能工具使用声明"), rendered.index("## 附录"))
            self.assertIn("USER_ORIGINATED", (output / "人工智能工具使用详情.md").read_text(encoding="utf-8"))
            self.assertEqual(len(outputs), 4)

    def test_confirmed_empty_selection_emits_official_unused_statement_at_eof_without_appendix(self) -> None:
        from cumcm_lab import paper_check as pc
        from cumcm_lab.paper_agent.typeset_formal import write_cumcm_tex

        with tempfile.TemporaryDirectory() as temporary:
            project, ledger = self._project(Path(temporary))
            output = project / "delivery"
            (project / "human").mkdir(parents=True, exist_ok=True)
            (project / "human" / "ai-use-confirmation.json").write_text(json.dumps({
                "confirmation_version": 1, "confirmed": True,
                "confirmed_by": "author", "confirmed_at": "2026-09-08T00:00:00+08:00",
                "included_use_ids": [],
            }), encoding="utf-8")
            paper = project / "paper" / "candidate.md"
            paper.parent.mkdir(parents=True, exist_ok=True)
            paper.write_text(
                "## 摘要\n本文构建模型。\n\n## 参考文献\n[1] 文献条目\n",
                encoding="utf-8",
            )
            _, status = generate_ai_use_delivery(project=project, ledger=ledger, output_dir=output, paper_path=paper)
            rendered = paper.read_text(encoding="utf-8")
            self.assertEqual(status, "HUMAN_CONFIRMED")
            self.assertIn("本参赛队未使用任何AI工具。", rendered)
            self.assertGreater(rendered.index("人工智能工具使用声明"), rendered.index("[1] 文献条目"))
            tex_path = write_cumcm_tex(project, {"_section_contract": "{}"}, {"equations": []}, title="合规测试")
            errors, warnings = pc.check_ai_declaration(tex_path.read_text(encoding="utf-8"))
            self.assertEqual(errors, [])
            self.assertEqual(warnings, [])

    def test_unknown_confirmed_identity_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, ledger = self._project(Path(temporary))
            confirmation = project / "human" / "ai-use-confirmation.json"
            confirmation.parent.mkdir(parents=True)
            confirmation.write_text(json.dumps({
                "confirmation_version": 1, "confirmed": True,
                "confirmed_by": "unknown", "confirmed_at": "2026-09-08",
                "included_use_ids": [],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "confirmed_by"):
                generate_ai_use_delivery(
                    project=project, ledger=ledger, output_dir=project / "delivery"
                )


if __name__ == "__main__":
    unittest.main()
