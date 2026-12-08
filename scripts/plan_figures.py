from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.plan_figures
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from cumcm_lab.figures.planner import PlanningRequest, evidence_keys, plan_figures
from cumcm_lab.figures.semantics import (
    FigureValueSignals,
    VisualizationCandidate,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plan reviewer-first scientific figures")
    parser.add_argument("--request", type=Path, required=True, help="Planning request JSON")
    parser.add_argument("--output", type=Path, required=True, help="New plan JSON path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite plan: {args.output}")
    value = json.loads(args.request.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Planning request must be an object")
    value_signals = value.get("figure_value")
    signals = None
    if isinstance(value_signals, dict):
        signals = FigureValueSignals(
            information_compression=bool(value_signals.get("information_compression", False)),
            structure_discovery=bool(value_signals.get("structure_discovery", False)),
            mechanism_explanation=bool(value_signals.get("mechanism_explanation", False)),
            evidence=bool(value_signals.get("evidence", False)),
            innovation_visibility=bool(value_signals.get("innovation_visibility", False)),
        )
    candidates = tuple(
        VisualizationCandidate(
            candidate_type=str(item["type"]),
            message=str(item["message"]),
            source_refs=tuple(str(source) for source in item.get("source", [])),
            structure_status=str(item.get("structure_status", "SUPPORTED")),
            user_original_idea=(
                str(item["user_original_idea"])
                if item.get("user_original_idea") is not None
                else None
            ),
        )
        for item in value.get("visualization_candidates", [])
        if isinstance(item, dict)
    )
    request = PlanningRequest(
        task_type=str(value["task_type"]),
        claim_type=str(value["claim_type"]),
        core_conclusion=str(value["core_conclusion"]),
        available_evidence=evidence_keys(value.get("available_evidence", [])),
        reviewer_risks=tuple(str(item) for item in value.get("reviewer_risks", [])),
        max_figures=int(value.get("max_figures", 4)),
        page_budget=int(value.get("page_budget", 7)),
        prefer_table_for_exact_values=bool(value.get("prefer_table_for_exact_values", True)),
        explicit_modalities=tuple(str(item) for item in value.get("explicit_modalities", [])),
        result_type=str(value.get("result_type", "EMPIRICAL")),
        registered_repeats=int(value.get("registered_repeats", 0)),
        figure_mode=str(value.get("figure_mode", "REDESIGN")),
        data_semantics=(
            str(value["data_semantics"])
            if value.get("data_semantics") is not None
            else None
        ),
        value_signals=signals,
        visualization_candidates=candidates,
        reader_takeaway=(
            str(value["reader_takeaway"])
            if value.get("reader_takeaway") is not None
            else None
        ),
    )
    plan = plan_figures(request)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
