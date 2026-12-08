"""Prediction, optimization, and evaluation reporting helpers."""

from .paper_renderer import (
    render_evaluation_fragments,
    render_optimization_fragments,
    render_prediction_fragments,
    render_template,
)
from .optimization_outputs import (
    generate_optimization_figures,
    generate_pareto_figure,
    generate_structure_figures,
)
from .evaluation_outputs import (
    evaluation_audit_markdown,
    generate_evaluation_figures,
    stability_markdown,
    transformations_markdown,
    write_matrix_csv,
    write_rows_csv,
)

__all__ = [
    "render_evaluation_fragments",
    "render_optimization_fragments",
    "render_prediction_fragments",
    "render_template",
    "generate_optimization_figures",
    "generate_pareto_figure",
    "generate_structure_figures",
    "evaluation_audit_markdown",
    "generate_evaluation_figures",
    "stability_markdown",
    "transformations_markdown",
    "write_matrix_csv",
    "write_rows_csv",
]
