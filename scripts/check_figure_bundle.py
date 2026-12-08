from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.check_figure_bundle
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from cumcm_lab.figures.qa import inspect_export_bundle  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check an exported scientific-figure bundle")
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    bundle_paths = [Path(p) for p in args.paths]
    report = inspect_export_bundle(bundle_paths)
    value = report.to_dict()
    if args.output:
        if args.output.exists():
            raise FileExistsError(f"Refusing to overwrite QA report: {args.output}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
