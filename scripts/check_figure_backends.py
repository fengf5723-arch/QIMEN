from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.check_figure_backends
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from cumcm_lab.figures.backend import detect_backends, run_matlab_smoke, write_backend_report  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Detect scientific-figure backends")
    parser.add_argument("--matlab-smoke", action="store_true")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    statuses = detect_backends()
    if args.matlab_smoke:
        statuses["matlab"] = run_matlab_smoke()
    if args.output:
        write_backend_report(args.output, statuses)
    print(
        json.dumps(
            {name: asdict(status) for name, status in sorted(statuses.items())},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if statuses["matplotlib"].available else 1


if __name__ == "__main__":
    raise SystemExit(main())
