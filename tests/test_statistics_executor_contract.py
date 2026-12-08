from __future__ import annotations

import dataclasses
import inspect
import unittest

from src.cumcm_lab.statistics.workflows import (
    EXECUTORS,
    StatisticsEvidence,
    StatisticsExecutionResult,
)


class StatisticsExecutorContractTests(unittest.TestCase):
    def test_result_is_typed_and_executor_signature_is_uniform(self) -> None:
        self.assertIs(StatisticsExecutionResult, StatisticsEvidence)
        self.assertTrue(dataclasses.is_dataclass(StatisticsExecutionResult))
        fields = {field.name for field in dataclasses.fields(StatisticsExecutionResult)}
        self.assertTrue(
            {
                "primary_results",
                "robustness",
                "hypothesis_rows",
                "effect_size_rows",
                "warnings",
                "validation_flags",
            }.issubset(fields)
        )
        for executor in EXECUTORS:
            self.assertEqual(
                list(inspect.signature(executor.execute).parameters),
                ["context", "dataset"],
            )

    def test_executor_modules_do_not_import_lifecycle_finalizers(self) -> None:
        for executor in EXECUTORS:
            source = inspect.getsource(inspect.getmodule(executor.function))
            self.assertNotIn("advance_state", source)
            self.assertNotIn("update_statistics_manifest", source)
            self.assertNotIn("finalize_statistics_success", source)


if __name__ == "__main__":
    unittest.main()
