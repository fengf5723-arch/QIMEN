"""Immutable RAW_USER_INSIGHT freeze.

The original user text is written once, hashed, and never rewritten.  Formal
interpretation is a downstream record that must keep a pointer to the frozen
original.  Replacing the original with a system-generated idea is refused.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..math_intuition.human_insight import (
    InsightProvenance,
    InsightTrigger,
    capture_raw_user_insight,
    expose_thinking_opportunity,
)
from .io import sha256_bytes, utc_now, write_json, write_text

INSIGHT_IMMUTABLE = "INSIGHT_IMMUTABLE"
RAW_USER_INSIGHT_FILENAME = "original.txt"
FROZEN_RECORD = "RAW_USER_INSIGHT.json"
FORMAL_RECORD = "formalization.json"


class InsightFreezeError(ValueError):
    """Raised when the original insight would be mutated or is missing."""


def _dir(run_dir: Path) -> Path:
    return Path(run_dir) / "insight"


def freeze_raw_user_insight(
    run_dir: Path,
    *,
    insight_id: str,
    original_text: str,
    source_path: str | None = None,
    observed_structure: str = "user-supplied core modelling idea",
    standard_method: str = "problem-specific baseline",
    allow_empty: bool = False,
) -> dict[str, Any]:
    """Freeze the user's exact text.  A second freeze with different bytes fails."""

    text = original_text.replace("\r\n", "\n")
    if not insight_id.strip():
        raise InsightFreezeError("INSIGHT_ID_REQUIRED")
    if not text.strip() and not allow_empty:
        raise InsightFreezeError("RAW_USER_INSIGHT_REQUIRED")
    folder = _dir(run_dir)
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / RAW_USER_INSIGHT_FILENAME
    digest = sha256_bytes(text.encode("utf-8"))
    if original.is_file():
        existing = original.read_bytes()
        existing_digest = sha256_bytes(existing)
        if existing_digest != digest:
            raise InsightFreezeError(
                f"{INSIGHT_IMMUTABLE}: existing={existing_digest} incoming={digest}"
            )
        return load_frozen_insight(run_dir)

    if not text.strip():
        write_text(original, text)
        payload = {"schema_version": 1, "insight_id": insight_id, "raw_user_insight": text, "original_sha256": digest, "provenance": {"origin": "NOT_PROVIDED"}, "downstream_references": []}
        write_json(folder / FROZEN_RECORD, payload)
        return payload

    opportunity = expose_thinking_opportunity(
        structure_probe_id=f"{insight_id}-probe",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure=observed_structure,
        why_unusual="the user proposed a structural change to the default search",
        standard_method=standard_method,
        redundant_constrained_or_unexplained="pending comparison with a problem-specific baseline",
        question_for_user="record the user's original idea without rewriting it",
        mode="competition",
        user_insight_present=True,
        high_value=True,
    )
    record = capture_raw_user_insight(
        opportunity, insight_id=insight_id, raw_user_insight=text
    )
    write_text(original, text)
    payload = {
        "schema_version": 1,
        "insight_id": record.insight_id,
        "frozen_at": utc_now(),
        "original_filename": RAW_USER_INSIGHT_FILENAME,
        "original_sha256": digest,
        "source_path": source_path,
        "provenance": {
            "origin": InsightProvenance.USER_ORIGINATED.value,
            "workflow_state": record.workflow_state.value,
            "status": record.status.value,
        },
        "raw_user_insight": text,
        "downstream_references": [],
    }
    write_json(folder / FROZEN_RECORD, payload)
    write_text(folder / "FROZEN.sha256", digest + "\n")
    return payload


def load_frozen_insight(run_dir: Path) -> dict[str, Any]:
    folder = _dir(run_dir)
    record_path = folder / FROZEN_RECORD
    original = folder / RAW_USER_INSIGHT_FILENAME
    if not record_path.is_file() or not original.is_file():
        raise InsightFreezeError("RAW_USER_INSIGHT_MISSING")
    payload = __import__("json").loads(record_path.read_text(encoding="utf-8"))
    actual = sha256_bytes(original.read_bytes())
    declared = str(payload.get("original_sha256", ""))
    if actual != declared or sha256_bytes(str(payload.get("raw_user_insight", "")).encode("utf-8")) != actual:
        raise InsightFreezeError(f"INSIGHT_HASH_MISMATCH:{declared}:{actual}")
    return payload


def attach_downstream(run_dir: Path, *, kind: str, path: str, sha256: str) -> dict[str, Any]:
    payload = load_frozen_insight(run_dir)
    refs = list(payload.get("downstream_references") or [])
    refs.append({"kind": kind, "path": path, "sha256": sha256, "attached_at": utc_now()})
    payload["downstream_references"] = refs
    write_json(_dir(run_dir) / FROZEN_RECORD, payload)
    return payload


def write_formalization(
    run_dir: Path,
    *,
    mathematical_translation: str,
    structural_claim: str,
    delta_from_baseline: str,
    symbols: list[dict[str, str]],
    equations: list[str],
    algorithm_steps: list[str],
    assumptions: list[str],
    alternative_formalizations: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Write a formal reading.  Never overwrites original.txt."""

    frozen = load_frozen_insight(run_dir)
    alts = list(alternative_formalizations or [])
    payload = {
        "schema_version": 1,
        "insight_id": frozen["insight_id"],
        "original_sha256": frozen["original_sha256"],
        "formalized_at": utc_now(),
        "provenance": InsightProvenance.AGENT_FORMALIZED_USER_INSIGHT.value,
        "mathematical_translation": mathematical_translation,
        "structural_claim": structural_claim,
        "delta_from_baseline": delta_from_baseline,
        "symbols": symbols,
        "equations": equations,
        "algorithm_steps": algorithm_steps,
        "assumptions": assumptions,
        "alternative_formalizations": alts,
        "needs_human": bool(alts),
        "human_gate": "model-direction" if alts else None,
    }
    path = _dir(run_dir) / FORMAL_RECORD
    write_json(path, payload)
    attach_downstream(
        run_dir,
        kind="formalization",
        path="insight/" + FORMAL_RECORD,
        sha256=sha256_bytes(path.read_bytes()),
    )
    return payload
