"""Explicit, non-authoritative competition drafts. No project-state transitions.

Argument owns revisions. Plans, previews and handoffs never grant scientific
authority. Existing evidence, human and delivery validators remain authoritative.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from ..contracts.handoff import (
    HandoffProducer,
    build_handoff,
    register_producer,
    validate_handoff_schema,
    verify_handoff,
)

from .fast_draft_storage import (
    ROOT,
    FAST_DRAFT_PRODUCER,
    FAST_DRAFT_CAPABILITY,
    HANDOFF_MANIFEST_NAME,
    SESSION,
    ID,
    TOKEN,
    PLACEHOLDER,
    STATES,
    GLOBAL_BLOCKS,
    ACTIVATION_KEYS,
    INDEX_MILESTONES,
    EVIDENCE_SCOPE_NOTES,
    now,
    digest,
    encoded,
    read,
    ident,
    safe,
    exclusive,
    stamp,
    verify_ref,
    schema,
    draft_root,
    record_event,
    load_revision,
    tex_escape,
    assemble
)

def _save_revision(project: Path, index: dict[str, Any], texts: dict[str, str]) -> dict[str, Any]:
    for key in texts:
        index["blocks"][key]["content_sha256"] = digest(texts[key].encode())
    schema("paper-draft-index.schema.json", index)
    done: set[str] = set()
    def visit(key: str, stack: set[str]) -> None:
        if key in stack or key not in index["blocks"]:
            raise ValueError("INVALID_BLOCK_DEPENDENCY_GRAPH")
        if key in done:
            return
        for parent in index["blocks"][key]["depends_on_blocks"]:
            visit(parent, stack | {key})
        done.add(key)
    for key in index["blocks"]:
        visit(key, set())
    path = draft_root(project, index["draft_id"]) / "revisions" / f"r{index['revision']:04d}"
    path.mkdir(parents=True, exist_ok=False)
    for key, text in texts.items():
        exclusive(path / "blocks" / (ident(key) + ".tex"), text.encode())
    exclusive(path / "assembled.tex", assemble(index, texts).encode())
    # The index is the commit marker; incomplete revisions cannot be loaded.
    exclusive(path / "draft-index.json", encoded(index))
    return index


def activation_record(request: Any) -> dict[str, Any]:
    """Normalize the activation request to exactly the three declared keys.

    Saving this record does not create authorization. Unknown keys are refused
    instead of being stored, so ``activation`` can never carry a wider claim than
    ``explicit_fast_draft`` / ``instruction_ref`` / ``task_scope``.
    """

    if not isinstance(request, dict):
        raise ValueError("EXPLICIT_FAST_DRAFT_REQUEST_REQUIRED")
    unknown = sorted(set(request) - set(ACTIVATION_KEYS))
    if unknown:
        raise ValueError("UNKNOWN_ACTIVATION_KEY:" + ",".join(unknown))
    if request.get("explicit_fast_draft") is not True:
        raise ValueError("EXPLICIT_FAST_DRAFT_REQUEST_REQUIRED")
    for key in ("instruction_ref", "task_scope"):
        value = request.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError("EXPLICIT_FAST_DRAFT_REQUEST_REQUIRED")
    return {key: request[key] for key in ACTIVATION_KEYS}


def create_draft(project: Path, draft_id: str, request: dict[str, Any],
                 question_ids: list[str]) -> dict[str, Any]:
    activation = activation_record(request)
    if not question_ids or len(set(question_ids)) != len(question_ids):
        raise ValueError("QUESTION_IDS_REQUIRED")
    for q in question_ids:
        ident(q)
    keys = [*GLOBAL_BLOCKS[:3], *(f"{q}.{role}" for q in question_ids
             for role in ("method", "result", "validation")), *GLOBAL_BLOCKS[3:]]
    blocks, texts = {}, {}
    for key in keys:
        slot = "PH-" + key
        texts[key] = "{{PH:" + slot + "}}"
        blocks[key] = {"block_id": key, "title": key, "question_id": key.split(".")[0] if "." in key else None,
                       "role": key.split(".")[-1], "status": "placeholder", "content_sha256": "0" * 64,
                       "dependency_ids": [], "depends_on_blocks": [], "claim_refs": [],
                       "author_decision_refs": [], "placeholders": [slot], "number_bindings": {},
                       "review_ref": None}
    index = {"schema_version": 1, "draft_id": draft_id, "revision": 1, "parent_revision": None,
             "strategy": "fast_draft", "activation": activation, "question_ids": question_ids,
             "block_order": keys, "blocks": blocks, "dependencies": {}, "resources": {},
             "requirements": {k: [k] for k in keys}, "milestone": "FAST_DRAFT_OPEN"}
    # Refuse before writing anything: a rejected create must not leave a draft
    # directory behind, and the stored index must satisfy its own schema.
    ident(draft_id)
    schema("paper-draft-index.schema.json", index)
    root = draft_root(project, draft_id)
    root.mkdir(parents=True, exist_ok=False)
    result = _save_revision(project, index, texts)
    record_event(project, draft_id, "draft_created", revision=1)
    return result


def _run_check(script: str, project: Path, *args: str) -> dict[str, Any]:
    command = [sys.executable, "-B", str(ROOT / "scripts" / script), "--project", str(project), *args]
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=180)
    result = {"command": command, "exit_code": proc.returncode, "output": proc.stdout + proc.stderr}
    if proc.returncode:
        raise ValueError("EXISTING_CHECK_FAILED:" + json.dumps(result, ensure_ascii=False))
    return result


def consume_evidence(project: Path, question_id: str, experiment_id: str) -> dict[str, Any]:
    """No success-by-skip: require a real v2 terminal index before existing validators."""
    from .config import load_manifest_question
    ident(question_id); ident(experiment_id)
    run = safe(project, "experiments/runs/" + experiment_id)
    index_path = run / "artifact-index.json"
    index = read(index_path)
    if index.get("artifact_index_version") != 2 or index.get("status") != "succeeded" or index.get("experiment_id") != experiment_id or index.get("question_id") != question_id:
        raise ValueError("TERMINAL_V2_EVIDENCE_REQUIRED")
    checks = [_run_check("validate_artifacts.py", project, "--experiment", experiment_id),
              _run_check("validate_results.py", project)]
    question = load_manifest_question(project, question_id)
    if question["source_experiment"] != experiment_id:
        raise ValueError("NOT_CURRENT_SELECTED_RESULT")
    return {"question": question, "checks": checks, "artifact_index": stamp(project, index_path),
            "manifest": stamp(project, run / "snapshots/outputs/results-manifest.json")}


def pointer(payload: Any, location: str) -> Any:
    if not location.startswith("/"):
        raise ValueError("JSON_POINTER_REQUIRED")
    for token in location[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        payload = payload[int(token)] if isinstance(payload, list) else payload[token]
    return payload


def plan_update(project: Path, draft_id: str, revision: int,
                dependencies: dict[str, Any], blocks: list[str] | None = None) -> dict[str, Any]:
    index, _ = load_revision(project, draft_id, revision, allow_conflicts=True)
    validated = {}
    for key, dep in dependencies.items():
        ident(key)
        proof = consume_evidence(project, dep["question_id"], dep["source_experiment"])
        source = proof["manifest"]
        prefix = "/questions/" + dep["question_id"] + "/"
        if not dep["json_pointer"].startswith(prefix):
            raise ValueError("CROSS_QUESTION_POINTER")
        pointer(read(safe(project, source["path"])), dep["json_pointer"])
        validated[key] = {**dep, "source": source, "artifact_index": proof["artifact_index"]}
    changed = {k for k, v in validated.items() if index["dependencies"].get(k) != v}
    affected = set(blocks or [])
    if not affected <= set(index["blocks"]):
        raise ValueError("UNKNOWN_BLOCK")
    affected.update(k for k, b in index["blocks"].items() if changed.intersection(b["dependency_ids"]))
    while True:
        more = {k for k, b in index["blocks"].items() if affected.intersection(b["depends_on_blocks"])}
        if more <= affected:
            break
        affected |= more
    plan = {"schema_version": 1, "draft_id": draft_id, "base_revision": revision,
            "base_index_sha256": digest(encoded(index)), "dependencies": validated,
            "changed_dependencies": sorted(changed), "affected_blocks": sorted(affected),
            "untouched_blocks": sorted(set(index["blocks"]) - affected), "plan_id": "plan-" + uuid.uuid4().hex,
            # Honest scope of the plan: an empty dependency map is a legal plan,
            # but it must never read as "the candidate has evidence".
            "dependency_count": len(validated),
            "evidence_scope": "NO_DEPENDENCIES_DECLARED" if not validated else "DECLARED_DEPENDENCIES_CONSUMED",
            "evidence_scope_note": EVIDENCE_SCOPE_NOTES["NO_DEPENDENCIES_DECLARED"] if not validated
            else "every dependency in this plan was consumed through the existing experiment/artifact/result validators before the plan was written"}
    exclusive(draft_root(project, draft_id) / "plans" / (plan["plan_id"] + ".json"), encoded(plan))
    if changed:
        record_event(project, draft_id, "evidence_consumable", revision=revision,
                     plan_id=plan["plan_id"], dependencies=sorted(changed))
    return plan


def apply_update(project: Path, draft_id: str, plan: dict[str, Any],
                 replacements: dict[str, Any], resources: dict[str, Any] | None = None) -> dict[str, Any]:
    stored = read(draft_root(project, draft_id) / "plans" / (ident(plan["plan_id"]) + ".json"))
    if stored != plan or plan["draft_id"] != draft_id:
        raise ValueError("PLAN_MISMATCH")
    receipt = draft_root(project, draft_id) / "plans" / (plan["plan_id"] + "-applied.json")
    request_hash = digest(encoded({"replacements": replacements, "resources": resources}))
    if receipt.is_file():
        saved = read(receipt)
        if saved["request_hash"] != request_hash:
            raise ValueError("CONFLICT:PLAN_ALREADY_APPLIED_DIFFERENTLY")
        return load_revision(project, draft_id, saved["revision"])[0]
    old, texts = load_revision(project, draft_id, plan["base_revision"], allow_conflicts=True)
    if digest(encoded(old)) != plan["base_index_sha256"]:
        raise ValueError("CONFLICT:INDEX")
    if not set(replacements) <= set(plan["affected_blocks"]):
        raise ValueError("OUTSIDE_UPDATE_PLAN")
    for dep in plan["dependencies"].values():
        consume_evidence(project, dep["question_id"], dep["source_experiment"])
        verify_ref(project, dep["source"]); verify_ref(project, dep["artifact_index"])
    index = copy.deepcopy(old)
    index["dependencies"].update(plan["dependencies"])
    before = dict(texts)
    for key in plan["affected_blocks"]:
        block = index["blocks"][key]
        if plan["changed_dependencies"]:
            block["status"] = "stale"
            block["review_ref"] = None
        if key in replacements:
            item = replacements[key]
            if item["base_sha256"] != old["blocks"][key]["content_sha256"]:
                raise ValueError("CONFLICT:" + key)
            texts[key] = item["content"]
            for name in ("status", "dependency_ids", "depends_on_blocks", "claim_refs",
                         "author_decision_refs", "placeholders", "number_bindings", "review_ref"):
                if name in item:
                    block[name] = item[name]
            if old["blocks"][key]["status"] == "stale" and block["status"] == "resolved" and block["role"] in {"abstract", "conclusion", "interpretation", "method"}:
                review_ref = block["review_ref"]
                if not review_ref:
                    raise ValueError("STALE_INTERPRETATION_REVIEW_REQUIRED:" + key)
                verify_ref(project, review_ref)
                reviewed = read(safe(project, review_ref["path"]))
                if reviewed.get("content_sha256") != digest(texts[key].encode()) or reviewed.get("dependency_sha256") != digest(encoded(index["dependencies"])) or reviewed.get("author_scope_valid") is not True:
                    raise ValueError("STALE_INTERPRETATION_REVIEW_MISMATCH:" + key)
                # Reuse the current author gates; no replacement consent flag.
                _formal_checks(project, index)
            if block["status"] not in STATES:
                raise ValueError("UNKNOWN_BLOCK_STATUS")
            # Changed interpretations cannot self-promote via a numeric replacement.
            if plan["changed_dependencies"] and block["role"] in {"abstract", "conclusion", "interpretation", "method"}:
                block["status"] = "stale"
                block["review_ref"] = None
    for key, resource in (resources or {}).items():
        ident(key)
        verify_ref(project, {k: resource[k] for k in ("path", "sha256", "size_bytes")})
        if key in index["resources"] and index["resources"][key] != resource:
            consumers = {k for k, text in texts.items() if "{{RES:" + key + "}}" in text}
            if not consumers <= set(plan["affected_blocks"]):
                raise ValueError("RESOURCE_CONSUMER_OUTSIDE_PLAN")
            for k in consumers:
                index["blocks"][k]["status"] = "stale"
        index["resources"][key] = resource
    if index == old and texts == before:
        return old
    revision_dir = draft_root(project, draft_id) / "revisions"
    occupied = [int(p.name[1:]) for p in revision_dir.iterdir() if re.fullmatch(r"r\d+", p.name)]
    completed = [int(p.name[1:]) for p in revision_dir.iterdir() if re.fullmatch(r"r\d+", p.name) and (p / "draft-index.json").is_file()]
    if max(completed) != old["revision"]:
        raise ValueError("CONFLICT:NEWER_REVISION")
    index["parent_revision"] = old["revision"]
    index["revision"] = max(occupied) + 1
    # The milestone describes what this revision actually carries, never what the
    # caller hoped for: FAST_DRAFT_OPEN while no evidence dependency is
    # registered, RESULTS_BACKFILL only once real consumed evidence is in the
    # index. Preview completion is a preview-report fact, not an index claim.
    index["milestone"] = "RESULTS_BACKFILL" if index["dependencies"] else "FAST_DRAFT_OPEN"
    result = _save_revision(project, index, texts)
    exclusive(receipt, encoded({"request_hash": request_hash, "revision": index["revision"]}))
    untouched = plan["untouched_blocks"]
    record_event(project, draft_id, "backfill_applied", revision=index["revision"], plan_id=plan["plan_id"],
                 changed_blocks=sum(index["blocks"][k] != old["blocks"][k] for k in texts),
                 content_changed_blocks=sum(texts[k] != before[k] for k in texts), added_blocks=0, deleted_blocks=0,
                 unaffected_count=len(untouched), unaffected_preserved=sum(texts[k] == before[k] for k in untouched),
                 milestone=index["milestone"], dependency_count=len(index["dependencies"]),
                 dependency_changes=plan["changed_dependencies"])
    return result


# Deliberately small TeX vocabulary. Unknown constructs are not certified.
ALLOWED_TEX = set("frac sqrt sum prod int lim log ln exp sin cos tan min max arg le leq ge geq neq approx times cdot pm in notin subset subseteq forall exists alpha beta gamma delta epsilon theta lambda mu pi rho sigma tau phi omega Delta Sigma Omega mathbb mathrm mathbf text left right begin end label ref cite bibitem item hline caption centering newline quad qquad ldots cdots overline hat bar partial nabla infty".split())
ALLOWED_ENVS = {"equation", "equation*", "align", "align*", "aligned", "cases", "matrix", "pmatrix", "bmatrix", "tabular", "longtable", "itemize", "enumerate", "thebibliography"}


def text_findings(text: str) -> list[str]:
    masked = TOKEN.sub("SLOT", text)
    # Reference keys and bibliography label width are structural, not paper facts.
    masked = re.sub(r"\\(?:label|ref|cite|bibitem)\{[A-Za-z][A-Za-z0-9_.:-]*(?:,[A-Za-z][A-Za-z0-9_.:-]*)*\}", "REFERENCE", masked)
    masked = masked.replace(r"\begin{thebibliography}{99}", "BIBLIOGRAPHY")
    errors = []
    if PLACEHOLDER.search(masked) or "{{" in masked or "}}" in masked:
        errors.append("UNREGISTERED_PLACEHOLDER")
    if re.search(r"\d", masked):
        errors.append("UNBOUND_NUMERIC_OCCURRENCE")
    if "%" in masked:
        errors.append("RAW_TEX_COMMENT_OR_PERCENT")
    if "^^" in masked or any(ord(c) < 32 and c not in "\n\t\r" for c in masked):
        errors.append("UNSUPPORTED_TEX_ENCODING")
    for macro in re.findall(r"\\([A-Za-z]+)", masked):
        if macro not in ALLOWED_TEX:
            errors.append("UNSUPPORTED_TEX:" + macro)
    for env in re.findall(r"\\(?:begin|end)\{([^}]+)\}", masked):
        if env not in ALLOWED_ENVS:
            errors.append("UNSUPPORTED_ENV:" + env)
    return errors


def validate_candidate(project: Path, draft_id: str, revision: int) -> dict[str, Any]:
    """Check one candidate revision and report what was actually covered.

    ``passed`` means "the controlled text, resource, skeleton and declared
    evidence rules held". It never means "submission ready": the report carries
    the declared dependency counts, the number of dependencies really consumed in
    this check, and an explicit ``evidence_scope`` marker, so a candidate with no
    evidence dependency cannot be read as evidence sufficiency.
    """

    index, texts = load_revision(project, draft_id, revision)
    errors: list[str] = []
    checked_evidence: set[tuple[str, str]] = set()
    consumed_dependencies: set[str] = set()
    number_bindings_checked = 0
    combined = "\n".join(texts.values())
    labels = re.findall(r"\\label\{([^}]+)\}", combined)
    cites = set(re.findall(r"\\bibitem\{([^}]+)\}", combined))
    if len(labels) != len(set(labels)):
        errors.append("DUPLICATE_LABEL")
    if any(r not in labels for r in re.findall(r"\\ref\{([^}]+)\}", combined)):
        errors.append("UNRESOLVED_CROSS_REFERENCE")
    if any(c.strip() not in cites for group in re.findall(r"\\cite\{([^}]+)\}", combined) for c in group.split(",")):
        errors.append("UNRESOLVED_CITATION")
    required = {*GLOBAL_BLOCKS, *(f"{q}.{role}" for q in index["question_ids"] for role in ("method", "result", "validation"))}
    if not required <= set(index["requirements"]) or not required <= set(index["blocks"]):
        errors.append("REQUIRED_SKELETON_REMOVED")
    for requirement, keys in index["requirements"].items():
        if not keys or any(k not in texts or not texts[k].strip() for k in keys):
            errors.append("REQUIREMENT_UNCOVERED:" + requirement)
    for key, block in index["blocks"].items():
        if block["status"] != "resolved" or block["placeholders"]:
            errors.append("UNRESOLVED_BLOCK:" + key)
        errors.extend(key + ":" + e for e in text_findings(texts[key]))
        if not set(block["depends_on_blocks"]) <= set(index["blocks"]):
            errors.append("UNKNOWN_BLOCK_DEPENDENCY:" + key)
        for parent in block["depends_on_blocks"]:
            if parent in index["blocks"] and index["blocks"][parent]["status"] != "resolved":
                errors.append("UNRESOLVED_UPSTREAM_BLOCK:" + key)
        slots = TOKEN.findall(texts[key])
        if any(kind == "PH" for kind, _ in slots):
            errors.append("PLACEHOLDER:" + key)
        for kind, slot in slots:
            try:
                if kind == "RES":
                    ref = index["resources"][slot]
                    verify_ref(project, {k: ref[k] for k in ("path", "sha256", "size_bytes")})
                    if ref["role"] == "figure":
                        spec_ref = ref["figure_spec"]
                        verify_ref(project, spec_ref)
                        _run_check("validate_figure_spec.py", project, "--spec", str(safe(project, spec_ref["path"])), "--verify-hashes")
                        spec = read(safe(project, spec_ref["path"]))
                        if spec.get("status") == "qa_fail":
                            raise ValueError("FIGURE_QA_FAILED")
                        if not any(o.get("path") == ref["path"] and o.get("sha256") == ref["sha256"] for o in spec.get("render", {}).get("outputs", [])):
                            raise ValueError("FIGURE_NOT_BOUND_TO_RENDERED_SPEC")
                    else:
                        errors.extend(slot + ":" + e for e in text_findings(safe(project, ref["path"]).read_text(encoding="utf-8")))
                if kind != "NUM":
                    continue
                binding = block["number_bindings"][slot]
                if binding.get("kind") == "document_constant":
                    if block["role"] not in {"method", "symbols", "problem", "references", "appendix"}:
                        raise ValueError("CONSTANT_CANNOT_REPLACE_RESULT")
                    verify_ref(project, binding["source"])
                    value = pointer(read(safe(project, binding["source"]["path"])), binding["json_pointer"])
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise ValueError("FINITE_CONSTANT_REQUIRED")
                    if not re.fullmatch(r"\.\d{1,2}[fg]", binding["display_rule"]) or format(value, binding["display_rule"]) != binding["display_value"]:
                        raise ValueError("CONSTANT_DISPLAY_MISMATCH")
                    number_bindings_checked += 1
                    continue
                dep = index["dependencies"][binding["dependency_id"]]
                if binding["dependency_id"] not in block["dependency_ids"]:
                    raise ValueError("UNDECLARED_DEPENDENCY")
                verify_ref(project, dep["source"])
                value = pointer(read(safe(project, dep["source"]["path"])), dep["json_pointer"])
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError("FINITE_NUMBER_REQUIRED")
                rule = binding["display_rule"]
                if not re.fullmatch(r"\.\d{1,2}[fg]", rule):
                    raise ValueError("UNSUPPORTED_DISPLAY_RULE")
                if format(value, rule) != binding["display_value"]:
                    raise ValueError("DISPLAY_VALUE_MISMATCH")
                ledger = read(safe(project, f"paper/strategy/{dep['question_id']}-claim-ledger.json"))
                claim = next(c for c in ledger["claims"] if c["claim_id"] == binding["claim_id"])
                if claim.get("source_experiment") != dep["source_experiment"] or claim.get("verification_status") != "verified":
                    raise ValueError("CLAIM_BINDING_INVALID")
                if not any(n.get("source_value") == value and n.get("source_path") == binding["claim_source_path"] for n in claim.get("number_evidence", [])):
                    raise ValueError("CLAIM_NUMBER_NOT_BOUND")
                number_bindings_checked += 1
            except (ValueError, KeyError, StopIteration, OSError) as exc:
                errors.append(f"{key}:{slot}:{exc}")
        for dep_key in block["dependency_ids"]:
            try:
                dep = index["dependencies"][dep_key]
                verify_ref(project, dep["source"]); verify_ref(project, dep["artifact_index"])
                identity = (dep["question_id"], dep["source_experiment"])
                if identity not in checked_evidence:
                    consume_evidence(project, *identity)
                    checked_evidence.add(identity)
                consumed_dependencies.add(dep_key)
            except (KeyError, ValueError, OSError) as exc:
                errors.append(f"{key}:DEPENDENCY:{exc}")
    declared = sorted(index["dependencies"])
    referenced = sorted({dep for block in index["blocks"].values() for dep in block["dependency_ids"]})
    referenced_declared = [dep for dep in referenced if dep in index["dependencies"]]
    unreferenced_declared = [dep for dep in declared if dep not in referenced]
    if not declared:
        evidence_scope = "NO_DEPENDENCIES_DECLARED"
    elif len(consumed_dependencies) == len(declared) and not unreferenced_declared:
        evidence_scope = "DECLARED_DEPENDENCIES_CONSUMED"
    else:
        evidence_scope = "DECLARED_DEPENDENCIES_INCOMPLETE"
    executed = ["block skeleton and requirement coverage",
                "controlled TeX vocabulary, placeholder registration and reference/citation resolution",
                "declared evidence dependency references and declared block dependency graph"]
    if index["resources"]:
        executed.append("declared resource hashes and figure/render bindings")
    if consumed_dependencies:
        executed.append("evidence consumption through the existing experiment/artifact/result validators")
    if number_bindings_checked:
        executed.append("registered number bindings against their claims and sources")
    report = {"schema_version": 1, "draft_id": draft_id, "revision": revision,
              "passed": not errors, "findings": errors, "checked_blocks": index["block_order"],
              "scope": "controlled candidate text and declared resources; semantic review remains required",
              "evidence_scope": evidence_scope, "evidence_scope_note": EVIDENCE_SCOPE_NOTES[evidence_scope],
              "evidence_dependency_count": len(declared), "dependencies_checked": len(consumed_dependencies),
              "dependencies_referenced_by_blocks": len(referenced_declared),
              "dependencies_declared_not_referenced": unreferenced_declared,
              "evidence_identities_consumed": sorted(f"{q}:{experiment}" for q, experiment in checked_evidence),
              "number_bindings_checked": number_bindings_checked,
              "blocks_with_evidence_dependencies": sorted(key for key, block in index["blocks"].items()
                                                          if block["dependency_ids"]),
              "verification_coverage": {
                  "executed": executed,
                  "not_executed_here": ["real TeX compilation and the per-page DRAFT / NOT FOR SUBMISSION marker "
                                        "(run .agents/skills/qimen-typesetter/scripts/preview_fast_draft.py; it needs XeLaTeX and Poppler)",
                                        "page-level visual QA of the compiled PDF",
                                        "semantic review of meaning, models, novelty and wording"],
                  "note": "a check that did not run, was skipped or was unavailable is NOT a pass, and no declared evidence dependency is not evidence sufficiency"},
              "submission_ready": False,
              "submission_ready_basis": "not checked here: compilation, page marker, page visual QA and delivery approval are separate steps; validation passed is not submission readiness"}
    return report


def _formal_checks(project: Path, index: dict[str, Any]) -> dict[str, Any]:
    from .config import load_manifest_question
    from .number_lint import lint_text_numbers
    from .validation import paper_gate_report
    reports = {}
    for q in index["question_ids"]:
        question = load_manifest_question(project, q)
        consume_evidence(project, q, question["source_experiment"])
        # Existing gate writes diagnostic reports. Require its pre-existing status
        # document so checking never initializes an unrelated integration.
        if not (project / "analysis" / f"{q}-nature-status.json").is_file():
            raise ValueError("FORMAL_PAPER_PREPARATION_REQUIRED")
        ledger = read(project / "paper/strategy" / f"{q}-claim-ledger.json")
        author = (project / "paper/drafts" / f"{q}-author.md").read_text(encoding="utf-8")
        numbers = lint_text_numbers(author, ledger)
        report = paper_gate_report(project=project, question_id=q, question=question, ledger=ledger,
                                   number_report={"untraced_number_count": numbers["untraced_count"]})
        if not report["passed"]:
            raise ValueError("EXISTING_PAPER_GATE_FAILED:" + q + ":" + ",".join(k for k, v in report["checks"].items() if not v))
        reports[q] = report
    return reports


def _live_refs(project: Path) -> list[dict[str, Any]]:
    """Conservative small-v1 binding: all formal evidence/human files, no draft telemetry."""
    refs = []
    for folder in ("human", "semantics", "state", "experiments", "outputs", "paper/drafts", "paper/strategy", "paper/generated", "analysis"):
        base = project / folder
        for path in sorted(base.rglob("*")) if base.exists() else []:
            if not path.is_file() or path.name.endswith(("-paper-gates.json", "-paper-review.json")) or "__pycache__" in path.parts:
                continue
            refs.append(stamp(project, path))
    return sorted(refs, key=lambda x: x["path"])


def _bound_refs(project: Path, index: dict[str, Any]) -> list[dict[str, Any]]:
    refs = {r["path"]: r for r in _live_refs(project)}
    for resource in index["resources"].values():
        if resource.get("figure_spec"):
            ref = resource["figure_spec"]
            verify_ref(project, ref)
            refs[ref["path"]] = ref
    for block in index["blocks"].values():
        more = list(block["author_decision_refs"])
        more += [b["source"] for b in block["number_bindings"].values() if b.get("kind") == "document_constant"]
        for ref in more:
            verify_ref(project, ref)
            refs[ref["path"]] = ref
    return sorted(refs.values(), key=lambda x: x["path"])


def check_formal_handoff(project: Path, draft_id: str, revision: int,
                         review_ref: dict[str, Any], approval_refs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    started = now()
    index, _ = load_revision(project, draft_id, revision)
    candidate = validate_candidate(project, draft_id, revision)
    if not candidate["passed"]:
        return {"ready_for_formal_handoff": False, "candidate_check": candidate}
    verify_ref(project, review_ref)
    review = read(safe(project, review_ref["path"]))
    content_dir = draft_root(project, draft_id) / "revisions" / f"r{revision:04d}"
    content_ref = stamp(project, content_dir / "assembled.tex")
    resources = [{k: r[k] for k in ("path", "sha256", "size_bytes")} for r in index["resources"].values()]
    if review.get("assembled_sha256") != content_ref["sha256"] or review.get("resources", []) != resources or review.get("blocking") != [] or review.get("semantic_review_passed") is not True or set(review.get("checked_blocks", [])) != set(index["blocks"]):
        raise ValueError("EXACT_CANDIDATE_REVIEW_REQUIRED")
    before_checks = _bound_refs(project, index)
    formal = _formal_checks(project, index)
    if before_checks != _bound_refs(project, index):
        raise ValueError("FORMAL_INPUT_CHANGED_DURING_CHECK")
    approvals = approval_refs or []
    from .authority import validate_paper_strategy_approval, validate_approved_artifact_hashes
    for ref in approvals:
        verify_ref(project, ref)
        approval = read(safe(project, ref["path"]))
        validate_paper_strategy_approval(approval)
        validate_approved_artifact_hashes(approval, actual_sha256={r["path"]: r["sha256"] for r in [content_ref, *resources]})
    bound = _bound_refs(project, index)
    handoff_id = "handoff-" + uuid.uuid4().hex
    folder = draft_root(project, draft_id) / "handoffs" / handoff_id
    exclusive(folder / "candidate-check-report.json", encoded(candidate))
    creation = {"schema_version": 1, "started_at": started, "finished_at": now(), "formal_checks": formal,
                "review": review_ref, "python": sys.version, "implementation_sha256": digest(Path(__file__).read_bytes())}
    exclusive(folder / "creation-verification-record.json", encoded(creation))
    generation = {"started_at": started, "finished_at": now(), "interface": "check_formal_handoff",
                  "implementation_sha256": digest(Path(__file__).read_bytes())}
    payload = {"draft_id": draft_id, "revision": revision,
               "draft_index": stamp(project, content_dir / "draft-index.json"),
               "assembled_content": content_ref, "resources": resources,
               "author_approval_refs": approvals, "review_ref": review_ref,
               "candidate_check_report": stamp(project, folder / "candidate-check-report.json"),
               "creation_verification_record": stamp(project, folder / "creation-verification-record.json"),
               "check_scope": candidate}
    manifest = build_handoff(
        producer=FAST_DRAFT_PRODUCER, capability=FAST_DRAFT_CAPABILITY, task_id=draft_id,
        claims=[], evidence=bound,
        artifacts=[{**content_ref, "role": "assembled-content", "kind": "tex"},
                   *[{**row, "role": "candidate-resource"} for row in resources]],
        verification_status="PARTIAL",
        assumptions=["candidate numbers are consumed from registered evidence only",
                     "a resolved block state does not imply verified science"],
        uncertainties=["formal evidence binding is conservative: newly added related evidence invalidates this handoff",
                       "preview page-level visual QA is a separate human step",
                       *(["no evidence dependency is declared in this revision: a passed candidate check covers controlled text and declared resources only, so this handoff is not evidence sufficiency"]
                         if candidate["evidence_dependency_count"] == 0 else [])],
        human_review_required=True,
        human_review=({"author_approval_refs": approvals, "basis": "paper-strategy-approval"} if approvals else {}),
        producer_payload=payload, generation_record=generation, handoff_id=handoff_id)
    validate_handoff_schema(manifest)
    for ref in [payload["draft_index"], content_ref, *resources, *bound, *approvals, review_ref]:
        verify_ref(project, ref)
    if bound != _bound_refs(project, index):
        raise ValueError("EVIDENCE_CHANGED_DURING_HANDOFF")
    path = folder / HANDOFF_MANIFEST_NAME
    exclusive(path, encoded(manifest))
    record_event(project, draft_id, "formal_handoff_ready", revision=revision, handoff_id=handoff_id)
    return {"ready_for_formal_handoff": True, "manifest": stamp(project, path), "submission_ready": False}


def _fast_draft_revalidate(project: Path, manifest: dict[str, Any], purpose: str,
                           actual_inputs: list[dict[str, Any]]) -> None:
    """Re-run the QIMEN gates that own ``purpose`` for a fast-draft handoff.

    This is the authoritative check; the producer's own ``verification_status``
    is never trusted in its place.
    """

    payload = manifest["producer_payload"]
    draft_id, revision = payload["draft_id"], payload["revision"]
    refs = [payload[key] for key in ("draft_index", "assembled_content", "candidate_check_report",
                                     "creation_verification_record", "review_ref")]
    refs += payload["resources"] + manifest["evidence"] + payload["author_approval_refs"]
    for ref in refs:
        verify_ref(project, ref)
    expected = [payload["assembled_content"], *payload["resources"]]
    if sorted(actual_inputs, key=lambda x: x["path"]) != sorted(expected, key=lambda x: x["path"]):
        raise ValueError("CONSUMED_INPUTS_MISMATCH")
    index, _ = load_revision(project, draft_id, revision)
    if manifest["evidence"] != _bound_refs(project, index):
        raise ValueError("LIVE_APPROVAL_OR_EVIDENCE_SET_CHANGED")
    if not validate_candidate(project, draft_id, revision)["passed"]:
        raise ValueError("CANDIDATE_NO_LONGER_VALID")
    _formal_checks(project, index)
    approvals = payload["author_approval_refs"]
    if purpose == "delivery" and not approvals:
        raise ValueError("NEW_HANDOFF_WITH_DELIVERY_APPROVAL_REQUIRED")
    from .authority import validate_paper_strategy_approval, validate_approved_artifact_hashes
    for ref in approvals:
        approval = read(safe(project, ref["path"]))
        validate_paper_strategy_approval(approval)
        validate_approved_artifact_hashes(approval, actual_sha256={r["path"]: r["sha256"] for r in expected})
    for ref in refs:
        verify_ref(project, ref)
    if manifest["evidence"] != _bound_refs(project, index):
        raise ValueError("FORMAL_INPUT_CHANGED_DURING_CONSUMPTION")


def _fast_draft_handoff_location(project: Path, manifest: dict[str, Any]) -> Path:
    payload = manifest["producer_payload"]
    return (draft_root(project, payload["draft_id"]) / "handoffs"
            / ident(manifest["handoff_id"]) / HANDOFF_MANIFEST_NAME)


register_producer(HandoffProducer(
    provider_id=FAST_DRAFT_PRODUCER,
    capability=FAST_DRAFT_CAPABILITY,
    revalidate=_fast_draft_revalidate,
    consumes=("draft-index", "assembled-content"),
    manifest_name=HANDOFF_MANIFEST_NAME,
    location=_fast_draft_handoff_location,
))


def verify_formal_handoff(project: Path, manifest_path: str,
                          actual_inputs: list[dict[str, Any]], purpose: str) -> dict[str, Any]:
    """Consume a fast-draft handoff through the generic Handoff Contract.

    Kept as a stable entry point for the Fast Draft CLI; the generic
    ``verify_handoff`` performs the actual contract and gate verification.
    """

    return verify_handoff(project, manifest_path, purpose=purpose, actual_inputs=actual_inputs)


from .fast_draft_storage import performance_report
