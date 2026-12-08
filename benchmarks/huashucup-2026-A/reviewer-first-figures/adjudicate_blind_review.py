"""Reveal an anonymous figure review and compute old/new score deltas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite adjudication: {args.output}")
    review = json.loads(args.review.read_text(encoding="utf-8"))
    key = json.loads(args.key.read_text(encoding="utf-8"))
    key_by_pair = {item["pair_id"]: item["identities"] for item in key["pairs"]}
    revealed = []
    new_scores = []
    old_scores = []
    new_wins = 0
    old_wins = 0
    ties = 0
    for item in review["pairs"]:
        identities = key_by_pair[item["pair_id"]]
        scores = {"A": float(item["candidate_A"]["mean"]), "B": float(item["candidate_B"]["mean"])}
        scores_by_identity = {identities[label]["identity"]: value for label, value in scores.items()}
        new_scores.append(scores_by_identity["new"])
        old_scores.append(scores_by_identity["old"])
        choice = item["choice"]
        winner_identity = "tie" if choice == "tie" else identities[choice]["identity"]
        if winner_identity == "new":
            new_wins += 1
        elif winner_identity == "old":
            old_wins += 1
        else:
            ties += 1
        revealed.append({
            "pair_id": item["pair_id"],
            "candidate_mapping": {label: value["identity"] for label, value in identities.items()},
            "blind_choice": choice,
            "winner_identity": winner_identity,
            "new_mean": scores_by_identity["new"],
            "old_mean": scores_by_identity["old"],
            "new_minus_old": round(scores_by_identity["new"] - scores_by_identity["old"], 4),
            "rationale": item["rationale"],
            "confidence": item["confidence"],
        })
    result = {
        "schema_version": 1,
        "review": str(args.review.resolve()),
        "key": str(args.key.resolve()),
        "pairs": revealed,
        "summary": {
            "new_wins": new_wins,
            "old_wins": old_wins,
            "ties": ties,
            "new_mean": round(mean(new_scores), 4),
            "old_mean": round(mean(old_scores), 4),
            "new_minus_old": round(mean(new_scores) - mean(old_scores), 4),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
