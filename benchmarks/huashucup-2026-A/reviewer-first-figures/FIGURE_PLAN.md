# HuashuCup 2026 A figure plan

This plan consumes only the 20 SHA-256-registered frozen inputs in `source-manifest.json`. It does not invoke a model runner, Monte Carlo simulation, candidate search, optimization, or final holdout.

| Figure | Reviewer question | Evidence modality | Backend | Main-paper decision |
| --- | --- | --- | --- | --- |
| `RF-FIG-01-Q1-CERTIFICATES` | Can each connectivity verdict be checked without trusting 3D perspective? | path certificate + log-scale gap/threshold certificate | Matplotlib | replace old Q1 3D figure |
| `RF-FIG-02-Q2-WILSON` | What differs across the four registered settings and how uncertain is each? | isolated point estimates + Wilson 95% intervals | Matplotlib | replace old connected ribbon; forbid interpolation |
| `RF-FIG-03-Q3-FIRST-PASSAGE` | Why is `N=615` the point-estimate threshold and what uncertainty/censoring remains? | probability curve + Wilson band + first-passage distribution | Matplotlib | replace old dense three-panel figure |
| `RF-FIG-04-Q4-BOUNDARY` | Why report `(610,17)`, and why is it not a global/true-probability claim? | neighboring Wilson intervals + evaluated local candidate map | Matplotlib | merge and replace old Q4 frontier/local figures |
| `RF-SUP-01-EVIDENCE-PIPELINE` | Which transformations are deterministic, empirical, and claim-limited? | restrained mechanism schematic | academic SVG | supplement only |

## Deliberate no-figure/demotion decisions

- Retire or demote the three old process/timeline figures; one supplementary audit schematic is sufficient.
- Keep parent–fragment semantics in methods/supplement unless a reviewer disputes the contact model.
- Do not create a decorative “four questions” overview in the main results.
- Do not display the unsearched Q4 domain as infeasible.
- Do not add a new 3D scene when the registered 2D path and numeric gap certificates answer Q1 more directly.

## Caption goals

Every caption records the frozen source scope, sample size where applicable, the key count/statistic, and the limitation. Q2 states that empirical frequency is not true probability; Q3 states that the Wilson interval crosses 0.90; Q4 states that strict lower-cost coverage is incomplete and final holdout is absent.
