"""Internal providers and the external capability vocabulary.

QIMEN's own producers are registered here so that a handoff can always be
traced to a provider that exists inside QIMEN.  External systems are *not*
registered here: they are discovered from descriptors, so QIMEN keeps working
with none of them installed.
"""

from __future__ import annotations

from dataclasses import dataclass

from .provider_types import (
    Capability,
    ProviderAvailability,
    ProviderDescription,
)

#: Capability names QIMEN knows how to consume from an external provider.
#: These are contract names, not imports: no external module is referenced.
EXTERNAL_CAPABILITIES: dict[str, str] = {
    "literature.search": "return candidate literature records with provenance",
    "literature.verify-citation": "check that a citation supports its claim",
    "literature.read-paper": "extract methods, results and limitations from a paper",
    "writing.polish": "propose language edits inside frozen claim strength",
    "writing.response-to-reviewers": "draft a response to review comments",
    "figure.style-transfer": "propose visual style, never scientific content",
    "statistics.reporting-audit": "audit statistical reporting, never recompute results",
    "review.mock-peer-review": "produce review findings, never approve delivery",
    "data.reproduce": "reproduce a numeric result from its declared inputs",
}

INTERNAL_PROVIDER_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "qimen-fast-draft": ("fast-draft.candidate",),
    "qimen-experiment": ("experiment.evidence",),
    "qimen-figure": ("figure.artifact",),
    "qimen-review": ("review.findings",),
    "qimen-argument": ("paper.content",),
}

_CAPABILITY_DETAILS: dict[str, Capability] = {
    "fast-draft.candidate": Capability(
        name="fast-draft.candidate",
        version="1",
        description="a non-authoritative competition draft with marked placeholders",
        produces=("draft-index", "assembled-content", "preview-report"),
        requires_human_review=True,
    ),
    "experiment.evidence": Capability(
        name="experiment.evidence",
        version="1",
        description="terminal experiment evidence: artifact index, manifest, warnings",
        produces=("artifact-index", "result-manifest", "warning-snapshot"),
        requires_human_review=False,
    ),
    "figure.artifact": Capability(
        name="figure.artifact",
        version="1",
        description="rendered figures bound to a FigureSpec and source hashes",
        produces=("figure-spec", "figure-outputs"),
        requires_human_review=False,
    ),
    "review.findings": Capability(
        name="review.findings",
        version="1",
        description="review findings bound to a content and resource hash set",
        produces=("review-report",),
        requires_human_review=True,
    ),
    "paper.content": Capability(
        name="paper.content",
        version="1",
        description="formal paper content derived from registered evidence",
        produces=("author-draft", "refined-draft"),
        requires_human_review=True,
    ),
}


@dataclass(frozen=True, slots=True)
class InternalProvider:
    """A provider implemented inside QIMEN; always available when imported."""

    provider_id: str
    capabilities: tuple[str, ...]
    version: str = "1"

    def describe(self) -> ProviderDescription:
        return ProviderDescription(
            provider_id=self.provider_id,
            kind="internal",
            capabilities=self.capabilities,
            version=self.version,
            optional=False,
            source="cumcm_lab.contracts.producers",
        )

    def availability(self) -> ProviderAvailability:
        return ProviderAvailability(provider_id=self.provider_id, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        if name not in self.capabilities:
            return None
        return _CAPABILITY_DETAILS.get(name, Capability(name=name, version="1", description=""))


def internal_providers() -> tuple[InternalProvider, ...]:
    return tuple(
        InternalProvider(provider_id=provider_id, capabilities=capabilities)
        for provider_id, capabilities in sorted(INTERNAL_PROVIDER_CAPABILITIES.items())
    )


def external_capability(name: str) -> str | None:
    """Return the documented meaning of an external capability, if known."""

    return EXTERNAL_CAPABILITIES.get(name)
