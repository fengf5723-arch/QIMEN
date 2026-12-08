"""Small, exact finite-horizon dynamic-programming baseline.

Structure discovery must establish that a problem is a finite-stage decision
problem before this helper is called.  This module deliberately does not infer
that structure, select dynamic programming, register experiments, or create
claims.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Iterable, Mapping
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Generic, TypeVar


StateT = TypeVar("StateT")
DecisionT = TypeVar("DecisionT")


DYNAMIC_PROGRAMMING_CAPABILITY_CONTRACT: Mapping[str, Any] = {
    "capability_id": "finite-horizon-dp-v1",
    "applicability_conditions": [
        "a finite sequence of decision stages is explicit",
        "optimal substructure is justified",
        "the state is sufficient for all future rewards and feasibility",
        "the exact reachable state space fits the registered resource limit",
    ],
    "input": (
        "initial state, stages, feasible decisions, transition, stage value, "
        "terminal value, state key, objective direction, and applicability evidence"
    ),
    "output": (
        "exact finite-state objective, reconstructed states/decisions, "
        "stage state counts, replay validation, and explicit status"
    ),
    "failure_conditions": [
        "optimal substructure or state sufficiency is unconfirmed",
        "state compression equivalence is unverified",
        "no terminal state is reachable",
        "a callback returns invalid data",
        "the state limit is exceeded",
    ],
    "validation_requirements": [
        "replay the reconstructed policy",
        "recompute every transition and objective contribution",
        "compare a synthetic representative case with independent enumeration",
    ],
    "provenance": {
        "source_type": "DERIVED_SUMMARY",
        "source_path": (
            "references/external-math-knowledge/index.json#general-dp-principle"
        ),
        "runtime_trust": "VERIFIED",
        "implementation_origin": "clean-room repository implementation",
    },
    "resource_cost_hint": "O(sum of reachable state-action pairs); memory O(reachable states)",
}


class DynamicProgrammingStatus(str, Enum):
    """Failure-aware statuses for the exact baseline."""

    OPTIMAL = "OPTIMAL"
    INFEASIBLE = "INFEASIBLE"
    INVALID_APPLICABILITY = "INVALID_APPLICABILITY"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"
    FAILED_VALIDATION = "FAILED_VALIDATION"


class DynamicProgrammingObjective(str, Enum):
    """Supported objective directions."""

    MINIMIZE = "minimize"
    MAXIMIZE = "maximize"


@dataclass(frozen=True, slots=True)
class FiniteHorizonDPProblem(Generic[StateT, DecisionT]):
    """Transient contract for one exact finite-horizon DP calculation."""

    stages: int
    initial_state: StateT
    decisions: Callable[[int, StateT], Iterable[DecisionT]]
    transition: Callable[[int, StateT, DecisionT], StateT]
    stage_value: Callable[[int, StateT, DecisionT, StateT], float]
    terminal_value: Callable[[StateT], float]
    state_key: Callable[[StateT], Hashable]
    objective: DynamicProgrammingObjective = DynamicProgrammingObjective.MINIMIZE
    optimal_substructure_confirmed: bool = False
    state_sufficiency_confirmed: bool = False
    exact_state_representation: bool = True
    state_compression: str = "identity"
    compression_equivalent: Callable[[StateT, StateT], bool] | None = None
    max_states_per_stage: int = 100_000
    applicability_evidence: tuple[str, ...] = ()
    objective_unit: str = "dimensionless"

    def __post_init__(self) -> None:
        if type(self.stages) is not int or self.stages < 1:
            raise ValueError("stages must be a positive integer")
        if (
            type(self.max_states_per_stage) is not int
            or self.max_states_per_stage < 1
        ):
            raise ValueError("max_states_per_stage must be a positive integer")
        object.__setattr__(
            self, "objective", DynamicProgrammingObjective(self.objective)
        )
        if not self.state_compression.strip():
            raise ValueError("state_compression must describe the state key")
        if not self.objective_unit.strip():
            raise ValueError("objective_unit must be non-empty")
        if any(not item.strip() for item in self.applicability_evidence):
            raise ValueError("applicability_evidence must contain non-empty strings")


@dataclass(frozen=True, slots=True)
class DynamicProgrammingResult(Generic[StateT, DecisionT]):
    """JSON-friendly calculation result; it is not a canonical project result."""

    capability_id: str
    status: DynamicProgrammingStatus
    objective_value: float | None
    states: tuple[StateT, ...]
    decisions: tuple[DecisionT, ...]
    reachable_state_counts: tuple[int, ...]
    exact: bool
    validation_passed: bool
    message: str
    state_compression: str
    objective_unit: str
    provenance: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        return _json_safe(payload)


@dataclass(frozen=True, slots=True)
class _Node(Generic[StateT, DecisionT]):
    state: StateT
    value: float
    previous_key: Hashable | None
    decision: DecisionT | None


def solve_finite_horizon_dp(
    problem: FiniteHorizonDPProblem[StateT, DecisionT],
) -> DynamicProgrammingResult[StateT, DecisionT]:
    """Solve an explicitly justified exact finite-stage problem.

    The routine uses a caller-defined hashable state key.  Any collision between
    different concrete states must be covered by an explicit equivalence check;
    otherwise the calculation fails closed instead of silently treating an
    insufficient state as Markov-sufficient.
    """

    provenance = DYNAMIC_PROGRAMMING_CAPABILITY_CONTRACT["provenance"]
    if not problem.optimal_substructure_confirmed:
        return _failure(
            problem,
            DynamicProgrammingStatus.INVALID_APPLICABILITY,
            "Optimal substructure has not been confirmed.",
            provenance,
        )
    if not problem.state_sufficiency_confirmed:
        return _failure(
            problem,
            DynamicProgrammingStatus.INVALID_APPLICABILITY,
            "The state is not confirmed sufficient for future decisions.",
            provenance,
        )
    if not problem.exact_state_representation:
        return _failure(
            problem,
            DynamicProgrammingStatus.INVALID_APPLICABILITY,
            "Approximate state representations are outside finite-horizon-dp-v1.",
            provenance,
        )
    if not problem.applicability_evidence:
        return _failure(
            problem,
            DynamicProgrammingStatus.INVALID_APPLICABILITY,
            "At least one applicability evidence reference is required.",
            provenance,
        )

    try:
        initial_key = _checked_key(problem.state_key(problem.initial_state))
        layers: list[dict[Hashable, _Node[StateT, DecisionT]]] = [
            {
                initial_key: _Node(
                    state=problem.initial_state,
                    value=0.0,
                    previous_key=None,
                    decision=None,
                )
            }
        ]
        state_counts = [1]
        for stage in range(problem.stages):
            next_layer: dict[Hashable, _Node[StateT, DecisionT]] = {}
            for previous_key, node in layers[-1].items():
                for decision in tuple(problem.decisions(stage, node.state)):
                    next_state = problem.transition(stage, node.state, decision)
                    next_key = _checked_key(problem.state_key(next_state))
                    candidate_value = node.value + _finite(
                        problem.stage_value(
                            stage, node.state, decision, next_state
                        ),
                        "stage value",
                    )
                    existing = next_layer.get(next_key)
                    if existing is not None and existing.state != next_state:
                        if problem.compression_equivalent is None:
                            return _failure(
                                problem,
                                DynamicProgrammingStatus.INVALID_APPLICABILITY,
                                "State-key collision lacks a compression equivalence check.",
                                provenance,
                                tuple(state_counts),
                            )
                        if not problem.compression_equivalent(
                            existing.state, next_state
                        ):
                            return _failure(
                                problem,
                                DynamicProgrammingStatus.INVALID_APPLICABILITY,
                                "State compression merged states that are not future-equivalent.",
                                provenance,
                                tuple(state_counts),
                            )
                    if existing is None or _better(
                        candidate_value, existing.value, problem.objective
                    ):
                        next_layer[next_key] = _Node(
                            state=next_state,
                            value=candidate_value,
                            previous_key=previous_key,
                            decision=decision,
                        )
            if not next_layer:
                return _failure(
                    problem,
                    DynamicProgrammingStatus.INFEASIBLE,
                    f"No state is reachable after stage {stage}.",
                    provenance,
                    tuple(state_counts),
                )
            if len(next_layer) > problem.max_states_per_stage:
                return _failure(
                    problem,
                    DynamicProgrammingStatus.RESOURCE_LIMIT,
                    (
                        f"Stage {stage} reached {len(next_layer)} states, exceeding "
                        f"the registered limit {problem.max_states_per_stage}."
                    ),
                    provenance,
                    tuple([*state_counts, len(next_layer)]),
                )
            layers.append(next_layer)
            state_counts.append(len(next_layer))

        terminal_candidates: list[tuple[float, Hashable]] = []
        for key, node in layers[-1].items():
            total = node.value + _finite(
                problem.terminal_value(node.state), "terminal value"
            )
            terminal_candidates.append((total, key))
        best_value, best_key = terminal_candidates[0]
        for candidate_value, candidate_key in terminal_candidates[1:]:
            if _better(candidate_value, best_value, problem.objective):
                best_value, best_key = candidate_value, candidate_key

        states_reverse: list[StateT] = [layers[-1][best_key].state]
        decisions_reverse: list[DecisionT] = []
        current_key = best_key
        for layer_index in range(problem.stages, 0, -1):
            node = layers[layer_index][current_key]
            if node.previous_key is None or node.decision is None:
                raise ValueError("Reconstruction encountered a missing predecessor")
            decisions_reverse.append(node.decision)
            current_key = node.previous_key
            states_reverse.append(layers[layer_index - 1][current_key].state)
        states = tuple(reversed(states_reverse))
        chosen_decisions = tuple(reversed(decisions_reverse))
        replay_value = _replay(problem, states, chosen_decisions)
        tolerance = 1e-10 * max(1.0, abs(best_value), abs(replay_value))
        validation_passed = abs(replay_value - best_value) <= tolerance
        if not validation_passed:
            return DynamicProgrammingResult(
                capability_id="finite-horizon-dp-v1",
                status=DynamicProgrammingStatus.FAILED_VALIDATION,
                objective_value=best_value,
                states=states,
                decisions=chosen_decisions,
                reachable_state_counts=tuple(state_counts),
                exact=True,
                validation_passed=False,
                message="Policy replay did not reproduce the dynamic-programming value.",
                state_compression=problem.state_compression,
                objective_unit=problem.objective_unit,
                provenance=provenance,
            )
        return DynamicProgrammingResult(
            capability_id="finite-horizon-dp-v1",
            status=DynamicProgrammingStatus.OPTIMAL,
            objective_value=best_value,
            states=states,
            decisions=chosen_decisions,
            reachable_state_counts=tuple(state_counts),
            exact=True,
            validation_passed=True,
            message=(
                "Exact optimum over the registered finite state/action space; "
                "this does not prove that the model covers the full real problem."
            ),
            state_compression=problem.state_compression,
            objective_unit=problem.objective_unit,
            provenance=provenance,
        )
    except Exception as exc:
        return _failure(
            problem,
            DynamicProgrammingStatus.FAILED_VALIDATION,
            f"{type(exc).__name__}: {exc}",
            provenance,
        )


def _replay(
    problem: FiniteHorizonDPProblem[StateT, DecisionT],
    states: tuple[StateT, ...],
    decisions: tuple[DecisionT, ...],
) -> float:
    if len(states) != problem.stages + 1 or len(decisions) != problem.stages:
        raise ValueError("Reconstructed policy length does not match stages")
    total = 0.0
    current = problem.initial_state
    if current != states[0]:
        raise ValueError("Reconstructed initial state changed")
    for stage, decision in enumerate(decisions):
        feasible = tuple(problem.decisions(stage, current))
        if decision not in feasible:
            raise ValueError(f"Decision at stage {stage} is no longer feasible")
        next_state = problem.transition(stage, current, decision)
        if next_state != states[stage + 1]:
            raise ValueError(f"Transition replay differs at stage {stage}")
        total += _finite(
            problem.stage_value(stage, current, decision, next_state),
            "replayed stage value",
        )
        current = next_state
    total += _finite(problem.terminal_value(current), "replayed terminal value")
    return total


def _failure(
    problem: FiniteHorizonDPProblem[StateT, DecisionT],
    status: DynamicProgrammingStatus,
    message: str,
    provenance: Mapping[str, Any],
    counts: tuple[int, ...] = (),
) -> DynamicProgrammingResult[StateT, DecisionT]:
    return DynamicProgrammingResult(
        capability_id="finite-horizon-dp-v1",
        status=status,
        objective_value=None,
        states=(),
        decisions=(),
        reachable_state_counts=counts,
        exact=True,
        validation_passed=False,
        message=message,
        state_compression=problem.state_compression,
        objective_unit=problem.objective_unit,
        provenance=provenance,
    )


def _checked_key(value: Hashable) -> Hashable:
    hash(value)
    return value


def _finite(value: float, label: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def _better(
    candidate: float,
    incumbent: float,
    objective: DynamicProgrammingObjective,
) -> bool:
    if objective is DynamicProgrammingObjective.MINIMIZE:
        return candidate < incumbent
    return candidate > incumbent


def _json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)
