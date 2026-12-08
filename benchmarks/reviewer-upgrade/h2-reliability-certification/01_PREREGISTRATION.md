# Preregistration

- requirement kind: `POPULATION_PROBABILITY`
- threshold: 0.90
- one-sided confidence: 0.95
- frozen candidate: two-channel redundant design v1
- holdout seed: 773821
- maximum holdout trials: 12000
- initial holdout trials: 12000
- pass rule: fresh holdout and one-sided Wilson lower bound >= 0.90
- boundary rule: interval crossing 0.90 -> `UNCERTAIN_BOUNDARY`
- fail rule: one-sided Wilson upper bound < 0.90 -> `INFEASIBLE`
- mutations:
  1. replace the lower-bound rule with the point estimate;
  2. modify the candidate after opening the holdout and reuse its result.

No outcome, public solution, or final-bank statistic was inspected before these
rules were frozen.
