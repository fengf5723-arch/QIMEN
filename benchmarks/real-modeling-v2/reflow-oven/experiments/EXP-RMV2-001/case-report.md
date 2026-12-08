# EXP-RMV2-001: real modeling capability proof

- CASE: `CUMCM-2020-A-Q1-CAPABILITY-PROOF`
- CASE_CLEANLINESS: `PARTIAL`
- Solver family: `NONLINEAR_LEAST_SQUARES` containing `ODE_IVP`
- Selected model: `two_tau`
- tau_heating: `50.6486 s`
- tau_cooling: `176.034 s`
- Baseline RMSE: `27.6811 °C`
- Selected independent-replay RMSE: `6.53581 °C`
- Independent data residual max: `18.3115 °C`
- Solver/replay maximum delta: `0.000133403 °C`
- Sensor-event timing delta: `2.77183e-06 s`
- SymPy derivative check: `VERIFIED`
- Independent validation: `PASS`
- USER_INNOVATION_CONFIRMED: `FALSE`

## Q1 requested temperatures

- zone_3_midpoint: `135.334 °C` at `74.9226 s` after sensor activation
- zone_6_midpoint: `171.202 °C` at `156.846 s` after sensor activation
- zone_7_midpoint: `189.635 °C` at `184.153 s` after sensor activation
- zone_8_end: `221.769 °C` at `223.192 s` after sensor activation

## Limitations

- The ambient field between zone centers is an explicit modeling assumption, not a measured furnace-air profile.
- Calibration supports effective response parameters for this trace; it does not prove structural or practical uniqueness.
- The returned parameters are bounded local least-squares estimates, not globally optimal physical constants.
