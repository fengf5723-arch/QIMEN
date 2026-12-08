from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from src.cumcm_lab import cli
from src.cumcm_lab.workflows.failures import (
    ConfigurationError,
    DataAuditError,
    ExpectedDomainFailure,
    ValidationGateError,
    WorkflowExitCode,
    exit_code_for_exception,
)


class WorkflowFailureTests(unittest.TestCase):
    def test_exit_codes_are_stable_and_follow_cause_chain(self) -> None:
        self.assertEqual(
            exit_code_for_exception(ExpectedDomainFailure("expected")),
            WorkflowExitCode.DOMAIN_FAILURE,
        )
        self.assertEqual(
            exit_code_for_exception(ConfigurationError("bad config")),
            WorkflowExitCode.CONFIGURATION_ERROR,
        )
        self.assertEqual(
            exit_code_for_exception(DataAuditError("bad data")),
            WorkflowExitCode.DATA_AUDIT_FAILURE,
        )
        self.assertEqual(
            exit_code_for_exception(ValidationGateError("gate")),
            WorkflowExitCode.VALIDATION_GATE_FAILURE,
        )
        try:
            try:
                raise ValidationGateError("nested gate")
            except ValidationGateError as cause:
                raise ValueError("domain wrapper") from cause
        except ValueError as wrapped:
            self.assertEqual(
                exit_code_for_exception(wrapped),
                WorkflowExitCode.VALIDATION_GATE_FAILURE,
            )
        self.assertEqual(
            exit_code_for_exception(AssertionError("bug")),
            WorkflowExitCode.INTERNAL_ERROR,
        )

    def test_keyerror_remains_internal_and_original_cause_survives(self):
        error = KeyError("unexpected internal key")
        self.assertEqual(exit_code_for_exception(error), WorkflowExitCode.INTERNAL_ERROR)
        def broken(*args):
            raise error
        with self.assertRaises(KeyError) as caught:
            cli._load_config(broken, Path("config"), Path("schema"))
        self.assertIs(caught.exception, error)

    def test_cli_configuration_failure_is_concise_and_returns_two(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            arguments = [
                "cumcm-lab",
                "prediction",
                "run",
                "--project",
                str(project),
                "--config",
                str(project / "missing.yaml"),
            ]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), redirect_stdout(output):
                code = cli.main()
            rendered = output.getvalue()
            self.assertEqual(code, 2)
            self.assertIn("[ERROR:2]", rendered)
            self.assertNotIn("Traceback", rendered)


if __name__ == "__main__":
    unittest.main()
