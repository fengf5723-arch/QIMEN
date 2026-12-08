from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from cumcm_lab.figures.spec import sha256_file, validate_figure_spec, write_figure_spec


ROOT = Path(__file__).resolve().parents[1]


def _valid_spec(source_hash: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "figure_id": "FIG-Q1-01",
        "question_id": "Q1",
        "core_conclusion": "The registered estimate crosses the decision threshold.",
        "reviewer_question": "Is the threshold crossing supported by its interval?",
        "why_figure": "The joint trajectory and interval are harder to compare in prose.",
        "evidence_role": "conclusion",
        "modality": "trend_uncertainty",
        "backend": "matplotlib",
        "claim_ids": ["Q1-C001"],
        "source_evidence": [
            {
                "source_id": "main",
                "path": "outputs/source.csv",
                "sha256": source_hash,
                "evidence_type": "registered_result_table",
            }
        ],
        "epistemic_boundary": {
            "allowed_claims": ["The point estimate crosses the threshold."],
            "required_qualifiers": ["The interval still overlaps the threshold."],
            "forbidden_claims": ["The true probability is proven above the threshold."],
        },
        "panels": [
            {
                "panel_id": "a",
                "question": "Where is the threshold crossing?",
                "visual": "Estimate and registered interval.",
                "source_ids": ["main"],
            }
        ],
        "layout": {
            "profile": "single_column",
            "width_mm": 89,
            "height_mm": 60,
            "minimum_text_pt": 6,
        },
        "caption": {
            "lead": "The point estimate crosses the threshold.",
            "methods": "Intervals come from the registered source table.",
            "limitations": "The interval overlaps the threshold.",
        },
        "qa": {"required_checks": ["source_hash", "editable_svg_text"]},
        "status": "planned",
    }


class FigureSpecTests(unittest.TestCase):
    def test_template_matches_json_schema(self) -> None:
        schema = json.loads((ROOT / "schemas" / "figure-spec.schema.json").read_text(encoding="utf-8"))
        template = json.loads((ROOT / "templates" / "figure-spec.json").read_text(encoding="utf-8"))
        Draft202012Validator(schema).validate(template)

    def test_hash_verification_detects_stale_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            source = project / "outputs" / "source.csv"
            source.parent.mkdir(parents=True)
            source.write_text("x,y\n1,2\n", encoding="utf-8")
            spec = _valid_spec("0" * 64)
            errors = validate_figure_spec(spec, project=project, verify_hashes=True)
            self.assertIn("source_evidence[0].sha256: stale source", errors)
            spec["source_evidence"][0]["sha256"] = sha256_file(source)  # type: ignore[index]
            self.assertEqual([], validate_figure_spec(spec, project=project, verify_hashes=True))

    def test_panel_must_reference_known_source(self) -> None:
        spec = _valid_spec("0" * 64)
        spec["panels"][0]["source_ids"] = ["unknown"]  # type: ignore[index]
        errors = validate_figure_spec(spec)
        self.assertIn("panels[0].source_ids: unknown unknown", errors)

    def test_rendered_spec_cannot_switch_backend(self) -> None:
        spec = _valid_spec("0" * 64)
        spec["status"] = "rendered"
        spec["render"] = {
            "backend": "matlab",
            "entrypoint": "plot.m",
            "outputs": [{"path": "figure.svg", "sha256": "0" * 64, "format": "svg"}],
        }
        errors = validate_figure_spec(spec)
        self.assertIn("render.backend: backend exclusivity violated", errors)

    def test_writer_refuses_implicit_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spec.json"
            spec = _valid_spec("0" * 64)
            write_figure_spec(path, spec)
            with self.assertRaises(FileExistsError):
                write_figure_spec(path, spec)


if __name__ == "__main__":
    unittest.main()
