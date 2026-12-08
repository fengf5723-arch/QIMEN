"""Run the preregistered CUMCM 2021A focused identity holdout."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from cumcm_lab.reasoning import (
    PhysicalObjectLedger,
    PhysicalObjectLedgerEntry,
    RepresentationMap,
    audit_representation_invariance,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE = (
    REPO_ROOT
    / "work"
    / "cumcm-history-cache"
    / "archives"
    / "3391573f546fce4511e9a99c24c386e28203d8fee3d29bb2dccada5921cefe7b"
    / "files"
    / "A"
    / "附件3.csv"
)
OUTPUT = Path(__file__).with_name("03_FIRST_PASS_RESULT.json")


def _read_panel_vertices(path: Path) -> dict[str, tuple[str, ...]]:
    panels: dict[str, tuple[str, ...]] = {}
    with path.open("r", encoding="gb18030", newline="") as handle:
        reader = csv.DictReader(handle)
        expected = ["主索节点1", "主索节点2", "主索节点3"]
        if reader.fieldnames != expected:
            raise ValueError(f"unexpected attachment-3 columns: {reader.fieldnames}")
        for index, row in enumerate(reader, start=1):
            nodes = tuple(str(row[field]).strip() for field in expected)
            if any(not node for node in nodes) or len(set(nodes)) != 3:
                raise ValueError(f"invalid panel {index}: {nodes}")
            panels[f"panel-{index:04d}"] = nodes
    if len(panels) != 4300:
        raise ValueError(f"expected 4300 panels, got {len(panels)}")
    return panels


def run() -> dict[str, object]:
    panels = _read_panel_vertices(SOURCE)
    representations_by_node: dict[str, list[str]] = defaultdict(list)
    for panel_id, nodes in panels.items():
        for vertex_index, node_id in enumerate(nodes, start=1):
            representations_by_node[node_id].append(f"{panel_id}:vertex-{vertex_index}")

    entries = tuple(
        PhysicalObjectLedgerEntry(
            physical_entity=node_id,
            computational_representations=tuple(representations),
            identity_preserved_properties=("node_coordinate", "actuator_count"),
            properties_changed_by_transformation=("panel_local_vertex_index",),
            source_evidence=("CUMCM-2021A attachment 3",),
            ambiguity=None,
            resolution="PRESERVE_IDENTITY",
        )
        for node_id, representations in sorted(representations_by_node.items())
    )
    ledger = PhysicalObjectLedger(entries)
    correct_mapping = {
        representation: entry.physical_entity
        for entry in ledger.entries
        for representation in entry.computational_representations
    }
    one_actuator_row_per_node = tuple(
        entry.computational_representations[0] for entry in ledger.entries
    )
    control = audit_representation_invariance(
        ledger,
        RepresentationMap(correct_mapping),
        counted_representations_by_property={
            "actuator_count": one_actuator_row_per_node,
        },
    )

    per_vertex_mapping = {
        representation: representation for representation in correct_mapping
    }
    identity_mutation = audit_representation_invariance(
        ledger,
        RepresentationMap(per_vertex_mapping),
        counted_representations_by_property={
            "actuator_count": one_actuator_row_per_node,
        },
    )
    duplicate_actuator_mutation = audit_representation_invariance(
        ledger,
        RepresentationMap(correct_mapping),
        counted_representations_by_property={
            "actuator_count": tuple(correct_mapping),
        },
    )

    incidence = [len(value) for value in representations_by_node.values()]
    mutations = {
        "panel_vertex_as_new_entity": identity_mutation["identity_mapping"].status
        == "FAIL",
        "actuator_counted_per_panel_vertex": duplicate_actuator_mutation[
            "single_accounting"
        ].status
        == "FAIL",
    }
    control_passed = all(check.status == "PASS" for check in control.values())
    payload: dict[str, object] = {
        "schema_version": 1,
        "case_id": "H1-2021A-IDENTITY-001",
        "source_path": SOURCE.relative_to(REPO_ROOT).as_posix(),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "panel_count": len(panels),
        "panel_vertex_representation_count": sum(incidence),
        "physical_node_count": len(representations_by_node),
        "repeated_physical_node_count": sum(value > 1 for value in incidence),
        "maximum_panel_incidence": max(incidence),
        "control": {name: check.to_dict() for name, check in control.items()},
        "control_passed": control_passed,
        "mutations": mutations,
        "mutation_summary": {
            "caught": sum(mutations.values()),
            "total": len(mutations),
        },
        "capability_activation": (
            "REAL_HOLDOUT_ACTIVE"
            if control_passed and all(mutations.values())
            else "FAILED"
        ),
        "generalization_verdict": "PARTIAL",
        "validator_independence": (
            "attachment 3 is parsed directly; expected node identity is rebuilt from "
            "source ids without the Semantic Core identity-restoration helper"
        ),
        "scope_limit": (
            "focused representation-invariance activation only; no full 2021A model, "
            "numerical answer, or paper claim"
        ),
    }
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> int:
    payload = run()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["capability_activation"] == "REAL_HOLDOUT_ACTIVE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
