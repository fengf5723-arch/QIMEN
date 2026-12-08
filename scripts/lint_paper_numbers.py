"""Lint paper numbers against the project Claim Ledger."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.lint_paper_numbers
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from cumcm_lab.paper_strategy.claim_ledger import read_claim_ledger  # noqa: E402
from cumcm_lab.paper_strategy.number_lint import lint_files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--paper", type=Path, action="append", default=[])
    args = parser.parse_args()
    project = args.project.resolve()
    paths = args.paper or [project / "paper" / "drafts" / f"{args.question}-author.md"]
    path, report = lint_files(
        project, args.question, read_claim_ledger(project, args.question), paths
    )
    print(json.dumps({"report": str(path), **report}, ensure_ascii=False, indent=2))
    return 0 if report["untraced_number_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
