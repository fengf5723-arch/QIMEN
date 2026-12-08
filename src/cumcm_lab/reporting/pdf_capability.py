"""Honest PDF delivery capability with a non-blocking fallback."""

from __future__ import annotations

import shutil
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PdfDeliveryCapability:
    status: str
    blocking: bool
    technical_paper_complete: bool
    available_tools: tuple[str, ...]


def assess_pdf_delivery(*, technical_markdown_exists: bool) -> PdfDeliveryCapability:
    """Detect rendering tools; their absence never invalidates modeling evidence."""

    if not technical_markdown_exists:
        return PdfDeliveryCapability(
            "TECHNICAL_PAPER_MISSING",
            True,
            False,
            (),
        )
    tools = tuple(
        name
        for name in ("pandoc", "xelatex", "pdflatex", "soffice")
        if shutil.which(name) is not None
    )
    if not tools:
        return PdfDeliveryCapability(
            "PDF_RENDER_UNAVAILABLE",
            False,
            True,
            (),
        )
    return PdfDeliveryCapability("PDF_RENDER_READY", False, True, tools)
