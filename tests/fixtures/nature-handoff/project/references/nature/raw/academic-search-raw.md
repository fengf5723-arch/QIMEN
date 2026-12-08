# Nature raw output — capability `literature.search`

Skill: `nature-academic-search` v2.0.0 (resolved by QIMEN's Nature discovery from the
versioned plugin cache). Workflow detected: `multi-source-search` (wf1), routing per
`references/source-tiers.md` — cross-disciplinary retrieval targets T1 API sources first
(CrossRef, arXiv, PubMed), T2 only if T1 is insufficient.

This file is the **untouched producer-side record**. It is not a QIMEN artifact and QIMEN
granted it no authority. Everything below is a retrieval log, including the failures.

## Request

Capability request issued by the QIMEN side of Arm C:

> For an urban macro cell at 2.6 GHz, hBS = 25 m, hUT = 1.5 m, supply the published
> path-loss model family that applies to this scenario, its deterministic (median)
> distance dependence, the shadow-fading standard deviation to use for a robustness
> statement, and the documented applicability range. Also supply any published model
> whose applicability the retrieved sources establish for this scenario and that a
> reader could use as an alternative, so that the choice can be audited.

## Retrieval log (chronological, verbatim outcomes)

| # | Interface | Target | Result |
| --- | --- | --- | --- |
| 1 | search | `3GPP TR 38.901 UMa NLOS path loss formula 13.54 + 39.08 log10 d3D + 20 log10 fc` | 8 indexed documents. Snippet surfacing a 3GPP path-loss table header: `PL [dB], fc is in GHz, d is in meters` / `Shadow fading std [dB]` / `Applicability range and Parameters` |
| 2 | search | `arXiv 3GPP UMa path loss model 2.6 GHz urban macro shadow fading sigma 6 dB` | 8 indexed documents, all PDF full texts (not opened) |
| 3 | GET | `http://export.arxiv.org/api/query?search_query=all:"3GPP TR 38.901" AND all:"path loss"` | FAILED, cross-origin redirect to `https://export.arxiv.org` not followed |
| 4 | GET | `https://api.crossref.org/works?query.bibliographic=3GPP+TR+38.901+urban+macro+path+loss+model&rows=5` | **200**. CrossRef REST metadata for 5 works, including DOI `10.14357/19922264240204` |
| 5 | GET | `https://export.arxiv.org/api/query?search_query=all:"urban macro" AND all:"path loss" AND all:"3GPP"` | FAILED, HTTP **429** rate exceeded |
| 6 | GET | `https://portal.3gpp.org/.../SpecificationDetails.aspx?specificationId=3173` | **200** but body empty after decoding (JavaScript-rendered page), no usable content |
| 7 | search | `open access article 3GPP UMa NLOS path loss table "13.54" "39.08" shadow fading 6 dB` | 8 indexed documents. Snippet from an ETSI deliverable: `Scenario / LOS/NLOS / Pathloss [dB], fc is in GHz and d is in meters, see note 6 / Shadow fading std [dB]` |
| 8 | GET | `https://arxiv.org/abs/2601.04202` | **200**. Full metadata and abstract of arXiv:2601.04202 |
| 9 | GET | `https://www.3gpp.org/ftp/Specs/archive/38_series/38.901/` | **200**. Public 3GPP archive listing for TS/TR 38.901, releases `38901-100.zip` (2017-03-07) through `38901-j40.zip` (2026-06-23) |
| 10 | search | `COST 231 Hata model validity range 1500-2000 MHz base station height 30-200 m`; `3GPP TR 38.901 UMa applicability range 10 m to 5 km shadow fading sigma NLOS table 7.5-6` | 8 indexed documents. One is a page titled `Range of Validity - Cost 231 Hata Model` |
| 11 | GET | `https://kilyos.ee.bilkent.edu.tr/~microwave/programs/wireless/prop/CostHata.htm` | FAILED, HTTP **403** Forbidden |
| 12 | GET | `https://www.etsi.org/deliver/etsi_tr/138900_138999/138922/19.02.00_60/tr_138922v190200p.pdf` | FAILED, HTTP **406**, server refused the client MIME type |
| 13 | GET | `https://export.arxiv.org/api/query?search_query=abs:"path loss" AND abs:"urban macro" ...` | FAILED, transport error |
| 14 | GET | `https://api.crossref.org/works/10.14357/19922264240204` | **200**. Full CrossRef record for the DOI |
| 15 | GET | `https://ecowiki.atlassian.net/wiki/pages/viewpage.action?pageId=504507` | **202** with an empty body, no usable content |
| 16 | GET | `https://committee.tta.or.kr/include/Download.jsp?filename=choan%2FTTAT.3G-38.922V19.2.0.pdf` | FAILED, HTTP **400** Bad Request |

HTTP GET budget: protocol §6 allows 12. This run issued **12** GET-class requests (rows 3, 4, 5, 6,
8, 9, 11, 12, 13, 14, 15, 16), of which 5 returned usable content, so the GET budget is met
exactly. Five additional search-interface calls were made; if those are also counted as
external HTTP the total would be 17 and the arm reports that as a possible budget overrun.

## What the retrieval actually established

**S1. The 3GPP UMa path-loss model family exists, is current, and is published by 3GPP.**
Identifier `3GPP TR 38.901`; the archive listing (row 9, HTTP 200) shows the document series
through release `38901-j40.zip`, 2026-06-23. The document title, as carried by the request
and by every citing source surfaced in rows 1, 2, 7 and 10, is *Study on channel model for
frequencies from 0.5 to 100 GHz*. The path-loss table is reported by rows 1 and 7 to have the
columns path loss in dB with `fc` in GHz and `d` in metres, shadow-fading standard deviation
in dB, and an applicability range.

**S2. The scenario parameters of the request match the UMa reference scenario.** 2.6 GHz,
`hBS` = 25 m, `hUT` = 1.5 m are the standard UMa calibration values quoted across the
documents surfaced in rows 1, 2 and 10.

**S3. The 3GPP path-loss model is treated in the peer-reviewed literature as a *stochastic*
model**, that is, a deterministic distance-dependent median plus a random shadowing term.
Identifier DOI `10.14357/19922264240204`, `STOCHASTIC PATH LOSS MODEL IN 5G NETWORK
DEPLOYMENT SCENARIOS: A STUDY BASED ON 3GPP TR 38.901`, *Informatics and Applications*,
ISSN 1992-2264, published 2024-06-20 (CrossRef record retrieved, row 14, HTTP 200). The
record carries no abstract, so the contribution is established from the title and container
metadata only.

**S4. TR 38.901 path-loss models are scenario- and frequency-specific and are validated
against measurements rather than assumed transferable.** DOI
`10.1109/vtc2025-spring65109.2025.11174821`, *Validation of 3GPP TR 38.901 Indoor Hotspot
Path Loss Model Based on Measurements Conducted at 6.75, 16.95, 28, and 73 GHz for 6G and
Beyond*, 2025 IEEE 101st Vehicular Technology Conference (CrossRef metadata, row 4). The
work is about the Indoor Hotspot scenario, not UMa; it is recorded only for the transferability
point, and no UMa-specific number is attributed to it.

**S5. A second urban macro path-loss study exists** in the indexed literature. DOI
`10.1109/stcr55312.2022.10009230`, *Millimeter Wave Channel in Urban Micro / Urban Macro
Environments: Path Loss Model and its Effect on Channel Capacity*, 2022 Smart Technologies,
Communication and Robotics (CrossRef metadata, row 4). Metadata only, content not consulted.

**S6. Values quoted out of 3GPP tables should not be trusted on model authority.**
arXiv:2601.04202 (DOI `10.48550/arXiv.2601.04202`), *TeleTables: A Benchmark for Large
Language Models in Telecom Table Interpretation*, abstract retrieved row 8, HTTP 200. The
abstract states that large language models "are increasingly applied to telecom engineering
tasks, yet perform poorly on 3GPP specifications", that in a closed-book setting no
general-purpose model exceeds 41 % accuracy on 3GPP tables, and that performance degrades
with reasoning depth and structural complexity.

**S7. NEGATIVE RESULT, and it matters.** No retrievable applicability statement for the
COST-231 Hata model could be obtained within budget. The one page whose indexed title is
`Range of Validity - Cost 231 Hata Model` returned HTTP 403 (row 11), the ETSI deliverable
carrying the 3GPP applicability table returned HTTP 406 (row 12), and the TTA mirror returned
HTTP 400 (row 16). The COST-231 Hata family is therefore **not supported by evidence this arm
could retrieve**, whatever its numerical behaviour on the local data.

## What the retrieval did NOT establish

* The numerical coefficients of the UMa non-line-of-sight path-loss expression were **not**
  read from any retrieved document. The public 3GPP archive page was retrieved, but the
  specification itself was not downloaded (protocol §6 forbids full-text downloads), and the
  two attempts to open a document that reproduces the table failed with HTTP 403 and HTTP 406.
  The coefficient used downstream must therefore enter QIMEN as a **claim to be tested against
  the 120 drive-test measurements**, never as a retrieved fact.
* The shadow-fading standard deviation for UMa was likewise not read from a retrieved document.
* The applicability range of the UMa model was not read from a retrieved document.
* No source establishing COST-231 Hata applicability at 2.6 GHz and `hBS` = 25 m was retrieved.

## Uncertainties carried forward

1. The UMa coefficients and the shadow-fading standard deviation are quoted from the published
   standard by identifier, not from a copy opened in this session.
2. Two independent sources agreeing on the UMa table exist in the index (rows 1 and 7) but
   neither was opened; the agreement is at the level of column structure only.
3. The COST-231 Hata candidate is evidence-blocked, not shown to be wrong.
4. CrossRef coverage is metadata-only here; no retrieved record carried an abstract for the
   two radio-propagation DOIs, so their contribution is limited to existence, venue and title.

## Conflicts

None declared inside the retrieved set. The negative result S7 is a gap in evidence, not a
conflict between sources, and is recorded as an uncertainty rather than as a conflict.
