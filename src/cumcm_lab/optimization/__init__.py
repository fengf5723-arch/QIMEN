"""Solver-independent linear and mixed-integer optimization workflows."""

from .certification import (
    DecisionDomainCoverage,
    ObjectiveCoverage,
    OptimalityCertification,
    StrictlyBetterRegionCoverage,
    audit_finite_domain_coverage,
    certify_optimization_claim,
)
from .dynamic_programming import (
    DYNAMIC_PROGRAMMING_CAPABILITY_CONTRACT,
    DynamicProgrammingObjective,
    DynamicProgrammingResult,
    DynamicProgrammingStatus,
    FiniteHorizonDPProblem,
    solve_finite_horizon_dp,
)
from .problem import OptimizationProblem
from .types import FeasibilityReport, OptimizationStatus, SolveResult

__all__ = [
    "FeasibilityReport",
    "DecisionDomainCoverage",
    "DYNAMIC_PROGRAMMING_CAPABILITY_CONTRACT",
    "DynamicProgrammingObjective",
    "DynamicProgrammingResult",
    "DynamicProgrammingStatus",
    "FiniteHorizonDPProblem",
    "ObjectiveCoverage",
    "OptimalityCertification",
    "OptimizationProblem",
    "OptimizationStatus",
    "SolveResult",
    "StrictlyBetterRegionCoverage",
    "audit_finite_domain_coverage",
    "certify_optimization_claim",
    "solve_finite_horizon_dp",
]
