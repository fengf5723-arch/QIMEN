# Competition Figure Semantics

The governing order is:

`Truth > mathematical meaning > judge comprehension > innovation visibility > visual polish`.

## Before selecting a chart

Create a `FigureIntent` with a reviewer question, one reader takeaway, registered evidence sources,
a semantic role, and importance.  Then run the five-part value test: information compression,
structure discovery, mechanism explanation, evidence, and innovation visibility.  If every part is
false, record `NO_FIGURE_NEEDED`.  Word count, desired figure count, and a generic method section
are not value signals.

Use `FigurePriority` to protect page space: S for a supported innovation/structure that the judge
must see, A for the main result or decision, B for validation/diagnostic/robustness evidence, and C
for auxiliary context.  Page limits are spent in that order; they are never figure-count targets.

## Evidence and result semantics

Run `detect_result_type()` from the declared data-generation mechanism.  Deterministic and exact
optimization results do not receive error bars, confidence intervals, p-values, or significance
stars.  Stochastic and simulation results may show named uncertainty only from registered repeats.
Inferential annotations require a registered statistical-inference output, including the estimand,
test/interval definition, multiplicity handling where applicable, and effect size when meaningful.

No chart may smooth, rescale, truncate, interpolate, or recolor data in a way that changes the
registered conclusion.  A plot is a consumer of evidence, never the source of a scientific number.

## Innovation visualization

A supported or conditionally supported structure may emit an advisory `VisualizationCandidate`:

- monotonicity or threshold -> annotated curve or phase view;
- state/dimension compression or pruning -> search-space compression chain with registered counts;
- geometry -> exact object, intersection, path, obstruction, or feasible-region view;
- first passage or event ordering -> threshold/state-transition view;
- frontier or multi-objective conflict -> feasible set/Pareto view;
- approximation versus exact model -> mechanism or geometry comparison with the approximation
  direction and limitation visible.

The candidate preserves its source references, structure status, and `user_original_idea`.  It is
not a proof, an innovation award, or a project Gate.  Missing registered evidence keeps it at the
candidate stage.

## Story and caption

Core figures may use `context -> structure -> method -> result` or `problem -> conventional
limitation -> discovered structure -> method -> benefit`, but only when every link is registered.
Captions answer both “what is shown?” and “so what?”, state source/method and limitations, and never
upgrade association to causation, feasibility to optimality, simulation to proof, or an evaluated
frontier to a global frontier.

Quantitative graphics are code-first and export SVG/PDF plus a high-resolution PNG preview.  AI
image generation is limited to non-quantitative conceptual assistance and cannot encode exact
values, geometry, trajectories, uncertainty, rankings, or optimization results.
