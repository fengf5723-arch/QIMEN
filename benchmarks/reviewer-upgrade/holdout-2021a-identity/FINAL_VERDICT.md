# CUMCM 2021A focused identity holdout verdict

| Dimension | Verdict | Evidence |
| --- | --- | --- |
| clean source use | `PASS` | only official problem/attachments were used before freeze |
| physical-object identification | `PASS` | 2,226 source node ids, not 12,900 panel-vertex rows |
| representation mapping | `PASS` | panel vertices map back to their source node ids |
| once-per-object accounting | `PASS` | one actuator/accounting representative per physical node |
| validator independence | `PASS` | direct CSV parse; no Semantic Core restoration helper |
| mutation resistance | `PASS` | 2/2 identity/accounting mutations caught |
| full 2021A solution | `NOT_APPLICABLE` | focused capability activation only |
| guidance causal effect | `NOT_DEMONSTRATED` | no independent modeler ablation |
| generalization | `PARTIAL` | one real historical focused activation is not broad closure |

```text
RF001_IMPLEMENTATION = PASS
RF001_SYNTHETIC = PASS
RF001_REAL_HOLDOUT = ACTIVE
RF001_GENERALIZATION = PARTIAL
OVERENGINEERING = NO
```

The key observed fact is representation multiplicity: every physical node
appears in multiple panel rows (maximum incidence 6).  Treating those rows as
new nodes changes actuator count and permits physically inconsistent node
states.  The new ledger catches both mutations before any numerical model is
selected.

