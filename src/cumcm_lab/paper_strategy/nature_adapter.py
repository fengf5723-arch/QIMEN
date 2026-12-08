"""Dynamic Nature Skill discovery and locked handoff packages."""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..io.tabular import sha256_file
from ..semantics import epistemic_contract_hash, prose_upgrade_findings
from ..workflows.evidence import canonical_json_hash
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .config import (
    atomic_write_object,
    atomic_write_text,
    load_json_object,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
    utc_now,
)


from ..runtime.nature_discovery import (NATURE_SKILLS, _candidate_skill_roots,
    _frontmatter_version, _find_skill, discover_nature_skills)


def write_discovery(project: Path) -> tuple[Path, dict[str, Any]]:
    payload = discover_nature_skills()
    path = project / "analysis" / "nature-skills-environment.json"
    atomic_write_object(path, payload)
    return path, payload


def skill_available(environment: dict[str, Any], name: str) -> bool:
    return any(
        item.get("skill_name") == name and item.get("available") is True
        for item in environment.get("skills", [])
        if isinstance(item, dict)
    )


def _provider_availability(skill_name: str) -> dict[str, Any]:
    """Single discovery authority for both Nature paths.

    The outbound path used to answer "is the skill available" from its own scan,
    which lists a loose ``~/.codex/skills`` directory before the versioned plugin
    install and can therefore report a stale copy.  Both paths now take the
    answer from the contract provider.
    """

    from ..contracts.nature_provider import nature_provider

    provider = nature_provider()
    skill = provider.skill(skill_name)
    return {
        "skill_available": skill is not None,
        "provider_status": provider.availability().status,
        "provider_version": provider.version,
        "resolved_skill": skill.name if skill else None,
        "resolved_version": skill.version if skill else None,
        "resolved_location": str(skill.location) if skill else None,
    }


def _handoff_id(question_id: str, skill_name: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    safe_skill = re.sub(r"[^a-z0-9-]", "-", skill_name.lower())
    safe_question = re.sub(r"[^A-Za-z0-9_-]", "_", question_id.upper())
    return f"HANDOFF-{safe_question}-{safe_skill}-{stamp}"


def create_handoff(
    *,
    project: Path,
    question_id: str,
    skill_name: str,
    author_draft: Path,
    ledger: dict[str, Any],
    human_entries: list[dict[str, Any]],
    figure_contracts: list[Path],
    task_context: dict[str, Any] | None = None,
) -> tuple[str, Path, dict[str, Any]]:
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    managed = semantic_managed or claim_managed
    question: dict[str, Any] | None = None
    if managed:
        try:
            question = load_manifest_question(project, question_id)
        except (KeyError, OSError, ValueError) as exc:
            raise ValueError(
                "Managed Nature handoff requires a current Result manifest"
            ) from exc
    epistemic = claim_epistemic_readiness(
        ledger,
        semantic_gate_enabled=claim_managed,
        question=question if claim_managed else None,
    )
    if claim_managed and (
        validate_claim_ledger(ledger) or not epistemic["passed"]
    ):
        raise ValueError("Managed Nature handoff requires a consumable Claim Ledger")
    if semantic_managed:
        assert question is not None
        context = semantic_binding_context(project, question_id, question)
        freshness = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=context["semantic_contract_hash"],
            current_source_result_hash=context["result_hash"],
            current_evidence_hashes=context["evidence_hashes"],
        )
        if not freshness["passed"]:
            raise ValueError("Nature handoff Claim evidence is STALE")
    claims = [item for item in ledger.get("claims", []) if isinstance(item, dict)]
    if claim_managed:
        author_findings = prose_upgrade_findings(
            author_draft.read_text(encoding="utf-8"),
            claims,
        )
        if author_findings:
            raise ValueError(
                "Author draft exceeds Claim epistemic ceiling: "
                + ", ".join(author_findings)
            )
    environment_path, environment = write_discovery(project)
    availability = _provider_availability(skill_name)
    handoff_id = _handoff_id(question_id, skill_name)
    directory = project / "nature-handoffs" / handoff_id
    directory.mkdir(parents=True, exist_ok=False)
    facts = [
        item for item in claims if item.get("verification_status") == "verified"
    ]
    numbers = [
        {"claim_id": item.get("claim_id"), **number}
        for item in claims
        for number in item.get("number_evidence", [])
        if isinstance(number, dict)
    ]
    limitations = [item for item in claims if item.get("claim_type") == "limitation"]
    request = {
        "schema_version": 1,
        "handoff_id": handoff_id,
        "question_id": question_id,
        "requested_skill": skill_name,
        "skill_available": availability["skill_available"],
        "status": "prepared",
        "warning": (
            None if availability["skill_available"] else "NATURE_SKILL_UNAVAILABLE"
        ),
        # provenance of the single discovery authority (additive fields)
        "provider_id": "nature-skills",
        "provider_status": availability["provider_status"],
        "provider_version": availability["provider_version"],
        "resolved_skill": availability["resolved_skill"],
        "resolved_version": availability["resolved_version"],
        "resolved_location": availability["resolved_location"],
        "direction": "outbound",
        "created_at": utc_now(),
        "nature_environment": environment_path.relative_to(project).as_posix(),
        "claim_epistemic_mode": epistemic["mode"],
        "claim_ledger_hash": canonical_json_hash(ledger),
    }
    atomic_write_object(directory / "request.json", request)
    shutil.copy2(author_draft, directory / "technical-draft.md")
    atomic_write_text(
        directory / "facts.md",
        "# Locked facts\n\n"
        + "\n".join(f"- [{item['claim_id']}] {item['claim_text']}" for item in facts)
        + "\n",
    )
    atomic_write_object(directory / "claims.json", dict(ledger))
    atomic_write_object(
        directory / "epistemic-lock.json",
        {
            "schema_version": 1,
            "question_id": question_id,
            "claim_epistemic_mode": epistemic["mode"],
            "claim_ledger_hash": canonical_json_hash(ledger),
            "claim_contracts": [
                {
                    "claim_id": item.get("claim_id"),
                    "contract_hash": epistemic_contract_hash(item["epistemic_contract"]),
                }
                for item in claims
                if isinstance(item.get("epistemic_contract"), dict)
            ],
        },
    )
    atomic_write_object(directory / "numbers.json", {"numbers": numbers})
    atomic_write_text(
        directory / "human-input.md",
        "# Locked author input\n\n"
        + "\n".join(
            f"- [{item.get('entry_id')}] {item.get('author_response')}"
            for item in human_entries
            if item.get("confirmed") is True and str(item.get("author_response", "")).strip()
        )
        + "\n",
    )
    atomic_write_text(
        directory / "limitations.md",
        "# Locked limitations\n\n"
        + "\n".join(f"- {item['claim_text']}" for item in limitations)
        + "\n",
    )
    atomic_write_object(
        directory / "terminology.yaml",
        {
            "locked_terms": [
                "source_experiment",
                "baseline",
                "validated",
                "author_judgment",
            ],
            "prohibited_upgrades": [
                "association_to_causation",
                "feasible_to_optimal",
                "empirical_to_global",
                "simulation_to_proof",
                "bound_to_equality",
                "local_to_global",
                "uncertainty_or_scope_deletion",
            ],
        },
    )
    contracts_dir = directory / "figure-contracts"
    contracts_dir.mkdir()
    for source in figure_contracts:
        shutil.copy2(source, contracts_dir / source.name)
    atomic_write_object(
        directory / "source-map.json",
        {
            "author_draft": author_draft.relative_to(project).as_posix(),
            "author_draft_sha256": sha256_file(author_draft),
            "claim_ledger": f"paper/strategy/{question_id}-claim-ledger.json",
            "source_experiments": sorted(
                {str(item.get("source_experiment")) for item in claims}
            ),
            "figure_contracts": [path.name for path in figure_contracts],
            "claim_ledger_hash": canonical_json_hash(ledger),
        },
    )
    atomic_write_text(
        directory / "instructions.md",
        "# Nature handoff safety contract\n\n"
        "Only improve argument structure, clarity, grammar, terminology, or figure layout. "
        "Preserve FigureIntent, ResultType limits, priority, chart semantics, and any "
        "NO_FIGURE_NEEDED decision.\n\n"
        "Do not add data or experiments; change numbers or ranks; delete limitations; alter author "
        "views; upgrade association to causation; upgrade feasible to optimal; introduce journal-only "
        "phrasing unsuitable for CUMCM; delete scope or uncertainty qualifiers; upgrade simulation "
        "to proof, empirical best to global optimum, or a bound to equality; or add citations automatically.\n",
    )
    if task_context is not None:
        atomic_write_object(directory / "task-context.json", task_context)
        atomic_write_text(directory / "instructions.md",
            "# Contextual handoff\n\n"
            "Follow task-context.json. Author instructions, discipline and supplied school format take precedence. "
            "Do not impose Nature journal structure, English register or Nature/CNS-only literature filters. "
            "Preserve claims, scope, terminology, numbers, citations and author decisions. "
            "Return suggestions and source-bound sections; never certify a proof or replace an author draft. "
            "New evidence must return through the producer handoff contract and remain candidate evidence.\n")
    locked_files = {
        path.relative_to(directory).as_posix(): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
        and path.name not in {"request.json", "epistemic-lock.json"}
    }
    lock_payload = {
        "schema_version": 1,
        "handoff_id": handoff_id,
        "question_id": question_id,
        "claim_epistemic_mode": epistemic["mode"],
        "claim_ledger_hash": canonical_json_hash(ledger),
        "claim_contracts": [
            {
                "claim_id": item.get("claim_id"),
                "contract_hash": epistemic_contract_hash(item["epistemic_contract"]),
            }
            for item in claims
            if isinstance(item.get("epistemic_contract"), dict)
        ],
        "locked_files": locked_files,
    }
    atomic_write_object(directory / "epistemic-lock.json", lock_payload)
    lock_hash = canonical_json_hash(lock_payload)
    request["epistemic_lock_hash"] = lock_hash
    atomic_write_object(directory / "request.json", request)
    atomic_write_object(
        project / "analysis" / f"{question_id}-nature-status.json",
        {
            "schema_version": 1,
            "question_id": question_id,
            "handoff_id": handoff_id,
            "status": (
                "handoff_prepared"
                if request["skill_available"]
                else "NATURE_SKILL_UNAVAILABLE"
            ),
            "audit_passed": False,
            "warning": request["warning"],
            "epistemic_lock_hash": lock_hash,
            "claim_ledger_hash": canonical_json_hash(ledger),
        },
    )
    return handoff_id, directory, request


def load_handoff(project: Path, handoff_id: str) -> tuple[Path, dict[str, Any]]:
    if not re.fullmatch(r"HANDOFF-[A-Za-z0-9_-]+", handoff_id):
        raise ValueError("Invalid handoff ID.")
    directory = project / "nature-handoffs" / handoff_id
    if not directory.is_dir():
        raise FileNotFoundError(f"Nature handoff does not exist: {handoff_id}")
    return directory, load_json_object(directory / "request.json")
