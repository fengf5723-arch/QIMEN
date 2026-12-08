"""Read-only competition-library helpers: structure retrieval and the review checklist."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(relative: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


FINDER = load("scripts/find_similar_problems.py", "find_similar_problems_test")
PITFALLS = load(".agents/skills/qimen-review/scripts/build_pitfalls_checklist.py", "pitfalls_test")
CARDS = load("scripts/show_experience_cards.py", "experience_cards_test")

PROBLEMS = [
    {"problem_id": "CUMCM-2020-B", "competition_id": "CUMCM", "year": 2020, "title": "调度题",
     "task_types": ["optimization", "scheduling"], "math_structures": ["combinatorial"],
     "objective_forms": ["minimize_cost"], "constraints": ["capacity"], "decision_units": ["schedule"],
     "record_basis": "derived", "source_url": "https://example.invalid/b"},
    {"problem_id": "CUMCM-2021-C", "competition_id": "CUMCM", "year": 2021, "title": "预测题",
     "task_types": ["prediction"], "math_structures": ["time_series"], "objective_forms": [],
     "constraints": [], "decision_units": ["none"], "record_basis": "official_page"},
    {"problem_id": "MCM-2022-A", "competition_id": "MCM/ICM", "year": 2022, "title": "Scheduling",
     "task_types": ["scheduling"], "math_structures": ["combinatorial", "network_graph"],
     "objective_forms": ["minimize_time"], "constraints": ["precedence"], "decision_units": ["schedule"],
     "record_basis": "problem_text"},
]


def write_library(root: Path, *, poison_cases: bool) -> None:
    with (root / "problems.jsonl").open("w", encoding="utf-8") as handle:
        for record in PROBLEMS:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    if poison_cases:
        # Retrieval must never open these files; invalid JSON proves it.
        (root / "cases.jsonl").write_text("{not json", encoding="utf-8")
        (root / "papers.jsonl").write_text("{not json", encoding="utf-8")


class SimilarProblemTests(unittest.TestCase):
    def run_cli(self, *args: str) -> tuple[int, str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            code = FINDER.main(list(args))
        return code, buffer.getvalue()

    def test_uses_only_problems_and_ranks_by_structure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            write_library(Path(temp), poison_cases=True)
            code, out = self.run_cli("--library", temp, "--task-types", "scheduling", "optimization",
                                     "--math-structures", "combinatorial", "--json")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            ids = [item["problem_id"] for item in payload["results"]]
            self.assertEqual(ids[0], "CUMCM-2020-B")
            self.assertNotIn("CUMCM-2021-C", ids)
            self.assertEqual(payload["results"][0]["structure_label"], FINDER.DERIVED_LABEL)
            self.assertEqual(payload["fields_used"], list(FINDER.FIELD_WEIGHTS))

    def test_like_filter_and_env_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            nested = Path(temp) / "lib"
            nested.mkdir()
            write_library(nested, poison_cases=True)
            with mock.patch.dict(os.environ, {FINDER.ENV_VAR: temp}):
                code, out = self.run_cli("--like", "CUMCM-2020-B", "--competition", "MCM/ICM", "--json")
            self.assertEqual(code, 0)
            ids = [item["problem_id"] for item in json.loads(out)["results"]]
            self.assertEqual(ids, ["MCM-2022-A"])

    def test_unknown_terms_warn_and_missing_library_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            write_library(Path(temp), poison_cases=False)
            code, out = self.run_cli("--library", temp, "--task-types", "optimizaton")
            self.assertEqual(code, 0)
            self.assertIn("[WARN]", out)
            code, _ = self.run_cli("--library", str(Path(temp) / "absent"), "--task-types", "prediction")
            self.assertEqual(code, 2)


class PitfallChecklistTests(unittest.TestCase):
    def test_counts_examples_are_anonymised_and_inference_is_not_quoted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cases = [
                {"case_id": "CASE-PAPER-HZB-2025-C-001", "paper_id": "PAPER-HZB-2025-C-001",
                 "weaknesses": ["摘要写RMSE为1.2，正文写1.3，前后不一致", "没有与任何基线比较"]},
                {"case_id": "CASE-PAPER-HZB-2025-C-002", "paper_id": "PAPER-HZB-2025-C-002",
                 "weaknesses": ["表中数字与正文不符（推断）"]},
            ]
            (root / "cases.jsonl").write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases), encoding="utf-8")
            (root / "papers.jsonl").write_text(json.dumps({"paper_id": "PAPER-HZB-2025-C-001", "competition_id": "HZB",
                                                          "award": "official_paper_set"}), encoding="utf-8")
            markdown = PITFALLS.build(root)
            self.assertIn("2 张经验卡，3 条 weaknesses", markdown)
            self.assertIn("| 数字或表述前后不一致（摘要/正文/表格/图） | 2 | 2 | 1 |", markdown)
            self.assertNotIn("CASE-PAPER", markdown)
            self.assertNotIn("表中数字与正文不符（推断）", markdown)

    def test_committed_checklist_is_generated_output(self) -> None:
        text = (ROOT / ".agents/skills/qimen-review/references/winning-paper-pitfalls.md").read_text(encoding="utf-8")
        self.assertIn("build_pitfalls_checklist.py", text)
        self.assertNotRegex(text, r"CASE-[A-Z]|PAPER-[A-Z]")
        review = (ROOT / ".agents/skills/qimen-review/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("--output <SKILL_ROOT>", review)
        self.assertIn("不要重新生成", review)


class ExperienceCardContrastTests(unittest.TestCase):
    def test_contrast_shows_checks_and_hides_the_model(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            problem = {
                "problem_id": "HZB-2025-C", "competition_id": "HZB", "year": 2025, "problem_code": "C",
                "title": "评价题", "task_types": ["evaluation"], "math_structures": ["statistical_model"],
                "record_basis": "derived",
            }
            (root / "problems.jsonl").write_text(json.dumps(problem, ensure_ascii=False) + "\n", encoding="utf-8")
            paper = {
                "paper_id": "PAPER-HZB-2025-C-001", "competition_id": "HZB", "year": 2025,
                "problem_code": "C", "award": "official_paper_set", "case_id": "CASE-HZB-2025-C-001",
            }
            (root / "papers.jsonl").write_text(json.dumps(paper, ensure_ascii=False) + "\n", encoding="utf-8")
            case = {
                "case_id": "CASE-HZB-2025-C-001", "paper_id": "PAPER-HZB-2025-C-001",
                "core_idea": "SECRET_MODEL_IDEA", "main_models_algorithms": ["SECRET_ALGO"],
                "why_this_model": "SECRET_REASON", "innovations": ["SECRET_INNOVATION"],
                "weaknesses": ["没有与任何基线比较"], "validation_methods": ["留出一年"],
                "sensitivity_robustness": "只扰动了一个权重", "evidence_scope": "abstract_or_summary",
                "claim_boundary": "整理者推断：原文未写验证",
            }
            (root / "cases.jsonl").write_text(json.dumps(case, ensure_ascii=False) + "\n", encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
                code = CARDS.main(["--library", temp, "--task-types", "evaluation"])
        text = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("没有与任何基线比较", text)
        self.assertIn("留出一年", text)
        self.assertIn("不是奖项等级", text)
        self.assertIn("结构标注为整理者推断", text)
        for secret in ("SECRET_MODEL_IDEA", "SECRET_ALGO", "SECRET_REASON", "SECRET_INNOVATION", "PAPER-HZB", "CASE-HZB"):
            self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
