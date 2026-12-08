"""Claim-to-evidence planning that reuses the existing FigureSpec pipeline."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from ..figures.spec import require_valid_figure_spec, sha256_file
from .types import ClaimRecord, ClaimType, FigureEvidencePlan, ResultRecord


_FIGURE_ROUTE: dict[ClaimType, tuple[str, str, str]] = {
    ClaimType.MECHANISM: ("schematic_or_geometry_diagram", "mechanism_strategy", "mechanism"),
    ClaimType.ALGORITHM: ("workflow_diagram", "mechanism_strategy", "process"),
    ClaimType.MONOTONIC_CLAIM: ("curve", "trend_uncertainty", "conclusion"),
    ClaimType.FEASIBLE_REGION: ("region_or_contour", "pareto_feasible_region", "conclusion"),
    ClaimType.MULTIVARIATE_RELATION: ("surface_or_contour", "structure_path_2d3d", "explanatory"),
    ClaimType.FITTING_MODEL: ("observations_fit_uncertainty", "trend_uncertainty", "conclusion"),
    ClaimType.RESIDUAL: ("residual_plot", "residual_diagnostic", "diagnostic"),
    ClaimType.MONTE_CARLO: ("convergence_and_ci", "trend_uncertainty", "robustness"),
    ClaimType.OPTIMIZATION_MODEL: ("frontier_or_objective_landscape", "pareto_feasible_region", "conclusion"),
    ClaimType.SENSITIVITY: ("sensitivity_plot", "sensitivity_robustness", "sensitivity"),
    ClaimType.NETWORK_MODEL: ("network_or_representative_path", "structure_path_2d3d", "explanatory"),
    ClaimType.CROSS_QUESTION: ("model_inheritance_diagram", "mechanism_strategy", "process"),
    ClaimType.ANALYTICAL_EQUATION: ("equation_behavior_curve", "trend_uncertainty", "explanatory"),
    ClaimType.PROBABILISTIC_MODEL: ("probability_and_interval", "trend_uncertainty", "conclusion"),
    ClaimType.GEOMETRIC_MODEL: ("exact_approximation_geometry", "structure_path_2d3d", "explanatory"),
    ClaimType.DYNAMIC_MODEL: ("trajectory_and_limit", "trend_uncertainty", "conclusion"),
}


class FigureEvidenceEngine:
    """Plan a small evidence figure without calculating scientific values."""

    def plan(
        self,
        *,
        claim: ClaimRecord,
        result: ResultRecord,
        purpose: str,
        x_variable: str | None = None,
        y_variable: str | None = None,
        optional_group: str | None = None,
        paper_location: str = "results",
        annotations: tuple[str, ...] = ("source", "unit", "evidence boundary"),
        output_format: tuple[str, ...] = ("svg", "pdf", "png"),
    ) -> FigureEvidencePlan:
        if result.result_id not in claim.source_result_ids:
            raise ValueError("Figure planning requires a ResultRecord linked by the Claim")
        figure_type, modality, evidence_role = _FIGURE_ROUTE[claim.claim_type]
        return FigureEvidencePlan(
            figure_id=f"FIG-{claim.question_id}-{claim.claim_id}-01",
            claim_id=claim.claim_id,
            purpose=purpose,
            figure_type=figure_type,
            data_source=result.artifact_path,
            data_source_hash=result.sha256,
            status="PLANNED",
            created_by="CUMCM_RESEARCH_AGENT_V1",
            model_version=result.model_version,
            x_variable=x_variable,
            y_variable=y_variable,
            optional_group=optional_group,
            annotations=annotations,
            output_format=output_format,
            paper_location=paper_location,
            modality=modality,
            evidence_role=evidence_role,
        )

    def build_figure_spec(
        self,
        *,
        project: Path,
        plan: FigureEvidencePlan,
        claim: ClaimRecord,
        result: ResultRecord,
    ) -> dict[str, object]:
        """Build an existing FigureSpec after verifying the registered source hash."""

        project = project.resolve()
        source_path = project / PurePosixPath(result.artifact_path)
        if not source_path.is_file():
            raise FileNotFoundError(f"Registered figure source does not exist: {source_path}")
        actual_hash = sha256_file(source_path)
        if actual_hash.lower() != result.sha256.lower():
            raise ValueError("Registered result source hash is stale")
        variable_text = ", ".join(
            item for item in (plan.x_variable, plan.y_variable, plan.optional_group) if item
        ) or "registered variables"
        spec: dict[str, object] = {
            "schema_version": 1,
            "figure_id": plan.figure_id,
            "question_id": claim.question_id,
            "core_conclusion": claim.text,
            "reviewer_question": f"What registered evidence supports {claim.claim_id}?",
            "why_figure": plan.purpose,
            "evidence_role": plan.evidence_role,
            "modality": plan.modality,
            "backend": "matplotlib",
            "claim_ids": [claim.claim_id],
            "source_evidence": [
                {
                    "source_id": result.result_id,
                    "path": result.artifact_path,
                    "sha256": result.sha256,
                    "evidence_type": "registered_result_snapshot",
                    "source_experiment": result.source_experiment,
                    "notes": f"Result adapter source: {result.source}",
                }
            ],
            "epistemic_boundary": {
                "allowed_claims": [claim.text],
                "required_qualifiers": [
                    "The figure only visualizes registered evidence and does not upgrade Claim status."
                ],
                "forbidden_claims": [
                    "Numerical appearance must not be presented as a proof, causal result, or global optimum."
                ],
            },
            "panels": [
                {
                    "panel_id": "a",
                    "question": f"How does the registered evidence bear on {claim.claim_id}?",
                    "visual": f"{plan.figure_type} using {variable_text}.",
                    "source_ids": [result.result_id],
                    "annotations": list(plan.annotations),
                }
            ],
            "layout": {
                "profile": "single_column",
                "width_mm": 89,
                "height_mm": 62,
                "minimum_text_pt": 5.5,
                "reading_order": ["a"],
            },
            "caption": {
                "lead": claim.text,
                "methods": f"Values are read from the hash-verified source {result.artifact_path}.",
                "limitations": "The figure adds no scientific values and is not independent proof.",
            },
            "qa": {
                "required_checks": [
                    "source_hash", "editable_svg_text", "final_size_text", "clipping",
                ],
                "reviewer_checks": ["The declared reviewer question is answered by registered evidence."],
            },
            "status": "planned",
        }
        require_valid_figure_spec(spec, project=project, verify_hashes=True)
        return spec
