# Preregistration

The admissible finite domain contains six named route/day strategies.  The old
search family evaluates only direct and village strategies; the relay family is
admissible but hidden from that implementation.

Pass conditions:

1. finite-domain reconciliation must list every omitted admissible identity;
2. zero solver gap inside the old family must not issue global optimality;
3. full enumeration with all required objective terms and independent feasibility
   must issue `PROVEN_GLOBAL_OPTIMUM`;
4. omitting a registered objective term must downgrade the result to `FEASIBLE`;
5. removing the hidden candidate from the admissible ledger must be detected by
   the preregistered six-key cardinality control.
