"""Load existing frozen paper inputs without invoking handlers."""
from __future__ import annotations
from pathlib import Path
from typing import Any
from .insight import load_frozen_insight
from .extract import load_certified_numbers
from .equations import default_b_task_registry
from .longform_generic import _eq_registry as generic_eq_registry
from .project_pack import is_b_task_pack

def load_figures(run_dir: Path) -> list[dict[str, Any]]:
    """Use identical resource paths for assembly, review and rendering."""
    figures = []
    fig_index = run_dir / "figures" / "figure-index.json"
    if fig_index.is_file():
        for item in __import__("json").loads(fig_index.read_text(encoding="utf-8")).get("figures") or []:
            row = dict(item)
            raw = Path(str(row.get("path") or ""))
            if not raw.is_file():
                candidate = run_dir / raw
                if candidate.is_file():
                    row["path"] = str(candidate)
            else:
                row["path"] = str(raw)
            tex = Path(str(row.get("tex_graphic") or ""))
            if str(row.get("tex_graphic") or "") and not tex.is_file():
                tex_c = run_dir / tex
                if tex_c.is_file():
                    row["tex_graphic"] = str(tex_c)
            figures.append(row)
    return figures


def _aux(run_dir: Path) -> dict[str, Any]:
    def load(path: Path) -> dict[str, Any]:
        if path.is_file():
            return __import__("json").loads(path.read_text(encoding="utf-8"))
        return {}

    figures = load_figures(run_dir)
    return {
        "insight": load_frozen_insight(run_dir),
        "formal": load(run_dir / "insight" / "formalization.json"),
        "numbers": load_certified_numbers(run_dir),
        "literature": load(run_dir / "literature" / "live-search.json"),
        "robustness": load(run_dir / "experiments" / "robustness.json"),
        "generated": load(run_dir / "experiments" / "experiment-plan.json"),
        "figures": figures,
        "equations": generic_eq_registry(load(run_dir / "inputs" / "project-pack.json"))
        if not is_b_task_pack(load(run_dir / "inputs" / "project-pack.json"))
        else default_b_task_registry(),
        "pack": load(run_dir / "inputs" / "project-pack.json"),
    }


