"""Live Nature literature search → citation verify → QIMEN handoff.

Nature is invoked read-only via its published ``academic_search.py`` fallback
script.  QIMEN never imports a Nature module.  Unverified DOIs never enter the
formal reference list.
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..contracts.handoff import verify_handoff, write_manifest
from ..contracts.nature_provider import (
    nature_handoff,
    nature_handoff_location,
    nature_provider,
    nature_registry,
    register_nature_producer,
)
from .io import utc_now, write_json, write_text


METHOD_QUERIES = (
    "smallest enclosing disk Welzl",
    "rollout algorithms combinatorial optimization Bertsekas",
    "Jung theorem smallest enclosing circle",
    "bounded-error set membership estimation",
    "radio direction finding bearing measurement error",
    "sensor coverage path planning disk covering",
)


def nature_search_script() -> Path | None:
    try:
        provider = nature_provider()
        skill = provider.resolve_skill("literature.search")
    except Exception:
        return None
    if skill is None:
        return None
    candidate = Path(skill.location) / "scripts" / "academic_search.py"
    return candidate if candidate.is_file() else None


def run_nature_search(query: str, *, limit: int = 5, timeout: int = 45, cache=None, source_revision: str | None = None) -> dict[str, Any]:
    script = nature_search_script()
    if cache is not None and script is not None:
        from ..agent.efficiency import CacheBlocked, file_hash
        from datetime import date
        computed = []
        def compute():
            value = run_nature_search(query, limit=limit, timeout=timeout)
            computed.append(value)
            return value
        try:
            return cache.call("nature.search", {"query": query, "limit": limit},
                version=file_hash(script), environment={"python": sys.version},
                provenance={"provider": "nature", "revision": source_revision or date.today().isoformat()},
                compute=compute, verify=lambda p: p.get("status") == "SUCCESS" and bool(p.get("hits")))
        except CacheBlocked as exc:
            if str(exc).startswith("UNVERIFIED_RESULT_NOT_CACHEABLE:") and computed:
                return computed[0]
            raise
    if script is None:
        return {"status": "UNAVAILABLE", "query": query, "hits": [], "error": "NATURE_SEARCH_SCRIPT_MISSING"}
    completed = subprocess.run(
        [sys.executable, str(script), query, "--limit", str(limit)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    hits: list[dict[str, Any]] = []
    if completed.returncode == 0 and completed.stdout.strip():
        try:
            payload = json.loads(completed.stdout)
            if isinstance(payload, list):
                hits = [item for item in payload if isinstance(item, dict)]
        except json.JSONDecodeError:
            return {
                "status": "PARTIAL",
                "query": query,
                "hits": [],
                "error": "NATURE_OUTPUT_NOT_JSON",
                "stderr": (completed.stderr or "")[-400:],
            }
    status = "SUCCESS" if hits else ("EMPTY" if completed.returncode == 0 else "ERROR")
    return {
        "status": status,
        "query": query,
        "hits": hits,
        "returncode": completed.returncode,
        "stderr": (completed.stderr or "")[-400:],
        "script": str(script),
    }


def verify_doi(doi: str, *, timeout: int = 20, cache=None, source_revision: str | None = None) -> dict[str, Any]:
    doi = (doi or "").replace("https://doi.org/", "").strip()
    if cache is not None and doi:
        from ..agent.efficiency import CacheBlocked, file_hash
        from datetime import date
        computed = []
        def compute():
            value = verify_doi(doi, timeout=timeout)
            computed.append(value)
            return value
        try:
            return cache.call("nature.doi_read", {"doi": doi}, version=file_hash(Path(__file__)),
                environment={"python": sys.version}, provenance={"provider": "crossref", "revision": source_revision or date.today().isoformat()},
                compute=compute, verify=lambda p: p.get("verified") is True and p.get("doi") == doi and bool(p.get("title")))
        except CacheBlocked as exc:
            if str(exc).startswith("UNVERIFIED_RESULT_NOT_CACHEABLE:") and computed:
                return computed[0]
            raise
    if not doi:
        return {"doi": doi, "verified": False, "reason": "DOI_MISSING"}
    url = "https://api.crossref.org/works/" + urllib.request.quote(doi)
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "QIMEN-paper-agent/phase6"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        message = data.get("message") if isinstance(data, dict) else {}
        title = ""
        if isinstance(message, dict):
            titles = message.get("title") or []
            title = titles[0] if titles else ""
        return {"doi": doi, "verified": True, "reason": "CROSSREF_200", "title": title}
    except urllib.error.HTTPError as exc:
        return {"doi": doi, "verified": False, "reason": f"HTTP_{exc.code}"}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"doi": doi, "verified": False, "reason": type(exc).__name__}


def refuse_pretty_text_without_evidence(text: str, citation_id: str | None) -> str | None:
    if text.strip() and not citation_id:
        return "NATURE_RECORD_WITHOUT_CITATION"
    return None


def search_and_verify(run_dir: Path, *, queries: tuple[str, ...] = METHOD_QUERIES, cache=None, source_revision: str | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir)
    folder = run_dir / "literature"
    folder.mkdir(parents=True, exist_ok=True)
    searches = []
    verified: list[dict[str, Any]] = []
    unverified: list[dict[str, Any]] = []
    empty_queries: list[str] = []
    for query in queries:
        result = run_nature_search(query, cache=cache, source_revision=source_revision) if cache is not None else run_nature_search(query)
        searches.append(result)
        if result["status"] == "EMPTY":
            empty_queries.append(query)
        for hit in result.get("hits") or []:
            doi = str(hit.get("doi") or "")
            check = verify_doi(doi, cache=cache, source_revision=source_revision) if cache is not None else verify_doi(doi)
            row = {**hit, "verification": check, "query": query}
            if check.get("verified"):
                verified.append(row)
            else:
                unverified.append(row)
    raw_lines = ["# Nature academic-search raw capture", ""]
    for item in searches:
        raw_lines.append(f"## query: {item.get('query')}")
        raw_lines.append(f"status: {item.get('status')}")
        raw_lines.append(json.dumps(item.get("hits") or [], ensure_ascii=False)[:4000])
        raw_lines.append("")
    raw_path = folder / "nature-raw-search.md"
    write_text(raw_path, "\n".join(raw_lines))
    records = []
    by_query: dict[str, list[dict[str, Any]]] = {}
    for row in verified:
        by_query.setdefault(str(row.get("query") or ""), []).append(row)
    selected: list[dict[str, Any]] = []
    while len(selected) < 8:
        progressed = False
        for query in queries:
            bucket = by_query.get(query) or []
            if bucket:
                selected.append(bucket.pop(0))
                progressed = True
                if len(selected) >= 8:
                    break
        if not progressed:
            break
    for index, row in enumerate(selected, start=1):
        relative = f"literature/records/E{index:02d}.json"
        write_json(run_dir / relative, {
            "id": f"E{index:02d}",
            "doi": row.get("doi"),
            "title": row.get("title"),
            "year": row.get("year"),
            "authors": row.get("authors"),
            "query": row.get("query"),
            "verification": row.get("verification"),
        })
        records.append({
            "id": f"E{index:02d}",
            "path": relative,
            "citation_id": row.get("doi"),
            "doi": row.get("doi"),
            "title": row.get("title") or (row.get("verification") or {}).get("title"),
            "year": row.get("year"),
            "authors": row.get("authors"),
            "query": row.get("query"),
            "source": "nature-academic-search+crossref",
            "confidence": "C",
        })
    payload = {
        "schema_version": 1,
        "live_search": True,
        "searches": [{"query": item.get("query"), "status": item.get("status"), "n_hits": len(item.get("hits") or [])} for item in searches],
        "verified_count": len(verified),
        "unverified_count": len(unverified),
        "empty_queries": empty_queries,
        "unverified": [{"doi": item.get("doi"), "reason": (item.get("verification") or {}).get("reason")} for item in unverified[:12]],
        "formal_reference_ids": [item["id"] for item in records],
        "records": records,
        "pretty_text_without_citation": refuse_pretty_text_without_evidence("a polished paragraph", None),
    }
    write_json(folder / "live-search.json", payload)
    handoff_status = None
    if records:
        try:
            register_nature_producer()
            provider = nature_provider()
            skill = provider.resolve_skill("literature.search")
            if skill is not None:
                claims = [{
                    "claim_id": "LIT-METHOD",
                    "statement": "method literature supports covering certificates and rollout as background, not as Q3 optimality",
                    "strength": "C",
                    "evidence_ids": [records[0]["id"]],
                    "artifact_ids": [],
                }]
                manifest = nature_handoff(
                    run_dir,
                    capability="literature.search",
                    skill=skill,
                    raw_output=raw_path,
                    records=records,
                    claims=claims,
                    confidence="C",
                    handoff_id="handoff-literaturelive",
                )
                dest = nature_handoff_location(run_dir, manifest)
                write_manifest(run_dir, dest.parent, manifest, dest.name)
                verdict = verify_handoff(
                    run_dir, dest, purpose="review", registry=nature_registry()
                )
                payload["handoff"] = dest.as_posix()
                payload["verify_handoff"] = {
                    "verification_status": verdict.get("verification_status"),
                    "passed": verdict.get("passed"),
                    "findings": verdict.get("findings"),
                }
                handoff_status = verdict.get("verification_status")
                write_json(folder / "live-search.json", payload)
        except Exception as exc:
            payload["handoff_error"] = type(exc).__name__ + ":" + str(exc)
            write_json(folder / "live-search.json", payload)
    status = "SUCCESS" if records else "PARTIAL"
    return {**payload, "status": status, "records": records, "handoff_status": handoff_status, "created_at": utc_now()}
