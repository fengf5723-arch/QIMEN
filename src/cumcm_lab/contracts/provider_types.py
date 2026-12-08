"""Provider value objects shared by registry and built-in providers."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

#: Every state a provider or a capability may report.  ``UNAVAILABLE`` is a
#: normal, non-fatal outcome: QIMEN keeps working without the provider.
PROVIDER_STATUS: tuple[str, ...] = (
    "AVAILABLE",
    "PARTIAL",
    "UNAVAILABLE",
    "CONFLICT",
    "NEEDS_HUMAN",
    "INVALID_EVIDENCE",
)

#: Providers whose products may never enter a formal paper without passing
#: QIMEN evidence, trust, review and delivery gates.
NON_AUTHORITATIVE_KINDS: tuple[str, ...] = ("external",)


class ProviderContractError(RuntimeError):
    """Raised when a provider descriptor or capability violates the contract."""


@dataclass(frozen=True, slots=True)
class Capability:
    """One thing a provider can produce, and the terms attached to it."""

    name: str
    version: str
    description: str
    produces: tuple[str, ...] = ()
    requires_human_review: bool = True
    contract: str = "handoff-manifest.schema.json"


@dataclass(frozen=True, slots=True)
class ProviderDescription:
    """Identity and declared capabilities of a provider."""

    provider_id: str
    kind: str
    capabilities: tuple[str, ...]
    version: str = "1"
    optional: bool = True
    source: str = "builtin"

    @property
    def non_authoritative(self) -> bool:
        return self.kind in NON_AUTHORITATIVE_KINDS


@dataclass(frozen=True, slots=True)
class ProviderAvailability:
    """Availability of a provider at this moment, with a reason."""

    provider_id: str
    status: str
    reason: str = ""
    missing: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in PROVIDER_STATUS:
            raise ProviderContractError("UNKNOWN_PROVIDER_STATUS: " + self.status)

    @property
    def usable(self) -> bool:
        return self.status in {"AVAILABLE", "PARTIAL"}


@runtime_checkable
class CapabilityProvider(Protocol):
    """Minimal provider interface.  Implementation may be remote or local."""

    def describe(self) -> ProviderDescription: ...

    def availability(self) -> ProviderAvailability: ...

    def capability(self, name: str) -> Capability | None: ...


