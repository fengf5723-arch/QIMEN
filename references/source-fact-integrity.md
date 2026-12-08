# Source Fact integrity

## One authority per question

Material facts from the problem statement live under `analysis/source-facts/`, normally one
JSON-compatible YAML document per question. Solver, validator, experiment runner and paper code
must not repeat those values in Python. Every entry records `key`, `value`, `unit`, `scope`, source
file and SHA-256, page, source label, extraction confidence and exactly one status:

- `FACT`: stated by the source; a page is required.
- `ASSUMPTION`: introduced because the source is silent or ambiguous.
- `DERIVED`: computed from named scoped `FACT`/`ASSUMPTION` dependencies.

Question scope is part of identity. Loading Q2 after Q1 must not mutate Q1, and no global constant
may merge same-named parameters across questions. Verify the source-file hash before conversion.
Ordinary ambiguity stays an explicit assumption or warning when a reasonable scenario can proceed;
only missing or conflicting load-bearing facts block model selection.

## Independent conversion and replay

Generate two small adapters from the frozen fact document:

1. model adapter: source facts to solver inputs;
2. validation adapter: source facts plus submitted result to an independent replay fixture.

The validation adapter may share the frozen fact file, but must not import solver transition,
inventory, path, weather, objective or feasibility helpers. Test the fact-to-input conversions
themselves. For load-bearing logic, keep at least one negative test that corrupts a parameter,
edge, inventory, or paper/result value and proves the checker can fail.

This is a data-structure rule plus tests, not a family of new workflow gates.
