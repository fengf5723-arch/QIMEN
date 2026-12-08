"""Task-guided retrieval for the host; not a model or an attention controller.

The caller supplies a bounded, hash-bound catalog and the host's sufficiency
verdict. Concept labels and term overlap are a transparent semantic proxy,
not embeddings or access to transformer attention. No repository crawl occurs.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import hashlib
import math
import re
import time
from copy import deepcopy
from types import MappingProxyType
from typing import Any
from .efficiency import CacheBlocked, encoded

STATE_FIELDS = ("CURRENT_GOAL", "CURRENT_BLOCKER", "CHANGED_FILES", "RELEVANT_DOMAIN",
                "REQUIRED_EVIDENCE", "FORBIDDEN_AREAS")

@dataclass(frozen=True)
class Fragment:
    id: str
    source: str
    sha256: str
    start_line: int
    end_line: int
    summary: str
    concepts: tuple[str, ...] = ()
    domain: str = ""
    provides: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    verified: bool = False
    active_module: bool = False
    age_days: float = 0
    historical: bool = False
    superseded_by: str = ""

def terms(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9_]+", text.lower()))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        words.update(run[i:i+2] for i in range(max(1, len(run)-1)))
    return words

def overlap(query: str, description: str) -> float:
    query_terms = terms(query)
    return len(query_terms & terms(description)) / max(1, len(query_terms))

class ContextSelection:
    """Small retrieval session. A true verdict closes further context loading.

    Required evidence and transitive upstream dependencies are coverage guards,
    not scientific proof. The host still assesses the meaning of the evidence.
    Never use catalog metadata to promote provisional results into verified ones.
    """
    def __init__(self, *, root: Path, state: dict[str, Any], catalog: list[Fragment],
                 max_context_bytes: int = 24000,
                 critical_dependencies: dict[str, tuple[str, ...]] | None = None):
        if set(state) != set(STATE_FIELDS) or not isinstance(state["CURRENT_GOAL"], str) or not state["CURRENT_GOAL"].strip():
            raise ValueError("EXPLICIT_TASK_STATE_REQUIRED")
        if not isinstance(state["CURRENT_BLOCKER"], str) or not isinstance(state["RELEVANT_DOMAIN"], str):
            raise ValueError("INVALID_TASK_STATE")
        for field in ("CHANGED_FILES", "REQUIRED_EVIDENCE", "FORBIDDEN_AREAS"):
            if not isinstance(state[field], list) or any(not isinstance(x, str) or not x.strip() for x in state[field]):
                raise ValueError("INVALID_TASK_STATE:"+field)
        self.root = Path(root).resolve()
        self._state = deepcopy(state)
        self.catalog = MappingProxyType({item.id:item for item in catalog})
        self.critical_dependencies = MappingProxyType({k:tuple(v) for k,v in (critical_dependencies or {}).items()})
        if len(self.catalog) != len(catalog):
            raise ValueError("DUPLICATE_FRAGMENT_ID")
        for item in catalog:
            if not item.id or item.start_line < 1 or item.end_line < item.start_line or not re.fullmatch(r"[0-9a-f]{64}",item.sha256) or not math.isfinite(item.age_days) or item.age_days < 0:
                raise ValueError("INVALID_FRAGMENT_METADATA")
        self.max_bytes = max_context_bytes
        self._loaded: dict[str, dict] = {}
        self.searched = 0
        self.files: set[str] = set()
        self.validation_bytes = 0
        self.elapsed = 0.0
        self.context_bytes = 0
        self._closed = False
        self.pending: list[str] = []
        self.started = False
        self.verdicts: list[dict] = []

    @property
    def state(self):
        return deepcopy(self._state)

    @property
    def closed(self):
        return self._closed

    @property
    def loaded(self):
        return deepcopy(self._loaded)

    def clarification_gaps(self) -> list[str]:
        vague = bool(re.search(r"这块|这部分|为什么.*效果不好|怎么.*不行", self._state["CURRENT_GOAL"]))
        if not self._state["REQUIRED_EVIDENCE"] and (vague or (not self._state["RELEVANT_DOMAIN"].strip() and not any(f.active_module for f in self.catalog.values()))):
            return ["CLARIFICATION:哪个模块？", "CLARIFICATION:哪个指标？", "CLARIFICATION:哪个实验？", "CLARIFICATION:哪个版本？"]
        return []

    def path(self, item: Fragment) -> Path:
        return (self.root / item.source).resolve()

    def allowed(self, item: Fragment) -> bool:
        if item.superseded_by:
            return False
        path = self.path(item)
        if not path.is_relative_to(self.root):
            return False
        return not any(path == (self.root / area).resolve() or path.is_relative_to((self.root / area).resolve())
                       for area in self.state["FORBIDDEN_AREAS"])

    def ranking(self) -> list[dict]:
        goal, blocker = self.state["CURRENT_GOAL"], self.state["CURRENT_BLOCKER"]
        direct = {f.id for f in self.catalog.values() if set(f.provides)&set(self.state["REQUIRED_EVIDENCE"])}
        related = set(direct)
        for item in self.catalog.values():
            if item.id in direct:
                related.update(item.upstream)
            if set(item.upstream)&direct:
                related.add(item.id)
        changed = {(self.root / p).resolve() for p in self.state["CHANGED_FILES"]}
        ranked = []
        for item in self.catalog.values():
            if not self.allowed(item):
                continue
            text = " ".join((item.summary, *item.concepts))
            features = {
                "goal_relevance_proxy": 6*overlap(goal,text),
                "blocker_relation": 8*overlap(blocker,text),
                "required_evidence": 6*bool(set(item.provides)&set(self.state["REQUIRED_EVIDENCE"])),
                "dependency_relation": 3*(item.id in related),
                "changed_file": 3*(self.path(item) in changed),
                "recent": 1/(1+item.age_days/30),
                "verified": 2*item.verified,
                "active_module": 2*item.active_module,
                "domain": 2*(item.domain == self.state["RELEVANT_DOMAIN"]),
                "history_penalty": -4*item.historical}
            ranked.append({"id":item.id,"score":sum(features.values()),"features":features})
        return sorted(ranked,key=lambda r:(-r["score"],r["id"]))

    def _load(self, ids: list[str]) -> dict:
        start = time.perf_counter()
        items = []
        try:
            for ident in ids:
                item = self.catalog[ident]
                if not self.allowed(item):
                    raise CacheBlocked("FORBIDDEN_CONTEXT:"+ident)
                path = self.path(item)
                data = path.read_bytes()
                self.files.add(str(path)); self.validation_bytes += len(data)
                if hashlib.sha256(data).hexdigest() != item.sha256:
                    raise CacheBlocked("STALE_CONTEXT_SOURCE:"+ident)
                if re.search(r"(?m)^> SUPERSEDED", data[:4096].decode("utf-8",errors="replace")):
                    raise CacheBlocked("SUPERSEDED_CONTEXT:"+ident)
                lines = data.decode("utf-8").splitlines(keepends=True)
                if item.end_line > len(lines):
                    raise CacheBlocked("INVALID_FRAGMENT_RANGE:"+ident)
                items.append({"id":ident,"source":str(path),"sha256":item.sha256,
                    "start_line":item.start_line,"end_line":item.end_line,
                    "verified_metadata":item.verified,"provides":list(item.provides),
                    "upstream":list(item.upstream),"text":"".join(lines[item.start_line-1:item.end_line])})
            previous = dict(self._loaded)
            self._loaded.update({i["id"]:deepcopy(i) for i in items})
            packet = {"state":self.state,"fragments":items,"coverage_gaps":self.gaps(),
                      "SUFFICIENT_CONTEXT":None,"verdict_source":"AWAITING_HOST"}
            size = len(encoded(packet))
            if self.context_bytes + size > self.max_bytes:
                self._loaded = previous
                raise CacheBlocked("MISSING_CONTEXT:REQUIRED_MATERIAL_EXCEEDS_BUDGET")
            self.context_bytes += size
            return packet
        finally:
            self.elapsed += time.perf_counter()-start

    def initial(self, *, limit: int = 5) -> dict:
        if self.started or self.closed:
            raise CacheBlocked("INITIAL_CONTEXT_ALREADY_REQUESTED")
        if not 3 <= limit <= 8:
            raise ValueError("INITIAL_LIMIT_MUST_BE_3_TO_8")
        self.started = True; self.searched += 1
        if self.clarification_gaps():
            self.searched -= 1
            return self._load([])
        start = time.perf_counter()
        ranked = self.ranking()
        self.elapsed += time.perf_counter()-start
        return self._load([r["id"] for r in ranked[:limit]])

    def gaps(self) -> list[str]:
        covered = {e for item in self.loaded.values() for e in item["provides"]}
        missing = (set(self.state["REQUIRED_EVIDENCE"])-covered) | set(self.clarification_gaps())
        visit = list(self.loaded); seen = set()
        while visit:
            ident = visit.pop()
            if ident in seen:
                continue
            seen.add(ident)
            item = self.catalog.get(ident)
            if item is None:
                missing.add("dependency:"+ident)
                continue
            for actual in self.critical_dependencies.get(ident, ()):
                if actual not in item.upstream:
                    missing.add("UNDECLARED_CRITICAL_DEPENDENCY:"+actual)
                if actual not in self.loaded:
                    missing.add("dependency:"+actual)
                visit.append(actual)
            for upstream in item.upstream:
                if upstream not in self.loaded:
                    missing.add("dependency:"+upstream)
                visit.append(upstream)
        return sorted(missing)

    def verdict(self, *, sufficient: bool, missing: list[str], reason: str) -> dict:
        if not self.started or self.closed or not isinstance(sufficient,bool) or not reason.strip():
            raise ValueError("INVALID_HOST_VERDICT")
        if not isinstance(missing,list) or any(not isinstance(x,str) or not x.strip() for x in missing):
            raise ValueError("EXPLICIT_MISSING_CONTEXT_REQUIRED")
        if not sufficient and not missing:
            raise ValueError("EXPLICIT_MISSING_CONTEXT_REQUIRED")
        gaps = sorted(set(self.gaps()) | set(missing))
        accepted = sufficient and not gaps
        if accepted:
            start = time.perf_counter()
            try:
                for source in {x["source"] for x in self.loaded.values()}:
                    data = Path(source).read_bytes()
                    self.validation_bytes += len(data)
                    expected = {x["sha256"] for x in self.loaded.values() if x["source"] == source}
                    if expected != {hashlib.sha256(data).hexdigest()}:
                        raise CacheBlocked("STALE_CONTEXT_BEFORE_EXECUTION:"+source)
            finally:
                self.elapsed += time.perf_counter()-start
        row = {"SUFFICIENT_CONTEXT":accepted,"HOST_SUFFICIENT_CONTEXT":sufficient,
               "MISSING_CONTEXT":gaps,"reason":reason,"verdict_source":"HOST"}
        self.pending = gaps; self._closed = accepted; self.verdicts.append(deepcopy(row))
        return deepcopy(row)

    def expand(self, *, limit: int = 5) -> dict:
        if self.closed:
            return {"state":self.state,"fragments":[],"SUFFICIENT_CONTEXT":True,"stopped":True}
        if not self.pending or not 1 <= limit <= 8:
            raise ValueError("MISSING_CONTEXT_VERDICT_REQUIRED")
        if any(x.startswith("CLARIFICATION:") for x in self.pending):
            return {"state":self.state,"fragments":[],"SUFFICIENT_CONTEXT":False,
                    "MISSING_CONTEXT":list(self.pending),"stop_reason":"CLARIFICATION_REQUIRED"}
        self.searched += 1
        start = time.perf_counter()
        dependencies = {x.removeprefix("dependency:") for x in self.pending if x.startswith("dependency:")}
        ranked = self.ranking()
        ids = [r["id"] for r in ranked if r["id"] not in self.loaded and
               (r["id"] in dependencies or set(self.catalog[r["id"]].provides)&set(self.pending))]
        self.elapsed += time.perf_counter()-start
        packet = self._load(ids[:limit])
        if not ids:
            packet["stop_reason"] = "MISSING_CONTEXT_NOT_IN_ALLOWED_CATALOG"
        return packet

    def metrics(self) -> dict:
        return {"FILES_READ":len(self.files),"FRAGMENTS_READ":len(self.loaded),
                "CONTEXT_BYTES":self.context_bytes,"SEARCH_CALLS":self.searched,
                "WALL_TIME":self.elapsed,"SOURCE_VALIDATION_BYTES":self.validation_bytes,
                "TOKENS":None,"TOKEN_TELEMETRY":"UNAVAILABLE"}
