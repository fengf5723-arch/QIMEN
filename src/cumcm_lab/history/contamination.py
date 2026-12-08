"""Small retrieval guard for assisted use and honest clean holdouts."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence


class RetrievalMode(str, Enum):
    """Knowledge retrieval modes supported by the local history layer."""

    ASSISTED_COMPETITION = "assisted_competition"
    CLEAN_HOLDOUT = "clean_holdout"


@dataclass(frozen=True, slots=True)
class BlockedKnowledge:
    record_id: str
    source_problem: str | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "source_problem": self.source_problem,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class ContaminationAudit:
    mode: RetrievalMode
    holdout_problem: str | None
    allowed: tuple[dict[str, Any], ...]
    blocked: tuple[BlockedKnowledge, ...]
    contamination_risk: bool
    clean_holdout_eligible: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "holdout_problem": self.holdout_problem,
            "contamination_risk": self.contamination_risk,
            "clean_holdout_eligible": self.clean_holdout_eligible,
            "blocked": [item.to_dict() for item in self.blocked],
            "results": list(self.allowed),
        }


def normalize_problem_id(value: str | None) -> str | None:
    """Normalize common forms such as 2020B or CUMCM-2020-B."""

    if value is None or not str(value).strip():
        return None
    normalized = re.sub(r"[\s_]+", "-", str(value).strip().upper())
    match = re.search(r"((?:19|20)\d{2})-?([A-F])(?:题)?$", normalized)
    if match is None:
        return None
    return f"CUMCM-{match.group(1)}-{match.group(2)}"


def apply_contamination_policy(
    records: Sequence[Mapping[str, Any]],
    *,
    mode: RetrievalMode | str,
    holdout_problem: str | None = None,
) -> ContaminationAudit:
    """Filter same-problem or unlocatable history in clean-holdout mode."""

    selected_mode = RetrievalMode(mode)
    normalized_holdout = normalize_problem_id(holdout_problem)
    if selected_mode is RetrievalMode.CLEAN_HOLDOUT and normalized_holdout is None:
        raise ValueError(
            "CLEAN_HOLDOUT requires a recognizable holdout problem such as CUMCM-2021-B"
        )
    allowed: list[dict[str, Any]] = []
    blocked: list[BlockedKnowledge] = []
    for position, source in enumerate(records):
        record = dict(source)
        record_id = str(
            record.get("id")
            or record.get("stable_id")
            or f"record-{position + 1}"
        )
        source_type = str(record.get("source_type", "DERIVED_SUMMARY")).upper()
        source_problem = normalize_problem_id(record.get("source_problem"))
        if source_problem is None:
            year = record.get("year")
            code = record.get("problem_code")
            if year and code:
                source_problem = normalize_problem_id(f"{year}{code}")
        historical = source_type == "HISTORICAL_CUMCM"
        same_allowed_raw = record.get("same_problem_holdout_allowed")
        same_allowed = (
            bool(same_allowed_raw)
            if same_allowed_raw is not None
            else not historical
        )
        record["source_type"] = source_type
        record["source_problem"] = source_problem
        record["same_problem_holdout_allowed"] = same_allowed
        if selected_mode is RetrievalMode.ASSISTED_COMPETITION:
            allowed.append(record)
            continue
        reason: str | None = None
        if not same_allowed and source_problem is None:
            reason = "UNKNOWN_PROBLEM_ORIGIN"
        elif not same_allowed and source_problem == normalized_holdout:
            reason = "SAME_PROBLEM_HISTORY"
        if reason is None:
            allowed.append(record)
        else:
            blocked.append(BlockedKnowledge(record_id, source_problem, reason))
    return ContaminationAudit(
        mode=selected_mode,
        holdout_problem=normalized_holdout,
        allowed=tuple(allowed),
        blocked=tuple(blocked),
        contamination_risk=bool(blocked),
        clean_holdout_eligible=(
            selected_mode is RetrievalMode.CLEAN_HOLDOUT
            and all(
                normalize_problem_id(item.get("source_problem"))
                != normalized_holdout
                or bool(item.get("same_problem_holdout_allowed"))
                for item in allowed
            )
        ),
    )


def load_curated_knowledge(path: Path) -> tuple[dict[str, Any], ...]:
    """Load the lightweight curated index and reject unknown future versions."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("Unsupported external mathematical knowledge index version")
    capsules = payload.get("capsules")
    if not isinstance(capsules, list):
        raise ValueError("External mathematical knowledge index needs capsules[]")
    required = {
        "id",
        "knowledge_type",
        "source_type",
        "source_path",
        "source_problem",
        "confidence",
        "known_risks",
        "runtime_trust",
        "same_problem_holdout_allowed",
    }
    checked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for capsule in capsules:
        if not isinstance(capsule, dict) or not required.issubset(capsule):
            raise ValueError("Every knowledge capsule must contain provenance and holdout fields")
        capsule_id = str(capsule["id"])
        if not capsule_id or capsule_id in seen:
            raise ValueError("Knowledge capsule ids must be unique and non-empty")
        seen.add(capsule_id)
        if (
            capsule["source_type"] == "HISTORICAL_CUMCM"
            and capsule["source_problem"] is not None
            and capsule["same_problem_holdout_allowed"] is not False
        ):
            raise ValueError("Located historical CUMCM knowledge must fail closed for same-problem holdout")
        checked.append(dict(capsule))
    return tuple(checked)


def retrieve_curated_knowledge(
    path: Path,
    *,
    mode: RetrievalMode | str,
    holdout_problem: str | None = None,
    topics: Sequence[str] = (),
) -> ContaminationAudit:
    """Query curated capsules and apply the same contamination guard."""

    capsules = load_curated_knowledge(path)
    wanted = {str(item).strip().lower() for item in topics if str(item).strip()}
    selected = [
        capsule
        for capsule in capsules
        if not wanted
        or str(capsule.get("topic", "")).lower() in wanted
        or wanted.intersection(
            str(item).lower() for item in capsule.get("tags", [])
        )
    ]
    return apply_contamination_policy(
        selected,
        mode=mode,
        holdout_problem=holdout_problem,
    )
