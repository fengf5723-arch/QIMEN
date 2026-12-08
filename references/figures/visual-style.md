# CUMCM Figure Visual System

Style supports, but never chooses, scientific content.  Use the profiles in
`cumcm_lab.figures.style` for single-column, double-column, full-width, and full-page layouts.

- Keep typography, axes, line widths, markers, legends, colorbars, margins, and panel labels
  consistent across the paper. Latin/numbers use Times New Roman when present; CJK uses the
  discovered Chinese font as a per-glyph fallback. Do not hard-code a missing font.
- Use a small semantic, color-vision-aware palette.  Preserve meaning in grayscale with markers,
  line styles, labels, or ordering rather than color alone.
- Reduce grids, heavy spines, saturated backgrounds, and decoration; do not remove model
  information or limitations.
- Design at final paper size, keep text above the declared minimum, and inspect clipping and legend
  placement after insertion into the real paper PDF.
- Export editable-text SVG, PDF, and PNG preview at at least 300 DPI with hashes and provenance.

Journal names are visual references, not fixed palettes or scientific rules.
