# Case A plan — CUMCM-2015-A Q2 solar-shadow location

`CASE_CLEANLINESS = PARTIAL`: only the local official-statement extraction and the official
Attachment 1 profile were read. No solution paper, answer, case-specific implementation, or
historical experiment exists in the repository. The profile retains only head/tail rows, so this
is a real-data subcase rather than a full Q2 reconstruction.

## 1. Problem Understanding — reasoning budget EXTREME

- KNOWN: measurement date, Beijing times, nine official shadow-tip coordinate rows, vertical rod,
  horizontal ground, and the task of returning possible locations.
- UNKNOWN: latitude, longitude, rod height, and rotation between the worksheet axes and local
  east/north. The exact astronomical ephemeris and the unretained middle rows are also unknown.
- GOAL: find a geographically plausible parameter vector whose solar-ray geometry closes.
- HARD_CONSTRAINTS: four selected coordinate relations must equal their observations; latitude,
  longitude, height, and rotation remain in the registered domain; sun elevation must be positive.
- SOFT_ASSUMPTIONS: low-order declination and equation-of-time formulae approximate the Sun.
- PHYSICAL_OBLIGATIONS: a shadow points opposite the horizontal solar ray, its length is positive,
  and one rigid rotation maps every east/north shadow vector into the worksheet axes.
- LOGICAL_OBLIGATIONS: time order is preserved and validation rows are not used by the root solve.

## 2. Mathematical Abstraction — reasoning budget EXTREME

- OBJECTS: vertical rod, ground plane, solar direction, shadow vector, coordinate frame.
- PARAMETERS: date, Beijing time, standard meridian, observed coordinates.
- STATE_VARIABLES: NONE.
- DECISION_VARIABLES: latitude `phi` (degree), longitude `lambda` (degree east), rod height `h`
  (m), axis rotation `theta` (rad).
- OBJECTIVE: NONE for the primary root model.
- EQUATIONS: for the first and last registered observations, rotated east/north shadow components
  equal `(x, y)`, giving four nonlinear equations in four unknowns.
- CONSTRAINTS: registered geographic/height/rotation bounds and positive solar elevation.
- DOMAIN: continuous real variables; longitude 70–140 E, latitude -60–60.
- UNITS: angles are converted to radians internally; coordinates and height are metres.
- ESSENCE WITHOUT DOMAIN WORDS: recover a four-parameter rigid geometric transform by solving
  `F(z)=0`, then test whether withheld vectors follow the same transform.

## 3. Structure Discovery — reasoning budget EXTREME

STRUCTURE_CANDIDATE 1:

- CLAIM = rotation preserves the shadow-vector norm, so length information is independent of
  worksheet orientation.
- EVIDENCE = orthogonal-transform identity.
- COUNTEREXAMPLE_ATTEMPT = allow anisotropic scaling; the identity fails, which is excluded by the
  coordinate contract but remains a measurement-risk boundary.
- USEFUL_FOR_MODELING = exposes height/location information separately from orientation and gives
  an independent geometry check.
- CONFIDENCE = HIGH (conditional on equal coordinate scales).

STRUCTURE_CANDIDATE 2:

- CLAIM = afternoon hour angle increases with time at fixed longitude, but shadow length need not
  be globally monotone for arbitrary latitude/date windows.
- EVIDENCE = all nine retained rows lengthen over the registered interval.
- COUNTEREXAMPLE_ATTEMPT = a time window crossing local noon reverses the trend.
- USEFUL_FOR_MODELING = only a local plausibility check; it is not promoted to a global theorem.
- CONFIDENCE = MEDIUM on this interval, LOW globally.

Potential innovation record:

- OBSERVATION = norm invariance removes the unknown coordinate-axis rotation.
- MATHEMATICAL_FORM = `x^2+y^2 = h^2(1-u^2)/u^2`, where `u` is solar elevation component.
- WHY_INTERESTING = suggests a lower-dimensional location/height solve before orientation recovery.
- BASELINE_DIFFERENCE = the direct four-variable closure does not exploit this elimination.
- COUNTEREXAMPLE_ATTEMPT = unequal axis scales or non-horizontal ground invalidates the reduction.
- USER_DECISION_REQUIRED = TRUE.
- USER_INNOVATION_CONFIRMED = FALSE.

## 4. Model Selection — reasoning budget EXTREME

- SIMPLE_BASELINE_MODEL: infer parameters from shadow lengths only using bounded nonlinear least
  squares; it ignores direction and cannot identify axis rotation.
- PRIMARY_MODEL: four original coordinate equalities at two separated times, followed by withheld
  coordinate replay.
- NECESSARY_INCREMENT: direction plus rigid rotation supplies the geometric closure missing from
  the length-only baseline.

## 5. Baseline

The length-only baseline is correct for the registered solar approximation but under-identifies
orientation. It is used to expose identifiability, not as an intentionally weak straw model.

## 6. Solver-family Selection — reasoning budget EXTREME

- MATHEMATICAL_CHARACTERISTICS: continuous; no objective; explicit four-equation structure;
  smooth trigonometric relations; no dynamics; no boundary condition; zero objectives.
- SELECTED_SOLVER_FAMILY: `ROOT_SYSTEM` → `scipy.optimize.root`.
- WHY_NOT_ALTERNATIVES: `minimize` would invent an objective; `least_squares` is reserved for a
  stability comparison across all retained rows; LP/MIP cannot represent the trigonometric closure.
- CLAIM LIMIT: candidate root until original coordinates and geometry are independently replayed.

## 7. Solve

Use geographically dispersed initial guesses, deduplicate converged in-domain roots, and choose the
candidate with the smallest withheld coordinate residual. Run all-row bounded least squares only as
a stability comparison; it does not replace the root formulation.

## 8. Independent Validation — reasoning budget EXTREME

Independently reconstruct solar components and rotated shadow coordinates from the frozen facts.
Report the original-equation residual vector, maximum absolute residual, L2 residual, norm identity,
positive elevation, domain checks, and withheld-row RMSE. A finite in-domain pseudo-root obtained by
perturbing longitude must be blocked even if an injected status says success.

## 9. Symbolic Cross-check

Use the V2 thin verifier to prove the rotation/norm equivalence. Complex trigonometric parameter
identifiability remains numerical; `UNRESOLVED` would be acceptable.

## 10. Interpretation

Any location is conditional on the retained excerpt and low-order solar formula. It is a possible
location candidate, not an official Q2 answer or clean holdout result.

## 11. Minimal Figure

- FIGURE_CLAIM: one rigid solar-geometry model nearly overlays retained official shadow endpoints.
- WHY_THIS_FIGURE: observed/predicted coordinate geometry reveals direction and residual structure
  more directly than a decorative map.
- Planned count: 1.

