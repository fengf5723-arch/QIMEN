from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.cumcm_lab.statistics.types import VariableRole, VariableSpec, VariableType
from src.cumcm_lab.statistics.variables import (
    build_design_matrix,
    load_variable_specs,
)


class StatisticsVariableContractTests(unittest.TestCase):
    def _load_single(self, row: dict[str, object]) -> list[VariableSpec]:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "variables.json"
            path.write_text(json.dumps({"variables": [row]}), encoding="utf-8")
            return load_variable_specs(path)

    def test_included_categorical_metadata_requires_complete_unique_levels(self) -> None:
        base: dict[str, object] = {
            "name": "group",
            "display_name": "Group",
            "type": "nominal",
            "role": "predictor",
            "encoding": "one_hot",
            "include_in_model": True,
        }
        with self.assertRaisesRegex(ValueError, "must declare all levels"):
            self._load_single({**base, "levels": []})
        with self.assertRaisesRegex(ValueError, "must not contain duplicates"):
            self._load_single({**base, "levels": ["A", "A"]})
        with self.assertRaisesRegex(ValueError, "exactly two levels"):
            self._load_single(
                {
                    **base,
                    "type": "binary",
                    "encoding": "binary",
                    "levels": [0, 1, 2],
                }
            )
        with self.assertRaisesRegex(ValueError, "reference_level"):
            self._load_single(
                {
                    **base,
                    "levels": ["A", "B"],
                    "reference_level": "C",
                }
            )

    def test_declared_levels_stabilize_dummy_columns_when_fold_lacks_level(self) -> None:
        spec = VariableSpec(
            name="group",
            display_name="Group",
            variable_type=VariableType.NOMINAL,
            role=VariableRole.PREDICTOR,
            levels=("A", "B", "C"),
            reference_level="A",
            encoding="one_hot",
        )
        specs = {"group": spec}

        full, references = build_design_matrix(
            pd.DataFrame({"group": ["A", "B", "C"]}),
            specs=specs,
            columns=["group"],
        )
        fold_without_c, fold_references = build_design_matrix(
            pd.DataFrame({"group": ["A", "B", "B"]}),
            specs=specs,
            columns=["group"],
            reference_levels=references,
        )

        self.assertEqual(list(full.columns), ["group_B", "group_C"])
        self.assertEqual(list(fold_without_c.columns), list(full.columns))
        self.assertEqual(fold_without_c["group_C"].tolist(), [0.0, 0.0, 0.0])
        self.assertEqual(fold_references, {"group": "A"})

    def test_unknown_observed_category_is_rejected_explicitly(self) -> None:
        spec = VariableSpec(
            name="group",
            display_name="Group",
            variable_type=VariableType.NOMINAL,
            role=VariableRole.PREDICTOR,
            levels=("A", "B"),
            reference_level="A",
            encoding="one_hot",
        )

        with self.assertRaisesRegex(
            ValueError,
            "observed level\\(s\\) absent from declared levels.*'C'",
        ):
            build_design_matrix(
                pd.DataFrame({"group": ["A", "C"]}),
                specs={"group": spec},
                columns=["group"],
            )

    def test_polynomial_terms_are_structured_numeric_and_bounded(self) -> None:
        spec = VariableSpec(
            name="x",
            display_name="X",
            variable_type=VariableType.CONTINUOUS,
            role=VariableRole.PREDICTOR,
            encoding="numeric",
        )
        design, _ = build_design_matrix(
            pd.DataFrame({"x": [1.0, 2.0, 3.0]}),
            specs={"x": spec},
            columns=["x"],
            polynomial_terms=[{"variable": "x", "degree": 3}],
        )
        self.assertEqual(list(design.columns), ["x", "x^2", "x^3"])
        self.assertEqual(design["x^2"].tolist(), [1.0, 4.0, 9.0])
        self.assertEqual(design["x^3"].tolist(), [1.0, 8.0, 27.0])
        with self.assertRaisesRegex(ValueError, "only variable and degree"):
            build_design_matrix(
                pd.DataFrame({"x": [1.0, 2.0, 3.0]}),
                specs={"x": spec},
                columns=["x"],
                polynomial_terms=[
                    {
                        "variable": "x",
                        "degree": 2,
                        "formula": "__import__('os')",
                    }
                ],
            )
        with self.assertRaisesRegex(ValueError, "integer from 2 to 5"):
            build_design_matrix(
                pd.DataFrame({"x": [1.0, 2.0, 3.0]}),
                specs={"x": spec},
                columns=["x"],
                polynomial_terms=[{"variable": "x", "degree": 6}],
            )


if __name__ == "__main__":
    unittest.main()
