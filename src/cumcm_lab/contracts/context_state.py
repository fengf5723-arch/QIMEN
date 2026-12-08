"""Small generated handoff snapshot and source-of-truth consistency checks.

These views are not scientific state writers. Authority stays in each explicitly
designated source; timestamps never select a competing source automatically.
"""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import os
from datetime import datetime, timezone
from ..core.io import digest, file_hash

SCHEMA = 1


def _roots(root: Path) -> dict[str, Path]:
    return {"<REPO_ROOT>": root.resolve(), "<USER_HOME>": Path.home(),
            "<WORKSPACE>": Path(os.environ.get("QIMEN_WORKSPACE_ROOT", str(Path(root.anchor)/"Codex"))),
            "<REPO_PARENT>": root.resolve().parent}


def portable(root: Path, value):
    """Portable generated views; canonical local authorities stay unchanged."""
    if isinstance(value, dict):
        return {portable(root,k):portable(root,v) for k,v in value.items()}
    if isinstance(value, list): return [portable(root,v) for v in value]
    if isinstance(value, str):
        for token, path in _roots(root).items():
            for prefix in {str(path),path.as_posix()}:
                value=value.replace(prefix+"\\",token+"/").replace(prefix+"/",token+"/")
                if value==prefix:value=token
        # Make placeholder suffixes portable too, including Windows-origin paths.
        if value.startswith("<"):value=value.replace("\\","/")
    return value


def local_path(root: Path, value: str) -> Path:
    for token, path in _roots(root).items():
        if value==token:return path
        if value.startswith(token+"/"):return path/value[len(token)+1:]
    if value.startswith("<"):raise ValueError("UNRESOLVED_PATH_PLACEHOLDER")
    return root/value

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def source_value(root: Path, ref: dict):
    path = local_path(root, ref["path"])
    kind = ref.get("format", "json")
    if kind == "sha256":
        return file_hash(path)
    if kind == "toml":
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        value = tomllib.loads(path.read_text(encoding="utf-8"))
    elif kind == "json":
        value = load(path)
    else:
        raise ValueError("UNSUPPORTED_CANONICAL_FORMAT")
    for key in ref.get("pointer", "").strip("/").split("/"):
        if key:
            key = key.replace("~1", "/").replace("~0", "~")
            value = value[int(key)] if isinstance(value,list) else value[key]
    return value

def resolve_facts(root: Path, matrix: dict) -> dict:
    if matrix.get("schema_version") != SCHEMA:
        raise ValueError("UNSUPPORTED_SOURCE_MATRIX_SCHEMA")
    facts = {}
    for row in matrix["facts"]:
        name = row["fact_id"]
        if name in facts or not isinstance(row.get("canonical_source"),dict):
            raise ValueError("CONFLICTING_SOURCE_OF_TRUTH:"+name)
        canonical = row["canonical_source"]
        value = source_value(root, canonical)
        for alias in row.get("other_sources", []):
            role = alias["role"]
            if role not in {"historical_snapshot", "derived", "mirror"}:
                raise ValueError("CONFLICTING_SOURCE_ROLE:"+name)
            if role == "mirror" and source_value(root, alias) != value:
                raise ValueError("CONFLICTING_SOURCE_OF_TRUTH:"+name)
        facts[name] = {"value": value, "canonical_source": canonical,
                       "source_sha256": file_hash(local_path(root, canonical["path"]))}
    return facts

def head(root: Path) -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"],cwd=root,text=True).strip()

def render_current(snapshot: dict) -> str:
    lines = ["# QIMEN CURRENT_STATE", "", "Generated view; run python scripts/check_context_state.py before use.",
        "Do not treat this snapshot as current if the checker reports stale.", "",
        "generated_at: "+snapshot["generated_at"], "HEAD: "+snapshot["HEAD"],
        "manifest identity: "+snapshot["manifest_sha256"],
        "important source fingerprint: "+digest(snapshot["source_hashes"]),
        "latest audit identity: "+snapshot["latest_audit"]["sha256"], "", "## Current facts", ""]
    for key, item in snapshot["facts"].items():
        lines.append("- "+key+": "+json.dumps(item["value"],ensure_ascii=False))
    lines += ["", "## Frozen paths", ""]+["- "+p for p in snapshot["frozen_paths"]]
    lines += ["", "## Next action", "", snapshot["next_action"], "", "Detail evidence: CONTEXT_INDEX.json; expand only named gaps.", ""]
    return "\n".join(lines)

def render_handoff(snapshot: dict) -> str:
    return "# HANDOFF_COMPACT\n\nRead CURRENT_STATE.md and CONTEXT_INDEX.json after the stale checker passes.\n\n"+snapshot["next_action"]+"\n\nFrozen paths: "+"; ".join(snapshot["frozen_paths"])+"\n"

def refresh(root: Path, *, matrix_path: str, latest_audit: str, key_sources: list[str],
            frozen_identities: list[str], frozen_paths: list[str], next_action: str) -> dict:
    root = Path(root).resolve()
    matrix = load(local_path(root, matrix_path))
    snapshot = {"schema_version":SCHEMA,"generated_at":datetime.now(timezone.utc).isoformat(),
        "HEAD":head(root),"manifest_sha256":file_hash(root/"CANONICAL_MANIFEST.json"),
        "source_hashes":{p:file_hash(local_path(root,p)) for p in key_sources},
        "matrix":{"path":matrix_path,"sha256":file_hash(local_path(root,matrix_path))},
        "latest_audit":{"path":latest_audit,"sha256":file_hash(local_path(root,latest_audit))},
        "facts":resolve_facts(root,matrix),
        "frozen_identities":{p:file_hash(local_path(root,p)) for p in frozen_identities},
        "frozen_paths":frozen_paths,"next_action":next_action,
        "catalog":matrix.get("context_catalog",[]),"critical_dependencies":matrix.get("critical_dependencies",{}),
        "history":matrix.get("history",[])}
    snapshot = portable(root, snapshot)
    snapshot["snapshot_hash"] = digest(snapshot)
    (root/"CONTEXT_INDEX.json").write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (root/"CURRENT_STATE.md").write_text(render_current(snapshot),encoding="utf-8")
    (root/"HANDOFF_COMPACT.md").write_text(render_handoff(snapshot),encoding="utf-8")
    return snapshot

def check(root: Path) -> dict:
    root=Path(root).resolve(); reasons=[]
    try:
        s=load(root/"CONTEXT_INDEX.json")
        if s.get("schema_version") != SCHEMA:
            raise ValueError("UNSUPPORTED_CONTEXT_SCHEMA")
        if s.get("snapshot_hash") != digest({k:v for k,v in s.items() if k!="snapshot_hash"}):
            reasons.append("SNAPSHOT_TAMPERED")
        if head(root)!=s["HEAD"]:reasons.append("HEAD_CHANGED")
        if file_hash(root/"CANONICAL_MANIFEST.json")!=s["manifest_sha256"]:reasons.append("MANIFEST_CHANGED")
        for path, expected in s["source_hashes"].items():
            if file_hash(local_path(root,path))!=expected:reasons.append("KEY_SOURCE_CHANGED:"+path)
        for key in ("matrix","latest_audit"):
            if file_hash(local_path(root,s[key]["path"]))!=s[key]["sha256"]:reasons.append(key.upper()+"_CHANGED")
        for path, expected in s["frozen_identities"].items():
            if file_hash(local_path(root,path))!=expected:reasons.append("FREEZE_IDENTITY_CHANGED:"+path)
        current=portable(root,resolve_facts(root,load(local_path(root,s["matrix"]["path"]))))
        if current!=s["facts"]:reasons.append("MAJOR_VERDICT_OR_AUTHORITY_CHANGED")
        if (root/"CURRENT_STATE.md").read_text(encoding="utf-8")!=render_current(s):reasons.append("CURRENT_STATE_VIEW_CHANGED")
        if (root/"HANDOFF_COMPACT.md").read_text(encoding="utf-8")!=render_handoff(s):reasons.append("HANDOFF_VIEW_CHANGED")
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        reasons.append(type(exc).__name__+":"+str(exc))
    return {"CURRENT_STATE_STALE":bool(reasons),"status":"BLOCK" if reasons else "PASS","reasons":reasons}
