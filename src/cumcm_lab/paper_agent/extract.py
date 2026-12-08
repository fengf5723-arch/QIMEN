"""Classify and snapshot B-task inputs.  Formal trees are read-only."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .io import copy_snapshot, sha256_file, write_json, write_text

GROUND_TRUTH = "ground_truth_input"
EXISTING_PAPER = "existing_paper"
USER_INSIGHT = "user_insight"
CERTIFIED = "certified_result"
UNCERTIFIED = "uncertified_result"

INDEX_ENV = "QIMEN_B_TASK_INDEX"


def load_b_task_index() -> dict[str, Path]:
    """Machine-local B-task paths.  Never stored as literals in the source tree."""

    raw = os.environ.get(INDEX_ENV, "")
    if not raw:
        return {}
    path = Path(raw)
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}
    return {str(key): Path(value) for key, value in payload.items() if isinstance(value, str)}


def b_task_defaults() -> dict[str, Path]:
    return load_b_task_index()

USER_QUOTE = (
    "我最想把固定密集扫点改成“少量保证覆盖的骨架点 + 根据信息自适应加点”，"
    "并且某频道的定位区域一旦能被 20 m 清除圆完全覆盖，就立即停止继续测向，"
    "尽量减少无效移动、检测点和重复观测。"
)

PROBLEM_FACTS = {
    "contest": "CUMCM 2026",
    "problem_code": "B",
    "title": "全向/定向干扰源搜索、定位与清除",
    "objects": ["robot", "omnidirectional jammers", "channels 1-20", "disk Omega radius 1800 m"],
    "variables": ["position (x,y)", "channel", "unknown reception radius r in [1000,1500] m"],
    "constraints": [
        "bearing error |e| <= 1 deg, fixed for same source and site",
        "clear radius 20 m",
        "speed 5 m/s",
        "measure 5 s, switch 1 s, clear success 5 s, clear fail 3 s",
        "source count 10-16",
        "coordinate abs <= 2e6 m",
    ],
    "objectives": ["discover all sources", "clear all sources", "exit legally", "reduce virtual time"],
    "assumptions": [
        "Q3 uses omnidirectional reception",
        "online policy sees only public protocol replies",
        "true source coordinates are hidden",
    ],
    "ambiguity": [
        "unknown reception radius",
        "unknown source count until the episode ends",
    ],
}


def _optional_snapshot(source: Path, dest: Path, *, classification: str, note: str) -> dict[str, Any]:
    row: dict[str, Any] = {
        "classification": classification,
        "source": str(source),
        "note": note,
        "present": source.is_file(),
    }
    if source.is_file():
        snap = copy_snapshot(source, dest)
        row.update(snap)
        row["sha256"] = snap["sha256"]
    else:
        row["sha256"] = None
    return row


def snapshot_btask_inputs(run_dir: Path, *, extra_problem: Path | None = None, user_insight: str = "", insight_source: str = "") -> dict[str, Any]:
    """Read-only snapshots into the experiment copy.  Existing paper is comparison-only."""

    run_dir = Path(run_dir)
    inputs = run_dir / "inputs"
    catalog: list[dict[str, Any]] = []

    insight_text = user_insight
    write_json(Path(run_dir) / "inputs" / "project-pack.json", {"problem_type": "cumcm-2026-b"})
    defaults = load_b_task_index()
    geom = defaults.get("geometry_insight", Path())
    if geom.is_file():
        catalog.append(
            _optional_snapshot(
                geom,
                inputs / "user_insight" / "geometry-insight.md",
                classification=UNCERTIFIED,
                note="historical mixed notes; not current user input or an adoption decision",
            )
        )
    write_text(inputs / "user_insight" / "original.txt", insight_text + "\n")
    catalog.append(
        {
            "classification": USER_INSIGHT,
            "source": insight_source or ("current-user-input" if insight_text else "NOT_PROVIDED"),
            "dest": (inputs / "user_insight" / "original.txt").as_posix(),
            "sha256": __import__("hashlib").sha256((insight_text + "\n").encode("utf-8")).hexdigest(),
            "source_sha256": sha256_file(Path(insight_source)) if insight_source and Path(insight_source).is_file() else None,
            "note": "current supplied text only; historical examples are never attributed to the current author",
            "present": bool(insight_text.strip()),
        }
    )

    problem_path = extra_problem if extra_problem and extra_problem.is_file() else None
    if problem_path is not None:
        catalog.append(
            _optional_snapshot(
                problem_path,
                inputs / "problem" / problem_path.name,
                classification=GROUND_TRUTH,
                note="caller-supplied problem statement",
            )
        )
    write_json(inputs / "problem" / "structured-facts.json", PROBLEM_FACTS)
    catalog.append(
        {
            "classification": UNCERTIFIED,
            "source": "embedded historical B-task template; original statement not verified",
            "dest": (inputs / "problem" / "structured-facts.json").as_posix(),
            "note": "historical structured template only; not verified current problem facts",
            "present": True,
        }
    )

    certified_specs = [
        ("freeze_json", CERTIFIED, "Q3 freeze identity and offline pooled time; practice candidate, not formal contest score"),
        ("q1_validation", CERTIFIED, "Q1 207-case geometric validation"),
        ("q2_scenarios", CERTIFIED, "Q2 eight registered analytic scenarios"),
        ("claim_matrix", CERTIFIED, "author claim/evidence matrix; not the submitted paper body"),
        ("references_verified", CERTIFIED, "verified method literature with citation boundaries"),
        ("paper_handoff", CERTIFIED, "Q3 modelling handoff; not Stage6 prose"),
        ("q3_policy_model", CERTIFIED, "Phase 4 reconstruction of the frozen policy"),
    ]
    for key, klass, note in certified_specs:
        src = defaults.get(key, Path())
        catalog.append(
            _optional_snapshot(src, inputs / "certified" / src.name, classification=klass, note=note)
        )

    uncertified_specs = [
        ("phase4_audit", UNCERTIFIED, "Phase 4 agent-vs-policy experiment; not a contest result"),
    ]
    for key, klass, note in uncertified_specs:
        src = defaults.get(key, Path())
        catalog.append(
            _optional_snapshot(src, inputs / "uncertified" / src.name, classification=klass, note=note)
        )

    paper_rows = []
    for key in ("existing_paper_docx", "existing_paper_pdf"):
        src = defaults.get(key, Path())
        row = {
            "classification": EXISTING_PAPER,
            "source": str(src),
            "present": src.is_file(),
            "sha256": sha256_file(src) if src.is_file() else None,
            "note": "comparison only; must not be copied into paper/ or final/paper/",
            "copied_into_output": False,
        }
        paper_rows.append(row)
        catalog.append(row)

    index = {
        "schema_version": 1,
        "insight_text": insight_text,
        "catalog": catalog,
        "existing_paper": paper_rows,
        "counts": {
            GROUND_TRUTH: sum(1 for item in catalog if item["classification"] == GROUND_TRUTH),
            USER_INSIGHT: sum(1 for item in catalog if item["classification"] == USER_INSIGHT and item.get("present")),
            CERTIFIED: sum(1 for item in catalog if item["classification"] == CERTIFIED and item.get("present")),
            UNCERTIFIED: sum(1 for item in catalog if item["classification"] == UNCERTIFIED),
            EXISTING_PAPER: sum(1 for item in catalog if item["classification"] == EXISTING_PAPER),
        },
    }
    write_json(inputs / "INPUT_INDEX.json", index)
    return index


def snapshot_project_inputs(run_dir: Path, pack: dict[str, Any], *, extra_problem: Path | None = None) -> dict[str, Any]:
    """Snapshot a generic pack.  Existing paper is hashed, never copied into paper/."""

    run_dir = Path(run_dir)
    inputs = run_dir / "inputs"
    catalog: list[dict[str, Any]] = []
    insight_text = str(pack.get("user_insight") or "")
    write_text(inputs / "user_insight" / "original.txt", insight_text + "\n")
    catalog.append(
        {
            "classification": USER_INSIGHT,
            "source": str(pack.get("insight_file") or "project-pack"),
            "dest": (inputs / "user_insight" / "original.txt").as_posix(),
            "sha256": __import__("hashlib").sha256((insight_text + "\n").encode("utf-8")).hexdigest(),
            "source_sha256": sha256_file(Path(str(pack["insight_file"]))) if pack.get("insight_file") and Path(str(pack["insight_file"])).is_file() else None,
            "note": "verbatim user insight from generic pack",
            "present": True,
        }
    )
    problem_path = extra_problem if extra_problem and Path(extra_problem).is_file() else None
    if not problem_path and pack.get("problem_source") and Path(str(pack["problem_source"])).is_file():
        problem_path = Path(str(pack["problem_source"]))
    if problem_path is not None:
        catalog.append(
            _optional_snapshot(
                problem_path,
                inputs / "problem" / problem_path.name,
                classification=GROUND_TRUTH,
                note="caller-supplied or pack problem statement",
            )
        )
    facts = dict(pack.get("problem_facts") or {})
    write_json(inputs / "problem" / "structured-facts.json", facts)
    catalog.append(
        {
            "classification": GROUND_TRUTH,
            "source": "project-pack.problem_facts",
            "dest": (inputs / "problem" / "structured-facts.json").as_posix(),
            "note": "structured problem facts; does not solve the problem",
            "present": True,
        }
    )
    for src in pack.get("certified_files") or []:
        path = Path(str(src))
        if path.is_file():
            catalog.append(
                _optional_snapshot(path, inputs / "certified" / path.name, classification=CERTIFIED, note="pack certified")
            )
    for src in pack.get("data_files") or []:
        path = Path(str(src))
        if path.is_file():
            catalog.append(
                _optional_snapshot(path, inputs / "data" / path.name, classification=CERTIFIED, note="pack data")
            )
    write_json(inputs / "certified" / "numbers.json", pack.get("numbers") or {})
    paper_rows = []
    existing = pack.get("existing_paper")
    if existing:
        src = Path(str(existing))
        row = {
            "classification": EXISTING_PAPER,
            "source": str(src),
            "present": src.is_file(),
            "sha256": sha256_file(src) if src.is_file() else None,
            "note": "comparison only; must not be copied into paper/ or final/paper/",
            "copied_into_output": False,
        }
        paper_rows.append(row)
        catalog.append(row)
    write_json(inputs / "project-pack.json", {k: pack.get(k) for k in pack})
    index = {
        "schema_version": 1,
        "insight_text": insight_text,
        "problem_type": pack.get("problem_type"),
        "catalog": catalog,
        "existing_paper": paper_rows,
        "counts": {
            GROUND_TRUTH: sum(1 for item in catalog if item["classification"] == GROUND_TRUTH),
            USER_INSIGHT: sum(1 for item in catalog if item["classification"] == USER_INSIGHT and item.get("present")),
            CERTIFIED: sum(1 for item in catalog if item["classification"] == CERTIFIED and item.get("present")),
            UNCERTIFIED: 0,
            EXISTING_PAPER: sum(1 for item in catalog if item["classification"] == EXISTING_PAPER),
        },
    }
    write_json(inputs / "INPUT_INDEX.json", index)
    return index


def load_certified_numbers(run_dir: Path) -> dict[str, Any]:
    """Numbers the paper may cite.  Missing files stay absent; nothing is invented."""

    from .project_pack import is_b_task_pack
    pack_path = Path(run_dir) / "inputs" / "project-pack.json"
    pack = __import__("json").loads(pack_path.read_text(encoding="utf-8")) if pack_path.is_file() else {}
    generic = Path(run_dir) / "inputs" / "certified" / "numbers.json"
    if not is_b_task_pack(pack):
        return __import__("json").loads(generic.read_text(encoding="utf-8")) if generic.is_file() else {}

    freeze_path = Path(run_dir) / "inputs" / "certified" / "freeze.json"
    q1_path = Path(run_dir) / "inputs" / "certified" / "Q1_VALIDATION_SUMMARY.json"
    q2_path = Path(run_dir) / "inputs" / "certified" / "Q2_SCENARIO_RESULTS.csv"
    numbers: dict[str, Any] = {
        "q1_cases": None,
        "q3_seed0_pooled_sec_per_source": None,
        "q3_scope": "Q3 PRACTICE / OFFLINE; not a consumed formal contest score",
        "q2_scenarios": [],
        "missing": [],
    }
    if q1_path.is_file():
        q1 = __import__("json").loads(q1_path.read_text(encoding="utf-8"))
        numbers["q1_cases"] = q1.get("cases")
        numbers["q1_status"] = q1.get("status")
        numbers["q1_max_rho_discrepancy"] = q1.get("max_rho_discrepancy")
    else:
        numbers["missing"].append("q1_validation")
    if freeze_path.is_file():
        freeze = __import__("json").loads(freeze_path.read_text(encoding="utf-8"))
        numbers["q3_version"] = freeze.get("version")
        evidence = freeze.get("evidence") if isinstance(freeze.get("evidence"), dict) else {}
        numbers["q3_seed0_pooled_sec_per_source"] = evidence.get("fixed_seed0_pooled_sec_per_source")
        numbers["q3_offline_episodes"] = evidence.get("seed0_exact_replays")
        numbers["q3_algorithm"] = freeze.get("algorithm")
        numbers["q3_formal_test_allowed"] = freeze.get("FORMAL_TEST_ALLOWED")
        numbers["q3_scope_declared"] = freeze.get("scope")
    else:
        numbers["missing"].append("freeze_json")
    if q2_path.is_file():
        import csv

        with q2_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                numbers["q2_scenarios"].append(
                    {
                        "scenario": row.get("scenario"),
                        "area_ratio": float(row["area_ratio"]) if row.get("area_ratio") else None,
                        "global_lower_m": float(row["global_lower_m"]) if row.get("global_lower_m") else None,
                    }
                )
    else:
        numbers["missing"].append("q2_scenarios")
    # Historical practice values have no current, independently verified result
    # binding in this loader. Preserve the source files but never mint results.
    numbers["q3_practice_equal_weight"] = None
    numbers["q3_practice_pooled"] = None
    numbers["q3_practice_n"] = None
    numbers["q3_practice_label"] = "practice evidence unavailable; not certified"
    numbers["missing"].append("q3_practice")
    return numbers
