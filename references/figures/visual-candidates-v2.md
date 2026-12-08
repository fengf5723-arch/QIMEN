# Editable scientific figures: visual candidates v2

This is a local candidate-design extension of [v1](editable-workflow.md), not a
new scientific state, provider, approval system or submission route.
Simple plots may continue directly through the existing FigureSpec backend.

## Four layers

| Layer | Authority and output |
|---|---|
| figure-intent | Existing v1 intent and hash-bound science; message, objects, relationships, omissions, acceptance and paper target |
| figure-concept | v2 candidate-input → imported candidates.json/assets → explicit comparison/selection.json → selected concept.json |
| figure-build | Science supplies all text, relations, geometry and data; selected metadata supplies object positions, routes and regions |
| figure-review | Input/image hashes, source fidelity, editable objects, deterministic reconstruction, actual rendering, final-size PDF and host observations |

Intent and renderer concept retain schema_version=1 for compatibility. Candidate
sets, records and decisions use schema_version=2 and reject unknown versions.
New region headings are source-owned display text in science.section_titles;
the candidate supplies a heading_key, never replacement scientific prose.

## Runtime contract and input format

The executable contract is
<BUNDLE_ROOT>/tests/test_figure_candidates.py, together with the v1 workflow tests.
No new global state writer or provider registration is needed.

A candidate input JSON is an object with schema_version=2, figure_id, and a
nonempty candidates array. Each candidate has:

- candidate_id: stable unique ASCII identifier.
- description and/or image: PNG/JPEG/WEBP path plus sha256. Imported paths must
  stay inside the input folder; copy external references there first.
- axis; reading_order containing each scientific object once.
- module_regions: IDs and member objects forming an exact partition.
- visual_focus, suitable_for, borrow, untrusted, recommendation.
- origin.kind: host-image-tool, external-image, or authored-description;
  origin.source always records provenance. A host image record additionally
  stores tool, prompt and call_evidence from a real invocation.
- inspection.reviewer and inspection.observations for every image.
- layout: width, height, elements[id]=[x,y,w,h], relations[id].via/label_at,
  optional regions. No objects, formulas, labels, data or scientific edges
  may be supplied by this layout object.

Each rendered region has id, box, members, heading_key, role. Its heading is
read from science.section_titles[heading_key]. Its box must contain its members
below the heading area. The palette role is one of the existing semantic colors.

The importer decodes and validates the image, records pixel dimensions, copies
the actual bytes and binds metadata to the current intent and science hash.
It does **not** recognize pixels or prove that a declared host invocation is
a genuine provider receipt. The host must actually inspect the image, describe
its layout and supply the metadata. The tool-call evidence is retained for audit.

The source pipeline never calls Image. It reports
image_model_called_by_pipeline=false. A build can separately report
host_image_generation_reported=true for an imported, attributed host reference.
Do not describe this as an embedded, fully automatic image-generation API.

## Explicit comparison and selection

A decision has schema_version=2, reviewer, selected_id, reason, comparison and
rejected. Every comparison row needs candidate_id, candidate_sha256 (obtained
with figure_candidates.fingerprint(record)), strengths, tradeoffs and conclusion.
The rejected array names every unselected ID and its specific rejection reason.
The single-candidate import path is supported; demonstrating composition
exploration requires two or more alternatives for the same intent.

Selection checks the full imported catalog, image hashes and decision bindings.
It makes a self-contained selection folder and materializes the selected layout
as concept.json. It performs no automatic aesthetic ranking. A changed image,
metadata, intent or science invalidates the old selection. Local revision uses
a new import/selection folder with reasons and revised hashes, preserving history.

## Normal commands

Set PYTHONPATH to <BUNDLE_ROOT>/src in the chosen environment if QIMEN is not
installed there. Paths below are placeholders owned by the current project.

```text
python -m cumcm_lab.figures.figure_candidates import --intent <PROJECT_ROOT>/intent.json --records <PROJECT_ROOT>/candidate-input.json --output <WORKSPACE_ROOT>/imported
python -m cumcm_lab.figures.figure_candidates select --intent <PROJECT_ROOT>/intent.json --catalog <WORKSPACE_ROOT>/imported/candidates.json --decision <PROJECT_ROOT>/decision.json --output <WORKSPACE_ROOT>/selected
python -m cumcm_lab.figures.figure_workflow build --intent <PROJECT_ROOT>/intent.json --concept <WORKSPACE_ROOT>/selected/concept.json --output <WORKSPACE_ROOT>/build
python -m cumcm_lab.figures.figure_workflow review --intent <PROJECT_ROOT>/intent.json --output <WORKSPACE_ROOT>/build
```

Output folders must be new. The build contains science.json, intent.json,
concept.json, figure.svg and build.json plus the complete reference catalog,
selection and candidate image snapshots. build.json binds every input file hash,
maps each SVG object to its science pointer and selected layout pointer, and
records that all arrow endpoints originate in science.relations. No raster is
embedded in the final SVG.

Inspect preview.png AND page.png; automatic success remains
PENDING_RENDERED_INSPECTION. Only then call record_rendered_review with explicit
science, visual, editability and paper_page observations. It rechecks hashes.
This produces REVIEWED_CANDIDATE, never author approval or SUBMISSION_READY.

## Reproduce the two-case demonstration

<BUNDLE_ROOT>/examples/figure-workflow/run_visual_candidates.py consumes retained
V1 sample outputs and a host-generation.json asset manifest. Each asset contains
path, kind, source, tool, prompt, call_evidence. The source script contains the
reviewed reconstruction layouts, rather than pretending to infer coordinates
automatically from images.

```text
python <BUNDLE_ROOT>/examples/figure-workflow/run_visual_candidates.py --baseline <WORKSPACE_ROOT>/v1-examples --assets <PROJECT_ROOT>/host-generation.json --output <WORKSPACE_ROOT>/v2-examples
```

The overview uses two actual host-generated image references. It reconstructs
the chosen three-region composition, edits a label/module/arrow, then separates
interval labels after page inspection. The mathematical case uses two authored
composition descriptions, preserving the exact triangle and adding a separate
panel for the upper-bound argument already present in V1. The script consumes
stored science and does not rerun formal experiments or call a model. It leaves
visual review pending on each fresh run; old host observations cannot auto-approve
new artifacts.

## Boundaries

academic_svg remains useful for small node/edge diagrams. The editable workflow
adds named groups, routed paths, mathematical primitives, embedded vector plot
panels and optional design regions. It does not reconstruct arbitrary drawings,
photos, complex biological illustrations or 3D scientific figures. Unsupported
content must be reported rather than flattened into a whole-image SVG wrapper.

Automated source fidelity is not proof of scientific truth. A4 page.pdf is a
clearly labelled simulated paper page at a declared size; it does not certify a
real manuscript's pagination. The host still owns visual interpretation, choice,
scientific checking and actual page inspection. Formal use keeps all existing
FigureSpec, evidence, handoff, author-adoption and delivery gates.
