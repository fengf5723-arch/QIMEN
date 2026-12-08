"""Paper-level exemplar visual evidence: plan, select, critique, audit.

This layer answers "why does this figure exist" for the whole paper before any
single figure is rendered, and connects rendered figures to the reviewer-first
critic loop.  It consumes registered evidence only and adds no project Gate.
"""

from .critic import (
    MAX_VISUAL_REPAIR_ROUNDS,
    FigureCritique,
    ManualHandoffCritic,
    MockVisualCritic,
    RepairLoopResult,
    RepairRound,
    VisualCritic,
    VisualCriticRequest,
    build_visual_critic_prompt,
    parse_visual_critic_response,
    run_repair_loop,
)
from .adapter import FigureSpecBinding, UnsupportedFigurePlan, figure_plan_item_to_spec
from .exemplar import ExemplarEntry, ExemplarKnowledgeBase, load_exemplar_kb
from .patterns import FigurePattern, load_patterns, match_patterns
from .plan import (
    AuditFinding,
    FigureClaim,
    FigurePlan,
    FigurePlanItem,
    FigurePlanRequestItem,
    audit_figure_architecture,
    build_figure_plan,
    make_figure_claim,
    top_visual_findings,
)
from .selector import FigureTypeRecommendation, select_figure_type
from .taxonomy import FIGURE_TAXONOMY, TaxonomyEntry, taxonomy_entry

__all__ = [
    "MAX_VISUAL_REPAIR_ROUNDS",
    "AuditFinding",
    "ExemplarEntry",
    "ExemplarKnowledgeBase",
    "FIGURE_TAXONOMY",
    "FigureClaim",
    "FigureCritique",
    "FigurePattern",
    "FigurePlan",
    "FigurePlanItem",
    "FigurePlanRequestItem",
    "FigureSpecBinding",
    "FigureTypeRecommendation",
    "ManualHandoffCritic",
    "MockVisualCritic",
    "RepairLoopResult",
    "RepairRound",
    "TaxonomyEntry",
    "UnsupportedFigurePlan",
    "VisualCritic",
    "VisualCriticRequest",
    "audit_figure_architecture",
    "build_figure_plan",
    "build_visual_critic_prompt",
    "figure_plan_item_to_spec",
    "load_exemplar_kb",
    "load_patterns",
    "make_figure_claim",
    "match_patterns",
    "parse_visual_critic_response",
    "run_repair_loop",
    "select_figure_type",
    "taxonomy_entry",
    "top_visual_findings",
]
