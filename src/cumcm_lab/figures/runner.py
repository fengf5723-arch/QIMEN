"""Safe project-level rendering from a validated FigureSpec and panel-data snapshot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .export import export_figure
from .spec import (
    FigureSpecError,
    HERO_LAYOUT_PRESETS,
    MODALITY_TEMPLATE,
    load_figure_spec,
    require_valid_figure_spec,
    write_figure_spec,
)
from .style import FigureProfile, PROFILES, SEMANTIC_COLORS, publication_style
from .templates import render_template


UNSUPPORTED_MULTIPANEL_COMPOSITION = "UNSUPPORTED_MULTIPANEL_COMPOSITION"


def _relative_to_project(project: Path, path: Path) -> str:
    root = project.resolve()
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError(f"Path is outside project: {path}") from exc


def _load_production_claim_ledger(
    project: Path,
    spec: Mapping[str, Any],
) -> dict[str, Any]:
    question_id = str(spec.get("question_id", ""))
    path = project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    if not path.is_file():
        raise FigureSpecError(
            f"Production Figure path requires Claim Ledger: {path.relative_to(project)}"
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FigureSpecError(f"Cannot read production Claim Ledger: {exc}") from exc
    if not isinstance(value, dict):
        raise FigureSpecError("Production Claim Ledger root must be an object")
    return value


def _profile_from_spec(spec: dict[str, Any]) -> FigureProfile:
    layout = spec["layout"]
    base = PROFILES[str(layout["profile"])]
    return FigureProfile(
        name=base.name,
        width_mm=float(layout["width_mm"]),
        height_mm=float(layout["height_mm"]),
        font_size_pt=max(base.font_size_pt, float(layout["minimum_text_pt"])),
        minimum_text_pt=float(layout["minimum_text_pt"]),
        panel_label_pt=base.panel_label_pt,
        line_width_pt=base.line_width_pt,
        marker_size_pt=base.marker_size_pt,
    )


def _layout_preset(spec: Mapping[str, Any]) -> str:
    return str(spec["layout"].get("preset", "SINGLE"))


def _ordered_panels(spec: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    panels = {str(panel["panel_id"]): panel for panel in spec["panels"]}
    order = spec["layout"].get("panel_order") or list(panels)
    return [panels[str(panel_id)] for panel_id in order]


def _panel_slots(
    figure: Any,
    *,
    preset: str,
    panels: list[Mapping[str, Any]],
    hero_panel_id: str | None,
    shared_legend: bool,
) -> dict[str, Any]:
    top = 0.86 if shared_legend else 0.96
    common = {"left": 0.06, "right": 0.98, "bottom": 0.07, "top": top}
    if preset == "HORIZONTAL_2":
        grid = figure.add_gridspec(1, 2, wspace=0.28, **common)
        slots = (grid[0, 0], grid[0, 1])
    elif preset == "VERTICAL_2":
        grid = figure.add_gridspec(2, 1, hspace=0.36, **common)
        slots = (grid[0, 0], grid[1, 0])
    elif preset == "GRID_2X2":
        grid = figure.add_gridspec(2, 2, wspace=0.28, hspace=0.36, **common)
        slots = (grid[0, 0], grid[0, 1], grid[1, 0], grid[1, 1])
    elif preset == "HERO_LEFT":
        grid = figure.add_gridspec(
            2,
            2,
            width_ratios=(1.65, 1.0),
            wspace=0.28,
            hspace=0.36,
            **common,
        )
        slots = (grid[:, 0], grid[0, 1], grid[1, 1])
    elif preset == "HERO_TOP":
        grid = figure.add_gridspec(
            2,
            2,
            height_ratios=(1.45, 1.0),
            wspace=0.28,
            hspace=0.36,
            **common,
        )
        slots = (grid[0, :], grid[1, 0], grid[1, 1])
    else:
        raise ValueError(f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: unknown preset {preset}")

    if preset in HERO_LAYOUT_PRESETS:
        hero = str(hero_panel_id)
        arranged = [next(panel for panel in panels if str(panel["panel_id"]) == hero)]
        arranged.extend(panel for panel in panels if str(panel["panel_id"]) != hero)
    else:
        arranged = panels
    return {
        str(panel["panel_id"]): slot
        for panel, slot in zip(arranged, slots, strict=True)
    }


def _position_panel_axis(
    figure: Any,
    axis: Any,
    slot: Any,
    *,
    panel_label: str | None,
    profile: FigureProfile,
) -> None:
    from matplotlib.transforms import Bbox

    box = slot.get_position(figure)
    panel_box = Bbox.from_extents(
        box.x0 + 0.15 * box.width,
        box.y0 + 0.18 * box.height,
        box.x1 - 0.05 * box.width,
        box.y1 - 0.12 * box.height,
    )
    axis.set_position(panel_box)
    if panel_label:
        figure.text(
            box.x0 + 0.01 * box.width,
            box.y1 - 0.01 * box.height,
            panel_label,
            fontsize=profile.panel_label_pt,
            fontweight="bold",
            va="top",
            ha="left",
            color=SEMANTIC_COLORS["neutral_dark"],
        )


def _legend_semantics(panel_data: Mapping[str, Any], panel_id: str) -> dict[str, str]:
    raw = panel_data.get("legend_semantics")
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: shared legend requires "
            f"legend_semantics in panel {panel_id}"
        )
    semantics = {str(label): str(meaning) for label, meaning in raw.items()}
    if any(not label.strip() or not meaning.strip() for label, meaning in semantics.items()):
        raise ValueError(
            f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: empty shared legend semantics "
            f"in panel {panel_id}"
        )
    return semantics


def _apply_shared_legend(
    axes_and_data: list[tuple[str, Any, Mapping[str, Any]]],
) -> None:
    reference: dict[str, str] | None = None
    handles_by_label: dict[str, Any] = {}
    label_order: list[str] = []
    for panel_id, axis, panel_data in axes_and_data:
        semantics = _legend_semantics(panel_data, panel_id)
        if reference is None:
            reference = semantics
        elif semantics != reference:
            raise ValueError(
                f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: shared legend semantic conflict"
            )
        handles, labels = axis.get_legend_handles_labels()
        if set(labels) != set(semantics):
            raise ValueError(
                f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: rendered legend labels do not "
                f"match declared semantics in panel {panel_id}"
            )
        for handle, label in zip(handles, labels, strict=True):
            if label not in handles_by_label:
                handles_by_label[label] = handle
                label_order.append(label)
        legend = axis.get_legend()
        if legend is not None:
            legend.remove()
    if not axes_and_data or not label_order:
        raise ValueError(
            f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: shared legend has no entries"
        )
    axes_and_data[0][1].legend(
        [handles_by_label[label] for label in label_order],
        label_order,
        loc="lower left",
        bbox_to_anchor=(0.0, 1.22),
        ncol=max(1, len(label_order)),
        frameon=False,
    )


def _require_nonoverlapping_panel_geometry(figure: Any) -> None:
    boxes = [axis.get_position() for axis in figure.axes]
    for index, box in enumerate(boxes):
        if box.x0 < 0 or box.y0 < 0 or box.x1 > 1 or box.y1 > 1:
            raise ValueError(
                f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: panel {index + 1} overflows canvas"
            )
        for other in boxes[index + 1 :]:
            if box.overlaps(other):
                raise ValueError(
                    f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: panel axes overlap"
                )


def _fit_panel_decorations(figure: Any, axes: list[Any], slot: Any, profile: FigureProfile) -> None:
    """Fit measured labels/colorbars within their allocated panel, without shrinking text."""
    from matplotlib.transforms import Bbox

    slot_box = slot.get_position(figure)
    pad_x = 3.0 / (figure.get_figwidth() * 72)
    pad_y = 3.0 / (figure.get_figheight() * 72)
    heading = (profile.panel_label_pt + 8.0) / (figure.get_figheight() * 72)
    available = Bbox.from_extents(slot_box.x0 + pad_x, slot_box.y0 + pad_y,
                                  slot_box.x1 - pad_x, slot_box.y1 - heading)
    for _ in range(4):
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        decorations = Bbox.union([axis.get_tightbbox(renderer) for axis in axes]).transformed(
            figure.transFigure.inverted())
        left = max(0.0, available.x0 - decorations.x0)
        right = max(0.0, decorations.x1 - available.x1)
        bottom = max(0.0, available.y0 - decorations.y0)
        top = max(0.0, decorations.y1 - available.y1)
        if max(left, right) < pad_x / 6 and max(bottom, top) < pad_y / 6:
            return
        positions = [axis.get_position().frozen() for axis in axes]
        current = Bbox.union(positions)
        target = Bbox.from_extents(current.x0 + left, current.y0 + bottom,
                                   current.x1 - right, current.y1 - top)
        if target.width <= 0 or target.height <= 0:
            raise ValueError(f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: labels need a larger panel")
        for axis, box in zip(axes, positions):
            axis.set_position(Bbox.from_extents(
                target.x0 + (box.x0 - current.x0) * target.width / current.width,
                target.y0 + (box.y0 - current.y0) * target.height / current.height,
                target.x0 + (box.x1 - current.x0) * target.width / current.width,
                target.y0 + (box.y1 - current.y0) * target.height / current.height))
    figure.canvas.draw()
    final = Bbox.union([axis.get_tightbbox(figure.canvas.get_renderer()) for axis in axes]).transformed(
        figure.transFigure.inverted())
    if (final.x0 < available.x0 - pad_x / 3 or final.x1 > available.x1 + pad_x / 3
            or final.y0 < available.y0 - pad_y / 3 or final.y1 > available.y1 + pad_y / 3):
        raise ValueError(f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: panel text does not fit; enlarge or simplify it")


def _render_multipanel(
    *,
    project: Path,
    spec: Mapping[str, Any],
    profile: FigureProfile,
) -> tuple[Any, list[str], list[str]]:
    import matplotlib.pyplot as plt

    preset = _layout_preset(spec)
    panels = _ordered_panels(spec)
    sources = {str(source["source_id"]): source for source in spec["source_evidence"]}
    shared_legend = bool(spec["layout"].get("shared_legend", False))
    labels = {
        str(panel_id): str(label)
        for panel_id, label in spec["layout"].get("panel_labels", {}).items()
    }
    axes_and_data: list[tuple[str, Any, Mapping[str, Any]]] = []
    panel_paths: list[str] = []
    panel_templates: list[str] = []
    with publication_style(profile):
        figure = plt.figure(figsize=profile.figsize)
        try:
            slots = _panel_slots(
                figure,
                preset=preset,
                panels=panels,
                hero_panel_id=spec["layout"].get("hero_panel_id"),
                shared_legend=shared_legend,
            )
            for panel in panels:
                panel_id = str(panel["panel_id"])
                source_id = str(panel["source_ids"][0])
                source = sources[source_id]
                relative_path = str(source["path"])
                snapshot_path = project / Path(relative_path)
                panel_data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                if not isinstance(panel_data, dict):
                    raise ValueError(
                        f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: panel {panel_id} snapshot "
                        "must be a JSON object"
                    )
                template_id = str(panel["visual"])
                projection = (
                    "3d"
                    if template_id == "structure-path-2d3d"
                    and bool(panel_data.get("use_3d", False))
                    else None
                )
                axis = figure.add_subplot(slots[panel_id], projection=projection)
                _position_panel_axis(
                    figure,
                    axis,
                    slots[panel_id],
                    panel_label=labels.get(panel_id),
                    profile=profile,
                )
                previous_axes = set(figure.axes)
                rendered_panel = render_template(
                    template_id,
                    panel_data,
                    profile,
                    target_axis=axis,
                )
                if rendered_panel.axes != [axis]:
                    raise ValueError(
                        f"{UNSUPPORTED_MULTIPANEL_COMPOSITION}: renderer {template_id} "
                        "does not expose exactly one safe vector axis"
                    )
                panel_axes = [axis, *[item for item in figure.axes if item not in previous_axes]]
                _fit_panel_decorations(figure, panel_axes, slots[panel_id], profile)
                axes_and_data.append((panel_id, axis, panel_data))
                panel_paths.append(relative_path)
                panel_templates.append(template_id)
            if shared_legend:
                _apply_shared_legend(axes_and_data)
            _require_nonoverlapping_panel_geometry(figure)
            figure.canvas.draw()
            return figure, panel_paths, panel_templates
        except Exception:
            plt.close(figure)
            raise


def render_from_spec(
    *,
    project: Path,
    spec_path: Path,
    output_directory: Path,
    panel_data_path: Path | None = None,
) -> dict[str, Any]:
    """Render one FigureSpec; never reads model caches or invokes domain workflows."""

    project = project.resolve()
    spec = load_figure_spec(spec_path)
    claim_ledger = _load_production_claim_ledger(project, spec)
    require_valid_figure_spec(
        spec,
        project=project,
        verify_hashes=True,
        claim_ledger=claim_ledger,
    )
    if spec["status"] != "planned":
        raise ValueError("Only a planned FigureSpec can enter the renderer")
    if spec["backend"] != "matplotlib":
        raise ValueError("Matplotlib runner refuses a different declared backend")
    registered_paths = {str(item["path"]) for item in spec["source_evidence"]}
    data_relative = None
    if panel_data_path is not None:
        data_relative = _relative_to_project(project, panel_data_path)
        if data_relative not in registered_paths:
            raise ValueError("Panel-data snapshot is not registered in FigureSpec source_evidence")
    output_relative = _relative_to_project(project, output_directory)
    if output_directory.exists() and any(output_directory.iterdir()):
        raise FileExistsError(f"Figure output directory is not empty: {output_directory}")
    profile = _profile_from_spec(spec)
    preset = _layout_preset(spec)
    if preset == "SINGLE":
        if panel_data_path is None:
            source_id = str(spec["panels"][0]["source_ids"][0])
            source = next(
                item for item in spec["source_evidence"] if str(item["source_id"]) == source_id
            )
            data_relative = str(source["path"])
            panel_data_path = project / Path(data_relative)
        panel_data = json.loads(panel_data_path.read_text(encoding="utf-8"))
        if not isinstance(panel_data, dict):
            raise ValueError("Panel data must be a JSON object")
        template_id = MODALITY_TEMPLATE[str(spec["modality"])]
        figure = render_template(template_id, panel_data, profile)
        panel_id = str(spec["panels"][0]["panel_id"])
        label = spec["layout"].get("panel_labels", {}).get(panel_id)
        if label:
            figure.text(0.02, 0.98, label, fontsize=profile.panel_label_pt,
                        fontweight="bold", va="top", color=SEMANTIC_COLORS["neutral_dark"])
        panel_paths = [str(data_relative)]
        panel_templates = [template_id]
    else:
        figure, panel_paths, panel_templates = _render_multipanel(
            project=project,
            spec=spec,
            profile=profile,
        )
    try:
        output_base = output_directory / str(spec["figure_id"])
        manifest = export_figure(
            figure,
            output_base,
            profile=profile,
            backend="matplotlib",
            provenance={
                "figure_spec": _relative_to_project(project, spec_path),
                "panel_data": panel_paths[0] if preset == "SINGLE" else panel_paths,
                "template_id": panel_templates[0] if preset == "SINGLE" else panel_templates,
                "layout_preset": preset,
            },
        )
    finally:
        import matplotlib.pyplot as plt

        plt.close(figure)
    automated_qa_passed = bool(
        manifest["object_qa"]["passed"] and manifest["bundle_qa"]["passed"]
    )
    rendered = dict(spec)
    rendered["status"] = "rendered" if automated_qa_passed else "qa_fail"
    rendered["render"] = {
        "backend": "matplotlib",
        "entrypoint": "scripts/render_figure_template.py",
        "outputs": [
            {
                "path": f"{output_relative}/{item['path']}",
                "sha256": item["sha256"],
                "format": item["format"],
            }
            for item in manifest["outputs"]
        ],
    }
    require_valid_figure_spec(
        rendered,
        project=project,
        verify_hashes=True,
        claim_ledger=claim_ledger,
    )
    rendered_path = output_directory / f"{spec['figure_id']}.rendered-spec.json"
    write_figure_spec(rendered_path, rendered)
    return {
        "rendered_spec": rendered_path,
        "manifest": output_base.with_suffix(".manifest.json"),
        "automated_qa_passed": automated_qa_passed,
        "outputs": [output_directory / item["path"] for item in manifest["outputs"]],
    }
