"""Task-scoped statistical executors with a stable dispatch contract."""

from .contracts import StatisticsEvidence
from .dispatcher import (
    EXECUTORS,
    FunctionTaskExecutor,
    INTERNAL_ROUTE_HANDLERS,
    ROUTE_CAPABILITIES,
    StatisticsExecutionResult,
    StatisticsTaskExecutor,
    executor_for,
    run_statistical_methods,
)

__all__ = [
    "EXECUTORS",
    "FunctionTaskExecutor",
    "INTERNAL_ROUTE_HANDLERS",
    "ROUTE_CAPABILITIES",
    "StatisticsEvidence",
    "StatisticsExecutionResult",
    "StatisticsTaskExecutor",
    "executor_for",
    "run_statistical_methods",
]
