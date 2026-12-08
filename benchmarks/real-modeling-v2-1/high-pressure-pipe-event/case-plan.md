# Case B plan — CUMCM-2019-A Q1 pressure threshold event

`CASE_CLEANLINESS = PARTIAL`: the local official-statement extraction and attachment profile were
read, and a topic-selection fixture contains the Q1 text. There is no case-specific dynamic model,
solver code, answer, or experiment. This case isolates one valve-open/injector-off filling event;
it does not claim to solve the full periodic controller.

## 1. Problem Understanding — reasoning budget EXTREME

- KNOWN: pipe dimensions, inlet size, pump pressure, initial/target pressure, flow coefficient,
  density at 100 MPa, elastic-modulus endpoint data, and the pressure-flow relation.
- UNKNOWN: the full 401-row elastic-modulus table in the ingestion source and valve/outflow overlap.
- GOAL: compute the first time a filling transient reaches 150 MPa.
- HARD_CONSTRAINTS: initial pressure is 100 MPa; pressure remains below the 160 MPa pump pressure;
  the event is the first upward zero of `P-150`.
- SOFT_ASSUMPTIONS: elastic modulus is linearly interpolated between retained endpoints; injector
  outflow is absent during this isolated valve-open segment.
- PHYSICAL_OBLIGATIONS: density and modulus stay positive; inlet flow is nonnegative; pressure is
  monotone nondecreasing and cannot cross the pump pressure in the modeled segment.
- LOGICAL_OBLIGATIONS: event direction is upward and terminal; the valve-open segment begins before
  the threshold event.

## 2. Mathematical Abstraction — reasoning budget EXTREME

- OBJECTS: fixed-volume rail, fuel, inlet orifice, high-pressure pump.
- PARAMETERS: volume, area, flow coefficient, pump pressure, modulus law, density anchor.
- STATE_VARIABLES: rail pressure `P(t)` in MPa.
- DECISION_VARIABLES: NONE in this event-prediction subproblem.
- OBJECTIVE: NONE.
- EQUATIONS: `dP/dt = E(P) Q(P)/V`, with
  `Q(P)=C A sqrt(2(P_pump-P)/rho(P))` and `d rho/dP=rho/E(P)`.
- CONSTRAINTS: `100 <= P <= 160`, positive density/modulus, event at `P=150`.
- DOMAIN: continuous time 0–500 ms and scalar continuous state.
- UNITS: pressure MPa, time ms, lengths mm, density mg/mm3, flow mm3/ms.
- ESSENCE WITHOUT DOMAIN WORDS: integrate a monotone nonlinear scalar IVP until its first-passage
  boundary is reached.

## 3. Structure Discovery — reasoning budget EXTREME

STRUCTURE_CANDIDATE 1:

- CLAIM = the event time equals a one-dimensional quadrature
  `integral[dP/f(P), P0, Ptarget]` while `f(P)>0`.
- EVIDENCE = separation of variables for an autonomous scalar ODE.
- COUNTEREXAMPLE_ATTEMPT = outflow, time-varying valves, or a nonpositive rate breaks the reduction.
- USEFUL_FOR_MODELING = provides an independent replay that does not consume the solver event time.
- CONFIDENCE = HIGH inside the isolated segment.

STRUCTURE_CANDIDATE 2:

- CLAIM = pressure is monotone before the event.
- EVIDENCE = every factor in `E(P)Q(P)/V` is positive for 100–150 MPa.
- COUNTEREXAMPLE_ATTEMPT = at/above pump pressure the square-root domain closes; with injector
  outflow the derivative can be negative.
- USEFUL_FOR_MODELING = fixes event direction and makes the first crossing unique.
- CONFIDENCE = HIGH only under the registered event-ordering assumption.

Potential innovation record:

- OBSERVATION = a dynamic event can be validated by a pressure-domain integral.
- MATHEMATICAL_FORM = transform first-passage time from an IVP output into a scalar quadrature.
- WHY_INTERESTING = the validator uses a different mathematical bridge from the time integrator.
- BASELINE_DIFFERENCE = constant-rate baseline evaluates only the initial tangent.
- COUNTEREXAMPLE_ATTEMPT = non-autonomous forcing or sign-changing flow invalidates the transform.
- USER_DECISION_REQUIRED = TRUE.
- USER_INNOVATION_CONFIRMED = FALSE.

## 4. Model Selection — reasoning budget EXTREME

- SIMPLE_BASELINE_MODEL: constant initial pressure rate, giving `t=(150-100)/f(100)`.
- PRIMARY_MODEL: pressure-dependent modulus, density, and pressure-drop flow in a scalar IVP with a
  terminal event.
- NECESSARY_INCREMENT: the primary model represents the slowing inlet pressure difference and
  pressure-dependent compressibility omitted by the tangent baseline.

## 5. Baseline

The constant-rate tangent is dimensionally and physically interpretable over a short interval but
is not expected to remain accurate across a 50 MPa change.

## 6. Solver-family Selection — reasoning budget EXTREME

- MATHEMATICAL_CHARACTERISTICS: continuous scalar state; explicit dynamics; initial condition;
  smooth RHS before pump pressure; event; no objective; no boundary condition.
- SELECTED_SOLVER_FAMILY: `ODE_IVP` → `scipy.integrate.solve_ivp` with events.
- WHY_NOT_ALTERNATIVES: root alone does not propagate the state; least squares has no observation
  residual vector; optimization has no decision objective; dense-grid nearest-threshold search
  discards the event's mathematical meaning.
- CLAIM LIMIT: numerical first-passage result conditional on the isolated filling model.

## 7. Solve

Use the V2 IVP entry point with an upward terminal event, tight tolerances, bounded maximum step,
and dense output only for the trajectory figure.

## 8. Independent Validation — reasoning budget EXTREME

Check the initial condition, state range, monotonicity, event pressure, and event direction. Compute
an independent event-time oracle using adaptive quadrature in pressure space. A candidate with the
solver's event pressure but a shifted event time must be blocked.

## 9. Symbolic Cross-check

Verify that the derived density expression differentiates to `rho/E(P)`. This checks the bridge
between the problem note and the numerical RHS, not solve_ivp itself.

## 10. Interpretation

Report the valve-open time for this isolated event and its difference from the constant-rate
baseline. Do not promote it to a periodic pressure-control policy.

## 11. Minimal Figure

- FIGURE_CLAIM: pressure-dependent filling reaches the registered threshold at a distinct event
  time from the constant-tangent baseline.
- WHY_THIS_FIGURE: the trajectory, pump bound, and event location directly expose first-passage
  semantics and physical bounds.
- Planned count: 1.

