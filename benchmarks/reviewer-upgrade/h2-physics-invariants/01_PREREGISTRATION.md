# Preregistration

Applicable invariants are selected from explicit features:

1. dimension balance for the equation of motion;
2. damping-to-zero degeneration;
3. energy conservation and energy-oracle term coverage;
4. potential-force and cross-partial consistency;
5. positive mass matrix;
6. independent RK4 versus analytic trajectory agreement.

Pass thresholds:

- independent trajectory maximum state error <= `1e-8`;
- energy relative closure residual <= `1e-8`;
- limiting-case relative error <= `1e-12`;
- potential-force relative residual <= `1e-12`.

Mutations: wrong force sign, wrong equation dimension, retained damping in the
zero-damping limit, and omitted kinetic energy in the oracle.  All must fail.
