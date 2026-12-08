"""QIMEN runtime contracts.

QIMEN stays independently functional while exposing stable capability,
handoff, evidence and artifact contracts so that Nature Skills and future
external skill systems can participate as first-class providers without
bypassing QIMEN state, trust, review or delivery gates.
"""

from __future__ import annotations

from .capability import (
    NON_AUTHORITATIVE_KINDS,
    PROVIDER_DIRS_ENV,
    PROVIDER_STATUS,
    Capability,
    CapabilityProvider,
    DescriptorProvider,
    ProviderAvailability,
    ProviderContractError,
    ProviderDescription,
    ProviderRegistry,
    default_registry,
    discover_descriptor_providers,
)
from .handoff import (
    CONSUMPTION_PURPOSES,
    HANDOFF_SCHEMA,
    HANDOFF_STATUS,
    PURPOSE_GATE_OWNER,
    HandoffContractError,
    HandoffProducer,
    build_handoff,
    producer_for,
    register_producer,
    registered_producers,
    verify_handoff,
    write_manifest,
)
from .producers import EXTERNAL_CAPABILITIES, InternalProvider, internal_providers
from .roots import (
    AMBIGUOUS_BARE_DIRS,
    PRODUCT_ROOTS,
    RESOURCE_ROOTS,
    ROOT_PLACEHOLDERS,
    ROOT_SEMANTICS,
    RootReference,
    parse_root_references,
    resolve_root_reference,
    root_path,
)

__all__ = [
    "AMBIGUOUS_BARE_DIRS",
    "CONSUMPTION_PURPOSES",
    "EXTERNAL_CAPABILITIES",
    "HANDOFF_SCHEMA",
    "HANDOFF_STATUS",
    "InternalProvider",
    "NON_AUTHORITATIVE_KINDS",
    "PRODUCT_ROOTS",
    "PROVIDER_DIRS_ENV",
    "PROVIDER_STATUS",
    "PURPOSE_GATE_OWNER",
    "RESOURCE_ROOTS",
    "ROOT_PLACEHOLDERS",
    "ROOT_SEMANTICS",
    "Capability",
    "CapabilityProvider",
    "DescriptorProvider",
    "HandoffContractError",
    "HandoffProducer",
    "ProviderAvailability",
    "ProviderContractError",
    "ProviderDescription",
    "ProviderRegistry",
    "RootReference",
    "build_handoff",
    "default_registry",
    "discover_descriptor_providers",
    "internal_providers",
    "parse_root_references",
    "producer_for",
    "register_producer",
    "registered_producers",
    "resolve_root_reference",
    "root_path",
    "verify_handoff",
    "write_manifest",
]
