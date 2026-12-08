# Case C plan — CUMCM-2006-C Q4-Q5 nonlinear can design

`CASE_CLEANLINESS = PARTIAL`: only the local official-statement extraction was read. There is no
case-specific implementation, experiment, measured can, or known answer. Thicknesses and
manufacturing bounds are explicit design assumptions because Q3 measurements were not supplied.

## 1. Problem Understanding — reasoning budget EXTREME

- KNOWN: 355 mL capacity, a cylindrical body plus frustum top, and a request for an optimal design.
- UNKNOWN: measured thicknesses, exact forming limits, seam cost, pressure loading, and monetary
  coefficients.
- GOAL: within one declared manufacturing scenario, minimize material volume while preserving
  capacity and shape obligations.
- HARD_CONSTRAINTS: exact 355 mL internal volume, registered variable bounds, 3–9 mm neck reduction,
  maximum frustum slope, and height/diameter ratio 1.4–2.2.
- SOFT_ASSUMPTIONS: body/frustum/bottom/top thicknesses and manufacturing ranges.
- PHYSICAL_OBLIGATIONS: positive dimensions, top smaller than body, positive slant height, exact
  capacity, and gradual necking.
- LOGICAL_OBLIGATIONS: every candidate, including the baseline, is checked under the same scenario;
  a smaller material objective cannot excuse volume loss.

## 2. Mathematical Abstraction — reasoning budget EXTREME

- OBJECTS: cylindrical shell, frustum shell, top disk, bottom disk, enclosed volume.
- PARAMETERS: target volume, four thicknesses, geometric/manufacturing bounds.
- STATE_VARIABLES: NONE.
- DECISION_VARIABLES: body radius `rb`, top radius `rt`, body height `hb`, frustum height `hf`, all mm.
- OBJECTIVE: minimize material volume
  `2*pi*rb*hb*tb + pi*(rb+rt)*sqrt((rb-rt)^2+hf^2)*tf + pi*rb^2*tbottom + pi*rt^2*ttop`.
- EQUATIONS: cylinder-plus-frustum volume equals 355000 mm3.
- CONSTRAINTS: bounds, neck reduction, slope, and total-height/diameter ratio.
- DOMAIN: four continuous positive real variables.
- UNITS: all lengths mm; objective and volume mm3.
- ESSENCE WITHOUT DOMAIN WORDS: rank a smooth four-dimensional nonlinear feasible manifold by a
  nonlinear scalar cost.

## 3. Structure Discovery — reasoning budget EXTREME

STRUCTURE_CANDIDATE 1:

- CLAIM = the capacity equality is active for every feasible candidate and can eliminate `hb`.
- EVIDENCE = capacity is an equality and the volume is affine in `hb` for fixed other variables.
- COUNTEREXAMPLE_ATTEMPT = if overfill were allowed or headspace were an objective, equality would
  no longer represent the same problem.
- USEFUL_FOR_MODELING = supplies feasible multistart seeds and an independent volume oracle.
- CONFIDENCE = HIGH for the registered scenario.

STRUCTURE_CANDIDATE 2:

- CLAIM = heavier top/bottom gauges create a tradeoff that can favor a narrower top and a larger
  body, but manufacturing bounds may dominate the stationary point.
- EVIDENCE = weighted area terms have different radius dependence.
- COUNTEREXAMPLE_ATTEMPT = equal gauges and no neck constraint recover a symmetric cylinder-like
  design; extreme gauge ratios can reverse active constraints.
- USEFUL_FOR_MODELING = motivates active-constraint inspection and multistart rather than a single
  unconstrained radius formula.
- CONFIDENCE = MEDIUM before solve.

Potential innovation record:

- OBSERVATION = volume equality makes body height a dependent variable.
- MATHEMATICAL_FORM = `hb=(V-V_frustum)/(pi*rb^2)`.
- WHY_INTERESTING = reduces one dimension and makes feasibility-preserving seed construction exact.
- BASELINE_DIFFERENCE = a fixed reference design does not expose the feasible manifold.
- COUNTEREXAMPLE_ATTEMPT = geometric allowances not represented in the volume formula would change
  the elimination.
- USER_DECISION_REQUIRED = TRUE.
- USER_INNOVATION_CONFIRMED = FALSE.

## 4. Model Selection — reasoning budget EXTREME

- SIMPLE_BASELINE_MODEL: `rb=33`, `rt=27`, `hf=15` mm with `hb` solved exactly from capacity.
- PRIMARY_MODEL: smooth weighted-material objective with the full volume, bound, neck, slope, and
  slenderness constraints.
- NECESSARY_INCREMENT: the primary searches the feasible shape manifold and exposes which physical
  assumptions bind; the baseline is only one feasible reference.

## 5. Baseline

The baseline is a plausible, exactly volume-feasible frustum can under the same declared assumptions.
It is not tuned to be poor.

## 6. Solver-family Selection — reasoning budget EXTREME

- MATHEMATICAL_CHARACTERISTICS: continuous; one smooth nonlinear objective; smooth nonlinear
  equality/inequalities; bounds; no residual-estimation target; no dynamics; one objective.
- SELECTED_SOLVER_FAMILY: `NONLINEAR_SMOOTH_OPTIMIZATION` → `scipy.optimize.minimize` (SLSQP),
  with bounds, nonlinear constraints, and fixed multistart.
- WHY_NOT_ALTERNATIVES: root would only locate feasibility and cannot rank designs; least squares
  has no measurement residual objective; LP/MIP cannot faithfully express products, squares, and
  slant height; assignment/ODE have the wrong structure; black-box search discards available
  smoothness.
- CLAIM LIMIT: best independently feasible local candidate among tested starts, never global optimum.

## 7. Solve

Construct multiple capacity-feasible seeds from a fixed grid/seed, solve each locally through the
V2 thin SciPy entry point, independently validate all returned candidates, and choose the best
feasible objective.

## 8. Independent Validation — reasoning budget EXTREME

Recalculate all four material terms, exact volume, every bound, neck reduction, slope, and
slenderness directly from source facts. Do not call a SciPy constraint object. A candidate with a
lower material objective created by shortening the body must be blocked for lost volume.

## 9. Symbolic Cross-check

Verify the derivative of the reduced equal-gauge cylindrical baseline and support the monotonic
decrease of volume-determined height with radius. These checks bound the baseline reasoning; they
do not prove the four-variable constrained problem globally convex.

## 10. Interpretation

Use “best feasible local candidate among tested starts.” Explain active constraints and sensitivity
to assumed gauge/manufacturing limits. Do not call the design the globally optimal real can.

## 11. Minimal Figure

- FIGURE_CLAIM: the selected local design changes the radius/height allocation relative to the
  exactly feasible baseline while retaining the same capacity.
- WHY_THIS_FIGURE: a scaled cross-section makes active neck/slope/height constraints interpretable.
- Planned count: 1.

