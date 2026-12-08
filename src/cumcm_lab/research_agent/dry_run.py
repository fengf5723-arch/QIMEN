"""Tiny end-to-end Research Agent dry run on a transparent analytical toy."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..figures.runner import render_from_spec
from ..figures.spec import sha256_file, write_figure_spec
from .evidence import FigureEvidenceEngine
from .handoff import build_paper_handoff
from .model_closure import ModelClosureEngine
from .orchestrator import ResearchContext, ResearchOrchestrator
from .state_machine import ResearchStateMachine
from .types import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    ModelKind,
    ModelSpec,
    ResearchState,
    ResultRecord,
    StateSnapshot,
    ValidationRecord,
)
from .validation import ValidationPlanner
from .visual_qa import build_visual_qa_report


def _write_json(path: Path, value: Any) -> Path:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite dry-run artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _write_documents(destination: Path, figure_png: Path, claim_text: str, result_value: float) -> tuple[Path, Path]:
    """Make a one-page toy DOCX/PDF; production writing remains downstream-owned."""

    from docx import Document
    from docx.shared import Cm
    import matplotlib.pyplot as plt

    paper_directory = destination / "paper"
    paper_directory.mkdir(parents=True, exist_ok=True)
    docx_path = paper_directory / "paper.docx"
    pdf_path = paper_directory / "paper.pdf"
    if docx_path.exists() or pdf_path.exists():
        raise FileExistsError("Refusing to overwrite toy paper output")

    section_text = (
        f"For y=x^2+lambda*x with x>=0 and lambda>=0, dy/dx=2x+lambda>=0; "
        f"therefore the response is non-decreasing in x. The frozen toy evaluation gives "
        f"y(4)={result_value:g} for lambda=1. The sampled points support the implementation "
        "check but are not used as the proof."
    )
    document = Document()
    document.add_heading("CUMCM Research Agent V1 Toy Paper", level=0)
    document.add_heading("Model and validation", level=1)
    document.add_paragraph(section_text)
    document.add_picture(str(figure_png), width=Cm(12.5))
    document.add_paragraph("Figure 1. Hash-verified numerical evaluation of the analytical toy model.")
    document.add_paragraph(f"Claim: {claim_text}")
    document.save(docx_path)

    with plt.rc_context({"savefig.bbox": "standard", "figure.autolayout": False}):
        page = plt.figure(figsize=(8.27, 11.69))
        page.text(0.5, 0.94, "CUMCM Research Agent V1 Toy Paper", ha="center", va="top", fontsize=16, weight="bold")
        page.text(0.10, 0.87, "Model and validation", ha="left", va="top", fontsize=12, weight="bold")
        page.text(0.10, 0.82, section_text, ha="left", va="top", fontsize=9.5, wrap=True)
        image_axis = page.add_axes((0.16, 0.35, 0.68, 0.34))
        image_axis.imshow(plt.imread(figure_png))
        image_axis.axis("off")
        page.text(
            0.5, 0.31,
            "Figure 1. Hash-verified numerical evaluation of the analytical toy model.",
            ha="center", va="top", fontsize=8.5,
        )
        page.savefig(pdf_path, format="pdf", bbox_inches=None, metadata={"CreationDate": None, "ModDate": None})
        plt.close(page)
    return docx_path, pdf_path


def _visual_qa(pdf_path: Path, *, figure_qa_passed: bool) -> dict[str, Any]:
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo is None:
        raise RuntimeError("pdfinfo is required for the lightweight Visual QA dry run")
    completed = subprocess.run(
        [pdfinfo, str(pdf_path)], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError("pdfinfo failed: " + completed.stderr.strip())
    pages_match = re.search(r"^Pages:\s+(\d+)$", completed.stdout, re.MULTILINE)
    page_size_match = re.search(r"^Page size:\s+([0-9.]+) x ([0-9.]+) pts", completed.stdout, re.MULTILINE)
    page_count = int(pages_match.group(1)) if pages_match else 0
    a4_page = bool(
        page_size_match
        and abs(float(page_size_match.group(1)) - 595.3) < 2
        and abs(float(page_size_match.group(2)) - 841.9) < 2
    )
    findings: list[dict[str, Any]] = []
    if page_count != 1:
        findings.append({
            "page": max(page_count, 1), "issue": "page_layout_issue", "severity": "high",
            "suggested_fix": "Keep the synthetic dry-run paper to one inspectable page.",
        })
    if not a4_page:
        findings.append({
            "page": 1, "issue": "page_layout_issue", "severity": "high",
            "suggested_fix": "Restore the declared A4 page size for the generated PDF.",
        })
    if not figure_qa_passed:
        findings.append({
            "page": 1, "issue": "unreadable_annotations", "severity": "high",
            "suggested_fix": "Repair figure object/export QA before embedding it in the paper.",
        })
    report = build_visual_qa_report(findings)
    report.update({
        "pages_inspected": page_count,
        "checks": {
            "a4_page_size": a4_page,
            "figure_object_and_export_qa_passed": figure_qa_passed,
            "page_count_is_one": page_count == 1,
        },
        "scope": "Lightweight synthetic PDF check; production delivery still requires real page-scale visual inspection.",
    })
    return report


def run_toy_dry_run(destination: Path) -> dict[str, Any]:
    destination = destination.resolve()
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"Dry-run destination must be absent or empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)

    model = ModelSpec(
        model_id="MODEL-Q1-ANALYTICAL-TOY",
        question_id="Q1",
        kind=ModelKind.ANALYTICAL_MODEL,
        model_version="1.0",
        created_by="CUMCM_RESEARCH_AGENT_V1_DRY_RUN",
        objects=("nonnegative input x", "response y"),
        parameters=("lambda>=0",),
        equations=("y=x^2+lambda*x", "dy/dx=2*x+lambda"),
        definition_domain=("x>=0", "lambda>=0"),
        boundary_cases=("x=0", "lambda=0"),
        assumptions=("x and lambda are real-valued",),
        analytical_hints=("monotonicity", "degeneracy at lambda=0"),
    )
    claim = ClaimRecord(
        claim_id="CLAIM-Q1-MONOTONIC-001",
        question_id="Q1",
        text="For x>=0 and lambda>=0, y=x^2+lambda*x is non-decreasing in x.",
        claim_type=ClaimType.MONOTONIC_CLAIM,
        assumptions=model.assumptions,
        proof_obligation="Show dy/dx=2*x+lambda>=0 on x>=0 and lambda>=0.",
        numerical_support=("Evaluate ordered points x=0,1,2,3,4 at lambda=1.",),
        counterexample="Any x>=0, lambda>=0 with 2*x+lambda<0 would reject the Claim.",
        status=ClaimStatus.PROVED,
        source_result_ids=("RESULT-Q1-TOY-001",),
        created_by="CUMCM_RESEARCH_AGENT_V1_DRY_RUN",
        model_version=model.model_version,
    )
    degeneracy = ModelClosureEngine.degeneracy_check(
        current_model=model.model_id,
        limit_operation="lambda -> 0",
        expected_reduced_model="y=x^2",
        actual_result="y=x^2",
        interpretation="The supplied analytical limit reduces to the simpler quadratic model.",
    )
    closure = ModelClosureEngine().close(model, (claim,), degeneracy_checks=(degeneracy,))
    if not closure.complete:
        raise RuntimeError(f"Toy model closure failed: {closure.blockers}")
    _write_json(destination / "MODEL_SPEC.json", model.to_dict())
    _write_json(destination / "model-closure-report.json", closure.to_dict())

    x_values = [0, 1, 2, 3, 4]
    y_values = [x * x + x for x in x_values]
    panel_data = {
        "x": x_values,
        "y": y_values,
        "lower": y_values,
        "upper": y_values,
        "xlabel": "x",
        "ylabel": "y = x^2 + x",
        "estimate_label": "Registered numerical evaluation (lambda=1)",
        "interval_label": "Exact deterministic value",
    }
    panel_path = _write_json(destination / "results" / "panel-data.json", panel_data)
    result = ResultRecord(
        result_id="RESULT-Q1-TOY-001",
        question_id="Q1",
        source="synthetic analytical dry-run evaluation",
        artifact_path=panel_path.relative_to(destination).as_posix(),
        sha256=sha256_file(panel_path),
        status="validated",
        created_by="CUMCM_RESEARCH_AGENT_V1_DRY_RUN",
        model_version=model.model_version,
        source_experiment="EXP-Q1-TOY-001",
    )

    plans = ValidationPlanner().plan(claim, model)
    validation = ValidationRecord(
        validation_id="VALIDATION-Q1-TOY-001",
        claim_id=claim.claim_id,
        plan=plans[0],
        status="PASSED",
        evidence_paths=(result.artifact_path, "MODEL_SPEC.json"),
        interpretation=(
            "The derivative is nonnegative on the full declared domain. Ordered toy points "
            "also pass, but the numerical check is recorded only as implementation support."
        ),
        created_by="CUMCM_RESEARCH_AGENT_V1_DRY_RUN",
        model_version=model.model_version,
    )
    _write_json(destination / "validation" / "validation-plan.json", [item.to_dict() for item in plans])
    _write_json(destination / "validation" / "validation-record.json", validation.to_dict())

    evidence_engine = FigureEvidenceEngine()
    figure_plan = evidence_engine.plan(
        claim=claim,
        result=result,
        purpose="Show the registered numerical behavior while keeping the derivative as the proof source.",
        x_variable="x",
        y_variable="y",
        paper_location="Model and validation",
    )
    figure_spec = evidence_engine.build_figure_spec(
        project=destination, plan=figure_plan, claim=claim, result=result,
    )
    figure_spec_path = destination / "figures" / "figure-spec.json"
    write_figure_spec(figure_spec_path, figure_spec)
    ledger_path = destination / "paper" / "strategy" / "Q1-claim-ledger.json"
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(
        ledger_path,
        {
            "schema_version": 1,
            "question_id": "Q1",
            "claims": [
                {
                    "claim_id": claim.claim_id,
                    "question_id": "Q1",
                    "section": "results",
                    "claim_text": claim.text,
                    "claim_type": "comparison",
                    "claim_strength": "measured",
                    "source_experiment": "EXP-Q1-TOY-001",
                    "source_table": None,
                    "source_figure": None,
                    "source_data": result.artifact_path,
                    "source_artifact": result.artifact_path,
                    "source_human_gate": None,
                    "human_reasoning_entry": None,
                    "citation_ids": [],
                    "verification_status": "verified",
                    "allowed_wording": "must remain within the structured ceiling",
                    "forbidden_wording": "no epistemic upgrade",
                    "numeric_values": [],
                    "number_evidence": [],
                    "limitation": None,
                    "evidence_strength": "VALIDATED",
                    "hard_constraint_ids": [],
                }
            ],
        },
    )
    rendered = render_from_spec(
        project=destination,
        spec_path=figure_spec_path,
        panel_data_path=panel_path,
        output_directory=destination / "figures" / "Q1",
    )
    rendered_outputs = {path.suffix.lower(): path for path in rendered["outputs"]}

    paper_handoff = build_paper_handoff(
        model=model,
        question_dependencies=(),
        claims=(claim,),
        results=(result,),
        figures=(figure_plan,),
        validations=(validation,),
        innovation_provenance={
            "ORIGIN": "TEST_FIXTURE",
            "USER_ORIGINATED": False,
            "purpose": "Automated smoke only; no competition innovation is claimed.",
        },
    )
    _write_json(destination / "CLAIM_LEDGER.json", [claim.to_dict()])
    _write_json(destination / "RESULT_REGISTRY.json", [result.to_dict()])
    _write_json(destination / "FIGURE_REGISTRY.json", [figure_plan.to_dict()])
    _write_json(destination / "FINAL_HANDOFF.json", paper_handoff)

    section_path = destination / "paper" / "section.md"
    section_path.parent.mkdir(parents=True, exist_ok=True)
    section_path.write_text(
        "# Model and validation\n\n"
        "For $y=x^2+\\lambda x$ on $x\\ge0$ and $\\lambda\\ge0$, "
        "$\\partial y/\\partial x=2x+\\lambda\\ge0$, so the response is non-decreasing. "
        "The frozen numerical evaluation at $\\lambda=1$ gives $y(4)=20$ and checks the implementation; "
        "the sampled points are not used as proof.\n",
        encoding="utf-8",
    )
    docx_path, pdf_path = _write_documents(
        destination, rendered_outputs[".png"], claim.text, float(y_values[-1])
    )
    visual_qa = _visual_qa(pdf_path, figure_qa_passed=bool(rendered["automated_qa_passed"]))
    _write_json(destination / "paper" / "VISUAL_QA_REPORT.json", visual_qa)
    if not visual_qa["passed"]:
        raise RuntimeError("Toy visual QA failed")

    machine = ResearchStateMachine()
    orchestrator = ResearchOrchestrator()
    snapshot = StateSnapshot(
        state=ResearchState.PROBLEM_INGEST,
        available_artifacts=frozenset(),
        completion_flags=frozenset(),
    )
    routes: list[dict[str, Any]] = []

    def advance(target: ResearchState, *, origin: str | None = None) -> None:
        nonlocal snapshot
        policy = machine.policy(snapshot.state)
        snapshot = machine.with_evidence(
            snapshot,
            artifacts=tuple(policy.required_inputs),
            flags=tuple(policy.completion_flags),
            insight_origin=origin,
        )
        routes.append(orchestrator.route(ResearchContext(snapshot=snapshot)).to_dict())
        snapshot = machine.transition(snapshot, target, reason="toy dry-run evidence satisfied")

    advance(ResearchState.PROBLEM_ANALYSIS)
    advance(ResearchState.MATH_ABSTRACTION)
    advance(ResearchState.STRUCTURE_DISCOVERY)
    advance(ResearchState.USER_INSIGHT_REQUIRED)
    routes.append(orchestrator.route(ResearchContext(snapshot=snapshot, user_insight_required=True)).to_dict())
    advance(ResearchState.MODEL_FORMALIZATION, origin="TEST_FIXTURE")
    advance(ResearchState.MODEL_CLOSURE)
    advance(ResearchState.EXPERIMENT_REQUIRED)
    advance(ResearchState.EXPERIMENT_RUNNING)
    advance(ResearchState.VALIDATION_REQUIRED)
    advance(ResearchState.FIGURE_PLANNING)
    advance(ResearchState.PAPER_DRAFT)
    advance(ResearchState.PAPER_REVIEW)
    advance(ResearchState.VISUAL_QA)
    advance(ResearchState.DELIVERY_READY)
    advance(ResearchState.COMPLETE)
    snapshot = machine.with_evidence(snapshot, artifacts=("final_handoff",), flags=("complete",))
    _write_json(destination / "research-state-history.json", snapshot.to_dict())
    _write_json(destination / "router-decisions.json", routes)

    summary = {
        "schema_version": 1,
        "status": "PASS",
        "test_budget_used": "LOW",
        "insight_origin": "TEST_FIXTURE",
        "final_state": snapshot.state.value,
        "model_closure": closure.complete,
        "validation": validation.status,
        "figure_qa": rendered["automated_qa_passed"],
        "visual_qa": visual_qa["passed"],
        "paper_docx": docx_path.relative_to(destination).as_posix(),
        "paper_pdf": pdf_path.relative_to(destination).as_posix(),
        "paper_section": section_path.relative_to(destination).as_posix(),
        "figure_outputs": [path.relative_to(destination).as_posix() for path in rendered["outputs"]],
    }
    _write_json(destination / "dry-run-summary.json", summary)
    return summary
