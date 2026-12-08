"""Plan one conservative Artifact Index v1-to-v2 migration."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.workflows.artifact_migrations import (  # noqa: E402
    plan_v1_to_v2_migration,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--experiment", required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        required=True,
        help="Required safety flag; this release never writes historical indexes.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    plan = plan_v1_to_v2_migration(
        project=args.project,
        experiment_id=args.experiment,
    )
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
