"""Provider invocation layer (Phase 3).

Phase 2 could only *discover* and *describe* a provider.  This module executes
one::

    CapabilityRequest
        → ProviderResolver        who may serve this capability, right now?
        → ProviderInvocation      the registered adapter for that provider
        → RawResult               whatever the adapter returned
        → NormalizedHandoff       identity, status, references, provenance
        → Evidence/Artifact       reference dictionaries (path + sha256 + size)

The rules live here, once, so that no adapter has to be trusted:

* a provider that cannot serve a capability is never an exception — it is an
  ``UNAVAILABLE`` result carrying a stable reason code, and a preferred provider
  that is unusable falls back to the other declared providers in a deterministic
  order;
* the *layer* owns invocation identity, timestamps and wall time; an adapter
  reports only what it produced;
* a returned status outside ``INVOCATION_STATUSES`` is refused (fail closed);
  an evidence or artifact reference that does not have the contract shape turns
  the result into ``INVALID_EVIDENCE`` instead of being passed on;
* an adapter that raises is reported with its exception type *and* message in
  ``error`` — nothing is swallowed;
* a provider never declares its own success.  For Nature the QIMEN handoff gate
  re-reads the bytes on disk, and that verdict — not the producer's claim —
  decides the invocation status.

Nothing here imports an external skill system.  A provider family contributes a
registry entry plus an :class:`Invoker` adapter, so ``nature-skills`` is one
adapter among possible ones and not a special case in the layer.

Reference shape checks are structural only: they read no file.  Whether the
bytes behind a reference are still the declared bytes is decided by the handoff
contract (``reference_integrity``), which is the gate that owns that question.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Protocol, runtime_checkable

from ..contracts.capability import (
    PROVIDER_STATUS,
    ProviderRegistry,
    default_registry,
)
from ..contracts.handoff import (
    CONSUMPTION_PURPOSES,
    HandoffContractError,
    reference_shape,
    verify_handoff,
)
from ..contracts.nature_provider import (
    CAPABILITY_SKILLS,
    PROVIDER_ID as NATURE_PROVIDER_ID,
    nature_handoff,
    nature_handoff_location,
    nature_provider,
    nature_registry,
    register_nature_producer,
)
from .types import INVOCATION_STATUSES, AgentContractError, InvocationResult

LAYER_ID = "cumcm_lab.agent.invocation"

#: Reasons the layer reports instead of raising.
NO_PROVIDER_DECLARES_CAPABILITY = "NO_PROVIDER_DECLARES_CAPABILITY"
NO_USABLE_PROVIDER = "NO_USABLE_PROVIDER"
PREFERRED_PROVIDER_NOT_REGISTERED = "PREFERRED_PROVIDER_NOT_REGISTERED"
PREFERRED_PROVIDER_DOES_NOT_DECLARE_CAPABILITY = (
    "PREFERRED_PROVIDER_DOES_NOT_DECLARE_CAPABILITY"
)
PROVIDER_ADAPTER_MISSING = "PROVIDER_ADAPTER_MISSING"
PROVIDER_ADAPTER_UNSUPPORTED_CAPABILITY = "PROVIDER_ADAPTER_UNSUPPORTED_CAPABILITY"
UNKNOWN_INVOCATION_STATUS = "UNKNOWN_INVOCATION_STATUS"

#: Name recorded when no provider could be named at all.  ``InvocationResult``
#: is consumed by cost accounting, which refuses an empty provider, so a
#: refusal must still name something — the reason why is in ``error``.
UNRESOLVED_PROVIDER = "unresolved"

#: A provider status that cannot be invoked becomes this invocation status.
#: Anything the table does not name fails closed to ``UNAVAILABLE``.
BLOCKED_PROVIDER_STATUS: dict[str, str] = {
    "UNAVAILABLE": "UNAVAILABLE",
    "CONFLICT": "CONFLICT",
    "NEEDS_HUMAN": "NEEDS_HUMAN",
    "INVALID_EVIDENCE": "INVALID_EVIDENCE",
}

#: Statuses a provider may report while still being invocable.
USABLE_PROVIDER_STATUSES: tuple[str, ...] = ("AVAILABLE", "PARTIAL")

#: Invocation statuses that assert a product was produced; a budget overrun may
#: be reported over these, and never over a failure the adapter already stated.
PRODUCED_INVOCATION_STATUSES: tuple[str, ...] = ("SUCCESS", "PARTIAL")

#: Resolution statuses are the provider-contract statuses; re-exported so a
#: caller can validate a resolution without importing the contract module.
RESOLUTION_STATUSES: tuple[str, ...] = PROVIDER_STATUS

#: Nature handoff verdict → invocation status.  Everything not listed (including
#: ``NOT_EVALUATED``, which means QIMEN could not even reach a verdict) is an
#: ``ERROR``: a failure is never smoothed into a success.
NATURE_VERDICT_STATUS: dict[str, str] = {
    "VERIFIED": "SUCCESS",
    "NEEDS_HUMAN": "NEEDS_HUMAN",
    "CONFLICT": "CONFLICT",
    "INVALID_EVIDENCE": "INVALID_EVIDENCE",
    "UNAVAILABLE": "UNAVAILABLE",
}

#: Handoff manifest identity, as the contract schema requires it.  A producer
#: never chooses an arbitrary directory name: the location is the id.
HANDOFF_ID_PATTERN = re.compile(r"^handoff-[A-Za-z0-9]+$")

#: Handoff-build failures whose subject is the evidence the caller supplied.
#: They are an evidence problem, not a provider crash.
NATURE_EVIDENCE_FAILURE_CODES: tuple[str, ...] = (
    "NATURE_RECORD_",
    "NATURE_CLAIM_",
    "INVALID_EVIDENCE",
)


class InvocationInputError(ValueError):
    """Raised by an adapter when a request cannot be served as given.

    The message starts with a stable code (``NATURE_INPUT_MISSING:raw_output``),
    so the layer can classify it without parsing prose.
    """


# --- small helpers ----------------------------------------------------------

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_invocation_id() -> str:
    return "invocation-" + uuid.uuid4().hex


def _jsonable(value: Any) -> Any:
    """Best-effort JSON projection, so a request digest never fails."""

    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def digest_of(value: Any) -> str:
    """Stable digest of an input payload (used for provenance, not for trust)."""

    try:
        payload = json.dumps(_jsonable(value), ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        payload = repr(value)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _rows(value: Any) -> tuple[Any, ...]:
    """Normalize a reference group to a tuple without splitting a bare string."""

    if value is None:
        return ()
    if isinstance(value, (str, bytes, Mapping)):
        return (value,)
    try:
        return tuple(value)
    except TypeError:
        return (value,)


def _require_status(value: str, allowed: Iterable[str], code: str) -> str:
    if value not in tuple(allowed):
        raise AgentContractError(f"{code}:{value}")
    return value


def require_invocation_status(status: str) -> str:
    """Fail closed on any status the Phase-3 vocabulary does not define."""

    return _require_status(status, INVOCATION_STATUSES, UNKNOWN_INVOCATION_STATUS)


def reported_provider_name(
    resolution: "Resolution | None" = None,
    request: "CapabilityRequest | None" = None,
) -> str:
    """The provider name an invocation must record — never empty.

    Cost accounting rejects an ``InvocationResult`` without a provider, so a
    refusal still names what was asked for or tried; ``error`` carries the
    stable reason code (``NO_PROVIDER_DECLARES_CAPABILITY`` and friends).
    """

    if resolution is not None:
        return resolution.reported_provider
    if request is not None and request.provider_preference:
        return str(request.provider_preference)
    return UNRESOLVED_PROVIDER


# --- requests ---------------------------------------------------------------

@dataclass(slots=True)
class CapabilityRequest:
    """One request for one capability, from one plan step.

    ``inputs`` is the adapter's own payload; it must stay JSON serializable
    (paths as strings), because the request is recorded in provenance and may be
    written into a checkpoint.
    """

    capability: str
    step_id: str
    inputs: dict[str, Any] = field(default_factory=dict)
    provider_preference: str | None = None
    timeout_seconds: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "step_id": self.step_id,
            "inputs": _jsonable(self.inputs),
            "provider_preference": self.provider_preference,
            "timeout_seconds": self.timeout_seconds,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CapabilityRequest":
        inputs = payload.get("inputs")
        if inputs is None:
            inputs = {}
        if not isinstance(inputs, Mapping):
            raise AgentContractError("INVALID_REQUEST_INPUTS")
        timeout = payload.get("timeout_seconds")
        return cls(
            capability=str(payload.get("capability", "")),
            step_id=str(payload.get("step_id", "")),
            inputs=dict(inputs),
            provider_preference=payload.get("provider_preference"),
            timeout_seconds=None if timeout is None else float(timeout),
        )


def request_findings(request: CapabilityRequest) -> tuple[str, ...]:
    """Structural problems with a request, as stable codes."""

    findings: list[str] = []
    if not isinstance(request.capability, str) or not request.capability:
        findings.append("CAPABILITY_REQUIRED")
    if not isinstance(request.step_id, str):
        findings.append("STEP_ID_MUST_BE_STRING")
    if not isinstance(request.inputs, Mapping):
        findings.append("INPUTS_MUST_BE_OBJECT")
    if request.provider_preference is not None and not isinstance(
        request.provider_preference, str
    ):
        findings.append("PROVIDER_PREFERENCE_MUST_BE_STRING")
    timeout = request.timeout_seconds
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            findings.append("TIMEOUT_SECONDS_MUST_BE_NUMBER")
        elif float(timeout) <= 0:
            findings.append("TIMEOUT_SECONDS_MUST_BE_POSITIVE")
    return tuple(findings)


# --- resolution -------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Resolution:
    """Which provider will serve a capability, or why none can.

    ``provider_id`` is the provider that *will* run and stays ``None`` when
    nothing can.  ``reported_provider`` is the name an ``InvocationResult`` must
    carry in either case: cost accounting refuses an empty provider, so a
    refusal names the provider that was asked for or tried, or ``unresolved``.
    """

    provider_id: str | None
    status: str
    reason: str
    candidates: tuple[str, ...] = ()
    preference: str | None = None
    fallback: bool = False
    attempts: tuple[dict[str, Any], ...] = ()

    def __post_init__(self) -> None:
        if self.status not in RESOLUTION_STATUSES:
            raise AgentContractError("UNKNOWN_RESOLUTION_STATUS:" + str(self.status))

    @property
    def usable(self) -> bool:
        return self.provider_id is not None and self.status in USABLE_PROVIDER_STATUSES

    @property
    def reported_provider(self) -> str:
        """Never empty: the serving provider, the requested one, or a tried one."""

        if self.provider_id:
            return self.provider_id
        if self.preference:
            return self.preference
        for item in self.attempts:
            name = str(item.get("provider_id") or "")
            if name:
                return name
        for name in self.candidates:
            if name:
                return name
        return UNRESOLVED_PROVIDER

    @property
    def refusal_status(self) -> str:
        """Invocation status to report for a resolution that cannot be invoked."""

        if self.usable:
            raise AgentContractError("RESOLUTION_IS_USABLE:" + str(self.provider_id))
        return BLOCKED_PROVIDER_STATUS.get(self.status, "UNAVAILABLE")

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "reported_provider": self.reported_provider,
            "status": self.status,
            "reason": self.reason,
            "candidates": list(self.candidates),
            "preference": self.preference,
            "fallback": self.fallback,
            "attempts": [dict(item) for item in self.attempts],
        }


class ProviderResolver:
    """Answer "who serves this capability" using the provider registry.

    Order is deterministic: a preference that declares the capability is tried
    first, and the remaining candidates are tried in ``provider_id`` order.  A
    provider that is missing, broken or unusable never raises — it is recorded
    in the resolution and the next candidate is tried.
    """

    def __init__(self, registry: ProviderRegistry | None = None) -> None:
        self.registry = registry if registry is not None else default_registry()

    def candidates(self, capability: str) -> tuple[str, ...]:
        try:
            return tuple(self.registry.find(capability))
        except Exception:
            # A registry that cannot answer is an empty registry for this call;
            # the caller still gets a refusal instead of a traceback.
            return ()

    def ordered_candidates(self, capability: str, preference: str | None = None) -> tuple[str, ...]:
        candidates = self.candidates(capability)
        if preference and preference in candidates:
            return (preference,) + tuple(item for item in candidates if item != preference)
        return candidates

    def _preference_note(self, capability: str, preference: str | None) -> str:
        if not preference:
            return ""
        if self.registry.describe(preference) is None:
            return f"{PREFERRED_PROVIDER_NOT_REGISTERED}:{preference}"
        return (
            f"{PREFERRED_PROVIDER_DOES_NOT_DECLARE_CAPABILITY}:"
            f"{preference}:{capability}"
        )

    def resolve(self, capability: str, preference: str | None = None) -> Resolution:
        ordered = self.ordered_candidates(capability, preference)
        note = self._preference_note(capability, preference)
        if not ordered:
            reason = f"{NO_PROVIDER_DECLARES_CAPABILITY}:{capability}"
            return Resolution(
                provider_id=None,
                status="UNAVAILABLE",
                reason=f"{note};{reason}" if note else reason,
                candidates=(),
                preference=preference,
            )
        attempts: list[dict[str, Any]] = []
        for provider_id in ordered:
            try:
                availability = self.registry.availability(provider_id)
                status, detail, missing = (
                    availability.status,
                    availability.reason,
                    list(availability.missing),
                )
            except Exception as exc:  # a broken provider is UNAVAILABLE, not fatal
                status, detail, missing = "UNAVAILABLE", f"{type(exc).__name__}:{exc}", []
            attempts.append(
                {"provider_id": provider_id, "status": status, "reason": detail,
                 "missing": missing}
            )
            if status in USABLE_PROVIDER_STATUSES:
                reason = detail or "PROVIDER_AVAILABLE"
                return Resolution(
                    provider_id=provider_id,
                    status=status,
                    reason=f"{note};{reason}" if note else reason,
                    candidates=ordered,
                    preference=preference,
                    fallback=bool(preference) and provider_id != preference,
                    attempts=tuple(attempts),
                )
        statuses = sorted({str(item["status"]) for item in attempts})
        status = statuses[0] if len(statuses) == 1 else "UNAVAILABLE"
        summary = ";".join(
            f"{item['provider_id']}={item['status']}"
            + (f":{item['reason']}" if item["reason"] else "")
            for item in attempts
        )
        reason = f"{NO_USABLE_PROVIDER}:{summary}"
        return Resolution(
            provider_id=None,
            status=status,
            reason=f"{note};{reason}" if note else reason,
            candidates=ordered,
            preference=preference,
            attempts=tuple(attempts),
        )


# --- invoker protocol -------------------------------------------------------

@runtime_checkable
class Invoker(Protocol):
    """The only thing an adapter has to provide.

    ``provider_id`` must be the registry identity it serves; ``supports``
    answers for the capability in principle (availability is the registry's
    answer, not the adapter's); ``invoke`` returns an ``InvocationResult`` or a
    mapping the layer can normalize.
    """

    provider_id: str

    def supports(self, capability: str) -> bool: ...

    def invoke(self, request: CapabilityRequest) -> InvocationResult: ...


def normalize_result(
    raw: Any,
    *,
    provider: str,
    capability: str,
    invocation_id: str | None = None,
) -> InvocationResult:
    """Coerce an adapter's return value into an ``InvocationResult``.

    A mapping is completed with the identity the adapter did not state.  Any
    other return type is refused: the layer may not guess what a result means.
    """

    if isinstance(raw, InvocationResult):
        return raw
    if isinstance(raw, Mapping):
        payload = dict(raw)
        payload.setdefault("provider", provider)
        payload.setdefault("capability", capability)
        payload.setdefault("invocation_id", invocation_id or new_invocation_id())
        if not payload.get("status"):
            raise AgentContractError("INVOCATION_RESULT_INCOMPLETE:status")
        return InvocationResult.from_dict(payload)
    raise AgentContractError("INVOCATION_RESULT_TYPE_UNSUPPORTED:" + type(raw).__name__)


def identity_findings(result: InvocationResult, provider: str, capability: str) -> tuple[str, ...]:
    """An adapter may not answer under another provider's identity."""

    findings: list[str] = []
    if result.provider != provider:
        findings.append(f"RESULT_PROVIDER_MISMATCH:{provider}:{result.provider}")
    if result.capability != capability:
        findings.append(f"RESULT_CAPABILITY_MISMATCH:{capability}:{result.capability}")
    return tuple(findings)


# --- reference normalization ------------------------------------------------

@dataclass(frozen=True, slots=True)
class NormalizedReferences:
    """Evidence carried as reference dictionaries, artifacts carried as paths."""

    evidence: tuple[dict[str, Any], ...] = ()
    artifacts: tuple[str, ...] = ()
    findings: tuple[str, ...] = ()


def _path_findings(path: Any, field: str, prefix: str = "REFERENCE") -> tuple[str, ...]:
    if not isinstance(path, str) or not path:
        return (f"{prefix}_PATH_REQUIRED:{field}",)
    if path.startswith(("/", "\\")) or ":" in path:
        return (f"{prefix}_PATH_ABSOLUTE:{field}",)
    parts = Path(path).parts
    if not parts or any(part in {"..", "."} for part in parts):
        return (f"{prefix}_PATH_UNSAFE:{field}",)
    return ()


def reference_findings(reference: Any, field: str) -> tuple[str, ...]:
    """Validate one evidence/artifact reference against the contract shape.

    Two shapes are accepted, mirroring the handoff contract:

    * ``path`` + ``sha256`` + ``size_bytes`` (optionally with ``id``) — checked
      by ``contracts.handoff.reference_shape``, so the layer and the gate agree;
    * ``id`` + ``path`` — a declared reference that carries no digest yet.

    A *partial* digest is refused rather than ignored: a producer that declares
    a hash must declare the whole shape, so a wrong digest can never be dropped
    on the way to the gate.  Anything refused is a finding, and a finding makes
    the invocation ``INVALID_EVIDENCE``; an illegal reference is never passed on.
    """

    if not isinstance(reference, Mapping):
        return (f"REFERENCE_NOT_OBJECT:{field}",)
    payload = dict(reference)
    shape = ("path", "sha256", "size_bytes")
    if all(key in payload for key in shape):
        try:
            reference_shape(payload, field)
        except HandoffContractError as exc:
            return (str(exc),)
        return ()
    if any(key in payload for key in ("sha256", "size_bytes")):
        missing = [key for key in shape if key not in payload]
        return (f"REFERENCE_INCOMPLETE:{field}:" + ",".join(missing),)
    identifier = payload.get("id")
    if not (isinstance(identifier, str) and identifier):
        missing = [key for key in shape if key not in payload]
        if missing:
            return (f"REFERENCE_INCOMPLETE:{field}:" + ",".join(missing),)
        return (f"REFERENCE_ID_REQUIRED:{field}",)
    return _path_findings(payload.get("path"), field)


def normalize_references(
    *,
    evidence: Any = (),
    artifacts: Any = (),
) -> NormalizedReferences:
    """Normalize evidence/artifact references, collecting shape findings.

    ``evidence`` must hold reference *dictionaries*.  ``artifacts`` may hold
    reference dictionaries or relative paths; a dictionary is kept in
    ``evidence`` as well, because ``InvocationResult.artifacts`` is a path tuple
    in the Phase-3 data model and a declared digest must never be dropped.
    """

    kept_evidence: list[dict[str, Any]] = []
    seen: set[str] = set()
    kept_artifacts: list[str] = []
    findings: list[str] = []

    def keep(reference: Mapping[str, Any]) -> None:
        key = json.dumps(_jsonable(reference), ensure_ascii=False, sort_keys=True)
        if key in seen:
            return
        seen.add(key)
        kept_evidence.append({str(name): item for name, item in reference.items()})

    for index, item in enumerate(_rows(evidence)):
        field = f"evidence[{index}]"
        found = reference_findings(item, field)
        if found:
            findings.extend(found)
            continue
        keep(item)

    for index, item in enumerate(_rows(artifacts)):
        field = f"artifacts[{index}]"
        if isinstance(item, Mapping):
            found = reference_findings(item, field)
            if found:
                findings.extend(found)
                continue
            path = str(item["path"])
            if path not in kept_artifacts:
                kept_artifacts.append(path)
            keep(item)
            continue
        found = _path_findings(item, field, prefix="ARTIFACT")
        if found:
            findings.extend(found)
            continue
        if item not in kept_artifacts:
            kept_artifacts.append(item)

    return NormalizedReferences(
        evidence=tuple(kept_evidence),
        artifacts=tuple(kept_artifacts),
        findings=tuple(findings),
    )


# --- the layer --------------------------------------------------------------

class ProviderInvocationLayer:
    """Resolve a capability to a provider and run that provider's adapter.

    The layer never raises for a provider problem: it returns an
    ``InvocationResult`` whose ``status`` is one of ``INVOCATION_STATUSES`` and
    whose ``error`` carries a stable code.  Only a genuine programming error
    (a malformed request type, an adapter contract violation) is reported the
    same way — as an ``ERROR`` result — so the runtime can always observe what
    happened.
    """

    def __init__(
        self,
        registry: ProviderRegistry | None = None,
        *,
        resolver: ProviderResolver | None = None,
    ) -> None:
        self.registry = registry if registry is not None else default_registry()
        self.resolver = resolver if resolver is not None else ProviderResolver(self.registry)
        self._invokers: dict[str, Invoker] = {}
        self._provenance: list[dict[str, Any]] = []

    # --- adapters ----------------------------------------------------------
    def register_invoker(self, invoker: Invoker) -> Invoker:
        """Register the adapter for ``invoker.provider_id``.

        Re-registering the same provider replaces the adapter, which is what a
        resume or a test needs; the contract violation check is what matters.
        """

        provider_id = getattr(invoker, "provider_id", None)
        if not isinstance(provider_id, str) or not provider_id:
            raise AgentContractError(
                "INVOKER_PROVIDER_ID_REQUIRED:" + type(invoker).__name__
            )
        for name in ("supports", "invoke"):
            if not callable(getattr(invoker, name, None)):
                raise AgentContractError(f"INVOKER_{name.upper()}_REQUIRED:{provider_id}")
        self._invokers[provider_id] = invoker
        return invoker

    def invoker(self, provider_id: str) -> Invoker | None:
        return self._invokers.get(provider_id)

    def registered_providers(self) -> tuple[str, ...]:
        return tuple(sorted(self._invokers))

    def provenance(self) -> tuple[dict[str, Any], ...]:
        """Append-only record of every call this layer made."""

        return tuple(dict(item) for item in self._provenance)

    # --- invocation --------------------------------------------------------
    def invoke_capability(
        self,
        capability: str,
        step_id: str,
        *,
        inputs: Mapping[str, Any] | None = None,
        provider_preference: str | None = None,
        timeout_seconds: float | None = None,
    ) -> InvocationResult:
        """Convenience wrapper so a caller never has to build a request by hand."""

        return self.invoke(
            CapabilityRequest(
                capability=capability,
                step_id=step_id,
                inputs=dict(inputs or {}),
                provider_preference=provider_preference,
                timeout_seconds=timeout_seconds,
            )
        )

    def invoke(self, request: Any) -> InvocationResult:
        if not isinstance(request, CapabilityRequest):
            if isinstance(request, Mapping):
                preference = request.get("provider_preference")
                try:
                    request = CapabilityRequest.from_dict(request)
                except Exception as exc:
                    return self._finish(
                        request=None,
                        capability=str(request.get("capability") or ""),
                        invocation_id=new_invocation_id(),
                        status="ERROR",
                        provider=str(preference) if isinstance(preference, str) else None,
                        error=f"INVALID_REQUEST:{type(exc).__name__}:{exc}",
                    )
            else:
                return self._finish(
                    request=None,
                    capability="",
                    invocation_id=new_invocation_id(),
                    status="ERROR",
                    error="INVALID_REQUEST_TYPE:" + type(request).__name__,
                )

        invocation_id = new_invocation_id()
        started_at = utc_now()
        started = time.perf_counter()

        findings = request_findings(request)
        if findings:
            return self._finish(
                request=request,
                capability=request.capability,
                invocation_id=invocation_id,
                status="ERROR",
                error="INVALID_REQUEST:" + ";".join(findings),
                started=started,
                started_at=started_at,
            )

        resolution = self.resolver.resolve(request.capability, request.provider_preference)
        if not resolution.usable:
            return self._finish(
                request=request,
                capability=request.capability,
                invocation_id=invocation_id,
                status=resolution.refusal_status,
                error=resolution.reason,
                resolution=resolution,
                started=started,
                started_at=started_at,
            )

        provider_id = str(resolution.provider_id)
        invoker = self._invokers.get(provider_id)
        if invoker is None:
            return self._finish(
                request=request,
                capability=request.capability,
                invocation_id=invocation_id,
                status="UNAVAILABLE",
                error=f"{PROVIDER_ADAPTER_MISSING}:{provider_id}",
                resolution=resolution,
                started=started,
                started_at=started_at,
            )
        if not invoker.supports(request.capability):
            return self._finish(
                request=request,
                capability=request.capability,
                invocation_id=invocation_id,
                status="UNAVAILABLE",
                error=(
                    f"{PROVIDER_ADAPTER_UNSUPPORTED_CAPABILITY}:"
                    f"{provider_id}:{request.capability}"
                ),
                resolution=resolution,
                adapter=type(invoker).__name__,
                started=started,
                started_at=started_at,
            )

        adapter = type(invoker).__name__
        try:
            raw = invoker.invoke(request)
        except TimeoutError as exc:
            return self._finish(
                request=request, capability=request.capability, invocation_id=invocation_id,
                status="TIMEOUT", error=f"TIMEOUT:{type(exc).__name__}:{exc}",
                resolution=resolution, adapter=adapter, started=started, started_at=started_at,
            )
        except Exception as exc:
            # The type and the message are preserved: a swallowed exception is
            # an unobservable failure.
            return self._finish(
                request=request, capability=request.capability, invocation_id=invocation_id,
                status="ERROR", error=f"INVOKER_ERROR:{type(exc).__name__}:{exc}",
                resolution=resolution, adapter=adapter, started=started, started_at=started_at,
            )

        wall = max(0.0, time.perf_counter() - started)
        finished_at = utc_now()

        try:
            result = normalize_result(
                raw,
                provider=provider_id,
                capability=request.capability,
                invocation_id=invocation_id,
            )
            identity = identity_findings(result, provider_id, request.capability)
            if identity:
                return self._finish(
                    request=request, capability=request.capability, invocation_id=invocation_id,
                    status="ERROR", error=";".join(identity), resolution=resolution,
                    adapter=adapter, started=started, started_at=started_at,
                )
            # The layer re-checks the vocabulary: it does not rely on the
            # adapter's constructor to have refused an unknown status.
            require_invocation_status(result.status)
            outputs = _rows(result.outputs)
            if any(not isinstance(item, str) or not item for item in outputs):
                return self._finish(
                    request=request, capability=request.capability, invocation_id=invocation_id,
                    status="ERROR", error="INVALID_OUTPUTS:" + repr(outputs)[:120],
                    resolution=resolution, adapter=adapter, started=started, started_at=started_at,
                )
            tool_calls = result.tool_calls
            if isinstance(tool_calls, bool) or not isinstance(tool_calls, int) or tool_calls < 0:
                return self._finish(
                    request=request, capability=request.capability, invocation_id=invocation_id,
                    status="ERROR", error=f"INVALID_TOOL_CALLS:{tool_calls!r}",
                    resolution=resolution, adapter=adapter, started=started, started_at=started_at,
                )
            references = normalize_references(
                evidence=result.evidence, artifacts=result.artifacts
            )
        except AgentContractError as exc:
            return self._finish(
                request=request, capability=request.capability, invocation_id=invocation_id,
                status="ERROR", error=f"INVALID_INVOCATION_RESULT:{type(exc).__name__}:{exc}",
                resolution=resolution, adapter=adapter, started=started, started_at=started_at,
            )
        except (KeyError, TypeError, ValueError) as exc:
            return self._finish(
                request=request, capability=request.capability, invocation_id=invocation_id,
                status="ERROR", error=f"INVALID_INVOCATION_RESULT:{type(exc).__name__}:{exc}",
                resolution=resolution, adapter=adapter, started=started, started_at=started_at,
            )

        status = result.status
        error = result.error
        if references.findings:
            # A reference that does not have the contract shape never passes,
            # whatever status the adapter claimed.
            status = "INVALID_EVIDENCE"
            error = ";".join(references.findings)
        elif (
            status in PRODUCED_INVOCATION_STATUSES
            and request.timeout_seconds is not None
            and wall > float(request.timeout_seconds) + 1e-9
        ):
            # The layer cannot preempt a synchronous call, but it refuses to
            # report success for a call that blew the declared budget.
            status = "TIMEOUT"
            error = (
                f"TIMEOUT_EXCEEDED:{wall:.6f}s>{float(request.timeout_seconds)}s"
            )

        provenance = dict(result.provenance)
        if result.status != status:
            provenance["reported_status"] = result.status
        if result.invocation_id != invocation_id:
            provenance["adapter_invocation_id"] = result.invocation_id
        final = replace(
            result,
            invocation_id=invocation_id,
            provider=provider_id,
            capability=request.capability,
            status=status,
            outputs=outputs,
            evidence=references.evidence,
            artifacts=references.artifacts,
            error=error,
            wall_seconds=wall,
            started_at=started_at,
            finished_at=finished_at,
        )
        record = self._record(
            request=request,
            invocation_id=invocation_id,
            status=status,
            provider=provider_id,
            error=error,
            tool_calls=tool_calls,
            wall_seconds=wall,
            started_at=started_at,
            finished_at=finished_at,
            resolution=resolution,
            adapter=adapter,
        )
        provenance.update(record)
        self._provenance.append(dict(provenance))
        return replace(final, provenance=provenance)

    # --- internals ---------------------------------------------------------
    def _record(
        self,
        *,
        request: CapabilityRequest | None,
        invocation_id: str,
        status: str,
        provider: str,
        error: str | None,
        tool_calls: int,
        wall_seconds: float,
        started_at: str,
        finished_at: str,
        resolution: Resolution | None,
        adapter: str | None,
    ) -> dict[str, Any]:
        require_invocation_status(status)
        record: dict[str, Any] = {
            "layer": LAYER_ID,
            "invocation_id": invocation_id,
            "provider": provider,
            "capability": request.capability if request is not None else "",
            "step_id": request.step_id if request is not None else "",
            "status": status,
            "error": error,
            "tool_calls": tool_calls,
            "wall_seconds": round(wall_seconds, 6),
            "started_at": started_at,
            "finished_at": finished_at,
            "timeout_seconds": request.timeout_seconds if request is not None else None,
            "inputs_digest": digest_of(request.inputs) if request is not None else "",
            "input_keys": sorted(str(key) for key in request.inputs) if request is not None else [],
            "resolution": resolution.to_dict() if resolution is not None else None,
            "adapter": adapter,
        }
        return record

    def _finish(
        self,
        *,
        request: CapabilityRequest | None,
        capability: str,
        invocation_id: str,
        status: str,
        provider: str | None = None,
        error: str | None = None,
        tool_calls: int = 0,
        started: float | None = None,
        started_at: str = "",
        resolution: Resolution | None = None,
        adapter: str | None = None,
    ) -> InvocationResult:
        """Build, record and return one invocation outcome.

        Every exit path of :meth:`invoke` goes through here, so provenance,
        timestamps, status validation and the non-empty provider guarantee
        cannot drift between them.
        """

        wall_seconds = 0.0 if started is None else max(0.0, time.perf_counter() - started)
        finished_at = utc_now()
        name = provider or reported_provider_name(resolution, request)
        record = self._record(
            request=request,
            invocation_id=invocation_id,
            status=status,
            provider=name or UNRESOLVED_PROVIDER,
            error=error,
            tool_calls=tool_calls,
            wall_seconds=wall_seconds,
            started_at=started_at,
            finished_at=finished_at,
            resolution=resolution,
            adapter=adapter,
        )
        self._provenance.append(dict(record))
        return InvocationResult(
            invocation_id=invocation_id,
            provider=record["provider"],
            capability=capability,
            status=status,
            error=error,
            tool_calls=tool_calls,
            wall_seconds=wall_seconds,
            started_at=started_at,
            finished_at=finished_at,
            provenance=record,
        )


# --- QIMEN internal providers ----------------------------------------------

class InternalCapabilityInvoker:
    """Serve capabilities with callables that live inside QIMEN.

    The runtime registers one real function per capability; the layer treats
    them exactly like an external provider, so resolution, identity, status,
    reference and provenance checks all still apply.  Exceptions are *not*
    caught here: the layer owns the TIMEOUT/ERROR classification, so that rule
    lives in one place.
    """

    def __init__(self, provider_id: str) -> None:
        if not isinstance(provider_id, str) or not provider_id:
            raise AgentContractError("INVOKER_PROVIDER_ID_REQUIRED:InternalCapabilityInvoker")
        self.provider_id = provider_id
        self._handlers: dict[str, Callable[[CapabilityRequest], Any]] = {}

    def register(self, capability: str, fn: Callable[[CapabilityRequest], Any]) -> None:
        if not isinstance(capability, str) or not capability:
            raise AgentContractError("CAPABILITY_REQUIRED")
        if not callable(fn):
            raise AgentContractError("HANDLER_NOT_CALLABLE:" + str(capability))
        self._handlers[capability] = fn

    def capabilities(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers))

    def supports(self, capability: str) -> bool:
        return capability in self._handlers

    def invoke(self, request: CapabilityRequest) -> InvocationResult:
        handler = self._handlers.get(request.capability)
        if handler is None:
            return InvocationResult(
                invocation_id=new_invocation_id(),
                provider=self.provider_id,
                capability=request.capability,
                status="UNAVAILABLE",
                error="CAPABILITY_NOT_REGISTERED:" + str(request.capability),
            )
        return normalize_result(
            handler(request), provider=self.provider_id, capability=request.capability
        )


# --- Nature Skills adapter --------------------------------------------------

class NatureHandoffInvoker:
    """Invoke the ``nature-skills`` provider for real.

    Nature publishes declarative metadata and no entry point, so "invocation"
    here means: build the contract handoff from the raw output the caller
    supplied, write it at its canonical location, and let the QIMEN handoff gate
    re-verify it.  The producer's own ``verification_status`` is *not* consulted;
    only the gate's verdict becomes the invocation status.

    ``request.inputs``:

    ``project`` / ``workspace``
        QIMEN project root (falls back to the adapter's ``project``).
    ``raw_output``
        required; path to the untouched Nature output, inside the project.
    ``records``
        required; normalized record descriptors (``id``, ``path``,
        ``citation_id``, optional ``source``/``confidence``).
    ``claims``
        required; claim bindings (``claim_id``, ``statement``, ``strength``,
        ``evidence_ids``, ``artifact_ids``).
    optional
        ``uncertainties``, ``conflicts``, ``output_artifacts``, ``confidence``,
        ``human_review``, ``handoff_id``, ``purpose``, ``actual_inputs``.
    """

    provider_id = NATURE_PROVIDER_ID

    def __init__(
        self,
        *,
        project: Path | None = None,
        default_purpose: str = "review",
        provider_factory: Callable[..., Any] = nature_provider,
        registry_factory: Callable[..., Any] = nature_registry,
    ) -> None:
        self.project = None if project is None else Path(project)
        self.default_purpose = default_purpose
        # Both factories are injectable so the adapter can be pointed at
        # another Nature installation or registry without touching the layer.
        self.provider_factory = provider_factory
        self.registry_factory = registry_factory

    def supports(self, capability: str) -> bool:
        return capability in CAPABILITY_SKILLS

    def invoke(self, request: CapabilityRequest) -> InvocationResult:
        started_at = utc_now()
        started = time.perf_counter()

        def finish(status: str, *, error: str | None = None,
                   evidence: Iterable[Any] = (), artifacts: Iterable[str] = (),
                   outputs: Iterable[str] = (), provenance: Mapping[str, Any] | None = None,
                   ) -> InvocationResult:
            return InvocationResult(
                invocation_id=new_invocation_id(),
                provider=self.provider_id,
                capability=request.capability,
                status=status,
                outputs=tuple(outputs),
                evidence=tuple(evidence),
                artifacts=tuple(artifacts),
                error=error,
                tool_calls=0,
                wall_seconds=max(0.0, time.perf_counter() - started),
                started_at=started_at,
                finished_at=utc_now(),
                provenance=dict(provenance or {}),
            )

        provider = self.provider_factory()
        availability = provider.availability()
        if not availability.usable:
            return finish(
                "UNAVAILABLE",
                error=f"{availability.reason or 'NATURE_PROVIDER_UNAVAILABLE'}:"
                      f"{self.provider_id}",
                provenance={"provider_availability": _jsonable(availability)},
            )
        if request.capability not in CAPABILITY_SKILLS:
            return finish("UNAVAILABLE", error="UNSUPPORTED_CAPABILITY:" + request.capability)
        skill = provider.resolve_skill(request.capability)
        if skill is None:
            per_capability = provider.capability_availability(request.capability)
            return finish(
                "UNAVAILABLE",
                error=f"{per_capability.reason or 'NATURE_SKILL_FOR_CAPABILITY_MISSING'}:"
                      f"{request.capability}",
                provenance={"provider_availability": _jsonable(per_capability)},
            )

        try:
            manifest, manifest_path, project = self._produce(request, skill)
        except Exception as exc:
            return finish(self._build_status(exc), error=f"{type(exc).__name__}:{exc}")
        try:
            self._handoff_written(project, manifest, manifest_path)
        except Exception as exc:
            return finish("ERROR", error=f"HANDOFF_WRITE_HOOK_FAILED:{type(exc).__name__}:{exc}")
        try:
            verdict = self._verify(request, project, manifest, manifest_path)
            references, handoff_provenance = _handoff_references(
                project, manifest, manifest_path, verdict
            )
        except Exception as exc:
            return finish("ERROR", error=f"NATURE_VERIFICATION_FAILED:{type(exc).__name__}:{exc}")

        status, error = self._verdict_status(
            verdict, request.capability, handoff_provenance
        )
        return finish(
            status,
            error=error,
            evidence=[*manifest.get("evidence", []), *manifest.get("artifacts", []), *references],
            artifacts=[str(row.get("path")) for row in manifest.get("artifacts", [])],
            outputs=[handoff_provenance["handoff"]["manifest_path"]],
            provenance=handoff_provenance,
        )

    # --- steps -------------------------------------------------------------
    def _produce(
        self, request: CapabilityRequest, skill: Any
    ) -> tuple[dict[str, Any], Path, Path]:
        project = self._project(request)
        raw_output = _required_input(request, "raw_output")
        raw_path = _resolve(project, raw_output)
        if not raw_path.is_file():
            raise InvocationInputError("NATURE_RAW_OUTPUT_MISSING:" + str(raw_output))
        records = _input_rows(request, "records")
        claims = _input_rows(request, "claims")
        outputs = [str(item) for item in _rows(request.inputs.get("output_artifacts"))]
        requested_id = request.inputs.get("handoff_id")
        if requested_id is None:
            base_id = _generated_handoff_id(request.step_id)
        else:
            base_id = str(requested_id)
            if not HANDOFF_ID_PATTERN.match(base_id):
                raise InvocationInputError("NATURE_HANDOFF_ID_INVALID:" + base_id)
        handoff_id, manifest_path = _free_handoff_location(project, base_id)
        manifest = nature_handoff(
            project,
            capability=request.capability,
            skill=skill,
            raw_output=raw_path,
            records=records,
            claims=claims,
            uncertainties=list(_rows(request.inputs.get("uncertainties"))),
            conflicts=list(_rows(request.inputs.get("conflicts"))),
            output_artifacts=[_resolve(project, item) for item in outputs],
            confidence=request.inputs.get("confidence"),
            human_review=dict(request.inputs.get("human_review") or {}),
            handoff_id=handoff_id,
        )
        _write_handoff(project, manifest_path, manifest)
        return manifest, manifest_path, project

    def _handoff_written(self, project: Path, manifest: dict[str, Any], path: Path) -> None:
        """Seam between handoff production and QIMEN verification (no-op here).

        QIMEN verifies the bytes on disk from this point on, which is what makes
        a tampered handoff detectable; a subclass may use the seam to observe —
        or, in a test, to disturb — those bytes.
        """

        return None

    def _verify(
        self,
        request: CapabilityRequest,
        project: Path,
        manifest: dict[str, Any],
        manifest_path: Path,
    ) -> dict[str, Any]:
        purpose = str(request.inputs.get("purpose") or self.default_purpose)
        if purpose not in CONSUMPTION_PURPOSES:
            raise InvocationInputError("UNKNOWN_CONSUMPTION_PURPOSE:" + purpose)
        register_nature_producer()
        actual_inputs = request.inputs.get("actual_inputs")
        if actual_inputs is None:
            actual_inputs = list(manifest.get("artifacts", []))
        return verify_handoff(
            project,
            manifest_path,
            purpose=purpose,
            actual_inputs=[dict(item) for item in _rows(actual_inputs) if isinstance(item, Mapping)],
            registry=self.registry_factory(),
        )

    def _project(self, request: CapabilityRequest) -> Path:
        raw = request.inputs.get("project", request.inputs.get("workspace"))
        project = Path(raw) if raw is not None else self.project
        if project is None:
            raise InvocationInputError("NATURE_PROJECT_REQUIRED")
        project = Path(project).expanduser()
        if not project.is_dir():
            raise InvocationInputError("NATURE_PROJECT_MISSING:" + str(project))
        return project.resolve()

    def _build_status(self, exc: Exception) -> str:
        """Classify a handoff-build failure without smoothing it over."""

        text = str(exc)
        if any(text.startswith(code) for code in NATURE_EVIDENCE_FAILURE_CODES):
            return "INVALID_EVIDENCE"
        return "ERROR"

    def _verdict_status(
        self, verdict: Mapping[str, Any], capability: str, provenance: dict[str, Any]
    ) -> tuple[str, str | None]:
        declared = str(verdict.get("verification_status") or "")
        status = NATURE_VERDICT_STATUS.get(declared, "ERROR")
        findings = [str(item) for item in verdict.get("findings", [])]
        error = ";".join(findings) if findings else None
        if status == "SUCCESS" and verdict.get("passed") is not True:
            # A verdict may not declare itself verified without passing.
            status = "ERROR"
            error = "VERIFICATION_CONTRADICTION:VERIFIED_WITHOUT_PASS" + (
                ";" + error if error else ""
            )
        if status != "SUCCESS" and not error:
            error = "NATURE_HANDOFF_" + (declared or "NOT_EVALUATED")
        provenance["verification"] = {
            "verification_status": declared,
            "passed": bool(verdict.get("passed")),
            "purpose": verdict.get("purpose"),
            "gate_owner": verdict.get("gate_owner"),
            "findings": findings,
            "verification_record": verdict.get("verification_record"),
            "capability": capability,
        }
        return status, error


def _handoff_references(
    project: Path, manifest: Mapping[str, Any], manifest_path: Path, verdict: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Stamp the produced handoff so the invocation carries its own provenance."""

    root = Path(project).resolve()
    path = Path(manifest_path).resolve()
    relative = path.relative_to(root).as_posix()
    data = path.read_bytes()
    reference = {
        "id": "handoff-manifest",
        "kind": "handoff-manifest",
        "path": relative,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }
    provenance = {
        "handoff": {
            "manifest_path": relative,
            "manifest_id": manifest.get("handoff_id"),
            "task_id": manifest.get("task_id"),
            "sha256": reference["sha256"],
            "size_bytes": reference["size_bytes"],
            "verification_id": verdict.get("verification_id"),
            "verification_record": verdict.get("verification_record"),
        },
        "skill": manifest.get("producer_payload", {}).get("skill"),
        "skill_version": manifest.get("capability_version"),
    }
    return [reference], provenance


def _required_input(request: CapabilityRequest, key: str) -> Any:
    value = request.inputs.get(key)
    if value is None or value == "" or value == [] or value == {}:
        raise InvocationInputError("NATURE_INPUT_MISSING:" + key)
    return value


def _input_rows(request: CapabilityRequest, key: str) -> list[dict[str, Any]]:
    value = _required_input(request, key)
    rows = list(_rows(value))
    for index, item in enumerate(rows):
        if not isinstance(item, Mapping):
            prefix = "NATURE_RECORD_" if key == "records" else "NATURE_CLAIM_"
            raise InvocationInputError(f"{prefix}NOT_OBJECT:{key}[{index}]")
    return [dict(item) for item in rows]


def _resolve(project: Path, value: Any) -> Path:
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else Path(project) / path


def _free_handoff_location(project: Path, handoff_id: str) -> tuple[str, Path]:
    """Return the first free canonical handoff slot for ``handoff_id``.

    A retry of the same step must not overwrite the previous handoff — the
    previous manifest is the record of what was already verified — so a taken id
    is disambiguated deterministically instead of being rewritten.  The suffix is
    alphanumeric because the handoff contract pattern allows nothing else.
    """

    candidate = handoff_id
    for attempt in range(1, 1000):
        location = nature_handoff_location(project, {"task_id": candidate})
        if not location.exists():
            return candidate, location
        candidate = f"{handoff_id}r{attempt + 1}"
    raise InvocationInputError("NATURE_HANDOFF_LOCATION_EXHAUSTED:" + handoff_id)


def _generated_handoff_id(step_id: str) -> str:
    """A contract-legal handoff id (``^handoff-[A-Za-z0-9]+$``) unique per call.

    Unique by construction, so a retry writes a new handoff next to the previous
    one instead of colliding with it.
    """

    token = re.sub(r"[^A-Za-z0-9]", "", str(step_id)) or "step"
    return f"handoff-{token}{uuid.uuid4().hex[:8]}"


def _write_handoff(project: Path, path: Path, manifest: Mapping[str, Any]) -> None:
    """Write the manifest through the contract helper (schema check + ``xb``).

    The schema is validated before the file exists and an existing manifest is
    never overwritten, so a handoff that is already on disk — and possibly
    already verified — cannot be silently replaced.
    """

    from ..contracts.handoff import write_manifest

    write_manifest(Path(project), Path(path).parent, dict(manifest), Path(path).name)


def nature_invocation_layer(
    project: Path | None = None,
    *,
    purpose: str = "review",
    registry: ProviderRegistry | None = None,
) -> ProviderInvocationLayer:
    """A layer that has the ``nature-skills`` provider wired in.

    This is the pattern every future external provider family follows: it brings
    its own registry entry and its own adapter, and the layer stays generic.
    """

    layer = ProviderInvocationLayer(registry if registry is not None else nature_registry())
    layer.register_invoker(NatureHandoffInvoker(project=project, default_purpose=purpose))
    return layer


__all__ = [
    "BLOCKED_PROVIDER_STATUS",
    "LAYER_ID",
    "NATURE_VERDICT_STATUS",
    "NO_PROVIDER_DECLARES_CAPABILITY",
    "NO_USABLE_PROVIDER",
    "PREFERRED_PROVIDER_DOES_NOT_DECLARE_CAPABILITY",
    "PREFERRED_PROVIDER_NOT_REGISTERED",
    "PRODUCED_INVOCATION_STATUSES",
    "PROVIDER_ADAPTER_MISSING",
    "PROVIDER_ADAPTER_UNSUPPORTED_CAPABILITY",
    "RESOLUTION_STATUSES",
    "UNKNOWN_INVOCATION_STATUS",
    "UNRESOLVED_PROVIDER",
    "USABLE_PROVIDER_STATUSES",
    "CapabilityRequest",
    "InternalCapabilityInvoker",
    "InvocationInputError",
    "Invoker",
    "NatureHandoffInvoker",
    "NormalizedReferences",
    "ProviderInvocationLayer",
    "ProviderResolver",
    "Resolution",
    "digest_of",
    "identity_findings",
    "nature_invocation_layer",
    "new_invocation_id",
    "normalize_references",
    "normalize_result",
    "reference_findings",
    "reported_provider_name",
    "request_findings",
    "require_invocation_status",
    "utc_now",
]
