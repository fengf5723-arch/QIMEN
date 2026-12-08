from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.config import ensure_project_scaffold
from cumcm_lab.paper_strategy.h4_contracts import (
    H4_CONTRACT_VERSION,
    h4_contract,
    normalize_h4_payload,
)
from cumcm_lab.paper_strategy.human_reasoning import (
    GATE_PROMPTS,
    assess_all_gates,
    confirmed_h4_responses,
    prepare_human_prompts,
)
from cumcm_lab.paper_strategy.types import HumanEntry


def _entry(*, response: str = "作者原文", source: str = "human") -> HumanEntry:
    return HumanEntry(
        entry_id="Q1-H4-01",
        question_id="Q1",
        section="H4",
        prompt="定制提示",
        author_response=response,
        source=source,
        created_at="test",
        modified_at="test",
        confirmed=True,
        used_in_paper=False,
    )


class H4ContractTests(unittest.TestCase):
    def test_legacy_three_prompt_contract_still_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ensure_project_scaffold(project)
            prepare_human_prompts(project, "Q1")
            path = project / "human/result-interpretations/Q1.yaml"
            payload = json.loads(path.read_text(encoding="utf-8"))
            for item in payload["entries"]:
                item.update(
                    {
                        "author_response": f"作者回答：{item['prompt']}",
                        "source": "human",
                        "confirmed": True,
                    }
                )
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(assess_all_gates(project, "Q1")["H4"].completed)

    def test_legacy_missing_answer_fails(self) -> None:
        entries = [
            HumanEntry(
                entry_id=f"Q1-H4-{index:02d}",
                question_id="Q1",
                section="H4",
                prompt=prompt,
                author_response="作者回答" if index < 3 else "",
                source="human",
                created_at="test",
                modified_at="test",
                confirmed=index < 3,
                used_in_paper=False,
            )
            for index, prompt in enumerate(GATE_PROMPTS["H4"], start=1)
        ]
        view = normalize_h4_payload(
            {"question_id": "Q1"},
            entries,
            legacy_prompts=GATE_PROMPTS["H4"],
        )
        self.assertFalse(view.completed)

    def test_versioned_contract_returns_one_response_not_three_copies(self) -> None:
        payload = {
            "question_id": "Q1",
            **h4_contract("Q1"),
            "covered_question_ids": h4_contract("Q1")["required_question_ids"],
            "confirmation_method": "direct_author_chat",
            "author_response_status": "confirmed",
        }
        view = normalize_h4_payload(
            payload,
            [_entry()],
            legacy_prompts=GATE_PROMPTS["H4"],
        )
        self.assertTrue(view.completed, view.errors)
        self.assertEqual(len(view.entries), 1)

    def test_missing_or_orphan_guidance_mapping_fails(self) -> None:
        contract = h4_contract("Q1")
        contract["question_mapping"] = contract["question_mapping"][:-1]
        payload = {
            "question_id": "Q1",
            **contract,
            "covered_question_ids": contract["required_question_ids"],
            "confirmation_method": "direct_author_chat",
            "author_response_status": "confirmed",
        }
        view = normalize_h4_payload(
            payload,
            [_entry()],
            legacy_prompts=GATE_PROMPTS["H4"],
        )
        self.assertFalse(view.completed)
        self.assertTrue(any("unmapped guidance" in error for error in view.errors))

    def test_empty_or_forged_versioned_response_fails(self) -> None:
        contract = h4_contract("Q1")
        payload = {
            "question_id": "Q1",
            **contract,
            "covered_question_ids": contract["required_question_ids"],
            "confirmation_method": "direct_author_chat",
            "author_response_status": "confirmed",
        }
        empty = normalize_h4_payload(
            payload,
            [_entry(response="  ")],
            legacy_prompts=GATE_PROMPTS["H4"],
        )
        forged = normalize_h4_payload(
            payload,
            [_entry(source="synthetic_test")],
            legacy_prompts=GATE_PROMPTS["H4"],
        )
        self.assertFalse(empty.completed)
        self.assertFalse(forged.completed)

    def test_declared_loader_reads_exactly_one_versioned_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ensure_project_scaffold(project)
            prepare_human_prompts(project, "Q1")
            path = project / "human/result-interpretations/Q1.yaml"
            contract = h4_contract("Q1")
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload.update(
                {
                    **contract,
                    "covered_question_ids": contract["required_question_ids"],
                    "confirmation_method": "direct_author_chat",
                    "author_response_status": "confirmed",
                }
            )
            payload["entries"] = [_entry().to_dict()]
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            loaded = confirmed_h4_responses(project, "Q1")
            self.assertEqual([item.author_response for item in loaded], ["作者原文"])
            self.assertEqual(payload["contract_version"], H4_CONTRACT_VERSION)


if __name__ == "__main__":
    unittest.main()
