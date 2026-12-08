from __future__ import annotations

import json
import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.history.topic_assets import (  # noqa: E402
    build_topic_selection_assets,
    refresh_ab_candidates,
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--candidates-only",
        action="store_true",
        help="Refresh only v0.7.0-ab-candidates.* without migrating the corpus.",
    )
    args = parser.parse_args()
    result = (
        refresh_ab_candidates(ROOT)
        if args.candidates_only
        else build_topic_selection_assets(ROOT)
    )
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )
