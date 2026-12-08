"""Small version dispatcher with explicit legacy and future-version behavior."""

from __future__ import annotations

from copy import deepcopy
from enum import Enum
from typing import Any, Mapping


class DocumentKind(str, Enum):
    PROJECT_STATE = "project-state"
    EXPERIMENT = "experiment"
    RESULTS_MANIFEST = "results-manifest"
    WARNING = "warning"
    PREDICTION_CONFIG = "prediction-config"
    OPTIMIZATION_CONFIG = "optimization-config"
    EVALUATION_CONFIG = "evaluation-config"
    STATISTICS_CONFIG = "statistics-config"
    ARTIFACT_INDEX = "artifact-index"
    CLAIM_LEDGER = "claim-ledger"


CURRENT_SCHEMA_VERSIONS: dict[DocumentKind, int] = {
    kind: 1 for kind in DocumentKind
}
CURRENT_SCHEMA_VERSIONS[DocumentKind.ARTIFACT_INDEX] = 2

SUPPORTED_SCHEMA_VERSIONS: dict[DocumentKind, frozenset[int]] = {
    kind: frozenset({1}) for kind in DocumentKind
}
SUPPORTED_SCHEMA_VERSIONS[DocumentKind.ARTIFACT_INDEX] = frozenset({1, 2})

_VERSION_FIELDS: dict[DocumentKind, str] = {
    DocumentKind.PROJECT_STATE: "state_version",
    DocumentKind.RESULTS_MANIFEST: "manifest_version",
    DocumentKind.EXPERIMENT: "schema_version",
    DocumentKind.WARNING: "schema_version",
    DocumentKind.PREDICTION_CONFIG: "schema_version",
    DocumentKind.OPTIMIZATION_CONFIG: "schema_version",
    DocumentKind.EVALUATION_CONFIG: "schema_version",
    DocumentKind.STATISTICS_CONFIG: "schema_version",
    DocumentKind.ARTIFACT_INDEX: "artifact_index_version",
    DocumentKind.CLAIM_LEDGER: "schema_version",
}

_LEGACY_MISSING_VERSION = {
    DocumentKind.EXPERIMENT,
    DocumentKind.PREDICTION_CONFIG,
    DocumentKind.OPTIMIZATION_CONFIG,
    DocumentKind.EVALUATION_CONFIG,
    DocumentKind.STATISTICS_CONFIG,
    DocumentKind.ARTIFACT_INDEX,
}


def _normalize_version(value: Any) -> int:
    if value == "1.0":
        return 1
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Schema version must be an integer, not {value!r}.")
    return value


def detect_version(payload: Mapping[str, Any], kind: DocumentKind) -> int:
    """Return a supported explicit or documented legacy version."""
    field = _VERSION_FIELDS[kind]
    if field not in payload:
        if kind in _LEGACY_MISSING_VERSION:
            return 1
        raise ValueError(f"{kind.value} is missing required {field}.")
    return _normalize_version(payload[field])


def assert_supported_version(payload: Mapping[str, Any], kind: DocumentKind) -> int:
    """Reject unknown future versions instead of silently interpreting them."""
    version = detect_version(payload, kind)
    supported = SUPPORTED_SCHEMA_VERSIONS[kind]
    if version not in supported:
        raise ValueError(
            f"Unsupported {kind.value} schema version {version}; "
            f"this release supports {sorted(supported)}."
        )
    return version


def stamp_current_version(
    payload: Mapping[str, Any],
    kind: DocumentKind,
) -> dict[str, Any]:
    """Return a copied payload stamped with the current field and version."""
    result = deepcopy(dict(payload))
    result[_VERSION_FIELDS[kind]] = CURRENT_SCHEMA_VERSIONS[kind]
    return result


def migration_target(kind: DocumentKind, version: int) -> int | None:
    """Return the next documented one-step target without mutating a document."""
    current = CURRENT_SCHEMA_VERSIONS[kind]
    if version == current:
        return None
    if version < current:
        return version + 1
    raise ValueError(
        f"Cannot migrate unknown future {kind.value} version {version}."
    )
