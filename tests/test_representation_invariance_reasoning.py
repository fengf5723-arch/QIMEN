"""Adversarial regressions abstracted from reviewer failure RF-001."""

from __future__ import annotations

import unittest

from src.cumcm_lab.reasoning import (
    PhysicalObjectLedger,
    PhysicalObjectLedgerEntry,
    RepresentationMap,
    audit_representation_invariance,
)


def entry(
    entity: str,
    representations: tuple[str, ...],
    preserved: tuple[str, ...],
) -> PhysicalObjectLedgerEntry:
    return PhysicalObjectLedgerEntry(
        physical_entity=entity,
        computational_representations=representations,
        identity_preserved_properties=preserved,
        properties_changed_by_transformation=("geometry",),
        source_evidence=("problem-source",),
        ambiguity=None,
        resolution="PRESERVE_IDENTITY",
    )


class RepresentationInvarianceReasoningTests(unittest.TestCase):
    def test_case_a_periodic_fragments_require_identity_connectivity(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("conductor-1", ("fragment-left", "fragment-right"), ("connectivity",)),
        ))
        mapping = RepresentationMap({
            "fragment-left": "conductor-1",
            "fragment-right": "conductor-1",
        })

        wrong = audit_representation_invariance(ledger, mapping, identity_edges=())
        correct = audit_representation_invariance(
            ledger,
            mapping,
            identity_edges=(("fragment-left", "fragment-right"),),
        )

        self.assertEqual("FAIL", wrong["identity_connectivity"].status)
        self.assertEqual("PASS", correct["identity_connectivity"].status)
        self.assertIn("ordinary geometric relation", wrong["identity_connectivity"].reason)

    def test_case_b_split_order_cannot_be_fully_satisfied_twice(self) -> None:
        ledger = PhysicalObjectLedger((
            entry(
                "order-17",
                ("order-17-period-1", "order-17-period-2"),
                ("order_fulfillment",),
            ),
        ))
        mapping = RepresentationMap({
            "order-17-period-1": "order-17",
            "order-17-period-2": "order-17",
        })
        result = audit_representation_invariance(
            ledger,
            mapping,
            counted_representations_by_property={
                "order_fulfillment": ("order-17-period-1", "order-17-period-2"),
            },
        )
        self.assertEqual("FAIL", result["single_accounting"].status)
        self.assertIn("order-17:order_fulfillment:2", result["single_accounting"].reason)

    def test_case_c_periodic_image_cannot_be_charged_twice(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("particle-4", ("particle-4", "particle-4-image"), ("cost",)),
        ))
        mapping = RepresentationMap(
            {"particle-4": "particle-4", "particle-4-image": "particle-4"},
            virtual_representations=frozenset({"particle-4-image"}),
        )
        result = audit_representation_invariance(
            ledger,
            mapping,
            counted_representations_by_property={
                "cost": ("particle-4", "particle-4-image"),
            },
        )
        self.assertEqual("FAIL", result["single_accounting"].status)
        self.assertEqual("PASS", result["virtual_copy_identity"].status)

    def test_mutation_identity_edge_removed_is_caught(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("wire", ("wire-a", "wire-b"), ("connectivity",)),
        ))
        mapping = RepresentationMap({"wire-a": "wire", "wire-b": "wire"})
        result = audit_representation_invariance(ledger, mapping, identity_edges=())
        self.assertEqual("FAIL", result["identity_connectivity"].status)

    def test_mutation_duplicate_cost_is_caught(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("machine", ("machine-t0", "machine-t1"), ("cost",)),
        ))
        mapping = RepresentationMap({"machine-t0": "machine", "machine-t1": "machine"})
        result = audit_representation_invariance(
            ledger,
            mapping,
            counted_representations_by_property={"cost": ("machine-t0", "machine-t1")},
        )
        self.assertEqual("FAIL", result["single_accounting"].status)

    def test_mutation_state_reset_is_caught(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("vehicle-2", ("vehicle-2-t0", "vehicle-2-t1"), ("state_continuity",)),
        ))
        mapping = RepresentationMap({
            "vehicle-2-t0": "vehicle-2",
            "vehicle-2-t1": "vehicle-2",
        })
        result = audit_representation_invariance(
            ledger,
            mapping,
            state_predecessors={"vehicle-2-t1": None},
        )
        self.assertEqual("FAIL", result["state_continuity"].status)

    def test_mutation_virtual_copy_as_new_entity_is_caught(self) -> None:
        ledger = PhysicalObjectLedger((
            entry("object-9", ("object-9", "object-9-image"), ("cost",)),
        ))
        mapping = RepresentationMap(
            {"object-9": "object-9", "object-9-image": "new-object-10"},
            virtual_representations=frozenset({"object-9-image"}),
        )
        result = audit_representation_invariance(ledger, mapping)
        self.assertEqual("FAIL", result["identity_mapping"].status)
        self.assertEqual("FAIL", result["virtual_copy_identity"].status)

    def test_unresolved_identity_remains_diagnostic_not_silently_merged(self) -> None:
        ledger = PhysicalObjectLedger((
            PhysicalObjectLedgerEntry(
                physical_entity="unknown-source",
                computational_representations=("piece-a", "piece-b"),
                identity_preserved_properties=("connectivity",),
                properties_changed_by_transformation=("geometry",),
                source_evidence=("ambiguous-statement",),
                ambiguity="the source does not say whether the pieces share identity",
                resolution="UNRESOLVED",
            ),
        ))
        mapping = RepresentationMap({"piece-a": "piece-a", "piece-b": "piece-b"})
        result = audit_representation_invariance(ledger, mapping)
        self.assertEqual("DIAGNOSTIC", result["identity_mapping"].status)


if __name__ == "__main__":
    unittest.main()
