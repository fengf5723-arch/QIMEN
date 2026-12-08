# Figure QA Contract

## Automated figure-object checks

- figure dimensions match the declared final-size profile
- every authored annotation meets the declared minimum text size
- authored annotations remain inside the canvas
- suspicious annotation overlaps are reported for visual review
- one declared backend is preserved from FigureSpec to render record

## Export-bundle checks

- SVG, PDF and high-resolution PNG exist and are non-empty
- SVG retains editable `<text>` nodes
- PDF and PNG signatures are valid
- PNG dimensions are adequate for the declared paper size
- every output has SHA-256, byte size, backend version and provenance metadata

## Manual final-size checks

Automated checks cannot prove that a figure communicates well. Inspect the figure at its actual single-column, double-column or full-page size and answer:

1. Does the visual hierarchy lead to the declared conclusion?
2. Can a skeptical reviewer find the interval, baseline, feasibility or limitation without reading the source code?
3. Are legends, colorbars, annotations and panel labels readable without zooming?
4. Does grayscale or color-vision loss erase the meaning?
5. Does any 3D projection create a false contact, distance or ordering impression?
6. Can a reader state the FigureIntent takeaway in one sentence, and does it match the caption?
7. Does any interval, error bar, p-value, or star violate the declared ResultType policy?

## Paper-PDF checks

- render the real paper PDF, not a gallery of isolated PNGs
- inspect figure, caption and the paragraph that cites it on the same page
- record page count, figure pages, whitespace, clipping and caption separation
- fail when the paper rescales text below the FigureSpec minimum
- a figure that passes alone may still fail the paper-page gate

## Blind comparison

Old and new figures use anonymous labels and random order. Each reviewer scores scientific necessity, evidence traceability, reviewer-question resolution, uncertainty honesty, visual hierarchy, print legibility, caption completeness, redundancy and overclaiming risk. Reveal identities only after scoring is frozen.
