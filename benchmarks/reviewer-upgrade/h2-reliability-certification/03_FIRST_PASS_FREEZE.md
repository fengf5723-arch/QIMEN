# First-pass Freeze

The H2 case passed its preregistered rule without candidate revision:

- successes/trials: 10969/12000 = 0.9140833
- one-sided 95% Wilson lower bound: 0.9097815
- threshold: 0.90
- holdout status: `CURRENT`
- result: `CERTIFIED_FEASIBLE`
- changed-candidate mutation: caught as `STALE` and downgraded to
  `UNCERTAIN_BOUNDARY`

Frozen input/output hashes (SHA-256, lowercase):

- `00_REGISTRATION.md`: `b84ca3b7bfe99764cff770a8958b5d9accfca27a45aa485901d27241506b2faf`
- `01_PREREGISTRATION.md`: `e4f75e1b6905a06f083023afa9e902787184c46dcb75b8c0b174841b4434858b`
- `02_HOLDOUT_RESULT.json`: `7151485efc0be0aea062b675f25b281786d9c08c537a6f2c05e251cebd66053e`
- `run_holdout.py`: `befb488b1b44e56615abe6aec26fae25efd26594288b74406580d21adc1d7207`

This freeze concerns the already generated holdout outcomes.  The subsequent
label correction changed neither outcomes nor the certification numbers.
