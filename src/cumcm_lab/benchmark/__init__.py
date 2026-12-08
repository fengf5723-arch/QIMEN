"""Unseen benchmark infrastructure for the CUMCM modeling lab.

This package provides a lightweight, side-effect-minimal benchmark runner:
it initializes run directories, records stage statuses, failures and human
interventions, and writes deterministic summaries. It does NOT solve
problems, call solvers, touch Nature skills, or modify human gates.
"""

from .budget import BUDGET_LEVELS, TBD_BY_ARCHITECT, CompetitionBudget
from .banks import BANK_PURPOSES, BANK_ROLES, BankUse, SampleBank, SampleBankRegistry
from .model import (
    BENCHMARK_KINDS,
    CASE_CATEGORIES,
    CASE_STATUSES,
    FAILURE_TYPES,
    FAILURE_DISPOSITIONS,
    FAILURE_STAGES,
    FINAL_STATUSES,
    STAGE_NAMES,
    STAGE_STATUSES,
    BenchmarkCase,
    BenchmarkRun,
    FailureRecord,
)
from .runner import BenchmarkRunner, BenchmarkRunnerError

__all__ = [
    "BUDGET_LEVELS",
    "BANK_PURPOSES",
    "BANK_ROLES",
    "BENCHMARK_KINDS",
    "CASE_CATEGORIES",
    "CASE_STATUSES",
    "FAILURE_TYPES",
    "FAILURE_DISPOSITIONS",
    "FAILURE_STAGES",
    "FINAL_STATUSES",
    "STAGE_NAMES",
    "STAGE_STATUSES",
    "TBD_BY_ARCHITECT",
    "BenchmarkCase",
    "BenchmarkRun",
    "BenchmarkRunner",
    "BenchmarkRunnerError",
    "CompetitionBudget",
    "BankUse",
    "SampleBank",
    "SampleBankRegistry",
    "FailureRecord",
]
