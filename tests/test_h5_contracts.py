from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.config import ensure_project_scaffold
from cumcm_lab.paper_strategy.h5_contracts import (
    H5_CONTRACT_VERSION,
    H5_DECISION_IDS,
    H5_FORMAL_IDS,
    normalize_h5_decision,
)
from cumcm_lab.paper_strategy.human_reasoning import GATE_PROMPTS, assess_all_gates, prepare_human_prompts


def _decision(response: str = "作者 H5 原文") -> dict[str, object]:
    return {
        "gate_id": "H5",
        "contract_version": H5_CONTRACT_VERSION,
        "status": "confirmed",
        "covered_prompt_ids": [*H5_FORMAL_IDS, *H5_DECISION_IDS],
        "covered_question_ids": [f"Q{i}" for i in range(1, 6)],
        "decisions": [{"decision_id": item} for item in H5_DECISION_IDS],
        "author_response": response,
        "author_response_sha256": hashlib.sha256(response.encode()).hexdigest(),
        "source": "human",
        "confirmation_method": "direct_author_chat",
        "author_response_status": "confirmed",
        "confirmed_at": "test",
    }


class H5ContractTests(unittest.TestCase):
    def test_versioned_contract_exposes_one_exact_response(self) -> None:
        view = normalize_h5_decision(
            _decision(), question_id="Q3", legacy_prompts=GATE_PROMPTS["H5"]
        )
        self.assertTrue(view.completed, view.errors)
        self.assertEqual([entry.author_response for entry in view.entries], ["作者 H5 原文"])

    def test_versioned_contract_rejects_hash_and_mapping_tampering(self) -> None:
        payload = _decision()
        payload["author_response_sha256"] = "bad"
        payload["decisions"] = payload["decisions"][:-1]  # type: ignore[index]
        view = normalize_h5_decision(
            payload, question_id="Q1", legacy_prompts=GATE_PROMPTS["H5"]
        )
        self.assertFalse(view.completed)

    def test_legacy_three_prompt_h5_still_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ensure_project_scaffold(project)
            prepare_human_prompts(project, "Q1")
            path = project / "human/innovations/Q1.yaml"
            payload = json.loads(path.read_text(encoding="utf-8"))
            for entry in payload["entries"]:
                entry.update({"author_response": "作者回答", "source": "human", "confirmed": True})
            payload["no_verifiable_innovation"] = True
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(assess_all_gates(project, "Q1")["H5"].completed)


if __name__ == "__main__":
    unittest.main()
