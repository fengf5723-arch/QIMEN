"""Authority fixtures shared by formal-consumer integration tests."""

from __future__ import annotations

from pathlib import Path

from src.cumcm_lab.reasoning import (
    build_minimal_reasoning_contract,
    write_reasoning_contract,
)


def install_reasoning_contract(
    project: Path,
    question_id: str,
    experiment_id: str,
    *,
    selected_model: str = "TEST-MODEL",
) -> Path:
    contract = build_minimal_reasoning_contract(
        question_id=question_id,
        source_experiment=experiment_id,
        problem_type="PREDICTION",
        required_capability="PREDICTION",
        objective_statement="produce the registered test result",
        objective_source_ref="test-fixture",
        objective_model_mapping="registered-test-output",
        selected_model_id=selected_model,
        model_class="PREDICTIVE",
        candidate_model_ids=[selected_model, "TEST-BASELINE"],
        baseline_model_id="TEST-BASELINE",
        selection_evidence_refs=["test-fixture"],
        validation_methods=["REGISTERED_TEST_VALIDATION"],
        validation_evidence_refs=["test-fixture"],
        interpretation_statement="the test fixture defines the registered task",
        interpretation_evidence_refs=["test-fixture"],
    )
    return write_reasoning_contract(project, contract)
