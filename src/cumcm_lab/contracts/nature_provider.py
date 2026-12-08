"""Nature Skills as a QIMEN capability provider.

Nature is a read-only third-party skill pack.  It publishes declarative
metadata (``manifest.yaml`` + ``SKILL.md``) and no programmatic entry point, so
QIMEN integrates it the only way the contract allows:

* as a *capability provider* discovered through QIMEN's existing Nature
  discovery (never by importing Nature, assuming its directory layout, or
  depending on one of its script file names);
* as a *handoff producer* whose output is a normal, verifiable handoff that
  still has to pass QIMEN evidence, trust, review and delivery gates.

Nature raw output and the QIMEN-normalized records are stored separately, and
every record keeps its provenance (provider, skill, source, timestamp,
evidence id, citation id, confidence, raw vs normalized).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .capability import Capability, ProviderAvailability, ProviderDescription
from .handoff import (
    HandoffProducer,
    build_handoff,
    reference_integrity,
    register_producer,
)

PROVIDER_ID = "nature-skills"

#: QIMEN capability → Nature skills that can serve it.  The Nature side is a
#: list because several skills may cover one capability; the adapter picks the
#: first one that is actually installed.
CAPABILITY_SKILLS: dict[str, tuple[str, ...]] = {
    "literature.search": ("nature-academic-search", "nature-literature-pipeline"),
    "literature.verify-citation": ("nature-ref-verifier", "nature-citation"),
    "literature.read-paper": ("nature-reader", "nature-paper-card"),
    "writing.compose": ("nature-writing",),
    "writing.polish": ("nature-polishing",),
    "writing.response-to-reviewers": ("nature-response",),
    "figure.style-transfer": ("nature-figure",),
    "statistics.reporting-audit": ("nature-statistics",),
    "review.mock-peer-review": ("nature-reviewer",),
}

#: Capabilities where QIMEN already owns the authority and Nature may only
#: propose candidates (recorded so a reader cannot mistake the ownership).
CANDIDATE_ONLY_CAPABILITIES: tuple[str, ...] = (
    "writing.compose",
    "writing.polish",
    "writing.response-to-reviewers",
    "figure.style-transfer",
    "statistics.reporting-audit",
    "review.mock-peer-review",
)

#: Skills the legacy outbound path can hand off to.  Mirrors
#: ``nature_adapter.NATURE_SKILLS``; ``tests/test_nature_path_unification.py``
#: asserts the two lists stay in sync so the single discovery authority below
#: cannot silently fall behind the compatibility layer.
LEGACY_HANDOFF_SKILLS: tuple[str, ...] = (
    "nature-writing",
    "nature-polishing",
    "nature-figure",
    "nature-reviewer",
    "nature-reader",
    "nature-citation",
    "nature-shared",
)

#: Capabilities whose handoff must carry at least one citable literature record.
LITERATURE_CAPABILITIES: tuple[str, ...] = (
    "literature.search",
    "literature.verify-citation",
    "literature.read-paper",
)

ALL_NATURE_SKILLS: tuple[str, ...] = tuple(
    sorted({skill for skills in CAPABILITY_SKILLS.values() for skill in skills}
           | set(LEGACY_HANDOFF_SKILLS))
)

HANDOFF_SUBDIRECTORY = "nature-handoffs"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class NatureSkill:
    """One discovered Nature skill with its declared metadata."""

    name: str
    location: Path
    version: str
    manifest_present: bool


class NatureSkillsProvider:
    """Capability provider backed by real Nature discovery results."""

    def __init__(self, discovery: dict[str, Any], *, version: str = "unreported") -> None:
        self.discovery = discovery
        self.version = version
        self.skills: dict[str, NatureSkill] = {}
        for record in discovery.get("skills", []):
            if not isinstance(record, dict) or record.get("available") is not True:
                continue
            location = record.get("location")
            if not location:
                continue
            path = Path(location)
            self.skills[str(record.get("skill_name"))] = NatureSkill(
                name=str(record.get("skill_name")),
                location=path,
                version=str(record.get("version_or_commit") or "unreported"),
                manifest_present=(path / "manifest.yaml").is_file(),
            )

    # --- CapabilityProvider -------------------------------------------------
    def describe(self) -> ProviderDescription:
        return ProviderDescription(
            provider_id=PROVIDER_ID,
            kind="external",
            capabilities=tuple(sorted(CAPABILITY_SKILLS)),
            version=self.version,
            optional=True,
            source=str(self.discovery.get("search_roots", [""])[0]) if self.discovery.get("search_roots") else "unresolved",
        )

    def availability(self) -> ProviderAvailability:
        declared = ALL_NATURE_SKILLS
        missing = tuple(name for name in declared if name not in self.skills)
        if not self.skills:
            return ProviderAvailability(
                provider_id=PROVIDER_ID, status="UNAVAILABLE",
                reason="NATURE_SKILLS_NOT_INSTALLED", missing=missing)
        if missing:
            return ProviderAvailability(
                provider_id=PROVIDER_ID, status="PARTIAL",
                reason="NATURE_SKILLS_PARTIALLY_INSTALLED", missing=missing)
        return ProviderAvailability(provider_id=PROVIDER_ID, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        if name not in CAPABILITY_SKILLS:
            return None
        backing = [skill for skill in CAPABILITY_SKILLS[name] if skill in self.skills]
        return Capability(
            name=name,
            version=self.version,
            description="served by " + ", ".join(backing) if backing else "no installed Nature skill",
            produces=("nature-raw-output", "normalized-records"),
            requires_human_review=True,
        )

    # --- provider-specific helpers -----------------------------------------
    def skill_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.skills))

    def skill(self, name: str) -> NatureSkill | None:
        return self.skills.get(name)

    def resolve_skill(self, capability: str) -> NatureSkill | None:
        for name in CAPABILITY_SKILLS.get(capability, ()):
            if name in self.skills:
                return self.skills[name]
        return None

    def capability_availability(self, capability: str) -> ProviderAvailability:
        if capability not in CAPABILITY_SKILLS:
            return ProviderAvailability(provider_id=PROVIDER_ID, status="UNAVAILABLE",
                                        reason="UNKNOWN_CAPABILITY")
        skill = self.resolve_skill(capability)
        if skill is None:
            return ProviderAvailability(
                provider_id=PROVIDER_ID, status="UNAVAILABLE",
                reason="NATURE_SKILL_FOR_CAPABILITY_MISSING",
                missing=CAPABILITY_SKILLS[capability])
        return ProviderAvailability(provider_id=PROVIDER_ID, status="AVAILABLE",
                                    reason="served by " + skill.name)


_PROVIDER_CACHE: dict[tuple[str, ...] | None, NatureSkillsProvider] = {}


def _ordered_roots() -> list[Path]:
    """Search roots with versioned plugin installs first.

    QIMEN's original discovery lists a loose ``~/.codex/skills`` directory
    before the versioned plugin cache.  On this machine that loose directory
    holds stale copies (for example ``nature-writing`` 1.0.0 next to the
    installed 1.5.0), so reading it first would silently run outdated Nature
    instructions.  The rule itself is unchanged — only the order is — and only
    for this integration path.
    """

    from ..runtime.nature_discovery import _candidate_skill_roots

    roots = _candidate_skill_roots()
    versioned = [
        root for root in roots
        if "plugins" in root.parts and "cache" in root.parts
    ]
    return versioned + [root for root in roots if root not in versioned]


def nature_provider(roots: list[Path] | None = None) -> NatureSkillsProvider:
    """Build the provider from QIMEN's existing Nature discovery.

    Results are cached per search-root set: discovery is read-only and
    deterministic within a process, and every ``verify_handoff`` asks for it.
    """

    from ..runtime.nature_discovery import discover_nature_skills

    if roots is None:
        resolved_roots = _ordered_roots()
        key: tuple[str, ...] | None = tuple(str(root) for root in resolved_roots)
    else:
        resolved_roots = list(roots)
        key = tuple(str(Path(root).resolve()) for root in resolved_roots)
    cached = _PROVIDER_CACHE.get(key)
    if cached is not None:
        return cached
    discovery = discover_nature_skills(roots=resolved_roots, names=ALL_NATURE_SKILLS)
    versions = {
        str(record.get("version_or_commit"))
        for record in discovery.get("skills", [])
        if isinstance(record, dict) and record.get("available") is True
    }
    version = sorted(versions)[0] if len(versions) == 1 else "mixed" if versions else "unreported"
    provider = NatureSkillsProvider(discovery, version=version)
    _PROVIDER_CACHE[key] = provider
    return provider


# --- handoff production -----------------------------------------------------

def write_record(project: Path, relative: str, payload: Any) -> Path:
    """Materialize a QIMEN-normalized record file and return its path."""

    path = project / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(data, encoding="utf-8", newline="\n")
    return path


def _stamp(project: Path, relative: str) -> dict[str, Any]:
    import hashlib

    data = (project / relative).read_bytes()
    return {"path": relative, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def nature_handoff(
    project: Path,
    *,
    capability: str,
    skill: NatureSkill,
    raw_output: Path,
    records: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    uncertainties: list[str] | None = None,
    conflicts: list[str] | None = None,
    output_artifacts: list[Path] | None = None,
    confidence: str | None = None,
    human_review: dict[str, Any] | None = None,
    handoff_id: str | None = None,
) -> dict[str, Any]:
    """Build a contract-compliant handoff from real Nature output.

    ``raw_output`` is the untouched Nature artifact; every entry of ``records``
    must carry an ``id``, a project-relative ``path``, a ``citation_id`` and a
    ``source``.  Nothing here upgrades a claim: the manifest is only a request
    for QIMEN verification.
    """

    root = Path(project).resolve()
    raw_relative = Path(raw_output).resolve().relative_to(root).as_posix()
    evidence: list[dict[str, Any]] = [
        {**_stamp(root, raw_relative), "id": "nature-raw", "kind": "nature-raw",
         "source": skill.name, "retrieved_at": utc_now()}
    ]
    for record in records:
        if not record.get("id") or not record.get("path"):
            raise ValueError("NATURE_RECORD_INCOMPLETE")
        if not record.get("citation_id"):
            raise ValueError("NATURE_RECORD_WITHOUT_CITATION:" + str(record.get("id")))
        entry = {
            **_stamp(root, record["path"]),
            "id": record["id"],
            "kind": "literature-record",
            "citation_id": record["citation_id"],
            "source": record.get("source", skill.name),
            "retrieved_at": record.get("retrieved_at", utc_now()),
        }
        if record.get("confidence"):
            entry["confidence"] = record["confidence"]
        evidence.append(entry)
    artifacts = [
        {**_stamp(root, Path(path).resolve().relative_to(root).as_posix()), "id": f"artifact-{index + 1}",
         "role": "normalized-output"}
        for index, path in enumerate(output_artifacts or [])
    ]
    return build_handoff(
        producer=PROVIDER_ID,
        capability=capability,
        task_id=handoff_id or ("nature-" + skill.name),
        claims=claims,
        evidence=evidence,
        artifacts=artifacts,
        verification_status="PARTIAL",
        assumptions=[
            "Nature output is treated as external evidence, not as a QIMEN claim",
            "normalized records are reproductions of the raw output and are stored separately",
        ],
        uncertainties=list(uncertainties or []),
        human_review_required=True,
        human_review=dict(human_review or {}),
        capability_version=skill.version,
        producer_payload={
            "skill": skill.name,
            "skill_version": skill.version,
            "skill_location": str(skill.location),
            "capability": capability,
            "candidate_only": capability in CANDIDATE_ONLY_CAPABILITIES,
            "raw_output": raw_relative,
            "normalized_records": [record["id"] for record in records],
            "confidence": confidence,
            "conflicts": list(conflicts or []),
        },
        generation_record={
            "started_at": utc_now(),
            "finished_at": utc_now(),
            "interface": "nature_handoff",
        },
        handoff_id=handoff_id,
    )


def nature_handoff_location(project: Path, manifest: dict[str, Any]) -> Path:
    return Path(project).resolve() / HANDOFF_SUBDIRECTORY / str(manifest["task_id"]) / "handoff-manifest.json"


def nature_revalidate(project: Path, manifest: dict[str, Any], purpose: str,
                      actual_inputs: list[dict[str, Any]]) -> None:
    """Fail-closed re-validation of a Nature handoff by QIMEN.

    Nature never gets to declare its own output verified: this runs before any
    purpose is satisfied and refuses anything it cannot check.
    """

    findings = reference_integrity(project, manifest)
    if findings:
        raise ValueError(findings[0])

    payload = manifest["producer_payload"]
    declared_capability = str(manifest.get("capability") or "")
    if str(payload.get("capability") or "") != declared_capability:
        # Otherwise a producer could declare a light capability in the payload to
        # dodge the stricter evidence rule that its top-level capability implies.
        raise ValueError(
            "CAPABILITY_MISMATCH:" + declared_capability + ":"
            + str(payload.get("capability"))
        )
    if payload.get("conflicts"):
        raise ValueError("EVIDENCE_CONFLICT:" + ";".join(str(item) for item in payload["conflicts"]))
    if not manifest["claims"]:
        raise ValueError("NATURE_HANDOFF_WITHOUT_CLAIMS")
    for claim in manifest["claims"]:
        if not claim["evidence_ids"]:
            raise ValueError("CLAIM_WITHOUT_EVIDENCE:" + claim["claim_id"])
    records = [row for row in manifest["evidence"] if row.get("kind") == "literature-record"]
    capability = str(payload.get("capability") or "")
    if capability in LITERATURE_CAPABILITIES and not records:
        raise ValueError("INVALID_EVIDENCE:no literature record in handoff")
    for row in records:
        if not row.get("citation_id"):
            raise ValueError("INVALID_EVIDENCE_WITHOUT_CITATION:" + str(row.get("id")))

    skill_name = str(payload.get("skill") or "")
    provider = nature_provider()
    if skill_name not in provider.skill_names():
        raise ValueError("NATURE_SKILL_UNAVAILABLE:" + skill_name)
    if payload.get("capability") not in CAPABILITY_SKILLS:
        raise ValueError("UNKNOWN_CAPABILITY:" + str(payload.get("capability")))

    declared = {row["path"] for row in manifest["evidence"] + manifest["artifacts"]}
    for item in actual_inputs:
        if item.get("path") not in declared:
            raise ValueError("UNDECLARED_INPUT:" + str(item.get("path")))


def nature_registry(directories: list[Path] | None = None) -> Any:
    """Registry that includes the Nature provider family.

    Use this wherever a Nature handoff is verified.  ``default_registry()`` is
    intentionally left unchanged so that QIMEN's own behaviour does not vary
    with the presence of a third-party provider family.
    """

    from .capability import default_registry

    registry = default_registry(directories)
    registry.register(nature_provider())
    return registry


def inbound_handoff_from_revision(
    project: Path,
    *,
    origin_handoff_id: str,
    skill_name: str,
    capability: str,
    revision_path: Path,
    locked_paths: list[Path],
    accepted: bool,
    safe_change_count: int,
    rejected_change_count: int,
    findings: list[str] | None = None,
) -> dict[str, Any]:
    """Turn an audited returned revision into an inbound contract handoff.

    This is what joins the two Nature paths: the legacy outbound path locks the
    facts and audits the returned prose, and this function expresses that audit
    result as an inbound handoff so the *same* ``verify_handoff`` entry point
    judges it.  A rejected revision becomes a ``CONFLICT`` handoff rather than a
    passing one, so the failure is recorded instead of being dropped.
    """

    root = Path(project).resolve()
    revision_relative = Path(revision_path).resolve().relative_to(root).as_posix()
    evidence: list[dict[str, Any]] = [
        {**_stamp(root, revision_relative), "id": "revised-draft", "kind": "nature-revision",
         "source": skill_name, "retrieved_at": utc_now()},
    ]
    for index, path in enumerate(locked_paths, start=1):
        relative = Path(path).resolve().relative_to(root).as_posix()
        evidence.append({**_stamp(root, relative), "id": f"locked-{index}",
                         "kind": "locked-input", "source": "qimen-nature-handoff"})
    provider = nature_provider()
    skill = provider.skill(skill_name)
    claims = [{
        "claim_id": "REV-1",
        "statement": "the returned revision respects the locked facts and numbers",
        "strength": "C",
        "evidence_ids": ["revised-draft"],
        "artifact_ids": [],
    }]
    conflicts = [] if accepted else (
        list(findings) or ["NATURE_REVISION_REJECTED_BY_AUDIT"])
    return build_handoff(
        producer=PROVIDER_ID,
        capability=capability,
        task_id=origin_handoff_id,
        claims=claims,
        evidence=evidence,
        artifacts=[],
        verification_status="PARTIAL",
        assumptions=["the locked package was produced by QIMEN before the revision"],
        uncertainties=(
            ["the revision is accepted by the automated audit only; human confirmation is separate"]
            if accepted else
            ["the automated audit rejected this revision: " + "; ".join(conflicts)]
        ),
        human_review_required=True,
        human_review={},
        capability_version=skill.version if skill else "unreported",
        producer_payload={
            "skill": skill_name,
            "skill_version": skill.version if skill else "unreported",
            "skill_location": str(skill.location) if skill else "",
            "capability": capability,
            "direction": "inbound-from-revision",
            "origin_handoff_id": origin_handoff_id,
            "audit_accepted": bool(accepted),
            "safe_change_count": int(safe_change_count),
            "rejected_change_count": int(rejected_change_count),
            "conflicts": conflicts,
        },
        generation_record={
            "started_at": utc_now(),
            "finished_at": utc_now(),
            "interface": "inbound_handoff_from_revision",
        },
    )


def register_nature_producer() -> HandoffProducer:
    """Register the Nature handoff producer (idempotent)."""

    return register_producer(HandoffProducer(
        provider_id=PROVIDER_ID,
        capability="nature-skills.external",
        revalidate=nature_revalidate,
        consumes=("nature-raw-output", "normalized-records"),
        manifest_name="handoff-manifest.json",
        location=nature_handoff_location,
    ))
