"""Independent scope certificates for optimization claim strength."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class ObjectiveCoverage:
    required_terms: tuple[str, ...]
    implemented_terms: tuple[str, ...]
    evidence_refs: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return (
            bool(self.required_terms)
            and set(self.required_terms) == set(self.implemented_terms)
            and bool(self.evidence_refs)
        )


@dataclass(frozen=True, slots=True)
class DecisionDomainCoverage:
    status: str
    admissible_count: int | None = None
    evaluated_count: int | None = None
    omitted_candidate_keys: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        if not self.evidence_refs or self.omitted_candidate_keys:
            return False
        if self.status == "FULLY_ENUMERATED":
            return (
                self.admissible_count is not None
                and self.evaluated_count == self.admissible_count
            )
        return self.status == "CERTIFIED_ANALYTIC_DOMAIN"


@dataclass(frozen=True, slots=True)
class StrictlyBetterRegionCoverage:
    status: str
    bound: float | None = None
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OptimalityCertification:
    claim_state: str
    candidate_objective: float
    objective_sense: str
    objective_coverage: str
    domain_coverage: str
    strictly_better_region: str
    independent_feasibility: str
    solver_certificate: str
    evidence_refs: tuple[str, ...]
    evidence_escalation: str
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_contract_fragment(self) -> dict[str, Any]:
        """Return the narrow fragment consumed by Modeling Reasoning."""
        return {
            "claim_state": self.claim_state,
            "objective_coverage": self.objective_coverage,
            "domain_coverage": self.domain_coverage,
            "strictly_better_region": self.strictly_better_region,
            "independent_feasibility": self.independent_feasibility,
            "solver_certificate": self.solver_certificate,
            "evidence_refs": list(self.evidence_refs),
            "evidence_escalation": self.evidence_escalation,
        }


def audit_finite_domain_coverage(
    *,
    admissible_candidate_keys: Iterable[str],
    evaluated_candidate_keys: Iterable[str],
    evidence_refs: Iterable[str],
) -> DecisionDomainCoverage:
    """Reconcile finite admissible and evaluated candidate identities."""
    admissible = tuple(dict.fromkeys(admissible_candidate_keys))
    evaluated = tuple(dict.fromkeys(evaluated_candidate_keys))
    if not admissible or any(not key for key in admissible + evaluated):
        raise ValueError("candidate keys must be non-empty and admissible cannot be empty")
    admissible_set = set(admissible)
    evaluated_set = set(evaluated)
    outside = sorted(evaluated_set - admissible_set)
    if outside:
        raise ValueError(f"evaluated candidates lie outside the admissible domain: {outside}")
    omitted = tuple(sorted(admissible_set - evaluated_set))
    return DecisionDomainCoverage(
        "FULLY_ENUMERATED" if not omitted else "TRUNCATED",
        len(admissible_set),
        len(evaluated_set),
        omitted,
        tuple(evidence_refs),
    )


def certify_optimization_claim(
    *,
    candidate_objective: float,
    objective_sense: str,
    independent_feasibility_verified: bool,
    solver_proven_optimal: bool,
    objective: ObjectiveCoverage,
    domain: DecisionDomainCoverage,
    strictly_better: StrictlyBetterRegionCoverage,
) -> OptimalityCertification:
    """Match claim strength to objective, domain and exclusion evidence."""
    if not isinstance(candidate_objective, (int, float)) or not isfinite(
        float(candidate_objective)
    ):
        raise ValueError("candidate_objective must be finite")
    sense = objective_sense.upper()
    if sense not in {"MINIMIZE", "MAXIMIZE"}:
        raise ValueError("objective_sense must be MINIMIZE or MAXIMIZE")
    objective_status = "PASS" if objective.complete else "FAIL"
    domain_status = "PASS" if domain.complete else "FAIL"
    strict_status = (
        "PASS"
        if _strict_region_excluded(
            candidate_objective=float(candidate_objective),
            objective_sense=sense,
            domain=domain,
            evidence=strictly_better,
        )
        else "FAIL"
    )
    feasibility_status = (
        "VERIFIED" if independent_feasibility_verified else "NOT_VERIFIED"
    )
    solver_status = "PROVEN" if solver_proven_optimal else "NOT_PROVEN"
    evidence_refs = tuple(
        dict.fromkeys(
            objective.evidence_refs
            + domain.evidence_refs
            + strictly_better.evidence_refs
        )
    )

    def result(state: str, escalation: str, explanation: str) -> OptimalityCertification:
        return _make_result(
            state=state,
            candidate_objective=float(candidate_objective),
            objective_sense=sense,
            objective_status=objective_status,
            domain_status=domain_status,
            strict_status=strict_status,
            feasibility_status=feasibility_status,
            solver_status=solver_status,
            evidence_refs=evidence_refs,
            escalation=escalation,
            explanation=explanation,
        )

    if not independent_feasibility_verified:
        return result(
            "UNKNOWN",
            "REVALIDATE_CANDIDATE_FEASIBILITY",
            "The candidate lacks independent engineering-feasibility evidence.",
        )
    if objective_status != "PASS":
        return result(
            "FEASIBLE",
            "RESTORE_AND_RECOMPUTE_ALL_REQUIRED_OBJECTIVE_TERMS",
            "The implemented objective omits or adds terms relative to the registered objective.",
        )
    if domain_status != "PASS":
        return result(
            "BEST_OBSERVED",
            "EXPAND_DOMAIN_OR_PROVE_OMITTED_REGION_DOMINATED",
            "The evaluated decision domain is truncated or not auditable.",
        )
    if strict_status != "PASS":
        return result(
            "BEST_OBSERVED",
            "SEARCH_OR_BOUND_THE_STRICTLY_BETTER_REGION",
            "No certificate excludes all feasible candidates with a strictly better objective.",
        )
    if not solver_proven_optimal:
        return result(
            "BEST_OBSERVED",
            "OBTAIN_CERTIFYING_SOLVER_OR_INDEPENDENT_EXCLUSION_PROOF",
            "Scope is covered but the optimization proof is incomplete.",
        )
    return result(
        "PROVEN_GLOBAL_OPTIMUM",
        "NO_STRONGER_CLAIM_NEEDED",
        "Objective, decision domain, strictly better region, feasibility, and solver proof all pass.",
    )

def _strict_region_excluded(
    *,
    candidate_objective: float,
    objective_sense: str,
    domain: DecisionDomainCoverage,
    evidence: StrictlyBetterRegionCoverage,
) -> bool:
    if not domain.complete or not evidence.evidence_refs:
        return False
    if evidence.status in {"EXHAUSTED", "EMPTY_BY_MONOTONICITY"}:
        return True
    if evidence.status != "EMPTY_BY_BOUND" or evidence.bound is None:
        return False
    if not isfinite(float(evidence.bound)):
        return False
    if objective_sense == "MINIMIZE":
        return float(evidence.bound) >= candidate_objective
    return float(evidence.bound) <= candidate_objective


def _make_result(
    *,
    state: str,
    candidate_objective: float,
    objective_sense: str,
    objective_status: str,
    domain_status: str,
    strict_status: str,
    feasibility_status: str,
    solver_status: str,
    evidence_refs: tuple[str, ...],
    escalation: str,
    explanation: str,
) -> OptimalityCertification:
    return OptimalityCertification(
        state,
        float(candidate_objective),
        objective_sense,
        objective_status,
        domain_status,
        strict_status,
        feasibility_status,
        solver_status,
        evidence_refs,
        escalation,
        explanation,
    )
