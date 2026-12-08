"""Schema-version compatibility helpers."""

from .versioning import (
    CURRENT_SCHEMA_VERSIONS,
    DocumentKind,
    SUPPORTED_SCHEMA_VERSIONS,
    assert_supported_version,
    detect_version,
    stamp_current_version,
)

__all__ = [
    "CURRENT_SCHEMA_VERSIONS",
    "DocumentKind",
    "SUPPORTED_SCHEMA_VERSIONS",
    "assert_supported_version",
    "detect_version",
    "stamp_current_version",
]
