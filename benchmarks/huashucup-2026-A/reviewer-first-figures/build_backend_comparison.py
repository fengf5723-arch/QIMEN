"""Render the same frozen Huashu Q2 panel through Python and MATLAB."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from cumcm_lab.figures.backend import find_matlab
from cumcm_lab.figures.export import export_figure
from cumcm_lab.figures.qa import inspect_export_bundle
from cumcm_lab.figures.spec import sha256_file
from cumcm_lab.figures.style import FigureProfile, SEMANTIC_COLORS, clean_axis, publication_style


def render_python(data: dict[str, Any], output_base: Path) -> dict[str, Any]:
    profile = FigureProfile("single_column", 89.0, 62.0, 7.2, 5.5, 8.0, 0.9, 3.5)
    x = np.asarray(data["volume_percent"], dtype=float)
    y = np.asarray(data["probability"], dtype=float)
    lower = np.asarray(data["lower"], dtype=float)
    upper = np.asarray(data["upper"], dtype=float)
    with publication_style(profile):
        figure, axis = plt.subplots(figsize=profile.figsize)
        axis.errorbar(
            x, y, yerr=np.vstack([y - lower, upper - y]), fmt="o",
            color=SEMANTIC_COLORS["primary"], capsize=2.5, markersize=4.2,
        )
        for index, (x_value, y_value) in enumerate(zip(x, y)):
            label = f"{data['successes'][index]}/{data['trials'][index]}\nN={data['count_a'][index]}"
            offset = -0.08 if index == len(x) - 1 else 0.07
            x_position = x_value + 0.025 if index == 0 else x_value
            alignment = "left" if index == 0 else "center"
            axis.text(x_position, y_value + offset, label, ha=alignment, va="top" if offset < 0 else "bottom")
        axis.set_xlabel("A-medium volume fraction / %")
        axis.set_ylabel("Empirical conduction frequency")
        axis.set_xlim(0.47, 1.03)
        axis.set_ylim(0, 1.04)
        axis.set_xticks(x)
        axis.text(0.02, 0.97, "Points: registered empirical frequencies\nBars: Wilson 95% intervals", transform=axis.transAxes, va="top", color=SEMANTIC_COLORS["neutral_mid"])
        clean_axis(axis, "y")
        figure.subplots_adjust(left=0.19, right=0.96, top=0.94, bottom=0.21)
        manifest = export_figure(figure, output_base, profile=profile, provenance={"comparison_backend": "matplotlib"})
        plt.close(figure)
    return manifest


def matlab_quote(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-data", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    panel_data = args.panel_data.resolve()
    output = args.output_directory.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite backend comparison: {output}")
    output.mkdir(parents=True)
    data = json.loads(panel_data.read_text(encoding="utf-8"))
    python_manifest = render_python(data, output / "candidate-python")
    if not python_manifest["object_qa"]["passed"] or not python_manifest["bundle_qa"]["passed"]:
        raise RuntimeError("Python comparison bundle did not pass object and export QA")

    matlab = find_matlab()
    if matlab is None:
        raise RuntimeError("MATLAB executable is unavailable")
    benchmark_directory = Path(__file__).resolve().parent
    adapter_directory = Path("assets/figure-backends/matlab").resolve()
    expression = (
        f"addpath('{matlab_quote(benchmark_directory)}');"
        f"render_q2_backend_compare('{matlab_quote(panel_data)}','{matlab_quote(output / 'candidate-matlab')}','{matlab_quote(adapter_directory)}');"
        "disp(['MATLAB_RELEASE=' version('-release')]);disp('HUASHU_Q2_MATLAB_RENDER=PASS');"
    )
    completed = subprocess.run(
        [str(matlab), "-batch", expression], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=240, check=False,
    )
    matlab_outputs = [output / f"candidate-matlab.{suffix}" for suffix in ("svg", "pdf", "png")]
    matlab_qa = inspect_export_bundle(matlab_outputs)
    if (
        completed.returncode != 0
        or not all(path.is_file() and path.stat().st_size > 0 for path in matlab_outputs)
        or not matlab_qa.passed
    ):
        raise RuntimeError((completed.stdout + "\n" + completed.stderr)[-4000:])
    report = {
        "schema_version": 1,
        "input": {"path": str(panel_data), "sha256": sha256_file(panel_data)},
        "no_model_recomputation": True,
        "python": {"manifest": python_manifest, "matplotlib_version": matplotlib.__version__},
        "matlab": {
            "executable": str(matlab),
            "console_tail": (completed.stdout + "\n" + completed.stderr)[-1600:],
            "qa": matlab_qa.to_dict(),
            "outputs": [{"path": str(path), "sha256": sha256_file(path)} for path in matlab_outputs],
        },
    }
    (output / "backend-comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("BACKEND_COMPARISON_COMPLETED=true")
    print(f"MATLAB_BUNDLE_QA_PASSED={str(matlab_qa.passed).lower()}")
    print(f"OUTPUT={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
