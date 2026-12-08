"""Capability and provider contracts.

QIMEN is independently functional: every capability it needs to run is
provided by QIMEN itself.  External skill systems (Nature Skills, or any other
provider) participate only through these contracts and never gain authority
over QIMEN state, trust, review or delivery gates.

Discovery is descriptor-based so that QIMEN never depends on another system's
directory layout, script file names or internal versions.  A provider is a
directory holding ``qimen-provider.json``; providers are looked up only in
explicitly configured locations.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROVIDER_DIRS_ENV = "QIMEN_PROVIDER_DIRS"
DESCRIPTOR_NAME = "qimen-provider.json"

from .provider_types import (PROVIDER_STATUS, NON_AUTHORITATIVE_KINDS, ProviderContractError,
    Capability, ProviderDescription, ProviderAvailability, CapabilityProvider)


@dataclass
class ProviderRegistry:
    """Registers providers and answers capability questions without crashing."""

    providers: dict[str, CapabilityProvider] = field(default_factory=dict)
    descriptors: dict[str, ProviderDescription] = field(default_factory=dict)

    def register(self, provider: CapabilityProvider) -> ProviderDescription:
        description = provider.describe()
        if not description.provider_id:
            raise ProviderContractError("PROVIDER_ID_REQUIRED")
        self.providers[description.provider_id] = provider
        self.descriptors[description.provider_id] = description
        return description

    def identifiers(self) -> tuple[str, ...]:
        return tuple(sorted(self.providers))

    def resolve(self, provider_id: str) -> CapabilityProvider | None:
        return self.providers.get(provider_id)

    def describe(self, provider_id: str) -> ProviderDescription | None:
        return self.descriptors.get(provider_id)

    def availability(self, provider_id: str) -> ProviderAvailability:
        provider = self.providers.get(provider_id)
        if provider is None:
            return ProviderAvailability(
                provider_id=provider_id,
                status="UNAVAILABLE",
                reason="PROVIDER_NOT_REGISTERED",
            )
        return provider.availability()

    def capability(self, provider_id: str, name: str) -> Capability | None:
        provider = self.providers.get(provider_id)
        if provider is None:
            return None
        return provider.capability(name)

    def find(self, capability_name: str) -> tuple[str, ...]:
        """Return providers declaring ``capability_name``, regardless of state."""

        found = []
        for provider_id in self.identifiers():
            if capability_name in self.descriptors[provider_id].capabilities:
                found.append(provider_id)
        return tuple(found)


class DescriptorProvider:
    """Provider backed by a ``qimen-provider.json`` descriptor directory.

    The descriptor is the whole interface.  QIMEN reads a JSON document; it
    never imports the provider's Python modules, never assumes a file layout
    and therefore keeps working when the provider is absent or unknown.
    """

    def __init__(self, directory: Path, document: dict[str, Any]) -> None:
        self.directory = Path(directory)
        self.document = document

    @classmethod
    def from_directory(cls, directory: Path) -> "DescriptorProvider":
        descriptor = Path(directory) / DESCRIPTOR_NAME
        if not descriptor.is_file():
            raise ProviderContractError("PROVIDER_DESCRIPTOR_MISSING: " + str(descriptor))
        document = json.loads(descriptor.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise ProviderContractError("PROVIDER_DESCRIPTOR_NOT_OBJECT: " + str(descriptor))
        return cls(directory, document)

    def describe(self) -> ProviderDescription:
        provider_id = self.document.get("provider_id")
        capabilities = self.document.get("capabilities")
        if not isinstance(provider_id, str) or not provider_id:
            raise ProviderContractError("PROVIDER_ID_REQUIRED")
        if not isinstance(capabilities, list) or not all(
            isinstance(item, str) and item for item in capabilities
        ):
            raise ProviderContractError("PROVIDER_CAPABILITIES_REQUIRED: " + provider_id)
        return ProviderDescription(
            provider_id=provider_id,
            kind=str(self.document.get("kind", "external")),
            capabilities=tuple(capabilities),
            version=str(self.document.get("version", "1")),
            optional=bool(self.document.get("optional", True)),
            source=str(self.directory),
        )

    def availability(self) -> ProviderAvailability:
        description = self.describe()
        entrypoint = self.document.get("entrypoint")
        missing: tuple[str, ...] = ()
        if isinstance(entrypoint, str) and entrypoint:
            target = (self.directory / entrypoint).resolve()
            try:
                target.relative_to(self.directory.resolve())
            except ValueError:
                # An entrypoint may not escape the provider directory.  QIMEN
                # never executes it, but the contract must still refuse it.
                return ProviderAvailability(
                    provider_id=description.provider_id,
                    status="INVALID_EVIDENCE",
                    reason="PROVIDER_ENTRYPOINT_OUTSIDE_DIRECTORY",
                    missing=(entrypoint,),
                )
            if not target.is_file():
                missing = (entrypoint,)
        if missing:
            return ProviderAvailability(
                provider_id=description.provider_id,
                status="PARTIAL",
                reason="PROVIDER_ENTRYPOINT_MISSING",
                missing=missing,
            )
        return ProviderAvailability(provider_id=description.provider_id, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        for entry in self.document.get("capability_details", []):
            if isinstance(entry, dict) and entry.get("name") == name:
                return Capability(
                    name=name,
                    version=str(entry.get("version", "1")),
                    description=str(entry.get("description", "")),
                    produces=tuple(entry.get("produces", ())),
                    requires_human_review=bool(entry.get("requires_human_review", True)),
                    contract=str(entry.get("contract", "handoff-manifest.schema.json")),
                )
        return Capability(name=name, version="1", description="")


def discover_descriptor_providers(
    directories: list[Path] | None = None,
) -> tuple[DescriptorProvider, ...]:
    """Discover external providers from explicitly configured directories."""

    configured = directories
    if configured is None:
        raw = os.environ.get(PROVIDER_DIRS_ENV, "")
        configured = [Path(item) for item in raw.split(os.pathsep) if item]
    discovered: list[DescriptorProvider] = []
    for directory in configured:
        candidate = Path(directory).expanduser()
        if (candidate / DESCRIPTOR_NAME).is_file():
            discovered.append(DescriptorProvider.from_directory(candidate))
    return tuple(discovered)


def default_registry(directories: list[Path] | None = None) -> ProviderRegistry:
    """Build the registry QIMEN uses: internal providers plus discovered ones.

    Deliberately excludes QIMEN's known external integrations; those are added
    explicitly through ``nature_registry()`` so that the meaning of this
    function does not change when a third-party provider family is present.
    """

    from .producers import internal_providers

    registry = ProviderRegistry()
    for provider in internal_providers():
        registry.register(provider)
    for provider in discover_descriptor_providers(directories):
        registry.register(provider)
    return registry
