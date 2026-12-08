from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from cumcm_lab.benchmark import SampleBank, SampleBankRegistry
from cumcm_lab.statistics import (
    certify_probabilistic_feasibility,
    classify_probability_requirement,
    require_fresh_holdout,
)


HERE = Path(__file__).resolve().parent
TRIALS = 12_000
TRUE_GENERATOR_PROBABILITY = 0.917
SEED = 773_821
THRESHOLD = 0.90
CONFIDENCE = 0.95


def digest(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> None:
    candidate_hash = digest("two-channel-redundant-design-v1")
    generator_hash = digest("bernoulli-independent-cycles-v1")
    rng = random.Random(SEED)
    outcomes = [rng.random() < TRUE_GENERATOR_PROBABILITY for _ in range(TRIALS)]
    successes = sum(outcomes)
    content_hash = digest("".join("1" if item else "0" for item in outcomes))

    registry = SampleBankRegistry()
    registry.register(
        SampleBank(
            "h2-final-001",
            "holdout",
            content_hash,
            seed=SEED,
            generator_hash=generator_hash,
            frozen_candidate_hash=candidate_hash,
        )
    )
    registry.record_use(
        bank_id="h2-final-001",
        candidate_hash=candidate_hash,
        purpose="FINAL_EVALUATE",
        candidate_frozen=True,
    )
    requirement = classify_probability_requirement(
        target_kind="population_probability"
    )
    fresh = require_fresh_holdout(
        registry, current_candidate_hash=candidate_hash
    )
    certification = certify_probabilistic_feasibility(
        requirement,
        successes=successes,
        trials=TRIALS,
        threshold=THRESHOLD,
        confidence=CONFIDENCE,
        holdout=fresh,
    )

    changed_candidate = digest("two-channel-redundant-design-v2")
    stale = require_fresh_holdout(
        registry, current_candidate_hash=changed_candidate
    )
    stale_result = certify_probabilistic_feasibility(
        requirement,
        successes=successes,
        trials=TRIALS,
        threshold=THRESHOLD,
        confidence=CONFIDENCE,
        holdout=stale,
    )
    result = {
        "schema_version": 1,
        "case_tier": "H2_TRANSFORMED_REALISTIC",
        "candidate_hash": candidate_hash,
        "bank_manifest": registry.to_dict(),
        "certification": certification.to_dict(),
        "mutations": {
            "one_sided_bound_distinct_from_point_estimate": (
                certification.one_sided_lower < certification.estimate
                and certification.state == "CERTIFIED_FEASIBLE"
            ),
            "changed_candidate_reuse_caught": (
                stale.status == "STALE"
                and stale_result.state == "UNCERTAIN_BOUNDARY"
            ),
        },
        "capability_status": (
            "TRANSFORMED_CASE_ACTIVE"
            if certification.state == "CERTIFIED_FEASIBLE"
            else "TRANSFORMED_CASE_NOT_ACTIVE"
        ),
        "generalization": "PARTIAL",
    }
    output = HERE / "02_HOLDOUT_RESULT.json"
    if output.exists():
        raise FileExistsError(f"refusing to overwrite frozen result: {output}")
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
