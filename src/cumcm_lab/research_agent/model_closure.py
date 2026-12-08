"""Model Closure Engine V1: turn a formal idea into a checkable model contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..semantics.requirements import (
    load_bearing_assumptions_missing_from_mathematics,
    unclassified_load_bearing_requirements,
)
from .types import (
    ClaimRecord,
    ClaimType,
    ClosureReport,
    DegeneracyCheck,
    ModelKind,
    ModelSpec,
    QuestionInheritance,
    StructureProbe,
)


_REQUIRED_BY_KIND: dict[ModelKind, tuple[str, ...]] = {
    ModelKind.PHYSICAL_MECHANISM: (
        "objects", "state_variables", "parameters", "equations",
        "physical_constraints", "definition_domain", "assumptions",
    ),
    ModelKind.GEOMETRIC_RELATIONSHIP: (
        "objects", "parameters", "equations", "definition_domain", "boundary_cases",
    ),
    ModelKind.PROBABILISTIC_EVENT: (
        "objects", "parameters", "equations", "definition_domain", "assumptions",
    ),
    ModelKind.STATISTICAL_MODEL: (
        "objects", "parameters", "equations", "definition_domain", "assumptions",
    ),
    ModelKind.DYNAMIC_SYSTEM: (
        "objects", "state_variables", "parameters", "equations",
        "definition_domain", "boundary_cases", "assumptions",
    ),
    ModelKind.OPTIMIZATION_MODEL: (
        "objects", "decision_variables", "equations", "domain_constraints",
        "feasible_region", "boundary_cases", "assumptions",
    ),
    ModelKind.GRAPH_NETWORK_MODEL: (
        "objects", "state_variables", "equations", "domain_constraints", "assumptions",
    ),
    ModelKind.ANALYTICAL_MODEL: (
        "objects", "equations", "definition_domain", "boundary_cases", "assumptions",
    ),
}


_STRUCTURES_BY_KIND: dict[ModelKind, tuple[tuple[str, str], ...]] = {
    ModelKind.PHYSICAL_MECHANISM: (
        ("conservation_or_balance", "A conserved quantity may reduce or falsify the equations."),
        ("invariance", "Units or coordinate changes may leave the mechanism unchanged."),
        ("limiting_behavior", "A physical limit can expose an invalid mechanism."),
    ),
    ModelKind.GEOMETRIC_RELATIONSHIP: (
        ("symmetry", "Equivalent configurations may share one representation."),
        ("upper_lower_bound", "An approximation may only be safe in one direction."),
        ("critical_point", "Tangency or contact can define a geometric boundary."),
    ),
    ModelKind.PROBABILISTIC_EVENT: (
        ("threshold_or_first_passage", "The event may be defined by the first boundary crossing."),
        ("monotonicity", "Event probability may move monotonically with one parameter."),
        ("limiting_behavior", "Probability must remain valid at parameter limits."),
    ),
    ModelKind.STATISTICAL_MODEL: (
        ("separability_or_collinearity", "Variable dependence can make effects non-identifiable."),
        ("threshold", "A classification or decision rule may introduce a distinct boundary."),
        ("dimensional_reduction", "A lower-dimensional representation may preserve the estimand."),
    ),
    ModelKind.DYNAMIC_SYSTEM: (
        ("equilibrium", "Fixed points organize long-run trajectories."),
        ("stability", "Perturbations may grow or decay near an equilibrium."),
        ("invariance", "A state region may be invariant under the dynamics."),
    ),
    ModelKind.OPTIMIZATION_MODEL: (
        ("convexity_or_concavity", "Shape can justify local-to-global reasoning only if established."),
        ("separability", "Independent blocks may reduce the decision dimension."),
        ("feasible_frontier", "Active constraints may define the useful decision boundary."),
    ),
    ModelKind.GRAPH_NETWORK_MODEL: (
        ("connectivity", "Reachability can be a feasibility condition rather than an objective."),
        ("cut_or_bound", "Cuts may certify lower bounds or impossibility."),
        ("symmetry", "Equivalent nodes or paths may collapse the search space."),
    ),
    ModelKind.ANALYTICAL_MODEL: (
        ("monotonicity", "Derivative signs may establish an ordered relation."),
        ("convexity_or_concavity", "Second-order structure may control extrema and uniqueness."),
        ("critical_point", "Stationary or boundary points may characterize the solution."),
    ),
}


_CLAIM_OBLIGATIONS: dict[ClaimType, str] = {
    ClaimType.ANALYTICAL_EQUATION: "Show that the equation follows from stated definitions and assumptions on its full domain.",
    ClaimType.MONOTONIC_CLAIM: "Establish the derivative/sign or an order-preserving argument on the complete stated domain.",
    ClaimType.FITTING_MODEL: "Define the estimand, fit protocol, comparison baseline, residual assumptions, and validation scope.",
    ClaimType.OPTIMIZATION_MODEL: "Establish feasibility and match any optimality wording to a valid certificate, bound, or limited search scope.",
    ClaimType.PROBABILISTIC_MODEL: "Define the probability estimand and justify convergence, interval, or calibration evidence.",
    ClaimType.GEOMETRIC_MODEL: "Prove the exact or directional approximation relation and test boundary configurations.",
    ClaimType.DYNAMIC_MODEL: "Specify initial/boundary conditions and establish trajectory or limiting behavior within the domain.",
    ClaimType.NETWORK_MODEL: "Show that graph representation preserves the relevant entities, edges, and path constraints.",
    ClaimType.MECHANISM: "Map every load-bearing mechanism statement to an equation, constraint, or declared assumption.",
    ClaimType.ALGORITHM: "Show termination or scope, input-output semantics, and agreement with a small independently checkable case.",
    ClaimType.FEASIBLE_REGION: "Show each plotted or asserted feasible point satisfies every hard constraint and boundary convention.",
    ClaimType.MULTIVARIATE_RELATION: "Define held-fixed variables and establish that the displayed relation is not a projection artifact.",
    ClaimType.RESIDUAL: "Define residuals and show diagnostics use the same fitted observations without automatic deletion.",
    ClaimType.MONTE_CARLO: "Define the sampling unit, fixed seed, convergence criterion, and interval meaning.",
    ClaimType.SENSITIVITY: "Define the perturbation range and show it stays inside the model's valid domain.",
    ClaimType.CROSS_QUESTION: "Show which objects and assumptions are inherited and why the new terms are necessary.",
}


@dataclass(frozen=True, slots=True)
class MechanismDescription:
    """Author-supplied mechanism pieces; the engine never invents equations."""

    model_id: str
    question_id: str
    kind: ModelKind
    objects: tuple[str, ...]
    relationships: tuple[str, ...]
    assumptions: tuple[str, ...]
    model_version: str
    created_by: str


class ModelClosureEngine:
    """Select closure obligations from the mathematical object and Claim type."""

    @staticmethod
    def formalize_mechanism(
        mechanism: MechanismDescription,
        **components: tuple[str, ...],
    ) -> ModelSpec:
        """Preserve supplied relationships as equations and expose missing pieces later."""

        return ModelSpec(
            model_id=mechanism.model_id,
            question_id=mechanism.question_id,
            kind=mechanism.kind,
            model_version=mechanism.model_version,
            created_by=mechanism.created_by,
            objects=mechanism.objects,
            equations=mechanism.relationships,
            assumptions=mechanism.assumptions,
            state_variables=tuple(components.get("state_variables", ())),
            parameters=tuple(components.get("parameters", ())),
            decision_variables=tuple(components.get("decision_variables", ())),
            domain_constraints=tuple(components.get("domain_constraints", ())),
            physical_constraints=tuple(components.get("physical_constraints", ())),
            definition_domain=tuple(components.get("definition_domain", ())),
            feasible_region=tuple(components.get("feasible_region", ())),
            boundary_cases=tuple(components.get("boundary_cases", ())),
            critical_cases=tuple(components.get("critical_cases", ())),
            analytical_hints=tuple(components.get("analytical_hints", ())),
            source_paths=tuple(components.get("source_paths", ())),
        )

    @staticmethod
    def proof_obligation(claim: ClaimRecord) -> dict[str, str]:
        return {
            "claim_id": claim.claim_id,
            "claim_type": claim.claim_type.value,
            "obligation": claim.proof_obligation.strip() or _CLAIM_OBLIGATIONS[claim.claim_type],
            "numerical_boundary": "NUMERICAL_TEST_IS_SUPPORT_NOT_PROOF",
        }

    @staticmethod
    def propose_structures(model: ModelSpec) -> tuple[StructureProbe, ...]:
        hints = " ".join(model.analytical_hints).lower()
        probes: list[StructureProbe] = []
        for structure, why in _STRUCTURES_BY_KIND[model.kind]:
            relevance = why
            if structure.replace("_", " ") in hints:
                relevance += " The model author also registered a matching analytical hint."
            probes.append(
                StructureProbe(
                    structure=structure,
                    why_relevant=relevance,
                    evidence_required=(
                        "Provide an analytical derivation, a valid certificate, or a clearly "
                        "bounded numerical falsification attempt before promotion."
                    ),
                )
            )
        return tuple(probes)

    @staticmethod
    def degeneracy_check(
        *,
        current_model: str,
        limit_operation: str,
        expected_reduced_model: str,
        actual_result: str | None = None,
        interpretation: str = "",
    ) -> DegeneracyCheck:
        consistent = None
        if actual_result is not None:
            normalize = lambda text: "".join(text.split()).casefold()
            consistent = normalize(actual_result) == normalize(expected_reduced_model)
        return DegeneracyCheck(
            current_model=current_model,
            limit_operation=limit_operation,
            expected_reduced_model=expected_reduced_model,
            actual_result=actual_result,
            consistent=consistent,
            interpretation=interpretation or (
                "Not evaluated; a declared limit is not evidence until the reduction is derived."
                if consistent is None
                else "The supplied reduction matches the expected model textually."
            ),
        )

    @staticmethod
    def inherit(
        previous: ModelSpec,
        current: ModelSpec,
        *,
        reusable_algorithms: Iterable[str] = (),
        reusable_results: Iterable[str] = (),
        why_new_model_is_needed: str,
    ) -> QuestionInheritance:
        shared_objects = tuple(item for item in previous.objects if item in current.objects)
        shared_equations = tuple(item for item in previous.equations if item in current.equations)
        shared_assumptions = tuple(item for item in previous.assumptions if item in current.assumptions)
        return QuestionInheritance(
            from_question=previous.question_id,
            to_question=current.question_id,
            reusable_objects=shared_objects,
            reusable_equations=shared_equations,
            reusable_assumptions=shared_assumptions,
            reusable_algorithms=tuple(reusable_algorithms),
            reusable_results=tuple(reusable_results),
            what_is_inherited=tuple((*shared_objects, *shared_equations, *shared_assumptions)),
            what_is_new=tuple(
                item for item in (*current.objects, *current.equations, *current.assumptions)
                if item not in {*shared_objects, *shared_equations, *shared_assumptions}
            ),
            what_changed=tuple(
                item for item in (*previous.equations, *previous.assumptions)
                if item not in {*current.equations, *current.assumptions}
            ),
            why_new_model_is_needed=why_new_model_is_needed,
        )

    def close(
        self,
        model: ModelSpec,
        claims: Iterable[ClaimRecord],
        *,
        degeneracy_checks: Iterable[DegeneracyCheck] = (),
        inheritance: QuestionInheritance | None = None,
        requirement_records: Iterable[Mapping[str, Any]] = (),
    ) -> ClosureReport:
        missing = tuple(
            field for field in _REQUIRED_BY_KIND[model.kind]
            if not getattr(model, field)
        )
        obligations = tuple(self.proof_obligation(claim) for claim in claims)
        checks = tuple(degeneracy_checks)
        blockers: list[str] = []
        if missing:
            blockers.append("MODEL_SPEC_INCOMPLETE")
        if not obligations:
            blockers.append("NO_CLAIM_PROOF_OBLIGATION")
        if any(check.consistent is False for check in checks):
            blockers.append("DEGENERACY_INCONSISTENT")
        if unclassified_load_bearing_requirements(requirement_records):
            blockers.append("UNCLASSIFIED_LOAD_BEARING_REQUIREMENT")
        hard_records = [
            record
            for record in requirement_records
            if isinstance(record, Mapping) and record.get("classification") == "HARD_CONSTRAINT"
        ]
        if hard_records and not (
            model.physical_constraints or model.domain_constraints or model.feasible_region
        ):
            blockers.append("HARD_CONSTRAINT_UNFORMALIZED")
        if load_bearing_assumptions_missing_from_mathematics(requirement_records):
            blockers.append("LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS")
        return ClosureReport(
            model_id=model.model_id,
            complete=not blockers,
            missing_fields=missing,
            equation_domain_boundary={
                "MODEL_EQUATIONS": model.equations,
                "DOMAIN_CONSTRAINTS": model.domain_constraints,
                "PHYSICAL_CONSTRAINTS": model.physical_constraints,
                "DEFINITION_DOMAIN": model.definition_domain,
                "FEASIBLE_REGION": model.feasible_region,
                "BOUNDARY": model.boundary_cases,
                "CRITICAL_CASE": model.critical_cases,
            },
            structure_probes=self.propose_structures(model),
            proof_obligations=obligations,
            degeneracy_checks=checks,
            inheritance=inheritance,
            blockers=tuple(blockers),
        )
