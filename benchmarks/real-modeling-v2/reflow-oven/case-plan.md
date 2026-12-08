# CUMCM-2020-A-Q1 capability-proof plan

This is a private, local research-mode capability proof. It uses only the official problem statement and attachment already present in the repository cache. Topic-selection fixtures have exposed the problem family, so `CASE_CLEANLINESS = PARTIAL`; no paper, official answer, participant code, or frozen result is used.

## Problem understanding

- Known: eleven 30.5 cm zones, 5 cm gaps, 25 cm front/back regions, room temperature 25 °C, calibration setpoints and speed 70 cm/min, 709 measured center temperatures, and a target setting at 78 cm/min.
- Unknown: effective thermal response time of the welding-area center and the exact uncontrolled boundary temperature field.
- Goal: calibrate a small mechanism model from the official trace, then produce the Q1 target trace and four requested location temperatures.
- Hard obligations: preserve units; keep both response times positive and inside preregistered bounds; satisfy the measured initial state; integrate only over the physical furnace length; recompute the fitted residual from the official workbook; do not label a local parameter estimate globally optimal or uniquely identified.
- Soft assumptions: a one-state lumped thermal model; a piecewise-linear ambient profile through zone centers; different heating and cooling time constants only if they measurably improve the single-time-constant baseline.

## Mathematical abstraction

- Object: the center of the board's welding area moving at constant speed.
- State: center temperature `T(t)` in °C.
- Input: local furnace-air temperature `A(x)` with `x = v t`.
- Parameters: positive `tau_heating` and `tau_cooling`, in seconds.
- Dynamics: `dT/dt = (A(vt)-T)/tau`, using the heating constant when `A >= T` and the cooling constant otherwise.
- Observations: official attachment pairs `(t_i, y_i)`.
- Residuals: `r_i(theta) = T(t_i; theta) - y_i`.
- Output: fitted parameters, calibration residuals, threshold event time, target curve, and requested point temperatures.

After removing the application language, this is a bounded nonlinear parameter-estimation problem whose residual evaluation contains an ODE initial-value problem.

## Structure discovery

- Spatial-to-temporal reduction: constant belt speed turns one-dimensional position into time, avoiding a separate moving-boundary PDE.
- First-order lag: for constant local air temperature, the state approaches it exponentially and cannot overshoot it.
- Piecewise behavior: heating and cooling may have different effective response times; the two-parameter model is retained only after the preregistered baseline comparison.
- Threshold: the sensor activation is a first-passage event at 30 °C and should be located by an ODE event, not a coarse reporting grid.
- Counterexample: a negative time constant would reverse relaxation and is physically rejected; a perturbed candidate that violates the original data residual must fail the independent checker.

`OBSERVED_STRUCTURE = spatial-to-temporal reduction + first-order thermal lag`

`WHY_INTERESTING = it reduces a moving thermal mechanism to a scalar ODE while keeping a direct physical residual`

`POSSIBLE_INNOVATION_DIRECTION = user may later decide whether asymmetric heating/cooling response has enough physical and empirical support to retain`

`USER_INNOVATION_CONFIRMED = FALSE`

## Model and solver selection

- Baseline: one positive time constant fitted to all observations.
- Candidate: separate positive heating/cooling time constants.
- Outer family: `NONLINEAR_LEAST_SQUARES`, because a residual vector is explicit; generic `minimize` is not the primary choice.
- Inner family: `ODE_IVP`, because the state, initial value, parameters, and finite travel interval are explicit.
- SciPy calls: `least_squares` and `solve_ivp` with an event for 30 °C.
- SymPy check: independently differentiate the closed-form constant-air segment solution and compare it with the proposed ODE.

## Independent validation fixed before execution

The solver path uses `solve_ivp` and one ambient-profile implementation. The validation path rebuilds the ambient nodes from source facts, performs manual segment interpolation, and advances temperature with an exact frozen-input exponential recurrence on a 0.02 s grid. It does not import the solver residual or ambient helper.

The candidate passes only if all preregistered conditions in `source-facts.json` hold: parameter bounds, calibration RMSE, maximum data residual, solver-versus-replay temperature difference, event-time agreement, initial condition, and physical temperature range. Numeric spot agreement is not presented as a symbolic proof.

## Figure intent

1. Calibration figure: answer whether the mechanism follows the official trace and where residual structure remains; show observed, baseline, selected model, independent replay, and residuals.
2. Target figure: answer how the predicted center temperature responds along the furnace; show local air input, target temperature, sensor event, 217 °C reference, and requested locations.
