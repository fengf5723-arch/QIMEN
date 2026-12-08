"""Question-scoped source facts with explicit provenance and epistemic status."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any

from ..workflows.evidence import canonical_json_hash


SOURCE_FACT_STATUSES = ("FACT", "ASSUMPTION", "DERIVED")
EXTRACTION_CONFIDENCES = ("HIGH", "MEDIUM", "LOW")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_QUESTION_RE = re.compile(r"^Q[A-Za-z0-9_-]+$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_.-]*$")
_DOCUMENT_FIELDS = {"schema_version", "question_id", "facts", "metadata", "document_hash"}
_FACT_FIELDS = {
    "key", "value", "unit", "scope", "source_file", "source_file_sha256",
    "source_page", "source_label", "extraction_confidence", "status", "depends_on",
}


class SourceFactError(ValueError):
    """Raised when a source-fact authority is incomplete or inconsistent."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SourceFactError(message)


def _visible_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_json_value(value: Any, field: str) -> None:
    if value is None or type(value) in {bool, int}:
        return
    if isinstance(value, float):
        _require(math.isfinite(value), f"{field} contains a non-finite number")
        return
    if isinstance(value, str):
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{field}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _require(isinstance(key, str), f"{field} contains a non-string key")
            _validate_json_value(item, f"{field}.{key}")
        return
    raise SourceFactError(f"{field} contains a non-JSON value")


def _safe_relative_path(value: Any, field: str) -> str:
    _require(_visible_text(value), f"{field} must be a non-empty relative path")
    normalized = str(value).replace("\\", "/")
    path = PurePosixPath(normalized)
    _require(not path.is_absolute(), f"{field} must be relative")
    _require(".." not in path.parts, f"{field} must not escape the authority root")
    return path.as_posix()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_fact_document_hash(payload: Mapping[str, Any]) -> str:
    """Hash a source-fact document without its self-referential hash field."""

    material = copy.deepcopy(dict(payload))
    material.pop("document_hash", None)
    return canonical_json_hash(material)


@dataclass(frozen=True, slots=True)
class SourceFact:
    """One immutable, question-scoped fact, assumption, or derivation."""

    key: str
    _value: Any
    unit: str
    scope: str
    source_file: str
    source_file_sha256: str
    source_page: int | None
    source_label: str
    extraction_confidence: str
    status: str
    depends_on: tuple[str, ...]

    @property
    def value(self) -> Any:
        """Return a defensive copy so callers cannot mutate the authority."""

        return copy.deepcopy(self._value)


@dataclass(frozen=True, slots=True)
class SourceFactDocument:
    schema_version: int
    question_id: str
    facts: tuple[SourceFact, ...]
    document_hash: str
    path: Path


def _verify_source(root: Path, relative: str, digest: str, field: str) -> None:
    path = root / PurePosixPath(relative)
    _require(path.is_file(), f"{field}: source file does not exist: {relative}")
    _require(_file_sha256(path) == digest, f"{field}: source SHA-256 mismatch")


def _parse_fact(
    payload: Mapping[str, Any],
    question_id: str,
    index: int,
    authority_root: Path,
    verify_sources: bool,
) -> SourceFact:
    field = f"{question_id}.facts[{index}]"
    _require(isinstance(payload, Mapping), f"{field} must be an object")
    _require(not (_FACT_FIELDS - set(payload)), f"{field} lacks required fields")
    _require(not (set(payload) - _FACT_FIELDS), f"{field} has unknown fields")
    key = payload["key"]
    _require(isinstance(key, str) and _KEY_RE.fullmatch(key) is not None,
             f"{field}.key is invalid")
    _validate_json_value(payload["value"], f"{field}.value")
    _require(_visible_text(payload["unit"]), f"{field}.unit is empty")
    _require(payload["scope"] == question_id, f"{field}.scope must equal {question_id}")
    source_file = _safe_relative_path(payload["source_file"], f"{field}.source_file")
    source_hash = payload["source_file_sha256"]
    _require(isinstance(source_hash, str) and _HASH_RE.fullmatch(source_hash) is not None,
             f"{field}.source_file_sha256 is invalid")
    page = payload["source_page"]
    _require(page is None or (type(page) is int and page >= 1),
             f"{field}.source_page is invalid")
    _require(_visible_text(payload["source_label"]), f"{field}.source_label is empty")
    confidence = payload["extraction_confidence"]
    _require(confidence in EXTRACTION_CONFIDENCES, f"{field}.confidence is invalid")
    status = payload["status"]
    _require(status in SOURCE_FACT_STATUSES, f"{field}.status is invalid")
    _require(status != "FACT" or page is not None, f"{field}: FACT requires a page")
    depends = payload["depends_on"]
    _require(isinstance(depends, list) and all(_visible_text(x) for x in depends),
             f"{field}.depends_on is invalid")
    _require(len(depends) == len(set(depends)), f"{field}.depends_on has duplicates")
    _require((status == "DERIVED") == bool(depends),
             f"{field}: only DERIVED requires dependencies")
    if verify_sources:
        _verify_source(authority_root, source_file, source_hash, field)
    return SourceFact(
        str(key), copy.deepcopy(payload["value"]), str(payload["unit"]), question_id,
        source_file, source_hash, page, str(payload["source_label"]), confidence,
        status, tuple(str(item) for item in depends),
    )


def load_source_fact_document(
    path: Path,
    *,
    authority_root: Path,
    verify_sources: bool = True,
) -> SourceFactDocument:
    """Load one strict JSON-compatible YAML source-fact document."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceFactError(f"Cannot read source-fact document {path}: {exc}") from exc
    _require(isinstance(payload, Mapping), f"{path}: document must be an object")
    _require(not (set(payload) - _DOCUMENT_FIELDS), f"{path}: unknown fields")
    required = {"schema_version", "question_id", "facts"}
    _require(not (required - set(payload)), f"{path}: missing fields")
    _require(type(payload["schema_version"]) is int and payload["schema_version"] == 1,
             f"{path}: unsupported source-fact schema version")
    question_id = payload["question_id"]
    _require(isinstance(question_id, str) and _QUESTION_RE.fullmatch(question_id) is not None,
             f"{path}: invalid question_id")
    items = payload["facts"]
    _require(isinstance(items, list) and bool(items), f"{path}: facts must be non-empty")
    facts = tuple(
        _parse_fact(item, question_id, index, authority_root, verify_sources)
        for index, item in enumerate(items)
    )
    keys = [fact.key for fact in facts]
    _require(len(keys) == len(set(keys)), f"{path}: duplicate fact key")
    digest = source_fact_document_hash(payload)
    bound_hash = payload.get("document_hash")
    if bound_hash is not None:
        _require(isinstance(bound_hash, str) and _HASH_RE.fullmatch(bound_hash) is not None,
                 f"{path}: document_hash is invalid")
        _require(bound_hash == digest, f"{path}: document_hash mismatch")
    return SourceFactDocument(1, question_id, facts, digest, path)


class SourceFactBook:
    """Immutable collection that never merges facts across question scopes."""

    def __init__(self, documents: Iterable[SourceFactDocument]) -> None:
        indexed: dict[str, SourceFactDocument] = {}
        facts: dict[tuple[str, str], SourceFact] = {}
        for document in documents:
            _require(document.question_id not in indexed,
                     f"duplicate document for {document.question_id}")
            indexed[document.question_id] = document
            for fact in document.facts:
                facts[(document.question_id, fact.key)] = fact
        _require(bool(indexed), "source-fact book is empty")
        for (question_id, key), fact in facts.items():
            for dependency in fact.depends_on:
                _require(":" in dependency,
                         f"{question_id}.{key}: dependency must be question-scoped")
                dependency_question, dependency_key = dependency.split(":", 1)
                _require((dependency_question, dependency_key) in facts,
                         f"{question_id}.{key}: unknown dependency {dependency}")
        self._documents = MappingProxyType(indexed)
        self._facts = MappingProxyType(facts)

    @classmethod
    def from_directory(
        cls,
        directory: Path,
        *,
        authority_root: Path,
        verify_sources: bool = True,
    ) -> "SourceFactBook":
        paths = sorted(
            path
            for pattern in ("*.yaml", "*.yml", "*.json")
            for path in directory.glob(pattern)
            if path.is_file()
        )
        _require(bool(paths), f"no source-fact documents found in {directory}")
        return cls(
            load_source_fact_document(
                path,
                authority_root=authority_root,
                verify_sources=verify_sources,
            )
            for path in paths
        )

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._documents))

    def document_hash(self, question_id: str) -> str:
        try:
            return self._documents[question_id].document_hash
        except KeyError as exc:
            raise SourceFactError(f"unknown question scope: {question_id}") from exc

    def fact(
        self,
        question_id: str,
        key: str,
        *,
        expected_status: str | None = None,
    ) -> SourceFact:
        try:
            fact = self._facts[(question_id, key)]
        except KeyError as exc:
            raise SourceFactError(f"unknown source fact: {question_id}:{key}") from exc
        if expected_status is not None and fact.status != expected_status:
            raise SourceFactError(
                f"{question_id}:{key} is {fact.status}, expected {expected_status}"
            )
        return fact

    def value(
        self,
        question_id: str,
        key: str,
        *,
        expected_status: str | None = None,
    ) -> Any:
        return self.fact(question_id, key, expected_status=expected_status).value
