#!/usr/bin/env python
"""Stage immutable modeling evidence for qimen-typesetter without rerunning a model.

Two different manifests meet in this script and must never be confused:

* an upstream **producer handoff** (``manifest_kind="producer-handoff"``) is
  owned by its producer, lives under
  ``paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json``
  and is only *read* here, after ``verify_handoff`` has re-run the QIMEN gates
  that own the ``delivery`` purpose;
* the **delivery staging manifest** written to ``delivery/handoff-manifest.json``
  is owned by Delivery itself and describes "frozen inputs -> qimen-typesetter".
  Its path, ``adapter`` and existing fields are frozen 1.0.1 behaviour that
  ``paper_strategy.authority`` and the qimen-typesetter stage gate consume, so
  only new fields may ever be added to it.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


DELIVERY_DIRECTORY = Path("delivery")
DELIVERY_HANDOFF_PATH = Path("delivery/handoff-manifest.json")
INTEGRITY_PROOF_PATH = Path("delivery/integrity-proof.json")
RESULTS_PROJECTION_PATH = Path("results/final_results.json")
AI_USE_DIRECTORY = Path("delivery/ai-use")
AI_USE_DETAIL_NAME = "人工智能工具使用详情.md"
AI_USE_REVIEW_NAME = "ai-use-review.json"
AI_USE_DETAIL_HEADING = "# 人工智能工具使用详情"

#: Delivery's own manifest is a delivery-staging document.  The marker lets a
#: gate keep it apart from an upstream producer handoff without renaming the
#: frozen 1.0.1 path.
DELIVERY_MANIFEST_KIND = "delivery-staging"

HANDOFF_PURPOSE = "delivery"
HANDOFF_GATE_OWNER = "qimen-delivery"

#: Internal producer adapters self-register when their module is imported.
#: Delivery imports the adapter of the manifest's declared producer so that a
#: missing registration stays a real finding instead of an import accident.
PRODUCER_ADAPTER_MODULES = {"qimen-fast-draft": "cumcm_lab.paper_strategy.fast_draft"}

#: Stable failure codes for upstream handoff consumption.  A refused handoff is
#: recorded in ``delivery/integrity-proof.json`` instead of being raised, so the
#: refusal is always observable together with ``delivery_candidate_ready``.
PRODUCER_HANDOFF_FAILURE_CODES = (
    "PRODUCER_HANDOFF_REQUIRED",
    "PRODUCER_HANDOFF_OUTSIDE_REPO",
    "PRODUCER_HANDOFF_MISSING",
    "PRODUCER_HANDOFF_UNREADABLE",
    "PRODUCER_HANDOFF_INPUTS_UNKNOWN",
    "PRODUCER_HANDOFF_ADAPTER_UNAVAILABLE",
    "PRODUCER_HANDOFF_NOT_VERIFIED",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_hash(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def repo_file(repo: Path, value: str, label: str) -> Path:
    repo_root = repo.resolve()
    candidate = Path(value)
    path = candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
    try:
        path.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes repo root: {value}") from exc
    if not path.is_file():
        raise FileNotFoundError(f"{label} is not a file: {value}")
    return path


def repo_dir(repo: Path, value: str, label: str) -> Path:
    repo_root = repo.resolve()
    candidate = Path(value)
    path = candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
    try:
        path.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes repo root: {value}") from exc
    return path


def json_pointer(document: Any, pointer: str) -> Any:
    if not pointer.startswith("/"):
        raise ValueError(f"JSON Pointer must start with '/': {pointer}")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(token)]
        elif isinstance(current, dict):
            current = current[token]
        else:
            raise KeyError(pointer)
    return current


def parse_key_results(
    items: list[str], document: Any
) -> tuple[dict[str, float], dict[str, str]]:
    values: dict[str, float] = {}
    pointers: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"key result must be NAME=/json/pointer: {item}")
        name, pointer = item.split("=", 1)
        if not name or name in values:
            raise ValueError(f"invalid or duplicate key result name: {name!r}")
        value = json_pointer(document, pointer)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"key result is not numeric: {name}={value!r}")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"key result must be finite: {name}={value!r}")
        values[name] = value
        pointers[name] = pointer
    if not values:
        raise ValueError("at least one --key-result is required")
    return values, pointers


def command(args: list[str], *, cwd: Path) -> dict[str, Any]:
    env = os.environ.copy()
    src = cwd / "src"
    if src.is_dir() and (cwd / ".agents" / "skills" / "qimen-router" / "SKILL.md").is_file():
        env["PYTHONPATH"] = str(src.resolve())
        env["PYTHONNOUSERSITE"] = "1"
        env["QIMEN_BUNDLE_ROOT"] = str(cwd.resolve())
        env["CUMCM_BUNDLE_ROOT"] = str(cwd.resolve())
    proc = subprocess.run(
        args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=env,
    )
    return {
        "command": [Path(args[0]).name, *args[1:]],
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
    }


def inventory_hash(paths: list[Path], repo: Path) -> str:
    repo_root = repo.resolve()
    rows = [
        {"path": path.resolve().relative_to(repo_root).as_posix(), "sha256": sha256(path)}
        for path in sorted(set(paths), key=lambda item: item.as_posix())
    ]
    return canonical_hash(rows)


def refused_command(args: list[str], reason: str) -> dict[str, Any]:
    """Record a command that was deliberately not run; never a passing result."""

    return {
        "command": [Path(args[0]).name, *args[1:]] if args else [],
        "returncode": None,
        "stdout": "",
        "skipped": True,
        "reason": reason,
    }


def fast_draft_candidates(repo: Path) -> list[str]:
    """Draft ids whose committed revision index exists under ``paper/candidates``.

    ``draft-index.json`` is the commit marker of a fast-draft revision, so its
    presence is what makes a candidate real.  An empty or partial directory is
    not a candidate and does not change classic Delivery behaviour.
    """

    root = repo / "paper" / "candidates"
    if not root.is_dir():
        return []
    return sorted(
        {
            path.parents[2].name
            for path in root.glob("*/revisions/r*/draft-index.json")
            if path.is_file()
        }
    )


def producer_handoff_inputs(manifest_path: Path) -> list[dict[str, Any]]:
    """Return what Delivery actually consumes: assembled content plus resources.

    Rows are read back verbatim from the manifest so that the producer's own
    adapter compares the exact references it recorded.
    """

    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload = document.get("producer_payload") if isinstance(document, dict) else None
    if not isinstance(payload, dict):
        raise ValueError("PRODUCER_HANDOFF_INPUTS_UNKNOWN: producer_payload is missing")
    content = payload.get("assembled_content")
    resources = payload.get("resources", [])
    if not isinstance(content, dict) or not isinstance(resources, list):
        raise ValueError(
            "PRODUCER_HANDOFF_INPUTS_UNKNOWN: assembled_content/resources are missing"
        )
    consumed = [content, *resources]
    for index, row in enumerate(consumed):
        if not isinstance(row, dict) or not {"path", "sha256", "size_bytes"} <= set(row):
            raise ValueError(
                f"PRODUCER_HANDOFF_INPUTS_UNKNOWN: reference {index} is incomplete"
            )
    return consumed


def resolve_handoff_path(repo: Path, value: str) -> Path:
    """Resolve a producer handoff inside the project; never outside it."""

    repo_root = repo.resolve()
    candidate = Path(value)
    path = candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
    if not path.is_relative_to(repo_root):
        raise ValueError("PRODUCER_HANDOFF_OUTSIDE_REPO: " + value)
    if not path.is_file():
        raise ValueError("PRODUCER_HANDOFF_MISSING: " + value)
    return path


def handoff_failure_code(message: str) -> str:
    """Map a refusal message to one of the stable, documented failure codes."""

    head = message.split(":", 1)[0].strip()
    return head if head in PRODUCER_HANDOFF_FAILURE_CODES else "PRODUCER_HANDOFF_UNREADABLE"


def handoff_refusal(value: str, code: str, findings: list[str]) -> dict[str, Any]:
    return {
        "path": value,
        "handoff_id": None,
        "task_id": None,
        "producer": None,
        "capability": None,
        "purpose": HANDOFF_PURPOSE,
        "gate_owner": HANDOFF_GATE_OWNER,
        "verification_id": None,
        "verification_status": "INVALID_EVIDENCE",
        "verification_record": None,
        "gates_revalidated": [],
        "consumed_inputs": [],
        "passed": False,
        "failure_code": code,
        "findings": findings,
    }


def verify_producer_handoffs(
    repo: Path, values: list[str], candidates: list[str]
) -> dict[str, Any]:
    """Consume upstream producer handoffs through the generic Handoff Contract.

    A handoff becomes required as soon as the project holds a fast-draft
    candidate, or as soon as one is passed explicitly.  The producer's own
    ``verification_status`` is never trusted: ``verify_handoff`` re-runs the
    QIMEN gates that own the ``delivery`` purpose, and only a passed
    verification lets Delivery continue towards qimen-typesetter.
    """

    repo = repo.resolve()
    result: dict[str, Any] = {
        "purpose": HANDOFF_PURPOSE,
        "gate_owner": HANDOFF_GATE_OWNER,
        "required": bool(values) or bool(candidates),
        "required_reason": (
            "fast-draft candidate(s) present: " + ", ".join(candidates)
            if candidates
            else (
                "explicit --producer-handoff"
                if values
                else "no fast-draft candidate and no --producer-handoff"
            )
        ),
        "provided": list(values),
        "fast_draft_candidates": list(candidates),
        "verification_status": "NOT_REQUIRED",
        "passed": None,
        "failure_code": None,
        "findings": [],
        "handoffs": [],
        # Flat mirror of the first consumed handoff; every handoff is listed in
        # "handoffs", these fields keep the common single-handoff case direct.
        "path": None,
        "verification_id": None,
        "producer": None,
        "capability": None,
    }
    if not result["required"]:
        return result
    if not values:
        result.update(
            verification_status="UNAVAILABLE",
            passed=False,
            failure_code="PRODUCER_HANDOFF_REQUIRED",
        )
        result["findings"].append(
            "PRODUCER_HANDOFF_REQUIRED: fast-draft candidate(s) present without "
            "--producer-handoff: " + ", ".join(candidates)
        )
        return result

    from cumcm_lab.contracts.handoff import verify_handoff

    for value in values:
        try:
            path = resolve_handoff_path(repo, value)
            document = json.loads(path.read_text(encoding="utf-8"))
            producer = document.get("producer") if isinstance(document, dict) else None
            module = (
                PRODUCER_ADAPTER_MODULES.get(producer)
                if isinstance(producer, str)
                else None
            )
            if module:
                importlib.import_module(module)
            consumed = producer_handoff_inputs(path)
        except ImportError as exc:
            record = handoff_refusal(
                value, "PRODUCER_HANDOFF_ADAPTER_UNAVAILABLE", [str(exc)]
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            record = handoff_refusal(value, handoff_failure_code(str(exc)), [str(exc)])
        else:
            verification = verify_handoff(
                repo, path, purpose=HANDOFF_PURPOSE, actual_inputs=consumed
            )
            passed = verification.get("passed") is True
            record = {
                "path": path.relative_to(repo).as_posix(),
                "handoff_id": document.get("handoff_id"),
                "task_id": document.get("task_id"),
                "producer": verification.get("producer"),
                "capability": verification.get("capability"),
                "purpose": verification.get("purpose"),
                "gate_owner": verification.get("gate_owner"),
                "verification_id": verification.get("verification_id"),
                "verification_status": verification.get("verification_status"),
                "verification_record": verification.get("verification_record"),
                "gates_revalidated": list(verification.get("gates_revalidated", [])),
                "consumed_inputs": [row["path"] for row in consumed],
                "passed": passed,
                "failure_code": None if passed else "PRODUCER_HANDOFF_NOT_VERIFIED",
                "findings": [str(item) for item in verification.get("findings", [])],
            }
        result["handoffs"].append(record)

    for row in result["handoffs"]:
        result["findings"].extend(row["findings"])
    failed = [row for row in result["handoffs"] if row["passed"] is not True]
    result["passed"] = not failed
    if failed:
        result["failure_code"] = failed[0]["failure_code"]
        result["verification_status"] = failed[0]["verification_status"]
    else:
        result["verification_status"] = "VERIFIED"
    primary = result["handoffs"][0]
    for key in ("path", "verification_id", "producer", "capability"):
        result[key] = primary[key]
    return result


def approval_binding_evidence(
    approval: dict[str, Any],
    *,
    validator: Any,
    approval_sha256_before: str,
    approval_sha256_after: str,
    before: dict[str, str],
    after: dict[str, str],
    consumed_paths: set[str],
) -> dict[str, Any]:
    """Derive the Paper Strategy approval binding from re-checked hashes.

    The authoritative validator is called for its verdict only: a mismatch is
    captured as evidence instead of being replaced by a constant.
    """

    approved = approval.get("approved_artifacts")
    approved_paths = set(approved) if isinstance(approved, dict) else set()
    evidence: dict[str, Any] = {
        "approval_unchanged": approval_sha256_before == approval_sha256_after,
        "approval_sha256_before": approval_sha256_before,
        "approval_sha256_after": approval_sha256_after,
        "approved_artifact_count": len(approved_paths),
        "consumed_input_count": len(consumed_paths),
        "covers_all_consumed_inputs": consumed_paths <= approved_paths,
        "frozen_inputs_unchanged": before == after,
        "hash_binding_verified": False,
        "hash_binding_error": None,
    }
    try:
        validator(approval, actual_sha256={**before, **after})
        evidence["hash_binding_verified"] = True
    except ValueError as exc:
        evidence["hash_binding_error"] = str(exc)
    return evidence


def derive_paper_strategy_approval_bound(evidence: dict[str, Any]) -> bool:
    """Fail-closed: the binding holds only while every derived condition holds."""

    return bool(
        evidence.get("approval_unchanged") is True
        and evidence.get("hash_binding_verified") is True
        and evidence.get("covers_all_consumed_inputs") is True
        and evidence.get("frozen_inputs_unchanged") is True
    )


def ai_use_completion(
    candidate: Path, outputs: tuple[Path, ...] | list[Path], status: str
) -> dict[str, Any]:
    """Require the AI-use disclosure artifacts, not merely an attempted call."""

    produced = {
        path.relative_to(candidate).as_posix() for path in outputs if path.is_file()
    }
    required = (
        (AI_USE_DIRECTORY / AI_USE_DETAIL_NAME).as_posix(),
        (AI_USE_DIRECTORY / AI_USE_REVIEW_NAME).as_posix(),
    )
    rows: list[dict[str, Any]] = []
    for relative in required:
        path = candidate / relative
        present = path.is_file() and path.stat().st_size > 0
        row: dict[str, Any] = {
            "path": relative,
            "present": present,
            "produced_by_run": relative in produced,
            "size_bytes": path.stat().st_size if path.is_file() else 0,
            "sha256": sha256(path) if path.is_file() else None,
        }
        if relative.endswith(AI_USE_DETAIL_NAME) and present:
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                lines = []
            heading = lines[0] if lines else None
            row["heading"] = heading
            row["heading_ok"] = heading == AI_USE_DETAIL_HEADING
        rows.append(row)
    detail = rows[0]
    present = all(
        row["present"] is True and row["produced_by_run"] is True for row in rows
    ) and detail.get("heading_ok") is True
    return {
        "required": list(required),
        "artifacts": rows,
        "present": present,
        "status": status,
        "human_confirmed": status == "HUMAN_CONFIRMED",
        "delivery_complete": present and status == "HUMAN_CONFIRMED",
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        # The integrity proof carries Chinese artifact paths; a console encoding
        # must never decide whether a refusal is reported.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="Bridge frozen modeling evidence to a qimen-typesetter candidate"
    )
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--math-paper-skill", required=True)
    parser.add_argument("--paper-strategy-approval", required=True)
    parser.add_argument("--paper-content", required=True, help="Approved self-contained LaTeX")
    parser.add_argument("--realization-config", help="Optional backend configuration JSON")
    parser.add_argument("--result", required=True)
    parser.add_argument("--claim-ledger", required=True)
    parser.add_argument("--manifest", action="append", required=True)
    parser.add_argument("--source-fact", action="append", default=[])
    parser.add_argument("--model-file", action="append", default=[])
    parser.add_argument("--assumption-file", action="append", default=[])
    parser.add_argument("--key-result", action="append", default=[])
    parser.add_argument("--label", default="posthoc-benchmark")
    parser.add_argument(
        "--producer-handoff",
        action="append",
        default=None,
        help=(
            "Upstream producer handoff manifest (manifest_kind=producer-handoff), "
            "repeatable. Required as soon as the project holds a fast-draft "
            "candidate; every manifest is re-verified with purpose=delivery before "
            "qimen-typesetter is handed anything."
        ),
    )
    args = parser.parse_args()

    repo = Path(args.repo_root).resolve()
    if not repo.is_dir():
        raise NotADirectoryError(repo)
    candidate = repo_dir(repo, args.candidate, "candidate")
    if candidate.exists() and any(candidate.iterdir()):
        raise FileExistsError(f"candidate must be absent or empty: {candidate}")

    math_skill = Path(args.math_paper_skill).resolve()
    math_files = [
        math_skill / "SKILL.md",
        math_skill / "scripts" / "checks" / "run_stage_gate.py",
        math_skill / "scripts" / "checks" / "check_result_ranges.py",
        math_skill / "scripts" / "checks" / "check_result_consistency.py",
        math_skill / "scripts" / "latex" / "latex_runtime.py",
    ]
    if not all(path.is_file() for path in math_files):
        raise FileNotFoundError("qimen-typesetter required entry files are missing")

    sys.path.insert(0, str(repo / "src"))
    from cumcm_lab.paper_strategy.authority import (
        assert_realization_backend_config, validate_approved_artifact_hashes,
        validate_delivery_candidate, validate_paper_strategy_approval,
    )
    from cumcm_lab.reporting.paper_renderer import realize_approved_content

    approval_path = repo_file(
        repo, args.paper_strategy_approval, "Paper Strategy approval"
    )
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    approval_sha256_before = sha256(approval_path)
    validate_paper_strategy_approval(approval)
    backend_config = json.loads(repo_file(
        repo, args.realization_config, "realization config"
    ).read_text(encoding="utf-8")) if args.realization_config else {}
    assert_realization_backend_config(backend_config)
    role_paths = {
        "paper_content": [repo_file(repo, args.paper_content, "approved paper content")],
        "result": [repo_file(repo, args.result, "result")],
        "claim_ledger": [repo_file(repo, args.claim_ledger, "claim ledger")],
        "manifest": [repo_file(repo, value, "manifest") for value in args.manifest],
        "source_fact": [
            repo_file(repo, value, "source fact") for value in args.source_fact
        ],
        "model": [repo_file(repo, value, "model file") for value in args.model_file],
        "assumption": [
            repo_file(repo, value, "assumption file")
            for value in args.assumption_file
        ],
    }
    if (
        not role_paths["source_fact"]
        or not role_paths["model"]
        or not role_paths["assumption"]
    ):
        raise ValueError("source facts, model files, and assumption files are required")
    upstream = sorted(
        {path for paths in role_paths.values() for path in paths},
        key=lambda item: item.as_posix(),
    )
    upstream_inventory_hash_before = inventory_hash(upstream, repo)
    before = {path.relative_to(repo).as_posix(): sha256(path) for path in upstream}
    math_before = {
        path.relative_to(math_skill).as_posix(): sha256(path) for path in math_files
    }

    validate_approved_artifact_hashes(approval, actual_sha256=before)

    # Upstream producer handoff consumption.  The gate is resolved before any
    # approved content is projected, so a refused handoff can never reach the
    # typesetter hand-off below.
    producer_handoff = verify_producer_handoffs(
        repo, list(args.producer_handoff or []), fast_draft_candidates(repo)
    )
    handoff_blocked = (
        producer_handoff["required"] and producer_handoff["passed"] is not True
    )

    result_document = json.loads(
        role_paths["result"][0].read_text(encoding="utf-8")
    )
    key_values, key_pointers = parse_key_results(args.key_result, result_document)
    claim_document = json.loads(
        role_paths["claim_ledger"][0].read_text(encoding="utf-8")
    )

    content = role_paths["paper_content"][0]
    realization = realize_approved_content(
        source=content, source_key=content.relative_to(repo).as_posix(),
        output=candidate / "论文/main.tex", approval=approval, config=backend_config,
    )
    snapshots: list[dict[str, Any]] = []
    for role, paths in role_paths.items():
        for source in paths:
            relative = source.relative_to(repo)
            target = candidate / "delivery" / "source-snapshots" / role / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            snapshots.append(
                {
                    "role": role,
                    "source": relative.as_posix(),
                    "snapshot": target.relative_to(candidate).as_posix(),
                    "sha256": sha256(source),
                    "snapshot_sha256": sha256(target),
                }
            )

    source_fact_expected = result_document.get("source_fact_documents", {})
    source_fact_checks: dict[str, dict[str, Any]] = {}
    for path in role_paths["source_fact"]:
        fact_document = json.loads(path.read_text(encoding="utf-8"))
        actual = canonical_hash(fact_document)
        expected = source_fact_expected.get(path.stem)
        source_fact_checks[path.stem] = {
            "expected_semantic_hash": expected,
            "actual_semantic_hash": actual,
            "matches": expected == actual,
        }

    from cumcm_lab.paper_strategy.artifact_profiles import (
        paper_artifact_metadata,
    )
    from cumcm_lab.paper_strategy.ai_use_compliance import generate_ai_use_delivery

    profile = paper_artifact_metadata(
        profile="benchmark", project_state="VALIDATED", human_confirmations=()
    )
    final_results = {
        "schema_version": 1,
        "adapter": "qimen-delivery",
        "label": args.label,
        "source_result_sha256": sha256(role_paths["result"][0]),
        "source_result_evidence_class": result_document.get("evidence_class"),
        "results": key_values,
        "source_pointers": key_pointers,
        "claim_consistency": result_document.get("claim_consistency"),
        "limitations": result_document.get("limitations", []),
        "paper_artifact_profile": profile,
    }
    write_json(candidate / RESULTS_PROJECTION_PATH, final_results)

    result_lines = [
        "# 冻结建模结果交付视图",
        "",
        "本文件由冻结结果按 JSON Pointer 机械投影，不重新求解、不改数值。",
        "",
        "| 结果键 | 源 JSON Pointer | 原值 |",
        "|---|---|---:|",
    ]
    for name, value in key_values.items():
        result_lines.append(
            f"| `{name}` | `{key_pointers[name]}` | "
            f"{json.dumps(value, ensure_ascii=False)} |"
        )
    result_lines.extend(
        [
            "",
            "现有 Claim Ledger 与 claim-consistency findings 均原样保留。"
            "该候选仅供 benchmark technical paper 后验交付，不代表作者确认或可提交状态。",
            "",
        ]
    )
    result_md = candidate / "QALL" / "result.md"
    result_md.parent.mkdir(parents=True, exist_ok=True)
    result_md.write_text("\n".join(result_lines), encoding="utf-8")
    ai_outputs, ai_use_status = generate_ai_use_delivery(
        project=repo,
        ledger=claim_document,
        output_dir=candidate / AI_USE_DIRECTORY,
        paper_path=result_md,
        create_confirmation_template=False,
    )
    ai_use = ai_use_completion(candidate, ai_outputs, ai_use_status)

    handoff = {
        "schema_version": 1,
        # Delivery's own staging manifest.  The frozen 1.0.1 path and fields stay
        # untouched; this marker keeps it apart from an upstream producer handoff.
        "manifest_kind": DELIVERY_MANIFEST_KIND,
        "adapter": "qimen-delivery",
        "paper_strategy_approval": approval,
        "realization": realization,
        "direction": "frozen-modeling-results-to-qimen-typesetter",
        "truth_source": role_paths["result"][0].relative_to(repo).as_posix(),
        "manifest_role": "frozen_evidence_inputs",
        "claim_ledger_state": (
            "empty_template_preserved"
            if not claim_document.get("claims")
            else "preserved"
        ),
        "paper_artifact_profile": profile,
        "artifacts": snapshots,
        "source_fact_semantic_hashes": source_fact_checks,
        "key_result_pointers": key_pointers,
        "ai_use_status": ai_use_status,
        "ai_use_artifacts": [
            path.relative_to(candidate).as_posix() for path in ai_outputs
        ],
        "producer_handoff_verifications": [
            {
                "path": row["path"],
                "handoff_id": row["handoff_id"],
                "task_id": row["task_id"],
                "producer": row["producer"],
                "capability": row["capability"],
                "verification_id": row["verification_id"],
                "verification_status": row["verification_status"],
                "passed": row["passed"],
                "failure_code": row["failure_code"],
            }
            for row in producer_handoff["handoffs"]
        ],
    }
    write_json(candidate / DELIVERY_HANDOFF_PATH, handoff)

    validate_delivery_candidate(candidate)
    checks_dir = candidate / DELIVERY_DIRECTORY / "math-paper-checks"
    if handoff_blocked:
        # No upstream handoff, no typesetter hand-off: the frozen candidate stays
        # unhanded and the refusal is recorded with a stable failure code.
        refusal = producer_handoff["failure_code"]
        typesetter_handoff = {
            "attempted": False,
            "skipped_reason": refusal,
            "message": (
                "upstream producer handoff was not verified; the frozen candidate is "
                "not handed to qimen-typesetter"
            ),
        }
        init = refused_command(
            [sys.executable, str(math_skill / "scripts/checks/run_stage_gate.py"),
             "--project", str(candidate), "--init"], refusal,
        )
        ranges = refused_command(
            [sys.executable, str(math_skill / "scripts" / "checks" / "check_result_ranges.py"),
             "--project", str(candidate), "--output",
             str(checks_dir / "check_result_ranges.json")], refusal,
        )
        consistency = refused_command(
            [sys.executable, str(math_skill / "scripts" / "checks" / "check_result_consistency.py"),
             "--project", str(candidate), "--output",
             str(checks_dir / "check_result_consistency.json")], refusal,
        )
        latex_probe = refused_command(
            [sys.executable, str(math_skill / "scripts" / "latex" / "latex_runtime.py"),
             "probe", "--project", str(candidate), "--output",
             str(checks_dir / "latex_probe.json")], refusal,
        )
    else:
        typesetter_handoff = {"attempted": True, "skipped_reason": None, "message": None}
        init = command(
            [sys.executable, str(math_skill / "scripts/checks/run_stage_gate.py"),
             "--project", str(candidate), "--init"], cwd=repo,
        )
        if init["returncode"] != 0:
            raise RuntimeError(f"qimen-typesetter init failed: {init['stdout']}")
        ranges = command(
            [
                sys.executable,
                str(math_skill / "scripts" / "checks" / "check_result_ranges.py"),
                "--project",
                str(candidate),
                "--output",
                str(checks_dir / "check_result_ranges.json"),
            ],
            cwd=repo,
        )
        consistency = command(
            [
                sys.executable,
                str(
                    math_skill
                    / "scripts"
                    / "checks"
                    / "check_result_consistency.py"
                ),
                "--project",
                str(candidate),
                "--output",
                str(checks_dir / "check_result_consistency.json"),
            ],
            cwd=repo,
        )
        latex_probe = command(
            [
                sys.executable,
                str(math_skill / "scripts" / "latex" / "latex_runtime.py"),
                "probe",
                "--project",
                str(candidate),
                "--output",
                str(checks_dir / "latex_probe.json"),
            ],
            cwd=repo,
        )

    after = {path.relative_to(repo).as_posix(): sha256(path) for path in upstream}
    math_after = {
        path.relative_to(math_skill).as_posix(): sha256(path) for path in math_files
    }
    upstream_inventory_hash_after = inventory_hash(upstream, repo)
    snapshot_ok = all(
        row["sha256"] == row["snapshot_sha256"] for row in snapshots
    )
    role_ok = {
        role: all(before[path.relative_to(repo).as_posix()] == sha256(path) for path in paths)
        and all(
            row["sha256"] == row["snapshot_sha256"]
            for row in snapshots
            if row["role"] == role
        )
        for role, paths in role_paths.items()
    }
    projected = json.loads(
        (candidate / RESULTS_PROJECTION_PATH).read_text(encoding="utf-8")
    )["results"]
    key_results_unchanged = projected == key_values and all(
        json_pointer(result_document, pointer) == projected[name]
        for name, pointer in key_pointers.items()
    )
    math_consumed = ranges["returncode"] == 0 and consistency["returncode"] == 0
    source_facts_match = all(
        item["matches"] for item in source_fact_checks.values()
    )
    # The approval binding is derived from re-checked hashes, never asserted.
    approval_evidence = approval_binding_evidence(
        approval,
        validator=validate_approved_artifact_hashes,
        approval_sha256_before=approval_sha256_before,
        approval_sha256_after=sha256(approval_path),
        before=before,
        after=after,
        consumed_paths={path.relative_to(repo).as_posix() for path in upstream},
    )
    paper_strategy_approval_bound = derive_paper_strategy_approval_bound(
        approval_evidence
    )
    validate_delivery_candidate(candidate)
    delivery_candidate_ready = all(
        (
            before == after,
            snapshot_ok,
            role_ok["model"],
            role_ok["assumption"],
            role_ok["claim_ledger"],
            role_ok["manifest"],
            key_results_unchanged,
            source_facts_match,
            math_consumed,
            math_before == math_after,
            init["returncode"] == 0,
            latex_probe["returncode"] == 0,
            paper_strategy_approval_bound,
            ai_use["present"],
            not handoff_blocked,
        )
    )
    proof = {
        "schema_version": 1,
        "delivery_candidate_ready": delivery_candidate_ready,
        "submission_ready": False,
        "paper_strategy_approval_bound": paper_strategy_approval_bound,
        "paper_strategy_approval_evidence": approval_evidence,
        "canonical_paper_authority": "paper_strategy",
        "realization": realization,
        "model_definition_unchanged": role_ok["model"],
        "assumptions_unchanged": role_ok["assumption"] and source_facts_match,
        "key_results_unchanged": key_results_unchanged,
        "claim_ledger_unchanged": role_ok["claim_ledger"],
        "manifest_unchanged": role_ok["manifest"],
        "upstream_frozen_files_unchanged": before == after,
        "source_snapshots_byte_identical": snapshot_ok,
        "math_paper_cn_consumed": math_consumed,
        "math_paper_upstream_unchanged": math_before == math_after,
        "upstream_inventory_before": before,
        "upstream_inventory_after": after,
        "upstream_inventory_hash_before": upstream_inventory_hash_before,
        "upstream_inventory_hash_after": upstream_inventory_hash_after,
        "math_paper_inventory_before": math_before,
        "math_paper_inventory_after": math_after,
        "claim_ledger_sha256": sha256(role_paths["claim_ledger"][0]),
        "claim_ledger_state": handoff["claim_ledger_state"],
        "claim_consistency_preserved": final_results["claim_consistency"],
        "source_fact_semantic_hashes": source_fact_checks,
        "key_results": key_values,
        "key_result_pointers": key_pointers,
        "ai_use_status": ai_use_status,
        "ai_use_human_confirmed": ai_use["human_confirmed"],
        "ai_use_detail_present": ai_use["present"],
        "ai_use_delivery_complete": ai_use["delivery_complete"],
        "ai_use_requirements": ai_use,
        "producer_handoff": producer_handoff,
        "typesetter_handoff": typesetter_handoff,
        "math_paper_init": init,
        "math_paper_checks": {"ranges": ranges, "consistency": consistency},
        "latex_probe": {
            "returncode": latex_probe["returncode"],
            "report": "delivery/math-paper-checks/latex_probe.json",
            "blocking": False,
            "full_pdf_compile_attempted": False,
        },
    }
    write_json(candidate / INTEGRITY_PROOF_PATH, proof)
    if not delivery_candidate_ready:
        if handoff_blocked:
            print("DELIVERY_REFUSED = " + str(producer_handoff["failure_code"]))
        print(json.dumps(proof, ensure_ascii=False, indent=2))
        return 1
    print(f"delivery_candidate={candidate}")
    print("DELIVERY_ADAPTER_READY_FOR_POSTHOC_2020B = TRUE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
