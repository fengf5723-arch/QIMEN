"""Controlled Monte Carlo estimation with explicit uncertainty and stopping."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import Enum
from statistics import NormalDist
from typing import Any

import numpy as np

from .intervals import proportion_confidence_interval


MONTE_CARLO_CAPABILITY_CONTRACT: Mapping[str, Any] = {
    "capability_id": "controlled-monte-carlo-v1",
    "applicability_conditions": [
        "the estimand and stochastic sampling unit are explicit",
        "the simulator can produce independent replications from an injected RNG",
        "the distributional assumptions and failure event are justified upstream",
    ],
    "input": (
        "simulation callback, seed, minimum/maximum replications, batch size, "
        "confidence, optional MCSE target, failure event, and risk quantile"
    ),
    "output": (
        "estimate, sample standard deviation, Monte Carlo standard error, "
        "confidence interval, stopping reason, optional failure probability/interval, "
        "and optional empirical risk quantile"
    ),
    "failure_conditions": [
        "the simulator returns the wrong shape",
        "any replication is non-finite",
        "the simulation callback fails",
        "the plan is too small for uncertainty estimation",
    ],
    "validation_requirements": [
        "reproduce from the registered seed",
        "report MCSE or an interval rather than only a mean",
        "distinguish a precision limit from convergence",
        "compare a synthetic case with a known probability or expectation",
    ],
    "provenance": {
        "source_type": "DERIVED_SUMMARY",
        "source_path": (
            "references/external-math-knowledge/index.json#general-monte-carlo"
        ),
        "runtime_trust": "VERIFIED",
        "implementation_origin": "clean-room repository implementation",
    },
    "resource_cost_hint": "O(replications) simulator calls; memory O(replications) in v1",
    "common_random_numbers": (
        "not claimed by this single-estimator API; paired policy comparison must "
        "supply a separately validated shared-randomness design"
    ),
}


class MonteCarloStatus(str, Enum):
    """Failure-aware calculation statuses."""

    SUCCEEDED = "SUCCEEDED"
    INVALID_APPLICABILITY = "INVALID_APPLICABILITY"
    FAILED_VALIDATION = "FAILED_VALIDATION"


class FailureDirection(str, Enum):
    """Direction used to define a failure event on simulated values."""

    GREATER_EQUAL = "greater_equal"
    LESS_EQUAL = "less_equal"


Simulation = Callable[[np.random.Generator, int], Sequence[float] | np.ndarray]


@dataclass(frozen=True, slots=True)
class MonteCarloPlan:
    """Transient, preregistered Monte Carlo execution plan."""

    seed: int
    max_replications: int
    min_replications: int = 1_000
    batch_size: int = 1_000
    confidence: float = 0.95
    target_standard_error: float | None = None
    failure_threshold: float | None = None
    failure_direction: FailureDirection = FailureDirection.GREATER_EQUAL
    risk_quantile: float | None = None
    sampling_unit: str = "independent replication"
    estimand: str = "simulation mean"
    applicability_evidence: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.seed) is not int:
            raise ValueError("seed must be an integer")
        for label, value in (
            ("max_replications", self.max_replications),
            ("min_replications", self.min_replications),
            ("batch_size", self.batch_size),
        ):
            if type(value) is not int or value < 1:
                raise ValueError(f"{label} must be a positive integer")
        if self.min_replications < 30:
            raise ValueError("min_replications must be at least 30")
        if self.max_replications < self.min_replications:
            raise ValueError("max_replications cannot be below min_replications")
        if not 0 < float(self.confidence) < 1:
            raise ValueError("confidence must lie between zero and one")
        if (
            self.target_standard_error is not None
            and float(self.target_standard_error) <= 0
        ):
            raise ValueError("target_standard_error must be positive")
        if self.failure_threshold is not None and not math.isfinite(
            float(self.failure_threshold)
        ):
            raise ValueError("failure_threshold must be finite")
        object.__setattr__(self, "failure_direction", FailureDirection(self.failure_direction))
        if self.risk_quantile is not None and not 0 < float(self.risk_quantile) < 1:
            raise ValueError("risk_quantile must lie between zero and one")
        if not self.sampling_unit.strip() or not self.estimand.strip():
            raise ValueError("sampling_unit and estimand must be non-empty")
        if any(not item.strip() for item in self.applicability_evidence):
            raise ValueError("applicability_evidence must contain non-empty strings")


@dataclass(frozen=True, slots=True)
class MonteCarloResult:
    """JSON-friendly estimator output; not a canonical Results Manifest entry."""

    capability_id: str
    status: MonteCarloStatus
    estimate: float | None
    sample_standard_deviation: float | None
    monte_carlo_standard_error: float | None
    confidence_interval: tuple[float, float] | None
    confidence: float
    replications: int
    seed: int
    rng_streams_used: int
    stopping_reason: str
    precision_target_met: bool | None
    failure_probability: float | None
    failure_probability_interval: tuple[float, float] | None
    risk_quantile: float | None
    risk_quantile_value: float | None
    sampling_unit: str
    estimand: str
    message: str
    provenance: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload


def run_controlled_monte_carlo(
    simulate: Simulation,
    plan: MonteCarloPlan,
) -> MonteCarloResult:
    """Estimate one scalar stochastic output using independent RNG batches."""

    provenance = MONTE_CARLO_CAPABILITY_CONTRACT["provenance"]
    if not plan.applicability_evidence:
        return _failure(
            plan,
            MonteCarloStatus.INVALID_APPLICABILITY,
            "At least one applicability evidence reference is required.",
            provenance,
        )
    seed_sequence = np.random.SeedSequence(plan.seed)
    maximum_batches = math.ceil(plan.max_replications / plan.batch_size)
    child_sequences = seed_sequence.spawn(maximum_batches)
    batches: list[np.ndarray] = []
    stopping_reason = "MAX_REPLICATIONS_REACHED"
    precision_target_met: bool | None = (
        False if plan.target_standard_error is not None else None
    )
    streams_used = 0
    try:
        for child in child_sequences:
            completed = sum(batch.size for batch in batches)
            remaining = plan.max_replications - completed
            if remaining <= 0:
                break
            requested = min(plan.batch_size, remaining)
            rng = np.random.default_rng(child)
            current = np.asarray(simulate(rng, requested), dtype=float)
            streams_used += 1
            if current.ndim != 1 or current.size != requested:
                raise ValueError(
                    "simulation must return one scalar value per requested replication"
                )
            if not np.all(np.isfinite(current)):
                raise ValueError("simulation returned missing or infinite values")
            batches.append(current)
            values = np.concatenate(batches)
            if values.size < plan.min_replications:
                continue
            standard_error = _standard_error(values)
            if (
                plan.target_standard_error is not None
                and standard_error <= plan.target_standard_error
            ):
                stopping_reason = "TARGET_STANDARD_ERROR_REACHED"
                precision_target_met = True
                break
        values = np.concatenate(batches) if batches else np.asarray([], dtype=float)
        if values.size < plan.min_replications:
            raise ValueError("the simulation ended before min_replications")
        estimate = float(np.mean(values))
        standard_deviation = float(np.std(values, ddof=1))
        standard_error = standard_deviation / math.sqrt(values.size)
        critical = NormalDist().inv_cdf(0.5 + plan.confidence / 2)
        interval = (
            estimate - critical * standard_error,
            estimate + critical * standard_error,
        )
        failure_probability: float | None = None
        failure_interval: tuple[float, float] | None = None
        if plan.failure_threshold is not None:
            threshold = float(plan.failure_threshold)
            if plan.failure_direction is FailureDirection.GREATER_EQUAL:
                failures = values >= threshold
            else:
                failures = values <= threshold
            count = int(np.count_nonzero(failures))
            failure_probability = count / values.size
            checked = proportion_confidence_interval(
                count,
                int(values.size),
                confidence=plan.confidence,
                method="wilson",
            )
            failure_interval = (checked.lower, checked.upper)
        risk_value = (
            float(np.quantile(values, float(plan.risk_quantile)))
            if plan.risk_quantile is not None
            else None
        )
        message = (
            "Monte Carlo uncertainty is estimated from independent spawned RNG "
            "streams. Precision evidence does not validate the upstream stochastic model."
        )
        if plan.target_standard_error is not None and not precision_target_met:
            message += " The registered precision target was not reached."
        return MonteCarloResult(
            capability_id="controlled-monte-carlo-v1",
            status=MonteCarloStatus.SUCCEEDED,
            estimate=estimate,
            sample_standard_deviation=standard_deviation,
            monte_carlo_standard_error=standard_error,
            confidence_interval=interval,
            confidence=float(plan.confidence),
            replications=int(values.size),
            seed=plan.seed,
            rng_streams_used=streams_used,
            stopping_reason=stopping_reason,
            precision_target_met=precision_target_met,
            failure_probability=failure_probability,
            failure_probability_interval=failure_interval,
            risk_quantile=plan.risk_quantile,
            risk_quantile_value=risk_value,
            sampling_unit=plan.sampling_unit,
            estimand=plan.estimand,
            message=message,
            provenance=provenance,
        )
    except Exception as exc:
        return _failure(
            plan,
            MonteCarloStatus.FAILED_VALIDATION,
            f"{type(exc).__name__}: {exc}",
            provenance,
            replications=sum(batch.size for batch in batches),
            streams_used=streams_used,
        )


def _standard_error(values: np.ndarray) -> float:
    if values.size < 2:
        raise ValueError("at least two replications are required for MCSE")
    return float(np.std(values, ddof=1) / math.sqrt(values.size))


def _failure(
    plan: MonteCarloPlan,
    status: MonteCarloStatus,
    message: str,
    provenance: Mapping[str, Any],
    *,
    replications: int = 0,
    streams_used: int = 0,
) -> MonteCarloResult:
    return MonteCarloResult(
        capability_id="controlled-monte-carlo-v1",
        status=status,
        estimate=None,
        sample_standard_deviation=None,
        monte_carlo_standard_error=None,
        confidence_interval=None,
        confidence=float(plan.confidence),
        replications=replications,
        seed=plan.seed,
        rng_streams_used=streams_used,
        stopping_reason=status.value,
        precision_target_met=False if plan.target_standard_error is not None else None,
        failure_probability=None,
        failure_probability_interval=None,
        risk_quantile=plan.risk_quantile,
        risk_quantile_value=None,
        sampling_unit=plan.sampling_unit,
        estimand=plan.estimand,
        message=message,
        provenance=provenance,
    )
