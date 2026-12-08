"""Opt-in content-addressed reuse and selective context, not a second runtime."""
from __future__ import annotations

import hashlib
import json
import platform
import os
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from ..core.io import digest, encoded, file_hash

SCHEMA = 1
DEEP_REASONS = frozenset({'AMBIGUITY', 'MODEL_FORK', 'EVIDENCE_CONFLICT',
    'MECHANISM_NOT_UNDERSTOOD', 'INSIGHT_CONFLICT', 'MAJOR_REVIEW_BLOCKER', 'NEEDS_HUMAN'})


def implementation_hash(paths: list[Path]) -> str:
    return digest([(p.name, file_hash(p)) for p in sorted(paths)])


def environment_identity() -> dict[str, str]:
    from importlib.metadata import version, PackageNotFoundError
    packages = {}
    for name in ('numpy', 'scipy', 'matplotlib', 'python-docx', 'jsonschema'):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = 'UNAVAILABLE'
    return {'python': platform.python_version(), 'platform': platform.platform(), **packages}


class CacheBlocked(ValueError):
    pass


class ArtifactCache:
    """Every hit rechecks input identity, payload digest and the caller's verifier.

    No failed/provisional result is admitted. Corrupt entries fail closed; they
    are retained for inspection rather than overwritten. Paths/run IDs are not
    automatic dependencies: the caller provides effective source hashes.
    """
    def __init__(self, root: Path):
        self.root = Path(root)
        self.events: list[dict[str, Any]] = []

    def call(self, node: str, inputs: Any, *, version: str,
             compute: Callable[[], Any], verify: Callable[[Any], bool],
             provenance: Any, environment: Any = None) -> Any:
        descriptor = {'schema': SCHEMA, 'node': node, 'inputs': inputs,
                      'version': version, 'environment': environment_identity() if environment is None else environment, 'provenance': provenance}
        descriptor = json.loads(encoded(descriptor))
        key = digest(descriptor)
        path = self.root/key[:2]/(key+'.json')
        if path.is_file():
            try:
                record = json.loads(path.read_text(encoding='utf-8'))
                payload = record['payload']
                if (record['descriptor'] != descriptor or record['key'] != key or
                    record['status'] != 'VERIFIED' or digest(payload) != record['payload_hash'] or not verify(payload)):
                    raise CacheBlocked('CORRUPTED_OR_STALE_CACHE:'+node)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                self.events.append({'node': node, 'status': 'BLOCK', 'key': key})
                raise CacheBlocked('CORRUPTED_OR_STALE_CACHE:'+node) from exc
            self.events.append({'node': node, 'status': 'HIT', 'key': key})
            return payload
        payload = compute()
        # Verify the serialized shape on misses too, so hit behavior is identical.
        payload = json.loads(encoded(payload))
        if not verify(payload):
            self.events.append({'node': node, 'status': 'REJECT', 'key': key})
            raise CacheBlocked('UNVERIFIED_RESULT_NOT_CACHEABLE:'+node)
        record = {'descriptor': descriptor, 'key': key, 'status': 'VERIFIED',
                  'payload': payload, 'payload_hash': digest(payload)}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.'+uuid4().hex+'.tmp')
        temporary.write_bytes(encoded(record))
        # Content key is immutable. Concurrent equivalent writers are harmless;
        # non-deterministic differing writers are rejected instead of last-wins.
        try:
            os.link(temporary, path)  # Atomic publish; never overwrite another writer.
        except FileExistsError:
            other = json.loads(path.read_text(encoding='utf-8'))
            if other != record:
                raise CacheBlocked('CACHE_WRITE_CONFLICT:'+node)
        finally:
            temporary.unlink()
        self.events.append({'node': node, 'status': 'MISS', 'key': key})
        return payload


def invalidated_nodes(dependencies: dict[str, list[str]], changed: set[str]) -> set[str]:
    result = set(changed)
    while True:
        extra = {node for node, upstream in dependencies.items() if result.intersection(upstream)}
        if extra <= result:
            return result
        result.update(extra)


def artifact_ref(path: Path, *, artifact_id: str, status: str, provenance: Any) -> dict[str, Any]:
    return {'artifact_id': artifact_id, 'source': str(path), 'hash': file_hash(path),
            'schema_version': SCHEMA, 'status': status, 'provenance': provenance}


def select_context(refs: list[dict[str, Any]], *, fragments: dict[str, str],
                   constraints: list[str], max_bytes: int = 24000) -> dict[str, Any]:
    """Select explicitly bound fragments, never truncate mandatory constraints."""
    selected = []
    for ref in refs:
        ident = ref['artifact_id']
        if ident not in fragments:
            continue
        path = Path(ref['source'])
        if file_hash(path) != ref['hash']:
            raise CacheBlocked('STALE_CONTEXT_SOURCE:'+ident)
        fragment = fragments[ident]
        if fragment not in path.read_text(encoding='utf-8'):
            raise CacheBlocked('FRAGMENT_NOT_IN_SOURCE:'+ident)
        selected.append({**ref, 'fragment': fragment})
    if {r['artifact_id'] for r in selected} != set(fragments):
        raise CacheBlocked('CONTEXT_ARTIFACT_MISSING')
    payload = {'schema_version': SCHEMA, 'artifacts': selected, 'mandatory_constraints': constraints}
    size = len(encoded(payload))
    if size > max_bytes:
        raise CacheBlocked('NEEDS_HUMAN:MINIMUM_SUFFICIENT_CONTEXT_EXCEEDS_BUDGET')
    return {**payload, 'context_bytes': size, 'context_items': len(selected)}


def compact_state(*, goal: str, stage: str, task: str, verified_facts: list[str],
                  gaps: list[str], blockers: list[str], artifacts: list[dict], next_action: str) -> dict:
    return dict(GOAL=goal, CURRENT_STAGE=stage, ACTIVE_TASK=task, VERIFIED_FACTS=verified_facts,
                OPEN_GAPS=gaps, BLOCKERS=blockers, RELEVANT_ARTIFACTS=artifacts, NEXT_ACTION=next_action)


def reasoning_path(findings: list[str]) -> str:
    return 'DEEP_PATH' if DEEP_REASONS.intersection(findings) else 'FAST_PATH'
