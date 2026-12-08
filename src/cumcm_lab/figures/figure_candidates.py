"""Import host/external visual candidates and record explicit composition choices.

No image model is called here. Pixels are inspected by the host; normalized
metadata drives placement. Only science.json supplies scientific content.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
from pathlib import Path

from .composition_style import load_intent, read_json, render_scene, write_json
from .spec import sha256_file

METADATA = ("axis", "reading_order", "module_regions", "visual_focus",
            "suitable_for", "borrow", "untrusted", "recommendation")
LAYOUT_KEYS = {"width", "height", "elements", "relations", "regions"}
RECORD_KEYS = {"schema_version", "candidate_id", "description", "image", "origin",
               "inspection", "layout", *METADATA}


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    allow_nan=False).encode("utf-8")).hexdigest()


def local_file(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing or nonlocal candidate evidence: {name}")
    return path


def intent_identity(intent: dict) -> str:
    value = copy.deepcopy(intent)
    value["science_source"].pop("path", None)
    return fingerprint(value)


def validate_layout(layout: dict, intent: dict, science: dict) -> None:
    if set(layout) - LAYOUT_KEYS:
        raise ValueError("Layout may only contain placement and grouping fields")
    render_scene(intent, science, {"schema_version": 1, "figure_id": intent["figure_id"],
                 "width_mm": intent["page_target"]["width_mm"], **layout})


def _record(record: dict, root: Path, intent: dict, science: dict) -> tuple[dict, Path | None]:
    if set(record) - RECORD_KEYS or record.get("schema_version") != 2:
        raise ValueError("Expected supported candidate v2 fields")
    cid = record.get("candidate_id", "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", cid):
        raise ValueError("Candidate requires a stable safe candidate_id")
    for key in METADATA:
        if not record.get(key):
            raise ValueError(f"Missing candidate metadata: {key}")
    if not record.get("description") and not record.get("image"):
        raise ValueError("Candidate needs an image or a description")
    if set(record["reading_order"]) != set(science["objects"]) or len(record["reading_order"]) != len(science["objects"]):
        raise ValueError("Reading order must cover all scientific objects exactly once")
    regions = record["module_regions"]
    members = [member for region in regions for member in region["members"]]
    if sorted(members) != sorted(science["objects"]):
        raise ValueError("Module regions must partition the scientific objects")
    if record["layout"].get("regions"):
        rendered_regions = [{"id":r["id"], "members":r["members"]} for r in record["layout"]["regions"]]
        if regions != rendered_regions:
            raise ValueError("Declared module regions differ from rendered grouping")
    validate_layout(record["layout"], intent, science)
    origin = record.get("origin", {})
    if origin.get("kind") not in {"host-image-tool", "external-image", "authored-description"} or not origin.get("source"):
        raise ValueError("Candidate origin must be explicit")
    result, image = copy.deepcopy(record), None
    if record.get("image"):
        from PIL import Image
        image = local_file(root, record["image"]["path"])
        if sha256_file(image) != record["image"]["sha256"]:
            raise ValueError("Candidate image hash mismatch")
        with Image.open(image) as picture:
            if picture.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Only PNG, JPEG and WEBP references are supported")
            dimensions = list(picture.size)
            picture.verify()
        inspection = record.get("inspection", {})
        if not inspection.get("reviewer") or not inspection.get("observations"):
            raise ValueError("Image requires recorded host inspection before reconstruction")
        result["image"]["dimensions_px"] = dimensions
        if origin["kind"] == "authored-description":
            raise ValueError("Image reference cannot claim description-only origin")
    elif origin["kind"] != "authored-description":
        raise ValueError("Image origin requires a real image")
    if origin["kind"] == "host-image-tool":
        if not all(origin.get(k) for k in ("tool", "prompt", "call_evidence")):
            raise ValueError("Host image origin requires prompt and actual call evidence")
    return result, image


def import_candidates(intent_path: Path, records_path: Path, output: Path) -> dict:
    intent, science, _ = load_intent(intent_path)
    data = read_json(records_path)
    if data.get("schema_version") != 2 or data.get("figure_id") != intent["figure_id"]:
        raise ValueError("Candidate set must be v2 and match the figure")
    records = [_record(r, records_path.parent, intent, science) for r in data["candidates"]]
    ids = [r["candidate_id"] for r, _ in records]
    if not records or len(ids) != len(set(ids)):
        raise ValueError("Candidate IDs must be nonempty and unique")
    output.mkdir(parents=True, exist_ok=False)
    (output / "assets").mkdir()
    normalized = []
    for record, image in records:
        if image:
            name = f"assets/{record['candidate_id']}{image.suffix.lower()}"
            shutil.copyfile(image, output / name)
            record["image"]["path"] = name
        normalized.append(record)
    catalog = {"schema_version": 2, "figure_id": intent["figure_id"],
               "intent_sha256": intent_identity(intent), "science_sha256": intent["science_source"]["sha256"],
               "image_model_called_by_pipeline": False, "candidates": normalized,
               "authority": "composition-only; host statements are provenance, not verified provider receipts"}
    write_json(output / "candidates.json", catalog)
    return catalog


def _catalog(path: Path, intent: dict, science: dict) -> dict:
    catalog = read_json(path)
    if catalog.get("schema_version") != 2 or catalog.get("intent_sha256") != intent_identity(intent):
        raise ValueError("Stale or unsupported candidate catalog; re-import against current intent")
    if catalog.get("science_sha256") != intent["science_source"]["sha256"]:
        raise ValueError("Candidate catalog science changed")
    ids = []
    for record in catalog["candidates"]:
        # dimensions are derived by importer, not accepted as authored input.
        raw = copy.deepcopy(record)
        if raw.get("image"):
            raw["image"].pop("dimensions_px", None)
        checked, _ = _record(raw, path.parent, intent, science)
        if checked != record:
            raise ValueError("Candidate image metadata changed")
        ids.append(record["candidate_id"])
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Duplicate or empty candidate catalog")
    return catalog


def validate_decision(decision: dict, catalog: dict) -> None:
    records = {r["candidate_id"]: r for r in catalog["candidates"]}
    if decision.get("schema_version") != 2 or not decision.get("reviewer") or not decision.get("reason"):
        raise ValueError("Selection needs a v2 decision, reviewer and selected reason")
    if decision.get("selected_id") not in records:
        raise ValueError("Unknown selected candidate")
    rows = decision.get("comparison", [])
    if len(rows) != len(records) or {r["candidate_id"] for r in rows} != set(records):
        raise ValueError("Comparison must cover each candidate exactly once")
    for row in rows:
        if row.get("candidate_sha256") != fingerprint(records[row["candidate_id"]]):
            raise ValueError("Comparison is stale for candidate metadata")
        if not all(row.get(k) for k in ("strengths", "tradeoffs", "conclusion")):
            raise ValueError("Each comparison needs strengths, tradeoffs and conclusion")
    rejected = decision.get("rejected", [])
    if len(rejected) != len(records) - 1 or {r["candidate_id"] for r in rejected} != set(records) - {decision["selected_id"]}:
        raise ValueError("Record every rejected candidate exactly once")
    if any(not row.get("reason") for row in rejected):
        raise ValueError("Rejected candidate needs a reason")


def select_candidate(intent_path: Path, catalog_path: Path, decision_path: Path, output: Path) -> dict:
    intent, science, _ = load_intent(intent_path)
    catalog = _catalog(catalog_path, intent, science)
    decision = read_json(decision_path)
    validate_decision(decision, catalog)
    selected = next(r for r in catalog["candidates"] if r["candidate_id"] == decision["selected_id"])
    output.mkdir(parents=True, exist_ok=False)
    (output / "assets").mkdir()
    for record in catalog["candidates"]:
        if record.get("image"):
            name = record["image"]["path"]
            shutil.copyfile(local_file(catalog_path.parent, name), output / name)
    write_json(output / "candidates.json", catalog)
    selection = {"schema_version": 2, "catalog_path": "candidates.json",
                 "catalog_sha256": sha256_file(output / "candidates.json"), "decision": decision}
    write_json(output / "selection.json", selection)
    concept = {"schema_version": 1, "id": selected["candidate_id"], "figure_id": intent["figure_id"],
               "figure_type": intent["figure_type"], "width_mm": intent["page_target"]["width_mm"],
               **copy.deepcopy(selected["layout"]),
               "reference_usage": "host-inspected-image-and-layout-metadata" if selected.get("image") else "description-and-layout-metadata",
               "image_model_called": False,
               "candidate_binding": {"path": "selection.json", "sha256": sha256_file(output / "selection.json")}}
    write_json(output / "concept.json", concept)
    return concept


def verify_selection(concept: dict, concept_path: Path, intent: dict, science: dict) -> dict | None:
    if "candidate_binding" not in concept:
        return None
    binding = concept["candidate_binding"]
    selection_path = local_file(concept_path.parent, binding["path"])
    if sha256_file(selection_path) != binding["sha256"]:
        raise ValueError("Selection evidence changed")
    selection = read_json(selection_path)
    if selection.get("schema_version") != 2:
        raise ValueError("Unsupported selection version")
    catalog_path = local_file(selection_path.parent, selection["catalog_path"])
    if sha256_file(catalog_path) != selection["catalog_sha256"]:
        raise ValueError("Candidate catalog changed")
    catalog = _catalog(catalog_path, intent, science)
    validate_decision(selection["decision"], catalog)
    selected = next(r for r in catalog["candidates"] if r["candidate_id"] == selection["decision"]["selected_id"])
    effective = {k: concept[k] for k in LAYOUT_KEYS if k in concept}
    if effective != selected["layout"]:
        raise ValueError("Selected layout changed: revise the candidate and record a new selection")
    if concept.get("width_mm") != intent["page_target"]["width_mm"] or concept.get("id") != selected["candidate_id"]:
        raise ValueError("Selection identity or paper width changed")
    return {"selection": selection, "catalog": catalog, "selected": selected,
            "root": selection_path.parent}


def snapshot_selection(evidence: dict, output: Path) -> list[str]:
    target = output / "reference"
    target.mkdir()
    files = ["selection.json", "candidates.json"]
    files += [r["image"]["path"] for r in evidence["catalog"]["candidates"] if r.get("image")]
    for name in files:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local_file(evidence["root"], name), destination)
    return ["reference/" + name for name in files]


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("import", "select"))
    parser.add_argument("--intent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--records", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--decision", type=Path)
    args = parser.parse_args()
    if args.stage == "import":
        if not args.records:
            parser.error("import requires --records")
        import_candidates(args.intent, args.records, args.output)
    else:
        if not args.catalog or not args.decision:
            parser.error("select requires --catalog and --decision")
        select_candidate(args.intent, args.catalog, args.decision, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
