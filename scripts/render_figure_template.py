from __future__ import annotations

import argparse
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.render_figure_template
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from cumcm_lab.figures.runner import render_from_spec


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render one validated Reviewer-First FigureSpec")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument(
        "--panel-data",
        type=Path,
        help="Legacy SINGLE snapshot path; multi-panel specs resolve panel source_ids directly.",
    )
    parser.add_argument("--output-directory", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = render_from_spec(
        project=args.project,
        spec_path=args.spec,
        panel_data_path=args.panel_data,
        output_directory=args.output_directory,
    )
    print(f"RENDERED_SPEC={result['rendered_spec']}")
    print(f"MANIFEST={result['manifest']}")
    print(f"AUTOMATED_QA_PASSED={str(result['automated_qa_passed']).lower()}")
    return 0 if result["automated_qa_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
