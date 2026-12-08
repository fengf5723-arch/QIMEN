from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.cli import main
from tests.paper_strategy_helpers import make_project


class PaperCliTests(unittest.TestCase):
    def test_prepare_does_not_require_domain_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            output = StringIO()
            with patch(
                "sys.argv",
                [
                    "cumcm-lab",
                    "paper",
                    "prepare",
                    "--project",
                    str(project),
                    "--question",
                    "Q1",
                ],
            ), redirect_stdout(output):
                exit_code = main()
            self.assertEqual(exit_code, 0)
            payload = json.loads(output.getvalue())
            self.assertEqual(payload["action"], "prepare")

    def test_abstract_missing_required_stage_args_returns_configuration_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            for stage, code in (
                ("prepare", "ABSTRACT_PREPARE_REQUIRES_WRITER_AND_REVIEWER"),
                ("candidate", "ABSTRACT_CANDIDATE_REQUIRES_RUN_RESPONSE_AND_ACTOR"),
                ("review", "ABSTRACT_REVIEW_REQUIRES_RUN_RESPONSE_AND_ACTOR"),
                ("export", "ABSTRACT_EXPORT_REQUIRES_RUN_RENDERER_AND_PYTHON"),
            ):
                output = StringIO()
                with patch(
                    "sys.argv",
                    [
                        "cumcm-lab",
                        "paper",
                        "abstract",
                        "--project",
                        str(project),
                        "--stage",
                        stage,
                    ],
                ), redirect_stdout(output):
                    exit_code = main()
                self.assertEqual(exit_code, 2)
                self.assertIn(code, output.getvalue())


if __name__ == "__main__":
    unittest.main()
