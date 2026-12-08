# Structural insight before model freeze

Before freezing a model, record a compact `STRUCTURAL_INSIGHT` note. Probe monotonicity,
dominance, bounds, conservation, symmetry, cuts/bottlenecks, time expansion, event ordering
(what must already hold before each action), state/path compression, unit cost-benefit,
marginal returns, convexity/concavity, decomposability, stages,
first passage, thresholds, equivalent transformations, extremes and counterexamples.

For every major retained structure, record intuition, value, a counterexample and the cheapest
verification. Missing parts are advisory `STRUCTURE_PROBE_INCOMPLETE`, not a project gate. Continue
from the label to assumptions, a mathematical statement, proof obligations, counterexample search,
mathematical consequences, algorithmic implications and a bounded paper implication. If none survives, record
`NO_USEFUL_STRUCTURE_FOUND` and which probes were attempted; do not force novelty.

When computation changes representation, probe identity before geometry.  Name the physical
object, list its fragments/time copies/scenario copies/virtual images, and state which properties
must survive the transformation.  Connectivity inherited from one conductor, once-per-order
fulfilment, once-per-object cost, persistent inventory/vehicle state, and non-entity virtual copies
must not be re-decided from array distance or row count.  If the source does not authorize an
identity merge, retain the ambiguity; if it does, independently test the mapping with
`reasoning.representation_invariance` rather than reusing the solver's identity helper.

For exact geometry, distinguish the physical entity, observed fragment, axis segment, finite
flat-ended cylinder and capsule. State whether a surrogate is a lower bound, upper bound, neither,
or equivalent under explicit assumptions; then identify safe rejection, safe acceptance and the
exact fallback.

Compare three roles when the problem warrants alternatives:

- Candidate: the natural reliable baseline or main approach.
- Rival: a genuinely different mathematical structure.
- Falsifier: attacks assumptions, extreme cases, unnecessary complexity and counterexamples.

Choose by correctness, computability, novelty, verifiability and paper value. Under time pressure,
stop exploration when another probe has low expected information gain and validate the best
supported simple candidate.

For strategy or policy problems whose decision space is not exhaustively enumerable, map the
conceptual policy space before freezing: what is observed at each decision point, which action
families the mechanism allows (fixed plans, state-threshold rules, cycle/relay policies, adaptive
rerouting, wait-and-reserve), and which feedback loops exist. Compare at least one representative
from a genuinely different family, not only variants of the first working policy. Any pruning must
record whether it is dominance-backed or heuristic, and whether it could remove the optimum. If the
space stays truncated, disclose the excluded families with their plausibility of improvement, and
position the achieved value against a bound (relaxation, bottleneck, or unconstrained ideal) so the
gap left on the table is visible instead of silent.
