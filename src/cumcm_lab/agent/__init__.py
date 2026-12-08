"""QIMEN Agent Runtime (Phase 3).

    Goal → Planner → Plan (DAG) → Executor → Provider invocation
         → Observation → State update → Verifier → Recovery/Replan → Stop

The runtime plans dynamically from observed state; it does not replay a fixed
workflow.  It never owns Trust or Delivery authority: every capability result is
verified before it can advance a step, and formal human gates are preserved.

Public surface is added incrementally by the modules in this package:

* ``types``          — Goal, Plan, PlanStep, Observation, budgets, run states
* ``planner``        — Goal → validated Plan DAG
* ``invocation``     — CapabilityRequest → ProviderResolver → InvocationResult
* ``runtime``        — the execution loop, observation, recovery and replanning
* ``state``          — guarded run-state machine
* ``memory``         — append-only working memory and checkpoint/resume
* ``cost``           — cost accounting and LOW_VALUE_LOOP detection
"""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "BUDGET_EXCEEDED": ("cost", "BUDGET_EXCEEDED"),
    "LOW_VALUE_LOOP": ("cost", "LOW_VALUE_LOOP"),
    "BudgetVerdict": ("cost", "BudgetVerdict"),
    "CostLedger": ("cost", "CostLedger"),
    "UNRESOLVED_PROVIDER": ("invocation", "UNRESOLVED_PROVIDER"),
    "CapabilityRequest": ("invocation", "CapabilityRequest"),
    "InternalCapabilityInvoker": ("invocation", "InternalCapabilityInvoker"),
    "Invoker": ("invocation", "Invoker"),
    "NatureHandoffInvoker": ("invocation", "NatureHandoffInvoker"),
    "NormalizedReferences": ("invocation", "NormalizedReferences"),
    "ProviderInvocationLayer": ("invocation", "ProviderInvocationLayer"),
    "ProviderResolver": ("invocation", "ProviderResolver"),
    "Resolution": ("invocation", "Resolution"),
    "nature_invocation_layer": ("invocation", "nature_invocation_layer"),
    "normalize_references": ("invocation", "normalize_references"),
    "normalize_result": ("invocation", "normalize_result"),
    "CheckpointReport": ("memory", "CheckpointReport"),
    "MemoryContractError": ("memory", "MemoryContractError"),
    "RunMemory": ("memory", "RunMemory"),
    "load_checkpoint": ("memory", "load_checkpoint"),
    "HUMAN_CAPABILITY": ("planner", "HUMAN_CAPABILITY"),
    "LITERATURE_ENHANCED_MODELING": ("planner", "LITERATURE_ENHANCED_MODELING"),
    "LITERATURE_ONLY": ("planner", "LITERATURE_ONLY"),
    "TEMPLATES": ("planner", "TEMPLATES"),
    "CapabilitySpec": ("planner", "CapabilitySpec"),
    "Planner": ("planner", "Planner"),
    "capability_catalog": ("planner", "capability_catalog"),
    "template_capabilities": ("planner", "template_capabilities"),
    "DEFAULT_VERIFIERS": ("runtime", "DEFAULT_VERIFIERS"),
    "AgentRuntime": ("runtime", "AgentRuntime"),
    "RunResult": ("runtime", "RunResult"),
    "RunStateMachine": ("state", "RunStateMachine"),
    "ALLOWED_RUN_TRANSITIONS": ("types", "ALLOWED_RUN_TRANSITIONS"),
    "DECISIONS": ("types", "DECISIONS"),
    "INVOCATION_STATUSES": ("types", "INVOCATION_STATUSES"),
    "RUN_STATES": ("types", "RUN_STATES"),
    "STEP_STATUSES": ("types", "STEP_STATUSES"),
    "TRANSIENT_STATUSES": ("types", "TRANSIENT_STATUSES"),
    "AgentContractError": ("types", "AgentContractError"),
    "Budget": ("types", "Budget"),
    "Goal": ("types", "Goal"),
    "InvocationResult": ("types", "InvocationResult"),
    "Observation": ("types", "Observation"),
    "Plan": ("types", "Plan"),
    "PlanStep": ("types", "PlanStep"),
    "RetryPolicy": ("types", "RetryPolicy"),
    "StateRecord": ("types", "StateRecord"),
    "StepCost": ("types", "StepCost"),
    "assert_transition": ("types", "assert_transition"),
    "encoded": ("types", "encoded"),
    "read_json": ("types", "read_json"),
    "write_json": ("types", "write_json"),
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
