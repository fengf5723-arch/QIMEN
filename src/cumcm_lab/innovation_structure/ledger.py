"""INNOVATION_LEDGER: never relabel AI_SUPPLEMENT as USER_ORIGINAL."""

from __future__ import annotations

from typing import Any

ORIGIN = (
    "USER_ORIGINAL",
    "HUMAN_SEEDED",
    "USER_TRANSFERRED_PRINCIPLE",
    "AI_FORMALIZATION",
    "AI_SUPPLEMENT",
    "LITERATURE_SUPPORTED",
)

HUMAN_ORIGINS = frozenset({"USER_ORIGINAL", "HUMAN_SEEDED", "USER_TRANSFERRED_PRINCIPLE"})


def build_ledger(
    *,
    insight: str,
    insight_sha256: str,
    formalization: str,
    certificates: dict[str, Any],
    baselines: dict[str, Any],
    ablation: dict[str, Any],
    geometry: dict[str, Any],
    insight_origin: str = "USER_ORIGINAL",
    robustness: dict[str, Any] | None = None,
    failure_case: dict[str, Any] | None = None,
    experiment: dict[str, Any] | None = None,
    paper_claim: str = "",
) -> dict[str, Any]:
    if insight_origin not in ORIGIN:
        raise ValueError("UNKNOWN_INSIGHT_ORIGIN")
    core_origin = insight_origin
    if core_origin in {"AI_FORMALIZATION", "AI_SUPPLEMENT", "LITERATURE_SUPPORTED"}:
        raise ValueError("CORE_INSIGHT_ORIGIN_MUST_BE_HUMAN")
    items = [
        {
            "innovation_id": "U-CORE",
            "raw_user_insight": insight,
            "origin": core_origin,
            "formalization": formalization,
            "mathematical_effect": "redefines objects/constraints/stopping, not a solver brand",
            "math_effect": "redefines objects/constraints/stopping, not a solver brand",
            "algorithmic_effect": "policy must implement the user structure",
            "experiment": (experiment or {}).get("status", "compare user structure to simple baseline"),
            "baseline": [row["id"] for row in baselines.get("baselines") or []],
            "ablation": [row["drop"] for row in ablation.get("ablations") or []],
            "robustness": (robustness or {}).get("status"),
            "failure_case": (failure_case or {}).get("id") or (failure_case or {}).get("status"),
            "result": (experiment or {}).get("insight_validation") or "NOT_PROVEN",
            "paper_claim": paper_claim,
            "evidence": ["RAW_USER_INSIGHT", "STRUCTURAL_MODEL"],
            "paper_location": "core idea / model / conclusion",
        },
        {
            "innovation_id": "F-GEOM",
            "raw_user_insight": insight,
            "origin": "AI_FORMALIZATION",
            "formalization": "map phrases to disks/wedges/feasible sets",
            "mathematical_effect": "; ".join(item.get("geometry", "") for item in geometry.get("translations") or []),
            "algorithmic_effect": "constraint checks become set operations",
            "experiment": "geometry identity checks",
            "baseline": [],
            "ablation": ["threshold_geometry"],
            "result": geometry.get("status"),
            "evidence": ["GEOMETRIC_CONSTRAINT_TRANSLATOR"],
            "paper_location": "model / derivation",
        },
        {
            "innovation_id": "F-CERT",
            "raw_user_insight": insight,
            "origin": "AI_FORMALIZATION",
            "formalization": "sufficient-knowledge stopping predicate",
            "mathematical_effect": str((certificates.get("certificates") or [{}])[0].get("predicate")),
            "algorithmic_effect": "early stop when predicate holds",
            "experiment": "ablate early_stop",
            "baseline": ["no_early_stop"],
            "ablation": ["early_stop"],
            "result": certificates.get("status"),
            "evidence": ["CERTIFICATE_DESIGN"],
            "paper_location": "algorithm / results",
        },
        {
            "innovation_id": "S-VOI",
            "raw_user_insight": insight,
            "origin": "AI_SUPPLEMENT",
            "formalization": "score = information_gain - lambda * cost",
            "mathematical_effect": "tradeoff, not a new user idea",
            "algorithmic_effect": "rank candidate observations",
            "experiment": "optional",
            "baseline": [],
            "ablation": ["information_gain"],
            "result": "supplement_only",
            "evidence": ["VOI_VS_COST"],
            "paper_location": "must not be written as user original",
        },
    ]
    # Inapplicable mechanisms are not innovations just because a template exists.
    items = [item for item in items
             if (item["innovation_id"] != "F-GEOM" or geometry.get("translations"))
             and (item["innovation_id"] != "F-CERT" or certificates.get("certificates"))]
    origins = {item["innovation_id"]: item["origin"] for item in items}
    assert origins["U-CORE"] in HUMAN_ORIGINS
    assert origins["S-VOI"] == "AI_SUPPLEMENT"
    assert origins["U-CORE"] != "AI_SUPPLEMENT"
    human_traceable = core_origin in HUMAN_ORIGINS and bool(insight_sha256)
    return {
        "schema_version": 1,
        "status": "PASS" if human_traceable else "FAIL",
        "insight_sha256": insight_sha256,
        "insight_origin": core_origin,
        "items": items,
        "forbidden": "AI_SUPPLEMENT must not be written as USER_ORIGINAL or HUMAN_SEEDED",
        "user_insight_traceable": human_traceable,
        "human_seeded_traceable": core_origin != "HUMAN_SEEDED" or human_traceable,
    }


def paper_innovation_summary(ledger: dict[str, Any], *, experiment_bound: bool) -> dict[str, Any]:
    user_items = [
        item
        for item in ledger.get("items") or []
        if item.get("origin") in HUMAN_ORIGINS
    ]
    formal = [item for item in ledger.get("items") or [] if item.get("origin") == "AI_FORMALIZATION"]
    supplements = [item for item in ledger.get("items") or [] if item.get("origin") == "AI_SUPPLEMENT"]
    highlights = []
    for item in user_items + formal:
        if experiment_bound and item.get("result") in {"PASS", "SUPPORTED", "PARTIALLY_SUPPORTED"}:
            highlights.append(
                {
                    "innovation_id": item["innovation_id"],
                    "origin": item["origin"],
                    "why": item.get("mathematical_effect"),
                    "requires_experiment": experiment_bound,
                }
            )
    return {
        "schema_version": 1,
        "status": "PASS" if user_items else "FAIL",
        "user_original": [item["innovation_id"] for item in user_items if item.get("origin") == "USER_ORIGINAL"],
        "human_seeded": [item["innovation_id"] for item in user_items if item.get("origin") == "HUMAN_SEEDED"],
        "user_transferred_principle": [item["innovation_id"] for item in user_items if item.get("origin") == "USER_TRANSFERRED_PRINCIPLE"],
        "status_scope": "PROVENANCE_TRACEABILITY_ONLY",
        "ai_formalization": [item["innovation_id"] for item in formal],
        "ai_supplement_not_original": [item["innovation_id"] for item in supplements],
        "highlights": highlights,
        "paper_spine": [
            "problem",
            "core difficulty",
            "structural abstraction",
            "guarantee model",
            "user innovation",
            "formalization",
            "algorithm",
            "experiment",
            "ablation",
            "robustness",
            "why it works",
        ],
        "not_per_question_unrelated_methods": True,
    }
