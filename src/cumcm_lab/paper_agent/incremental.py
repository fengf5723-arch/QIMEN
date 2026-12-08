"""Refresh orchestration; cache helpers retain their compatibility exports."""
from __future__ import annotations
import json
from ..paper_strategy.number_lint import extract_numbers, _normalized_number, normalize_unit, UNIT_SUFFIX, NUMBER_TRANSLATION
from pathlib import Path
from types import SimpleNamespace
from ..agent.efficiency import CacheBlocked, digest, encoded
from .io import write_json
from .incremental_cache import (MODES, STAGES, Q3_SECTIONS, DEPENDENCIES, read, inventory,
    validate_outputs, source_identity, final_audit, material, memoized_handler,
    refresh_scope, _file_hash as file_hash)

@refresh_scope
def refresh_candidate(run_dir: Path, *, mode: str, section_updates: dict[str, str] | None = None):
    """Refresh a mutable, already-authorized working candidate, without submission.

    Delivery is intentionally excluded: its existing runtime human gate remains
    authoritative. Caller retains the original and chooses a disposable copy.
    """
    from .capabilities import HANDLERS, _aux
    from .longform import assemble_longform
    from .writers import write_markdown
    root = Path(run_dir).resolve()
    if mode not in MODES:
        raise ValueError("UNKNOWN_EFFICIENCY_MODE")
    nodes = list(STAGES[:-1])
    if section_updates:
        # Only textual changes are accepted; full deterministic review follows.
        marker_path = root / "efficiency/paper.content.json"
        marker = read(marker_path)
        if not marker or marker.get("record_hash") != digest({k:v for k,v in marker.items() if k != "record_hash"}):
            raise CacheBlocked("VERIFIED_CONTENT_BASELINE_REQUIRED")
        validate_outputs(root, marker["outputs"])
        if marker["material"] != json.loads(encoded(material(root, "paper.content"))):
            raise CacheBlocked("CONTENT_INPUTS_CHANGED_REBUILD_BEFORE_LANGUAGE_EDIT")
        sections = read(root / "paper/sections.json")
        if not set(section_updates) <= set(sections) or "original_insight" in section_updates:
            raise CacheBlocked("INVALID_LANGUAGE_SECTION")
        def quantities(value):
            translated = value.translate(NUMBER_TRANSLATION)
            return [(_normalized_number(token), normalize_unit(unit[1]) if unit else "")
                    for token, offset in extract_numbers(value)
                    for unit in [UNIT_SUFFIX.match(translated, offset + len(token))]]

        for name, text in section_updates.items():
            # Receipts and provenance are checked by assembly and review, not as prose.
            if name.startswith("_"):
                continue
            if (any(_normalized_number(v) is None for v, _ in extract_numbers(text))
                    or quantities(text) != quantities(sections[name])):
                raise CacheBlocked("LANGUAGE_EDIT_CHANGED_NUMBERS:"+name)
        sections.update(section_updates)
        aux = _aux(root)
        write_json(root / "paper/sections.json", sections)
        write_markdown(root, assemble_longform(sections, figures=aux["figures"], pack=aux["pack"]))
        marker["outputs"].update(inventory(root, ["paper/sections.json", "paper/candidate.md"]))
        for ref in marker["result"].get("evidence", []):
            path = root / ref["path"]
            ref["sha256"] = file_hash(path)
            if "size" in ref:
                ref["size"] = path.stat().st_size
        marker["record_hash"] = digest({k:v for k,v in marker.items() if k != "record_hash"})
        write_json(marker_path, marker)
        write_json(root / "efficiency/language-edit.json", {"changed_sections": sorted(section_updates), "status": "pending_review"})
        nodes = ["review.findings", "typesetter.render"]
    results = {}
    for node in nodes:
        request = SimpleNamespace(inputs={"run_dir": str(root)}, step_id=node, capability=node)
        result = memoized_handler(node, HANDLERS[node], mode=mode)(request)
        results[node] = result["status"]
        if result["status"] != "SUCCESS":
            break
    return results


def refresh_figure_layout(*, project: Path, spec_path: Path, output_directory: Path,
                          layout_updates: dict):
    """Render a layout revision from the same evidence; retain the original figure."""
    from ..figures.spec import load_figure_spec, write_figure_spec
    from ..figures.runner import render_from_spec
    allowed = {"profile", "width_mm", "height_mm", "minimum_text_pt", "preset",
               "panel_labels", "panel_order", "hero_panel_id", "shared_legend"}
    if not set(layout_updates) <= allowed:
        raise ValueError("FIGURE_LAYOUT_ONLY")
    spec = load_figure_spec(spec_path)
    spec["layout"] = {**spec["layout"], **layout_updates}
    spec["status"] = "planned"
    spec.pop("render", None)
    revised = Path(output_directory).with_name(Path(output_directory).name + "-spec.json")
    write_figure_spec(revised, spec)
    return render_from_spec(project=project, spec_path=revised, output_directory=output_directory)
