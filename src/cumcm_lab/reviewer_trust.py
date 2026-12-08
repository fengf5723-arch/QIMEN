"""Lightweight reviewer-facing claim calibration for frozen CUMCM evidence.

The module does not infer scientific truth or rewrite a paper autonomously.  It
audits structured Claim--Evidence--Boundary units supplied by the writing layer.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence


class EvidenceLevel(str, Enum):
    """Reviewer-facing evidence levels; these do not replace Claim semantics."""

    A_EXACT = "A"
    B_STRONG_COMPUTATIONAL = "B"
    C_INDEPENDENT_EMPIRICAL = "C"
    D_ESTIMATED = "D"
    E_INTERPRETATION = "E"


class ReviewerQuestionKind(str, Enum):
    EXACT_MATCH = "exact_match"
    ESTIMATED_PROBABILITY = "estimated_probability"
    THRESHOLD = "threshold"
    EMPIRICAL_BEST = "empirical_best"
    COMPRESSION = "compression"
    STABILITY = "stability"
    INTERPRETATION = "interpretation"


@dataclass(frozen=True, slots=True)
class ReviewerTrustUnit:
    """One already-grounded unit in intended reviewer reading order."""

    claim: str
    evidence: tuple[str, ...]
    level: EvidenceLevel
    interpretation: str | None = None
    boundary: str | None = None
    limitation_id: str | None = None
    scientific_verification: str | None = None


@dataclass(frozen=True, slots=True)
class LimitationOccurrence:
    limitation_id: str
    location: str
    disclosure: str = "brief"  # "primary" or "brief"


@dataclass(frozen=True, slots=True)
class TrustFinding:
    code: str
    field: str
    message: str


class AbstractFailure(str, Enum):
    """Small, reviewer-facing abstract failure taxonomy."""

    ALGORITHM_SOUP = "AF-01"
    MODEL_INVISIBLE = "AF-02"
    ANSWER_BURIED = "AF-03"
    NUMBER_DUMP = "AF-04"
    INNOVATION_BURIED = "AF-05"
    QUESTION_FRAGMENTATION = "AF-06"
    DEFENSIVE_ENDING = "AF-07"
    EMPTY_PRAISE = "AF-08"
    OVERCLAIM = "AF-09"
    UNDERCLAIM = "AF-10"


@dataclass(frozen=True, slots=True)
class AbstractReview:
    """Human- or reviewer-assigned observations, not automatic NLP scores."""

    question_count: int
    model_object_visible: bool
    model_relation_visible: bool
    answer_visible: bool
    insight_visible: bool
    distinctive_structure_available: bool
    innovation_visible: bool
    progression_visible: bool
    algorithm_soup: bool = False
    number_dump: bool = False
    defensive_ending: bool = False
    empty_praise: bool = False
    overclaim: bool = False
    underclaim: bool = False
    objective_visible: bool | None = None
    constraint_visible: bool | None = None


@dataclass(frozen=True, slots=True)
class Reviewer30SecondRecall:
    """What a reviewer recalls after the abstract is hidden."""

    core_problem: str = ""
    mathematical_model: str = ""
    progression: str = ""
    core_result: str = ""
    distinctive_method: str = ""
    trust_reason: str = ""
    final_memory: str = ""


_HEDGE_RE = re.compile(
    r"似乎|或许|可能|大概|潜在地|一定程度上|谨慎地|可被视为|倾向于"
)
_STRICT_RE = re.compile(r"严格证明|证明了?|全局最优|真实(?:导通)?概率(?:严格)?(?:等于|为)")
_CAUSAL_RE = re.compile(r"导致|造成|决定了?|证明.*机制")
_NEGATION_RE = re.compile(r"不作|不支持|不构成|不能|并非|不是|未|没有|尚未")
_CALIBRATED_INTERPRETATION_RE = re.compile(r"可能|提示|与.+相容|可由.+解释|推测")
_SELF_PRAISE_RE = re.compile(r"高效|精确|鲁棒|稳定|显著|优越|创新|合理|可靠|准确|强大|良好|有效")
_VISIBLE_EVIDENCE_RE = re.compile(
    r"\d|图\s*\d|表\s*\d|区间|完全一致|逐边|穷举|证书|复杂度|运行时间|对照"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；])")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?%?")


def render_unit(unit: ReviewerTrustUnit, *, include_boundary: bool = True) -> str:
    """Render supplied sentences in Answer -> Evidence -> Interpretation -> Boundary order."""

    parts = [unit.claim.strip(), *(item.strip() for item in unit.evidence)]
    if unit.interpretation:
        parts.append(unit.interpretation.strip())
    if include_boundary and unit.boundary:
        parts.append(unit.boundary.strip())
    return "".join(_terminal_sentence(item) for item in parts if item)


def audit_unit(unit: ReviewerTrustUnit) -> list[TrustFinding]:
    """Return explainable overclaim, underclaim, hedge, and self-praise findings."""

    findings: list[TrustFinding] = []
    if not unit.claim.strip():
        findings.append(TrustFinding("MISSING_CLAIM", "claim", "缺少可见答案。"))
    if not unit.evidence:
        findings.append(TrustFinding("MISSING_EVIDENCE", "evidence", "重要 Claim 附近没有证据。"))

    if unit.scientific_verification == "FAILED":
        findings.append(TrustFinding("SCIENTIFIC_CHECK_FAILED", "claim", "独立核验失败，强结论不得放行。"))
    elif unit.scientific_verification in {"NOT_EVALUATED", "PARTIAL"}:
        if unit.level in {EvidenceLevel.A_EXACT, EvidenceLevel.B_STRONG_COMPUTATIONAL} or _has_unnegated_match(_STRICT_RE, unit.claim):
            findings.append(TrustFinding("SCIENTIFIC_CHECK_REQUIRED", "claim", "独立核验不完整，须降低主张强度。"))

    claim_hedges = _HEDGE_RE.findall(unit.claim)
    if unit.level in {EvidenceLevel.A_EXACT, EvidenceLevel.B_STRONG_COMPUTATIONAL} and claim_hedges:
        findings.append(
            TrustFinding(
                "UNDERCLAIM",
                "claim",
                "A/B 级直接证据被不必要的推测性词语改软。",
            )
        )

    joined = render_unit(unit)
    if unit.level is not EvidenceLevel.A_EXACT and _has_unnegated_match(_STRICT_RE, joined):
        findings.append(
            TrustFinding(
                "OVERCLAIM",
                "claim",
                "非 A 级证据使用了证明、严格概率或全局最优语言。",
            )
        )
    if unit.level is EvidenceLevel.D_ESTIMATED and re.search(r"必然|保证|真实.*(?:等于|为)", joined):
        findings.append(
            TrustFinding(
                "ESTIMATE_UPGRADED",
                "claim",
                "经验频率被升级为真实概率保证。",
            )
        )
    if unit.level is EvidenceLevel.E_INTERPRETATION and unit.interpretation:
        if (
            _has_unnegated_match(_CAUSAL_RE, unit.interpretation)
            and not _CALIBRATED_INTERPRETATION_RE.search(unit.interpretation)
        ):
            findings.append(
                TrustFinding(
                    "INTERPRETATION_TOO_STRONG",
                    "interpretation",
                    "机制解释缺少与证据等级匹配的限定。",
                )
            )

    for field, text in _unit_fields(unit):
        for sentence in _SENTENCE_SPLIT_RE.split(text):
            if len(_HEDGE_RE.findall(sentence)) > 1:
                findings.append(
                    TrustFinding(
                        "HEDGE_STACK",
                        field,
                        "同一句包含多层同义 hedge；保留一个准确限定即可。",
                    )
                )
                break
        if _SELF_PRAISE_RE.search(text) and not _VISIBLE_EVIDENCE_RE.search(text):
            findings.append(
                TrustFinding(
                    "EMPTY_SELF_PRAISE",
                    field,
                    "评价性形容词附近没有数字、比较、区间或验证证据。",
                )
            )
    return _deduplicate(findings)


def audit_abstract_review(review: AbstractReview) -> list[TrustFinding]:
    """Map explicit reviewer observations to the fixed AF-01--AF-10 taxonomy."""

    findings: list[TrustFinding] = []
    if review.question_count < 1:
        raise ValueError("question_count must be positive")
    if review.algorithm_soup:
        findings.append(
            TrustFinding(
                AbstractFailure.ALGORITHM_SOUP.value,
                "abstract",
                "算法名遮蔽了数学模型。",
            )
        )
    required_model_fields = [review.model_object_visible, review.model_relation_visible]
    required_model_fields.extend(
        item for item in (review.objective_visible, review.constraint_visible) if item is not None
    )
    if not all(required_model_fields):
        findings.append(
            TrustFinding(
                AbstractFailure.MODEL_INVISIBLE.value,
                "abstract",
                "数学对象、关系、目标或约束不可见。",
            )
        )
    if not review.answer_visible:
        findings.append(
            TrustFinding(
                AbstractFailure.ANSWER_BURIED.value,
                "abstract",
                "核心答案不易定位。",
            )
        )
    if review.number_dump or not review.insight_visible:
        findings.append(
            TrustFinding(
                AbstractFailure.NUMBER_DUMP.value,
                "abstract",
                "数字缺少一层由证据支持的结果洞察。",
            )
        )
    if review.distinctive_structure_available and not review.innovation_visible:
        findings.append(
            TrustFinding(
                AbstractFailure.INNOVATION_BURIED.value,
                "abstract",
                "已有结构亮点没有成为记忆点。",
            )
        )
    if review.question_count > 1 and not review.progression_visible:
        findings.append(
            TrustFinding(
                AbstractFailure.QUESTION_FRAGMENTATION.value,
                "abstract",
                "多问之间的真实递进不可见。",
            )
        )
    flags = (
        (review.defensive_ending, AbstractFailure.DEFENSIVE_ENDING, "摘要以 limitation 而非贡献形成最后记忆。"),
        (review.empty_praise, AbstractFailure.EMPTY_PRAISE, "摘要使用无附近证据的评价性语言。"),
        (review.overclaim, AbstractFailure.OVERCLAIM, "摘要 Claim 超过已有 Evidence。"),
        (review.underclaim, AbstractFailure.UNDERCLAIM, "摘要把强证据写成了推测。"),
    )
    findings.extend(
        TrustFinding(code.value, "abstract", message)
        for enabled, code, message in flags
        if enabled
    )
    return findings


def reviewer_30s_findings(recall: Reviewer30SecondRecall) -> list[TrustFinding]:
    """Report missing 10/20/30-second recall fields without inventing a score."""

    checks = (
        ("10s.core_problem", recall.core_problem, "10 秒后无法复述论文研究的问题。"),
        ("20s.mathematical_model", recall.mathematical_model, "20 秒后无法复述核心数学模型。"),
        ("20s.progression", recall.progression, "多问论文的递进没有进入 reviewer 记忆。"),
        ("30s.core_result", recall.core_result, "30 秒后没有记住任何核心答案。"),
        ("30s.distinctive_method", recall.distinctive_method, "30 秒后没有记住辨识度方法。"),
        ("30s.trust_reason", recall.trust_reason, "30 秒后无法说明为什么答案值得相信。"),
        ("30s.final_memory", recall.final_memory, "未记录最后记忆是贡献还是 limitation。"),
    )
    return [
        TrustFinding("ABSTRACT_RECALL_GAP", field, message)
        for field, value, message in checks
        if not value.strip()
    ]


def audit_limitation_budget(
    occurrences: Iterable[LimitationOccurrence], *, max_mentions: int = 2
) -> list[TrustFinding]:
    """Audit caller-assigned semantic limitation IDs, never keyword similarity."""

    grouped: dict[str, list[LimitationOccurrence]] = defaultdict(list)
    for occurrence in occurrences:
        if occurrence.disclosure not in {"primary", "brief"}:
            raise ValueError("disclosure must be 'primary' or 'brief'")
        grouped[occurrence.limitation_id].append(occurrence)

    findings: list[TrustFinding] = []
    for limitation_id, items in grouped.items():
        primary = [item for item in items if item.disclosure == "primary"]
        if len(primary) > 1:
            findings.append(
                TrustFinding(
                    "REPEATED_PRIMARY_BOUNDARY",
                    limitation_id,
                    "同一实质 limitation 有多个完整披露位置。",
                )
            )
        if len(items) > max_mentions:
            locations = "、".join(item.location for item in items)
            findings.append(
                TrustFinding(
                    "REPEATED_LIMITATION",
                    limitation_id,
                    f"同一 limitation 出现 {len(items)} 次：{locations}。",
                )
            )
    return findings


def predict_reviewer_questions(kinds: Sequence[ReviewerQuestionKind]) -> tuple[str, ...]:
    """Return a small deterministic set of nearby questions for known Claim types."""

    questions = {
        ReviewerQuestionKind.EXACT_MATCH: "一致性比较覆盖了什么对象，是否逐项而非只比最终值？",
        ReviewerQuestionKind.ESTIMATED_PROBABILITY: "样本量是多少，报告的是经验频率还是真实概率保证？",
        ReviewerQuestionKind.THRESHOLD: "为什么阈值落在这个数量，邻近候选如何表现？",
        ReviewerQuestionKind.EMPIRICAL_BEST: "更便宜的相邻候选是什么，最优性覆盖到哪里？",
        ReviewerQuestionKind.COMPRESSION: "空间压缩是否无损，哪些候选仍未评估？",
        ReviewerQuestionKind.STABILITY: "稳定性的直接证据是跨样本、跨 seed 还是区间？",
        ReviewerQuestionKind.INTERPRETATION: "这是直接观察、机制解释还是因果结论？",
    }
    return tuple(dict.fromkeys(questions[kind] for kind in kinds))


def preservation_findings(
    before: str, after: str, *, locked_terms: Iterable[str] = ()
) -> list[TrustFinding]:
    """Compare minimal factual tokens after a prose-only rewrite."""

    findings: list[TrustFinding] = []
    if _number_counter(before) != _number_counter(after):
        findings.append(
            TrustFinding(
                "NUMBER_CHANGED",
                "numbers",
                "改写前后数字 token 的值或出现次数不一致。",
            )
        )
    for term in locked_terms:
        if term in before and term not in after:
            findings.append(
                TrustFinding(
                    "LOCKED_TERM_REMOVED",
                    "terminology",
                    f"锁定术语被删除或改写：{term}",
                )
            )
    return findings


def _number_counter(text: str) -> Counter[str]:
    return Counter(match.group(0).replace(",", "") for match in _NUMBER_RE.finditer(text))


def _has_unnegated_match(pattern: re.Pattern[str], text: str) -> bool:
    for match in pattern.finditer(text):
        prefix = text[max(0, match.start() - 18) : match.start()]
        if _NEGATION_RE.search(prefix):
            continue
        return True
    return False


def _terminal_sentence(text: str) -> str:
    return text if text.endswith(("。", "！", "？", "；", ":", "：")) else text + "。"


def _unit_fields(unit: ReviewerTrustUnit) -> tuple[tuple[str, str], ...]:
    values: list[tuple[str, str]] = [("claim", unit.claim)]
    values.extend(("evidence", item) for item in unit.evidence)
    if unit.interpretation:
        values.append(("interpretation", unit.interpretation))
    if unit.boundary:
        values.append(("boundary", unit.boundary))
    return tuple(values)


def _deduplicate(findings: Iterable[TrustFinding]) -> list[TrustFinding]:
    return list(dict.fromkeys(findings))
