"""Structured, atomic, and queryable warning persistence.

Warnings are not execution errors.  They capture limitations and risks that
must remain traceable after a pipeline finishes.  Repeated observations of the
same semantic warning share one identity while retaining an occurrence count
and last-seen timestamp.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..io.tabular import atomic_write_json


SEVERITIES = ("information", "warning", "high")
_SEVERITY_ORDER = {severity: index for index, severity in enumerate(SEVERITIES)}
_WARNING_ID = re.compile(r"^WARN-[A-Z0-9][A-Z0-9_-]*$")
_SEMANTIC_FIELDS = (
    "experiment_id",
    "question_id",
    "stage",
    "category",
    "code",
    "message",
    "source_file",
    "source_function",
)


class UnresolvedHighWarningsError(RuntimeError):
    """Raised when unresolved high-severity warnings block progression."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    return value.strip()


def _utc_timestamp(value: str | None, field: str) -> str:
    if value is None:
        return _utc_now()
    text = _required_text(value, field)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed.astimezone(timezone.utc).isoformat()


def _later_timestamp(left: str, right: str) -> str:
    left_value = datetime.fromisoformat(left.replace("Z", "+00:00"))
    right_value = datetime.fromisoformat(right.replace("Z", "+00:00"))
    return right if right_value > left_value else left


def _fingerprint(fields: dict[str, str]) -> str:
    payload = {field: fields[field] for field in _SEMANTIC_FIELDS}
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class WarningRegistry:
    """Manage one JSON warning registry.

    The registry path is explicit so callers can choose the project location.
    ``for_project`` provides the conventional ``analysis/warnings.json`` path.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if self.path.exists() and not self.path.is_file():
            raise ValueError(f"Warning registry is not a file: {self.path}")
        if self.path.is_file():
            self._read_document()
        else:
            atomic_write_json(
                self.path,
                {
                    "schema_version": 1,
                    "updated_at": _utc_now(),
                    "warnings": [],
                },
            )

    @classmethod
    def for_project(cls, project: Path | str) -> "WarningRegistry":
        """Open the conventional project warning registry."""
        return cls(Path(project) / "analysis" / "warnings.json")

    def _read_document(self) -> dict[str, Any]:
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Warning registry contains invalid JSON: {self.path}") from exc
        if not isinstance(document, dict):
            raise ValueError("Warning registry root must be an object.")
        if document.get("schema_version") != 1:
            raise ValueError("Warning registry schema_version must be 1.")
        if not isinstance(document.get("warnings"), list):
            raise ValueError("Warning registry warnings must be an array.")
        warning_ids: set[str] = set()
        fingerprints: set[str] = set()
        for record in document["warnings"]:
            self._validate_stored_record(record)
            warning_id = record["warning_id"]
            fingerprint = record["fingerprint"]
            if warning_id in warning_ids:
                raise ValueError(f"Duplicate warning_id in registry: {warning_id}")
            if fingerprint in fingerprints:
                raise ValueError(
                    f"Duplicate semantic warning in registry: {warning_id}"
                )
            warning_ids.add(warning_id)
            fingerprints.add(fingerprint)
        return document

    @staticmethod
    def _validate_stored_record(record: Any) -> None:
        if not isinstance(record, dict):
            raise ValueError("Each warning record must be an object.")
        required = (
            "warning_id",
            *_SEMANTIC_FIELDS,
            "severity",
            "created_at",
            "last_seen_at",
            "occurrence_count",
            "resolved",
            "resolution",
            "resolved_at",
            "resolution_history",
            "fingerprint",
        )
        missing = [field for field in required if field not in record]
        if missing:
            raise ValueError(
                "Warning record lacks required fields: " + ", ".join(missing)
            )
        if not isinstance(record["warning_id"], str) or not _WARNING_ID.fullmatch(
            record["warning_id"]
        ):
            raise ValueError(f"Invalid warning_id: {record['warning_id']!r}")
        for field in _SEMANTIC_FIELDS:
            _required_text(record[field], field)
        if record["severity"] not in SEVERITIES:
            raise ValueError(f"Unsupported warning severity: {record['severity']!r}")
        _utc_timestamp(record["created_at"], "created_at")
        _utc_timestamp(record["last_seen_at"], "last_seen_at")
        if (
            not isinstance(record["occurrence_count"], int)
            or isinstance(record["occurrence_count"], bool)
            or record["occurrence_count"] < 1
        ):
            raise ValueError("occurrence_count must be a positive integer.")
        if not isinstance(record["resolved"], bool):
            raise ValueError("resolved must be a boolean.")
        if not isinstance(record["resolution"], str):
            raise ValueError("resolution must be a string.")
        if record["resolved"] and not record["resolution"].strip():
            raise ValueError("A resolved warning must include a resolution.")
        if record["resolved_at"] is not None:
            _utc_timestamp(record["resolved_at"], "resolved_at")
        if record["resolved"] and record["resolved_at"] is None:
            raise ValueError("A resolved warning must include resolved_at.")
        if not isinstance(record["resolution_history"], list):
            raise ValueError("resolution_history must be an array.")
        if (
            not isinstance(record["fingerprint"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", record["fingerprint"])
        ):
            raise ValueError("fingerprint must be a lowercase SHA-256 digest.")

    def register(
        self,
        *,
        experiment_id: str,
        question_id: str,
        stage: str,
        category: str,
        code: str,
        message: str,
        severity: str,
        source_file: str,
        source_function: str,
        warning_id: str | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Record an occurrence and return the persisted warning.

        Semantic duplicates do not create another warning.  They increment
        ``occurrence_count`` and update ``last_seen_at``.  If a resolved warning
        recurs, it is reopened while its prior resolution stays in
        ``resolution_history``.
        """
        semantic = {
            "experiment_id": _required_text(experiment_id, "experiment_id"),
            "question_id": _required_text(question_id, "question_id"),
            "stage": _required_text(stage, "stage"),
            "category": _required_text(category, "category"),
            "code": _required_text(code, "code"),
            "message": _required_text(message, "message"),
            "source_file": _required_text(source_file, "source_file"),
            "source_function": _required_text(source_function, "source_function"),
        }
        if severity not in SEVERITIES:
            raise ValueError(
                f"severity must be one of {', '.join(SEVERITIES)}; got {severity!r}."
            )
        observed_at = _utc_timestamp(created_at, "created_at")
        fingerprint = _fingerprint(semantic)
        generated_id = f"WARN-{fingerprint[:16].upper()}"
        identity = warning_id or generated_id
        if not isinstance(identity, str) or not _WARNING_ID.fullmatch(identity):
            raise ValueError(
                "warning_id must start with WARN- and contain uppercase letters, "
                "digits, underscores, or hyphens."
            )

        document = self._read_document()
        records: list[dict[str, Any]] = document["warnings"]
        duplicate = next(
            (item for item in records if item["fingerprint"] == fingerprint),
            None,
        )
        if duplicate is not None:
            if warning_id is not None and duplicate["warning_id"] != warning_id:
                raise ValueError(
                    "The semantic warning already exists with warning_id "
                    f"{duplicate['warning_id']}."
                )
            duplicate["occurrence_count"] += 1
            duplicate["last_seen_at"] = _later_timestamp(
                duplicate["last_seen_at"],
                observed_at,
            )
            if _SEVERITY_ORDER[severity] > _SEVERITY_ORDER[duplicate["severity"]]:
                duplicate["severity"] = severity
            if duplicate["resolved"]:
                duplicate["resolved"] = False
                duplicate["resolution"] = ""
                duplicate["resolved_at"] = None
            document["updated_at"] = _utc_now()
            atomic_write_json(self.path, document)
            return copy.deepcopy(duplicate)

        collision = next(
            (item for item in records if item["warning_id"] == identity),
            None,
        )
        if collision is not None:
            raise ValueError(
                f"warning_id {identity} already identifies a different warning."
            )
        record: dict[str, Any] = {
            "warning_id": identity,
            **semantic,
            "severity": severity,
            "created_at": observed_at,
            "last_seen_at": observed_at,
            "occurrence_count": 1,
            "resolved": False,
            "resolution": "",
            "resolved_at": None,
            "resolution_history": [],
            "fingerprint": fingerprint,
        }
        records.append(record)
        document["updated_at"] = _utc_now()
        atomic_write_json(self.path, document)
        return copy.deepcopy(record)

    def records(self) -> list[dict[str, Any]]:
        """Return a defensive copy of every unique warning."""
        return copy.deepcopy(self._read_document()["warnings"])

    def snapshot_payload(
        self,
        *,
        experiment_id: str,
        question_id: str,
    ) -> dict[str, Any]:
        """Build a warning-schema-compatible snapshot for one experiment.

        The timestamp is derived only from the selected records.  This keeps an
        identical scoped snapshot stable when unrelated project warnings are
        registered later.
        """
        experiment = _required_text(experiment_id, "experiment_id")
        question = _required_text(question_id, "question_id")
        records = self.query(
            experiment_id=experiment,
            question_id=question,
        )
        observed: list[str] = []
        for record in records:
            observed.append(str(record["last_seen_at"]))
            if record.get("resolved_at") is not None:
                observed.append(str(record["resolved_at"]))
        updated_at = (
            max(
                observed,
                key=lambda item: datetime.fromisoformat(
                    item.replace("Z", "+00:00")
                ),
            )
            if observed
            else None
        )
        return {
            "schema_version": 1,
            "updated_at": updated_at,
            "warnings": records,
        }

    def write_snapshot(
        self,
        destination: Path | str,
        *,
        experiment_id: str,
        question_id: str,
    ) -> Path:
        """Write one immutable scoped snapshot.

        Repeating the operation with byte-equivalent semantic content is
        idempotent.  Existing content is never replaced when the scoped warning
        records have changed.
        """
        path = Path(destination)
        if path.resolve() == self.path.resolve():
            raise ValueError("A warning snapshot cannot replace the live registry.")
        payload = self.snapshot_payload(
            experiment_id=experiment_id,
            question_id=question_id,
        )
        if path.exists():
            if not path.is_file():
                raise FileExistsError(f"Warning snapshot path is not a file: {path}")
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise FileExistsError(
                    f"Refusing to replace invalid existing warning snapshot: {path}"
                ) from exc
            if existing != payload:
                raise FileExistsError(
                    f"Refusing to replace immutable warning snapshot: {path}"
                )
            return path
        atomic_write_json(path, payload)
        return path

    def write_experiment_snapshot(
        self,
        project: Path | str,
        *,
        experiment_id: str,
        question_id: str,
    ) -> Path:
        """Write ``experiments/runs/<EXP>/warnings-snapshot.json``."""
        experiment = _required_text(experiment_id, "experiment_id")
        run_directory = Path(project) / "experiments" / "runs" / experiment
        if not run_directory.is_dir():
            raise FileNotFoundError(
                f"Experiment run directory does not exist: {run_directory}"
            )
        return self.write_snapshot(
            run_directory / "warnings-snapshot.json",
            experiment_id=experiment,
            question_id=question_id,
        )

    def get(self, warning_id: str) -> dict[str, Any] | None:
        """Return one warning by identity."""
        for record in self._read_document()["warnings"]:
            if record["warning_id"] == warning_id:
                return copy.deepcopy(record)
        return None

    def query(
        self,
        *,
        experiment_id: str | None = None,
        question_id: str | None = None,
        stage: str | None = None,
        category: str | None = None,
        code: str | None = None,
        severity: str | None = None,
        resolved: bool | None = None,
    ) -> list[dict[str, Any]]:
        """Filter warnings using exact field matches."""
        if severity is not None and severity not in SEVERITIES:
            raise ValueError(f"Unsupported warning severity: {severity!r}")
        if resolved is not None and not isinstance(resolved, bool):
            raise ValueError("resolved filter must be a boolean or None.")
        filters = {
            "experiment_id": experiment_id,
            "question_id": question_id,
            "stage": stage,
            "category": category,
            "code": code,
            "severity": severity,
            "resolved": resolved,
        }
        return [
            copy.deepcopy(record)
            for record in self._read_document()["warnings"]
            if all(
                expected is None or record[field] == expected
                for field, expected in filters.items()
            )
        ]

    def unresolved(
        self,
        *,
        experiment_id: str | None = None,
        question_id: str | None = None,
        stage: str | None = None,
        category: str | None = None,
        code: str | None = None,
        severity: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return unresolved warnings, optionally filtered."""
        return self.query(
            experiment_id=experiment_id,
            question_id=question_id,
            stage=stage,
            category=category,
            code=code,
            severity=severity,
            resolved=False,
        )

    def unresolved_high(
        self,
        *,
        experiment_id: str | None = None,
        question_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return unresolved state-blocking warnings."""
        return self.unresolved(
            experiment_id=experiment_id,
            question_id=question_id,
            severity="high",
        )

    def has_unresolved_high(
        self,
        *,
        experiment_id: str | None = None,
        question_id: str | None = None,
    ) -> bool:
        """Whether any matching high-severity warning remains unresolved."""
        return bool(
            self.unresolved_high(
                experiment_id=experiment_id,
                question_id=question_id,
            )
        )

    def assert_no_unresolved_high(
        self,
        *,
        experiment_id: str | None = None,
        question_id: str | None = None,
    ) -> None:
        """Raise when high-risk warnings should block a state transition."""
        blocking = self.unresolved_high(
            experiment_id=experiment_id,
            question_id=question_id,
        )
        if blocking:
            details = ", ".join(
                f"{item['warning_id']} ({item['code']})" for item in blocking
            )
            raise UnresolvedHighWarningsError(
                f"Unresolved high-severity warnings block progression: {details}"
            )

    def resolve(self, warning_id: str, resolution: str) -> dict[str, Any]:
        """Resolve one warning with an auditable explanation."""
        resolution_text = _required_text(resolution, "resolution")
        document = self._read_document()
        matches = [
            item for item in document["warnings"] if item["warning_id"] == warning_id
        ]
        if len(matches) != 1:
            raise KeyError(f"Unknown warning_id: {warning_id}")
        record = matches[0]
        if record["resolved"] and record["resolution"] == resolution_text:
            return copy.deepcopy(record)
        resolved_at = _utc_now()
        record["resolved"] = True
        record["resolution"] = resolution_text
        record["resolved_at"] = resolved_at
        record["resolution_history"].append(
            {
                "resolved_at": resolved_at,
                "resolution": resolution_text,
            }
        )
        document["updated_at"] = resolved_at
        atomic_write_json(self.path, document)
        return copy.deepcopy(record)

    def summary(self) -> dict[str, Any]:
        """Return counts suitable for experiment details and final reports."""
        records = self._read_document()["warnings"]
        unresolved = [item for item in records if not item["resolved"]]
        return {
            "unique_warning_count": len(records),
            "total_occurrence_count": sum(
                int(item["occurrence_count"]) for item in records
            ),
            "unresolved_warning_count": len(unresolved),
            "unresolved_high_count": sum(
                item["severity"] == "high" for item in unresolved
            ),
            "by_severity": {
                severity: sum(item["severity"] == severity for item in records)
                for severity in SEVERITIES
            },
            "unresolved_by_severity": {
                severity: sum(item["severity"] == severity for item in unresolved)
                for severity in SEVERITIES
            },
        }


def record_warning(path: Path | str, **warning: Any) -> dict[str, Any]:
    """Register one warning without retaining a registry instance."""
    return WarningRegistry(path).register(**warning)


__all__ = [
    "SEVERITIES",
    "UnresolvedHighWarningsError",
    "WarningRegistry",
    "record_warning",
]
