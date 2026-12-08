# Figure Template Archetypes

Templates are rendering archetypes selected after a FigureSpec is approved. They do not choose the scientific claim and do not create missing uncertainty. The table lists the archetypes; the 25 renderable templates are registered in `src/cumcm_lab/figures/templates.py` and `src/cumcm_lab/figures/composite_templates.py`.

| Template | Primary reviewer use | Minimum evidence | Common misuse to reject |
|---|---|---|---|
| trend + uncertainty | trajectory, threshold, forecast boundary | ordered x/y and registered interval or explicit point-only status | invented confidence band; future leakage |
| model comparison | same-protocol baseline comparison | comparable metric rows, baseline, direction | mixed folds/metrics; truncated scale used to exaggerate |
| residual/diagnostic | adequacy, bias, calibration, influence | residual/diagnostic table | automatic deletion of outliers |
| sensitivity/robustness | stability under admissible changes | registered scenarios or perturbations | post-hoc parameter fishing |
| Pareto/feasible region | feasibility, trade-off, optimality boundary | evaluated points and feasibility/status fields | drawing an unevaluated region as feasible; claiming global frontier |
| heatmap/ranking stability | method/weight/perturbation stability | comparable ranking or stability matrix | interpreting sample-derived weight as absolute importance |
| 2D/3D structure/path | topology, path, spatial certificate | registered nodes/edges/coordinates/certificate | using perspective as numeric proof |
| mechanism/strategy schematic | assumptions, abstraction, evidence-producing workflow | registered mechanism/workflow facts | slide-style decoration; causal arrows without evidence |
| threshold/phase | monotonic region, first crossing, phase or piecewise boundary | ordered values and registered threshold/definition | invented transition; uncertainty implied by decoration |
| search-space compression | visible structural/algorithmic reduction | ordered stages and registered candidate counts | unregistered counts; treating runtime alone as structural proof |

All templates must support single-column and double-column profiles, semantic colors, editable SVG text, PDF, high-resolution PNG, a source manifest, and final-size QA.


## Competition evidence compositions

Choose the composition from the mathematical argument, not the desired number of panels.

- **Decision and trade-off:** a parameter landscape identifies binding constraints; evaluated feasible/Pareto points expose the trade-off; a perturbation panel checks the selected decision. Use `HERO_LEFT` when the landscape is the main explanation, or `HORIZONTAL_2` when two pieces of evidence suffice.
- **Prediction and failure:** compare held-out observations, predictions and the same-protocol baseline; use residuals or scenario errors to reveal where the model fails. Preserve the training/test boundary. Repeating RMSE, MAE and R² in three decorative charts rarely adds three different pieces of evidence.
- **Structure and mechanism:** show the actual geometry/network, its mathematical abstraction, then the consequence (path, state reduction, constraint or solution). An algorithm flowchart alone does not explain why the model works.
- **Regime and robustness:** a registered parameter grid shows transitions; one-dimensional slices make the crossing interpretable; registered perturbations show whether a decision changes. Do not call a one-at-a-time scenario sweep a global Sobol sensitivity analysis.

At final paper width, verify that the main finding can be located, each panel adds a distinct argument, cross-panel colors and units have consistent meanings, and labels/legends remain readable. Dense networks need an evidence-based subset, aggregation or overview/detail arrangement, not smaller labels. Schematic coordinates are not a geographic map.

## Existing template inputs for these compositions

The fields below extend existing panel-data snapshots; no new FigureSpec version or plotting dependency is required.

### Parameter landscape: `parameter-contour`

Required: `x`, `y`, `z` with `z.shape == (len(y), len(x))`. Optional `constraints` is a list of `{values, level, label}` where each finite grid matches `z`; each contour marks the declared level of an independently computed constraint. Optional `label_position: [x, y]` places its inline label at a readable point on that contour. Optional boolean `feasible` has the same shape and hatches the sampled infeasible region. Supply the meaning/direction of each inequality in the caption. The mask and contour are grid-based visualizations, not a continuous feasibility proof.

`optimum: [x, y]` retains the existing field name; its default label is “Selected evaluated point”. Supply `optimum_label` with the actual solution status. `colorbar_label`, `xlabel`, `ylabel`, `cmap` and `levels` control truthful presentation. Use explicit `vmin` / `vmax` to share the numerical color scale with another contour or heatmap. An isolated panel must not hide a changed color scale when compared with another panel.

### Evaluated trade-off: `pareto-feasible-region`

Required: `x`, `y`, `feasible`, `frontier`. A frontier point must also be feasible; `selected_index` must identify an evaluated feasible point. Compute dominance in the modeling stage using the declared objective directions. This renderer does not infer global optimality.

The default draws discrete nondominated points. `connect_frontier: true` adds a dashed guide to those evaluated points, not a certified continuous frontier. Optional `x_threshold` / `y_threshold` and their corresponding `_label` fields show registered limits. Use `selected_label`, `frontier_label` and objective-axis labels to state the scientific meaning rather than template terminology.

### Two-sided scenarios: `sensitivity-robustness`

The existing `labels`, `values`, `baseline` input remains supported. For matched lower/higher-input scenarios, supply `labels`, `low_values`, `high_values`, `baseline`, `low_label` and `high_label`; both arrays contain computed outcome values, not error lengths. Rows are ordered by maximum absolute departure from baseline. `decision_threshold` and `threshold_label` may show a real decision boundary. These bars are scenario responses, not confidence intervals or global sensitivity indices.

### Technical route and mechanism cards: `mechanism-strategy`

Required: `nodes` and `edges`. Set `boxes: true` (or per-node `box: true` / `sublabel`) to render rounded mechanism/route cards with role-colored borders (`input`, `assumption`, `calculation`, `evidence`, `limitation`) and secondary formula/constraint sublabels. Optional `stages` (`[{x0, y0, width, height, label}]`) draws dashed phase-grouping containers for full-paper technical route diagrams. Every arrow and node must reflect registered modeling steps or evidence; do not draw unimplemented modules.

### 2D geometric / control-volume schematic: `coverage-region`

Supports `sites` + `radius` + optional `domain_radius`, and additionally optional `polygons` (`[{vertices, label, fill, linestyle, role}]` for control volumes, occlusion envelopes, or feasible regions), `rays` / `vectors` (`[{start, end, label, role}]` for bearing lines, incident rays, or force vectors), and `annotations` (`[{x, y, text}]`). Coordinates must come from the registered geometric parameterization.

### Composite and export

The existing multi-panel renderer supports heatmaps and parameter contours with panel-local colorbars. A shared legend still requires matching scientific meanings across panels; a colorbar is not merged into that legend. Reserve enough panel space for its unit and tick labels. Native multi-axis diagnostics still require their own layout.

Export the same fixed physical canvas to editable SVG, PDF and high-resolution PNG. Rasterized artists in PDF/SVG use the requested export DPI. The PNG is a preview; the vector originals and generating data/code remain the reusable deliverables. Final-size visual inspection is still necessary.

## External implementation references

These are methodological references, not copied code or required dependencies:

- [pymoo visualization](https://github.com/anyoptimization/pymoo): match objective-space dimension and decision questions to scatter, parallel-coordinate or other views; do not label every plotted set a global Pareto front.
- [SALib](https://github.com/SALib/SALib): preserve the distinction between scenario perturbations and defined sensitivity estimators such as Morris/Sobol.
- [Matplotlib savefig](https://matplotlib.org/stable/api/_as_gen/matplotlib.figure.Figure.savefig.html): fixed output dimensions and DPI for rasterized parts of vector exports. Unconditional tight cropping changes the final physical canvas.
