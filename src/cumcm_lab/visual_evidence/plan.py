"""Paper-level figure architecture planning and visual-evidence audit.

The planner answers "why does this figure exist" before anything is rendered.
It consumes registered evidence references only; it never computes a number.
Everything here feeds the existing per-figure reviewer-first pipeline and adds
no project Gate or state-machine transition.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from cumcm_lab.figures.semantics import (
    FigureImportance,
    FigurePriority,
    figure_priority,
)

from .patterns import FigurePattern, match_patterns
from .exemplar import load_exemplar_kb
from .selector import FigureTypeRecommendation, select_figure_type
from .taxonomy import TaxonomyEntry, taxonomy_entry

CLAIM_COMPARATIVE_MARKERS = (
    "超过",
    "高于",
    "低于",
    "接近",
    "约",
    "增加",
    "降低",
    "下降",
    "上升",
    "饱和",
    "收敛",
    "优于",
    "劣于",
    "稳定",
    "显著",
    "最优",
    "边界",
    "阈值",
    "临界",
    "压缩",
    "降维",
    "剪枝",
    "等价",
    "单调",
    "对称",
    "提升",
    "维持",
    "不变",
    "偏差",
    "范围",
    "一致",
    "覆盖",
    "简化",
    "转化",
    "缩短",
    "首次",
)


@dataclass(frozen=True)
class FigureClaim:
    statement: str
    justification: str  # WEAK or OK

    @property
    def weak(self) -> bool:
        return self.justification == "WEAK"

    def to_dict(self) -> dict[str, str]:
        return {"statement": self.statement, "justification": self.justification}


def make_figure_claim(statement: str) -> FigureClaim:
    """A claim without a checkable mathematical relation stays WEAK."""

    text = statement.strip()
    if not text:
        return FigureClaim(statement="", justification="WEAK")
    has_marker = any(marker in text for marker in CLAIM_COMPARATIVE_MARKERS)
    has_number = any(char.isdigit() for char in text)
    justification = "OK" if (has_marker or has_number) else "WEAK"
    return FigureClaim(statement=text, justification=justification)


@dataclass(frozen=True)
class FigurePlanItem:
    figure_id: str
    section: str
    purpose: str
    figure_type: str  # taxonomy id
    claim: FigureClaim
    mathematical_object: str
    required_data: tuple[str, ...]
    priority: str
    placement: str
    merge_candidate: bool
    appendix_candidate: bool
    renderer: str
    validation_role: str
    evidence_source: tuple[str, ...]
    target_claim: str | None = None
    template_id: str | None = None
    primary_chart: str | None = None
    alternative_charts: tuple[str, ...] = ()
    selection_rationale: str | None = None
    innovation_visible: bool = False
    patterns: tuple[FigurePattern, ...] = field(default_factory=tuple)
    exemplar_hints: tuple[str, ...] = field(default_factory=tuple)

    @property
    def taxonomy(self) -> TaxonomyEntry:
        return taxonomy_entry(self.figure_type)

    def to_dict(self) -> dict[str, Any]:
        return {
            "figure_id": self.figure_id,
            "section": self.section,
            "purpose": self.purpose,
            "figure_type": self.figure_type,
            "claim": self.claim.to_dict(),
            "target_claim": self.target_claim,
            "mathematical_object": self.mathematical_object,
            "required_data": list(self.required_data),
            "priority": self.priority,
            "placement": self.placement,
            "merge_candidate": self.merge_candidate,
            "appendix_candidate": self.appendix_candidate,
            "renderer": self.renderer,
            "validation_role": self.validation_role,
            "evidence_source": list(self.evidence_source),
            "template_id": self.template_id,
            "primary_chart": self.primary_chart,
            "alternative_charts": list(self.alternative_charts),
            "selection_rationale": self.selection_rationale,
            "innovation_visible": self.innovation_visible,
            "patterns": [pattern.to_dict() for pattern in self.patterns],
            "exemplar_hints": list(self.exemplar_hints),
        }


@dataclass(frozen=True)
class FigurePlanRequestItem:
    """Author-declared draft for one figure; must reference registered data."""

    section: str
    purpose: str
    figure_type: str
    claim: str
    mathematical_object: str
    required_data: Iterable[str]
    evidence_source: Iterable[str]
    renderer: str = "python"
    importance: str = "medium"
    innovation_visible: bool = False
    placement: str = "body"
    target_claim: str | None = None

    def __post_init__(self) -> None:
        missing = [
            name
            for name in ("section", "purpose", "figure_type", "claim", "mathematical_object")
            if not str(getattr(self, name)).strip()
        ]
        if missing:
            raise ValueError(f"FigurePlanRequestItem lacks: {', '.join(missing)}")
        if not list(self.required_data):
            raise ValueError("FigurePlanRequestItem requires registered data references")
        if not list(self.evidence_source):
            raise ValueError("FigurePlanRequestItem requires registered evidence sources")
        if self.renderer.strip().lower() not in {"python", "matlab", "drawio", "academic_svg"}:
            raise ValueError(f"Unsupported renderer: {self.renderer}")
        if self.importance.strip().lower() not in {item.value for item in FigureImportance}:
            raise ValueError(f"Unsupported importance: {self.importance}")


@dataclass(frozen=True)
class AuditFinding:
    check_id: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"check_id": self.check_id, "passed": self.passed, "detail": self.detail}


@dataclass(frozen=True)
class FigurePlan:
    schema_version: int
    problem_type: str
    core_innovations: tuple[str, ...]
    items: tuple[FigurePlanItem, ...]
    architecture_audit: tuple[AuditFinding, ...]
    top_visual_findings: tuple[dict[str, str], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "problem_type": self.problem_type,
            "core_innovations": list(self.core_innovations),
            "items": [item.to_dict() for item in self.items],
            "architecture_audit": [finding.to_dict() for finding in self.architecture_audit],
            "top_visual_findings": [dict(item) for item in self.top_visual_findings],
        }


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))


def _build_item(
    index: int,
    draft: FigurePlanRequestItem,
    *,
    problem_type: str,
    innovations: tuple[str, ...],
) -> FigurePlanItem:
    entry = taxonomy_entry(draft.figure_type)
    claim = make_figure_claim(draft.claim)
    recommendation: FigureTypeRecommendation = select_figure_type(
        claim=claim.statement or draft.purpose,
        mathematical_object=draft.mathematical_object,
    )
    patterns = match_patterns(
        mathematical_object=draft.mathematical_object, claim=claim.statement or draft.purpose
    )
    innovation_text = " ".join(innovations).lower()
    draft_text = f"{draft.claim} {draft.purpose} {draft.target_claim or ''}".lower()
    innovation_visible = draft.innovation_visible or any(
        token in draft_text for token in _keywords(innovation_text)
    )
    importance = FigureImportance(str(draft.importance).strip().lower())
    priority = figure_priority(
        entry.figure_role, importance, innovation_visible=innovation_visible
    )
    exemplars = load_exemplar_kb().advice(
        problem_type=problem_type,
        figure_type=entry.taxonomy_id,
    )[:2]
    exemplar_hints = _unique(
        hint
        for exemplar in exemplars
        for hint in (
            f"pattern: {exemplar.reusable_pattern}",
            f"warning: {exemplar.warning}",
        )
    )
    # Duplicate structure (same taxonomy + math object) is a merge candidate;
    # C-priority auxiliary context belongs in the appendix by default.
    return FigurePlanItem(
        figure_id=f"FIG-{index:02d}",
        section=draft.section.strip(),
        purpose=draft.purpose.strip(),
        figure_type=entry.taxonomy_id,
        claim=claim,
        target_claim=draft.target_claim.strip() if draft.target_claim else None,
        mathematical_object=draft.mathematical_object.strip().lower(),
        required_data=_unique(draft.required_data),
        priority=priority.value,
        placement=draft.placement.strip().lower(),
        merge_candidate=False,
        appendix_candidate=priority is FigurePriority.C or draft.placement.strip().lower() == "appendix",
        renderer=draft.renderer.strip().lower(),
        validation_role=entry.validation_role,
        evidence_source=_unique(draft.evidence_source),
        template_id=recommendation.template_id,
        primary_chart=recommendation.primary_chart,
        alternative_charts=recommendation.alternatives,
        selection_rationale=recommendation.rationale,
        innovation_visible=innovation_visible,
        patterns=patterns,
        exemplar_hints=exemplar_hints,
    )


def _keywords(innovation_text: str) -> tuple[str, ...]:
    tokens: list[str] = []
    for text in innovation_text.split("。"):
        text = text.strip()
        if 0 < len(text) <= 24:
            tokens.append(text)
    return tuple(tokens)


def audit_figure_architecture(plan: FigurePlan) -> tuple[AuditFinding, ...]:
    """The ten paper-level checks from the V1 task definition."""

    items = plan.items
    types = {item.figure_type for item in items}
    priorities = {item.priority for item in items}
    findings: list[AuditFinding] = []
    findings.append(
        AuditFinding(
            "problem_or_mechanism_figure",
            bool(types & {"problem_schematic", "mechanism", "algorithm_flow", "geometry_illustration"}),
            "论文需要至少一张问题抽象或机制图，让评委先理解模型对象。",
        )
    )
    findings.append(
        AuditFinding(
            "core_math_structure_figure",
            any(item.figure_type in {"pareto_frontier", "optimization_landscape", "geometry_illustration", "parameter_scan", "temporal_evolution"} and item.priority in {"S", "A"} for item in items),
            "核心数学结构（阈值/前沿/几何/扫描）需要一张 S/A 级图承载。",
        )
    )
    findings.append(
        AuditFinding(
            "model_validation_figure",
            bool(types & {"model_validation", "error_analysis", "model_fit"}),
            "缺少模型验证图：指标之外的直观证据不可见。",
        )
    )
    findings.append(
        AuditFinding(
            "final_result_figure",
            bool(priorities & {"S", "A"}) and any(item.figure_type in {"final_strategy", "pareto_frontier", "temporal_evolution", "comparison", "spatial_distribution"} for item in items),
            "缺少承载最终决策或主结果的高优先级图。",
        )
    )
    findings.append(
        AuditFinding(
            "robustness_evidence",
            bool(types & {"sensitivity", "robustness"}),
            "缺少稳健性/敏感性证据图。",
        )
    )
    duplicate_groups: list[str] = []
    seen: dict[tuple[str, str], str] = {}
    for item in items:
        key = (item.figure_type, item.mathematical_object)
        if key in seen:
            duplicate_groups.append(f"{seen[key]}+{item.figure_id}")
        else:
            seen[key] = item.figure_id
    findings.append(
        AuditFinding(
            "no_duplicate_figures",
            not duplicate_groups,
            "存在同类型同数学对象的重复图，应合并或降级：" + ", ".join(duplicate_groups),
        )
    )
    table_restated = [item.figure_id for item in items if "表格" in item.purpose or "re-plot" in item.purpose.lower()]
    findings.append(
        AuditFinding(
            "no_table_restated",
            not table_restated,
            "疑似把表格重新画一遍，应确认图提供表格之外的规律：" + ", ".join(table_restated),
        )
    )
    innovation_visible = any(
        item.innovation_visible and item.priority in {"S", "A"} for item in items
    )
    findings.append(
        AuditFinding(
            "innovation_visible",
            innovation_visible,
            "核心创新必须至少出现在一张高曝光（S/A）图中。",
        )
    )
    findings.append(
        AuditFinding(
            "abstract_coverage",
            bool(plan.top_visual_findings),
            "摘要级发现应有可引用的视觉证据候选。",
        )
    )
    chain_types = {
        "problem": bool(types & {"problem_schematic", "mechanism", "algorithm_flow"}),
        "structure": bool(types & {"geometry_illustration", "optimization_landscape", "pareto_frontier", "temporal_evolution", "parameter_scan"}),
        "validation": bool(types & {"model_validation", "error_analysis", "model_fit"}),
        "result": bool(priorities & {"A", "S"}),
        "robustness": bool(types & {"sensitivity", "robustness"}),
    }
    missing_chain = [name for name, ok in chain_types.items() if not ok]
    findings.append(
        AuditFinding(
            "evidence_chain_complete",
            not missing_chain,
            "视觉论证链缺口：" + (", ".join(missing_chain) if missing_chain else "无"),
        )
    )
    return tuple(findings)


def top_visual_findings(items: Iterable[FigurePlanItem]) -> tuple[dict[str, str], ...]:
    """Evidence candidates for the abstract module; never overwrites the abstract."""

    findings: list[dict[str, str]] = []
    for item in items:
        if item.priority not in {"S", "A"} or item.claim.weak:
            continue
        if not item.claim.statement:
            continue
        findings.append(
            {
                "figure_id": item.figure_id,
                "finding": item.claim.statement,
                "supporting_figure_type": item.figure_type,
            }
        )
    return tuple(findings)


def _with_flags(item: FigurePlanItem, *, merge_candidate: bool, appendix_candidate: bool) -> FigurePlanItem:
    return FigurePlanItem(
        figure_id=item.figure_id,
        section=item.section,
        purpose=item.purpose,
        figure_type=item.figure_type,
        claim=item.claim,
        target_claim=item.target_claim,
        mathematical_object=item.mathematical_object,
        required_data=item.required_data,
        priority=item.priority,
        placement=item.placement,
        merge_candidate=merge_candidate,
        appendix_candidate=appendix_candidate or item.appendix_candidate,
        renderer=item.renderer,
        validation_role=item.validation_role,
        evidence_source=item.evidence_source,
        template_id=item.template_id,
        primary_chart=item.primary_chart,
        alternative_charts=item.alternative_charts,
        selection_rationale=item.selection_rationale,
        innovation_visible=item.innovation_visible,
        patterns=item.patterns,
        exemplar_hints=item.exemplar_hints,
    )


def build_figure_plan(
    *,
    problem_type: str,
    core_innovations: Iterable[str] = (),
    drafts: Iterable[FigurePlanRequestItem],
) -> FigurePlan:
    innovations = _unique(core_innovations)
    if not problem_type.strip():
        raise ValueError("problem_type is required")
    items: list[FigurePlanItem] = []
    seen_structure: dict[tuple[str, str], None] = {}
    for index, draft in enumerate(drafts, start=1):
        item = _build_item(
            index,
            draft,
            problem_type=problem_type.strip().lower(),
            innovations=innovations,
        )
        key = (item.figure_type, item.mathematical_object)
        if key in seen_structure:
            # Same taxonomy and math object as an earlier figure: keep it but
            # mark it as a merge candidate that defaults to the appendix.
            item = _with_flags(item, merge_candidate=True, appendix_candidate=True)
        else:
            seen_structure[key] = None
        items.append(item)
    draft_plan = FigurePlan(
        schema_version=1,
        problem_type=problem_type.strip().lower(),
        core_innovations=innovations,
        items=tuple(items),
        architecture_audit=(),
        top_visual_findings=(),
    )
    plan_with_findings = FigurePlan(
        schema_version=1,
        problem_type=draft_plan.problem_type,
        core_innovations=innovations,
        items=draft_plan.items,
        architecture_audit=(),
        top_visual_findings=top_visual_findings(draft_plan.items),
    )
    return FigurePlan(
        schema_version=1,
        problem_type=plan_with_findings.problem_type,
        core_innovations=innovations,
        items=plan_with_findings.items,
        architecture_audit=audit_figure_architecture(plan_with_findings),
        top_visual_findings=plan_with_findings.top_visual_findings,
    )
