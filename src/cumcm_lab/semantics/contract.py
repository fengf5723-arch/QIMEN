"""Machine-readable object-semantics contracts and stable change detection."""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..workflows.evidence import canonical_json_hash


OBJECT_LEVELS = (
    "data_record",
    "physical_entity",
    "representation_fragment",
    "algorithm_node",
)
CORRECTNESS_LEVELS = (
    "RECORD_LEVEL",
    "ENTITY_LEVEL",
    "REPRESENTATION_LEVEL",
    "ALGORITHM_LEVEL",
)
IMPACT_CLASSES = ("UNCHANGED", "COMPATIBLE", "AFFECTED", "UNKNOWN")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_MATERIAL_ROOTS = {
    "problem_id",
    "scope",
    "object_levels",
    "mappings",
    "identity_rules",
    "boundary_semantics",
    "algorithm_semantics",
    "assumptions",
    "ambiguity_registry_ref",
    "evidence_refs",
}
_REQUIRED_ROOTS = {
    "schema_version",
    "contract_id",
    "problem_id",
    "scope",
    "object_levels",
    "mappings",
    "identity_rules",
    "boundary_semantics",
    "algorithm_semantics",
    "assumptions",
    "ambiguity_registry_ref",
    "evidence_refs",
}
_OPTIONAL_ROOTS = {"metadata", "contract_hash", "document_hash"}
_METADATA_FIELDS = {
    "description", "display_note", "documentation", "provenance_note", "formatting"
}
_OBJECT_LEVEL_FIELDS = {"definition", "identity_semantics"}
_MAPPING_FIELDS = {"from_level", "to_level", "cardinality", "rule"}
_IDENTITY_RULE_FIELDS = {"rule_id", "condition", "consequence", "evidence_refs"}
_BOUNDARY_FIELDS = {"physical_boundary", "representation_transform", "prohibited_inferences"}
_ALGORITHM_FIELDS = {"node_represents", "identity_edge_policy", "relation_edge_policy"}
_ASSUMPTION_FIELDS = {
    "assumption_id", "statement", "rationale", "criticality", "sensitivity_requirement"
}


class SemanticContractError(ValueError):
    """Raised when an object-semantics contract is incomplete or inconsistent."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SemanticContractError(message)


def _exact_keys(value: Mapping[str, Any], required: set[str], optional: set[str], field: str) -> None:
    keys = set(value)
    missing = required - keys
    unknown = keys - required - optional
    _require(not missing, f"{field} lacks required fields: {sorted(missing)}")
    _require(not unknown, f"{field} contains unknown fields: {sorted(unknown)}")


def _normalized_text(value: str) -> str:
    """Normalize prose without erasing case-sensitive mathematical symbols."""

    return " ".join(unicodedata.normalize("NFC", value).strip().split())


def _valid_string(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    normalized = unicodedata.normalize("NFC", value)
    if any(unicodedata.category(character) == "Cs" for character in normalized):
        return False
    return any(
        not character.isspace()
        and unicodedata.category(character) not in {"Cc", "Cf", "Cs"}
        for character in normalized
    )


def _validate_json_value(value: Any, field: str = "$contract") -> None:
    if value is None or type(value) in {bool, int}:
        return
    if isinstance(value, float):
        _require(math.isfinite(value), f"{field} contains a non-finite number")
        return
    if isinstance(value, str):
        _require(
            not any(unicodedata.category(character) == "Cs" for character in value),
            f"{field} contains an invalid Unicode surrogate",
        )
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _require(isinstance(key, str), f"{field} contains a non-string key")
            _validate_json_value(key, f"{field}.<key>")
            _validate_json_value(item, f"{field}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{field}[{index}]")
        return
    raise SemanticContractError(f"{field} contains a non-JSON value")


def _require_string(value: Any, field: str) -> None:
    _require(_valid_string(value), f"{field} must be a visible non-empty Unicode string")


def _non_empty_strings(value: Any, field: str) -> None:
    _require(isinstance(value, list), f"{field} must be an array")
    _require(all(_valid_string(item) for item in value),
             f"{field} must contain non-empty strings")
    normalized = [_normalized_text(item) for item in value]
    _require(len(normalized) == len(set(normalized)), f"{field} must contain unique values")


def validate_semantic_contract(payload: Mapping[str, Any]) -> None:
    """Validate the runtime invariants mirrored by the JSON Schema."""

    _require(isinstance(payload, Mapping), "semantic contract must be an object")
    _validate_json_value(payload)
    _exact_keys(payload, _REQUIRED_ROOTS, _OPTIONAL_ROOTS, "semantic contract")
    _require(type(payload.get("schema_version")) is int and payload.get("schema_version") == 1,
             "unsupported semantic contract version")
    for field in ("contract_id", "problem_id", "scope"):
        _require_string(payload.get(field), field)
    metadata = payload.get("metadata")
    _require(metadata is None or isinstance(metadata, Mapping), "metadata must be an object or null")
    if isinstance(metadata, Mapping):
        _require(not (set(metadata) - _METADATA_FIELDS),
                 f"metadata contains unknown fields: {sorted(set(metadata) - _METADATA_FIELDS)}")
        for field, value in metadata.items():
            if field == "formatting":
                _require(isinstance(value, Mapping), "metadata.formatting must be an object")
            else:
                _require_string(value, f"metadata.{field}")

    levels = payload.get("object_levels")
    _require(isinstance(levels, Mapping), "object_levels must be an object")
    _require(set(levels) == set(OBJECT_LEVELS),
             "object_levels must define DataRecord, PhysicalEntity, RepresentationFragment, and AlgorithmNode")
    for name in OBJECT_LEVELS:
        definition = levels[name]
        _require(isinstance(definition, Mapping), f"object_levels.{name} must be an object")
        _exact_keys(definition, _OBJECT_LEVEL_FIELDS, set(), f"object_levels.{name}")
        for field in ("definition", "identity_semantics"):
            _require_string(definition.get(field), f"object_levels.{name}.{field}")

    mappings = payload.get("mappings")
    _require(isinstance(mappings, list) and bool(mappings), "mappings must be a non-empty array")
    allowed_cardinality = {"one_to_one", "one_to_many", "many_to_one", "many_to_many"}
    for index, item in enumerate(mappings):
        _require(isinstance(item, Mapping), f"mappings[{index}] must be an object")
        _exact_keys(item, _MAPPING_FIELDS, set(), f"mappings[{index}]")
        _require(item.get("from_level") in OBJECT_LEVELS, f"mappings[{index}].from_level")
        _require(item.get("to_level") in OBJECT_LEVELS, f"mappings[{index}].to_level")
        _require(item.get("cardinality") in allowed_cardinality, f"mappings[{index}].cardinality")
        _require_string(item.get("rule"), f"mappings[{index}].rule")
    normalized_mappings = [
        (
            item["from_level"], item["to_level"], item["cardinality"],
            _normalized_text(item["rule"]),
        )
        for item in mappings
    ]
    _require(len(normalized_mappings) == len(set(normalized_mappings)),
             "mappings must not contain duplicates")

    rules = payload.get("identity_rules")
    _require(isinstance(rules, list) and bool(rules), "identity_rules must be a non-empty array")
    rule_ids: list[str] = []
    for index, item in enumerate(rules):
        _require(isinstance(item, Mapping), f"identity_rules[{index}] must be an object")
        _exact_keys(item, {"rule_id", "condition", "consequence"}, {"evidence_refs"},
                    f"identity_rules[{index}]")
        for field in ("rule_id", "condition", "consequence"):
            _require_string(item.get(field), f"identity_rules[{index}].{field}")
        evidence_refs = item.get("evidence_refs", [])
        _non_empty_strings(evidence_refs, f"identity_rules[{index}].evidence_refs")
        rule_ids.append(_normalized_text(str(item["rule_id"])))
    _require(len(rule_ids) == len(set(rule_ids)), "identity rule ids must be unique")

    boundary = payload.get("boundary_semantics")
    _require(isinstance(boundary, Mapping), "boundary_semantics must be an object")
    _exact_keys(boundary, _BOUNDARY_FIELDS, set(), "boundary_semantics")
    for field in ("physical_boundary", "representation_transform"):
        _require_string(boundary.get(field), f"boundary_semantics.{field}")
    _non_empty_strings(boundary.get("prohibited_inferences"),
                       "boundary_semantics.prohibited_inferences")
    _require(bool(boundary.get("prohibited_inferences")),
             "boundary_semantics.prohibited_inferences must not be empty")

    algorithm = payload.get("algorithm_semantics")
    _require(isinstance(algorithm, Mapping), "algorithm_semantics must be an object")
    _exact_keys(algorithm, _ALGORITHM_FIELDS, set(), "algorithm_semantics")
    _require(algorithm.get("node_represents") in {"physical_entity", "representation_fragment"},
             "algorithm_semantics.node_represents must be physical_entity or representation_fragment")
    for field in ("identity_edge_policy", "relation_edge_policy"):
        _require_string(algorithm.get(field), f"algorithm_semantics.{field}")

    assumptions = payload.get("assumptions")
    _require(isinstance(assumptions, list), "assumptions must be an array")
    assumption_ids: list[str] = []
    for index, item in enumerate(assumptions):
        _require(isinstance(item, Mapping), f"assumptions[{index}] must be an object")
        _exact_keys(item, _ASSUMPTION_FIELDS, set(), f"assumptions[{index}]")
        for field in ("assumption_id", "statement", "rationale", "sensitivity_requirement"):
            _require_string(item.get(field), f"assumptions[{index}].{field}")
        _require(item.get("criticality") in {"LOW", "MEDIUM", "HIGH", "P0"},
                 f"assumptions[{index}].criticality")
        assumption_ids.append(_normalized_text(str(item["assumption_id"])))
    _require(len(assumption_ids) == len(set(assumption_ids)), "assumption ids must be unique")

    _require_string(payload.get("ambiguity_registry_ref"), "ambiguity_registry_ref")
    _non_empty_strings(payload.get("evidence_refs"), "evidence_refs")
    _require(bool(payload.get("evidence_refs")), "evidence_refs must not be empty")
    digest = payload.get("contract_hash")
    if digest is not None:
        _require(isinstance(digest, str) and _HASH_RE.fullmatch(digest) is not None,
                 "contract_hash must be a lowercase SHA-256")
    document_digest = payload.get("document_hash")
    if document_digest is not None:
        _require(isinstance(document_digest, str) and _HASH_RE.fullmatch(document_digest) is not None,
                 "document_hash must be a lowercase SHA-256")


def _semantic_material(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Select fields that can change the mathematical/physical interpretation."""

    material = {
        "schema_version": 1,
        "problem_id": _normalized_text(payload["problem_id"]),
        "scope": _normalized_text(payload["scope"]),
        "object_levels": {
            level: {
                field: _normalized_text(payload["object_levels"][level][field])
                for field in sorted(_OBJECT_LEVEL_FIELDS)
            }
            for level in sorted(OBJECT_LEVELS)
        },
        "mappings": sorted(
            [
                {
                    "from_level": item["from_level"],
                    "to_level": item["to_level"],
                    "cardinality": item["cardinality"],
                    "rule": _normalized_text(item["rule"]),
                }
                for item in payload["mappings"]
            ],
            key=lambda item: (
                item["from_level"], item["to_level"], item["cardinality"], item["rule"]
            ),
        ),
        "identity_rules": sorted(
            [
                {
                    "rule_id": _normalized_text(item["rule_id"]),
                    "condition": _normalized_text(item["condition"]),
                    "consequence": _normalized_text(item["consequence"]),
                    "evidence_refs": sorted(
                        _normalized_text(ref) for ref in item.get("evidence_refs", [])
                    ),
                }
                for item in payload["identity_rules"]
            ],
            key=lambda item: item["rule_id"],
        ),
        "boundary_semantics": {
            "physical_boundary": _normalized_text(payload["boundary_semantics"]["physical_boundary"]),
            "representation_transform": _normalized_text(
                payload["boundary_semantics"]["representation_transform"]
            ),
            "prohibited_inferences": sorted(
                _normalized_text(item)
                for item in payload["boundary_semantics"]["prohibited_inferences"]
            ),
        },
        "algorithm_semantics": {
            "node_represents": payload["algorithm_semantics"]["node_represents"],
            "identity_edge_policy": _normalized_text(
                payload["algorithm_semantics"]["identity_edge_policy"]
            ),
            "relation_edge_policy": _normalized_text(
                payload["algorithm_semantics"]["relation_edge_policy"]
            ),
        },
        "assumptions": sorted(
            [
                {
                    field: (
                        item[field]
                        if field == "criticality"
                        else _normalized_text(item[field])
                    )
                    for field in sorted(_ASSUMPTION_FIELDS)
                }
                for item in payload["assumptions"]
            ],
            key=lambda item: item["assumption_id"],
        ),
        "ambiguity_registry_ref": _normalized_text(payload["ambiguity_registry_ref"]),
        "evidence_refs": sorted(_normalized_text(item) for item in payload["evidence_refs"]),
    }
    return material


def semantic_contract_hash(payload: Mapping[str, Any]) -> str:
    """Return the material semantic hash, excluding display/provenance metadata."""
    validate_semantic_contract(payload)
    return canonical_json_hash(_semantic_material(payload))


def semantic_document_hash(payload: Mapping[str, Any]) -> str:
    """Return a full document hash excluding only the self-referential hash."""

    document = copy.deepcopy(dict(payload))
    document.pop("contract_hash", None)
    document.pop("document_hash", None)
    return canonical_json_hash(document)


def bind_semantic_contract(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return a validated copy with its stable content hash attached."""

    bound = copy.deepcopy(dict(payload))
    bound.pop("contract_hash", None)
    bound.pop("document_hash", None)
    validate_semantic_contract(bound)
    bound["contract_hash"] = semantic_contract_hash(bound)
    bound["document_hash"] = semantic_document_hash(bound)
    return bound


def verify_semantic_contract(payload: Mapping[str, Any]) -> None:
    """Validate structure and reject a missing or mismatched bound hash."""

    validate_semantic_contract(payload)
    digest = payload.get("contract_hash")
    _require(isinstance(digest, str), "semantic contract is not hash-bound")
    _require(digest == semantic_contract_hash(payload), "semantic contract hash mismatch")
    document_digest = payload.get("document_hash")
    _require(isinstance(document_digest, str), "semantic contract has no document integrity hash")
    _require(document_digest == semantic_document_hash(payload), "semantic contract document hash mismatch")


def _changed_paths(old: Any, new: Any, prefix: str = "") -> list[str]:
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        paths: list[str] = []
        for key in sorted(set(old) | set(new)):
            if key in {"contract_hash", "document_hash"}:
                continue
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in old or key not in new:
                paths.append(path)
            else:
                paths.extend(_changed_paths(old[key], new[key], path))
        return paths
    if isinstance(old, list) and isinstance(new, list):
        return [] if old == new else [prefix]
    return [] if old == new else [prefix]


@dataclass(frozen=True, slots=True)
class SemanticDiff:
    """A deterministic field-level semantic contract comparison."""

    old_hash: str
    new_hash: str
    old_document_hash: str
    new_document_hash: str
    impact: str
    changed_paths: tuple[str, ...]
    material_paths: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "old_hash": self.old_hash,
            "new_hash": self.new_hash,
            "old_document_hash": self.old_document_hash,
            "new_document_hash": self.new_document_hash,
            "impact": self.impact,
            "changed_paths": list(self.changed_paths),
            "material_paths": list(self.material_paths),
        }


def compare_semantic_contracts(old: Mapping[str, Any], new: Mapping[str, Any]) -> SemanticDiff:
    """Classify a contract change without silently assuming compatibility."""

    try:
        validate_semantic_contract(old)
        validate_semantic_contract(new)
    except SemanticContractError:
        return SemanticDiff(
            "0" * 64,
            "0" * 64,
            "0" * 64,
            "0" * 64,
            "UNKNOWN",
            tuple(_changed_paths(old, new)),
            (),
        )
    old_hash = semantic_contract_hash(old)
    new_hash = semantic_contract_hash(new)
    old_document_hash = semantic_document_hash(old)
    new_document_hash = semantic_document_hash(new)
    changed = tuple(_changed_paths(old, new))
    if old_hash == new_hash:
        impact = "UNCHANGED" if old_document_hash == new_document_hash else "COMPATIBLE"
        material: tuple[str, ...] = ()
    else:
        material = tuple(
            path for path in changed if path.split(".", 1)[0] in _MATERIAL_ROOTS
        )
        impact = "AFFECTED" if material else "COMPATIBLE"
    return SemanticDiff(
        old_hash,
        new_hash,
        old_document_hash,
        new_document_hash,
        impact,
        changed,
        material,
    )
