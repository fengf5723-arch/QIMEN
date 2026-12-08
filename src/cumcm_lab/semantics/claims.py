"""Evidence-strength controller and Result -> Claim binding helpers."""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..workflows.evidence import canonical_json_hash


CLAIM_STRENGTH_LEVELS = ("HEURISTIC", "EMPIRICAL", "VALIDATED", "ROBUST", "PROVEN")
EVIDENCE_MODES = {
    "THEORETICAL", "EXACT", "NUMERICAL", "EMPIRICAL", "SIMULATION",
    "EXPERIMENTAL", "HEURISTIC", "OBSERVATIONAL", "ASSUMED", "DERIVED",
}
CLAIM_KINDS = {
    "OBSERVATION", "ASSOCIATION", "COMPARISON", "FEASIBILITY", "TENDENCY",
    "SUFFICIENT_CONDITION", "NECESSARY_CONDITION", "CAUSAL", "LOCAL_OPTIMUM",
    "EMPIRICAL_BEST", "GLOBAL_OPTIMUM", "BOUND", "EXISTENCE", "UNIQUENESS",
    "IMPOSSIBILITY", "APPROXIMATION", "PREDICTION", "MODEL_PROPERTY",
    "LIMITATION", "AUTHOR_JUDGMENT",
}
VALIDATION_STATUSES = {
    "UNVALIDATED", "HEURISTIC_ONLY", "EMPIRICAL", "VALIDATED", "CERTIFIED", "PROVEN",
}
OPTIMALITY_STATUSES = {
    "UNKNOWN", "CANDIDATE", "FEASIBLE", "BEST_OBSERVED", "LOCALLY_OPTIMAL",
    "GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN", "UPPER_BOUND", "LOWER_BOUND",
}
CAUSAL_STATUSES = {"NOT_APPLICABLE", "ASSOCIATION_ONLY", "CAUSAL_SUPPORTED"}
UNCERTAINTY_KINDS = {
    "NONE", "ESTIMATE", "CONFIDENCE_INTERVAL", "TOLERANCE",
    "APPROXIMATION_ERROR", "MONTE_CARLO", "PREDICTION_INTERVAL", "BOUND",
}
EXTRAPOLATION_STATUSES = {
    "NOT_APPLICABLE", "INTERPOLATION_ONLY", "EXTRAPOLATION_VALIDATED",
}
TARGET_STATUSES = {"NOT_APPLICABLE", "DIRECT", "PROXY", "SURROGATE"}
EPISTEMIC_CONTRACT_FIELDS = {
    "contract_version", "evidence_mode", "claim_kind", "validation_status",
    "optimality_status", "causal_status", "scope", "assumptions", "uncertainty",
    "required_qualifiers", "extrapolation_status", "target_status",
}
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_CLAIM_BINDING_FIELDS = {
    "semantic_contract_hash",
    "source_result_hash",
    "evidence_hashes",
    "evidence_strength",
    "binding_status",
    "claim_binding_hash",
}

_CAUSAL_RE = re.compile(
    r"导致|造成|引起|因果效应|(?:使|令|让)[^。；\n]{0,20}"
    r"(?:增加|减少|变化|上升|下降|提高|降低|改善|恶化)|"
    r"会让[^。；\n]{0,20}(?:上升|下降|增加|减少|提高|降低|改善|恶化)|"
    r"\bcauses?\b|\bleads?\s+to\b|\bcausal\s+effect\b",
    re.IGNORECASE,
)
_GLOBAL_OPTIMUM_RE = re.compile(
    r"全局最优|严格最优|绝对最优|最优解|最优方案|最优成本|"
    r"\bglobal(?:ly)?\s+optimal\b|\bglobal\s+optimum\b",
    re.IGNORECASE,
)
_PROOF_RE = re.compile(
    r"(?:严格|理论上|已经|已)?证明(?:了)?(?!\s*(?:程序|代码|流程|实现)(?:已|正确|按))|"
    r"定理得证|\bmathematically\s+proved\b|\btheorem\b|\bformal\s+proof\b",
    re.IGNORECASE,
)
_IMPOSSIBILITY_RE = re.compile(
    r"不可能|不存在(?:反例|更优|失效|失败)|永远不会|"
    r"\bimpossible\b|\bcannot\s+occur\b|\bno\s+.+\s+exists\b",
    re.IGNORECASE,
)
_UNIVERSAL_RE = re.compile(
    r"所有参数|全部参数|全参数|全域|任意参数|始终|永远|"
    r"\bfor\s+all\b|\ball\s+parameters\b|\balways\b|\buniversal(?:ly)?\b",
    re.IGNORECASE,
)
_PROBABILITY_GUARANTEE_RE = re.compile(
    r"真实(?:成功率|概率).*(?:就是|等于|为)|概率保证|保证概率|必然|一定|"
    r"\btrue\s+probability\s+is\b|\bguaranteed\s+probability\b",
    re.IGNORECASE,
)
_PREDICTION_GUARANTEE_RE = re.compile(
    r"未来.*(?:一定|必然|保证).*(?:准确|正确)|"
    r"(?:一定|必然|保证).*(?:未来)?预测.*(?:准确|正确)|保证预测|"
    r"\bwill\s+always\s+predict\b|\bguaranteed\s+forecast\b",
    re.IGNORECASE,
)
_ABSOLUTE_COMPARISON_RE = re.compile(
    r"全面优于|绝对优于|在所有[^。；\n]{0,20}优于|"
    r"\buniversally\s+superior\b|\bbetter\s+in\s+every\b",
    re.IGNORECASE,
)
_BOUND_EQUALITY_RE = re.compile(
    r"最优(?:值|成本|目标)|(?:等于|就是)\s*[-+]?\d|(?<![<>])=(?!=)\s*[-+]?\d|"
    r"\bexact\s+optimum\b",
    re.IGNORECASE,
)
_IFF_RE = re.compile(r"当且仅当|充要条件|\bif\s+and\s+only\s+if\b|\biff\b", re.IGNORECASE)
_NECESSARY_RE = re.compile(r"必要条件|\bnecessary\s+condition\b", re.IGNORECASE)
_SUFFICIENT_RE = re.compile(r"充分条件|\bsufficient\s+condition\b", re.IGNORECASE)
_PROXY_AS_TARGET_RE = re.compile(
    r"(?:得分|代理指标|替代指标).*(?:就是|等于|代表).*(?:目标|现实重要性|真实效果)|"
    r"(?:代理指标|替代指标|proxy|surrogate)[^。；\n]{0,40}"
    r"(?:因此|由此|说明|表明|推断|意味着)[^。；\n]{0,40}"
    r"(?:真实效果|真实目标|目标本身|现实效果)|"
    r"\bproxy\s+is\s+the\s+target\b",
    re.IGNORECASE,
)
_EXTRAPOLATION_RE = re.compile(
    r"(?:可|可以|能够|支持|直接)?(?:外推|推广)(?:至|到)?|"
    r"适用于[^。；\n]{0,25}(?:未见区间|样本外|训练范围外|验证范围外)|"
    r"\bextrapolat(?:e|es|ed|ion)\b|\bunseen\s+(?:range|domain)\b|"
    r"\boutside\s+(?:the\s+)?(?:training|validated)\s+(?:range|domain)\b",
    re.IGNORECASE,
)
_NEGATED_GUARDRAIL_RE = re.compile(
    r"(?:未|没有|不能|不应|不得|不(?:自动|必然|直接|单独|当然)?构成|并非|不是|不足以|证据不足以|"
    r"无[^。；\n]{0,10}证据|\bnot\b|\bdoes\s+not\b|\bcannot\b|"
    r"\bnon[- ]causal\b)[^。；\n]{0,60}"
    r"(?:证明|全局最优|因果|保证|不可能|始终|全面优于|proof|"
    r"外推|推广|未见区间|样本外|真实效果|目标本身|"
    r"global(?:ly)?\s+optimal|causal|guarantee|impossible|always|extrapolat)",
    re.IGNORECASE,
)
_SCOPE_CONTRADICTION_RE = re.compile(
    r"不受[^。；\n]{0,30}(?:限制|约束)|"
    r"(?:仅作参考|不再适用|不构成限制|无需保留)[^。；\n]{0,30}|"
    r"(?:可|可以|能够)(?:直接)?推广(?:至|到)|适用于[^。；\n]{0,20}(?:之外|以外)",
    re.IGNORECASE,
)
_CONSERVATIVE_SCOPE_RE = re.compile(
    r"只适用于|仅适用于|限制于|不代表|不能推广|不应推广|"
    r"仅在[^。；\n]{0,40}(?:范围|样本|条件|假设)",
    re.IGNORECASE,
)
_CLAIM_ID_MARKER_RE = re.compile(r"\[([A-Za-z0-9_.:-]+)\]")
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?")
_LATIN_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_-]*(?![A-Za-z0-9_])"
)
_CJK_SEQUENCE_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_ASSERTION_CONTENT_RE = re.compile(
    r"相关|关联|优于|低于|高于|最低|最高|可行|稳定|失效|失败|成功|"
    r"概率|成功率|误差|成本|目标值|均值|中位数|显著|单调|预测|"
    r"(?:结果|数据|实验|仿真)(?:显示|表明|支持)|"
    r"\b(?:is|are|has|have|equals?|feasible|stable|correlat(?:e|ed|ion)|"
    r"probability|failure\s+rate|cost|accuracy|error)\b",
    re.IGNORECASE,
)
_NON_FACTUAL_META_RE = re.compile(
    r"^(?:[-*]\s*)?(?:"
    r"本问处理已登记的.+任务|核心困难在于|本稿只消费源实验|"
    r"验证证据(?:包括|[:：])|结论只适用于|当前结果清单没有可写入摘要的已验证数值|"
    r"本稿的解释、创新分级与结论边界均以|原始回答作为.+证据保存|"
    r"受控作者证据|AUTHOR_INPUT_REQUIRED|"
    r"`[^`]+`"
    r")",
    re.IGNORECASE,
)

_VALIDATION_STRENGTH = {
    "UNVALIDATED": "HEURISTIC",
    "HEURISTIC_ONLY": "HEURISTIC",
    "EMPIRICAL": "EMPIRICAL",
    "VALIDATED": "VALIDATED",
    "CERTIFIED": "ROBUST",
    "PROVEN": "PROVEN",
}


def evidence_strength_for_validation(validation_status: str) -> str:
    """Return the canonical evidence ceiling for a validation status."""

    try:
        return _VALIDATION_STRENGTH[validation_status]
    except KeyError as exc:
        raise ValueError(f"Unknown validation status: {validation_status}") from exc

_VALIDATION_ORDER = {
    "UNVALIDATED": 0,
    "HEURISTIC_ONLY": 1,
    "EMPIRICAL": 2,
    "VALIDATED": 3,
    "CERTIFIED": 4,
    "PROVEN": 5,
}

_OPTIMALITY_PERMISSIONS = {
    "UNKNOWN": {"UNKNOWN"},
    "CANDIDATE": {"UNKNOWN", "CANDIDATE"},
    "FEASIBLE": {"UNKNOWN", "CANDIDATE", "FEASIBLE"},
    "BEST_OBSERVED": {"UNKNOWN", "CANDIDATE", "FEASIBLE", "BEST_OBSERVED"},
    "LOCALLY_OPTIMAL": {"UNKNOWN", "CANDIDATE", "FEASIBLE", "LOCALLY_OPTIMAL"},
    "GLOBALLY_OPTIMAL": {
        "UNKNOWN", "CANDIDATE", "FEASIBLE", "BEST_OBSERVED",
        "LOCALLY_OPTIMAL", "GLOBALLY_OPTIMAL",
    },
    "GLOBALLY_OPTIMAL_PROVEN": {
        "UNKNOWN", "CANDIDATE", "FEASIBLE", "BEST_OBSERVED",
        "LOCALLY_OPTIMAL", "GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN",
    },
    "UPPER_BOUND": {"UNKNOWN", "UPPER_BOUND"},
    "LOWER_BOUND": {"UNKNOWN", "LOWER_BOUND"},
}

_CLAIM_KIND_PERMISSIONS = {
    "OBSERVATION": {"OBSERVATION"},
    "ASSOCIATION": {"OBSERVATION", "ASSOCIATION"},
    "COMPARISON": {"OBSERVATION", "COMPARISON"},
    "FEASIBILITY": {"OBSERVATION", "FEASIBILITY"},
    "PREDICTION": {"PREDICTION"},
    "MODEL_PROPERTY": {"OBSERVATION", "MODEL_PROPERTY"},
    "GLOBAL_OPTIMUM": {"OBSERVATION", "FEASIBILITY", "GLOBAL_OPTIMUM"},
    "LOCAL_OPTIMUM": {"OBSERVATION", "FEASIBILITY", "LOCAL_OPTIMUM"},
    "BOUND": {"BOUND"},
}


def _normalized_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _assertive_text(value: str) -> str:
    """Remove explicit guardrails before locating asserted upgrades."""

    return _NEGATED_GUARDRAIL_RE.sub("", _normalized_text(value))


def _asserts_global_optimum(value: str, contract: Mapping[str, Any] | None = None) -> bool:
    """Distinguish scoped empirical-best wording from a global-optimum assertion."""

    for match in _GLOBAL_OPTIMUM_RE.finditer(value):
        token = match.group(0)
        if any(marker in token for marker in ("全局", "严格", "绝对")):
            return True
        prefix = value[max(0, match.start() - 28):match.start()]
        scoped_empirical = bool(
            re.search(r"经验|近似|当前搜索|搜索范围|已评估候选", prefix)
        )
        if (
            scoped_empirical
            and contract is not None
            and contract.get("optimality_status") == "BEST_OBSERVED"
        ):
            continue
        return True
    return False


def _qualifier_is_contradicted(text: str, qualifier: str) -> bool:
    normalized = _normalized_text(text)
    phrase = _normalized_text(qualifier)
    if phrase not in normalized:
        return False
    for match in _SCOPE_CONTRADICTION_RE.finditer(normalized):
        window = normalized[max(0, match.start() - 40):match.end() + 40]
        if phrase in window:
            return True
    return False


def _string_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and all(isinstance(item, str) and bool(item.strip()) for item in value)
        and len({_normalized_text(item) for item in value}) == len(value)
    )


def validate_epistemic_contract(contract: Mapping[str, Any]) -> list[str]:
    """Validate the orthogonal evidence/claim/prose ceiling for one Claim."""

    errors: list[str] = []
    if set(contract) != EPISTEMIC_CONTRACT_FIELDS:
        errors.append("CONTRACT_FIELDS")
    if contract.get("contract_version") != 1:
        errors.append("CONTRACT_VERSION")
    for field, allowed in (
        ("evidence_mode", EVIDENCE_MODES),
        ("claim_kind", CLAIM_KINDS),
        ("validation_status", VALIDATION_STATUSES),
        ("optimality_status", OPTIMALITY_STATUSES),
        ("causal_status", CAUSAL_STATUSES),
        ("extrapolation_status", EXTRAPOLATION_STATUSES),
        ("target_status", TARGET_STATUSES),
    ):
        if contract.get(field) not in allowed:
            errors.append(field.upper())

    scope = contract.get("scope")
    if not isinstance(scope, Mapping) or set(scope) != {"universal", "required_phrases"}:
        errors.append("SCOPE")
        scope_phrases: list[str] = []
        universal = None
    else:
        universal = scope.get("universal")
        scope_phrases = scope.get("required_phrases", [])
        if not isinstance(universal, bool) or not _string_list(scope_phrases):
            errors.append("SCOPE")

    assumptions = contract.get("assumptions")
    if not _string_list(assumptions):
        errors.append("ASSUMPTIONS")
        assumptions = []
    qualifiers = contract.get("required_qualifiers")
    if not _string_list(qualifiers):
        errors.append("REQUIRED_QUALIFIERS")
        qualifiers = []

    uncertainty = contract.get("uncertainty")
    uncertainty_phrases: list[str] = []
    if not isinstance(uncertainty, Mapping) or set(uncertainty) != {
        "kind", "required_phrases", "sample_size", "interval"
    }:
        errors.append("UNCERTAINTY")
        uncertainty_kind = None
    else:
        uncertainty_kind = uncertainty.get("kind")
        uncertainty_phrases = uncertainty.get("required_phrases", [])
        if uncertainty_kind not in UNCERTAINTY_KINDS:
            errors.append("UNCERTAINTY_KIND")
        if not _string_list(uncertainty_phrases):
            errors.append("UNCERTAINTY_PHRASES")
            uncertainty_phrases = []
        sample_size = uncertainty.get("sample_size")
        if sample_size is not None and (
            isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 1
        ):
            errors.append("UNCERTAINTY_SAMPLE_SIZE")
        interval = uncertainty.get("interval")
        if interval is not None and (
            not isinstance(interval, list)
            or len(interval) != 2
            or any(isinstance(item, bool) or not isinstance(item, (int, float)) for item in interval)
            or any(not math.isfinite(float(item)) for item in interval)
            or float(interval[0]) > float(interval[1])
        ):
            errors.append("UNCERTAINTY_INTERVAL")
        if uncertainty_kind != "NONE" and not uncertainty_phrases:
            errors.append("UNCERTAINTY_QUALIFIER_REQUIRED")
        if uncertainty_kind == "NONE" and (
            uncertainty_phrases or sample_size is not None or interval is not None
        ):
            errors.append("UNCERTAINTY_NONE_PAYLOAD")

    required = {
        _normalized_text(item)
        for item in [*scope_phrases, *assumptions, *uncertainty_phrases]
    }
    supplied = {_normalized_text(item) for item in qualifiers}
    if not required.issubset(supplied):
        errors.append("QUALIFIER_COVERAGE")

    kind = contract.get("claim_kind")
    mode = contract.get("evidence_mode")
    validation = contract.get("validation_status")
    optimality = contract.get("optimality_status")
    causal = contract.get("causal_status")
    if mode == "ASSUMED" and validation != "UNVALIDATED":
        errors.append("ASSUMED_EVIDENCE_CANNOT_BE_VALIDATED")
    if validation == "PROVEN" and mode not in {"THEORETICAL", "EXACT"}:
        errors.append("PROOF_WITHOUT_EXACT_OR_THEORETICAL_EVIDENCE")
    if causal == "CAUSAL_SUPPORTED" and (
        kind != "CAUSAL"
        or mode not in {"EXPERIMENTAL", "THEORETICAL", "EXACT", "DERIVED"}
        or validation not in {"VALIDATED", "CERTIFIED", "PROVEN"}
    ):
        errors.append("UNSUPPORTED_CAUSAL_STATUS")
    if kind == "CAUSAL" and causal != "CAUSAL_SUPPORTED":
        errors.append("CAUSAL_KIND_WITHOUT_SUPPORT")
    if optimality in {"UPPER_BOUND", "LOWER_BOUND"} and kind != "BOUND":
        errors.append("BOUND_STATUS_KIND")
    if optimality == "BEST_OBSERVED" and kind not in {
        "EMPIRICAL_BEST", "COMPARISON", "OBSERVATION"
    }:
        errors.append("BEST_OBSERVED_KIND")
    if optimality == "LOCALLY_OPTIMAL" and kind != "LOCAL_OPTIMUM":
        errors.append("LOCAL_OPTIMUM_KIND")
    if optimality in {"GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN"} and kind != "GLOBAL_OPTIMUM":
        errors.append("GLOBAL_OPTIMUM_KIND")
    if optimality in {"GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN"} and (
        validation not in {"CERTIFIED", "PROVEN"}
        or mode not in {"THEORETICAL", "EXACT"}
    ):
        errors.append("GLOBAL_OPTIMUM_WITHOUT_CERTIFICATE")
    if optimality == "GLOBALLY_OPTIMAL_PROVEN" and validation != "PROVEN":
        errors.append("GLOBAL_OPTIMUM_PROVEN_STATUS")
    if mode == "HEURISTIC" or validation == "HEURISTIC_ONLY":
        if causal == "CAUSAL_SUPPORTED" or optimality in {
            "GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN"
        } or validation in {"CERTIFIED", "PROVEN"}:
            errors.append("HEURISTIC_STATUS_CONFLICT")
    if universal is True and kind not in {"LIMITATION"} and (
        validation not in {"CERTIFIED", "PROVEN"}
        or mode not in {"THEORETICAL", "EXACT"}
    ):
        errors.append("UNIVERSAL_SCOPE_WITHOUT_CERTIFICATE")
    if kind in {"NECESSARY_CONDITION", "SUFFICIENT_CONDITION", "UNIQUENESS"} and (
        validation != "PROVEN" or mode not in {"THEORETICAL", "EXACT", "DERIVED"}
    ):
        errors.append("LOGICAL_CLAIM_WITHOUT_PROOF")
    if kind == "IMPOSSIBILITY" and (
        validation != "PROVEN" or mode not in {"THEORETICAL", "EXACT"}
    ):
        errors.append("IMPOSSIBILITY_WITHOUT_PROOF")
    if kind == "LOCAL_OPTIMUM" and (
        validation not in {"CERTIFIED", "PROVEN"}
        or mode not in {"THEORETICAL", "EXACT", "NUMERICAL"}
    ):
        errors.append("LOCAL_OPTIMUM_WITHOUT_CERTIFICATE")
    if kind == "EXISTENCE" and validation not in {"VALIDATED", "CERTIFIED", "PROVEN"}:
        errors.append("EXISTENCE_WITHOUT_WITNESS")
    if contract.get("extrapolation_status") == "EXTRAPOLATION_VALIDATED" and (
        validation not in {"VALIDATED", "CERTIFIED", "PROVEN"}
        or mode in {"HEURISTIC", "ASSUMED"}
    ):
        errors.append("EXTRAPOLATION_WITHOUT_VALIDATION")
    if universal is False and kind not in {"LIMITATION", "AUTHOR_JUDGMENT"} and not scope_phrases:
        errors.append("LOCAL_SCOPE_UNQUALIFIED")
    if contract.get("target_status") in {"PROXY", "SURROGATE"}:
        proxy_terms = re.compile(r"代理|替代|proxy|surrogate", re.IGNORECASE)
        if not any(proxy_terms.search(str(item)) for item in qualifiers):
            errors.append("PROXY_QUALIFIER_REQUIRED")
    return list(dict.fromkeys(errors))


def epistemic_realization_findings(
    contract: Mapping[str, Any], text: str
) -> list[str]:
    """Return deterministic claim-strength violations for one prose realization."""

    findings = list(validate_epistemic_contract(contract))
    if findings:
        return findings
    normalized = _normalized_text(text)
    asserted = _assertive_text(text)
    required = contract["required_qualifiers"]
    if any(_normalized_text(phrase) not in normalized for phrase in required):
        findings.append("REQUIRED_QUALIFIER_MISSING")
    if any(_qualifier_is_contradicted(text, phrase) for phrase in required):
        findings.append("REQUIRED_QUALIFIER_NEGATED")

    if _CAUSAL_RE.search(asserted) and not (
        contract["claim_kind"] == "CAUSAL"
        and contract["causal_status"] == "CAUSAL_SUPPORTED"
    ):
        findings.append("ASSOCIATION_TO_CAUSAL")
    if _asserts_global_optimum(asserted, contract) and contract["optimality_status"] not in {
        "GLOBALLY_OPTIMAL", "GLOBALLY_OPTIMAL_PROVEN"
    }:
        findings.append("EMPIRICAL_TO_GLOBAL_OPTIMUM")
    if _PROOF_RE.search(asserted):
        proof_allowed = (
            contract["validation_status"] == "PROVEN"
            and contract["evidence_mode"] in {"THEORETICAL", "EXACT"}
        )
        if not proof_allowed:
            findings.append(
                "HEURISTIC_TO_PROOF"
                if contract["validation_status"] == "HEURISTIC_ONLY"
                or contract["evidence_mode"] == "HEURISTIC"
                else "SIMULATION_TO_PROOF"
                if contract["evidence_mode"] == "SIMULATION"
                else "UNSUPPORTED_PROOF"
            )
    if _IMPOSSIBILITY_RE.search(asserted) and not (
        contract["claim_kind"] == "IMPOSSIBILITY"
        and contract["validation_status"] == "PROVEN"
        and contract["evidence_mode"] in {"THEORETICAL", "EXACT"}
    ):
        findings.append("NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY")
    if _UNIVERSAL_RE.search(asserted) and contract["scope"]["universal"] is not True:
        findings.append("LOCAL_TO_GLOBAL")
    if _PROBABILITY_GUARANTEE_RE.search(asserted) and (
        contract["uncertainty"]["kind"] != "NONE"
        or contract["evidence_mode"] in {"SIMULATION", "EMPIRICAL", "OBSERVATIONAL"}
    ):
        findings.append("PROBABILITY_GUARANTEE_UPGRADE")
    if _PREDICTION_GUARANTEE_RE.search(asserted) and contract["claim_kind"] == "PREDICTION":
        findings.append("PREDICTION_GUARANTEE_UPGRADE")
    if _ABSOLUTE_COMPARISON_RE.search(asserted) and (
        contract["claim_kind"] == "COMPARISON"
        and contract["scope"]["universal"] is not True
    ):
        findings.append("SCOPED_TO_ABSOLUTE_COMPARISON")
    if contract["claim_kind"] == "BOUND" and _BOUND_EQUALITY_RE.search(asserted):
        findings.append("BOUND_TO_EQUALITY_OR_OPTIMUM")
    if contract["claim_kind"] == "SUFFICIENT_CONDITION" and (
        _IFF_RE.search(asserted) or _NECESSARY_RE.search(asserted)
    ):
        findings.append("SUFFICIENT_TO_NECESSARY")
    if contract["claim_kind"] == "NECESSARY_CONDITION" and _SUFFICIENT_RE.search(asserted):
        findings.append("NECESSARY_TO_SUFFICIENT")
    if contract["target_status"] in {"PROXY", "SURROGATE"} and _PROXY_AS_TARGET_RE.search(asserted):
        findings.append("PROXY_TO_TARGET")
    if contract["extrapolation_status"] == "INTERPOLATION_ONLY" and (
        _UNIVERSAL_RE.search(asserted) or _EXTRAPOLATION_RE.search(asserted)
    ):
        findings.append("INTERPOLATION_TO_EXTRAPOLATION")
    return list(dict.fromkeys(findings))


def claim_epistemic_findings(
    claim: Mapping[str, Any], *, require_contract: bool = False
) -> list[str]:
    """Validate a Claim contract and its current controlled realization."""

    contract = claim.get("epistemic_contract")
    if contract is None:
        return ["EPISTEMIC_CONTRACT_REQUIRED"] if require_contract else []
    if not isinstance(contract, Mapping):
        return ["EPISTEMIC_CONTRACT_TYPE"]
    text = claim.get("claim_text")
    if not isinstance(text, str) or not text.strip():
        return ["CLAIM_TEXT_TYPE"]
    return epistemic_realization_findings(contract, text)


def epistemic_ledger_readiness(
    ledger: Mapping[str, Any], *, require_contract: bool
) -> dict[str, Any]:
    """Separate legacy readability from managed epistemic consumability."""

    findings: list[dict[str, Any]] = []
    claims = ledger.get("claims")
    if not isinstance(claims, list):
        return {
            "mode": "epistemic_managed" if require_contract else "legacy_unmanaged",
            "passed": False,
            "blocking_count": 1,
            "findings": [{"claim_id": None, "codes": ["CLAIMS_TYPE"]}],
        }
    if require_contract and not claims:
        return {
            "mode": "epistemic_managed",
            "passed": False,
            "blocking_count": 1,
            "findings": [{"claim_id": None, "codes": ["CLAIMS_REQUIRED"]}],
        }
    for claim in claims:
        if not isinstance(claim, Mapping):
            findings.append({"claim_id": None, "codes": ["CLAIM_TYPE"]})
            continue
        codes = claim_epistemic_findings(claim, require_contract=require_contract)
        if codes:
            findings.append({"claim_id": claim.get("claim_id"), "codes": codes})
    return {
        "mode": "epistemic_managed" if require_contract else "legacy_unmanaged",
        "passed": not findings,
        "blocking_count": sum(len(item["codes"]) for item in findings),
        "findings": findings,
    }


def epistemic_contract_ceiling_findings(
    candidate: Mapping[str, Any], ceiling: Mapping[str, Any]
) -> list[str]:
    """Reject authority flags that are stronger than a source-derived ceiling."""

    candidate_errors = validate_epistemic_contract(candidate)
    ceiling_errors = validate_epistemic_contract(ceiling)
    if candidate_errors or ceiling_errors:
        return list(dict.fromkeys([*candidate_errors, *ceiling_errors]))
    findings: list[str] = []
    if candidate["evidence_mode"] != ceiling["evidence_mode"]:
        findings.append("EVIDENCE_MODE_EXCEEDS_OR_DIFFERS_FROM_SOURCE")
    allowed_kinds = _CLAIM_KIND_PERMISSIONS.get(
        str(ceiling["claim_kind"]), {str(ceiling["claim_kind"])}
    )
    if candidate["claim_kind"] not in allowed_kinds:
        findings.append("CLAIM_KIND_EXCEEDS_OR_DIFFERS_FROM_SOURCE")
    if (
        candidate["causal_status"] == "CAUSAL_SUPPORTED"
        and ceiling["causal_status"] != "CAUSAL_SUPPORTED"
    ):
        findings.append("CAUSAL_AUTHORITY_EXCEEDS_SOURCE")
    if candidate["optimality_status"] not in _OPTIMALITY_PERMISSIONS[
        str(ceiling["optimality_status"])
    ]:
        findings.append("OPTIMALITY_AUTHORITY_EXCEEDS_SOURCE")
    if _VALIDATION_ORDER[str(candidate["validation_status"])] > _VALIDATION_ORDER[
        str(ceiling["validation_status"])
    ]:
        findings.append("VALIDATION_AUTHORITY_EXCEEDS_SOURCE")
    if candidate["scope"]["universal"] is True and ceiling["scope"]["universal"] is not True:
        findings.append("UNIVERSAL_SCOPE_EXCEEDS_SOURCE")
    if candidate["extrapolation_status"] != ceiling["extrapolation_status"]:
        findings.append("EXTRAPOLATION_BOUNDARY_DIFFERS_FROM_SOURCE")
    if candidate["target_status"] != ceiling["target_status"]:
        findings.append("TARGET_STATUS_DIFFERS_FROM_SOURCE")

    normalized_candidate_assumptions = {
        _normalized_text(item) for item in candidate["assumptions"]
    }
    if not {
        _normalized_text(item) for item in ceiling["assumptions"]
    }.issubset(normalized_candidate_assumptions):
        findings.append("SOURCE_ASSUMPTION_DROPPED")
    normalized_candidate_qualifiers = {
        _normalized_text(item) for item in candidate["required_qualifiers"]
    }
    if not {
        _normalized_text(item) for item in ceiling["required_qualifiers"]
    }.issubset(normalized_candidate_qualifiers):
        findings.append("SOURCE_QUALIFIER_DROPPED")

    candidate_uncertainty = candidate["uncertainty"]
    ceiling_uncertainty = ceiling["uncertainty"]
    if candidate_uncertainty["kind"] != ceiling_uncertainty["kind"]:
        findings.append("UNCERTAINTY_AUTHORITY_DIFFERS_FROM_SOURCE")
    for field in ("sample_size", "interval"):
        if candidate_uncertainty[field] != ceiling_uncertainty[field]:
            findings.append("UNCERTAINTY_EVIDENCE_DIFFERS_FROM_SOURCE")
            break
    candidate_uncertainty_phrases = {
        _normalized_text(item) for item in candidate_uncertainty["required_phrases"]
    }
    if not {
        _normalized_text(item) for item in ceiling_uncertainty["required_phrases"]
    }.issubset(candidate_uncertainty_phrases):
        findings.append("UNCERTAINTY_QUALIFIER_DROPPED")
    return list(dict.fromkeys(findings))


def epistemic_contract_evidence_findings(
    contract: Mapping[str, Any], evidence_strength: str
) -> list[str]:
    """Cross-check a contract against the evidence actually bound to the Claim."""

    errors = validate_epistemic_contract(contract)
    if errors:
        return errors
    if evidence_strength not in CLAIM_STRENGTH_LEVELS:
        return ["EVIDENCE_STRENGTH"]
    required = evidence_strength_for_validation(str(contract["validation_status"]))
    if CLAIM_STRENGTH_LEVELS.index(required) > CLAIM_STRENGTH_LEVELS.index(
        evidence_strength
    ):
        return ["CONTRACT_EXCEEDS_BOUND_EVIDENCE"]
    return []


def _claim_is_consumable_for_prose(claim: Mapping[str, Any], *, bound: bool) -> bool:
    status = claim.get("verification_status")
    if status not in {"verified", "author_judgment"}:
        return False
    if bound and claim.get("binding_status") != "CURRENT":
        return False
    return isinstance(claim.get("epistemic_contract"), Mapping)


def _sentence_units(text: str) -> list[str]:
    units: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--") or stripped.startswith("#"):
            continue
        for item in re.split(
            r"(?<=[。；;！？!?])\s+|(?<=[。；;！？!?])(?=[^。；;！？!?])",
            stripped,
        ):
            if item.strip():
                units.append(item.strip())
    return units


def _trim_realization(value: str) -> str:
    normalized = _normalized_text(value).strip()
    normalized = re.sub(r"^[-*]\s*", "", normalized)
    normalized = _CLAIM_ID_MARKER_RE.sub("", normalized).strip()
    return normalized.rstrip("。.!！")


def _proposition_core(value: str, contract: Mapping[str, Any]) -> str:
    """Return a conservative, deterministic content key for one Claim sentence.

    The key removes only declared qualifiers and a very small set of stylistic
    wrappers.  Claim IDs select a Claim; they never authorize different subjects,
    numbers, units, relations, or outcomes.
    """

    normalized = _trim_realization(value)
    for phrase in sorted(
        (str(item) for item in contract.get("required_qualifiers", [])),
        key=len,
        reverse=True,
    ):
        normalized = normalized.replace(_normalized_text(phrase), "")
    normalized = re.sub(
        r"作者判断(?:（[^）]*）|\([^)]*\))[：:]|作者认为：|结果(?:显示|表明)|数据(?:显示|表明)|"
        r"实验(?:显示|表明|支持)|仿真(?:显示|表明|支持)",
        "",
        normalized,
    )
    normalized = re.sub(r"(^|[，,:：\s])(?:在|于)(?=$|[，,:：\s])", r"\1", normalized)
    normalized = normalized.replace("的", "")
    normalized = re.sub(r"(?<![\u4e00-\u9fff])(?:为|是|呈)(?![\u4e00-\u9fff])", "", normalized)
    normalized = re.sub(r"[\s`*_#\-—，,。；;：:！？!?（）()\[\]{}]", "", normalized)
    # Common qualifier frames leave these particles adjacent after the declared
    # phrase itself is removed (e.g. “在当前搜索中” versus “当前搜索中，A 的…”).
    normalized = re.sub(r"^(?:在|于)", "", normalized)
    normalized = re.sub(r"中(?=[a-z0-9\u4e00-\u9fff])", "", normalized)
    return normalized


def _direct_claims(
    unit: str, claims: Sequence[Mapping[str, Any]]
) -> tuple[list[Mapping[str, Any]], bool]:
    markers = set(_CLAIM_ID_MARKER_RE.findall(unit))
    if markers:
        return [claim for claim in claims if claim.get("claim_id") in markers], True
    direct: list[Mapping[str, Any]] = []
    for claim in claims:
        text = claim.get("claim_text")
        contract = claim.get("epistemic_contract")
        if not isinstance(text, str) or not isinstance(contract, Mapping):
            continue
        candidates = {_proposition_core(text, contract)}
        if text.startswith("作者认为："):
            candidates.add(_proposition_core(text.removeprefix("作者认为："), contract))
        if _proposition_core(unit, contract) in candidates - {""}:
            direct.append(claim)
    return direct, False


def _relevance_score(unit: str, claim: Mapping[str, Any]) -> int:
    claim_text = claim.get("claim_text")
    if not isinstance(claim_text, str):
        return 0
    unit_numbers = set(_NUMBER_TOKEN_RE.findall(unit))
    claim_numbers = set(_NUMBER_TOKEN_RE.findall(claim_text))
    unit_tokens = {item.casefold() for item in _LATIN_TOKEN_RE.findall(unit)}
    claim_tokens = {item.casefold() for item in _LATIN_TOKEN_RE.findall(claim_text)}
    ignored = {"an", "the", "is", "are", "in", "of", "to", "and"}
    shared_tokens = (unit_tokens & claim_tokens) - ignored
    ignored_cjk = {
        "作者", "确认", "结论", "记录", "当前", "结果", "模型", "方法",
        "方案", "证明", "全局", "最优", "经验", "边界", "解释", "验证",
    }

    def bigrams(value: str) -> set[str]:
        return {
            chunk[index:index + 2]
            for chunk in _CJK_SEQUENCE_RE.findall(value)
            for index in range(len(chunk) - 1)
            if chunk[index:index + 2] not in ignored_cjk
        }

    shared_cjk = bigrams(unit) & bigrams(claim_text)
    return (
        10 * len(unit_numbers & claim_numbers)
        + 6 * len(shared_tokens)
        + 4 * len(shared_cjk)
    )


def _generic_assertion_findings(text: str) -> list[str]:
    asserted = _assertive_text(text)
    findings: list[str] = []
    if _CAUSAL_RE.search(asserted):
        findings.append("ASSOCIATION_TO_CAUSAL")
    if _asserts_global_optimum(asserted):
        findings.append("EMPIRICAL_TO_GLOBAL_OPTIMUM")
    if _PROOF_RE.search(asserted):
        findings.append("UNSUPPORTED_PROOF")
    if _IMPOSSIBILITY_RE.search(asserted):
        findings.append("NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY")
    if _UNIVERSAL_RE.search(asserted):
        findings.append("LOCAL_TO_GLOBAL")
    if _PROBABILITY_GUARANTEE_RE.search(asserted):
        findings.append("PROBABILITY_GUARANTEE_UPGRADE")
    if _PREDICTION_GUARANTEE_RE.search(asserted):
        findings.append("PREDICTION_GUARANTEE_UPGRADE")
    return list(dict.fromkeys(findings))


def prose_upgrade_findings(text: str, claims: Sequence[Mapping[str, Any]]) -> list[str]:
    """Authorize each controlled realization without pooling unrelated Claim authority.

    Exact/content-equivalent Claim text is the deterministic Level-A binding.
    A ``[claim_id]`` marker only selects the contract; it cannot replace the
    registered proposition.  Unbound prose cannot introduce paper facts.
    """

    bound = any("binding_status" in claim for claim in claims)
    active = [
        claim
        for claim in claims
        if _claim_is_consumable_for_prose(claim, bound=bound)
    ]
    if not active:
        return ["EPISTEMIC_CONTRACT_REQUIRED"]
    findings: list[str] = []
    all_by_id = {
        str(claim.get("claim_id")): claim
        for claim in claims
        if isinstance(claim.get("claim_id"), str)
    }
    for unit in _sentence_units(text):
        candidates, explicit_marker = _direct_claims(unit, active)
        markers = set(_CLAIM_ID_MARKER_RE.findall(unit))
        if explicit_marker and (
            not candidates
            or any(marker not in all_by_id or all_by_id[marker] not in active for marker in markers)
        ):
            findings.append("CLAIM_NOT_CURRENT_OR_UNKNOWN")
            continue
        if candidates:
            candidate_findings: list[list[str]] = []
            for claim in candidates:
                contract = claim["epistemic_contract"]
                registered = str(claim.get("claim_text", ""))
                codes = epistemic_realization_findings(
                    contract,
                    unit if not registered.startswith("作者认为：")
                    else f"作者认为：{unit}",
                )
                if _proposition_core(unit, contract) != _proposition_core(
                    registered, contract
                ):
                    codes = [*codes, "CLAIM_CONTENT_MISMATCH"]
                candidate_findings.append(list(dict.fromkeys(codes)))
            if any(not item for item in candidate_findings):
                continue
            findings.extend(code for item in candidate_findings for code in item)
            continue

        scores = [(claim, _relevance_score(unit, claim)) for claim in active]
        maximum = max((score for _, score in scores), default=0)
        relevant = [claim for claim, score in scores if score == maximum and score >= 10]
        risky = _generic_assertion_findings(unit)
        if (_CONSERVATIVE_SCOPE_RE.search(unit) or _NON_FACTUAL_META_RE.search(unit)) and not risky:
            continue
        if relevant:
            for claim in relevant:
                findings.extend(
                    epistemic_realization_findings(claim["epistemic_contract"], unit)
                )
            findings.append("UNBOUND_CLAIM_REALIZATION")
        elif risky:
            findings.extend(risky)
            findings.append("UNBOUND_CLAIM_REALIZATION")
        else:
            # Level A is an allow-list boundary: a sentence that is neither a
            # registered Claim realization nor an explicitly non-factual
            # scaffold cannot become paper prose merely because it avoids the
            # small Level-B risk vocabulary.
            findings.append("UNBOUND_CLAIM_REALIZATION")
    return list(dict.fromkeys(findings))


def _canonical_epistemic_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    """Canonicalize the contract's explicitly set-like phrase collections."""

    material = copy.deepcopy(dict(contract))
    for field in ("assumptions", "required_qualifiers"):
        if isinstance(material.get(field), list):
            material[field] = sorted(material[field], key=_normalized_text)
    for parent in ("scope", "uncertainty"):
        nested = material.get(parent)
        if isinstance(nested, dict) and isinstance(nested.get("required_phrases"), list):
            nested["required_phrases"] = sorted(
                nested["required_phrases"], key=_normalized_text
            )
    return material


def claim_content_hash(claim: Mapping[str, Any]) -> str:
    """Hash the claim content and provenance, excluding evaluated binding fields."""

    material = copy.deepcopy(dict(claim))
    for field in _CLAIM_BINDING_FIELDS:
        material.pop(field, None)
    contract = material.get("epistemic_contract")
    if isinstance(contract, Mapping):
        material["epistemic_contract"] = _canonical_epistemic_contract(contract)
    return canonical_json_hash(material)


def epistemic_contract_hash(contract: Mapping[str, Any]) -> str:
    """Hash one contract using the same set-like canonicalization as Claims."""

    return canonical_json_hash(_canonical_epistemic_contract(contract))


def ledger_binding_hash(ledger: Mapping[str, Any]) -> str:
    """Bind claim order, content, provenance, and upstream semantic evidence."""

    claims = ledger.get("claims")
    if not isinstance(claims, list):
        raise ValueError("claim ledger claims must be an array")
    if any(not isinstance(claim, Mapping) for claim in claims):
        raise ValueError("claim ledger contains a non-object claim")
    return canonical_json_hash(
        {
            "schema_version": ledger.get("schema_version"),
            "question_id": ledger.get("question_id"),
            "claims": [
                {
                    "claim_id": claim.get("claim_id"),
                    "claim_binding_hash": claim.get("claim_binding_hash"),
                    "semantic_contract_hash": claim.get("semantic_contract_hash"),
                    "source_result_hash": claim.get("source_result_hash"),
                    "evidence_hashes": claim.get("evidence_hashes"),
                    "evidence_strength": claim.get("evidence_strength"),
                    "binding_status": claim.get("binding_status"),
                }
                for claim in claims
            ],
        }
    )


def maximum_claim_strength(evidence: Mapping[str, Any]) -> str:
    """Return the strongest wording supported by the declared evidence."""

    if evidence.get("formal_proof") is True:
        return "PROVEN"
    if (
        evidence.get("independent_validation") is True
        and evidence.get("robustness_validation") is True
        and evidence.get("critical_ambiguities_resolved") is True
    ):
        return "ROBUST"
    if (
        evidence.get("independent_validation") is True
        and evidence.get("critical_ambiguities_resolved") is True
    ):
        return "VALIDATED"
    if evidence.get("experiment_completed") is True:
        return "EMPIRICAL"
    return "HEURISTIC"


def enforce_claim_strength(requested: str, evidence: Mapping[str, Any]) -> str:
    """Reject a wording strength that outruns its evidence."""

    if requested not in CLAIM_STRENGTH_LEVELS:
        raise ValueError(f"unsupported claim strength: {requested}")
    maximum = maximum_claim_strength(evidence)
    if CLAIM_STRENGTH_LEVELS.index(requested) > CLAIM_STRENGTH_LEVELS.index(maximum):
        raise ValueError(f"claim strength {requested} exceeds evidence ceiling {maximum}")
    return requested


def bind_claim_ledger(
    ledger: Mapping[str, Any],
    *,
    semantic_contract_hash: str,
    source_result_hash: str,
    evidence_hashes: Sequence[str],
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    """Add optional v1-compatible evidence bindings to every claim."""

    for field, value in (
        ("semantic_contract_hash", semantic_contract_hash),
        ("source_result_hash", source_result_hash),
    ):
        if _HASH_RE.fullmatch(value) is None:
            raise ValueError(f"{field} must be a lowercase SHA-256")
    normalized_evidence = sorted(set(evidence_hashes))
    if any(_HASH_RE.fullmatch(value) is None for value in normalized_evidence):
        raise ValueError("evidence_hashes must contain lowercase SHA-256 values")
    bound = copy.deepcopy(dict(ledger))
    claims = bound.get("claims")
    if not isinstance(claims, list):
        raise ValueError("claim ledger claims must be an array")
    ceiling = maximum_claim_strength(evidence)
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("claim ledger contains a non-object claim")
        contract = claim.get("epistemic_contract")
        if contract is not None and not isinstance(contract, Mapping):
            raise ValueError("Claim epistemic_contract must be an object")
        if isinstance(contract, Mapping):
            contract_findings = epistemic_contract_evidence_findings(
                contract, ceiling
            )
            realization_findings = claim_epistemic_findings(claim)
            if contract_findings or realization_findings:
                raise ValueError(
                    "Claim epistemic contract exceeds bound evidence: "
                    + ", ".join(
                        dict.fromkeys([*contract_findings, *realization_findings])
                    )
                )
        claim["semantic_contract_hash"] = semantic_contract_hash
        claim["source_result_hash"] = source_result_hash
        claim["evidence_hashes"] = normalized_evidence
        claim["evidence_strength"] = ceiling
        claim["binding_status"] = "CURRENT"
        claim["claim_binding_hash"] = claim_content_hash(claim)
    bound["binding_hash"] = ledger_binding_hash(bound)
    return bound


def claim_binding_status(
    claim: Mapping[str, Any],
    *,
    semantic_contract_hash: str,
    source_result_hash: str,
    evidence_hashes: Sequence[str],
) -> str:
    """Evaluate current claim bindings without modifying the Claim Ledger."""

    required = (
        claim.get("semantic_contract_hash"),
        claim.get("source_result_hash"),
        claim.get("evidence_hashes"),
        claim.get("evidence_strength"),
        claim.get("binding_status"),
        claim.get("claim_binding_hash"),
    )
    if any(value is None for value in required):
        return "UNKNOWN"
    if claim.get("claim_binding_hash") != claim_content_hash(claim):
        return "STALE"
    if claim.get("binding_status") != "CURRENT":
        return "STALE"
    contract = claim.get("epistemic_contract")
    if contract is not None and not isinstance(contract, Mapping):
        return "STALE"
    if isinstance(contract, Mapping) and epistemic_contract_evidence_findings(
        contract, str(claim.get("evidence_strength"))
    ):
        return "STALE"
    if (
        claim["semantic_contract_hash"] != semantic_contract_hash
        or claim["source_result_hash"] != source_result_hash
        or sorted(claim["evidence_hashes"]) != sorted(set(evidence_hashes))
    ):
        return "STALE"
    return "CURRENT"


def ledger_counts(ledger: dict[str, Any]) -> dict[str, int]:
    """Summarize Claim Ledger states used by semantic consumption gates."""

    claims = ledger.get("claims", [])
    statuses = [
        item.get("verification_status")
        for item in claims
        if isinstance(item, dict)
    ]
    binding_fields = {
        "semantic_contract_hash",
        "source_result_hash",
        "evidence_hashes",
        "evidence_strength",
        "binding_status",
        "claim_binding_hash",
    }
    return {
        "claim_count": len(statuses),
        "unsupported_count": statuses.count("unsupported"),
        "rejected_count": statuses.count("rejected"),
        "stale_binding_count": sum(
            isinstance(item, dict)
            and item.get("binding_status") in {"STALE", "BLOCKED"}
            for item in claims
        ),
        "unknown_binding_count": sum(
            isinstance(item, dict) and item.get("binding_status") == "UNKNOWN"
            for item in claims
        ),
        "unbound_count": sum(
            isinstance(item, dict) and not binding_fields.issubset(item)
            for item in claims
        ),
    }


def semantic_binding_readiness(
    ledger: dict[str, Any],
    *,
    semantic_gate_enabled: bool,
    current_semantic_contract_hash: str | None = None,
    current_source_result_hash: str | None = None,
    current_evidence_hashes: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Preserve legacy ledgers while making explicitly managed projects fail closed."""

    counts = ledger_counts(ledger)
    binding_mismatch_count = 0
    binding_fields = {
        "semantic_contract_hash",
        "source_result_hash",
        "evidence_hashes",
        "evidence_strength",
        "binding_status",
        "claim_binding_hash",
    }
    current_evidence = (
        None if current_evidence_hashes is None else tuple(current_evidence_hashes)
    )
    context_missing_count = 0
    if semantic_gate_enabled and (
        current_semantic_contract_hash is None
        or current_source_result_hash is None
        or current_evidence is None
    ):
        context_missing_count = 1
    if semantic_gate_enabled and context_missing_count == 0:
        assert current_semantic_contract_hash is not None
        assert current_source_result_hash is not None
        assert current_evidence is not None
        for item in ledger.get("claims", []):
            if not isinstance(item, dict) or not binding_fields.issubset(item):
                continue
            current_status = claim_binding_status(
                item,
                semantic_contract_hash=current_semantic_contract_hash,
                source_result_hash=current_source_result_hash,
                evidence_hashes=current_evidence,
            )
            if item.get("binding_status") == "CURRENT" and current_status != "CURRENT":
                binding_mismatch_count += 1
    ledger_binding_mismatch_count = 0
    if semantic_gate_enabled:
        stored_ledger_hash = ledger.get("binding_hash")
        if (
            not isinstance(stored_ledger_hash, str)
            or stored_ledger_hash != ledger_binding_hash(ledger)
        ):
            ledger_binding_mismatch_count = 1
    blocking = (
        counts["stale_binding_count"]
        + counts["unknown_binding_count"]
        + binding_mismatch_count
        + ledger_binding_mismatch_count
        + context_missing_count
    )
    if semantic_gate_enabled:
        blocking += counts["unbound_count"]
        mode = "semantic_gate_managed"
    else:
        mode = "legacy_unmanaged"
    return {
        "mode": mode,
        "passed": blocking == 0,
        "blocking_count": blocking,
        "stale_count": counts["stale_binding_count"],
        "unknown_count": counts["unknown_binding_count"],
        "unbound_count": counts["unbound_count"],
        "binding_mismatch_count": binding_mismatch_count,
        "ledger_binding_mismatch_count": ledger_binding_mismatch_count,
        "context_missing_count": context_missing_count,
    }
