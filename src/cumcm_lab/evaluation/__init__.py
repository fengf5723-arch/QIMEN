"""QIMEN v2.0 multi-criteria evaluation engine (Python API + CLI)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from ..core.io import atomic_write_json, read_json, write_text
from .methods import (
    AHPConsistencyError, ahp_weights, critic_weights, dea_ccr, entropy_weights, equal_weights,
    fuzzy_evaluate, normalize_matrix, pca_score, rank_descending, topsis, transform_indicators,
    triangular_membership, validate_weights, weighted_score,
)
from .stability import (
    compare_rankings, kendall_rank_correlation, run_evaluation, spearman_rank_correlation,
    top_k_consistency, weight_perturbation_stability,
)

__all__ = [
    "AHPConsistencyError", "ahp_weights", "compare_rankings", "critic_weights", "dea_ccr",
    "entropy_weights", "equal_weights", "fuzzy_evaluate", "kendall_rank_correlation", "main",
    "normalize_matrix", "pca_score", "rank_descending", "run_evaluation", "spearman_rank_correlation",
    "top_k_consistency", "topsis", "transform_indicators", "triangular_membership",
    "validate_weights", "weight_perturbation_stability", "weighted_score",
]


def _clean(v: Any) -> Any:
    if hasattr(v, "tolist"): v = v.tolist()
    if isinstance(v, dict): return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return None if (isinstance(v, float) and not math.isfinite(v)) else v


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen evaluation", description="Multi-criteria evaluation & rank stability.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="Run evaluation on CSV --data with explicit --directions or JSON --config.")
    p.add_argument("--data", type=Path); p.add_argument("--config", type=Path)
    p.add_argument("--out", "--output", dest="out", type=Path, default=Path("evaluation-output"))
    p.add_argument("--directions", default=None); p.add_argument("--method", default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    if args.cmd != "run":
        parser.print_help(); return 0
    try:
        cfg: dict[str, Any] = dict(read_json(args.config)) if args.config else {}
        data_path = args.data or (Path(cfg["data"]) if "data" in cfg else None)
        if data_path is None: raise ValueError("Provide --data <csv> or 'data' in --config.")
        df = pd.read_csv(data_path)
        id_col = cfg.get("id_column", df.columns[0] if not pd.api.types.is_numeric_dtype(df.iloc[:, 0]) else None)
        obj_names = df[id_col].astype(str).tolist() if id_col else [f"O{i + 1}" for i in range(len(df))]
        ind_cols = cfg.get("indicator_columns") or [c for c in df.columns if c != id_col]
        method = (args.method or cfg.get("method", "entropy_topsis")).strip().lower()
        if method == "dea_ccr":
            raw = dea_ccr(df[cfg["input_columns"]].to_numpy(dtype=float), df[cfg["output_columns"]].to_numpy(dtype=float), orientation=cfg.get("orientation", "input"))
            table = sorted([{"object": obj_names[i], "score": float(raw["efficiency"][i]), "rank": float(raw["ranks"][i]), "status": raw["status"][i]} for i in range(len(obj_names))], key=lambda r: (r["rank"], r["object"]))
            res: dict[str, Any] = {"method": "dea_ccr", "ranking_table": table, "orientation": raw["orientation"], "peers": raw["peers"]}
        else:
            dirs = [d.strip() for d in args.directions.split(",")] if args.directions else cfg.get("directions")
            res = run_evaluation(df[ind_cols].to_numpy(dtype=object), directions=dirs, object_names=obj_names, indicator_names=ind_cols, method=method, normalization=cfg.get("normalization", "minmax"), ahp_matrix=cfg.get("ahp_matrix"), weights=cfg.get("weights"), stability_iterations=int(cfg.get("stability_iterations", 300)), perturbation_scale=float(cfg.get("perturbation_scale", 0.10)))
    except (ValueError, KeyError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr); return 1
    args.out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out / "result.json", _clean(res), allow_nan=False)
    sdf = pd.DataFrame(res["ranking_table"]); sdf.to_csv(args.out / "summary.csv", index=False)
    write_text(args.out / "summary.md", f"# Evaluation Summary (`{res['method']}`)\n\n" + sdf.to_string(index=False) + "\n")
    print(json.dumps({"method": res["method"], "top_objects": res.get("tied_first_names", [res["ranking_table"][0]["object"]]), "out": str(args.out)}, ensure_ascii=False))
    return 0
