"""Controlled statistics executor registry and dispatch boundary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from .common import _apply_evidence_to_context
from .contingency import _contingency_task
from .contracts import StatisticsEvidence
from .correlation import _correlation_task
from .descriptive import _descriptive_task
from .group_comparison import _group_comparison, _two_group_comparison
from .logistic import _binary_relationship
from .one_sample import _one_sample_comparison
from .paired_comparison import _paired_comparison
from .proportion import _proportion_comparison
from .regression import _linear_relationship


StatisticsExecutionResult = StatisticsEvidence
ExecutorFunction = Callable[
    [WorkflowContext, PreparedStatisticsData],
    StatisticsExecutionResult,
]


class StatisticsTaskExecutor(Protocol):
    """Independently testable statistics task executor contract."""

    task_types: frozenset[str]

    def execute(
        self,
        context: WorkflowContext,
        dataset: PreparedStatisticsData,
    ) -> StatisticsExecutionResult:
        """Return domain evidence without advancing lifecycle state."""


@dataclass(frozen=True, slots=True)
class FunctionTaskExecutor:
    """Adapt one behavior-preserving task function to the executor protocol."""

    task_types: frozenset[str]
    function: ExecutorFunction

    def execute(
        self,
        context: WorkflowContext,
        dataset: PreparedStatisticsData,
    ) -> StatisticsExecutionResult:
        return self.function(context, dataset)


EXECUTORS: tuple[StatisticsTaskExecutor, ...] = (
    FunctionTaskExecutor(frozenset({"descriptive"}), _descriptive_task),
    FunctionTaskExecutor(frozenset({"correlation"}), _correlation_task),
    FunctionTaskExecutor(frozenset({"linear_relationship"}), _linear_relationship),
    FunctionTaskExecutor(frozenset({"binary_relationship"}), _binary_relationship),
    FunctionTaskExecutor(
        frozenset({"one_sample_comparison"}),
        _one_sample_comparison,
    ),
    FunctionTaskExecutor(frozenset({"group_comparison"}), _group_comparison),
    FunctionTaskExecutor(frozenset({"paired_comparison"}), _paired_comparison),
    FunctionTaskExecutor(frozenset({"contingency"}), _contingency_task),
    FunctionTaskExecutor(
        frozenset({"proportion_comparison"}),
        _proportion_comparison,
    ),
)

# The public configuration contract has nine task types. Group comparison has
# two separately testable mathematical branches, yielding eleven audited
# routing capabilities without adding a new user-visible model or task value.
INTERNAL_ROUTE_HANDLERS: dict[str, ExecutorFunction] = {
    "two_group_comparison": _two_group_comparison,
    "multi_group_comparison": _group_comparison,
}
ROUTE_CAPABILITIES = frozenset(
    {
        *(task_type for executor in EXECUTORS for task_type in executor.task_types),
        *INTERNAL_ROUTE_HANDLERS,
    }
)


def executor_for(task_type: str) -> StatisticsTaskExecutor:
    """Resolve exactly one executor and fail closed for unknown task types."""
    matches = [executor for executor in EXECUTORS if task_type in executor.task_types]
    if len(matches) != 1:
        raise ValueError(f"Unsupported statistics task.type: {task_type!r}")
    return matches[0]


def run_statistical_methods(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsExecutionResult:
    """Execute domain computation, then project evidence onto shared context."""
    task_type = str(context.config["task"]["type"])
    evidence = executor_for(task_type).execute(context, prepared)
    _apply_evidence_to_context(context, evidence)
    return evidence


__all__ = [
    "EXECUTORS",
    "FunctionTaskExecutor",
    "INTERNAL_ROUTE_HANDLERS",
    "ROUTE_CAPABILITIES",
    "StatisticsExecutionResult",
    "StatisticsTaskExecutor",
    "executor_for",
    "run_statistical_methods",
]
