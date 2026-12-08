# Chart Selection by Data Semantics

`Beautify Mode` preserves data, chart type, and meaning.  `Redesign Mode` may change the chart type
while preserving data and conclusions.

| Data or mathematical semantics | Preferred candidates | Important rejection rule |
| --- | --- | --- |
| ordered time/change | line, step, interval plot, small multiples | no interval without registered uncertainty |
| category comparison | dot plot, sorted bar, lollipop | do not default to pie or truncate the value axis to exaggerate |
| two-variable relation | scatter, registered regression, residual plot | association is not a causal mechanism |
| parameter grid | heatmap, contour, conditional surface | 3D only when geometry adds information |
| spatial/geometric | trajectory, map, exact geometry, spatial heatmap | perspective is not a distance or contact certificate |
| optimization | feasible region, objective landscape, Pareto set, convergence, compression chain | distinguish evaluated points, feasibility, bounds/gap, and proof status |
| multiple schemes and indicators | dot matrix, heatmap, parallel coordinates, grouped bar | radar is conditional, not the default |
| repeated stochastic output | distribution, ECDF, quantiles, named interval | uncertainty comes from registered repeats |

Prefer a table when exact lookup is the main task and a figure reveals no pattern.  Prefer small
multiples to a dense bundle of lines.  Prefer 2D encodings unless a third dimension is part of the
mathematical claim rather than decoration.

## Publication-Grade Composite Templates

Registered in `cumcm_lab.figures.templates.TEMPLATE_RENDERERS` (backed by `composite_templates.py`, default `double_column`):

| Template ID | Data / modeling semantics | Required evidence | Rejection rule |
| --- | --- | --- | --- |
| `paired-raincloud` | paired or multi-condition distribution comparison (baseline vs. proposed) | finite numeric observations per condition (`n >= 3`) | do not draw paired lines when observations are unmatched |
| `cv-roc-ci` | cross-validated binary classification discrimination across folds/models | per-fold `(fpr, tpr)` arrays in `[0, 1]` | do not fabricate CI bands from a single split |
| `taylor-diagram` | multi-model skill comparison via std, Pearson correlation, and centered RMSD | positive `reference_std` (or `reference`) and model `(std, corr)` or predictions | do not claim superiority from correlation alone without dispersion/RMSD |
| `prediction-marginal-grid` | true-vs.-predicted agreement with marginal distributions and error metrics | paired `y_true` and `y_pred` arrays (`n >= 3`) | preserve held-out split; do not report training-set metrics as generalization |
| `corr-split-violin` | joint feature correlation structure and two-group distributional shift | correlation matrix or feature matrix + two-group observations | correlation heatmap is not a causal graph |
| `shap-summary-combo` | global mean `\|SHAP\|` importance paired with signed instance-level effects | aligned 2D `shap_values` and `feature_values` arrays + `feature_names` | SHAP reflects model attribution, not causal treatment effect |

## Data Plots vs. Draw.io Conceptual Diagrams

- **Quantitative / data-driven figures** (trajectories, residuals, Pareto trade-offs, ROC/CI, Taylor skill, correlations, SHAP) MUST be rendered programmatically via Matplotlib templates (or Origin when requested) from frozen numeric snapshots; never hand-trace fake curves in Draw.io.
- **Non-data conceptual diagrams** (full-paper technical roadmaps, modeling workflow architectures, decision flowcharts, multi-actor swimlanes) SHOULD use QIMEN's native editable vector schematic pipeline (`cumcm_lab.figures.academic_svg` / `mechanism-strategy`, or local Draw.io CLI when installed on the host) for crisp orthogonal routing and editable vector boxes.
- **Monochrome / print verification:** enable `export_figure(..., grayscale_preview=True)` when checking grayscale distinguishability (`<stem>.grayscale.png`), ensuring series remain separable by linestyle, marker, or hatch rather than color alone.
