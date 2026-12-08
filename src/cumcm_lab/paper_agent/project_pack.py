"""Problem-independent paper-project pack.

The one-click core consumes this structure only: problem, user insight,
certified results, optional code hashes, and comparison-only existing paper.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .io import write_json, write_text


PACK_FIELDS = (
    "problem_source",
    "problem_type",
    "user_insight",
    "input_data",
    "known_results",
    "existing_code",
    "certification",
    "existing_paper",
    "output_requirements",
)


def load_project_pack(path: Path) -> dict[str, Any]:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore

            class UniqueLoader(yaml.SafeLoader):
                pass
            def construct_mapping(loader, node):
                loader.flatten_mapping(node)
                return _unique_object((loader.construct_object(k), loader.construct_object(v)) for k, v in node.value)
            UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, construct_mapping)
            payload = yaml.load(text, Loader=UniqueLoader)
        except ImportError as exc:
            raise ValueError("YAML_PARSER_UNAVAILABLE") from exc
    else:
        payload = json.loads(text, object_pairs_hook=_unique_object)
    if not isinstance(payload, dict):
        raise ValueError("PROJECT_PACK_NOT_OBJECT")
    return normalize_pack(payload, base=path.parent)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("DUPLICATE_PROJECT_PACK_KEY:" + str(key))
        result[key] = value
    return result


def normalize_pack(payload: dict[str, Any], *, base: Path) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("PROJECT_PACK_NOT_OBJECT")
    if payload.get("schema_version", 1) != 1:
        raise ValueError("UNSUPPORTED_PROJECT_PACK_SCHEMA")
    for key in ("formalization", "problem_facts", "numbers", "known_results", "sensitivity", "output_requirements", "school_format"):
        if key in payload and not isinstance(payload[key], dict):
            raise ValueError("PROJECT_PACK_FIELD_TYPE:" + key)
    for key in ("equations", "symbols", "idea_argument_trace", "scientific_checks", "experiment_records", "formula_implementation_trace", "certified_files", "data_files", "code_files"):
        if key in payload and not isinstance(payload[key], list):
            raise ValueError("PROJECT_PACK_FIELD_TYPE:" + key)
    for key in ("problem_type", "problem_code", "title", "user_insight"):
        if key in payload and not isinstance(payload[key], str):
            raise ValueError("PROJECT_PACK_FIELD_TYPE:" + key)
    for key in ("equations", "symbols", "idea_argument_trace", "scientific_checks", "experiment_records", "formula_implementation_trace"):
        if any(not isinstance(row, dict) for row in payload.get(key, [])):
            raise ValueError("PROJECT_PACK_ROW_TYPE:" + key)
    form = payload.get("formalization", {})
    if "symbols" in form and (not isinstance(form["symbols"], list) or any(not isinstance(x, dict) for x in form["symbols"])):
        raise ValueError("PROJECT_PACK_FIELD_TYPE:formalization.symbols")
    is_b_task_pack(payload)  # Reject conflicting specialized identity before any I/O.
    pack = dict(payload)
    pack.setdefault("schema_version", 1)
    pack.setdefault("problem_type", str(pack.get("problem_type") or "generic"))
    pack.setdefault("title", str(pack.get("title") or pack.get("problem_type") or "mathematical modeling paper"))
    pack.setdefault("contest", str(pack.get("contest") or ""))
    pack.setdefault("problem_code", str(pack.get("problem_code") or pack["problem_type"]))
    pack.setdefault("user_insight", str(pack.get("user_insight") or pack.get("insight_text") or ""))
    pack.setdefault("problem_facts", dict(pack.get("problem_facts") or {}))
    pack.setdefault("certified_files", list(pack.get("certified_files") or []))
    pack.setdefault("data_files", list(pack.get("data_files") or pack.get("input_data") or []))
    pack.setdefault("code_files", list(pack.get("code_files") or pack.get("existing_code") or []))
    pack.setdefault("numbers", dict(pack.get("numbers") or pack.get("known_results") or {}))
    pack.setdefault("formalization", dict(pack.get("formalization") or {}))
    pack.setdefault("literature_queries", list(pack.get("literature_queries") or []))
    pack.setdefault("sensitivity", dict(pack.get("sensitivity") or {}))
    pack.setdefault("equations", list(pack.get("equations") or []))
    pack.setdefault("symbols", list(pack.get("symbols") or []))
    pack.setdefault("output_requirements", dict(pack.get("output_requirements") or {"docx": True, "pdf": True}))
    insight_file = pack.get("insight_file") or pack.get("user_insight_file")
    if insight_file and not pack["user_insight"]:
        candidate = Path(insight_file)
        if not candidate.is_file():
            candidate = base / insight_file
        if candidate.is_file():
            pack["user_insight"] = candidate.read_text(encoding="utf-8")
            pack["insight_file"] = str(candidate)
    problem_source = pack.get("problem_source")
    if problem_source:
        source = Path(str(problem_source))
        if not source.is_file():
            source = base / str(problem_source)
        pack["problem_source"] = str(source) if source.exists() else str(problem_source)
    existing = pack.get("existing_paper")
    if existing:
        paper = Path(str(existing))
        if not paper.is_file():
            paper = base / str(existing)
        pack["existing_paper"] = str(paper) if paper.exists() else str(existing)
    for key in ("data_files", "code_files"):
        resolved = []
        for item in pack.get(key, []):
            path = item.get("path") if isinstance(item, dict) else item
            if not isinstance(path, str):
                raise ValueError("INVALID_RESOURCE_PATH:" + key)
            path = Path(path)
            absolute = str((base / path).resolve()) if not path.is_absolute() else str(path)
            resolved.append({**item, "path": absolute} if isinstance(item, dict) else absolute)
        pack[key] = resolved
    for row in pack.get("scientific_checks", []):
        for key in ("review_file", "production_file", "verification_file"):
            if row.get(key) and not Path(row[key]).is_absolute():
                row[key] = str((base / row[key]).resolve())
    for key in ("template", "docx_template", "latex_template"):
        value = (pack.get("school_format") or {}).get(key)
        if value and not Path(value).is_absolute():
            pack["school_format"][key] = str((base / value).resolve())
    for figure in pack.get("figures", []):
        if figure.get("path") and not Path(figure["path"]).is_absolute():
            figure["path"] = str((base / figure["path"]).resolve())
    return pack


def dump_pack(run_dir: Path, pack: dict[str, Any]) -> Path:
    path = Path(run_dir) / "inputs" / "project-pack.json"
    slim = dict(pack)
    write_json(path, slim)
    write_text(Path(run_dir) / "inputs" / "user_insight" / "original.txt", str(pack.get("user_insight") or "") + "\n")
    return path


def is_b_task_pack(pack: dict[str, Any] | None) -> bool:
    if not pack:
        return False
    # Explicit routing identity is not proof that the source statement was verified.
    if pack.get("problem_type") != "cumcm-2026-b":
        return False
    for metadata in (pack, pack.get("problem_facts") or {}):
        if "year" in metadata and str(metadata["year"]) != "2026":
            raise ValueError("PROJECT_PACK_IDENTITY_CONFLICT:year")
        contest = metadata.get("contest")
        if contest and str(contest).casefold() not in {"cumcm", "cumcm 2026"}:
            raise ValueError("PROJECT_PACK_IDENTITY_CONFLICT:contest")
        code = metadata.get("problem_code")
        if code and code not in {"B", "b", "cumcm-2026-b"}:
            raise ValueError("PROJECT_PACK_IDENTITY_CONFLICT:problem_code")
    # Checked source equations use the generic writer, never the legacy B strategy/outline.
    return not any("derivation" in row for row in pack.get("equations", []))


# Derived views over existing materials, not a second background/evidence store.
CONTEXT_SECTIONS = ("problem", "analysis", "assumptions", "experiment_design", "results")


def requirement_context(pack: dict, facts: dict | None = None) -> list[dict]:
    """Resolve source-bound requirements. Resolution never certifies a source's claims.

    source_ref is a JSON pointer into material already saved in the project pack.
    Inline quotations/excerpts belong there; file citations use {path: ...} and
    are hashed as well. Application prose remains an interpretation for review.
    """
    import hashlib
    rows = []
    facts = (pack.get("problem_facts") or {}) if facts is None else facts
    def records(value):
        if isinstance(value, dict):
            if "application" in value or "source_ref" in value:
                yield value
            else:
                for child in value.values():
                    yield from records(child)
        elif isinstance(value, list):
            for child in value:
                yield from records(child)
    for record in records(facts):
        pointer = record.get("source_ref")
        source, status = None, "SOURCE_UNRESOLVED"
        try:
            if not isinstance(pointer, str) or not pointer.startswith("/"):
                raise ValueError("source_ref must be a project material pointer")
            parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")]
            # A candidate or requirement cannot serve as its own source.
            if parts[0] not in {"author_instructions", "research_materials", "literature", "problem_source"}:
                raise ValueError("not a material source")
            source = pack
            for part in parts:
                source = source[int(part)] if isinstance(source, list) else source[part]
            if source in (None, "", [], {}):
                raise ValueError("empty source")
            status = "SOURCE_LOCATED_NOT_VERIFIED"
            if isinstance(source, dict) and source.get("path"):
                path = Path(source["path"])
                if not path.is_absolute():
                    raise ValueError("file source requires a resolved absolute path")
                source = {"record": source, "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        except (KeyError, IndexError, TypeError, ValueError, OSError):
            status = "SOURCE_UNRESOLVED"
        application = record.get("application") or {}
        if not isinstance(application, dict) or any(k not in CONTEXT_SECTIONS or not isinstance(v, str) for k, v in application.items()):
            status = "APPLICATION_INVALID"
            application = {}
        rows.append({"requirement": record, "source_ref": pointer, "source": source,
                     "status": status, "application": application})
    return rows
