"""Independent adversarial tests for the semantic-core integration boundary.

The fixtures in this module deliberately do not import the acceptance-gate
fixture or derive expected values from the implementation under test.
"""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unicodedata
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from src.cumcm_lab.paper_strategy.abstract_builder import (
    _verified_claim_texts,
    technical_abstract,
    write_abstracts,
)
from src.cumcm_lab.paper_strategy.claim_ledger import (
    read_claim_ledger,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from src.cumcm_lab.paper_strategy.config import (
    load_json_object,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
)
from src.cumcm_lab.paper_strategy.human_reasoning import assess_all_gates
from src.cumcm_lab.paper_strategy.h4_contracts import normalize_h4_payload
from src.cumcm_lab.paper_strategy.pipeline import prepare_paper
from src.cumcm_lab.paper_strategy.types import HumanEntry
from src.cumcm_lab.paper_strategy.validation import (
    all_question_reports_pass,
    paper_dependency_snapshot_hash,
)
from src.cumcm_lab.semantics import (
    ArtifactNode,
    DependencyEdge,
    DependencyGraph,
    IdentityEvidence,
    analyze_dependency_impact,
    bind_ambiguity_registry,
    bind_claim_ledger,
    bind_semantic_contract,
    build_conditional_freeze,
    compare_semantic_contracts,
    ledger_binding_hash,
    restore_fragment_identities,
    semantic_contract_hash,
    unresolved_freeze_blockers,
    validate_semantic_contract,
    verify_semantic_contract,
)
from src.cumcm_lab.workflows.artifacts import artifact_index_version, verify_artifact_index
from src.cumcm_lab.workflows.evidence import canonical_json_hash
from src.cumcm_lab.reporting.paper_renderer import render_prediction_fragments
from tests.paper_strategy_helpers import make_project
from tests.modeling_reasoning_helpers import install_reasoning_contract


def _digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _vehicle_contract() -> dict[str, object]:
    """An independent non-Huashu object-semantics fixture."""

    return {
        "schema_version": 1,
        "contract_id": "SC-VEHICLE-001",
        "problem_id": "TRAFFIC-SYNTHETIC",
        "scope": "Q1 vehicle counting and route connectivity",
        "object_levels": {
            "data_record": {
                "definition": "One independently acquired sensor record.",
                "identity_semantics": "A record is evidence, not automatically a vehicle.",
            },
            "physical_entity": {
                "definition": "One real vehicle.",
                "identity_semantics": "One vehicle can appear in several trajectory segments.",
            },
            "representation_fragment": {
                "definition": "One observed trajectory segment.",
                "identity_semantics": "Segments share identity only with authoritative evidence.",
            },
            "algorithm_node": {
                "definition": "One routing-graph node.",
                "identity_semantics": "A node represents one vehicle after identity restoration.",
            },
        },
        "mappings": [
            {
                "from_level": "data_record",
                "to_level": "representation_fragment",
                "cardinality": "one_to_one",
                "rule": "Each sensor record yields one observed segment.",
            },
            {
                "from_level": "representation_fragment",
                "to_level": "physical_entity",
                "cardinality": "many_to_one",
                "rule": "A signed transponder id may join segments into one vehicle.",
            },
            {
                "from_level": "physical_entity",
                "to_level": "algorithm_node",
                "cardinality": "one_to_one",
                "rule": "Create one quotient node for each vehicle.",
            },
        ],
        "identity_rules": [
            {
                "rule_id": "VEH-ID-1",
                "condition": "Segments have the same signed transponder id.",
                "consequence": "They represent one vehicle.",
                "evidence_refs": ["official:sensor-signature"],
            },
            {
                "rule_id": "VEH-ID-2",
                "condition": "Segments are merely spatially similar.",
                "consequence": "Do not merge without authoritative evidence.",
                "evidence_refs": [],
            },
        ],
        "boundary_semantics": {
            "physical_boundary": "Entry and exit gates remain distinct.",
            "representation_transform": "Occlusion may divide one trajectory into segments.",
            "prohibited_inferences": [
                "Similar locations do not prove vehicle identity.",
                "A graph node is not a sensor record.",
            ],
        },
        "algorithm_semantics": {
            "node_represents": "physical_entity",
            "identity_edge_policy": "Same-vehicle segments are joined unconditionally.",
            "relation_edge_policy": "Different vehicles need an observed interaction.",
        },
        "assumptions": [
            {
                "assumption_id": "VEH-A1",
                "statement": "Signed transponder ids are authoritative.",
                "rationale": "They originate from the official acquisition system.",
                "criticality": "P0",
                "sensitivity_requirement": "Reject missing and conflicting signatures.",
            },
            {
                "assumption_id": "VEH-A2",
                "statement": "Location similarity alone is heuristic.",
                "rationale": "Different vehicles can share a road segment.",
                "criticality": "HIGH",
                "sensitivity_requirement": "Keep similar unsigned records separate.",
            },
        ],
        "ambiguity_registry_ref": "semantics/ambiguities.json",
        "evidence_refs": ["official:sensor-signature", "official:record-schema"],
        "metadata": {
            "display_note": "Vehicle example",
            "documentation": "Synthetic red-team fixture",
        },
    }


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _question() -> dict[str, object]:
    return {
        "status": "validated",
        "source_experiment": "EXP-VEH-001",
        "selected_model": "identity-aware route graph",
        "metrics": {"connected": True},
    }


def _write_bound_ledger(root: Path, context: dict[str, object]) -> dict[str, object]:
    claim = {
        "claim_id": "Q1-C1", "question_id": "Q1", "section": "results",
        "claim_text": "The managed result is current.", "claim_type": "fact",
        "claim_strength": "measured", "source_experiment": "EXP-VEH-001",
        "source_table": None, "source_figure": None,
        "source_data": "outputs/results-manifest.json", "human_reasoning_entry": None,
        "citation_ids": [], "verification_status": "verified",
        "allowed_wording": "current result", "forbidden_wording": "universal truth",
    }
    ledger = bind_claim_ledger(
        {"schema_version": 1, "question_id": "Q1", "claims": [claim]},
        semantic_contract_hash=str(context["semantic_contract_hash"]),
        source_result_hash=str(context["result_hash"]),
        evidence_hashes=list(context["evidence_hashes"]),
        evidence={"experiment_completed": True},
    )
    _write_json(root / "paper" / "strategy" / "Q1-claim-ledger.json", ledger)
    return ledger


def _managed_project(root: Path) -> tuple[dict[str, object], dict[str, object]]:
    contract = bind_semantic_contract(_vehicle_contract())
    question = _question()
    result_id = "result:Q1@EXP-VEH-001"
    semantic_id = "semantic:SC-VEHICLE-001"
    result_hash = canonical_json_hash(question)
    evidence_path = root / "evidence" / "validation.txt"
    assumption_path = root / "semantics" / "assumption-veh-a1.txt"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    assumption_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text("validation", encoding="utf-8")
    assumption_path.write_text("assumption", encoding="utf-8")
    registry = bind_ambiguity_registry(
        {"schema_version": 1, "registry_id": "AR-VEH", "entries": []}
    )
    graph = DependencyGraph(
        [
            ArtifactNode(semantic_id, "SEMANTIC_CONTRACT", contract["contract_hash"], "FROZEN"),
            ArtifactNode(
                "evidence:validation", "EVIDENCE", _digest("validation"), "VERIFIED",
                "evidence/validation.txt",
            ),
            ArtifactNode(
                "assumption:VEH-A1", "ASSUMPTION", _digest("assumption"), "VERIFIED",
                "semantics/assumption-veh-a1.txt",
            ),
            ArtifactNode(result_id, "RESULT", result_hash, "FROZEN"),
        ],
        [
            DependencyEdge(semantic_id, result_id, "DERIVES_FROM"),
            DependencyEdge("evidence:validation", result_id, "VALIDATES"),
            DependencyEdge("assumption:VEH-A1", result_id, "CONSUMES"),
        ],
    )
    freeze = build_conditional_freeze(
        freeze_id="FREEZE-Q1-VEH",
        subject_artifact_id=result_id,
        subject_hash=result_hash,
        semantic_contract_hash=contract["contract_hash"],
        dependency_graph=graph,
        evidence_hashes={"validation": _digest("validation")},
        assumption_hashes={"VEH-A1": _digest("assumption")},
        ambiguity_registry=registry,
    )
    _write_json(root / "outputs" / "results-manifest.json", {"questions": {"Q1": question}})
    install_reasoning_contract(
        root,
        "Q1",
        "EXP-VEH-001",
        selected_model="identity-aware route graph",
    )
    _write_json(root / "semantics" / "semantic-contract.json", contract)
    _write_json(root / "semantics" / "ambiguities.json", registry)
    _write_json(root / "semantics" / "dependency-graph.json", graph.to_dict())
    _write_json(root / "semantics" / "conditional-freeze-Q1.json", freeze)
    return contract, question


class SemanticCoreIndependentRedTeam(unittest.TestCase):
    def test_a01_key_order_and_json_round_trip_are_stable(self) -> None:
        bound = bind_semantic_contract(_vehicle_contract())
        reversed_root = dict(reversed(list(bound.items())))
        round_trip = json.loads(json.dumps(reversed_root, ensure_ascii=False))
        self.assertEqual(semantic_contract_hash(bound), semantic_contract_hash(round_trip))

    def test_a02_set_like_list_reordering_is_semantically_stable(self) -> None:
        first = bind_semantic_contract(_vehicle_contract())
        second = copy.deepcopy(first)
        second.pop("contract_hash")
        second["mappings"].reverse()
        second["identity_rules"].reverse()
        second["assumptions"].reverse()
        second["boundary_semantics"]["prohibited_inferences"].reverse()
        second["evidence_refs"].reverse()
        second = bind_semantic_contract(second)
        self.assertEqual(first["contract_hash"], second["contract_hash"])
        self.assertEqual(compare_semantic_contracts(first, second).impact, "COMPATIBLE")

    def test_a03_explicit_empty_default_and_omission_match(self) -> None:
        omitted = _vehicle_contract()
        del omitted["identity_rules"][1]["evidence_refs"]
        explicit = copy.deepcopy(omitted)
        explicit["identity_rules"][1]["evidence_refs"] = []
        self.assertEqual(
            bind_semantic_contract(omitted)["contract_hash"],
            bind_semantic_contract(explicit)["contract_hash"],
        )

    def test_a04_null_and_omitted_nonmaterial_metadata_match(self) -> None:
        omitted = _vehicle_contract()
        del omitted["metadata"]
        explicit_null = copy.deepcopy(omitted)
        explicit_null["metadata"] = None
        validate_semantic_contract(explicit_null)
        self.assertEqual(semantic_contract_hash(omitted), semantic_contract_hash(explicit_null))

    def test_a05_unicode_normalization_and_outer_whitespace_are_stable(self) -> None:
        first = _vehicle_contract()
        first["object_levels"]["physical_entity"]["definition"] = "One véhicule."
        second = copy.deepcopy(first)
        second["object_levels"]["physical_entity"]["definition"] = (
            "  " + unicodedata.normalize("NFD", "One véhicule.") + "  "
        )
        self.assertEqual(
            bind_semantic_contract(first)["contract_hash"],
            bind_semantic_contract(second)["contract_hash"],
        )

    def test_a06_case_is_ignored_only_in_nonmaterial_metadata(self) -> None:
        first = bind_semantic_contract(_vehicle_contract())
        display_changed = copy.deepcopy(first)
        display_changed.pop("contract_hash")
        display_changed["metadata"]["display_note"] = "VEHICLE EXAMPLE"
        display_changed = bind_semantic_contract(display_changed)
        self.assertEqual(first["contract_hash"], display_changed["contract_hash"])
        identifier_changed = copy.deepcopy(first)
        identifier_changed.pop("contract_hash")
        identifier_changed["identity_rules"][0]["rule_id"] = "veh-id-1"
        identifier_changed = bind_semantic_contract(identifier_changed)
        self.assertNotEqual(first["contract_hash"], identifier_changed["contract_hash"])

    def test_a07_old_hash_cannot_survive_material_or_document_mutation(self) -> None:
        bound = bind_semantic_contract(_vehicle_contract())
        material_tamper = copy.deepcopy(bound)
        material_tamper["scope"] = "Q4 pricing"
        metadata_tamper = copy.deepcopy(bound)
        metadata_tamper["metadata"]["display_note"] = "edited without rebinding"
        for candidate in (material_tamper, metadata_tamper):
            with self.assertRaises(ValueError):
                verify_semantic_contract(candidate)

    def test_b01_every_hidden_material_mutation_changes_hash(self) -> None:
        baseline = bind_semantic_contract(_vehicle_contract())
        mutations = {
            "problem_id": lambda item: item.__setitem__("problem_id", "OTHER-PROBLEM"),
            "scope": lambda item: item.__setitem__("scope", "Q4 vehicle pricing"),
            "ambiguity_registry_ref": lambda item: item.__setitem__(
                "ambiguity_registry_ref", "semantics/other-ambiguities.json"
            ),
            "evidence_refs": lambda item: item.__setitem__("evidence_refs", ["heuristic:guess"]),
            "identity_authority": lambda item: item["identity_rules"][0].__setitem__(
                "evidence_refs", ["heuristic:guess"]
            ),
            "cardinality": lambda item: item["mappings"][1].__setitem__(
                "cardinality", "one_to_one"
            ),
            "boundary": lambda item: item["boundary_semantics"].__setitem__(
                "physical_boundary", "Entry and exit gates are the same gate."
            ),
            "counting": lambda item: item["algorithm_semantics"].__setitem__(
                "node_represents", "representation_fragment"
            ),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                changed = copy.deepcopy(baseline)
                changed.pop("contract_hash")
                mutate(changed)
                changed = bind_semantic_contract(changed)
                self.assertNotEqual(baseline["contract_hash"], changed["contract_hash"])
                self.assertEqual(compare_semantic_contracts(baseline, changed).impact, "AFFECTED")

    def test_b02_unknown_root_or_nested_material_fields_fail_closed(self) -> None:
        root_extra = _vehicle_contract()
        root_extra["cost_counting_semantics"] = "Charge once per physical entity."
        nested_extra = _vehicle_contract()
        nested_extra["algorithm_semantics"]["interaction_policy"] = "Contact at distance <= 1.8"
        for payload in (root_extra, nested_extra):
            with self.subTest(keys=sorted(payload)):
                with self.assertRaises(ValueError):
                    bind_semantic_contract(payload)

    def test_b03_runtime_does_not_accept_selected_schema_invalid_contracts(self) -> None:
        schema_path = Path(__file__).resolve().parents[1] / "schemas" / "semantic-contract.schema.json"
        validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
        invalid: list[dict[str, object]] = []
        bool_version = _vehicle_contract()
        bool_version["schema_version"] = True
        invalid.append(bool_version)
        duplicate_ref = _vehicle_contract()
        duplicate_ref["evidence_refs"].append(duplicate_ref["evidence_refs"][0])
        invalid.append(duplicate_ref)
        unknown = _vehicle_contract()
        unknown["algorithm_semantics"]["hidden_cost_policy"] = "charge per fragment"
        invalid.append(unknown)
        empty_ref = _vehicle_contract()
        empty_ref["identity_rules"][0]["evidence_refs"] = [""]
        invalid.append(empty_ref)
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertTrue(list(validator.iter_errors(payload)))
                with self.assertRaises(ValueError):
                    bind_semantic_contract(payload)
        valid_null_metadata = _vehicle_contract()
        valid_null_metadata["metadata"] = None
        self.assertEqual(list(validator.iter_errors(valid_null_metadata)), [])
        bind_semantic_contract(valid_null_metadata)

    def test_b04_invalid_unicode_is_rejected_before_hash_encoding(self) -> None:
        payload = _vehicle_contract()
        payload["scope"] = "bad-surrogate-\ud800"
        with self.assertRaisesRegex(ValueError, "Unicode surrogate"):
            bind_semantic_contract(payload)

    def test_c01_display_documentation_provenance_formatting_do_not_stale(self) -> None:
        first = bind_semantic_contract(_vehicle_contract())
        second = copy.deepcopy(first)
        second.pop("contract_hash")
        second["metadata"] = {
            "display_note": "DIFFERENT",
            "documentation": "Reformatted docs only",
            "provenance_note": "Moved by editor",
            "formatting": {"indent": 4, "key_order": "reverse"},
        }
        second = bind_semantic_contract(second)
        self.assertEqual(compare_semantic_contracts(first, second).impact, "COMPATIBLE")
        graph = DependencyGraph(
            [
                ArtifactNode("semantic:S", "SEMANTIC_CONTRACT", first["contract_hash"], "FROZEN"),
                ArtifactNode("result:R", "RESULT", _digest("r"), "FROZEN"),
            ],
            [DependencyEdge("semantic:S", "result:R", "DERIVES_FROM")],
        )
        report = analyze_dependency_impact(
            graph, changed_artifact_id="semantic:S", new_hash=second["contract_hash"]
        )
        self.assertEqual(report.stale_artifacts, ())

    def test_c02_nonmaterial_rebind_does_not_invalidate_managed_paper_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            contract, question = _managed_project(project)
            context = semantic_binding_context(project, "Q1", question)
            _write_bound_ledger(project, context)
            context_hash = paper_dependency_snapshot_hash(project, "Q1", question)
            _write_json(
                project / "analysis" / "Q1-paper-gates.json",
                {"passed": True, "semantic_binding_snapshot_hash": context_hash},
            )
            edited = copy.deepcopy(contract)
            edited.pop("contract_hash")
            edited.pop("document_hash")
            edited["metadata"]["display_note"] = "presentation-only edit"
            _write_json(project / "semantics" / "semantic-contract.json", bind_semantic_contract(edited))
            self.assertEqual(load_manifest_question(project, "Q1"), question)
            self.assertTrue(all_question_reports_pass(project, "paper-gates"))

    def test_d01_deep_branched_dependency_propagation_is_precise(self) -> None:
        node_specs = {
            "semantic:S": "FROZEN",
            "model:M": "VERIFIED",
            "experiment:A": "VERIFIED",
            "result:A": "FROZEN",
            "figure:A": "VERIFIED",
            "claim:A": "VERIFIED",
            "paper:P": "VERIFIED",
            "result:B": "FROZEN",
            "claim:B": "VERIFIED",
            "semantic:U": "FROZEN",
            "result:U": "FROZEN",
            "paper:U": "VERIFIED",
        }
        graph = DependencyGraph(
            [ArtifactNode(key, key.split(":", 1)[0].upper(), _digest(key), status)
             for key, status in node_specs.items()],
            [
                DependencyEdge("semantic:S", "model:M", "DERIVES_FROM"),
                DependencyEdge("model:M", "experiment:A", "DERIVES_FROM"),
                DependencyEdge("experiment:A", "result:A", "DERIVES_FROM"),
                DependencyEdge("result:A", "figure:A", "RENDERS"),
                DependencyEdge("figure:A", "claim:A", "BINDS_TO"),
                DependencyEdge("claim:A", "paper:P", "RENDERS"),
                DependencyEdge("experiment:A", "result:B", "DERIVES_FROM"),
                DependencyEdge("result:B", "claim:B", "BINDS_TO"),
                DependencyEdge("semantic:U", "result:U", "DERIVES_FROM"),
                DependencyEdge("result:U", "paper:U", "RENDERS"),
            ],
        )
        report = analyze_dependency_impact(
            graph, changed_artifact_id="semantic:S", new_hash=_digest("semantic:S:v2")
        )
        affected = {
            "semantic:S", "model:M", "experiment:A", "result:A", "figure:A",
            "claim:A", "paper:P", "result:B", "claim:B",
        }
        self.assertEqual(set(report.stale_artifacts), affected)
        for node_id in ("semantic:U", "result:U", "paper:U"):
            self.assertNotEqual(report.status_overlay[node_id], "STALE")

    def test_e01_unrelated_semantic_change_does_not_invalidate_result(self) -> None:
        graph = DependencyGraph(
            [
                ArtifactNode("semantic:A", "SEMANTIC", _digest("a"), "FROZEN"),
                ArtifactNode("model:B", "MODEL", _digest("b"), "VERIFIED"),
                ArtifactNode("input:C", "INPUT", _digest("c"), "VERIFIED"),
                ArtifactNode("result:R", "RESULT", _digest("r"), "FROZEN"),
                ArtifactNode("semantic:D", "SEMANTIC", _digest("d"), "FROZEN"),
            ],
            [
                DependencyEdge("semantic:A", "result:R", "DERIVES_FROM"),
                DependencyEdge("model:B", "result:R", "DERIVES_FROM"),
                DependencyEdge("input:C", "result:R", "CONSUMES"),
            ],
        )
        report = analyze_dependency_impact(
            graph, changed_artifact_id="semantic:D", new_hash=_digest("d-v2")
        )
        self.assertEqual(report.status_overlay["result:R"], "FROZEN")

    def test_f01_broken_graphs_and_duplicate_edges_are_rejected(self) -> None:
        nodes = [
            ArtifactNode("a", "A", _digest("a"), "VERIFIED"),
            ArtifactNode("b", "B", _digest("b"), "VERIFIED"),
        ]
        bad_edges = (
            [DependencyEdge("a", "b", "DERIVES_FROM"), DependencyEdge("b", "a", "DERIVES_FROM")],
            [DependencyEdge("a", "missing", "DERIVES_FROM")],
            [DependencyEdge("a", "b", "DERIVES_FROM"), DependencyEdge("a", "b", "DERIVES_FROM")],
        )
        for edges in bad_edges:
            with self.subTest(edges=edges):
                with self.assertRaises(ValueError):
                    DependencyGraph(nodes, edges)
        with self.assertRaises(ValueError):
            DependencyGraph([nodes[0], nodes[0]], [])

    def test_f02_graph_parser_rejects_type_coercion_and_unknown_fields(self) -> None:
        payload = {
            "schema_version": 1,
            "nodes": [
                {"artifact_id": "a", "artifact_type": "A", "content_hash": _digest("a"),
                 "status": "VERIFIED", "path": None}
            ],
            "edges": [],
        }
        wrong_bool = copy.deepcopy(payload)
        wrong_bool["nodes"].append(
            {"artifact_id": "b", "artifact_type": "B", "content_hash": _digest("b"),
             "status": "VERIFIED", "path": None}
        )
        wrong_bool["edges"].append(
            {"upstream": "a", "downstream": "b", "relation": "DERIVES_FROM", "required": "false"}
        )
        extra = copy.deepcopy(payload)
        extra["nodes"][0]["silent_override"] = True
        for candidate in (wrong_bool, extra):
            with self.assertRaises(ValueError):
                DependencyGraph.from_dict(candidate)

    def test_f03_unverified_compatibility_override_cannot_suppress_stale(self) -> None:
        graph = DependencyGraph(
            [
                ArtifactNode("semantic:S", "SEMANTIC", _digest("s"), "FROZEN"),
                ArtifactNode("result:R", "RESULT", _digest("r"), "FROZEN"),
            ],
            [DependencyEdge("semantic:S", "result:R", "DERIVES_FROM")],
        )
        with self.assertRaisesRegex(ValueError, "disabled"):
            analyze_dependency_impact(
                graph,
                changed_artifact_id="semantic:S",
                new_hash=_digest("s-v2"),
                explicitly_compatible=("result:R",),
            )

    def test_g01_managed_project_cannot_fall_back_when_bindings_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _write_json(project / "outputs" / "results-manifest.json", {"questions": {"Q1": _question()}})
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-VEH-001",
                selected_model="identity-aware route graph",
            )
            _write_json(project / "semantics" / "semantic-contract.json", bind_semantic_contract(_vehicle_contract()))
            with self.assertRaises(ValueError):
                load_manifest_question(project, "Q1")

    def test_g02_current_managed_result_is_consumable_but_semantic_mutation_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            contract, question = _managed_project(project)
            self.assertEqual(load_manifest_question(project, "Q1"), question)
            changed = copy.deepcopy(contract)
            changed.pop("contract_hash")
            changed["scope"] = "Q4 vehicle pricing"
            _write_json(project / "semantics" / "semantic-contract.json", bind_semantic_contract(changed))
            with self.assertRaises(ValueError):
                load_manifest_question(project, "Q1")

    def test_g03_stale_and_unbound_claims_cannot_supply_abstract_facts_when_managed(self) -> None:
        ledger = bind_claim_ledger({
            "schema_version": 1,
            "question_id": "Q1",
            "claims": [
                {"claim_text": "stale fact", "claim_type": "numerical_result",
                 "verification_status": "verified", "claim_id": "C-STALE"},
                {"claim_text": "current fact", "claim_type": "comparison",
                 "verification_status": "verified", "claim_id": "C-CURRENT"},
            ]
        }, semantic_contract_hash=_digest("semantic"), source_result_hash=_digest("result"),
           evidence_hashes=[_digest("evidence")], evidence={"experiment_completed": True})
        ledger["claims"][0]["binding_status"] = "STALE"
        ledger["claims"].append(
            {"claim_text": "unbound legacy fact", "claim_type": "numerical_result",
             "verification_status": "verified", "claim_id": "C-UNBOUND"}
        )
        ledger["binding_hash"] = ledger_binding_hash(ledger)
        self.assertEqual(_verified_claim_texts(ledger), [])
        self.assertEqual(
            _verified_claim_texts(ledger, managed_bindings_verified=True),
            ["current fact"],
        )
        self.assertEqual(
            _verified_claim_texts(
                ledger,
                allow_legacy_unbound=True,
                managed_bindings_verified=True,
            ),
            ["current fact", "unbound legacy fact"],
        )
        direct_text = technical_abstract(
            "Q1", {"selected_model": "route graph", "validation": []}, ledger
        )
        self.assertNotIn("stale fact", direct_text)
        self.assertNotIn("current fact", direct_text)
        self.assertNotIn("unbound legacy fact", direct_text)
        readiness = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=_digest("semantic"),
            current_source_result_hash=_digest("result"),
            current_evidence_hashes=[_digest("evidence")],
        )
        self.assertFalse(readiness["passed"])
        self.assertEqual(readiness["blocking_count"], 2)

    def test_g04_freeze_derives_blockers_from_registry_internally(self) -> None:
        registry = bind_ambiguity_registry(
            {
                "schema_version": 1,
                "registry_id": "AR-P0",
                "entries": [
                    {
                        "ambiguity_id": "AMB-OWNER",
                        "question": "Which vehicle owns the segment?",
                        "why_ambiguous": "The signed id is absent.",
                        "severity": "P0", "impact": "HIGH", "status": "OPEN",
                        "allowed_interpretations": ["vehicle-1", "vehicle-2"],
                        "resolution_rule": "Obtain the official signed id.",
                        "evidence_refs": [],
                        "affected_artifact_ids": ["claim:Q1:C-IDENTITY"],
                    }
                ],
            }
        )
        freeze = build_conditional_freeze(
            freeze_id="FREEZE-ATTACK",
            subject_artifact_id="result:Q1@EXP-VEH-001",
            subject_hash=_digest("result"),
            semantic_contract_hash=_digest("semantic"),
            dependency_graph=DependencyGraph(
                [
                    ArtifactNode("semantic:S", "SEMANTIC", _digest("semantic"), "FROZEN"),
                    ArtifactNode(
                        "result:Q1@EXP-VEH-001", "RESULT", _digest("result"), "FROZEN"
                    ),
                ],
                [DependencyEdge("semantic:S", "result:Q1@EXP-VEH-001", "DERIVES_FROM")],
            ),
            evidence_hashes={"validation": _digest("validation")},
            assumption_hashes={"A1": _digest("assumption")},
            ambiguity_registry=registry,
        )
        self.assertEqual(freeze["status"], "BLOCKED")
        self.assertEqual(freeze["ambiguity_blockers"], ["AMB-OWNER"])

    def test_g05_cached_pass_report_cannot_outlive_current_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            contract, question = _managed_project(project)
            context = semantic_binding_context(project, "Q1", question)
            _write_bound_ledger(project, context)
            _write_json(
                project / "analysis" / "Q1-paper-gates.json",
                {
                    "passed": True,
                    "semantic_binding_snapshot_hash": paper_dependency_snapshot_hash(
                        project, "Q1", question
                    ),
                },
            )
            self.assertTrue(all_question_reports_pass(project, "paper-gates"))
            changed = copy.deepcopy(contract)
            changed.pop("contract_hash")
            changed.pop("document_hash")
            changed["scope"] = "Q4 pricing"
            _write_json(project / "semantics" / "semantic-contract.json", bind_semantic_contract(changed))
            self.assertFalse(all_question_reports_pass(project, "paper-gates"))

    def test_g06_mutated_live_evidence_blocks_managed_result_consumption(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _managed_project(project)
            (project / "evidence" / "validation.txt").write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "STAL"):
                load_manifest_question(project, "Q1")

    def test_g07_real_paper_entry_binds_claims_before_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = make_project(Path(temporary))
            manifest = load_json_object(project / "outputs" / "results-manifest.json")
            question = manifest["questions"]["Q1"]
            contract = bind_semantic_contract(_vehicle_contract())
            registry = bind_ambiguity_registry(
                {"schema_version": 1, "registry_id": "AR-PAPER", "entries": []}
            )
            evidence_path = project / "analysis" / "validation.json"
            assumption_path = project / "semantics" / "assumption.txt"
            assumption_path.parent.mkdir(parents=True, exist_ok=True)
            assumption_path.write_text("paper-assumption", encoding="utf-8")
            evidence_hash = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
            assumption_hash = hashlib.sha256(assumption_path.read_bytes()).hexdigest()
            result_id = "result:Q1@EXP-Q1-001"
            semantic_id = "semantic:SC-VEHICLE-001"
            result_hash = canonical_json_hash(question)
            graph = DependencyGraph(
                [
                    ArtifactNode(semantic_id, "SEMANTIC", contract["contract_hash"], "FROZEN"),
                    ArtifactNode(
                        "evidence:paper", "EVIDENCE", evidence_hash, "VERIFIED",
                        "analysis/validation.json",
                    ),
                    ArtifactNode(
                        "assumption:paper", "ASSUMPTION", assumption_hash, "VERIFIED",
                        "semantics/assumption.txt",
                    ),
                    ArtifactNode(result_id, "RESULT", result_hash, "FROZEN"),
                ],
                [
                    DependencyEdge(semantic_id, result_id, "DERIVES_FROM"),
                    DependencyEdge("evidence:paper", result_id, "VALIDATES"),
                    DependencyEdge("assumption:paper", result_id, "CONSUMES"),
                ],
            )
            freeze = build_conditional_freeze(
                freeze_id="FREEZE-PAPER-Q1",
                subject_artifact_id=result_id,
                subject_hash=result_hash,
                semantic_contract_hash=contract["contract_hash"],
                dependency_graph=graph,
                evidence_hashes={"validation": evidence_hash},
                assumption_hashes={"A1": assumption_hash},
                ambiguity_registry=registry,
            )
            _write_json(project / "semantics" / "semantic-contract.json", contract)
            _write_json(project / "semantics" / "ambiguities.json", registry)
            _write_json(project / "semantics" / "dependency-graph.json", graph.to_dict())
            _write_json(project / "semantics" / "conditional-freeze-Q1.json", freeze)
            prepare_paper(project=project, question_id="Q1", mode="learning")
            ledger = read_claim_ledger(project, "Q1")
            self.assertTrue(ledger["claims"])
            self.assertTrue(all(item.get("binding_status") == "CURRENT" for item in ledger["claims"]))
            ledger_schema = json.loads(
                (Path(__file__).resolve().parents[1] / "schemas" / "claim-ledger.schema.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(list(Draft202012Validator(ledger_schema).iter_errors(ledger)), [])
            gate = load_json_object(project / "analysis" / "Q1-paper-gates.json")
            self.assertTrue(gate["checks"]["dependency_freshness"])

    def test_g08_claim_text_or_membership_tamper_invalidates_managed_ledger(self) -> None:
        ledger = {
            "schema_version": 1,
            "question_id": "Q1",
            "claims": [
                {
                    "claim_id": "Q1-C1",
                    "claim_text": "Observed route A is connected.",
                    "claim_type": "fact",
                    "source_experiment": "EXP-1",
                },
                {
                    "claim_id": "Q1-C2",
                    "claim_text": "The conclusion is conditional on signed identities.",
                    "claim_type": "limitation",
                    "source_experiment": "EXP-1",
                },
            ],
        }
        semantic_hash = _digest("semantic")
        result_hash = _digest("result")
        bound = bind_claim_ledger(
            ledger,
            semantic_contract_hash=semantic_hash,
            source_result_hash=result_hash,
            evidence_hashes=[_digest("evidence")],
            evidence={"experiment_completed": True},
        )
        self.assertTrue(
            semantic_binding_readiness(
                bound,
                semantic_gate_enabled=True,
                current_semantic_contract_hash=semantic_hash,
                current_source_result_hash=result_hash,
                current_evidence_hashes=[_digest("evidence")],
            )["passed"]
        )
        text_tamper = copy.deepcopy(bound)
        text_tamper["claims"][0]["claim_text"] = "Route A is universally connected."
        membership_tamper = copy.deepcopy(bound)
        membership_tamper["claims"].pop()
        for tampered in (text_tamper, membership_tamper):
            with self.subTest(claim_count=len(tampered["claims"])):
                readiness = semantic_binding_readiness(
                    tampered,
                    semantic_gate_enabled=True,
                    current_semantic_contract_hash=semantic_hash,
                    current_source_result_hash=result_hash,
                    current_evidence_hashes=[_digest("evidence")],
                )
                self.assertFalse(readiness["passed"])

    def test_g09_cached_paper_gate_cannot_outlive_claim_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _, question = _managed_project(project)
            context = semantic_binding_context(project, "Q1", question)
            ledger = _write_bound_ledger(project, context)
            _write_json(
                project / "analysis" / "Q1-paper-gates.json",
                {
                    "passed": True,
                    "semantic_binding_snapshot_hash": paper_dependency_snapshot_hash(
                        project, "Q1", question, ledger
                    ),
                },
            )
            self.assertTrue(all_question_reports_pass(project, "paper-gates"))
            ledger["claims"][0]["claim_text"] = "Tampered universal conclusion."
            _write_json(project / "paper" / "strategy" / "Q1-claim-ledger.json", ledger)
            self.assertFalse(all_question_reports_pass(project, "paper-gates"))

    def test_g10_managed_opt_in_survives_semantics_directory_loss(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _, question = _managed_project(project)
            self.assertEqual(load_manifest_question(project, "Q1"), question)
            self.assertTrue((project / "state" / "semantic-gate.json").is_file())
            (project / "semantics").rename(project / "semantics-removed")
            self.assertTrue(semantic_gate_enabled(project))
            with self.assertRaisesRegex(ValueError, "lacks required artifacts"):
                load_manifest_question(project, "Q1")

    def test_g11_ambiguity_on_required_model_ancestor_blocks_result(self) -> None:
        result_id = "result:Q1@EXP-VEH-001"
        graph = DependencyGraph(
            [
                ArtifactNode("semantic:SC", "SEMANTIC", _digest("semantic"), "FROZEN"),
                ArtifactNode("model:Q1-core", "MODEL", _digest("model"), "VERIFIED"),
                ArtifactNode("experiment:EXP-VEH-001", "EXPERIMENT", _digest("exp"), "VERIFIED"),
                ArtifactNode(result_id, "RESULT", _digest("result"), "FROZEN"),
            ],
            [
                DependencyEdge("semantic:SC", "model:Q1-core", "DERIVES_FROM"),
                DependencyEdge("model:Q1-core", "experiment:EXP-VEH-001", "CONSUMES"),
                DependencyEdge("experiment:EXP-VEH-001", result_id, "DERIVES_FROM"),
            ],
        )
        registry = bind_ambiguity_registry({
            "schema_version": 1,
            "registry_id": "AR-MODEL-SCOPE",
            "entries": [{
                "ambiguity_id": "AMB-MODEL-IDENTITY",
                "question": "Which identity model is authoritative?",
                "why_ambiguous": "The model has two answer-changing identity policies.",
                "severity": "P0", "impact": "HIGH", "status": "OPEN",
                "allowed_interpretations": ["record identity", "entity identity"],
                "resolution_rule": "Resolve from authoritative source semantics.",
                "evidence_refs": [],
                "affected_artifact_ids": ["model:Q1-core"],
            }],
        })
        freeze = build_conditional_freeze(
            freeze_id="FREEZE-MODEL-SCOPE",
            subject_artifact_id=result_id,
            subject_hash=_digest("result"),
            semantic_contract_hash=_digest("semantic"),
            dependency_graph=graph,
            evidence_hashes={"validation": _digest("validation")},
            assumption_hashes={},
            ambiguity_registry=registry,
        )
        self.assertEqual(freeze["status"], "BLOCKED")
        self.assertEqual(freeze["ambiguity_blockers"], ["AMB-MODEL-IDENTITY"])

    def test_g12_claim_evidence_freshness_is_recomputed(self) -> None:
        semantic_hash = _digest("semantic")
        result_hash = _digest("result")
        old_evidence = _digest("evidence-v1")
        ledger = bind_claim_ledger(
            {"schema_version": 1, "question_id": "Q1", "claims": [{
                "claim_id": "Q1-C1", "claim_text": "Current route result."
            }]},
            semantic_contract_hash=semantic_hash,
            source_result_hash=result_hash,
            evidence_hashes=[old_evidence],
            evidence={"experiment_completed": True},
        )
        current = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=semantic_hash,
            current_source_result_hash=result_hash,
            current_evidence_hashes=[old_evidence],
        )
        superseded = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=semantic_hash,
            current_source_result_hash=result_hash,
            current_evidence_hashes=[_digest("evidence-v2")],
        )
        self.assertTrue(current["passed"])
        self.assertFalse(superseded["passed"])
        self.assertEqual(superseded["binding_mismatch_count"], 1)

    def test_g13_binding_status_relabel_breaks_ledger_integrity(self) -> None:
        semantic_hash = _digest("semantic")
        result_hash = _digest("result")
        evidence_hash = _digest("evidence")
        ledger = bind_claim_ledger(
            {"schema_version": 1, "question_id": "Q1", "claims": [{
                "claim_id": "Q1-C1", "claim_text": "Conditional claim."
            }]},
            semantic_contract_hash=semantic_hash,
            source_result_hash=result_hash,
            evidence_hashes=[evidence_hash],
            evidence={"experiment_completed": True},
        )
        ledger["claims"][0]["binding_status"] = "STALE"
        ledger["binding_hash"] = ledger_binding_hash(ledger)
        ledger["claims"][0]["binding_status"] = "CURRENT"
        readiness = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=semantic_hash,
            current_source_result_hash=result_hash,
            current_evidence_hashes=[evidence_hash],
        )
        self.assertFalse(readiness["passed"])
        self.assertEqual(readiness["ledger_binding_mismatch_count"], 1)

    def test_g14_unverified_dependency_or_empty_evidence_cannot_freeze(self) -> None:
        result_id = "result:Q1@EXP-UNVERIFIED"
        graph = DependencyGraph(
            [
                ArtifactNode("semantic:SC", "SEMANTIC", _digest("semantic"), "IMPLEMENTED"),
                ArtifactNode(result_id, "RESULT", _digest("result"), "IMPLEMENTED"),
            ],
            [DependencyEdge("semantic:SC", result_id, "DERIVES_FROM")],
        )
        registry = bind_ambiguity_registry(
            {"schema_version": 1, "registry_id": "AR-EMPTY", "entries": []}
        )
        freeze = build_conditional_freeze(
            freeze_id="FREEZE-UNVERIFIED",
            subject_artifact_id=result_id,
            subject_hash=_digest("result"),
            semantic_contract_hash=_digest("semantic"),
            dependency_graph=graph,
            evidence_hashes={"validation": _digest("validation")},
            assumption_hashes={},
            ambiguity_registry=registry,
        )
        self.assertEqual(freeze["status"], "BLOCKED")
        self.assertTrue(all(
            reason.startswith("UNVERIFIED_REQUIRED_DEPENDENCY:")
            for reason in freeze["blocking_reasons"]
        ))
        with self.assertRaisesRegex(ValueError, "at least one evidence"):
            build_conditional_freeze(
                freeze_id="FREEZE-NO-EVIDENCE",
                subject_artifact_id=result_id,
                subject_hash=_digest("result"),
                semantic_contract_hash=_digest("semantic"),
                dependency_graph=graph,
                evidence_hashes={},
                assumption_hashes={},
                ambiguity_registry=registry,
            )
        pathless_graph = DependencyGraph(
            [
                ArtifactNode("semantic:SC", "SEMANTIC", _digest("semantic"), "FROZEN"),
                ArtifactNode("model:pathless", "MODEL", _digest("model"), "VERIFIED"),
                ArtifactNode(result_id, "RESULT", _digest("result"), "FROZEN"),
            ],
            [
                DependencyEdge("semantic:SC", "model:pathless", "DERIVES_FROM"),
                DependencyEdge("model:pathless", result_id, "CONSUMES"),
            ],
        )
        pathless = build_conditional_freeze(
            freeze_id="FREEZE-PATHLESS",
            subject_artifact_id=result_id,
            subject_hash=_digest("result"),
            semantic_contract_hash=_digest("semantic"),
            dependency_graph=pathless_graph,
            evidence_hashes={"validation": _digest("validation")},
            assumption_hashes={},
            ambiguity_registry=registry,
        )
        self.assertEqual(pathless["status"], "BLOCKED")
        self.assertIn(
            "UNVERIFIABLE_REQUIRED_DEPENDENCY:model:pathless",
            pathless["blocking_reasons"],
        )
        type_spoof = DependencyGraph(
            [
                ArtifactNode(
                    "model:spoofed", "SEMANTIC", _digest("semantic"), "FROZEN"
                ),
                ArtifactNode(result_id, "RESULT", _digest("result"), "FROZEN"),
            ],
            [DependencyEdge("model:spoofed", result_id, "DERIVES_FROM")],
        )
        with self.assertRaisesRegex(ValueError, "hash-bound semantic"):
            build_conditional_freeze(
                freeze_id="FREEZE-TYPE-SPOOF",
                subject_artifact_id=result_id,
                subject_hash=_digest("result"),
                semantic_contract_hash=_digest("semantic"),
                dependency_graph=type_spoof,
                evidence_hashes={"validation": _digest("validation")},
                assumption_hashes={},
                ambiguity_registry=registry,
            )

    def test_g15_reporting_renderer_cannot_bypass_stale_result_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            contract, _ = _managed_project(project)
            load_manifest_question(project, "Q1")
            changed = copy.deepcopy(contract)
            changed.pop("contract_hash")
            changed.pop("document_hash")
            changed["scope"] = "answer-changing fleet-wide scope"
            _write_json(
                project / "semantics" / "semantic-contract.json",
                bind_semantic_contract(changed),
            )
            with self.assertRaisesRegex(ValueError, "STALE"):
                render_prediction_fragments(
                    manifest_path=project / "outputs" / "results-manifest.json",
                    question_id="Q1",
                    output_directory=project / "paper" / "fragments",
                    review_directory=project / "review",
                )

    def test_g16_abstract_writer_recomputes_managed_ledger_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _, question = _managed_project(project)
            load_manifest_question(project, "Q1")
            fake_current = {
                "schema_version": 1,
                "question_id": "Q1",
                "claims": [{
                    "claim_id": "Q1-FAKE",
                    "claim_text": "Unbound fake current fact.",
                    "claim_type": "numerical_result",
                    "verification_status": "verified",
                    "binding_status": "CURRENT",
                }],
            }
            with self.assertRaisesRegex(ValueError, "not currently consumable"):
                write_abstracts(project, "Q1", question, fake_current)
            context = semantic_binding_context(project, "Q1", question)
            old_bound_ledger = _write_bound_ledger(project, context)
            changed_question = copy.deepcopy(question)
            changed_question["metrics"] = {"connected": False}
            _write_json(
                project / "outputs" / "results-manifest.json",
                {"questions": {"Q1": changed_question}},
            )
            with self.assertRaisesRegex(ValueError, "STALE|differs"):
                write_abstracts(
                    project, "Q1", question, old_bound_ledger
                )

    def test_h01_ambiguity_blocking_is_subject_scoped(self) -> None:
        registry = bind_ambiguity_registry(
            {
                "schema_version": 1,
                "registry_id": "AR-SCOPED",
                "entries": [
                    {
                        "ambiguity_id": "AMB-A",
                        "question": "Q1 identity?",
                        "why_ambiguous": "Missing signed id.",
                        "severity": "P0", "impact": "HIGH", "status": "OPEN",
                        "allowed_interpretations": ["same", "different"],
                        "resolution_rule": "Obtain source evidence.", "evidence_refs": [],
                        "affected_artifact_ids": ["result:Q1@EXP-VEH-001"],
                    },
                    {
                        "ambiguity_id": "AMB-B",
                        "question": "Q4 cost?",
                        "why_ambiguous": "Tariff missing.",
                        "severity": "P0", "impact": "HIGH", "status": "OPEN",
                        "allowed_interpretations": ["low", "high"],
                        "resolution_rule": "Obtain tariff.", "evidence_refs": [],
                        "affected_artifact_ids": ["result:Q4@EXP-VEH-004"],
                    },
                ],
            }
        )
        self.assertEqual(
            unresolved_freeze_blockers(registry, subject_artifact_id="result:Q1@EXP-VEH-001"),
            ("AMB-A",),
        )
        self.assertEqual(
            unresolved_freeze_blockers(registry, subject_artifact_id="result:Q4@EXP-VEH-004"),
            ("AMB-B",),
        )

    def test_i01_low_authority_cannot_override_official_identity(self) -> None:
        official = IdentityEvidence(
            "OFFICIAL", ("segment-1", "segment-2"), "vehicle-7",
            "EXPLICIT_SOURCE_ID", "HIGH", True,
        )
        heuristic = IdentityEvidence(
            "HEURISTIC", ("segment-1", "segment-2"), "vehicle-guessed",
            "GEOMETRIC_SIMILARITY", "HIGH", True,
        )
        resolution = restore_fragment_identities(
            ("segment-1", "segment-2"), (official, heuristic)
        )
        self.assertEqual(set(resolution.fragment_to_entity.values()), {"vehicle-7"})
        self.assertEqual(resolution.applied_evidence, ("OFFICIAL",))
        self.assertEqual(resolution.rejected_evidence, ("HEURISTIC",))

    def test_i02_string_boolean_cannot_authorize_identity_merge(self) -> None:
        with self.assertRaisesRegex(ValueError, "boolean"):
            IdentityEvidence(
                "FAKE-UNIQUE", ("segment-1", "segment-2"), "vehicle-7",
                "EXPLICIT_SOURCE_ID", "HIGH", "false",  # type: ignore[arg-type]
            )

    def test_i03_conflicting_official_identities_fail_closed(self) -> None:
        first = IdentityEvidence(
            "OFFICIAL-A", ("segment-1",), "vehicle-7",
            "EXPLICIT_SOURCE_ID", "HIGH", True,
        )
        second = IdentityEvidence(
            "OFFICIAL-B", ("segment-1",), "vehicle-8",
            "VERIFIED_RECONSTRUCTION", "HIGH", True,
        )
        with self.assertRaisesRegex(ValueError, "conflicting authoritative identity"):
            restore_fragment_identities(("segment-1",), (first, second))

    def test_j01_vehicle_segments_use_generic_identity_api(self) -> None:
        contract = bind_semantic_contract(_vehicle_contract())
        self.assertEqual(contract["algorithm_semantics"]["node_represents"], "physical_entity")
        signed = IdentityEvidence(
            "SIGNED-TAG", ("trajectory-a", "trajectory-b"), "vehicle-42",
            "VERIFIED_RECONSTRUCTION", "HIGH", True,
        )
        similar_other_record = IdentityEvidence(
            "NEARBY", ("trajectory-b", "trajectory-c"), "vehicle-42",
            "GEOMETRIC_SIMILARITY", "HIGH", True,
        )
        resolution = restore_fragment_identities(
            ("trajectory-a", "trajectory-b", "trajectory-c"),
            (signed, similar_other_record),
        )
        self.assertEqual(resolution.fragment_to_entity["trajectory-a"], "vehicle-42")
        self.assertEqual(resolution.fragment_to_entity["trajectory-b"], "vehicle-42")
        self.assertNotEqual(resolution.fragment_to_entity["trajectory-c"], "vehicle-42")
        self.assertEqual(len(set(resolution.fragment_to_entity.values())), 2)

    def test_k01_real_legacy_h1_h6_ledger_and_artifact_index_remain_read_only(self) -> None:
        project = Path(__file__).resolve().parents[1] / "work" / "real-problem-v0.7.0-2025-A"
        ledger_path = project / "paper" / "strategy" / "Q1-claim-ledger.json"
        if not ledger_path.is_file():
            self.skipTest("PRIVATE_FIXTURE_NOT_INSTALLED: real-problem-v0.7.0-2025-A is not in the public bundle")
        index_path = project / "experiments" / "runs" / "EXP-Q1-003" / "artifact-index.json"
        watched = [
            ledger_path,
            index_path,
            project / "human" / "innovations" / "H5-decision.yaml",
            *(project / "human" / folder / "Q1.yaml" for folder in (
                "problem-understanding", "assumptions", "model-choices",
                "result-interpretations", "final-conclusions",
            )),
        ]
        existing = [path for path in watched if path.is_file()]
        before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in existing}
        ledger = load_json_object(ledger_path)
        self.assertEqual(validate_claim_ledger(ledger), [])
        self.assertTrue(semantic_binding_readiness(ledger, semantic_gate_enabled=False)["passed"])
        self.assertFalse(semantic_gate_enabled(project))
        assessments = assess_all_gates(project, "Q1")
        self.assertTrue(all(item.completed for item in assessments.values()))
        index = load_json_object(index_path)
        self.assertEqual(artifact_index_version(index), 2)
        self.assertEqual(verify_artifact_index(project, index), [])
        after = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in existing}
        self.assertEqual(before, after)

    def test_k02_string_false_cannot_close_a_human_gate(self) -> None:
        payload = {
            "entry_id": "Q1-H1-01", "question_id": "Q1", "section": "H1",
            "prompt": "What is the task?", "author_response": "Human response",
            "source": "human", "created_at": "2026-01-01T00:00:00Z",
            "modified_at": "2026-01-01T00:00:00Z", "confirmed": "false",
            "used_in_paper": False,
        }
        with self.assertRaisesRegex(ValueError, "must be booleans"):
            HumanEntry.from_dict(payload)

    def test_k03_versioned_h4_response_tamper_cannot_reuse_old_hash(self) -> None:
        project = Path(__file__).resolve().parents[1] / "work" / "real-problem-v0.7.0-2025-A"
        payload_path = project / "human" / "result-interpretations" / "Q1.yaml"
        if not payload_path.is_file():
            self.skipTest("PRIVATE_FIXTURE_NOT_INSTALLED: real-problem-v0.7.0-2025-A is not in the public bundle")
        payload = load_json_object(payload_path)
        entries = [HumanEntry.from_dict(item) for item in payload["entries"]]
        self.assertTrue(
            normalize_h4_payload(
                payload, entries, legacy_prompts=(entries[0].prompt,)
            ).completed
        )
        tampered = copy.deepcopy(payload)
        tampered["entries"][0]["author_response"] += " forged causal upgrade"
        tampered_entries = [HumanEntry.from_dict(item) for item in tampered["entries"]]
        view = normalize_h4_payload(
            tampered, tampered_entries, legacy_prompts=(tampered_entries[0].prompt,)
        )
        self.assertFalse(view.completed)
        self.assertTrue(any("SHA-256 mismatch" in item for item in view.errors))


if __name__ == "__main__":
    unittest.main()
