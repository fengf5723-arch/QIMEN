"""Run the Research Agent rival loop against one registered prediction experiment."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.run_real_domain_bridge_demo
    from scripts._bootstrap import bootstrap_bundle


BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.prediction.config import (  # noqa: E402
    config_sha256,
    load_prediction_config,
)
from cumcm_lab.research_agent import (  # noqa: E402
    AttributionClass,
    CandidateExperiment,
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    CostLevel,
    EvidenceOperator,
    ExperimentDomain,
    ExperimentKind,
    ExperimentProposal,
    ModelKind,
    ModelingProposal,
    ModelSpec,
    RegisteredEvidenceCheck,
    RegisteredExperimentRequest,
    RegisteredPredictionRivalBinding,
    ResearchContext,
    ResearchState,
    RivalHypothesis,
    RivalRole,
    execute_registered_prediction_rival_step,
)
from cumcm_lab.research_agent.types import StateSnapshot  # noqa: E402

try:
    from init_project import create_workspace  # noqa: E402
except ModuleNotFoundError:  # imported as scripts.run_real_domain_bridge_demo
    from scripts.init_project import create_workspace  # noqa: E402


QUESTION_ID = "QBRIDGE"
SELECTED_CANDIDATE_ID = "PREDICTION-BIKE-DEMAND-ROLLING-RMSE"


def _write_demo_series(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("month", "bike_trips"))
        for index in range(48):
            year = 2022 + index // 12
            month = index % 12 + 1
            writer.writerow((f"{year:04d}-{month:02d}-01", 120.0 + 2.5 * index))


def _prediction_config() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "task": {
            "question_id": QUESTION_ID,
            "type": "time_series",
            "forecast_horizon": 3,
            "unit": "trips_per_month",
        },
        "data": {
            "file": "data/raw/bike-demand.csv",
            "time_column": "month",
            "target_column": "bike_trips",
            "feature_columns": [],
            "future_feature_file": None,
            "frequency": "MS",
            "seasonal_period": None,
        },
        "split": {
            "method": "rolling_origin",
            "initial_train_size": None,
            "test_size": 3,
            "folds": 3,
            "step": 1,
            "window_size": None,
        },
        "preprocessing": {
            "missing_strategy": "report",
            "outlier_strategy": "report",
            "scaling": "none",
            "transform": "none",
        },
        "models": {
            "enabled": [
                "last_value",
                "historical_mean",
                "drift",
                "moving_average",
                "linear_trend",
            ],
            "optional": [],
            "parameters": {"moving_average": {"window": 3}},
        },
        "selection": {
            "primary_metric": "rmse",
            "secondary_metrics": ["mae", "smape", "mase"],
            "complexity_penalty": False,
            "minimum_improvement": 0.01,
        },
        "output": {
            "save_predictions": True,
            "save_figures": True,
            "save_tables": True,
            "update_manifest": True,
            "render_paper": False,
            "update_state": True,
        },
    }


def create_demo_project(project: Path) -> tuple[Path, dict[str, Any]]:
    """Create an isolated project and return its validated prediction config."""

    create_workspace(
        project,
        project.name,
        "learning",
        "CUMCM Research Agency real-domain bridge validation",
        2026,
    )
    _write_demo_series(project / "data" / "raw" / "bike-demand.csv")
    config_path = project / "project-prediction.yaml"
    config_path.write_text(
        json.dumps(_prediction_config(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    config, _ = load_prediction_config(
        config_path,
        BUNDLE_ROOT / "schemas" / "prediction-config.schema.json",
    )
    return config_path, config


def build_demo_case(
    project: Path,
) -> tuple[ResearchContext, RegisteredPredictionRivalBinding, dict[str, Any]]:
    """Create predeclared rivals, candidates, and the selected-run binding."""

    config_path, config = create_demo_project(project)
    digest = config_sha256(config)
    condition_id = f"config-sha256:{digest}"
    quantity = "bike_trips:time_ordered_backtest_error"

    simple = RivalHypothesis(
        rival_id="R0_STABLE_LINEAR_GROWTH",
        statement="A simple trend family is adequate for the registered horizon.",
        role=RivalRole.SIMPLE,
        predictions=(("PREDICTION-NEAR-HISTORY", 0.20), (SELECTED_CANDIDATE_ID, 0.0)),
        prediction_tolerance=1e-6,
    )
    complex_rival = RivalHypothesis(
        rival_id="R1_UNMODELED_ACCELERATION",
        statement="Unmodeled acceleration makes the simple trend family materially inaccurate.",
        role=RivalRole.COMPLEX,
        predictions=(("PREDICTION-NEAR-HISTORY", 0.205), (SELECTED_CANDIDATE_ID, 5.0)),
        prediction_tolerance=0.5,
    )
    low_information = CandidateExperiment(
        experiment_id="PREDICTION-NEAR-HISTORY",
        description="A short near-history check where both rivals predict similar error.",
        expected_under=(
            (simple.rival_id, 0.20),
            (complex_rival.rival_id, 0.205),
        ),
        cost=1.0,
        cost_level=CostLevel.LOW,
    )
    selected = CandidateExperiment(
        experiment_id=SELECTED_CANDIDATE_ID,
        description=(
            "Run the existing time-ordered prediction pipeline on a late-window "
            "urban bicycle-demand backtest."
        ),
        expected_under=((simple.rival_id, 0.0), (complex_rival.rival_id, 5.0)),
        cost=1.0,
        cost_level=CostLevel.LOW,
        observed_quantity=quantity,
        metric="rmse",
        unit="trips_per_month",
        condition_id=condition_id,
    )
    context = ResearchContext(
        snapshot=StateSnapshot(
            state=ResearchState.VALIDATION_REQUIRED,
            available_artifacts=frozenset({"claim_records", "validation_plan"}),
            completion_flags=frozenset(),
        ),
        rival_hypotheses=(simple, complex_rival),
        candidate_experiments=(low_information, selected),
    )

    experiment_proposal = ExperimentProposal(
        proposal_id=SELECTED_CANDIDATE_ID,
        kind=ExperimentKind.BOUNDARY_FALSIFICATION,
        rationale=(
            "Use the registered late rolling windows to distinguish stable linear growth "
            "from material unmodeled acceleration."
        ),
        variables=("month", "bike_trips"),
        expected_signal="A finite time-ordered RMSE in trips_per_month.",
        failure_meaning="Keep the rivals unresolved or revise the forecast model class.",
        cost_level="LOW",
    )
    modeling = ModelingProposal(
        proposal_id="MODEL-PROPOSAL-PREDICTION-BRIDGE-V1",
        source_insight_id="PHASE-4-ENGINEERING-SCOPE",
        attribution=(AttributionClass.AI_PROPOSED,),
        constraints=("All validation windows occur after their training histories.",),
        parameter_implications=("Use the registered three-step forecast horizon.",),
        model_implications=("Compare simple time-series baselines on identical folds.",),
        experiment_proposals=(experiment_proposal,),
        assumptions=("The synthetic validation series is a controlled linear-growth case.",),
        limitations=("This run validates bridge behavior, not real-world bicycle demand.",),
    )
    request = RegisteredExperimentRequest(
        proposal_id=SELECTED_CANDIDATE_ID,
        domain=ExperimentDomain.PREDICTION,
        project_path=str(project.resolve()),
        config_path=config_path.relative_to(project).as_posix(),
        question_id=QUESTION_ID,
        claim_id="CLAIM-PREDICTION-BRIDGE-SIMPLE-ADEQUACY",
        modeling_accepted_by="PHASE_4_REAL_DOMAIN_BRIDGE_SCOPE",
        evidence_checks=(
            RegisteredEvidenceCheck(
                f"/questions/{QUESTION_ID}/status",
                EvidenceOperator.EQUALS,
                "validated",
            ),
            RegisteredEvidenceCheck(
                f"/questions/{QUESTION_ID}/source_experiment",
                EvidenceOperator.MATCHES_EXPERIMENT_ID,
            ),
            RegisteredEvidenceCheck(
                f"/questions/{QUESTION_ID}/result_type",
                EvidenceOperator.EQUALS,
                "prediction",
            ),
            RegisteredEvidenceCheck(
                f"/questions/{QUESTION_ID}/baseline_comparison/primary_metric",
                EvidenceOperator.EQUALS,
                "rmse",
            ),
            RegisteredEvidenceCheck(
                f"/questions/{QUESTION_ID}/baseline_comparison/selected_metric",
                EvidenceOperator.GREATER_EQUAL,
                0.0,
            ),
        ),
    )
    binding = RegisteredPredictionRivalBinding(
        candidate=selected,
        experiment_proposal=experiment_proposal,
        modeling_proposal=modeling,
        request=request,
        config_sha256=digest,
    )
    model = ModelSpec(
        model_id="PREDICTION-SIMPLE-TREND-FAMILY",
        question_id=QUESTION_ID,
        kind=ModelKind.STATISTICAL_MODEL,
        model_version="bridge-v1",
        created_by="run_real_domain_bridge_demo",
        objects=("monthly bicycle demand", "time-ordered forecast error"),
        equations=("y_t = a + b t + epsilon_t",),
        assumptions=("The validation series has no structural break.",),
        parameters=("a", "b"),
        definition_domain=("48 ordered monthly observations",),
        boundary_cases=("three-step rolling forecast horizon",),
        source_paths=("data/raw/bike-demand.csv", "project-prediction.yaml"),
    )
    claim = ClaimRecord(
        claim_id=request.claim_id,
        question_id=QUESTION_ID,
        text="A simple trend family is adequate on the registered controlled series.",
        claim_type=ClaimType.FITTING_MODEL,
        assumptions=("The claim is limited to the registered controlled series.",),
        proof_obligation="Compare time-ordered RMSE with the predeclared rival predictions.",
        numerical_support=(),
        counterexample="A registered RMSE near the acceleration rival would reject adequacy.",
        status=ClaimStatus.FORMALIZED,
        source_result_ids=(),
        created_by="run_real_domain_bridge_demo",
        model_version="bridge-v1",
    )
    return context, binding, {"model_spec": model, "claim_records": (claim,)}


def run_demo(project: Path) -> dict[str, Any]:
    context, binding, downstream = build_demo_case(project)
    trace = execute_registered_prediction_rival_step(
        context,
        binding=binding,
        post_evidence_payload=downstream,
    )
    decision = trace.outcome.context.rival_decision
    if decision is None:
        raise RuntimeError("The registered observation did not produce a rival decision.")
    payload = {
        "record_type": "non_authoritative_real_domain_bridge_trace",
        "scientific_authority": "outputs/results-manifest.json + experiment Artifact Index v2",
        "selected_discriminating_experiment": trace.selection.context.discrimination_proposal.to_dict(),
        "real_run_id": trace.execution.experiment_id,
        "result_artifact": trace.observation.artifact_path,
        "result_artifact_sha256": trace.observation.artifact_sha256,
        "raw_result_value": trace.observation.observed,
        "result_metric": trace.observation.metric,
        "result_unit": trace.observation.unit,
        "transformation": trace.observation.transformation,
        "observed_evidence": trace.observation.to_dict(),
        "rival_decision": decision.to_dict(),
        "next_research_action": trace.outcome.routing.to_dict(),
        "next_action_execution_status": (
            trace.outcome.dispatch.status.value if trace.outcome.dispatch else "NOT_DISPATCHED"
        ),
        "full_trace": trace.to_dict(),
    }
    trace_path = project / "analysis" / "real-domain-bridge-trace.json"
    trace_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    payload["trace_path"] = trace_path.relative_to(project).as_posix()
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project",
        type=Path,
        required=True,
        help="New isolated workspace path; an existing path is refused.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = run_demo(args.project.resolve())
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
