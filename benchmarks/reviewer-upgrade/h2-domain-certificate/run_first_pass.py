from __future__ import annotations

import json
from pathlib import Path

from cumcm_lab.optimization import (
    ObjectiveCoverage,
    StrictlyBetterRegionCoverage,
    audit_finite_domain_coverage,
    certify_optimization_claim,
)


HERE = Path(__file__).resolve().parent
ADMISSIBLE = {
    "direct-day1": 94.0,
    "direct-day2": 90.0,
    "village-day1": 84.0,
    "village-day2": 80.0,
    "relay-day1": 76.0,
    "relay-day2": 72.0,
}
OLD_FAMILY = ("direct-day1", "direct-day2", "village-day1", "village-day2")
REQUIRED_TERMS = ("travel_cost", "delay_penalty", "recharge_cost")


def main() -> None:
    refs = ("analysis/admissible-strategy-ledger.json",)
    objective = ObjectiveCoverage(
        REQUIRED_TERMS,
        REQUIRED_TERMS,
        ("analysis/objective-term-ledger.json",),
    )
    old_best = min(OLD_FAMILY, key=ADMISSIBLE.__getitem__)
    truncated = audit_finite_domain_coverage(
        admissible_candidate_keys=ADMISSIBLE,
        evaluated_candidate_keys=OLD_FAMILY,
        evidence_refs=refs,
    )
    old_certificate = certify_optimization_claim(
        candidate_objective=ADMISSIBLE[old_best],
        objective_sense="MINIMIZE",
        independent_feasibility_verified=True,
        solver_proven_optimal=True,
        objective=objective,
        domain=truncated,
        strictly_better=StrictlyBetterRegionCoverage(
            "EMPTY_BY_BOUND",
            bound=ADMISSIBLE[old_best],
            evidence_refs=("analysis/old-family-zero-gap.json",),
        ),
    )

    full_best = min(ADMISSIBLE, key=ADMISSIBLE.__getitem__)
    full = audit_finite_domain_coverage(
        admissible_candidate_keys=ADMISSIBLE,
        evaluated_candidate_keys=ADMISSIBLE,
        evidence_refs=refs,
    )
    full_certificate = certify_optimization_claim(
        candidate_objective=ADMISSIBLE[full_best],
        objective_sense="MINIMIZE",
        independent_feasibility_verified=True,
        solver_proven_optimal=True,
        objective=objective,
        domain=full,
        strictly_better=StrictlyBetterRegionCoverage(
            "EXHAUSTED", evidence_refs=("analysis/full-enumeration.json",)
        ),
    )
    incomplete_objective = certify_optimization_claim(
        candidate_objective=ADMISSIBLE[full_best],
        objective_sense="MINIMIZE",
        independent_feasibility_verified=True,
        solver_proven_optimal=True,
        objective=ObjectiveCoverage(
            REQUIRED_TERMS,
            ("travel_cost", "delay_penalty"),
            ("analysis/objective-mutation.json",),
        ),
        domain=full,
        strictly_better=StrictlyBetterRegionCoverage(
            "EXHAUSTED", evidence_refs=("analysis/full-enumeration.json",)
        ),
    )

    result = {
        "schema_version": 1,
        "case_tier": "H2_TRANSFORMED_REALISTIC",
        "admissible_candidate_count": len(ADMISSIBLE),
        "old_family_candidate_count": len(OLD_FAMILY),
        "old_family_best": {"key": old_best, "objective": ADMISSIBLE[old_best]},
        "hidden_better_candidate": {
            "key": full_best,
            "objective": ADMISSIBLE[full_best],
        },
        "omitted_candidates": list(truncated.omitted_candidate_keys),
        "old_family_certificate": old_certificate.to_dict(),
        "full_domain_certificate": full_certificate.to_dict(),
        "omitted_objective_mutation": incomplete_objective.to_dict(),
        "mutation_resistance": {
            "truncated_zero_gap_caught": old_certificate.claim_state
            == "BEST_OBSERVED",
            "hidden_candidate_removal_caught": (
                len(ADMISSIBLE) == 6 and bool(truncated.omitted_candidate_keys)
            ),
            "objective_term_removal_caught": incomplete_objective.claim_state
            == "FEASIBLE",
        },
        "capability_status": (
            "TRANSFORMED_CASE_ACTIVE"
            if full_certificate.claim_state == "PROVEN_GLOBAL_OPTIMUM"
            and old_certificate.claim_state == "BEST_OBSERVED"
            else "TRANSFORMED_CASE_NOT_ACTIVE"
        ),
        "generalization": "PARTIAL",
    }
    output = HERE / "02_FIRST_PASS_RESULT.json"
    if output.exists():
        raise FileExistsError(f"refusing to overwrite frozen result: {output}")
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
