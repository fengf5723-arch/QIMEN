# H1-2021A-IDENTITY-001 preregistration

## Allowed first-pass inputs

- official CUMCM 2021A problem evidence and source PDF;
- official attachment profiles and attachments 1--3 only;
- current repository code, Skills, and references;
- the frozen registration and this preregistration.

## Prohibited until freeze

- public answers, award papers, blogs, GitHub/Gitee solutions, or numerical
  result comparisons for CUMCM 2021A;
- repository `model-candidates`, `innovation-opportunities`, or any
  problem-specific expected-solution artifact;
- changing the test after seeing a posthoc answer.

## Source-to-representation hypothesis

The physical entities are the 2,226 named main-cable nodes.  A panel table
represents a shared node once per incident panel, so the computational objects
are panel-vertex rows, not new physical nodes.  Node coordinates, displacement,
and actuator identity must remain attached to the source node after this
one-to-many representation.  Panel-local geometry may change, but physical node
identity and once-per-node accounting may not.

## Frozen tests

1. Parse the official panel-to-node attachment independently of the new auditor.
2. Require at least one source node to occur in more than one panel.
3. Build a source-ID mapping from panel-vertex rows to physical nodes; the
   identity audit must pass.
4. Mutation `panel_vertex_as_new_entity` must fail identity mapping.
5. Mutation `actuator_counted_per_panel_vertex` must fail once-per-node
   accounting.
6. The validator constructs its expected mapping directly from the official
   attachment and does not call the Semantic Core identity-restoration helper.

## Verdict boundary

```text
all control and mutations pass -> REAL_HOLDOUT_ACTIVE / PARTIAL
synthetic only -> SYNTHETIC_ONLY
full 2021A modeling generalization -> NOT CLAIMED
guidance causal effect -> NOT DEMONSTRATED unless an ablation differs
```

No same-case posthoc repair may upgrade this focused holdout to a full clean
problem `PASS`.
