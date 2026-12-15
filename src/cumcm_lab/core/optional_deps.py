"""Safe loaders for optional third-party dependencies (PyMuPDF, Pillow, NumPy)."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any

_PYMUPDF_LOAD_LOCK = threading.Lock()


def _same_dir(entry: str, target: Path) -> bool:
    try:
        return Path(entry).resolve() == target
    except OSError:
        return False


def load_pymupdf(*, required: bool = False, install_hint: str | None = None) -> Any | None:
    """Import PyMuPDF safely without letting cumcm_lab/statistics shadow stdlib statistics."""
    cumcm_dir = Path(__file__).resolve().parents[1]
    with _PYMUPDF_LOAD_LOCK:
        saved_path = list(sys.path)
        sys.path[:] = [entry for entry in sys.path if not _same_dir(entry, cumcm_dir)]
        cached = sys.modules.get("statistics")
        if "cumcm_lab/statistics" in str(getattr(cached, "__file__", "") or "").replace("\\", "/"):
            del sys.modules["statistics"]
        try:
            for mod_name in ("pymupdf", "fitz"):
                try:
                    return __import__(mod_name)
                except ImportError:
                    continue
            if required:
                raise ImportError(install_hint or "PyMuPDF is required (PyMuPDF>=1.24).")
            return None
        finally:
            sys.path[:] = saved_path


def load_pillow(*, required: bool = False) -> tuple[Any, Any, Any] | None:
    try:
        from PIL import Image, ImageDraw, ImageFont
        return Image, ImageDraw, ImageFont
    except ImportError as exc:
        if required:
            raise ImportError("Pillow is required for image inspection (Pillow>=10).") from exc
        return None


def load_numpy() -> Any | None:
    try:
        import numpy as np
        return np
    except ImportError:
        return None
