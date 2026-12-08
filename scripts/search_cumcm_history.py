from __future__ import annotations

import argparse
import json

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.search_cumcm_history
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.history.contamination import RetrievalMode  # noqa: E402
from cumcm_lab.history.indexing import (  # noqa: E402
    search_index,
    search_index_with_audit,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Search the local CUMCM historical problem index.")
    parser.add_argument("--query", default="")
    parser.add_argument("--year", default="")
    parser.add_argument("--problem-code", default="")
    parser.add_argument("--tag", default="")
    parser.add_argument("--support", default="")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument(
        "--mode",
        choices=[item.value for item in RetrievalMode],
        default=RetrievalMode.ASSISTED_COMPETITION.value,
    )
    parser.add_argument(
        "--holdout-problem",
        default="",
        help="Required in clean_holdout mode, for example CUMCM-2021-B.",
    )
    args = parser.parse_args()
    if args.mode == RetrievalMode.CLEAN_HOLDOUT.value and not args.holdout_problem:
        parser.error("--holdout-problem is required in clean_holdout mode")
    common = {
        "query": args.query,
        "year": args.year,
        "tag": args.tag,
        "support": args.support,
        "problem_code": args.problem_code,
        "limit": args.limit,
        "retrieval_mode": args.mode,
        "holdout_problem": args.holdout_problem,
    }
    if args.mode == RetrievalMode.CLEAN_HOLDOUT.value:
        audit = search_index_with_audit(
            BUNDLE_ROOT / "knowledge" / "cumcm-history" / "index",
            **common,
        )
        print(json.dumps(audit.to_dict(), ensure_ascii=False, indent=2))
        return 0
    rows = search_index(
        BUNDLE_ROOT / "knowledge" / "cumcm-history" / "index",
        **common,
    )
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
