"""Run the low-budget CUMCM Modeling Runtime V1 doctor and smoke suite."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import platform
import shutil
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from cumcm_lab.runtime.base_style import BASE_STYLE_PROFILE, style_profile  # noqa: E402
from cumcm_lab.runtime.discovery import discover_fonts, resolve_modeling_python  # noqa: E402


PACKAGE_IMPORTS = {
    "NUMPY": ("numpy", "numpy"),
    "PANDAS": ("pandas", "pandas"),
    "SCIPY": ("scipy", "scipy"),
    "MATPLOTLIB": ("matplotlib", "matplotlib"),
    "SYMPY": ("sympy", "sympy"),
    "NETWORKX": ("networkx", "networkx"),
    "OPENPYXL": ("openpyxl", "openpyxl"),
    "SKLEARN": ("sklearn", "scikit-learn"),
    "STATSMODELS": ("statsmodels", "statsmodels"),
    "PYTHON_DOCX": ("docx", "python-docx"),
    "PILLOW": ("PIL", "Pillow"),
}


def _package_status() -> tuple[dict[str, bool], dict[str, str]]:
    statuses: dict[str, bool] = {}
    versions: dict[str, str] = {}
    for label, (module_name, distribution) in PACKAGE_IMPORTS.items():
        try:
            importlib.import_module(module_name)
            versions[label] = importlib.metadata.version(distribution)
            statuses[label] = True
        except (ImportError, importlib.metadata.PackageNotFoundError):
            versions[label] = "MISSING"
            statuses[label] = False
    return statuses, versions


def _save_figure(figure: Any, path: Path, *, dpi: int | None = None) -> bool:
    try:
        options: dict[str, Any] = {"format": path.suffix.lstrip(".")}
        if dpi is not None:
            options["dpi"] = dpi
        figure.savefig(path, **options)
        return path.is_file() and path.stat().st_size > 0
    except (OSError, RuntimeError, ValueError):
        return False


def _figure_smoke(output: Path, fonts: dict[str, Any]) -> dict[str, bool]:
    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt
    import networkx as nx
    import numpy as np

    output.mkdir(parents=True, exist_ok=False)
    result = {
        "MATPLOTLIB_HEADLESS": matplotlib.get_backend().casefold() == "agg",
        "SVG_EXPORT": False,
        "PDF_VECTOR_EXPORT": False,
        "PNG_300_DPI_EXPORT": False,
        "PNG_600_DPI_EXPORT": False,
        "MATH_FONT_RENDERING": False,
        "CURVE_SMOKE": False,
        "CONTOUR_SMOKE": False,
        "SURFACE_3D_SMOKE": False,
        "NETWORK_SMOKE": False,
        "COMBINED_FONT_SMOKE": False,
    }
    overrides: dict[str, Any] = {"axes.unicode_minus": False}
    if fonts["chinese_font_available"]:
        overrides["font.family"] = fonts["chinese_font_candidates"][0]
    with style_profile(overrides=overrides):
        x = np.linspace(0.0, 2.0 * np.pi, 25)
        curve, axis = plt.subplots()
        axis.plot(x, np.sin(x))
        axis.set_title(r"$y=\sin(x)$")
        result["SVG_EXPORT"] = _save_figure(curve, output / "curve.svg")
        result["PDF_VECTOR_EXPORT"] = _save_figure(curve, output / "curve.pdf")
        result["PNG_300_DPI_EXPORT"] = _save_figure(
            curve, output / "curve-300dpi.png", dpi=300
        )
        result["PNG_600_DPI_EXPORT"] = _save_figure(
            curve, output / "curve-600dpi.png", dpi=600
        )
        result["CURVE_SMOKE"] = all(
            result[key]
            for key in (
                "SVG_EXPORT",
                "PDF_VECTOR_EXPORT",
                "PNG_300_DPI_EXPORT",
                "PNG_600_DPI_EXPORT",
            )
        )
        plt.close(curve)

        grid = np.linspace(-2.0, 2.0, 30)
        xx, yy = np.meshgrid(grid, grid)
        contour, axis = plt.subplots()
        axis.contour(xx, yy, xx**2 + yy**2)
        result["CONTOUR_SMOKE"] = _save_figure(contour, output / "contour.png", dpi=300)
        plt.close(contour)

        surface = plt.figure()
        axis3d = surface.add_subplot(111, projection="3d")
        axis3d.plot_surface(xx, yy, np.sin(xx) * np.cos(yy))
        result["SURFACE_3D_SMOKE"] = _save_figure(surface, output / "surface.png", dpi=300)
        plt.close(surface)

        network, axis = plt.subplots()
        graph = nx.Graph((("A", "B"), ("B", "C"), ("C", "A")))
        nx.draw_networkx(graph, pos=nx.spring_layout(graph, seed=20260827), ax=axis)
        axis.axis("off")
        result["NETWORK_SMOKE"] = _save_figure(network, output / "network.png", dpi=300)
        plt.close(network)

        math_figure, axis = plt.subplots(figsize=(3.0, 1.2))
        axis.text(0.5, 0.5, r"$\sum_{i=1}^{n} x_i^2$", ha="center", va="center")
        axis.axis("off")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            saved = _save_figure(math_figure, output / "math-font.png", dpi=150)
        result["MATH_FONT_RENDERING"] = saved and not any(
            "glyph" in str(item.message).casefold() for item in caught
        )
        plt.close(math_figure)

        combined, axis = plt.subplots(figsize=(6.0, 2.0))
        axis.text(0.02, 0.65, "中文建模测试 Chinese")
        axis.text(0.02, 0.25, r"$\int_0^\infty e^{-x^2}\,dx=\frac{\sqrt{\pi}}{2}$")
        axis.axis("off")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            saved = _save_figure(combined, output / "combined-font.png", dpi=150)
        result["COMBINED_FONT_SMOKE"] = saved and not any(
            "glyph" in str(item.message).casefold() or "missing" in str(item.message).casefold()
            for item in caught
        )
        plt.close(combined)
    return result


def _docx_smoke(output: Path, image_path: Path) -> bool:
    try:
        from docx import Document
        from docx.shared import Cm

        document = Document()
        document.add_heading("数学建模 Runtime 测试", level=0)
        document.add_paragraph("English numerals: 2026, 3.14159")
        document.add_picture(str(image_path), width=Cm(10.0))
        path = output / "runtime-smoke.docx"
        document.save(path)
        return path.is_file() and path.stat().st_size > 0
    except (ImportError, OSError, ValueError):
        return False


def run_doctor(
    output: Path,
    *,
    smoke: bool = True,
    project_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    root = project_root.resolve()
    resolution = resolve_modeling_python(root)
    packages, versions = _package_status()
    fonts = (
        discover_fonts()
        if packages["MATPLOTLIB"]
        else {
            "chinese_font_available": False,
            "chinese_font_candidates": [],
            "times_new_roman_available": False,
            "times_new_roman_name": None,
        }
    )
    figure_keys = (
        "MATPLOTLIB_HEADLESS",
        "SVG_EXPORT",
        "PDF_VECTOR_EXPORT",
        "PNG_300_DPI_EXPORT",
        "PNG_600_DPI_EXPORT",
        "MATH_FONT_RENDERING",
        "CURVE_SMOKE",
        "CONTOUR_SMOKE",
        "SURFACE_3D_SMOKE",
        "NETWORK_SMOKE",
        "COMBINED_FONT_SMOKE",
    )
    figure = dict.fromkeys(figure_keys, False)
    if smoke and all(packages[key] for key in ("MATPLOTLIB", "NUMPY", "NETWORKX")):
        figure = _figure_smoke(output, fonts)
    elif not smoke and packages["MATPLOTLIB"]:
        import matplotlib

        matplotlib.use("Agg", force=True)
        figure["MATPLOTLIB_HEADLESS"] = matplotlib.get_backend().casefold() == "agg"
    docx_ready = (
        _docx_smoke(output, output / "curve-300dpi.png")
        if smoke and packages["PYTHON_DOCX"] and figure["PNG_300_DPI_EXPORT"]
        else packages["PYTHON_DOCX"] and not smoke
    )
    pdf_tools = [
        name for name in ("pandoc", "xelatex", "pdflatex", "soffice") if shutil.which(name)
    ]
    figure_ready = all(figure.values()) if smoke else bool(figure["MATPLOTLIB_HEADLESS"])
    report: dict[str, Any] = {
        "schema_version": 1,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "PYTHON_VERSION": platform.python_version(),
        "PROJECT_RUNTIME": str(resolution.executable) if resolution.executable else "UNRESOLVED",
        "PROJECT_RUNTIME_SOURCE": resolution.source,
        "PROJECT_RUNTIME_BLOCKER": resolution.blocker,
        "STYLE_PROFILE": BASE_STYLE_PROFILE,
        "PACKAGE_VERSIONS": versions,
        **packages,
        **figure,
        "CHINESE_FONT_AVAILABLE": fonts["chinese_font_available"],
        "CHINESE_FONT_CANDIDATES": fonts["chinese_font_candidates"],
        "TIMES_NEW_ROMAN_AVAILABLE": fonts["times_new_roman_available"],
        "DOCX_RUNTIME_READY": bool(docx_ready),
        "PDF_RUNTIME_READY": bool(pdf_tools),
        "PDF_RUNTIME_TOOLS": pdf_tools,
        "MODELING_RUNTIME_READY": all(packages.values()) and resolution.executable is not None,
        "FIGURE_RUNTIME_READY": figure_ready,
        "DOCUMENT_RUNTIME_READY": bool(docx_ready),
        "CODEX_PRIVATE_RUNTIME_REQUIRED": False,
        "TEST_BUDGET_USED": "LOW",
        "SMOKE_OUTPUT": str(output.relative_to(root)) if smoke and output.is_relative_to(root) else None,
    }
    status_directory = root / ".runtime"
    status_directory.mkdir(parents=True, exist_ok=True)
    status_path = status_directory / "modeling-runtime-status.json"
    status_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if smoke:
        (output / "modeling-runtime-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--no-smoke", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = (args.output_dir or PROJECT_ROOT / "work" / "runtime-smoke" / stamp).resolve()
    if output.exists() and not args.no_smoke:
        raise FileExistsError(f"Refusing to overwrite runtime smoke directory: {output}")
    report = run_doctor(output, smoke=not args.no_smoke)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for key in (
            "PROJECT_RUNTIME_SOURCE",
            "MODELING_RUNTIME_READY",
            "FIGURE_RUNTIME_READY",
            "DOCUMENT_RUNTIME_READY",
            "PDF_RUNTIME_READY",
            "STYLE_PROFILE",
        ):
            print(f"{key} = {report[key]}")
    required = all(
        report[key]
        for key in ("MODELING_RUNTIME_READY", "FIGURE_RUNTIME_READY", "DOCUMENT_RUNTIME_READY")
    )
    return 0 if required else 1


if __name__ == "__main__":
    raise SystemExit(main())
