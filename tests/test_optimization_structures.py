from __future__ import annotations

import unittest

from src.cumcm_lab.optimization.structures.assignment import (
    build_assignment_problem,
    validate_assignment,
)
from src.cumcm_lab.optimization.structures.covering import (
    build_set_cover_problem,
    validate_set_cover,
)
from src.cumcm_lab.optimization.structures.facility import (
    build_facility_location_problem,
    greedy_facility_location,
    validate_facility_location,
)
from src.cumcm_lab.optimization.structures.network import (
    build_shortest_path_problem,
    shortest_path,
    validate_shortest_path,
)
from src.cumcm_lab.optimization.structures.transportation import (
    build_transportation_problem,
    validate_transportation,
)
from src.cumcm_lab.optimization.types import VariableType


class OptimizationStructureTests(unittest.TestCase):
    def test_assignment_formulation_and_independent_check(self) -> None:
        problem = build_assignment_problem(
            [[4.0, 1.0], [2.0, 3.0]],
            agents=["A", "B"],
            tasks=["T1", "T2"],
        )
        values = {
            "x_a0_t0": 0.0,
            "x_a0_t1": 1.0,
            "x_a1_t0": 1.0,
            "x_a1_t1": 0.0,
        }
        report = validate_assignment(problem, values)

        self.assertEqual(len(problem.variables), 4)
        self.assertEqual(len(problem.constraints), 4)
        self.assertTrue(
            all(variable.variable_type is VariableType.BINARY for variable in problem.variables)
        )
        self.assertTrue(report["feasible"])
        self.assertEqual(report["task_assignment_counts"], [1.0, 1.0])
        self.assertEqual(report["agent_assignment_counts"], [1.0, 1.0])
        self.assertEqual(report["objective_recalculated"], 3.0)

    def test_transportation_formulation_preserves_balance_without_dummy_node(self) -> None:
        problem = build_transportation_problem(
            supply=[5.0, 5.0],
            demand=[4.0, 6.0],
            costs=[[1.0, 3.0], [2.0, 1.0]],
        )
        values = {
            "x_o0_d0": 4.0,
            "x_o0_d1": 1.0,
            "x_o1_d0": 0.0,
            "x_o1_d1": 5.0,
        }
        report = validate_transportation(problem, values)

        self.assertEqual(len(problem.variables), 4)
        self.assertEqual(len(problem.constraints), 4)
        self.assertTrue(problem.metadata["balanced"])
        self.assertFalse(problem.metadata["dummy_node_added"])
        self.assertTrue(report["feasible"])
        self.assertEqual(report["sent_by_origin"], [5.0, 5.0])
        self.assertEqual(report["received_by_destination"], [4.0, 6.0])
        self.assertEqual(report["objective_recalculated"], 12.0)

    def test_shortest_path_algorithm_and_flow_formulation_agree(self) -> None:
        nodes = ["A", "B", "C"]
        edges = [("A", "B", 1.0), ("B", "C", 2.0), ("A", "C", 5.0)]
        exact = shortest_path(nodes, edges, "A", "C")
        problem = build_shortest_path_problem(nodes, edges, "A", "C")
        values = {"x_e0": 1.0, "x_e1": 1.0, "x_e2": 0.0}
        report = validate_shortest_path(problem, values)

        self.assertTrue(exact["reachable"])
        self.assertEqual(exact["path"], ["A", "B", "C"])
        self.assertEqual(exact["cost"], 3.0)
        self.assertEqual(exact["algorithm"], "dijkstra")
        self.assertEqual(len(problem.constraints), 3)
        self.assertTrue(report["feasible"])
        self.assertEqual(report["path"], ["A", "B", "C"])
        self.assertEqual(report["objective_recalculated"], 3.0)

    def test_set_cover_formulation_and_coverage_check(self) -> None:
        problem = build_set_cover_problem(
            coverage=[
                [1, 1, 0],
                [0, 1, 1],
                [0, 0, 1],
            ],
            costs=[2.0, 2.0, 1.0],
        )
        values = {"x_f0": 1.0, "x_f1": 1.0, "x_f2": 0.0}
        report = validate_set_cover(problem, values)

        self.assertEqual(len(problem.variables), 3)
        self.assertEqual(len(problem.constraints), 3)
        self.assertTrue(report["feasible"])
        self.assertEqual(report["coverage_totals"], [1.0, 2.0, 1.0])
        self.assertEqual(report["objective_recalculated"], 4.0)

        missing = validate_set_cover(
            problem,
            {"x_f0": 1.0, "x_f1": 0.0, "x_f2": 0.0},
        )
        self.assertFalse(missing["feasible"])

    def test_facility_location_activation_capacity_and_baseline(self) -> None:
        problem = build_facility_location_problem(
            fixed_costs=[5.0, 4.0],
            assignment_costs=[[1.0, 5.0], [4.0, 1.0]],
            demands=[2.0, 2.0],
            capacities=[4.0, 4.0],
        )
        values = {
            "y_f0": 1.0,
            "x_f0_c0": 2.0,
            "x_f0_c1": 0.0,
            "y_f1": 1.0,
            "x_f1_c0": 0.0,
            "x_f1_c1": 2.0,
        }
        report = validate_facility_location(problem, values)
        baseline, details = greedy_facility_location(
            [5.0, 4.0],
            [[1.0, 5.0], [4.0, 1.0]],
            demands=[2.0, 2.0],
            capacities=[4.0, 4.0],
        )

        self.assertTrue(report["feasible"])
        self.assertEqual(report["objective_recalculated"], 13.0)
        self.assertTrue(details["feasible"])
        self.assertTrue(validate_facility_location(problem, baseline)["feasible"])


if __name__ == "__main__":
    unittest.main()
