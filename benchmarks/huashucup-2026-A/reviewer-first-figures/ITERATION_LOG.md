# Reviewer-first figure benchmark iteration log

This ledger records each immutable workspace produced while adapting the frozen HuashuCup 2026 A evidence. No run below invoked a model, Monte Carlo simulation, candidate search, or final holdout.

| Iteration | Outcome | Evidence and disposition |
| --- | --- | --- |
| `r1` | Failed at source gate | A manually transcribed Q3 interface hash did not match the read-only source. Rendering stopped before figure production. The manifest hash was corrected from the source file and all 20 registered inputs were reverified. |
| `r2` | Rejected after visual/runtime review | Object and bundle checks passed, but Matplotlib emitted repeated missing-CJK-glyph warnings. The images were not accepted. Local Chinese font registration was added and missing-glyph warnings became blocking QA errors. |
| `r3` | Rejected after paper-scale visual review | Glyph warnings were eliminated and automated QA passed. Visual inspection found a clipped Q1 evidence note and three overlapping annotations in Q3 panel b. |
| `r4` | Rejected after first independent blind review | All four bundles and the assembled PDF passed automated and page-scale QA, but the anonymous comparison was only 2–2. Q1 and Q4 favored the new set; the old Q2 and Q3 won because the new Q2 did not make discreteness/no-interpolation explicit enough and the new Q3 did not surface the exact Wilson interval crossing strongly enough. Aggregate new/old means were 4.5417/4.0000. |
| `r5` | Frozen | Q2 was changed to isolated pointwise intervals with an explicit no-interpolation boundary. Q3 was changed to print `4507/5000`, Wilson `[0.8928, 0.9094]`, the crossing of 0.90, and the first-passage quantiles/censoring. A fresh independent blind reviewer preferred the new figure in all four anonymous pairs: 4–0, means 4.7925/3.8350, difference +0.9575. |

## PDF assembly iterations

PDF layouts `v1`–`v5` were rejected because long reviewer-question labels overflowed or produced an unbalanced title block. `v6` replaced the paragraph border with a fixed two-cell question table. The final r5 PDF is eight A4 pages, rendered through Poppler at 144 dpi, inspected page by page, and bound to its visual-review hash. PDF QA has no findings.

## Backend comparison integrity

The first Python/MATLAB anonymization attempt is invalid evidence: Pillow resampling altered the MATLAB pixel layout and created displaced/duplicated axes. It was discarded. A corrected packet copied both native PNGs byte-for-byte. A fresh anonymous review then scored Python 4.2 and MATLAB 4.0; the sealed key identified candidate B as Python and candidate A as MATLAB.

No iteration invoked a model, Monte Carlo simulation, candidate search, optimization, or final holdout. The frozen iteration is accepted only because source hashes, figure bundles, PDF QA, and the second blind-review adjudication all pass.
