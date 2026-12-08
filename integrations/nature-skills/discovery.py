"""Run dynamic Nature Skill discovery for one CUMCM project."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cumcm_lab.paper_strategy.nature_adapter import write_discovery


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    args = parser.parse_args()
    path, payload = write_discovery(args.project.resolve())
    print(json.dumps({"path": str(path), **payload}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
