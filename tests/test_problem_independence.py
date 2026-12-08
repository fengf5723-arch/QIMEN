"""Phase 6.2: paper-agent core must not require B-task identity."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_agent.longform import assemble_longform, build_longform
from cumcm_lab.paper_agent.longform_generic import _eq_registry
from cumcm_lab.paper_agent.pipeline import build_paper
from cumcm_lab.paper_agent.project_pack import is_b_task_pack, normalize_pack


ROOT = Path(__file__).resolve().parents[1]


class PackSchemaTests(unittest.TestCase):
    def test_generic_pack_is_not_b_task(self) -> None:
        pack = normalize_pack({"problem_type": "synthetic-eval", "user_insight": "用基线先做"}, base=Path("."))
        self.assertFalse(is_b_task_pack(pack))

    def test_empty_pack_is_unknown_and_explicit_b_keeps_compat(self) -> None:
        self.assertFalse(is_b_task_pack({}))
        self.assertTrue(is_b_task_pack({"problem_type":"cumcm-2026-b"}))
        self.assertTrue(is_b_task_pack({"problem_type": "cumcm-2026-b"}))


class GenericLongformTests(unittest.TestCase):
    def test_generic_paper_omits_b_task_constants(self) -> None:
        pack = normalize_pack(
            {
                "problem_type": "synthetic-eval",
                "title": "合成评价题",
                "contest": "测试竞赛",
                "user_insight": "先做可检查的等权基线，再谈加权。",
                "problem_facts": {
                    "objects": ["方案"],
                    "variables": ["得分"],
                    "constraints": ["不编造问卷"],
                    "objectives": ["排序"],
                    "assumptions": ["指标方向已知"],
                },
                "formalization": {
                    "mathematical_translation": "把方案得分写成加权和，等权为基线。",
                    "structural_claim": "等权基线先于加权。",
                    "delta_from_baseline": "不默认熵权。",
                    "symbols": [{"symbol": "G", "meaning": "方案集"}],
                    "algorithm_steps": ["等权", "加权", "对照"],
                    "assumptions": ["指标方向已知"],
                },
                "equations": [{"id": "eq:score", "latex": r"s_i=\sum w_j x_{ij}", "symbols": ["G"]}],
                "numbers": {"domain": "synthetic-eval", "title": "合成评价题", "headline": ["等权基线已计算"]},
            },
            base=Path("."),
        )
        registry = _eq_registry(pack)
        sections = build_longform(
            insight={"raw_user_insight": pack["user_insight"]},
            formal=pack["formalization"],
            numbers=pack["numbers"],
            equations=registry,
            pack=pack,
        )
        markdown = assemble_longform(sections, figures=[], pack=pack)
        self.assertIn("等权基线", markdown)
        self.assertIn("先做可检查的等权基线", sections["original_insight"])
        self.assertNotIn("1123", markdown)
        self.assertNotIn("干扰源", markdown)
        self.assertIsNone(re.search(r"[A-Za-z]:[/\\]+Users[/\\]+", markdown))
        # Sparse input must not be padded with unrelated scientific assertions.
        self.assertIn("未提供独立核验的推导", markdown)
        self.assertTrue(__import__("json").loads(sections["_content_provenance"]))


class LeakageScanTests(unittest.TestCase):
    def test_core_has_no_personal_paths(self) -> None:
        root = ROOT / "src" / "cumcm_lab" / "paper_agent"
        leaked = []
        for path in root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"[A-Za-z]:[/\\]+Users[/\\]+", text) or "ChatGPT\\B题" in text or "Documents\\ChatGPT" in text:
                leaked.append(path.as_posix())
        self.assertEqual(leaked, [])


class GenericPipelineTests(unittest.TestCase):
    def test_build_paper_from_pack_without_b_index(self) -> None:
        project = Path(tempfile.mkdtemp(prefix="qimen-generic-"))
        from tests.test_paper_fidelity_closeout import fixture
        pack, _ = fixture()
        result = build_paper(
            project=project,
            insight_text=pack["user_insight"],
            approvals={"delivery.staging": "phase62-experiment-copy"},
            run_id="generic1",
            pack=pack,
        )
        self.assertEqual(result["state"], "COMPLETED", result)
        review = __import__("json").loads((Path(result["run_dir"]) / "reviews/review.json").read_text(encoding="utf-8"))
        self.assertTrue(review["passed"], review)
        self.assertTrue(review["ARGUMENT_READY"])
        self.assertTrue((Path(result["run_dir"]) / "final/MANIFEST.json").exists())
        markdown = (Path(result["run_dir"]) / "paper" / "candidate.md").read_text(encoding="utf-8")
        self.assertIn("等权排序", markdown)
        original = Path(result["run_dir"]) / "inputs/user_insight/original.txt"
        self.assertEqual(original.read_text(encoding="utf-8").strip(), pack["user_insight"])
        self.assertNotIn("干扰源搜索、定位与清除", markdown)
        self.assertTrue((Path(result["run_dir"]) / "inputs" / "project-pack.json").is_file())


if __name__ == "__main__":
    unittest.main()
