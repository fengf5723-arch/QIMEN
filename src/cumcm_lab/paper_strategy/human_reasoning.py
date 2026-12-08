"""Non-overwriting author prompts and H1-H6 evidence gates."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

from .config import atomic_write_object, load_json_object, utc_now
from .h4_contracts import assessment_from_h4_view, normalize_h4_payload
from .h5_contracts import normalize_h5_decision
from .h6_contracts import assessment_from_h6_view, normalize_h6_payload
from .types import GateAssessment, HumanEntry


GATE_PROMPTS: dict[str, tuple[str, ...]] = {
    "H1": (
        "本问真正需要解决的核心矛盾是什么？",
        "最终必须交付什么结果？",
        "最不能忽略的现实条件是什么？",
        "什么结果会明显不符合现实？",
    ),
    "H2": (
        "关键假设是什么，为什么需要它？",
        "该假设的现实依据、可能偏差以及接受/修改/拒绝意见是什么？",
    ),
    "H3": (
        "候选模型和选择标准是什么？",
        "最终选择哪个模型，为什么放弃其他模型？",
        "最终模型需要承担什么缺点？",
    ),
    "H4": (
        "最重要和最意外的结果分别是什么？",
        "这些结果的现实解释是什么？",
        "哪些结论稳定、哪些敏感，适用和不可推广范围是什么？",
    ),
    "H5": (
        "原方法的具体缺点和针对性改进是什么？",
        "改进前后证据、增加代价和适用范围是什么？",
        "该改进是否值得写成创新？若没有可验证创新，请明确说明。",
    ),
    "H6": (
        "摘要必须保留的核心结果是什么？",
        "论文主要贡献和最重要限制是什么？",
        "最终结论应使用什么强度？",
    ),
}

GATE_DIRECTORY = {
    "H1": "problem-understanding",
    "H2": "assumptions",
    "H3": "model-choices",
    "H4": "result-interpretations",
    "H5": "innovations",
    "H6": "final-conclusions",
}


def gate_file(project: Path, question_id: str, gate_id: str) -> Path:
    return project / "human" / GATE_DIRECTORY[gate_id] / f"{question_id}.yaml"


def prepare_human_prompts(project: Path, question_id: str) -> tuple[Path, ...]:
    """Create blank prompts only; never replace or infer an author response."""
    now = utc_now()
    created: list[Path] = []
    for gate_id, prompts in GATE_PROMPTS.items():
        path = gate_file(project, question_id, gate_id)
        if path.exists():
            continue
        entries = [
            HumanEntry(
                entry_id=f"{question_id}-{gate_id}-{index:02d}",
                question_id=question_id,
                section=gate_id,
                prompt=prompt,
                author_response="",
                source="human",
                created_at=now,
                modified_at=now,
                confirmed=False,
                used_in_paper=False,
            ).to_dict()
            for index, prompt in enumerate(prompts, start=1)
        ]
        payload: dict[str, object] = {"gate_id": gate_id, "entries": entries}
        if gate_id == "H5":
            payload.update({"innovations": [], "no_verifiable_innovation": False})
        atomic_write_object(path, payload)
        created.append(path)
    return tuple(created)


def load_gate_entries(project: Path, question_id: str, gate_id: str) -> list[HumanEntry]:
    path = gate_file(project, question_id, gate_id)
    if not path.is_file():
        return []
    payload = load_json_object(path)
    values = payload.get("entries")
    if not isinstance(values, list):
        raise ValueError(f"{path} has no entries array.")
    normalized_values = []
    for item in values:
        if not isinstance(item, dict):
            continue
        normalized = dict(item)
        if normalized.get("confirmed") is not True:
            normalized.setdefault("author_response", "")
            normalized.setdefault("source", "imported_note")
            normalized.setdefault("created_at", "")
            normalized.setdefault("modified_at", "")
            normalized.setdefault("used_in_paper", False)
        normalized_values.append(normalized)
    entries = [HumanEntry.from_dict(item) for item in normalized_values]
    if len(entries) != len(values):
        raise ValueError(f"{path} contains a non-object entry.")
    return entries


def _real_h1_h3_entries(
    project: Path, question_id: str, gate_id: str,
) -> list[HumanEntry] | None:
    """Read one hash-bound real H1-H3 response, or defer to the legacy gate."""

    if gate_id not in {"H1", "H2", "H3"}:
        return None
    path = gate_file(project, question_id, gate_id)
    if not path.is_file():
        return None
    payload = load_json_object(path)
    if "schema_version" not in payload or "status" not in payload:
        return None
    if (
        payload.get("schema_version") != 1
        or payload.get("gate_id") != gate_id
        or payload.get("question_id") != question_id
        or payload.get("status") != "confirmed"
        or payload.get("source") != "human"
        or payload.get("confirmation_method") != "direct_author_chat"
        or payload.get("author_response_status") != "confirmed"
    ):
        return []
    values = payload.get("entries")
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        return []
    raw_entry = values[0]
    response = raw_entry.get("author_response")
    source_artifact = raw_entry.get("source_artifact")
    source_sha = raw_entry.get("source_sha256")
    response_sha = raw_entry.get("response_sha256")
    if (
        raw_entry.get("entry_id") != f"{question_id}-{gate_id}-01"
        or raw_entry.get("question_id") != question_id
        or raw_entry.get("section") != gate_id
        or raw_entry.get("confirmed") is not True
        or raw_entry.get("source") != "human"
        or not isinstance(response, str)
        or not response.strip()
        or not isinstance(source_artifact, str)
        or not isinstance(source_sha, str)
        or not isinstance(response_sha, str)
        or payload.get("source_artifact") != source_artifact
        or payload.get("source_sha256") != source_sha
    ):
        return []
    archive = (project / source_artifact).resolve()
    try:
        archive.relative_to(project.resolve())
    except ValueError:
        return []
    if (
        not archive.is_file()
        or hashlib.sha256(archive.read_bytes()).hexdigest() != source_sha
        or hashlib.sha256(response.encode("utf-8")).hexdigest() != response_sha
    ):
        return []
    entries = load_gate_entries(project, question_id, gate_id)
    if len(entries) != 1:
        return []
    return entries


def all_entries(project: Path, question_id: str) -> list[HumanEntry]:
    return [
        entry
        for gate_id in GATE_PROMPTS
        for entry in load_gate_entries(project, question_id, gate_id)
    ]


def assess_gate(
    gate_id: str,
    entries: Iterable[HumanEntry],
    *,
    allow_synthetic: bool = False,
) -> GateAssessment:
    expected = GATE_PROMPTS[gate_id]
    accepted_sources = {
        "human",
        *(("synthetic_test",) if allow_synthetic else ()),
    }
    relevant = [entry for entry in entries if entry.section == gate_id]
    complete_entries = [
        entry
        for entry in relevant
        if entry.confirmed
        and bool(entry.author_response.strip())
        and entry.source in accepted_sources
    ]
    completed_prompts = {entry.prompt for entry in complete_entries}
    missing = tuple(prompt for prompt in expected if prompt not in completed_prompts)
    return GateAssessment(
        gate_id=gate_id,
        completed=not missing,
        missing_prompts=missing,
        entry_ids=tuple(entry.entry_id for entry in complete_entries),
    )


def assess_all_gates(
    project: Path,
    question_id: str,
    *,
    allow_synthetic: bool = False,
) -> dict[str, GateAssessment]:
    entries_by_gate = {
        gate_id: load_gate_entries(project, question_id, gate_id)
        for gate_id in GATE_PROMPTS
    }
    assessments: dict[str, GateAssessment] = {}
    for gate_id in ("H1", "H2", "H3"):
        real_entries = _real_h1_h3_entries(project, question_id, gate_id)
        if real_entries is None:
            assessments[gate_id] = assess_gate(
                gate_id,
                entries_by_gate[gate_id],
                allow_synthetic=allow_synthetic,
            )
        else:
            assessments[gate_id] = GateAssessment(
                gate_id=gate_id,
                completed=bool(real_entries),
                missing_prompts=() if real_entries else GATE_PROMPTS[gate_id],
                entry_ids=tuple(entry.entry_id for entry in real_entries),
            )
    h4_payload = load_json_object(gate_file(project, question_id, "H4"))
    h4_view = normalize_h4_payload(
        h4_payload,
        entries_by_gate["H4"],
        legacy_prompts=GATE_PROMPTS["H4"],
        allow_synthetic=allow_synthetic,
        expected_question_id=question_id,
    )
    assessments["H4"] = assessment_from_h4_view(h4_view)
    h5_entries = confirmed_h5_responses(
        project,
        question_id,
        allow_synthetic=allow_synthetic,
    )
    if h5_entries:
        from .innovation import classify_innovations, load_innovations

        innovations, explicit_none = load_innovations(project, question_id)
        accepted, _ = classify_innovations(innovations)
        ready = bool(accepted) or explicit_none
        assessments["H5"] = GateAssessment(
            gate_id="H5",
            completed=ready,
            missing_prompts=() if ready else GATE_PROMPTS["H5"],
            entry_ids=tuple(entry.entry_id for entry in h5_entries) if ready else (),
        )
    else:
        assessments["H5"] = assess_gate(
            "H5",
            entries_by_gate["H5"],
            allow_synthetic=allow_synthetic,
        )
    h6_payload = load_json_object(gate_file(project, question_id, "H6"))
    h6_view = normalize_h6_payload(
        h6_payload, entries_by_gate["H6"], question_id=question_id,
        legacy_prompts=GATE_PROMPTS["H6"], allow_synthetic=allow_synthetic,
    )
    assessments["H6"] = assessment_from_h6_view(h6_view)
    return assessments


def confirmed_h4_responses(
    project: Path,
    question_id: str,
    *,
    allow_synthetic: bool = False,
) -> list[HumanEntry]:
    """Return the contract-normalized H4 response entries exactly once."""

    entries = load_gate_entries(project, question_id, "H4")
    payload = load_json_object(gate_file(project, question_id, "H4"))
    view = normalize_h4_payload(
        payload,
        entries,
        legacy_prompts=GATE_PROMPTS["H4"],
        allow_synthetic=allow_synthetic,
        expected_question_id=question_id,
    )
    return list(view.entries) if view.completed else []


def confirmed_h5_responses(
    project: Path,
    question_id: str,
    *,
    allow_synthetic: bool = False,
) -> list[HumanEntry]:
    """Return the single workspace-level H5 author response through a per-question view."""

    path = project / "human" / "innovations" / "H5-decision.yaml"
    if not path.is_file():
        return []
    payload = load_json_object(path)
    view = normalize_h5_decision(
        payload,
        question_id=question_id,
        legacy_prompts=GATE_PROMPTS["H5"],
        allow_synthetic=allow_synthetic,
    )
    return list(view.entries) if view.completed else []


def confirmed_h6_responses(
    project: Path, question_id: str, *, allow_synthetic: bool = False,
) -> list[HumanEntry]:
    """Return the single verified H6 conclusion response for one question."""
    entries = load_gate_entries(project, question_id, "H6")
    payload = load_json_object(gate_file(project, question_id, "H6"))
    view = normalize_h6_payload(
        payload, entries, question_id=question_id, legacy_prompts=GATE_PROMPTS["H6"],
        allow_synthetic=allow_synthetic,
    )
    return list(view.entries) if view.completed else []


def confirmed_responses(
    project: Path,
    question_id: str,
    *,
    allow_synthetic: bool = False,
) -> list[HumanEntry]:
    accepted = {"human", *(("synthetic_test",) if allow_synthetic else ())}
    entries = [
        entry
        for entry in all_entries(project, question_id)
        if entry.section not in {"H5", "H6"}
        and entry.confirmed
        and entry.author_response.strip()
        and entry.source in accepted
    ]
    h5 = confirmed_h5_responses(
        project,
        question_id,
        allow_synthetic=allow_synthetic,
    )
    if h5:
        entries.extend(h5)
    else:
        entries.extend(
            entry
            for entry in all_entries(project, question_id)
            if entry.section == "H5"
            and entry.confirmed
            and entry.author_response.strip()
            and entry.source in accepted
        )
    h6 = confirmed_h6_responses(project, question_id, allow_synthetic=allow_synthetic)
    if h6:
        entries.extend(h6)
    elif not load_json_object(gate_file(project, question_id, "H6")).get("contract_version"):
        entries.extend(
            entry for entry in all_entries(project, question_id)
            if entry.section == "H6" and entry.confirmed and entry.author_response.strip()
            and entry.source in accepted
        )
    return entries
