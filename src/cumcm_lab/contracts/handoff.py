"""Generic Handoff Contract.

A handoff is what one producer hands to QIMEN: a producer, a capability, the
claims it supports, the evidence and artifacts behind those claims, the
assumptions and uncertainties it carries, and its own verification status.

The contract is deliberately producer-neutral.  ``qimen-fast-draft`` is the
first producer; ``qimen-experiment``, ``nature-literature``, ``nature-writing``
and any future external provider use exactly the same manifest and the same
``verify_handoff`` entry point.

Authority rule: a handoff never grants scientific authority.  ``verify_handoff``
re-runs the QIMEN gates that own the requested purpose, and a producer may not
weaken them.  Delivery in particular consumes a handoff only after QIMEN has
re-verified evidence, claims, review and author approvals.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

from .capability import ProviderRegistry, default_registry

HANDOFF_SCHEMA = "handoff-manifest.schema.json"

#: What a handoff verification may conclude.  ``PARTIAL`` and ``NEEDS_HUMAN``
#: are legitimate outcomes, not failures of the contract.
HANDOFF_STATUS: tuple[str, ...] = (
    "VERIFIED",
    "PARTIAL",
    "NEEDS_HUMAN",
    "CONFLICT",
    "UNAVAILABLE",
    "INVALID_EVIDENCE",
    "NOT_EVALUATED",
)

#: Purposes a consumer may request.  Each one maps to the QIMEN gate owner.
CONSUMPTION_PURPOSES: tuple[str, ...] = ("review", "approval", "delivery")

PURPOSE_GATE_OWNER: dict[str, str] = {
    "review": "qimen-review",
    "approval": "qimen-paper-strategy",
    "delivery": "qimen-delivery",
}

REFERENCE_KEYS = ("path", "sha256", "size_bytes")


class HandoffContractError(RuntimeError):
    """Raised when a handoff violates the contract before gates are reached."""


@dataclass(frozen=True, slots=True)
class HandoffProducer:
    """Producer adapter: identity plus the authoritative re-verification hook.

    ``revalidate`` receives ``(workspace, manifest, purpose, actual_inputs)``
    and raises ``ValueError`` with a stable code when a QIMEN gate refuses the
    handoff.  It must not be skipped for any purpose.

    ``location`` lets a producer declare the one canonical place its manifest
    may live, so a manifest copied elsewhere is refused instead of trusted.
    """

    provider_id: str
    capability: str
    revalidate: Callable[[Path, dict[str, Any], str, list[dict[str, Any]]], None]
    consumes: tuple[str, ...] = ()
    manifest_name: str = "handoff-manifest.json"
    location: Callable[[Path, dict[str, Any]], Path] | None = None


_PRODUCERS: dict[str, HandoffProducer] = {}


def register_producer(producer: HandoffProducer) -> HandoffProducer:
    _PRODUCERS[producer.provider_id] = producer
    return producer


def registered_producers() -> tuple[str, ...]:
    return tuple(sorted(_PRODUCERS))


def producer_for(provider_id: str) -> HandoffProducer | None:
    return _PRODUCERS.get(provider_id)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def read_document(path: Path) -> dict[str, Any]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise HandoffContractError("HANDOFF_NOT_OBJECT: " + str(path))
    return document


def schema_root() -> Path:
    from ..runtime.resources import bundle_resource

    return bundle_resource("schemas")


def validate_handoff_schema(manifest: dict[str, Any]) -> None:
    Draft202012Validator(read_document(schema_root() / HANDOFF_SCHEMA)).validate(manifest)


def reference_shape(reference: Any, field: str) -> None:
    """Validate the generic reference shape shared by artifacts and evidence."""

    if not isinstance(reference, dict):
        raise HandoffContractError(f"HANDOFF_REFERENCE_NOT_OBJECT: {field}")
    missing = [key for key in REFERENCE_KEYS if key not in reference]
    if missing:
        raise HandoffContractError(
            "HANDOFF_REFERENCE_INCOMPLETE: " + field + ":" + ",".join(missing)
        )
    if not isinstance(reference["path"], str) or not reference["path"]:
        raise HandoffContractError("HANDOFF_REFERENCE_PATH_REQUIRED: " + field)
    if reference["path"].startswith(("/", "\\")) or ":" in reference["path"]:
        raise HandoffContractError("HANDOFF_REFERENCE_ABSOLUTE: " + field)
    if any(part in {"..", "."} for part in Path(reference["path"]).parts):
        raise HandoffContractError("HANDOFF_REFERENCE_TRAVERSAL: " + field)
    if not isinstance(reference["sha256"], str) or len(reference["sha256"]) != 64:
        raise HandoffContractError("HANDOFF_REFERENCE_SHA256: " + field)
    if (
        isinstance(reference["size_bytes"], bool)
        or not isinstance(reference["size_bytes"], int)
        or reference["size_bytes"] < 0
    ):
        raise HandoffContractError("HANDOFF_REFERENCE_SIZE: " + field)


def reference_group(manifest: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = manifest.get(key, [])
    if not isinstance(value, list):
        raise HandoffContractError("HANDOFF_GROUP_NOT_LIST: " + key)
    for index, reference in enumerate(value):
        reference_shape(reference, f"{key}[{index}]")
    return value


def reference_integrity(project: Path, manifest: dict[str, Any]) -> list[str]:
    """Return a finding for every declared reference that is missing or changed.

    Producer adapters use this so that "the bytes I handed over are still the
    bytes on disk" is checked once, in one place, instead of per producer.
    """

    root = Path(project).resolve()
    findings: list[str] = []
    for group in ("evidence", "artifacts"):
        for row in manifest.get(group, []):
            relative = row["path"]
            path = (root / relative).resolve()
            if not path.is_file() or not path.is_relative_to(root):
                findings.append(f"REFERENCE_MISSING:{relative}")
                continue
            data = path.read_bytes()
            if digest(data) != row["sha256"] or len(data) != row["size_bytes"]:
                findings.append(f"REFERENCE_HASH_MISMATCH:{relative}")
    return findings


def build_handoff(
    *,
    producer: str,
    capability: str,
    task_id: str,
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    verification_status: str = "NOT_EVALUATED",
    assumptions: list[str] | None = None,
    uncertainties: list[str] | None = None,
    human_review_required: bool = True,
    human_review: dict[str, Any] | None = None,
    capability_version: str = "1",
    producer_payload: dict[str, Any] | None = None,
    generation_record: dict[str, Any] | None = None,
    handoff_id: str | None = None,
) -> dict[str, Any]:
    """Build a contract-compliant manifest.  Producers must not hand-roll one."""

    if verification_status not in HANDOFF_STATUS:
        raise HandoffContractError("UNKNOWN_VERIFICATION_STATUS: " + verification_status)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "manifest_kind": "producer-handoff",
        "handoff_id": handoff_id or "handoff-" + uuid.uuid4().hex,
        "task_id": task_id,
        "producer": producer,
        "capability": capability,
        "capability_version": capability_version,
        "claims": claims,
        "evidence": evidence,
        "artifacts": artifacts,
        "assumptions": list(assumptions or []),
        "uncertainties": list(uncertainties or []),
        "verification_status": verification_status,
        "human_review_required": human_review_required,
        "human_review": human_review or {},
        "producer_payload": producer_payload or {},
        "generation_record": generation_record or {},
    }
    return manifest


def write_manifest(project: Path, folder: Path, manifest: dict[str, Any], name: str) -> Path:
    validate_handoff_schema(manifest)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    with path.open("xb") as handle:
        handle.write(encoded(manifest))
        handle.flush()
        os.fsync(handle.fileno())
    return path


def verify_handoff(
    project: Path,
    manifest_path: str | Path,
    *,
    purpose: str,
    actual_inputs: list[dict[str, Any]] | None = None,
    registry: ProviderRegistry | None = None,
    record: bool = True,
) -> dict[str, Any]:
    """Generic verification entry point for every producer.

    The manifest is validated against the contract, the producer must be a
    registered provider that declares the claimed capability, and every QIMEN
    gate owned by ``purpose`` is re-run through the producer adapter before the
    handoff may be consumed.
    """

    project = Path(project).resolve()
    path = Path(manifest_path)
    absolute = path if path.is_absolute() else project / path
    absolute = absolute.resolve()
    result: dict[str, Any] = {
        "verification_id": "verification-" + uuid.uuid4().hex,
        "purpose": purpose,
        "gate_owner": PURPOSE_GATE_OWNER.get(purpose, "unassigned"),
        "created_at": now(),
        "producer": None,
        "capability": None,
        "verification_status": "NOT_EVALUATED",
        "passed": False,
        "findings": [],
        "gates_revalidated": [],
    }
    try:
        if purpose not in CONSUMPTION_PURPOSES:
            raise HandoffContractError("UNKNOWN_CONSUMPTION_PURPOSE: " + purpose)
        if not absolute.is_relative_to(project):
            raise HandoffContractError("HANDOFF_OUTSIDE_PROJECT: " + str(absolute))
        if not absolute.is_file():
            raise HandoffContractError("HANDOFF_MISSING: " + str(absolute))
        manifest = read_document(absolute)
        if manifest.get("manifest_kind") != "producer-handoff":
            # Checked before schema validation so a delivery-staging manifest
            # reports the real reason instead of a generic schema error.
            raise HandoffContractError("NOT_A_PRODUCER_HANDOFF: " + str(absolute))
        try:
            validate_handoff_schema(manifest)
        except (ValidationError, SchemaError) as exc:
            # A malformed manifest is a contract failure, not a crash: the
            # verifier must fail closed with a stable code.
            detail = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            raise HandoffContractError("HANDOFF_SCHEMA_INVALID: " + detail) from exc
        provider_id = manifest["producer"]
        capability = manifest["capability"]
        result["producer"] = provider_id
        result["capability"] = capability
        active = registry or default_registry()
        description = active.describe(provider_id)
        if description is None:
            raise HandoffContractError("PRODUCER_NOT_REGISTERED: " + provider_id)
        if capability not in description.capabilities:
            raise HandoffContractError(
                f"CAPABILITY_NOT_DECLARED: {provider_id}:{capability}"
            )
        availability = active.availability(provider_id)
        if not availability.usable:
            result["verification_status"] = "UNAVAILABLE"
            raise HandoffContractError(
                f"PRODUCER_UNAVAILABLE: {provider_id}:{availability.reason}"
            )
        adapter = producer_for(provider_id)
        if adapter is None:
            raise HandoffContractError("PRODUCER_ADAPTER_MISSING: " + provider_id)
        if adapter.location is not None:
            expected = Path(adapter.location(project, manifest)).resolve()
            if absolute != expected:
                raise HandoffContractError(
                    "HANDOFF_LOCATION_MISMATCH: " + absolute.relative_to(project).as_posix()
                )
        claimed = manifest["verification_status"]
        if claimed not in HANDOFF_STATUS:
            raise HandoffContractError("UNKNOWN_VERIFICATION_STATUS: " + str(claimed))
        evidence = reference_group(manifest, "evidence")
        artifacts = reference_group(manifest, "artifacts")
        evidence_ids = {row["id"] for row in evidence if row.get("id")}
        artifact_ids = {row["id"] for row in artifacts if row.get("id")}
        for entry in manifest["claims"]:
            if not isinstance(entry, dict) or not entry.get("claim_id"):
                raise HandoffContractError("HANDOFF_CLAIM_ID_REQUIRED")
            for key in ("evidence_ids", "artifact_ids"):
                if not isinstance(entry.get(key), list):
                    raise HandoffContractError(
                        "HANDOFF_CLAIM_BINDING_REQUIRED: " + str(entry.get("claim_id"))
                    )
            # A claim may only bind ids that the handoff actually declares, so
            # provenance is a checked invariant instead of prose.
            for key, declared, code in (
                ("evidence_ids", evidence_ids, "HANDOFF_CLAIM_EVIDENCE_UNRESOLVED"),
                ("artifact_ids", artifact_ids, "HANDOFF_CLAIM_ARTIFACT_UNRESOLVED"),
            ):
                unresolved = sorted(set(entry[key]) - declared)
                if unresolved:
                    raise HandoffContractError(
                        f"{code}: {entry['claim_id']}:{','.join(unresolved)}"
                    )
        if purpose == "delivery":
            if manifest["human_review_required"] and not manifest["human_review"]:
                result["verification_status"] = "NEEDS_HUMAN"
                raise HandoffContractError("HUMAN_REVIEW_REQUIRED_FOR_DELIVERY")
        # Authoritative re-validation: QIMEN gates own the verdict.
        adapter.revalidate(project, manifest, purpose, list(actual_inputs or []))
        result["gates_revalidated"] = [adapter.capability, PURPOSE_GATE_OWNER[purpose]]
        result["verification_status"] = "VERIFIED"
        result["passed"] = True
    except HandoffContractError as exc:
        result["findings"].append(str(exc))
    except ValueError as exc:
        text = str(exc)
        result["findings"].append(text)
        if result["verification_status"] == "NOT_EVALUATED":
            # A declared evidence conflict is its own outcome: it must be
            # reported as CONFLICT, never smoothed into a generic failure.
            result["verification_status"] = (
                "CONFLICT"
                if text.startswith(("EVIDENCE_CONFLICT", "NATURE_EVIDENCE_CONFLICT"))
                else "INVALID_EVIDENCE"
            )
    except (KeyError, OSError) as exc:
        result["findings"].append(f"{type(exc).__name__}:{exc}")
        if result["verification_status"] == "NOT_EVALUATED":
            result["verification_status"] = "CONFLICT"
    result["status"] = result["verification_status"]
    if record and absolute.is_relative_to(project):
        protected_roots = tuple((project / rel).resolve() for rel in ("data/raw", "problem", "题目", "inputs"))
        if any(absolute.is_relative_to(ro) for ro in protected_roots):
            folder = project / "state" / "handoff-verifications"
        else:
            folder = absolute.parent / "verifications"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (result["verification_id"] + ".json")
        with target.open("xb") as handle:
            handle.write(encoded(result))
            handle.flush()
            os.fsync(handle.fileno())
        result["verification_record"] = target.relative_to(project).as_posix()
    return result
