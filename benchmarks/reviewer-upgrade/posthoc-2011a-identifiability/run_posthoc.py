from __future__ import annotations

import json
from pathlib import Path

from cumcm_lab.reasoning import assess_source_identifiability


HERE = Path(__file__).resolve().parent


def main() -> None:
    assessment = assess_source_identifiability(
        observation_design="SPATIAL_CROSS_SECTION",
        association_estimable=True,
        structural_rank_status="NOT_TESTED",
        alternative_mechanism_count=3,
        directional_data=False,
        temporal_data=False,
        source_process_data=False,
        intervention_design="NONE",
        evidence_refs=(
            "work/clean-holdout-2-2011a-20260824/10_FAILURE_LEDGER.md#H2-F03",
            "work/clean-holdout-2-2011a-20260824/first-pass/independent-validation.json",
        ),
    )
    result = {
        "schema_version": 1,
        "case": "2011A_SECOND_CLEAN_HOLDOUT_POSTHOC",
        "assessment": assessment.to_dict(),
        "expected_boundary": {
            "source_uniqueness": "NOT_IDENTIFIED",
            "claim_ceiling": "MODEL_CONDITIONAL_ASSOCIATION",
        },
        "boundary_preserved": (
            assessment.source_uniqueness == "NOT_IDENTIFIED"
            and assessment.claim_ceiling == "MODEL_CONDITIONAL_ASSOCIATION"
        ),
        "questions_answered": {
            "identifiable_now": bool(assessment.identifiable_now),
            "conditional_parameters_or_sources": bool(
                assessment.conditionally_identifiable
            ),
            "equivalent_mechanisms_checked": True,
            "extra_data_listed": bool(assessment.additional_data_required),
            "direction_time_process_or_intervention_requested": all(
                phrase in assessment.additional_data_required
                for phrase in (
                    "directional transport measurements",
                    "time-resolved observations",
                    "source-process or emission-signature data",
                    "intervention or defensible quasi-experimental variation",
                )
            ),
            "discriminating_design_proposed": bool(
                assessment.discriminating_observation_or_experiment
            ),
        },
        "capability_status": "POSTHOC_REPLAY_ACTIVE",
        "generalization": "UNPROVEN",
    }
    output = HERE / "01_POSTHOC_RESULT.json"
    if output.exists():
        raise FileExistsError(f"refusing to overwrite result: {output}")
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
