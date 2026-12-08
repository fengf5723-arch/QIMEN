"""Versioned FigureSpec validation with evidence and epistemic safeguards."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


FIGURE_SPEC_VERSION = 1
EVIDENCE_ROLES = {
    "conclusion",
    "diagnostic",
    "robustness",
    "sensitivity",
    "mechanism",
    "process",
    "explanatory",
}
MODALITY_TEMPLATE = {
    "trend_uncertainty": "trend-uncertainty",
    "model_comparison": "model-comparison",
    "residual_diagnostic": "residual-diagnostic",
    "sensitivity_robustness": "sensitivity-robustness",
    "pareto_feasible_region": "pareto-feasible-region",
    "heatmap_ranking_stability": "heatmap-ranking-stability",
    "structure_path_2d3d": "structure-path-2d3d",
    "mechanism_strategy": "mechanism-strategy",
    "threshold_phase": "threshold-phase",
    "search_space_compression": "search-space-compression",
    "distribution": "distribution",
    "parameter_contour": "parameter-contour",
    "scatter_fit": "scatter-fit",
    "bar_chart": "bar-chart",
    "boxplot": "boxplot",
    "trajectory": "trajectory",
    "coverage_region": "coverage-region",
    "surface_3d": "surface-3d",
    "convergence": "convergence",
    "paired_raincloud": "paired-raincloud",
    "cv_roc_ci": "cv-roc-ci",
    "taylor_diagram": "taylor-diagram",
    "prediction_marginal_grid": "prediction-marginal-grid",
    "corr_split_violin": "corr-split-violin",
    "shap_summary_combo": "shap-summary-combo",
}
MODALITIES = frozenset(MODALITY_TEMPLATE)
TEMPLATE_MODALITY = {template: modality for modality, template in MODALITY_TEMPLATE.items()}
BACKENDS = {"matplotlib", "matlab", "drawio", "academic_svg"}
PROFILES = {
    "single_column",
    "double_column",
    "full_page",
    "competition_single_column",
    "competition_double_column",
    "competition_full_width",
    "full_page_figure",
}
STATUSES = {"planned", "rendered", "qa_pass", "qa_fail", "frozen"}
LAYOUT_PRESET_PANEL_COUNTS = {
    "SINGLE": 1,
    "HORIZONTAL_2": 2,
    "VERTICAL_2": 2,
    "GRID_2X2": 4,
    "HERO_LEFT": 3,
    "HERO_TOP": 3,
}
HERO_LAYOUT_PRESETS = frozenset({"HERO_LEFT", "HERO_TOP"})

REQUIRED_FIELDS = {
    "schema_version",
    "figure_id",
    "question_id",
    "core_conclusion",
    "reviewer_question",
    "why_figure",
    "evidence_role",
    "modality",
    "backend",
    "source_evidence",
    "epistemic_boundary",
    "panels",
    "layout",
    "caption",
    "qa",
    "status",
}


class FigureSpecError(ValueError):
    """Raised when a FigureSpec is incomplete, unsafe, or stale."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_relative_path(value: Any) -> bool:
    if not _nonempty(value) or "\\" in value:
        return False
    pure = PurePosixPath(value)
    return not pure.is_absolute() and ".." not in pure.parts


def _require_nonempty_list(
    value: Any,
    field: str,
    errors: list[str],
    *,
    strings: bool = False,
) -> list[Any]:
    if not isinstance(value, list) or not value:
        errors.append(f"{field}: must be a non-empty list")
        return []
    if strings and any(not _nonempty(item) for item in value):
        errors.append(f"{field}: entries must be non-empty strings")
    return value


def validate_figure_spec(
    spec: Mapping[str, Any],
    *,
    project: Path | None = None,
    verify_hashes: bool = False,
    claim_ledger: Mapping[str, Any] | None = None,
) -> list[str]:
    """Return deterministic validation findings for one FigureSpec.

    Project paths are POSIX-style relative paths. Hash verification is opt-in so
    planning can happen before a source snapshot exists; rendering and freezing
    must enable it.
    """

    errors: list[str] = []
    missing = sorted(REQUIRED_FIELDS.difference(spec))
    errors.extend(f"missing:{field}" for field in missing)
    if spec.get("schema_version") != FIGURE_SPEC_VERSION:
        errors.append("schema_version: expected 1")

    for field in (
        "figure_id",
        "question_id",
        "core_conclusion",
        "reviewer_question",
        "why_figure",
    ):
        if not _nonempty(spec.get(field)):
            errors.append(f"{field}: required")

    claim_ids: list[Any] = []
    if "claim_ids" in spec:
        claim_ids = _require_nonempty_list(
            spec.get("claim_ids"), "claim_ids", errors, strings=True
        )
        if len({str(item) for item in claim_ids}) != len(claim_ids):
            errors.append("claim_ids: duplicate Claim id")

    if spec.get("evidence_role") not in EVIDENCE_ROLES:
        errors.append("evidence_role: unsupported")
    if spec.get("modality") not in MODALITIES:
        errors.append("modality: unsupported")
    if spec.get("backend") not in BACKENDS:
        errors.append("backend: unsupported")
    if spec.get("status") not in STATUSES:
        errors.append("status: unsupported")

    sources = _require_nonempty_list(spec.get("source_evidence"), "source_evidence", errors)
    source_ids: set[str] = set()
    for index, item in enumerate(sources):
        prefix = f"source_evidence[{index}]"
        if not isinstance(item, Mapping):
            errors.append(f"{prefix}: must be an object")
            continue
        source_id = item.get("source_id")
        if not _nonempty(source_id):
            errors.append(f"{prefix}.source_id: required")
        elif source_id in source_ids:
            errors.append(f"{prefix}.source_id: duplicate")
        else:
            source_ids.add(str(source_id))
        relative = item.get("path")
        if not _safe_relative_path(relative):
            errors.append(f"{prefix}.path: unsafe or empty")
            continue
        digest = item.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            errors.append(f"{prefix}.sha256: expected 64 hex characters")
        elif any(char not in "0123456789abcdefABCDEF" for char in digest):
            errors.append(f"{prefix}.sha256: invalid hexadecimal digest")
        if not _nonempty(item.get("evidence_type")):
            errors.append(f"{prefix}.evidence_type: required")
        if project is not None:
            source_path = project / PurePosixPath(str(relative))
            if not source_path.is_file():
                errors.append(f"{prefix}.path: not found")
            elif verify_hashes and isinstance(digest, str):
                if sha256_file(source_path).lower() != digest.lower():
                    errors.append(f"{prefix}.sha256: stale source")

    boundary = spec.get("epistemic_boundary")
    if not isinstance(boundary, Mapping):
        errors.append("epistemic_boundary: must be an object")
    else:
        for field in ("allowed_claims", "required_qualifiers", "forbidden_claims"):
            _require_nonempty_list(
                boundary.get(field),
                f"epistemic_boundary.{field}",
                errors,
                strings=True,
            )

    panels = _require_nonempty_list(spec.get("panels"), "panels", errors)
    panel_ids: set[str] = set()
    for index, panel in enumerate(panels):
        prefix = f"panels[{index}]"
        if not isinstance(panel, Mapping):
            errors.append(f"{prefix}: must be an object")
            continue
        panel_id = panel.get("panel_id")
        if not _nonempty(panel_id):
            errors.append(f"{prefix}.panel_id: required")
        elif panel_id in panel_ids:
            errors.append(f"{prefix}.panel_id: duplicate")
        else:
            panel_ids.add(str(panel_id))
        if not _nonempty(panel.get("question")):
            errors.append(f"{prefix}.question: required")
        refs = _require_nonempty_list(panel.get("source_ids"), f"{prefix}.source_ids", errors)
        unknown = sorted(str(ref) for ref in refs if str(ref) not in source_ids)
        if unknown:
            errors.append(f"{prefix}.source_ids: unknown {','.join(unknown)}")

    layout = spec.get("layout")
    if not isinstance(layout, Mapping):
        errors.append("layout: must be an object")
    else:
        if layout.get("profile") not in PROFILES:
            errors.append("layout.profile: unsupported")
        for field in ("width_mm", "height_mm", "minimum_text_pt"):
            value = layout.get(field)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                errors.append(f"layout.{field}: must be positive")

        preset = layout.get("preset", "SINGLE")
        if not isinstance(preset, str) or preset not in LAYOUT_PRESET_PANEL_COUNTS:
            errors.append("layout.preset: unsupported")
        else:
            expected = LAYOUT_PRESET_PANEL_COUNTS[str(preset)]
            if len(panels) != expected:
                errors.append(
                    f"layout.preset: {preset} requires {expected} panel(s), got {len(panels)}"
                )

        ordered_ids = [
            str(panel.get("panel_id"))
            for panel in panels
            if isinstance(panel, Mapping) and _nonempty(panel.get("panel_id"))
        ]
        declared_order = layout.get("panel_order")
        if declared_order is not None:
            order = _require_nonempty_list(
                declared_order,
                "layout.panel_order",
                errors,
                strings=True,
            )
            normalized_order = [str(item) for item in order]
            if len(normalized_order) != len(set(normalized_order)):
                errors.append("layout.panel_order: duplicate panel id")
            missing_order = sorted(set(ordered_ids) - set(normalized_order))
            unknown_order = sorted(set(normalized_order) - set(ordered_ids))
            if missing_order:
                errors.append(
                    "layout.panel_order: missing " + ",".join(missing_order)
                )
            if unknown_order:
                errors.append(
                    "layout.panel_order: unknown " + ",".join(unknown_order)
                )
        else:
            normalized_order = ordered_ids

        hero_panel_id = layout.get("hero_panel_id")
        if isinstance(preset, str) and preset in HERO_LAYOUT_PRESETS:
            if not _nonempty(hero_panel_id):
                errors.append("layout.hero_panel_id: required for hero preset")
            elif str(hero_panel_id) not in set(ordered_ids):
                errors.append("layout.hero_panel_id: unknown panel id")
        elif hero_panel_id is not None:
            errors.append("layout.hero_panel_id: only allowed for hero preset")

        shared_legend = layout.get("shared_legend", False)
        if not isinstance(shared_legend, bool):
            errors.append("layout.shared_legend: must be boolean")

        panel_labels = layout.get("panel_labels")
        if panel_labels is not None:
            if not isinstance(panel_labels, Mapping):
                errors.append("layout.panel_labels: must be an object")
            else:
                unknown_labels = sorted(
                    str(panel_id)
                    for panel_id in panel_labels
                    if str(panel_id) not in set(ordered_ids)
                )
                if unknown_labels:
                    errors.append(
                        "layout.panel_labels: unknown " + ",".join(unknown_labels)
                    )
                if any(not _nonempty(label) for label in panel_labels.values()):
                    errors.append("layout.panel_labels: labels must be non-empty strings")
                normalized_labels = [str(label) for label in panel_labels.values()]
                if len(normalized_labels) != len(set(normalized_labels)):
                    errors.append("layout.panel_labels: labels must be unique")

        if isinstance(preset, str) and preset in LAYOUT_PRESET_PANEL_COUNTS and preset != "SINGLE":
            panel_by_id = {
                str(panel.get("panel_id")): panel
                for panel in panels
                if isinstance(panel, Mapping) and _nonempty(panel.get("panel_id"))
            }
            for panel_id in normalized_order:
                panel = panel_by_id.get(panel_id)
                if panel is None:
                    continue
                refs = panel.get("source_ids")
                if not isinstance(refs, list) or len(refs) != 1:
                    errors.append(
                        f"panels[{panel_id}].source_ids: multi-panel composition requires exactly one snapshot"
                    )
                if panel.get("visual") not in TEMPLATE_MODALITY:
                    errors.append(
                        f"panels[{panel_id}].visual: multi-panel composition requires a registered template id"
                    )
            primary_panel_id = (
                str(hero_panel_id)
                if preset in HERO_LAYOUT_PRESETS and _nonempty(hero_panel_id)
                else (normalized_order[0] if normalized_order else "")
            )
            primary_panel = panel_by_id.get(primary_panel_id)
            if (
                primary_panel is not None
                and MODALITY_TEMPLATE.get(str(spec.get("modality")))
                != primary_panel.get("visual")
            ):
                errors.append(
                    "modality: must match the first or explicitly designated hero panel template"
                )

    caption = spec.get("caption")
    if not isinstance(caption, Mapping):
        errors.append("caption: must be an object")
    else:
        for field in ("lead", "methods", "limitations"):
            if not _nonempty(caption.get(field)):
                errors.append(f"caption.{field}: required")

    qa = spec.get("qa")
    if not isinstance(qa, Mapping):
        errors.append("qa: must be an object")
    else:
        _require_nonempty_list(qa.get("required_checks"), "qa.required_checks", errors, strings=True)

    if spec.get("status") in {"rendered", "qa_pass", "qa_fail", "frozen"}:
        render = spec.get("render")
        if not isinstance(render, Mapping):
            errors.append("render: required after planning")
        else:
            if render.get("backend") != spec.get("backend"):
                errors.append("render.backend: backend exclusivity violated")
            _require_nonempty_list(render.get("outputs"), "render.outputs", errors)
    if spec.get("status") == "frozen" and not verify_hashes:
        errors.append("frozen: source hashes must be verified")
    if claim_ledger is not None:
        from ..paper_strategy.claim_ledger_validation import audit_claim_promotion

        if not claim_ids:
            errors.append("claim_ids: required with canonical Claim Ledger")
        audit = audit_claim_promotion(
            project or Path("."),
            dict(claim_ledger),
            figure_specs=[spec],
        )
        ledger_claims = {
            str(item.get("claim_id")): item
            for item in claim_ledger.get("claims", [])
            if isinstance(item, Mapping)
        }
        for claim_id in (str(item) for item in claim_ids):
            claim = ledger_claims.get(claim_id)
            if claim is not None and claim.get("verification_status") != "verified":
                errors.append(f"claim_ids: Claim is not verified:{claim_id}")
            if claim is not None and claim.get("question_id") != spec.get("question_id"):
                errors.append(f"claim_ids: question mismatch:{claim_id}")
        for finding in audit.get("findings", []):
            code = str(finding.get("code", ""))
            if code in {
                "CLAIM_LEDGER_INVALID",
                "FIGURE_CLAIM_ID_UNKNOWN",
                "FEASIBILITY_FIGURE_OMITS_DECISIVE_VARIABLE",
                "CLAIM_DEPENDS_ON_FAILED_HARD_CONSTRAINT",
            }:
                errors.append(
                    f"claim_promotion:{code}:{finding.get('claim_id') or finding.get('figure_id')}"
                )
    return sorted(set(errors))


def require_valid_figure_spec(
    spec: Mapping[str, Any],
    *,
    project: Path | None = None,
    verify_hashes: bool = False,
    claim_ledger: Mapping[str, Any] | None = None,
) -> None:
    errors = validate_figure_spec(
        spec,
        project=project,
        verify_hashes=verify_hashes,
        claim_ledger=claim_ledger,
    )
    if errors:
        raise FigureSpecError("Invalid FigureSpec: " + "; ".join(errors))


def load_figure_spec(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise FigureSpecError("FigureSpec root must be an object")
    return value


def write_figure_spec(path: Path, spec: Mapping[str, Any], *, overwrite: bool = False) -> Path:
    require_valid_figure_spec(spec)
    if path.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite FigureSpec: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            json.dump(dict(spec), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return path
