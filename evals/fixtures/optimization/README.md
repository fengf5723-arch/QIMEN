# Synthetic optimization fixtures

All files in this directory are deterministic engineering fixtures generated with seed `20260726`. They are not real CUMCM data and must be described as:

> 基于合成测试数据的工程验证结果。

Known checks include LP production planning, binary knapsack, assignment, transportation, infeasibility, unboundedness, and a two-objective trade-off.

`fixture-h-time-phased-inventory.json` additionally carries an event-order assumption (A1:
demand precedes same-day production). The balance equalities alone admit a "borrow within the
day" optimum of cost 10 that is prefix-infeasible under A1; formalizing A1 yields cost 20.
It exists to catch the 2020-B F-001 failure class (temporal assumptions never translated
into constraints; validators checking only end-of-period balances).
