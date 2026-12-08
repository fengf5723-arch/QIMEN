"""End-to-end acceptance gate for the semantic core; no Q2-Q4 computation."""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.paper_strategy.claim_ledger import (
    semantic_binding_readiness,
    validate_claim_ledger,
)
from src.cumcm_lab.paper_strategy.types import HumanEntry
from src.cumcm_lab.paper_strategy.validation import REQUIRED_H_GATES
from src.cumcm_lab.semantics import (
    ArtifactNode,
    DependencyEdge,
    DependencyGraph,
    IdentityEvidence,
    analyze_dependency_impact,
    bind_ambiguity_registry,
    bind_semantic_contract,
    build_conditional_freeze,
    compare_semantic_contracts,
    identity_edges,
    identity_mapping_violations,
    reachable,
    restore_fragment_identities,
    semantic_contract_hash,
    semantic_document_hash,
    unresolved_freeze_blockers,
    verify_semantic_contract,
)
from src.cumcm_lab.workflows.artifacts import artifact_index_version, verify_artifact_index
from src.cumcm_lab.workflows.failures import (
    ExecutionProfile,
    FailureContext,
    FailureDisposition,
    FailureImpact,
    FailureOrigin,
    classify_failure,
)


def digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def semantic_contract(*, metadata_note: str = "baseline") -> dict[str, object]:
    return {
        "schema_version": 1,
        "contract_id": "SC-GATE-001",
        "problem_id": "SYNTHETIC-SEMANTIC-GATE",
        "scope": "End-to-end semantic core gate",
        "object_levels": {
            "data_record": {
                "definition": "One source row.",
                "identity_semantics": "Record identity only.",
            },
            "physical_entity": {
                "definition": "One real object.",
                "identity_semantics": "May have multiple fragments.",
            },
            "representation_fragment": {
                "definition": "One represented piece.",
                "identity_semantics": "Many pieces may share one entity.",
            },
            "algorithm_node": {
                "definition": "One graph node.",
                "identity_semantics": "Represents one physical entity.",
            },
        },
        "mappings": [
            {
                "from_level": "data_record",
                "to_level": "representation_fragment",
                "cardinality": "one_to_one",
                "rule": "Each row represents one fragment.",
            },
            {
                "from_level": "representation_fragment",
                "to_level": "physical_entity",
                "cardinality": "many_to_one",
                "rule": "Authoritative identity evidence groups fragments.",
            },
            {
                "from_level": "physical_entity",
                "to_level": "algorithm_node",
                "cardinality": "one_to_one",
                "rule": "Create one quotient node per entity.",
            },
        ],
        "identity_rules": [
            {
                "rule_id": "ID-001",
                "condition": "Fragments share authoritative identity evidence.",
                "consequence": "Create a mandatory identity relation.",
                "evidence_refs": ["synthetic-evidence"],
            }
        ],
        "boundary_semantics": {
            "physical_boundary": "Opposite electrodes are distinct.",
            "representation_transform": "Boundary translation may split one entity into fragments.",
            "prohibited_inferences": ["No global torus merge for different entities."],
        },
        "algorithm_semantics": {
            "node_represents": "physical_entity",
            "identity_edge_policy": "Same-entity fragments connect unconditionally.",
            "relation_edge_policy": "Different entities require a physical relation.",
        },
        "assumptions": [
            {
                "assumption_id": "A-001",
                "statement": "Only authoritative identity evidence merges fragments.",
                "rationale": "Geometry alone does not establish object identity.",
                "criticality": "P0",
                "sensitivity_requirement": "Test identity-present and identity-absent cases.",
            }
        ],
        "ambiguity_registry_ref": "semantics/ambiguities.json",
        "evidence_refs": ["synthetic-evidence"],
        "metadata": {"display_note": metadata_note},
    }


def dependency_chain(contract_hash: str) -> DependencyGraph:
    return DependencyGraph(
        nodes=[
            ArtifactNode("semantic:SC-GATE-001", "SEMANTIC_CONTRACT", contract_hash, "FROZEN"),
            ArtifactNode("result:Q1@EXP-GATE", "RESULT", digest("result"), "FROZEN"),
            ArtifactNode("claim:Q1:C001", "CLAIM", digest("claim"), "VERIFIED"),
            ArtifactNode("paper:Q1", "PAPER", digest("paper"), "VERIFIED"),
        ],
        edges=[
            DependencyEdge("semantic:SC-GATE-001", "result:Q1@EXP-GATE", "DERIVES_FROM"),
            DependencyEdge("result:Q1@EXP-GATE", "claim:Q1:C001", "BINDS_TO"),
            DependencyEdge("claim:Q1:C001", "paper:Q1", "RENDERS"),
        ],
    )


def dsu_connected(edges: set[tuple[str, str]], source: str, sink: str) -> bool:
    nodes = {node for edge in edges for node in edge} | {source, sink}
    parent = {node: node for node in nodes}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left, right in edges:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left
    return find(source) == find(sink)


class SemanticCoreIntegrationGate(unittest.TestCase):
    def test_gate_01_semantic_contract_stable_material_hash(self) -> None:
        bound = bind_semantic_contract(semantic_contract())
        round_tripped = json.loads(json.dumps(bound, ensure_ascii=False, sort_keys=True))
        verify_semantic_contract(round_tripped)
        self.assertEqual(bound["contract_hash"], round_tripped["contract_hash"])
        self.assertEqual(semantic_contract_hash(bound), semantic_contract_hash(round_tripped))

    def test_gate_02_ambiguity_p0_blocks_conditional_freeze(self) -> None:
        registry = bind_ambiguity_registry(
            {
                "schema_version": 1,
                "registry_id": "AR-GATE",
                "entries": [
                    {
                        "ambiguity_id": "AMB-P0-IDENTITY",
                        "question": "Are two fragments the same entity?",
                        "why_ambiguous": "No authoritative identity field is present.",
                        "severity": "P0",
                        "impact": "HIGH",
                        "status": "OPEN",
                        "allowed_interpretations": ["same entity", "different entities"],
                        "resolution_rule": "Obtain authority or prove outcome invariance.",
                        "evidence_refs": [],
                        "affected_artifact_ids": ["result:Q1@EXP-GATE"],
                    }
                ],
            }
        )
        blockers = unresolved_freeze_blockers(registry)
        freeze = build_conditional_freeze(
            freeze_id="FREEZE-GATE",
            subject_artifact_id="result:Q1@EXP-GATE",
            subject_hash=digest("result"),
            semantic_contract_hash=digest("semantic"),
            dependency_graph=dependency_chain(digest("semantic")),
            evidence_hashes={"validation": digest("validation")},
            assumption_hashes={"A-001": digest("assumption")},
            ambiguity_registry=registry,
        )
        self.assertEqual(freeze["status"], "BLOCKED")
        self.assertNotEqual(freeze["status"], "FROZEN")
        self.assertEqual(
            freeze["blocking_reasons"],
            ["UNRESOLVED_SEMANTIC_AMBIGUITY:AMB-P0-IDENTITY"],
        )

    def test_gate_03_material_semantic_change_stales_frozen_result(self) -> None:
        version_1 = bind_semantic_contract(semantic_contract())
        freeze = build_conditional_freeze(
            freeze_id="FREEZE-RESULT-V1",
            subject_artifact_id="result:Q1@EXP-GATE",
            subject_hash=digest("result"),
            semantic_contract_hash=version_1["contract_hash"],
            dependency_graph=dependency_chain(version_1["contract_hash"]),
            evidence_hashes={"validation": digest("validation")},
            assumption_hashes={"A-001": digest("assumption")},
            ambiguity_registry=bind_ambiguity_registry(
                {"schema_version": 1, "registry_id": "AR-EMPTY", "entries": []}
            ),
        )
        self.assertEqual(freeze["status"], "FROZEN")
        version_2 = copy.deepcopy(version_1)
        version_2.pop("contract_hash")
        version_2["mappings"][1]["cardinality"] = "one_to_one"
        version_2 = bind_semantic_contract(version_2)
        diff = compare_semantic_contracts(version_1, version_2)
        report = analyze_dependency_impact(
            dependency_chain(version_1["contract_hash"]),
            changed_artifact_id="semantic:SC-GATE-001",
            new_hash=version_2["contract_hash"],
        )
        self.assertEqual(diff.impact, "AFFECTED")
        self.assertIn("mappings", diff.material_paths)
        self.assertEqual(report.status_overlay["result:Q1@EXP-GATE"], "STALE")

    def test_gate_04_stale_propagates_result_claim_paper(self) -> None:
        version_1 = bind_semantic_contract(semantic_contract())
        version_2 = copy.deepcopy(version_1)
        version_2.pop("contract_hash")
        version_2["boundary_semantics"]["physical_boundary"] = "Opposite faces are periodic."
        version_2 = bind_semantic_contract(version_2)
        graph = dependency_chain(version_1["contract_hash"])
        report = analyze_dependency_impact(
            graph,
            changed_artifact_id="semantic:SC-GATE-001",
            new_hash=version_2["contract_hash"],
        )
        self.assertEqual(report.status_overlay["result:Q1@EXP-GATE"], "STALE")
        self.assertEqual(report.status_overlay["claim:Q1:C001"], "STALE")
        self.assertEqual(report.status_overlay["paper:Q1"], "STALE")
        self.assertEqual(report.minimal_replay_boundary, ("result:Q1@EXP-GATE",))
        self.assertEqual(graph.nodes["result:Q1@EXP-GATE"].status, "FROZEN")

    def test_gate_05_non_material_display_change_is_compatible(self) -> None:
        version_1 = bind_semantic_contract(semantic_contract(metadata_note="first label"))
        version_2 = copy.deepcopy(version_1)
        version_2.pop("contract_hash")
        version_2["metadata"]["display_note"] = "reworded display label"
        version_2 = bind_semantic_contract(version_2)
        diff = compare_semantic_contracts(version_1, version_2)
        self.assertEqual(semantic_contract_hash(version_1), semantic_contract_hash(version_2))
        self.assertNotEqual(semantic_document_hash(version_1), semantic_document_hash(version_2))
        self.assertEqual(diff.impact, "COMPATIBLE")
        self.assertEqual(diff.material_paths, ())
        report = analyze_dependency_impact(
            dependency_chain(version_1["contract_hash"]),
            changed_artifact_id="semantic:SC-GATE-001",
            new_hash=version_2["contract_hash"],
        )
        self.assertFalse(report.stale_artifacts)

    def test_gate_06_legacy_readable_managed_projects_fail_closed(self) -> None:
        legacy_claim = {
            "claim_id": "Q1-C001",
            "question_id": "Q1",
            "section": "results",
            "claim_text": "Legacy validated result.",
            "claim_type": "numerical_result",
            "claim_strength": "measured",
            "source_experiment": "EXP-LEGACY",
            "source_table": None,
            "source_figure": None,
            "source_data": "outputs/results-manifest.json",
            "human_reasoning_entry": None,
            "citation_ids": [],
            "verification_status": "verified",
            "allowed_wording": "legacy wording",
            "forbidden_wording": "overclaim",
        }
        ledger = {"schema_version": 1, "question_id": "Q1", "claims": [legacy_claim]}
        self.assertEqual(validate_claim_ledger(ledger), [])
        self.assertTrue(semantic_binding_readiness(ledger, semantic_gate_enabled=False)["passed"])
        managed = semantic_binding_readiness(ledger, semantic_gate_enabled=True)
        self.assertFalse(managed["passed"])
        self.assertEqual(managed["unbound_count"], 1)
        self.assertEqual(REQUIRED_H_GATES, ("H1", "H3", "H4", "H5", "H6"))
        HumanEntry.from_dict(
            {
                "entry_id": "H1-LEGACY",
                "question_id": "Q1",
                "section": "H1",
                "prompt": "Legacy prompt",
                "author_response": "Legacy author text",
                "source": "human",
                "created_at": "2025-01-01T00:00:00+00:00",
                "modified_at": "2025-01-01T00:00:00+00:00",
                "confirmed": True,
                "used_in_paper": True,
            }
        )
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            (project / "fixed.txt").write_text("fixed", encoding="utf-8")
            old_index = {
                "experiment_id": "EXP-LEGACY",
                "question_id": "Q1",
                "artifacts": [
                    {
                        "path": "fixed.txt",
                        "kind": "other",
                        "sha256": digest("fixed"),
                        "size_bytes": 5,
                    }
                ],
            }
            self.assertEqual(artifact_index_version(old_index), 1)
            self.assertEqual(verify_artifact_index(project, old_index), [])

    def test_gate_07_huashu_entity_remains_one_across_fragments(self) -> None:
        evidence = IdentityEvidence(
            "HS-AUTH-001",
            ("fragment-x", "fragment-y", "fragment-z"),
            "medium-A",
            "VERIFIED_RECONSTRUCTION",
            "HIGH",
            True,
        )
        resolution = restore_fragment_identities(evidence.fragment_ids, [evidence])
        self.assertEqual(len(set(resolution.fragment_to_entity.values())), 1)
        self.assertEqual(len(resolution.fragment_to_entity), 3)
        self.assertEqual(len(identity_edges(resolution.fragment_to_entity)), 2)
        cost_per_medium = 7
        self.assertEqual(cost_per_medium * len(set(resolution.fragment_to_entity.values())), 7)

    def test_gate_08_similarity_without_authority_does_not_merge_records(self) -> None:
        similarity = IdentityEvidence(
            "HS-SIMILAR-001",
            ("record-1-fragment", "record-2-fragment"),
            "guessed-medium",
            "GEOMETRIC_SIMILARITY",
            "HIGH",
            True,
        )
        resolution = restore_fragment_identities(similarity.fragment_ids, [similarity])
        self.assertEqual(len(set(resolution.fragment_to_entity.values())), 2)
        self.assertEqual(resolution.applied_evidence, ())
        self.assertEqual(resolution.rejected_evidence, ("HS-SIMILAR-001",))
        self.assertEqual(identity_edges(resolution.fragment_to_entity), set())

    def test_gate_09_algorithm_agreement_cannot_prove_semantic_correctness(self) -> None:
        edges = {("LEFT", "fragment-1"), ("fragment-2", "RIGHT")}
        bfs = reachable(edges, "LEFT", "RIGHT")
        dsu = dsu_connected(edges, "LEFT", "RIGHT")
        authoritative = IdentityEvidence(
            "HS-AUTH-SAME-MEDIUM",
            ("fragment-1", "fragment-2"),
            "medium-A",
            "EXPLICIT_SOURCE_ID",
            "HIGH",
            True,
        )
        wrong_mapping = {"fragment-1": "medium-1", "fragment-2": "medium-2"}
        violations = identity_mapping_violations(wrong_mapping, [authoritative])
        self.assertEqual(bfs, dsu)
        self.assertFalse(bfs)
        self.assertEqual(violations, ("HS-AUTH-SAME-MEDIUM",))
        computational_correctness = "PASS" if bfs == dsu else "FAIL"
        semantic_correctness = "PASS" if not violations else "FAIL"
        self.assertEqual(computational_correctness, "PASS")
        self.assertEqual(semantic_correctness, "FAIL")

    def test_gate_10_competition_blocks_semantic_p0_not_unrelated_repo_failure(self) -> None:
        semantic_p0 = classify_failure(
            ExecutionProfile.COMPETITION,
            FailureContext(
                origin=FailureOrigin.CURRENT_CHANGE,
                impact=FailureImpact.ANSWER,
                required_for_current_decision=True,
                targets_current_scope=True,
            ),
        )
        old_repo_failure = classify_failure(
            ExecutionProfile.COMPETITION,
            FailureContext(
                origin=FailureOrigin.REPOSITORY_EXISTING,
                impact=FailureImpact.UNRELATED,
                required_for_current_decision=False,
                targets_current_scope=False,
                preexisting_baseline_evidence="baseline/full-suite-2026-08-08.json",
            ),
        )
        self.assertEqual(semantic_p0, FailureDisposition.BLOCKING)
        self.assertEqual(old_repo_failure, FailureDisposition.NON_BLOCKING_REPO_EXISTING)


if __name__ == "__main__":
    unittest.main()
