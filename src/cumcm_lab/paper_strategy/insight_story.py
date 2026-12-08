"""Recover a reviewer-visible insight story from existing Insight JSON and Claims."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import load_json_object

HYPE_TERMS = (
    "innovative",
    "novel",
    "groundbreaking",
    "excellent",
    "significant improvement",
    "本文创新性地",
    "首次提出",
    "突破性",
)
MEMORY_MARKERS = ("soc", "历史", "记忆", "history", "memory", "充分状态", "隐状态")
FIT_ONLY_MARKERS = ("rmse", "mae", "拟合误差", "拟合曲线")
REJECTED_INSIGHT_STATUSES = frozenset({"REJECTED", "UNSUPPORTED", "RAW"})
REJECTED_INSIGHT_WORKFLOWS = frozenset(
    {"INSIGHT_REJECTED", "INSIGHT_UNSUPPORTED", "FORMALIZATION_FAILED"}
)
_TOKEN = re.compile(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2,}")


def _tokens(text: str) -> set[str]:
    return {item.casefold() for item in _TOKEN.findall(text or "")}


def load_insight_payload(project: Path, source_artifact: str) -> dict[str, Any] | None:
    if not source_artifact.startswith("analysis/math-intuition/"):
        return None
    path = project / source_artifact
    if not path.is_file():
        return None
    payload = load_json_object(path)
    return payload if isinstance(payload, dict) else None


def insight_matches_claim(payload: dict[str, Any], claim: dict[str, Any]) -> bool:
    """A generic fit-error Claim cannot back a structurally different insight."""

    story = " ".join(
        str(payload.get(key) or "")
        for key in (
            "raw_user_insight",
            "key_leap",
            "mathematical_translation",
            "structural_claim",
            "mathematical_payoff",
            "minimal_test",
            "delta_from_baseline",
        )
    )
    claim_text = str(claim.get("claim_text") or "")
    story_tokens = _tokens(story)
    claim_tokens = _tokens(claim_text)
    if any(marker in story.casefold() or marker in story for marker in MEMORY_MARKERS):
        if any(marker in claim_text.casefold() or marker in claim_text for marker in FIT_ONLY_MARKERS):
            if not any(marker in claim_text.casefold() or marker in claim_text for marker in MEMORY_MARKERS):
                return False
    overlap = story_tokens & claim_tokens
    return bool(overlap)


def _payoff(payload: dict[str, Any]) -> str:
    reasoning = payload.get("rigorous_reasoning")
    if isinstance(reasoning, dict) and str(reasoning.get("MATHEMATICAL_PAYOFF") or "").strip():
        return str(reasoning["MATHEMATICAL_PAYOFF"]).strip()
    return str(payload.get("mathematical_payoff") or payload.get("delta_from_baseline") or "").strip()


def _proof_status(payload: dict[str, Any]) -> str:
    reasoning = payload.get("rigorous_reasoning")
    if isinstance(reasoning, dict) and reasoning.get("PROOF_STATUS"):
        return str(reasoning["PROOF_STATUS"])
    status = str(payload.get("derivation_status") or "")
    if status:
        return status
    obligations = payload.get("proof_obligations") or (
        reasoning.get("PROOF_OBLIGATIONS") if isinstance(reasoning, dict) else ()
    )
    if obligations:
        return "UNRESOLVED"
    return "UNRESOLVED"


def insight_eligible_for_formal_story(payload: dict[str, Any] | None) -> bool:
    if not payload:
        return False
    status = str(payload.get("status") or "").upper()
    workflow = str(payload.get("workflow_state") or "").upper()
    if status in REJECTED_INSIGHT_STATUSES or workflow in REJECTED_INSIGHT_WORKFLOWS:
        return False
    return True


def _verified_matching_claim(payload: dict[str, Any], claim: dict[str, Any]) -> bool:
    if claim.get("verification_status") != "verified":
        return False
    if "binding_status" in claim and claim.get("binding_status") != "CURRENT":
        return False
    insight_source = str(payload.get("source_artifact") or "")
    claim_source = str(claim.get("source_artifact") or "")
    if not insight_source or claim_source != insight_source:
        return False
    return insight_matches_claim(payload, claim)


def _derivation(payload: dict[str, Any]) -> list[dict[str, Any]]:
    reasoning = payload.get("rigorous_reasoning")
    if isinstance(reasoning, dict) and isinstance(reasoning.get("DERIVATION"), (list, tuple)):
        steps = [item for item in reasoning["DERIVATION"] if isinstance(item, dict)]
        if steps:
            return steps
    raw_steps = payload.get("bearing_derivation")
    if isinstance(raw_steps, (list, tuple)):
        return [item for item in raw_steps if isinstance(item, dict)]
    return []


def story_has_human_spine(story: dict[str, Any] | None) -> bool:
    if not story:
        return False
    return bool(
        str(story.get("USER_RAW_OBSERVATION") or "").strip()
        or str(story.get("KEY_LEAP") or "").strip()
    )


def is_idea_specific_story(story: dict[str, Any] | None) -> bool:
    """A reviewer-facing insight spine, not a stub source artifact."""

    return story_has_human_spine(story)


def structure_connects_to_solution(story: dict[str, Any] | None) -> bool:
    if not story:
        return False
    consequence = str(story.get("STRUCTURE_SOLUTION_CONSEQUENCE") or "").strip()
    if consequence == "STRUCTURE_VALID_BUT_NOT_USED":
        return bool(str(story.get("STRUCTURE_SOLUTION_REASON") or "").strip())
    return consequence in {
        "MODEL_CHANGED",
        "DERIVATION_SIMPLIFIED",
        "SEARCH_SPACE_REDUCED",
        "SOLVER_CHANGED",
        "COMPUTE_REDUCED",
        "VALIDATION_CHANGED",
        "INTERPRETATION_CHANGED",
    }


def _story_from_payload(
    payload: dict[str, Any], *, matched_claims: list[dict[str, Any]]
) -> dict[str, Any]:
    reasoning = payload.get("rigorous_reasoning") if isinstance(payload.get("rigorous_reasoning"), dict) else {}
    payoff = _payoff(payload)
    proof_status = _proof_status(payload)
    derivation = _derivation(payload)
    consequence = str(
        payload.get("structure_solution_consequence")
        or (reasoning.get("STRUCTURE_SOLUTION_CONSEQUENCE") if reasoning else "")
        or ""
    )
    status = "READY"
    if not payoff:
        status = "NO_PAYOFF"
    elif not matched_claims:
        status = "UNRELATED_EVIDENCE"
    elif proof_status == "UNRESOLVED" or (
        payload.get("proof_obligations") and proof_status not in {"PROVED", "CONDITIONAL", "NUMERICALLY_SUPPORTED"}
    ):
        status = "UNRESOLVED_MATH"
    elif proof_status not in {"PROVED", "CONDITIONAL", "NUMERICALLY_SUPPORTED"}:
        status = "UNRESOLVED_MATH"
    return {
        "status": status,
        "USER_RAW_OBSERVATION": payload.get("raw_user_insight") or reasoning.get("USER_RAW_OBSERVATION"),
        "CONVENTIONAL_VIEW": payload.get("conventional_view") or reasoning.get("CONVENTIONAL_VIEW"),
        "CONVENTIONAL_VIEW_SOURCE": payload.get("conventional_view_source")
        or reasoning.get("CONVENTIONAL_VIEW_SOURCE"),
        "TENSION": payload.get("tension") or reasoning.get("TENSION"),
        "KEY_LEAP": payload.get("key_leap") or reasoning.get("KEY_LEAP"),
        "KEY_LEAP_SOURCE": payload.get("key_leap_source") or reasoning.get("KEY_LEAP_SOURCE"),
        "MATHEMATICAL_TRANSLATION": payload.get("mathematical_translation")
        or reasoning.get("MATHEMATICAL_TRANSLATION"),
        "BEARING_DERIVATION": derivation,
        "MATHEMATICAL_PAYOFF": payoff,
        "PROOF_STATUS": proof_status,
        "DISCRIMINATING_EVIDENCE": payload.get("minimal_test") or reasoning.get("DISCRIMINATING_EXPERIMENT"),
        "STRUCTURE_SOLUTION_CONSEQUENCE": consequence,
        "STRUCTURE_SOLUTION_REASON": payload.get("structure_solution_reason")
        or (reasoning.get("STRUCTURE_SOLUTION_REASON") if reasoning else ""),
        "matched_claim_ids": [str(item.get("claim_id")) for item in matched_claims],
        "matched_claims": [
            {
                "claim_id": str(item.get("claim_id") or ""),
                "claim_text": str(item.get("claim_text") or item.get("text") or ""),
                "source_artifact": str(item.get("source_artifact") or ""),
            }
            for item in matched_claims
        ],
        "source_artifact": str(payload.get("source_artifact") or ""),
        "insight_id": payload.get("insight_id"),
    }


def _insight_artifacts_for_contribution(
    project: Path, item: dict[str, Any], claims_by_id: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    artifacts: list[str] = []
    for link in item.get("evidence_links", []):
        if not isinstance(link, dict):
            continue
        claim = link.get("claim") if isinstance(link.get("claim"), dict) else {}
        claim_id = str(claim.get("claim_id") or link.get("claim_id") or "")
        live = claims_by_id.get(claim_id, claim)
        source = str(live.get("source_artifact") or "")
        if source:
            artifacts.append(source)
    payloads: list[dict[str, Any]] = []
    for source in dict.fromkeys(artifacts):
        payload = load_insight_payload(project, source)
        if payload is None or not insight_eligible_for_formal_story(payload):
            continue
        payload = dict(payload)
        payload["source_artifact"] = source
        payloads.append(payload)
    return payloads


def build_primary_insight_story(
    project: Path, synthesis: dict[str, Any], ledger: dict[str, Any]
) -> dict[str, Any] | None:
    """Build one primary story from existing Insight JSON; None if no insight artifact."""

    claims_by_id = {
        str(item.get("claim_id")): item
        for item in ledger.get("claims", [])
        if isinstance(item, dict)
    }
    primaries = [
        item for item in synthesis.get("formal_contributions", []) if item.get("rank") == "primary"
    ]
    if not primaries:
        return None
    item = primaries[0]
    payloads = _insight_artifacts_for_contribution(project, item, claims_by_id)
    if not payloads:
        return None
    payload = payloads[0]
    linked_ids = []
    for link in item.get("evidence_links", []):
        if isinstance(link, dict):
            claim = link.get("claim") if isinstance(link.get("claim"), dict) else {}
            linked_ids.append(str(claim.get("claim_id") or link.get("claim_id") or ""))
    matched = [
        claims_by_id[claim_id]
        for claim_id in dict.fromkeys(linked_ids)
        if claim_id in claims_by_id and _verified_matching_claim(payload, claims_by_id[claim_id])
    ]
    return _story_from_payload(payload, matched_claims=matched)


def story_allows_deterministic_claim(story: dict[str, Any] | None) -> bool:
    if not story or story.get("status") != "READY":
        return False
    return story.get("PROOF_STATUS") in {"PROVED", "CONDITIONAL", "NUMERICALLY_SUPPORTED"}


def contains_hype(text: str) -> bool:
    lowered = text.casefold()
    return any(term.casefold() in lowered or term in text for term in HYPE_TERMS)


def discriminating_claim_ids(story: dict[str, Any] | None) -> list[str]:
    if not story:
        return []
    return [claim_id for claim_id in story.get("matched_claim_ids", []) if claim_id]


def _bound_claim_lines(story: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for item in story.get("matched_claims") or []:
        if not isinstance(item, dict):
            continue
        claim_id = str(item.get("claim_id") or "").strip()
        text = str(item.get("claim_text") or "").strip()
        if claim_id and text:
            lines.append(f"- [{claim_id}] {text}")
    return lines


def _derivation_headings(story: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for step in story.get("BEARING_DERIVATION") or []:
        if not isinstance(step, dict):
            continue
        assumptions = "；".join(
            str(item).strip()
            for item in (step.get("used_assumptions") or [])
            if str(item).strip()
        )
        domain = str(step.get("valid_domain") or "").strip()
        extra = "；".join(
            part
            for part in (
                f"定义域：{domain}" if domain else "",
                f"假设：{assumptions}" if assumptions else "",
            )
            if part
        )
        suffix = f"（{step.get('relation_type')}；{extra}）" if extra else f"（{step.get('relation_type')}）"
        lines.append(
            f"#### {step.get('input_relation')} → {step.get('operation')} → "
            f"{step.get('output_relation')}{suffix}"
        )
    return lines


def render_story_sections(story: dict[str, Any] | None) -> dict[str, list[str]]:
    if not story or story.get("status") in {None, "NO_PAYOFF", "UNRELATED_EVIDENCE"}:
        return {"introduction": [], "body": [], "conclusion": []}
    leap = str(story.get("KEY_LEAP") or "").strip()
    payoff = str(story.get("MATHEMATICAL_PAYOFF") or "").strip()
    observation = str(story.get("USER_RAW_OBSERVATION") or "").strip()
    conventional = str(story.get("CONVENTIONAL_VIEW") or "").strip()
    tension = str(story.get("TENSION") or "").strip()
    translation = str(story.get("MATHEMATICAL_TRANSLATION") or "").strip()
    evidence = str(story.get("DISCRIMINATING_EVIDENCE") or "").strip()
    proof_status = str(story.get("PROOF_STATUS") or "UNRESOLVED")
    bound = _bound_claim_lines(story)
    introduction = [
        "### 主贡献思想",
        f"#### 观察：{observation}" if observation else "",
        f"#### 常规理解（Agent reconstruction）：{conventional}"
        if conventional and story.get("CONVENTIONAL_VIEW_SOURCE") != "USER_ORIGINATED"
        else (f"#### 常规理解：{conventional}" if conventional else ""),
        f"#### 张力：{tension}" if tension else "",
        f"#### 关键跳跃：{leap}" if leap else "",
        *bound,
    ]
    derivation_lines = _derivation_headings(story)
    if story.get("status") == "UNRESOLVED_MATH" or proof_status == "UNRESOLVED":
        body = [
            "### 主贡献数学（未完成，不得写成已证明）",
            f"#### 翻译：{translation}" if translation else "",
            "#### 承重推导尚未完成，不能作为确定性主贡献断言。",
        ]
        conclusion = ["### 新理解", "#### 该思想仍待完成承重推导，结论保持未决。"]
        return {
            "introduction": [line for line in introduction if line],
            "body": [line for line in body if line],
            "conclusion": conclusion,
        }
    tone = {
        "PROVED": "已证明",
        "CONDITIONAL": "在所述条件下成立",
        "NUMERICALLY_SUPPORTED": "数值/实验支持",
    }.get(proof_status, "有界")
    body = [
        "### 主贡献数学",
        f"#### 翻译：{translation}" if translation else "",
        "### 承重推导",
        *(derivation_lines or ["#### 无单独承重步骤登记"]),
        f"#### 数学后果：{payoff}" if payoff else "",
        f"#### 结构对求解的影响：{story.get('STRUCTURE_SOLUTION_CONSEQUENCE') or '未声明'}"
        + (
            f"（{story.get('STRUCTURE_SOLUTION_REASON')}）"
            if story.get("STRUCTURE_SOLUTION_CONSEQUENCE") == "STRUCTURE_VALID_BUT_NOT_USED"
            else ""
        ),
        f"#### 证据强度：{tone}",
        f"#### 判别实验：{evidence}" if evidence else "",
        *bound,
    ]
    conclusion = [
        "### 新理解",
        f"#### {leap} 的数学后果是 {payoff}。" if leap and payoff else (f"#### {payoff}" if payoff else ""),
        f"#### 判别证据：{evidence}" if evidence else "",
        *bound,
    ]
    return {
        "introduction": [line for line in introduction if line],
        "body": [line for line in body if line],
        "conclusion": [line for line in conclusion if line],
    }


def render_abstract_story(story: dict[str, Any] | None) -> str:
    if not story or story.get("status") != "READY":
        return ""
    if story.get("PROOF_STATUS") == "UNRESOLVED":
        return ""
    leap = str(story.get("KEY_LEAP") or "").strip()
    payoff = str(story.get("MATHEMATICAL_PAYOFF") or "").strip()
    evidence = str(story.get("DISCRIMINATING_EVIDENCE") or "").strip()
    parts = [
        f"#### 发现：{leap}" if leap else "",
        f"#### 数学后果：{payoff}" if payoff else "",
        f"#### 关键证据：{evidence}" if evidence else "",
        *_bound_claim_lines(story),
    ]
    domains: list[str] = []
    assumptions: list[str] = []
    for step in story.get("BEARING_DERIVATION") or []:
        if not isinstance(step, dict):
            continue
        domain = str(step.get("valid_domain") or "").strip()
        if domain:
            domains.append(domain)
        assumptions.extend(
            str(item).strip()
            for item in (step.get("used_assumptions") or [])
            if str(item).strip()
        )
    if domains:
        parts.append("#### 成立条件：" + "；".join(dict.fromkeys(domains)))
    if assumptions:
        parts.append("#### 承重假设：" + "；".join(dict.fromkeys(assumptions)))
    if story.get("PROOF_STATUS") == "NUMERICALLY_SUPPORTED":
        parts.append("#### 该结论由判别实验数值支持，不是无条件证明。")
    return "\n".join(item for item in parts if item)
