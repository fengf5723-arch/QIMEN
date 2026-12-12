"""Experiment states that cannot supply numerical claims."""
INVALID_RESULTS = frozenset({
    "NOT_RUN", "PLANNED", "DESIGNED_NOT_RUN", "PENDING", "SKIPPED",
    "FAILED", "INFEASIBLE", "UNBOUNDED", "ERROR", "REJECTED", "CANCELLED",
})
