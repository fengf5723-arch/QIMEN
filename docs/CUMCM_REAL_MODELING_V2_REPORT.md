# CUMCM Real Modeling Capability V2 handoff

## Executive verdict

```text
REAL_MODELING_V2_COMPLETE = TRUE
REPO_PROTECTED = TRUE
DEPENDENCIES_INSTALLED = NONE
FULL_SUITE_RUN = NO
TEST_BUDGET_USED = LOW
```

This iteration added mathematical problem-family selection, mature nonlinear/ODE computation, symbolic cross-checking, and independently authored problem-level residual replay. It did not add a Gate, Schema, Manifest, renderer, agent, workflow framework, or solver state machine.

## Repository protection and frozen starting state

```text
CURRENT_BRANCH = zcode/cumcm-visual-evidence-v1
CURRENT_HEAD = 0eadbbc765b67b5f1a9e5f75447257fb36817f94
TRACKED_CHANGED_AT_START = 47
UNTRACKED_FILES_AT_START = 120
GIT_RESET = NOT_RUN
GIT_CLEAN = NOT_RUN
GIT_CHECKOUT = NOT_RUN
AUTO_STASH = NOT_RUN
```

The complete starting path list was captured before edits in the task execution log. Existing dirty changes were left in place. The only tracked files changed by this task were clean at the start:

- `src/cumcm_lab/optimization/selection.py`
- `src/cumcm_lab/optimization/validation.py`

No modified user file was overwritten, and no frozen result or 2025-A artifact was touched.

## Files modified and created

```text
FILES_MODIFIED =
  src/cumcm_lab/optimization/selection.py
  src/cumcm_lab/optimization/validation.py

FILES_CREATED =
  src/cumcm_lab/optimization/scipy_families.py
  src/cumcm_lab/reasoning/symbolic_verifier.py
  scripts/run_real_modeling_v2_case.py
  tests/test_real_modeling_v2.py
  benchmarks/real-modeling-v2/reflow-oven/source-facts.json
  benchmarks/real-modeling-v2/reflow-oven/case-plan.md
  benchmarks/real-modeling-v2/reflow-oven/experiments/EXP-RMV2-001/*
  docs/CUMCM_REAL_MODELING_V2_REPORT.md
```

## CURRENT_SOLVER_FLOW

The pre-existing production flow was reconstructed from imports and live function calls, not documentation:

```text
optimization config
  -> optimization.config.build_problem
  -> linear OptimizationProblem
  -> optimization.pipeline.run_optimization_pipeline
       -> run_baseline
       -> optimization.solvers.solve
            -> optimization.selection.select_solver
            -> solvers.registry.detect_solver_capabilities
            -> ScipyLinprogAdapter / ScipyMilpAdapter / EnumerationAdapter
       -> optimization.validation.validate_solution
       -> experiment evidence / results manifest / state
```

The existing model representation is intentionally linear. The validator recomputes bounds, integrality, constraint values, and objective, but it consumes the same `OptimizationProblem`; it therefore cannot by itself prove that the problem object is a faithful transcription of the source statement.

The V2 additive flow is:

```text
ProblemCharacteristics
  -> select_solver_family
  -> a named thin SciPy call
  -> numerical candidate
  -> separately authored source-fact residual/replay
```

This leaves the LP/MIP flow unchanged. Unknown mathematical profiles return `UNRESOLVED` and go back to abstraction.

## SCIPY_ROUTING

```text
NONLINEAR_SMOOTH = IMPLEMENTED
NONLINEAR_LEAST_SQUARES = IMPLEMENTED
ROOT_SYSTEM = IMPLEMENTED
ODE_IVP = IMPLEMENTED
ODE_BVP = DEFERRED
ASSIGNMENT = IMPLEMENTED
INTERPOLATION = IMPLEMENTED
BLACK_BOX_GLOBAL = IMPLEMENTED
```

- `NONLINEAR_SMOOTH_OPTIMIZATION` routes only from continuous, smooth, nonlinear objectives and limits the claim to a local candidate.
- `NONLINEAR_LEAST_SQUARES` takes precedence when a residual vector is explicit.
- `ROOT_SYSTEM` recomputes `||F(x*)||` after SciPy returns.
- `ODE_IVP` preserves event functions and dense output; the real case uses a first-passage event.
- `ODE_BVP` can be recognized but was not wired to an execution function because no selected real case needed it.
- Pure assignment uses `linear_sum_assignment`; interpolation distinguishes shape-preserving PCHIP from smooth-derivative cubic splines.
- Bounded black-box search uses `differential_evolution`, but its result is explicitly limited to a best observed bounded-search candidate.

No mature numerical algorithm was reimplemented.

## SYMPY_VERIFIER

```text
SYMBOLIC_EQUIVALENCE = IMPLEMENTED
DERIVATIVE_CHECK = IMPLEMENTED
EQUATION_BACKSUBSTITUTION = IMPLEMENTED
MONOTONICITY_SUPPORT = IMPLEMENTED
LARGE_SYMBOLIC_FRAMEWORK_CREATED = FALSE
```

The verifier returns `VERIFIED / DISPROVED / UNRESOLVED`, or `SUPPORTED / CONTRADICTED / UNRESOLVED` for monotonicity. It applies operation-count guards, a lightweight time limit, structured errors, domain/denominator checks, and graceful fallback. The file is 295 lines, slightly above the suggested 100–250 lines because all four requested checks plus timeout, complexity, real-domain, and structured-fallback behavior are present; it remains one module with no parser framework or symbolic model-selection layer.

Evidence:

- The real case's exponential segment derivative was independently differentiated and returned `VERIFIED`, difference `0`.
- The smoke test deliberately supplied the false derivative `d(x^3)/dx = 2x`; SymPy returned `DISPROVED`.
- A squared-equation-style extraneous candidate was rejected by substitution into the original square-root equation.
- No naturally occurring derivation error was found in the real case; none is claimed.

## INDEPENDENT_VALIDATION

```text
LINEAR = EXISTING_UNCHANGED
NONLINEAR = IMPLEMENTED
ODE = IMPLEMENTED_IN_REAL_CASE
PROBLEM_LEVEL_RESIDUAL_PATTERN = IMPLEMENTED
SOLVER_CONSTRAINT_REUSED_AS_PROOF = FALSE
```

`validate_problem_level_residual` accepts a separately authored evaluator and has no access to solver constraint objects. The real-case solver path uses `solve_ivp`, NumPy interpolation, and the fitted residual closure. The validator independently:

1. reloads frozen source facts and official observations;
2. rebuilds zone-center nodes without importing the solver ambient helper;
3. performs manual segment interpolation;
4. advances temperature using an exact frozen-input exponential recurrence on a 0.02 s grid;
5. recomputes observation residuals, parameter bounds, the initial condition, physical range, and first-passage time.

The failure test gave a solver-like candidate `x=1.5` for `x^2-2=0`; the independent residual was `0.25`, so it failed despite the candidate being finite and in bounds. This is the concrete case where a status-like candidate alone cannot establish correctness.

## REAL_CASE

```text
CASE = CUMCM-2020-A-Q1-CAPABILITY-PROOF
CASE_SOURCE = official 2020 A problem + official attachment, locally cached and hash checked
CASE_CLEANLINESS = PARTIAL
PROBLEM_CLASSIFICATION_CORRECT = TRUE
ABSTRACTION_QUALITY = HIGH
STRUCTURE_DISCOVERY_VALUE = HIGH
SOLVER_FAMILY_SELECTED = NONLINEAR_LEAST_SQUARES containing ODE_IVP
SOLVER_REASONING_VALID = TRUE
SCIPY_USED = scipy.optimize.least_squares + scipy.integrate.solve_ivp
SYMPY_USED = DERIVATIVE_CHECK / VERIFIED
INDEPENDENT_RESIDUAL_IMPLEMENTED = TRUE
RESIDUAL_MAX = 18.3114970447 C
RESULT_PHYSICALLY_PLAUSIBLE = TRUE
BASELINE_AVAILABLE = TRUE
FIGURE_COUNT = 2
FIGURE_INFORMATION_VALUE = HIGH
USER_INNOVATION_CONFIRMED = FALSE
```

### Problem and abstraction

The official trace records the temperature of a board center moving at constant speed through eleven furnace zones. Position is reduced to time through `x=vt`. A piecewise-linear local air field drives one lumped state:

```text
dT/dt = (A(vt)-T)/tau
```

The outer task estimates positive response times from the residual vector; the inner task integrates the IVP. A one-time-constant model is the baseline. Separate heating and cooling constants are retained only if they exceed the preregistered 2% RMSE improvement.

### Result

```text
single_tau_baseline_rmse = 27.6810702659 C
tau_heating = 50.6485747618 s
tau_cooling = 176.034169686 s
two_tau_rmse = 6.53578312009 C
relative_rmse_improvement = 76.3889796987%
independent_replay_rmse = 6.53581077211 C
solver_replay_max_delta = 0.000133402658 C
event_time_delta = 0.000002771833 s
local_jacobian_condition_number = 6.43419979412
```

The four Q1 target predictions are:

| Location | Temperature | Time after 30 °C event |
| --- | ---: | ---: |
| zone 3 midpoint | 135.334 °C | 74.923 s |
| zone 6 midpoint | 171.202 °C | 156.846 s |
| zone 7 midpoint | 189.635 °C | 184.153 s |
| zone 8 end | 221.769 °C | 223.192 s |

These are model-conditional capability-proof results, not a claim of an official answer.

### Biggest modeling insight and limitation

```text
BIGGEST_MODELING_INSIGHT = constant belt speed turns a spatial furnace field into a time-varying ODE input, while explicit observation residuals make least_squares the correct outer family
BIGGEST_FAILURE_OR_LIMITATION = the assumed air field leaves systematic residual structure near peak/cooling transitions; the maximum data residual is 18.31 C, so this is a credible capability proof but not an award-level furnace model
```

The hardest part was mathematical judgment—choosing what state and residual mean, separating parameter inversion from trajectory integration, and designing an independent oracle—not the SciPy computation.

## Tests and execution evidence

```text
T1 solver-family smoke = PASS (6 mathematical profiles, including graceful UNRESOLVED)
T2 SymPy verifier smoke = PASS
T3 independent residual failure = PASS
T4 existing LP regression = PASS
T4 existing small integer/enumeration regression = PASS
T5 real case EXP-RMV2-001 = PASS
PY_COMPILE = PASS
GIT_DIFF_CHECK = PASS
FULL_SUITE_RUN = NO
TEST_OVERSPEND = FALSE
```

One initial smoke run exposed that SciPy 1.18 rejects an explicit `method=None` in `root`. The thin call was corrected to omit the argument when unspecified, and the same test then passed.

## Code review against task boundaries

```text
NEW_GATE = NO
NEW_SCHEMA = NO
NEW_MANIFEST = NO
NEW_THIRD_PARTY_DEPENDENCY = NO
MATURE_SCIPY_OR_SYMPY_ALGORITHM_REIMPLEMENTED = NO
CASE_ID_BRANCH_IN_GENERALIZED_CODE = NO
2014B_BRANCH = NO
2025A_BRANCH = NO
OLD_LINEAR_PATH_PRESERVED = YES
REAL_CASE_USED_NEW_PRODUCTION_CAPABILITY = YES
```

The case-specific physics and source facts live only in the case runner and benchmark directory. General modules contain no problem ID branch.

## Answers to the final capability questions

1. The capability increased in a way that matters for unfamiliar problems: the repository can now distinguish residual estimation, root systems, smooth nonlinear optimization, IVPs, assignments, interpolation, and bounded black-box search from mathematical structure; it can execute the selected SciPy family and require a separate residual/replay.
2. In a CUMCM setting this directly helps with kinetic or thermal parameter inversion, nonlinear balance equations, equilibrium/root systems, compartment/population/temperature ODEs, first-passage thresholds, smooth constrained design, pure matching, and shape-preserving interpolation.
3. High-value SciPy abilities that exist but should remain deferred until a real case demands them include production `solve_bvp`, SHGO, stiff-solver-specific routing, sparse Jacobian policies, continuation, advanced event topology, and broader interpolation policy. API presence is not a reason to build infrastructure.
4. SymPy improved reliability by independently confirming the real ODE segment derivative and rejecting an injected wrong derivative and an extraneous root. It did not discover a natural error in the real case.
5. Independent residual validation found the injected finite, in-bounds root candidate invalid even though a solver status field could have claimed success. The real case itself passed the independent replay.
6. The difficult part was mathematical modeling judgment, not computation.
7. The next priority is **A. more real nonlinear/mechanistic problems**, with structure-discovery strengthening as the secondary benefit. More Gates, Schemas, Manifests, renderers, or agent frameworks are not recommended.

## Deferred opportunities

- One clean or minimally contaminated root-system case with original-equation back-substitution.
- One genuine stiff IVP or event-ordering case.
- One real boundary-value problem before enabling production `solve_bvp`.
- Only after a real task requires them: SALib, CVXPY, OR-Tools, pymoo, SimPy, Pint, or PySR.

## Final machine-readable verdict

```text
CUMCM_REAL_MODELING_CAPABILITY_V2 = PASS
SCIPY_NONLINEAR_CAPABILITY = MEDIUM
SYMPY_VERIFICATION_CAPABILITY = MEDIUM
INDEPENDENT_RESIDUAL_CAPABILITY = MEDIUM
REAL_CASE_PROOF = PASS
GENERIC_ALGORITHM_REIMPLEMENTATION = FALSE
NEW_PARALLEL_ARCHITECTURE = FALSE
NEW_GOVERNANCE_LAYER = FALSE
EXTERNAL_DEPENDENCIES_ADDED = 0
TEST_OVERSPEND = FALSE
READY_FOR_MORE_REAL_CASES = TRUE
NEXT_PRIORITY = A. 更多真实非线性/机理题
```

这次真正新增的数学建模能力是：能把陌生问题的残差、方程、动态和约束结构分清，选择相应的成熟求解方法，并用独立重算、回代和符号推导检查模型结果是否真的满足原数学问题。
