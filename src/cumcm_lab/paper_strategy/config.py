"""Safe project IO and configuration helpers for paper strategy."""

from __future__ import annotations

import json
import os
import tempfile
import hashlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from ..reasoning import (
    evaluate_modeling_reasoning_gate,
)
from ..semantics import (
    DependencyGraph,
    reevaluate_conditional_freeze,
    verify_ambiguity_registry,
    verify_semantic_contract,
)
from ..semantics.ambiguity import ambiguity_registry_hash
from ..workflows.evidence import canonical_json_hash


PAPER_MODES = {"learning", "competition", "emergency"}
SEMANTIC_GATE_MARKER = Path("state/semantic-gate.json")


def strategy_config_path(project: Path, question_id: str) -> Path:
    return project / "analysis" / f"{question_id}-paper-strategy-config.json"


def paper_mode(project: Path, question_id: str, fallback: str = "competition") -> str:
    path = strategy_config_path(project, question_id)
    if not path.is_file():
        return fallback
    value = load_json_object(path).get("mode", fallback)
    return str(value) if value in PAPER_MODES else fallback


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json_object(path: Path) -> dict[str, Any]:
    """Load the project's JSON-compatible YAML/JSON object contract."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object in {path}")
    return value


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically replace a generated file; caller owns overwrite policy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def atomic_write_object(path: Path, value: dict[str, Any] | list[Any]) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def safe_project_path(project: Path, relative: str) -> Path:
    """Resolve one POSIX relative path below the project."""
    pure = PurePosixPath(relative)
    if not relative or pure.is_absolute() or ".." in pure.parts or "\\" in relative:
        raise ValueError(f"Unsafe project-relative path: {relative!r}")
    root = project.resolve()
    candidate = project / pure
    try:
        candidate.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path escapes project: {relative}") from exc
    return candidate


def _semantic_management_files(project: Path) -> tuple[Path, ...]:
    semantics = project / "semantics"
    if not semantics.is_dir():
        return ()
    return tuple(path for path in semantics.glob("*.json") if path.is_file())


def semantic_gate_enabled(project: Path) -> bool:
    """Return whether the project has opted into managed semantic evidence.

    Any surviving managed artifact keeps the project fail-closed; removing or
    renaming only the contract cannot silently downgrade it to legacy mode.
    """

    return (project / SEMANTIC_GATE_MARKER).is_file() or bool(
        _semantic_management_files(project)
    )


def enable_semantic_gate(project: Path) -> Path:
    """Persist the project's managed-semantics opt-in outside its evidence tree."""

    marker = project / SEMANTIC_GATE_MARKER
    expected = {"schema_version": 1, "enabled": True}
    if marker.is_file():
        if load_json_object(marker) != expected:
            raise ValueError("Semantic Gate marker is invalid")
        return marker
    atomic_write_object(marker, expected)
    return marker


def semantic_binding_context(
    project: Path, question_id: str, question: dict[str, Any]
) -> dict[str, Any]:
    """Recompute current Result consumability for a managed project.

    Historical statuses remain immutable.  This function checks the live
    contract, ambiguity registry, dependency snapshot and conditional freeze
    before any paper-facing caller may consume a validated result.
    """

    management_files = _semantic_management_files(project)
    if management_files:
        enable_semantic_gate(project)
    if not semantic_gate_enabled(project):
        return {"mode": "legacy_unmanaged", "consumable": True}
    marker = project / SEMANTIC_GATE_MARKER
    if not marker.is_file() or load_json_object(marker) != {
        "schema_version": 1,
        "enabled": True,
    }:
        raise ValueError("Managed Semantic Gate lacks a valid durable opt-in marker")

    contract_path = project / "semantics" / "semantic-contract.json"
    graph_path = project / "semantics" / "dependency-graph.json"
    freeze_path = project / "semantics" / f"conditional-freeze-{question_id}.json"
    missing = [
        path.relative_to(project).as_posix()
        for path in (contract_path, graph_path, freeze_path)
        if not path.is_file()
    ]
    if missing:
        raise ValueError("Managed Semantic Gate lacks required artifacts: " + ", ".join(missing))

    contract = load_json_object(contract_path)
    verify_semantic_contract(contract)
    registry_ref = contract.get("ambiguity_registry_ref")
    if not isinstance(registry_ref, str):
        raise ValueError("Managed semantic contract lacks ambiguity_registry_ref")
    registry_path = safe_project_path(project, registry_ref)
    if not registry_path.is_file():
        raise ValueError(f"Managed Semantic Gate lacks ambiguity registry: {registry_ref}")
    registry = load_json_object(registry_path)
    verify_ambiguity_registry(registry)

    graph = DependencyGraph.from_dict(load_json_object(graph_path))
    freeze = load_json_object(freeze_path)
    required_freeze = {
        "schema_version", "freeze_id", "subject_artifact_id", "subject_hash",
        "semantic_contract_hash", "dependency_snapshot_hash", "evidence_hashes",
        "assumption_hashes", "ambiguity_registry_hash", "ambiguity_blockers",
        "blocking_reasons", "conditions", "status", "created_at",
    }
    if set(freeze) != required_freeze or type(freeze.get("schema_version")) is not int \
            or freeze.get("schema_version") != 1:
        raise ValueError("Managed conditional freeze has an invalid contract")

    source = question.get("source_experiment")
    result_id = f"result:{question_id}@{source}"
    semantic_id = f"semantic:{contract['contract_id']}"
    result_hash = canonical_json_hash(question)
    if freeze.get("subject_artifact_id") != result_id:
        raise ValueError("Conditional freeze is bound to a different Result")
    if freeze.get("status") != "FROZEN":
        raise ValueError(f"Conditional freeze historical status is {freeze.get('status')}")
    if semantic_id not in graph.nodes or result_id not in graph.nodes:
        raise ValueError("Dependency graph lacks the current Semantic Contract or Result node")
    if graph.nodes[semantic_id].content_hash != contract["contract_hash"]:
        raise ValueError("Dependency graph Semantic Contract node is STALE")
    if graph.nodes[result_id].content_hash != result_hash:
        raise ValueError("Dependency graph Result node is STALE")

    ancestors = set(graph.required_ancestors(result_id))
    if semantic_id not in ancestors:
        raise ValueError("Result has no required dependency path from its Semantic Contract")
    unusable = sorted(
        node_id
        for node_id in ancestors | {result_id}
        if graph.nodes[node_id].status not in {"VERIFIED", "FROZEN"}
    )
    if unusable:
        raise ValueError("Result has non-consumable required dependencies: " + ", ".join(unusable))
    unverifiable = sorted(
        node_id
        for node_id in ancestors
        if node_id != semantic_id and graph.nodes[node_id].path is None
    )
    if unverifiable:
        raise ValueError(
            "Result has required dependencies without live-verifiable paths: "
            + ", ".join(unverifiable)
        )

    verified_file_hashes: set[str] = set()
    for node_id in sorted(ancestors):
        node = graph.nodes[node_id]
        if node_id == semantic_id:
            continue
        assert node.path is not None
        artifact_path = safe_project_path(project, node.path)
        if not artifact_path.is_file():
            raise ValueError(f"Required dependency artifact is missing: {node.path}")
        live_hash = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        if live_hash != node.content_hash:
            raise ValueError(f"Required dependency artifact is STALE: {node.path}")
        verified_file_hashes.add(live_hash)

    evidence_hashes = freeze.get("evidence_hashes")
    assumption_hashes = freeze.get("assumption_hashes")
    if not isinstance(evidence_hashes, dict) or not isinstance(assumption_hashes, dict):
        raise ValueError("Conditional freeze evidence/assumption hashes are invalid")
    if not evidence_hashes:
        raise ValueError("Conditional freeze lacks required evidence hashes")
    unregistered_hashes = sorted(
        (set(evidence_hashes.values()) | set(assumption_hashes.values()))
        - verified_file_hashes
    )
    if unregistered_hashes:
        raise ValueError(
            "Conditional freeze hashes lack live verified files in required dependency ancestry"
        )
    evaluation = reevaluate_conditional_freeze(
        freeze,
        current_subject_hash=result_hash,
        current_semantic_contract_hash=contract["contract_hash"],
        current_dependency_graph=graph,
        current_evidence_hashes=evidence_hashes,
        current_assumption_hashes=assumption_hashes,
        current_ambiguity_registry=registry,
    )
    if evaluation["current_status"] != "FROZEN":
        reasons = evaluation["blocking_reasons"] or evaluation["mismatches"]
        raise ValueError(
            f"Result {result_id} is {evaluation['current_status']}: {', '.join(reasons)}"
        )
    return {
        "mode": "semantic_gate_managed",
        "consumable": True,
        "result_artifact_id": result_id,
        "result_hash": result_hash,
        "semantic_contract_hash": contract["contract_hash"],
        "dependency_snapshot_hash": graph.graph_hash,
        "ambiguity_registry_hash": ambiguity_registry_hash(registry),
        "evidence_hashes": sorted(evidence_hashes.values()),
    }


def _require_modeling_reasoning(
    project: Path, question_id: str, question: dict[str, Any]
) -> None:
    """Enforce the modeling-reasoning gate before paper-facing consumption.

    Legacy projects may only be read for audit, never published. A managed
    project with the gate engaged must carry a passing contract.
    """
    report = evaluate_modeling_reasoning_gate(
        project,
        question_id,
        question,
        require_independent_validation=True,
    )
    if not report.get("can_publish"):
        codes = sorted({finding["code"] for finding in report.get("findings", [])})
        mode = f"{report.get('mode')} " if report.get("mode") == "legacy" else ""
        raise ValueError(
            f"Modeling Reasoning {mode}gate not passed: {', '.join(codes)}"
        )


def load_manifest_question(project: Path, question_id: str) -> dict[str, Any]:
    manifest_path = project / "outputs" / "results-manifest.json"
    manifest = load_json_object(manifest_path)
    questions = manifest.get("questions")
    if not isinstance(questions, dict):
        raise ValueError("Result manifest has no questions object.")
    question = questions.get(question_id)
    if not isinstance(question, dict):
        raise KeyError(f"Question {question_id} is absent from the result manifest.")
    if question.get("status") != "validated":
        raise ValueError(f"Question {question_id} is not validated.")
    source = question.get("source_experiment")
    if not isinstance(source, str) or not source:
        raise ValueError(f"Question {question_id} lacks source_experiment.")
    semantic_binding_context(project, question_id, question)
    _require_modeling_reasoning(project, question_id, question)
    return question


def load_manifest_question_readonly(project: Path, question_id: str) -> dict[str, Any]:
    """Read a validated question for audit without the publication gate.

    Legacy projects may inspect historical artifacts; this does not grant
    publication permission and applies no semantic or reasoning gate.
    """
    manifest_path = project / "outputs" / "results-manifest.json"
    manifest = load_json_object(manifest_path)
    questions = manifest.get("questions")
    if not isinstance(questions, dict):
        raise ValueError("Result manifest has no questions object.")
    question = questions.get(question_id)
    if not isinstance(question, dict):
        raise KeyError(f"Question {question_id} is absent from the result manifest.")
    if question.get("status") != "validated":
        raise ValueError(f"Question {question_id} is not validated.")
    return question


PAPER_STATE_VALUES = frozenset(
    {
        "INTAKE",
        "PROBLEM_PARSED",
        "DATA_AUDITED",
        "BASELINE_READY",
        "MODEL_SELECTED",
        "IMPLEMENTED",
        "VALIDATED",
        "PAPER_DRAFTED",
        "REVIEWED",
        "SUBMISSION_READY",
    }
)


def _real_problem_paper_state(project: Path) -> str:
    """Map the versioned real-problem H6 state to the generic paper interface."""

    status = load_json_object(project / "state" / "project-status.json")
    if status.get("schema_version") != 1:
        raise ValueError("Unsupported real-problem project-status schema version.")
    if status.get("workflow_state") != "H6_CONFIRMED_AWAITING_AUTHOR":
        raise ValueError("Real-problem paper entry requires confirmed H6 state.")
    if status.get("blocking_human_gates_now") != []:
        raise ValueError("Confirmed H6 state must not retain blocking human gates.")
    if status.get("human_gate_validation") != "state/human-gate-validation-H6.json":
        raise ValueError("Real-problem H6 validation reference is unsupported.")
    validation = load_json_object(project / "state" / "human-gate-validation-H6.json")
    if validation.get("schema_version") != 1 or validation.get("passed") is not True:
        raise ValueError("Real-problem H6 validation is not confirmed.")
    return "VALIDATED"


def project_state(project: Path) -> str:
    """Load a legacy generic state or a verified real-problem paper adapter."""

    generic_path = project / "state" / "project-state.yaml"
    real_problem_path = project / "state" / "project-status.json"
    if real_problem_path.is_file():
        derived_state = _real_problem_paper_state(project)
        if not generic_path.is_file():
            return derived_state
    state = load_json_object(generic_path)
    if state.get("state_version") != 1:
        raise ValueError("Unsupported generic project-state schema version.")
    current = state.get("current_state")
    if current not in PAPER_STATE_VALUES:
        raise ValueError(f"Unsupported generic paper state: {current}")
    return str(current)


def ensure_project_scaffold(project: Path) -> None:
    directories = (
        "human/problem-understanding",
        "human/assumptions",
        "human/model-choices",
        "human/result-interpretations",
        "human/innovations",
        "human/rejection-log",
        "human/personal-insights",
        "human/final-conclusions",
        "human/defense-notes",
        "paper/strategy",
        "paper/drafts",
        "paper/figures/contracts",
        "nature-handoffs",
        "defense",
    )
    for relative in directories:
        safe_project_path(project, relative).mkdir(parents=True, exist_ok=True)
    profile = project / "human" / "author-profile.yaml"
    if not profile.exists():
        atomic_write_object(
            profile,
            {
                "author": {
                    "writing_samples": [],
                    "preferred_structure": "reality_then_model",
                    "explanation_level": "undergraduate",
                    "sentence_length": "medium",
                    "preserve_original_phrasing": True,
                    "preferred_terms": [],
                    "avoided_phrases": [],
                    "phrases_to_preserve": [],
                    "synthetic_test_mode": False,
                }
            },
        )
    ai_log = project / "compliance" / "ai-assistance-log.md"
    if not ai_log.exists():
        atomic_write_text(
            ai_log,
            "# AI辅助记录\n\n"
            "| 时间 | 工具 | 阶段 | 用途 | 原始输出 | 采纳内容 | 人工修改 | 人工确认 |\n"
            "|---|---|---|---|---|---|---|---|\n",
        )


def synthetic_test_allowed(project: Path) -> bool:
    profile = project / "human" / "author-profile.yaml"
    if not profile.is_file():
        return False
    author = load_json_object(profile).get("author", {})
    return isinstance(author, dict) and author.get("synthetic_test_mode") is True


def record_ai_assistance(project: Path, fields: dict[str, str]) -> Path:
    """Append a factual AI-assistance row without implying human confirmation."""
    ensure_project_scaffold(project)
    path = project / "compliance" / "ai-assistance-log.md"
    columns = (
        "tool",
        "stage",
        "purpose",
        "raw_output",
        "adopted_content",
        "human_changes",
        "human_confirmation",
    )

    def clean(value: str) -> str:
        return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    row = "| " + " | ".join(
        [utc_now(), *(clean(str(fields.get(column, ""))) for column in columns)]
    ) + " |\n"
    atomic_write_text(path, path.read_text(encoding="utf-8") + row)
    return path
