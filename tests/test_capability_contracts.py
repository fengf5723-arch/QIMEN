"""Contract tests for QIMEN's capability provider layer.

These tests pin the compatibility floor for future external providers (the
Nature Skills family is the first planned example).  QIMEN must keep running
with none of them installed, may only discover them through a
``qimen-provider.json`` descriptor, and must report their absence instead of
crashing: an unknown provider is an ``UNAVAILABLE`` answer, never an exception.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from cumcm_lab.contracts.capability import (
    DESCRIPTOR_NAME,
    NON_AUTHORITATIVE_KINDS,
    PROVIDER_DIRS_ENV,
    PROVIDER_STATUS,
    DescriptorProvider,
    ProviderAvailability,
    ProviderContractError,
    ProviderDescription,
    ProviderRegistry,
    default_registry,
    discover_descriptor_providers,
)
from cumcm_lab.contracts.producers import (
    EXTERNAL_CAPABILITIES,
    INTERNAL_PROVIDER_CAPABILITIES,
    internal_providers,
)

#: The internal providers QIMEN ships with.  Spelled out on purpose: removing
#: one must break this test instead of silently shrinking the registry.
INTERNAL_PROVIDER_IDS: tuple[str, ...] = (
    "qimen-argument",
    "qimen-experiment",
    "qimen-fast-draft",
    "qimen-figure",
    "qimen-review",
)

#: Statuses that mean "QIMEN may try to use this provider".
USABLE_STATUSES: frozenset[str] = frozenset({"AVAILABLE", "PARTIAL"})


def write_descriptor(directory: Path, document: Any) -> Path:
    """Write ``qimen-provider.json`` into ``directory`` and return its path."""

    directory.mkdir(parents=True, exist_ok=True)
    path = directory / DESCRIPTOR_NAME
    text = (
        document
        if isinstance(document, str)
        else json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    )
    path.write_text(text, encoding="utf-8")
    return path


def external_descriptor(provider_id: str = "nature-writing", **extra: Any) -> dict[str, Any]:
    """A minimal, valid descriptor for a future external provider."""

    document: dict[str, Any] = {
        "provider_id": provider_id,
        "kind": "external",
        "version": "1",
        "optional": True,
        "capabilities": ["writing.polish"],
        "capability_details": [
            {
                "name": "writing.polish",
                "version": "1",
                "description": "propose language edits inside frozen claim strength",
                "produces": ("polished-draft",),
                "requires_human_review": True,
            }
        ],
    }
    document.update(extra)
    return document


class ProviderLayerTestCase(unittest.TestCase):
    """Base case that pins discovery to an explicitly empty environment.

    Without this, an ambient ``QIMEN_PROVIDER_DIRS`` on the developer machine
    would make the "QIMEN runs alone" assertions depend on the host.
    """

    def setUp(self) -> None:
        environment = mock.patch.dict(os.environ, {PROVIDER_DIRS_ENV: ""})
        environment.start()
        self.addCleanup(environment.stop)

    def assert_contract_error(self, code: str, function: Any, *args: Any, **kwargs: Any) -> str:
        """Assert a stable ``ProviderContractError`` code, not merely an error."""

        with self.assertRaises(ProviderContractError) as caught:
            function(*args, **kwargs)
        message = str(caught.exception)
        self.assertTrue(
            message == code or message.startswith(code + ": "),
            f"expected stable code {code!r}, got {message!r}",
        )
        return message


class InternalProviderTests(ProviderLayerTestCase):
    def test_default_registry_contains_every_internal_provider(self) -> None:
        registry = default_registry()
        self.assertEqual(registry.identifiers(), tuple(sorted(INTERNAL_PROVIDER_IDS)))
        self.assertEqual(registry.identifiers(), tuple(sorted(INTERNAL_PROVIDER_CAPABILITIES)))

    def test_every_internal_provider_is_available(self) -> None:
        registry = default_registry()
        for provider_id in INTERNAL_PROVIDER_IDS:
            description = registry.describe(provider_id)
            self.assertIsNotNone(description, provider_id)
            self.assertEqual(description.kind, "internal", provider_id)
            self.assertFalse(description.optional, provider_id)
            self.assertFalse(description.non_authoritative, provider_id)
            availability = registry.availability(provider_id)
            self.assertEqual(availability.status, "AVAILABLE", provider_id)
            self.assertTrue(availability.usable, provider_id)
            self.assertEqual(availability.provider_id, provider_id)
            self.assertEqual(availability.reason, "")
            self.assertEqual(availability.missing, ())
            self.assertIsNotNone(registry.resolve(provider_id), provider_id)

    def test_every_declared_internal_capability_resolves(self) -> None:
        registry = default_registry()
        for provider_id, capability_names in INTERNAL_PROVIDER_CAPABILITIES.items():
            for name in capability_names:
                capability = registry.capability(provider_id, name)
                self.assertIsNotNone(capability, f"{provider_id}:{name}")
                self.assertEqual(capability.name, name)
                self.assertEqual(capability.contract, "handoff-manifest.schema.json")

    def test_internal_provider_table_is_self_consistent(self) -> None:
        providers = internal_providers()
        self.assertEqual(
            [provider.provider_id for provider in providers],
            sorted(INTERNAL_PROVIDER_CAPABILITIES),
        )
        for provider in providers:
            self.assertEqual(
                provider.capabilities,
                INTERNAL_PROVIDER_CAPABILITIES[provider.provider_id],
            )
            self.assertEqual(provider.availability().status, "AVAILABLE")
            self.assertTrue(provider.describe().non_authoritative is False)

    def test_external_capability_names_do_not_collide_with_internal_ones(self) -> None:
        internal_names = {
            name
            for capability_names in INTERNAL_PROVIDER_CAPABILITIES.values()
            for name in capability_names
        }
        self.assertEqual(internal_names.intersection(EXTERNAL_CAPABILITIES), set())


class ExternalProviderIndependenceTests(ProviderLayerTestCase):
    def test_default_registry_succeeds_without_any_external_provider(self) -> None:
        registry = default_registry()
        self.assertEqual(discover_descriptor_providers(), ())
        self.assertEqual(registry.identifiers(), tuple(sorted(INTERNAL_PROVIDER_IDS)))
        for provider_id in INTERNAL_PROVIDER_IDS:
            self.assertTrue(registry.availability(provider_id).usable, provider_id)

    def test_unknown_provider_reports_unavailable_instead_of_crashing(self) -> None:
        registry = default_registry()
        availability = registry.availability("nature-writing")
        self.assertEqual(availability.status, "UNAVAILABLE")
        self.assertEqual(availability.reason, "PROVIDER_NOT_REGISTERED")
        self.assertFalse(availability.usable)
        self.assertIsNone(registry.resolve("nature-writing"))
        self.assertIsNone(registry.describe("nature-writing"))
        self.assertIsNone(registry.capability("nature-writing", "writing.polish"))
        self.assertEqual(registry.find("writing.polish"), ())

    def test_missing_or_unrelated_provider_directories_are_not_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty = root / "empty"
            empty.mkdir()
            unrelated = root / "unrelated"
            unrelated.mkdir()
            (unrelated / "readme.txt").write_text("no descriptor here\n", encoding="utf-8")
            registry = default_registry([root / "absent", empty, unrelated])
        self.assertEqual(registry.identifiers(), tuple(sorted(INTERNAL_PROVIDER_IDS)))

    def test_environment_defaults_to_no_provider_at_all(self) -> None:
        with mock.patch.dict(os.environ, {PROVIDER_DIRS_ENV: ""}):
            self.assertEqual(discover_descriptor_providers(), ())
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(PROVIDER_DIRS_ENV, None)
            self.assertEqual(discover_descriptor_providers(), ())

    def test_discovery_reads_every_entry_of_the_path_separated_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_descriptor(root / "writing", external_descriptor("nature-writing"))
            write_descriptor(
                root / "literature",
                external_descriptor("nature-literature", capabilities=["literature.search"]),
            )
            (root / "no-descriptor").mkdir()
            configured = os.pathsep.join(
                [
                    "",
                    str(root / "writing"),
                    str(root / "no-descriptor"),
                    str(root / "missing"),
                    str(root / "literature"),
                    "",
                ]
            )
            with mock.patch.dict(os.environ, {PROVIDER_DIRS_ENV: configured}):
                discovered = discover_descriptor_providers()
                registry = default_registry()
            self.assertEqual(
                [provider.describe().provider_id for provider in discovered],
                ["nature-writing", "nature-literature"],
            )
        self.assertIn("nature-writing", registry.identifiers())
        self.assertIn("nature-literature", registry.identifiers())
        for provider_id in INTERNAL_PROVIDER_IDS:
            self.assertTrue(registry.availability(provider_id).usable, provider_id)


class DescriptorParsingTests(ProviderLayerTestCase):
    def test_descriptor_directory_is_parsed_into_a_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(directory, external_descriptor())
            provider = DescriptorProvider.from_directory(directory)
            description = provider.describe()
            capability = provider.capability("writing.polish")
        self.assertEqual(description.provider_id, "nature-writing")
        self.assertEqual(description.kind, "external")
        self.assertEqual(description.version, "1")
        self.assertTrue(description.optional)
        self.assertEqual(description.capabilities, ("writing.polish",))
        self.assertEqual(description.source, str(directory))
        self.assertIn(description.kind, NON_AUTHORITATIVE_KINDS)
        self.assertTrue(description.non_authoritative)
        self.assertEqual(capability.name, "writing.polish")
        self.assertEqual(capability.version, "1")
        self.assertEqual(capability.produces, ("polished-draft",))
        self.assertTrue(capability.requires_human_review)

    def test_descriptor_provider_is_a_capability_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(directory, external_descriptor())
            provider = DescriptorProvider.from_directory(directory)
            registry = ProviderRegistry()
            description = registry.register(provider)
        self.assertEqual(description.provider_id, "nature-writing")
        self.assertEqual(registry.identifiers(), ("nature-writing",))
        self.assertIs(registry.resolve("nature-writing"), provider)

    def test_missing_descriptor_file_is_rejected_with_a_stable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "no-descriptor"
            directory.mkdir()
            self.assert_contract_error(
                "PROVIDER_DESCRIPTOR_MISSING",
                DescriptorProvider.from_directory,
                directory,
            )

    def test_missing_provider_id_is_rejected_with_a_stable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nameless"
            write_descriptor(directory, {"capabilities": ["writing.polish"]})
            self.assert_contract_error(
                "PROVIDER_ID_REQUIRED",
                DescriptorProvider.from_directory(directory).describe,
            )

    def test_empty_provider_id_is_rejected_with_a_stable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "empty-id"
            write_descriptor(directory, {"provider_id": "", "capabilities": ["writing.polish"]})
            self.assert_contract_error(
                "PROVIDER_ID_REQUIRED",
                DescriptorProvider.from_directory(directory).describe,
            )

    def test_non_array_capabilities_are_rejected_with_a_stable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "bad-capabilities"
            write_descriptor(directory, {"provider_id": "nature-writing", "capabilities": "writing.polish"})
            message = self.assert_contract_error(
                "PROVIDER_CAPABILITIES_REQUIRED",
                DescriptorProvider.from_directory(directory).describe,
            )
        self.assertIn("nature-writing", message)

    def test_non_string_capability_entries_are_rejected_with_a_stable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "bad-entry"
            write_descriptor(directory, {"provider_id": "nature-writing", "capabilities": [1]})
            self.assert_contract_error(
                "PROVIDER_CAPABILITIES_REQUIRED",
                DescriptorProvider.from_directory(directory).describe,
            )

    def test_descriptor_that_is_not_a_json_object_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "not-an-object"
            write_descriptor(directory, ["nature-writing"])
            self.assert_contract_error(
                "PROVIDER_DESCRIPTOR_NOT_OBJECT",
                DescriptorProvider.from_directory,
                directory,
            )

    def test_descriptor_that_is_not_json_is_rejected_without_partial_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "broken-json"
            write_descriptor(directory, "{ not json")
            with self.assertRaises(json.JSONDecodeError):
                DescriptorProvider.from_directory(directory)

    def test_malformed_configured_descriptor_fails_loudly(self) -> None:
        """A broken descriptor must never be dropped in silence."""

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-broken"
            write_descriptor(directory, {"provider_id": "nature-broken", "capabilities": "nope"})
            with mock.patch.dict(os.environ, {PROVIDER_DIRS_ENV: str(directory)}):
                self.assert_contract_error("PROVIDER_CAPABILITIES_REQUIRED", default_registry)


class AvailabilitySemanticsTests(ProviderLayerTestCase):
    def test_declared_entrypoint_that_is_missing_yields_partial(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(
                directory,
                external_descriptor(entrypoint="scripts/polish.py"),
            )
            availability = DescriptorProvider.from_directory(directory).availability()
        self.assertEqual(availability.provider_id, "nature-writing")
        self.assertEqual(availability.status, "PARTIAL")
        self.assertEqual(availability.reason, "PROVIDER_ENTRYPOINT_MISSING")
        self.assertNotEqual(availability.missing, ())
        self.assertEqual(availability.missing, ("scripts/polish.py",))
        self.assertTrue(availability.usable)

    def test_absent_entrypoint_yields_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(directory, external_descriptor())
            availability = DescriptorProvider.from_directory(directory).availability()
        self.assertEqual(availability.status, "AVAILABLE")
        self.assertEqual(availability.reason, "")
        self.assertEqual(availability.missing, ())
        self.assertTrue(availability.usable)

    def test_present_entrypoint_yields_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(
                directory,
                external_descriptor(entrypoint="scripts/polish.py"),
            )
            script = directory / "scripts" / "polish.py"
            script.parent.mkdir(parents=True)
            script.write_text("# external provider entrypoint\n", encoding="utf-8")
            availability = DescriptorProvider.from_directory(directory).availability()
        self.assertEqual(availability.status, "AVAILABLE")
        self.assertEqual(availability.missing, ())
        self.assertTrue(availability.usable)

    def test_unknown_status_is_rejected_with_a_stable_code(self) -> None:
        message = self.assert_contract_error(
            "UNKNOWN_PROVIDER_STATUS",
            ProviderAvailability,
            provider_id="nature-writing",
            status="PROBABLY_FINE",
        )
        self.assertIn("PROBABLY_FINE", message)

    def test_status_vocabulary_and_usable_set_are_pinned(self) -> None:
        self.assertEqual(
            set(PROVIDER_STATUS),
            {
                "AVAILABLE",
                "PARTIAL",
                "UNAVAILABLE",
                "CONFLICT",
                "NEEDS_HUMAN",
                "INVALID_EVIDENCE",
            },
        )
        for status in PROVIDER_STATUS:
            availability = ProviderAvailability(provider_id="nature-writing", status=status)
            self.assertEqual(
                availability.usable,
                status in USABLE_STATUSES,
                f"{status} usable flag",
            )

    def test_registry_reports_unavailable_for_an_unregistered_provider(self) -> None:
        registry = ProviderRegistry()
        availability = registry.availability("nature-writing")
        self.assertEqual(availability.status, "UNAVAILABLE")
        self.assertEqual(availability.reason, "PROVIDER_NOT_REGISTERED")
        self.assertFalse(availability.usable)


class CapabilityLookupTests(ProviderLayerTestCase):
    def test_undeclared_capability_on_a_known_provider_returns_none(self) -> None:
        registry = default_registry()
        for provider_id in INTERNAL_PROVIDER_IDS:
            self.assertIsNone(registry.capability(provider_id, "does.not.exist"), provider_id)

    def test_capability_of_an_unknown_provider_returns_none(self) -> None:
        registry = default_registry()
        self.assertIsNone(registry.capability("nature-writing", "writing.polish"))

    def test_descriptor_provider_never_raises_for_an_unknown_capability(self) -> None:
        """Unknown names must be answerable, not fatal, even off the descriptor."""

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(directory, external_descriptor())
            provider = DescriptorProvider.from_directory(directory)
            unknown = provider.capability("literature.search")
        self.assertEqual(unknown.name, "literature.search")
        self.assertEqual(unknown.version, "1")
        self.assertEqual(unknown.description, "")

    def test_find_reverses_a_capability_name_to_provider_ids(self) -> None:
        registry = default_registry()
        self.assertEqual(registry.find("review.findings"), ("qimen-review",))
        self.assertEqual(registry.find("paper.content"), ("qimen-argument",))
        self.assertEqual(registry.find("does.not.exist"), ())
        self.assertEqual(registry.find("writing.polish"), ())

    def test_find_locates_a_discovered_external_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "nature-writing"
            write_descriptor(directory, external_descriptor())
            registry = default_registry([directory])
            self.assertEqual(registry.find("writing.polish"), ("nature-writing",))
            availability = registry.availability("nature-writing")
        self.assertTrue(availability.usable)

    def test_registration_without_a_provider_id_is_rejected(self) -> None:
        class NamelessProvider:
            def describe(self) -> ProviderDescription:
                return ProviderDescription(provider_id="", kind="internal", capabilities=())

            def availability(self) -> ProviderAvailability:
                return ProviderAvailability(provider_id="", status="AVAILABLE")

            def capability(self, name: str) -> None:
                return None

        registry = ProviderRegistry()
        self.assert_contract_error("PROVIDER_ID_REQUIRED", registry.register, NamelessProvider())
        self.assertEqual(registry.identifiers(), ())


if __name__ == "__main__":
    unittest.main()
