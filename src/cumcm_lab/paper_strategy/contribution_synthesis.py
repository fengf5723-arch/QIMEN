"""One evidence-bound contribution logic shared by all paper sections."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .config import atomic_write_object, atomic_write_text, load_json_object
from .innovation import load_innovations
from .insight_story import (
    build_primary_insight_story,
    render_story_sections,
    story_has_human_spine,
)


CONFIRMATION_PATH = Path("human/contribution-confirmation.json")
EVIDENCE_ROLES = {"WHY", "WHAT", "WHY_VALID", "SO_WHAT"}
VALUE_DIMENSIONS = {
    "accuracy", "complexity_reduction", "constraint_satisfaction",
    "interpretability", "model_simplification", "robustness", "stability",
    "theoretical_property",
}
VALUE_EVIDENCE_TERMS = {
    "accuracy": ("accuracy", "error", "精度", "误差", "准确"),
    "complexity_reduction": ("complexity", "dimension", "复杂度", "降维", "计算量", "维数"),
    "constraint_satisfaction": ("constraint", "feasible", "约束", "可行"),
    "interpretability": ("interpret", "可解释", "解释"),
    "model_simplification": ("equivalent", "simpl", "等价", "简化", "更少参数", "更少变量"),
    "robustness": ("robust", "perturb", "鲁棒", "扰动"),
    "stability": ("stabil", "sensitivity", "稳定", "敏感性"),
    "theoretical_property": ("monotonic", "equivalent", "convergen", "bound", "单调", "等价", "收敛", "上界", "下界"),
}


def _eligible_claims(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in ledger.get("claims", [])
        if isinstance(item, dict)
        and item.get("verification_status") == "verified"
        and item.get("binding_status") in {None, "CURRENT"}
        and isinstance(item.get("claim_id"), str)
        and isinstance(item.get("claim_text"), str)
    ]


def _claim_view(claim: dict[str, Any]) -> dict[str, Any]:
    claim_id = str(claim["claim_id"])
    return {
        "claim_id": claim_id,
        "question_id": str(claim.get("question_id") or claim_id.split("-", 1)[0]),
        "text": str(claim["claim_text"]),
        "claim_type": str(claim.get("claim_type") or "unknown"),
        "source_experiment": str(claim.get("source_experiment") or "unknown"),
        "source_artifact": str(claim.get("source_artifact") or "unknown"),
        "has_number_evidence": bool(claim.get("number_evidence")),
        "evidence_fingerprint": _fingerprint(claim),
    }


def _load_ledgers(
    project: Path, question_id: str, current: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    ledgers = {question_id: current}
    strategy = project / "paper" / "strategy"
    if strategy.is_dir():
        for path in sorted(strategy.glob("*-claim-ledger.json")):
            candidate_id = path.name.removesuffix("-claim-ledger.json")
            if candidate_id != question_id:
                payload = load_json_object(path)
                if _eligible_claims(payload):
                    ledgers[candidate_id] = payload

    def question_key(item: tuple[str, dict[str, Any]]) -> tuple[str, int, str]:
        identifier = item[0]
        prefix = identifier.rstrip("0123456789")
        suffix = identifier[len(prefix):]
        return prefix, int(suffix) if suffix else -1, identifier

    return dict(sorted(ledgers.items(), key=question_key))


def _candidate_insights(project: Path, question_ids: list[str]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for question_id in question_ids:
        directory = project / "analysis" / "math-intuition" / question_id
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                payload = load_json_object(path)
            except (OSError, ValueError):
                continue
            candidates.append({
                "insight_id": str(payload.get("insight_id") or path.stem),
                "question_id": question_id,
                "status": str(payload.get("status") or "unknown"),
                "structural_claim": str(payload.get("structural_claim") or ""),
                "source_artifact": path.relative_to(project).as_posix(),
                "paper_thought_core": False,
            })
    return candidates


def _evidence_links(item: dict[str, Any]) -> list[dict[str, Any]]:
    links = item.get("evidence_links")
    if isinstance(links, list):
        return [link for link in links if isinstance(link, dict)]
    legacy = item.get("claim_bindings")
    if not isinstance(legacy, dict):
        return []
    roles = {
        "standard_method_limitation": "WHY", "improvement": "WHAT",
        "rationale": "WHY_VALID", "measured_effect": "SO_WHAT",
    }
    return [
        {"claim_id": claim_id, "roles": [roles[key]]}
        for key, claim_id in legacy.items()
        if key in roles and isinstance(claim_id, str)
    ]


def _has_value_evidence(claim: dict[str, Any], value_dimension: str) -> bool:
    if claim.get("number_evidence"):
        return True
    text = str(claim.get("claim_text") or "").casefold()
    return any(term in text for term in VALUE_EVIDENCE_TERMS.get(value_dimension, ()))


def _is_verified_structural_claim(project: Path, claim: dict[str, Any]) -> bool:
    source = str(claim.get("source_artifact") or "")
    if not source.startswith("analysis/math-intuition/"):
        return False
    try:
        artifact = (project / source).resolve()
        artifact.relative_to(project.resolve())
    except (OSError, ValueError):
        return False
    return bool(claim.get("source_experiment")) and artifact.is_file()


def _contribution_candidate(
    question_id: str, item: dict[str, Any], claims_by_id: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    resolved: list[dict[str, Any]] = []
    covered_roles: set[str] = set()
    missing_claim_ids: list[str] = []
    for link in _evidence_links(item):
        claim_id = link.get("claim_id")
        roles = {
            str(role).upper() for role in link.get("roles", [])
            if str(role).upper() in EVIDENCE_ROLES
        }
        if not isinstance(claim_id, str) or claim_id not in claims_by_id:
            if isinstance(claim_id, str):
                missing_claim_ids.append(claim_id)
            continue
        covered_roles.update(roles)
        resolved.append({"claim": _claim_view(claims_by_id[claim_id]), "roles": sorted(roles)})
    value_dimension = str(item.get("value_dimension") or "unknown")
    so_what_ids = [
        link["claim"]["claim_id"] for link in resolved if "SO_WHAT" in link["roles"]
    ]
    value_evidence = any(
        _has_value_evidence(claims_by_id[claim_id], value_dimension)
        for claim_id in so_what_ids
    )
    missing_roles = sorted(EVIDENCE_ROLES - covered_roles)
    findings: list[str] = []
    if value_dimension not in VALUE_DIMENSIONS:
        findings.append("VALUE_DIMENSION_UNSUPPORTED_OR_UNKNOWN")
    if missing_roles:
        findings.append("EVIDENCE_ROLE_GAP:" + ",".join(missing_roles))
    if missing_claim_ids:
        findings.append("SUPPORTING_CLAIM_NOT_VERIFIED:" + ",".join(sorted(missing_claim_ids)))
    if not value_evidence:
        findings.append("VALUE_EVIDENCE_MISSING")
    return {
        "contribution_id": str(item.get("innovation_id") or "unknown"),
        "question_id": question_id,
        "kind": str(item.get("innovation_type") or "unclassified"),
        "value_dimension": value_dimension,
        "baseline_problem": str(item.get("baseline_problem") or "unknown"),
        "proposed_change": str(item.get("proposed_change") or "unknown"),
        "reasoning_source": str(item.get("reasoning_source") or "unknown"),
        "evidence_links": resolved,
        "evidence_closure": {
            "passed": not findings,
            "covered_roles": sorted(covered_roles),
            "missing_roles": missing_roles,
            "findings": findings,
        },
    }


def _fingerprint(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _confirmation_selection(
    project: Path, basis_fingerprint: str, structural: list[dict[str, Any]],
    contributions: list[dict[str, Any]], quantitative: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    path = project / CONFIRMATION_PATH
    confirmation = load_json_object(path) if path.is_file() else {}
    primary = confirmation.get("primary_contribution_ids", [])
    secondary = confirmation.get("secondary_contribution_ids", [])
    supporting = confirmation.get("supporting_result_claim_ids", [])
    core_id = confirmation.get("paper_thought_core_claim_id")
    contributions_by_id = {item["contribution_id"]: item for item in contributions}
    structural_by_id = {item["claim_id"]: item for item in structural}
    quantitative_by_id = {item["claim_id"]: item for item in quantitative}
    lists_valid = all(isinstance(value, list) for value in (primary, secondary, supporting))
    selection_valid = bool(
        lists_valid
        and set(primary).isdisjoint(set(secondary))
        and set(primary) | set(secondary) <= set(contributions_by_id)
        and set(supporting) <= set(quantitative_by_id)
        and (core_id is None or core_id in structural_by_id)
    )
    selected_evidence = {
        "paper_thought_core": structural_by_id.get(core_id),
        "primary_contributions": [contributions_by_id.get(item_id) for item_id in primary],
        "secondary_contributions": [
            contributions_by_id.get(item_id) for item_id in secondary
        ],
        "supporting_results": [quantitative_by_id.get(item_id) for item_id in supporting],
    }
    expected = _fingerprint(selected_evidence)
    confirmed = confirmation.get("confirmed") is True
    fingerprint_matches = confirmation.get("confirmation_fingerprint") == expected
    status = "CONFIRMED" if confirmed and selection_valid and fingerprint_matches else (
        "STALE" if confirmed else "REQUIRED"
    )
    return confirmation, {
        "status": status,
        "basis_fingerprint": basis_fingerprint,
        "expected_confirmation_fingerprint": expected,
        "selection_valid": selection_valid,
    }


def build_contribution_synthesis(
    project: Path, question_id: str, ledger: dict[str, Any]
) -> dict[str, Any]:
    """Separate exploratory candidates from confirmed, evidence-closed paper content."""

    ledgers = _load_ledgers(project, question_id, ledger)
    questions: list[dict[str, Any]] = []
    all_claims: list[dict[str, Any]] = []
    structural: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for current_id, current_ledger in ledgers.items():
        claims = _eligible_claims(current_ledger)
        all_claims.extend(claims)
        methods = [claim for claim in claims if claim.get("claim_type") == "model_property"]
        results = [
            claim for claim in claims
            if claim.get("claim_type") in {"numerical_result", "comparison", "fact"}
        ]
        insights = [
            claim for claim in claims
            if claim.get("claim_type") == "innovation"
            and _is_verified_structural_claim(project, claim)
        ]
        structural.extend(_claim_view(claim) for claim in insights)
        questions.append({
            "question_id": current_id,
            "method": _claim_view(methods[0]) if methods else None,
            "result": _claim_view(results[0]) if results else None,
        })
        claims_by_id = {str(claim["claim_id"]): claim for claim in claims}
        innovations, _ = load_innovations(project, current_id)
        candidates.extend(
            _contribution_candidate(current_id, item, claims_by_id)
            for item in innovations
            if item.get("status") in {"supported", "author_confirmed", "selected_for_paper"}
        )

    quantitative_claims = [
        claim for claim in all_claims if claim.get("claim_type") == "numerical_result"
    ]
    quantitative_claims.sort(key=lambda claim: (
        -len(claim.get("number_evidence", [])), not bool(claim.get("source_table")),
        not bool(claim.get("source_figure")), str(claim["claim_id"]),
    ))
    quantitative = [_claim_view(claim) for claim in quantitative_claims[:3]]
    valid = [item for item in candidates if item["evidence_closure"]["passed"]]
    basis_fingerprint = _fingerprint({
        "structural": structural, "valid_contributions": valid,
        "headline_quantitative_results": quantitative,
    })
    confirmation, confirmation_state = _confirmation_selection(
        project, basis_fingerprint, structural, valid, quantitative
    )
    is_confirmed = confirmation_state["status"] == "CONFIRMED"
    primary = confirmation.get("primary_contribution_ids", []) if is_confirmed else []
    secondary = confirmation.get("secondary_contribution_ids", []) if is_confirmed else []
    by_id = {item["contribution_id"]: item for item in valid}
    formal = [
        {**by_id[item_id], "rank": "primary" if item_id in primary else "secondary"}
        for item_id in [*primary, *secondary]
    ]
    core_id = confirmation.get("paper_thought_core_claim_id") if is_confirmed else None
    paper_core = next((item for item in structural if item["claim_id"] == core_id), None)
    supporting_ids = set(
        confirmation.get("supporting_result_claim_ids", []) if is_confirmed else []
    )
    formal_results = [item for item in quantitative if item["claim_id"] in supporting_ids]
    progression = [
        {
            "from_question": questions[index]["question_id"],
            "to_question": questions[index + 1]["question_id"],
            "shared_structure_claims": [paper_core],
        }
        for index in range(len(questions) - 1) if paper_core
    ]
    synthesis = {
        "synthesis_version": 2,
        "authority": "DERIVED_VIEW_OF_EXISTING_EVIDENCE",
        "question_ids": [item["question_id"] for item in questions],
        "candidate_insights": _candidate_insights(project, list(ledgers)),
        "candidate_paper_thought_cores": structural,
        "paper_thought_core": paper_core,
        "core_idea": paper_core,
        "mainline": questions,
        "throughline": [paper_core] if paper_core else [],
        "candidate_contributions": candidates,
        "valid_contributions": valid,
        "formal_contributions": formal,
        "model_innovations": [item for item in formal if item["kind"] == "model"],
        "algorithm_innovations": [item for item in formal if item["kind"] == "algorithm"],
        "distinctive_method_feature": formal[0] if formal else paper_core,
        "headline_quantitative_results": formal_results,
        "progression": progression,
        "progression_evidence_status": (
            "VERIFIED_SHARED_STRUCTURE" if progression else "INSUFFICIENT_VERIFIED_EVIDENCE"
        ),
        "contribution_confirmation": confirmation_state,
    }
    story = build_primary_insight_story(project, synthesis, ledger)
    if (
        story
        and story_has_human_spine(story)
        and story.get("status") in {"NO_PAYOFF", "UNRELATED_EVIDENCE"}
    ):
        synthesis["formal_contributions"] = [
            {**item, "rank": "secondary"} if item.get("rank") == "primary" else item
            for item in formal
        ]
        synthesis["paper_thought_core"] = None
        synthesis["core_idea"] = None
        synthesis["throughline"] = []
        synthesis["distinctive_method_feature"] = None
        story = build_primary_insight_story(project, synthesis, ledger) or story
    synthesis["primary_insight_story"] = story
    if (project / CONFIRMATION_PATH).is_file():
        synthesis["abstract_confirmation_source"] = {
            "project": str(project.resolve()),
            "file_sha256": hashlib.sha256((project / CONFIRMATION_PATH).read_bytes()).hexdigest(),
        }
    # Abstract-only source locator; consumers re-read and rebuild this story.
    if story and story.get("source_artifact"):
        synthesis["abstract_story_project"] = str(project.resolve())
    return synthesis


def _marked(item: dict[str, Any] | None) -> str:
    return f"[{item['claim_id']}] {item['text']}" if item else ""


def abstract_confirmation_current(synthesis: dict[str, Any]) -> bool | None:
    """Re-read the existing author record; a caller's status/hash is not approval.

    Legacy in-memory views have no locator and remain explicitly unverified
    candidates. This does not change the existing author confirmation rule.
    """
    source = synthesis.get("abstract_confirmation_source")
    if not isinstance(source, dict) or not source.get("project"):
        return None
    project = Path(source["project"])
    path = project / CONFIRMATION_PATH
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != source.get("file_sha256"):
        return False
    valid = synthesis.get("valid_contributions", [])
    quantitative = []
    # The existing rule validates precisely the selected supporting views.
    # Including those views is sufficient; no new approval policy is introduced.
    quantitative.extend(synthesis.get("headline_quantitative_results", []))
    confirmation, state = _confirmation_selection(project, "abstract-consumer",
        synthesis.get("candidate_paper_thought_cores", []), valid, quantitative)
    if state["status"] != "CONFIRMED":
        return False
    expected_ids = confirmation.get("primary_contribution_ids", []) + confirmation.get("secondary_contribution_ids", [])
    formal = synthesis.get("formal_contributions", [])
    by_id = {c["contribution_id"]: c for c in valid}
    if [c["contribution_id"] for c in formal] != expected_ids:
        return False
    return all({k: v for k, v in c.items() if k != "rank"} == by_id.get(c["contribution_id"]) for c in formal)


def abstract_contribution_claims(
    synthesis: dict[str, Any], question_id: str | None,
    *, eligible_claims: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Project confirmed contribution order onto current, question-local Claims."""

    if synthesis.get("synthesis_version") != 2:
        raise ValueError("Unsupported contribution synthesis version")
    current_views = (
        {item["claim_id"]: _claim_view(item) for item in eligible_claims}
        if eligible_claims is not None else None
    )

    def consumable(view: dict[str, Any] | None) -> bool:
        return bool(
            view and (question_id is None or view.get("question_id") == question_id)
            and (current_views is None or current_views.get(view["claim_id"]) == view)
        )

    confirmed = (synthesis.get("contribution_confirmation", {}).get("status") == "CONFIRMED"
                 and abstract_confirmation_current(synthesis) is not False)
    selected: list[dict[str, Any]] = []
    core = synthesis.get("paper_thought_core") if confirmed else None
    if consumable(core):
        selected.append(core)
    current = next(
        (item for item in synthesis.get("mainline", []) if item["question_id"] == question_id),
        None,
    )
    if current and not confirmed and consumable(current.get("method")):
        selected.append(current["method"])
    if confirmed:
        contributions = [
            item for item in synthesis.get("formal_contributions", [])
            if (question_id is None or item["question_id"] == question_id)
            and item.get("rank") in {"primary", "secondary"}
            and item.get("evidence_closure", {}).get("passed") is True
        ]
        # Stable sort preserves author order within each confirmed priority tier.
        contributions.sort(key=lambda item: item["rank"] != "primary")
        for item in contributions:
            links = item["evidence_links"]
            if not links or not all(consumable(link.get("claim")) for link in links):
                continue
            for role in ("WHY", "WHAT", "WHY_VALID", "SO_WHAT"):
                selected.extend(link["claim"] for link in links if role in link["roles"])
        selected.extend(
            item for item in synthesis.get("headline_quantitative_results", [])
            if consumable(item)
        )
    return list({item["claim_id"]: item for item in selected}.values())


def abstract_contribution_text(synthesis: dict[str, Any], question_id: str) -> str:
    """Compress the shared contribution view without exposing candidate material."""

    claims = abstract_contribution_claims(synthesis, question_id)
    return "\n".join(_marked(item) for item in claims) + ("\n" if claims else "")


def paper_contribution_sections(
    synthesis: dict[str, Any], question_id: str | None = None
) -> dict[str, list[str]]:
    """Render confirmed views; candidate insights never enter formal prose."""

    story_sections = render_story_sections(synthesis.get("primary_insight_story"))
    core = synthesis.get("paper_thought_core")
    visible_core = core if isinstance(core, dict) and (
        question_id is None or core["question_id"] == question_id
    ) else None
    introduction = [
        *story_sections["introduction"],
        "### 思想内核" if visible_core else "### 思想内核：尚无已确认的证据闭合贡献",
        *((f"- {_marked(visible_core)}",) if visible_core else ()),
        "### 求解明线",
    ]
    for item in synthesis.get("mainline", []):
        if question_id is not None and item["question_id"] != question_id:
            continue
        introduction.append(f"#### {item['question_id']}")
        introduction.extend(
            f"- {_marked(claim)}" for claim in (item.get("method"), item.get("result"))
            if claim
        )
    introduction.append("### 贯穿暗线")
    throughline = [
        item for item in synthesis.get("throughline", [])
        if question_id is None or item["question_id"] == question_id
    ]
    introduction.extend(
        [f"- {_marked(item)}" for item in throughline]
        or ["#### 现有证据尚不足以确认跨问暗线"]
    )
    introduction.append("### 各问递进")
    progression = synthesis.get("progression", []) if question_id is None else []
    if progression:
        for item in progression:
            introduction.append(f"#### {item['from_question']} → {item['to_question']}")
            introduction.extend(
                f"- {_marked(claim)}" for claim in item["shared_structure_claims"]
            )
    else:
        introduction.append("#### 现有证据尚不足以确认跨问承接关系")

    contributions = [
        item for item in synthesis.get("formal_contributions", [])
        if question_id is None or item["question_id"] == question_id
    ]
    body = [*story_sections["body"], "### 方法特点与贡献证据框架"]
    for item in contributions:
        body.append(
            f"#### {item['rank']} {item['kind']} {item['contribution_id']}："
            f"{item['value_dimension']}"
        )
        if item.get("rank") != "primary":
            first = item["evidence_links"][0]["claim"] if item.get("evidence_links") else None
            body.append(f"- {_marked(first)}" if first else "- 次贡献保持简洁")
            continue
        for role in ("WHY", "WHAT", "WHY_VALID", "SO_WHAT"):
            body.append(f"##### {role}")
            body.extend(
                f"- {_marked(link['claim'])}" for link in item["evidence_links"]
                if role in link["roles"]
            )
    if not contributions:
        body.append("#### 尚无经过贡献级确认且证据闭合的正式贡献")

    results = [
        item for item in synthesis.get("headline_quantitative_results", [])
        if question_id is None or item["question_id"] == question_id
    ]
    conclusion = [*story_sections["conclusion"], "### 已确认支撑结果"]
    conclusion.extend(
        [f"- {_marked(item)}" for item in results]
        or ["#### 尚无贡献级确认的支撑结果"]
    )
    conclusion.append(f"### 跨问递进证据：{synthesis['progression_evidence_status']}")
    return {"introduction": introduction, "body": body, "conclusion": conclusion}


def write_contribution_synthesis(
    project: Path, question_id: str, ledger: dict[str, Any]
) -> tuple[Path, Path, dict[str, Any]]:
    synthesis = build_contribution_synthesis(project, question_id, ledger)
    confirmation_path = project / CONFIRMATION_PATH
    if not confirmation_path.exists():
        atomic_write_object(confirmation_path, {
            "confirmation_version": 1,
            "confirmed": False,
            "confirmation_fingerprint": "unknown",
            "paper_thought_core_claim_id": None,
            "primary_contribution_ids": [],
            "secondary_contribution_ids": [],
            "supporting_result_claim_ids": [],
        })
    json_path = project / "paper" / "strategy" / "contribution-synthesis.json"
    md_path = project / "paper" / "strategy" / "contribution-synthesis.md"
    atomic_write_object(json_path, synthesis)
    sections = paper_contribution_sections(synthesis)
    lines = ["# 全文统一贡献逻辑", ""]
    for heading, key in (
        ("引言视图", "introduction"), ("正文视图", "body"), ("结论视图", "conclusion"),
    ):
        lines.extend([f"## {heading}", "", *sections[key], ""])
    atomic_write_text(md_path, "\n".join(lines))
    return json_path, md_path, synthesis
