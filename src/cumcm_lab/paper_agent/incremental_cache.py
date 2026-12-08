"""Opt-in memoization of existing capability handlers, with fail-closed outputs.

No planner, scientific solver, delivery authorization or review rule is replaced.
The local refresh API is for an existing working candidate, never frozen release
trees. It deliberately does not promote changed insight to an approved model.
"""
from __future__ import annotations
import json
import time
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from ..agent.efficiency import (CacheBlocked, digest, encoded, file_hash,
    environment_identity, implementation_hash, compact_state)
from .io import write_json

MODES = {"FAST_MODE", "FINAL_MODE"}
STAGES = ("paper.claims", "figure.artifact", "paper.content", "review.findings",
          "typesetter.render", "delivery.staging")
Q3_SECTIONS = {"abstract", "abstract_legacy", "FORMAL_ABSTRACT_SOURCE", "results", "conclusion", "figure_notes"}
DEPENDENCIES = {
    "model": ["raw_insight"], "experiment": ["model"], "result": ["experiment"],
    "formula": ["premises"], "scientific_check": ["formula"],
    "claim": ["result", "counterevidence", "scientific_check"], "figure": ["claim"], "caption": ["figure"],
    "section": ["caption", "claim"], "abstract": ["section"],
    "review": ["abstract", "section"], "typesetter": ["review"], "delivery": ["typesetter"]}

_refresh_identity = ContextVar("refresh_identity", default=None)


def refresh_scope(function):
    @wraps(function)
    def run(*args, **kwargs):
        token = _refresh_identity.set({"files": {}})
        try:
            return function(*args, **kwargs)
        finally:
            _refresh_identity.reset(token)
    return run


def _file_hash(path):
    scope = _refresh_identity.get()
    if scope is None:
        return file_hash(path)
    path = Path(path).resolve()
    stat = path.stat()
    signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    cached = scope["files"].get(path)
    if cached is None or cached[0] != signature:
        cached = (signature, file_hash(path))
        scope["files"][path] = cached
    return cached[1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

def inventory(root, folders):
    result = {}
    for folder in folders:
        path = root / folder
        files = path.rglob("*") if path.is_dir() else [path]
        for file in files:
            if file.is_file():
                result[file.relative_to(root).as_posix()] = _file_hash(file)
    return result

def validate_outputs(root, outputs):
    for rel, expected in outputs.items():
        path = (root / rel).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or _file_hash(path) != expected:
            raise CacheBlocked("STALE_CACHE_OUTPUT:"+rel)

def source_identity():
    scope = _refresh_identity.get()
    if scope is not None and "code" in scope:
        return scope["code"]
    package = Path(__file__).resolve().parents[1]
    identity = implementation_hash(sorted(package.rglob("*.py")))
    if scope is not None:
        scope["code"] = identity
    return identity

def final_audit(root):
    """Cheap structural audits run even when expensive rendering is reused."""
    import zipfile
    from xml.etree import ElementTree
    render = read(root / "paper/render-report.json")
    review = read(root / "reviews/review.json")
    from .evidence_freshness import review_is_current
    if not review_is_current(root, review):
        raise CacheBlocked("STALE_REVIEW_SUBJECT")
    if render.get("formal_typesetting", {}).get("status") != "SUCCESS" or not review.get("passed"):
        raise CacheBlocked("FINAL_MODE_REQUIRES_FORMAL_TYPESETTING_AND_REVIEW")
    for relative in ("paper/abstract-consistency.json", "FIGURE_CONSISTENCY.json"):
        if not read(root / relative).get("passed"):
            raise CacheBlocked("FINAL_MODE_CONSISTENCY_FAILED:"+relative)
    with zipfile.ZipFile(render["docx"]["path"]) as archive:
        if archive.testzip() is not None:
            raise CacheBlocked("INVALID_DOCX_CONTAINER")
        ElementTree.fromstring(archive.read("word/document.xml"))
    import fitz
    with fitz.open(render["pdf"]["path"]) as pdf:
        if pdf.page_count < 1 or not any(page.get_text().strip() for page in pdf):
            raise CacheBlocked("INVALID_PDF_STRUCTURE")
        pages = pdf.page_count
    write_json(root / "efficiency/final-audit.json", {"status":"PASS", "pdf_pages":pages,
        "docx_structure":"PASS", "full_review":"PASS", "abstract_figure_consistency":"PASS",
        "submission_authorized":False})

def material(root, node):
    from .material import _aux
    aux = _aux(root)  # Also checks immutable RAW_USER_INSIGHT.
    common = {k: aux[k] for k in ("insight", "formal", "pack")}
    common["source_inputs"] = inventory(root, ["inputs"])
    if node == "paper.claims":
        return {**common, "numbers": aux["numbers"]}
    if node == "figure.artifact":
        return {**common, "numbers": aux["numbers"], "robustness": aux["robustness"]}
    complete = {**common, **{k:v for k,v in aux.items() if k != "equations"}}
    if node != "paper.content":
        complete["paper"] = inventory(root, ["paper/sections.json", "paper/candidate.md", "claims"])
    if node in {"paper.content", "review.findings", "typesetter.render", "delivery.staging"}:
        complete["figure_files"] = inventory(root, ["figures"])
    if node == "delivery.staging":
        complete["render"] = inventory(root, ["paper/render-report.json", "reviews"])
    return complete

def memoized_handler(node, handler, *, mode):
    if mode not in MODES:
        raise ValueError("UNKNOWN_EFFICIENCY_MODE")
    if node not in STAGES:
        return handler
    def invoke(request):
        root = Path(request.inputs["run_dir"]).resolve()
        folder = root / "efficiency"
        path = folder / (node+".json")
        start = time.perf_counter()
        previous = read(path)
        current = json.loads(encoded(material(root, node)))
        identity = {"schema": 2, "code": source_identity(), "environment": environment_identity(),
                    "request_configuration": {k:v for k,v in request.inputs.items() if k != "run_dir"}}
        key = digest({"identity": identity, "material": current})
        if previous:
            if previous.get("record_hash") != digest({k:v for k,v in previous.items() if k != "record_hash"}):
                raise CacheBlocked("CORRUPTED_STAGE_CACHE:"+node)
            # Validate outputs even on a changed input: never bless corruption as a miss.
            validate_outputs(root, previous["outputs"])
            if previous["material"]["insight"] != current["insight"]:
                raise CacheBlocked("NEEDS_HUMAN:RAW_INSIGHT_CHANGED_INVALIDATES_MODEL_EXPERIMENT_CLAIMS_PAPER")
        hit = bool(previous and previous["key"] == key and not (mode == "FINAL_MODE" and node == "review.findings"))
        selected = None
        if hit:
            result = previous["result"]
        else:
            inputs = dict(request.inputs)
            if previous and previous["identity"] == identity and node in {"figure.artifact", "paper.content"}:
                before, after = previous["material"], current
                changed_numbers = {k for k in set(before["numbers"]) | set(after["numbers"]) if before["numbers"].get(k) != after["numbers"].get(k)}
                other = set(before) - {"numbers", "source_inputs", "figures", "figure_files"}
                changed_sources = {k for k in set(before["source_inputs"]) | set(after["source_inputs"]) if before["source_inputs"].get(k) != after["source_inputs"].get(k)}
                changed_figures = {k for k in set(before.get("figure_files", {})) | set(after.get("figure_files", {})) if before.get("figure_files", {}).get(k) != after.get("figure_files", {}).get(k)}
                only_q3_figures = all("fig_q3_times" in Path(k).name or Path(k).name in {"figure-index.json", "figure-consistency.json", "FIGURE_CONSISTENCY.json"} for k in changed_figures)
                if changed_numbers == {"q3_seed0_pooled_sec_per_source"} and only_q3_figures and all(before[k] == after[k] for k in other) and changed_sources <= {"inputs/certified/freeze.json"}:
                    selected = ["fig_q3_times"] if node == "figure.artifact" else sorted(Q3_SECTIONS)
                    inputs["only_figures" if node == "figure.artifact" else "only_sections"] = selected
            before_files = inventory(root, ["figures", "paper", "claims", "reviews", "final", "FIGURE_CONSISTENCY.json"])
            result = handler(SimpleNamespace(inputs=inputs, capability=node, step_id=request.step_id))
            scope = _refresh_identity.get()
            if scope is not None:
                for ref in result.get("evidence", []):
                    scope["files"].pop((root / ref["path"]).resolve(), None)
            after_files = inventory(root, ["figures", "paper", "claims", "reviews", "final", "FIGURE_CONSISTENCY.json"])
            outputs = {k:v for k,v in after_files.items() if before_files.get(k) != v}
            for ref in result.get("evidence", []):
                rel = ref["path"]
                outputs[rel] = _file_hash(root / rel)
            if node == "figure.artifact":
                outputs.update(inventory(root, ["figures", "FIGURE_CONSISTENCY.json"]))
            if node == "paper.content":
                outputs.update(inventory(root, ["paper/sections.json", "paper/candidate.md"]))
                outputs.update(inventory(root, ["paper/abstract-final.md", "paper/abstract-fact-sheet.json", "paper/abstract-consistency.json", "ABSTRACT_FACT_SHEET.json", "ABSTRACT_CONSISTENCY.json"]))
            if result.get("status") == "SUCCESS":
                record = {"identity": identity, "key": key, "material": current, "result": result, "outputs": outputs}
                record["record_hash"] = digest(record)
                write_json(path, record)
        if mode == "FINAL_MODE" and node == "typesetter.render":
            final_audit(root)
        event = {"node": node, "cache": "HIT" if hit else "MISS", "provider_calls": 0 if hit else 1,
                 "llm_calls": 0, "input_tokens": 0, "output_tokens": 0, "context_bytes": len(json.dumps(request.inputs, ensure_ascii=False).encode("utf-8")),
                 "selected": selected, "status": result.get("status"), "wall_time": time.perf_counter()-start}
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False)+"\n")
        write_json(folder / "compact-state.json", compact_state(goal="traceable candidate", stage=node,
            task="reuse verified artifacts", verified_facts=[], gaps=[], blockers=[] if result.get("status")=="SUCCESS" else [result.get("status")],
            artifacts=[{"path": k, "hash":v} for k,v in (previous.get("outputs", {}) if hit else outputs).items()], next_action="existing runtime next step"))
        write_json(folder / "dependencies.json", {"dependencies":DEPENDENCIES,
            "selective_numeric_support":{"q3_seed0_pooled_sec_per_source":sorted(Q3_SECTIONS)},
            "unknown_changes":"conservative full affected handler recompute"})
        return result
    return invoke

