from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.validate_figure_spec
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.figures.spec import load_figure_spec, validate_figure_spec


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate one Reviewer-First FigureSpec")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--verify-hashes", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    spec = load_figure_spec(args.spec)
    claim_ledger = None
    if args.project is not None:
        ledger_path = (
            args.project
            / "paper"
            / "strategy"
            / f"{spec.get('question_id')}-claim-ledger.json"
        )
        if ledger_path.is_file():
            claim_ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    schema = json.loads(
        (BUNDLE_ROOT / "schemas" / "figure-spec.schema.json").read_text(encoding="utf-8")
    )
    schema_errors = sorted(
        Draft202012Validator(schema).iter_errors(spec),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    findings = [
        f"schema:{'/'.join(str(part) for part in item.absolute_path) or '<root>'}: {item.message}"
        for item in schema_errors
    ]
    findings.extend(
        validate_figure_spec(
            spec,
            project=args.project,
            verify_hashes=args.verify_hashes,
            claim_ledger=claim_ledger,
        )
    )
    findings = sorted(set(findings))
    if findings:
        for finding in findings:
            print(f"FAIL {finding}")
        return 1
    print("FIGURE_SPEC_VALID=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
