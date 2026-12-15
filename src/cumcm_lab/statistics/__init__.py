"""QIMEN v2.0 statistical inference, regression diagnostics, and tabular classification engine (Python API + CLI)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from ..core.io import atomic_write_json, read_json, write_text
from .inference import adjust_pvalues, descriptive_stats, kruskal_wallis_test, mann_whitney_test, one_way_anova, t_test, wilcoxon_paired_test
from .regression import compute_vif, fit_logistic, fit_ols
from .tabular import evaluate_tabular_classifiers

__all__ = [
    "adjust_pvalues", "compute_vif", "descriptive_stats", "evaluate_tabular_classifiers", "fit_logistic",
    "fit_ols", "kruskal_wallis_test", "main", "mann_whitney_test", "one_way_anova", "t_test", "wilcoxon_paired_test",
]


def _clean(v: Any) -> Any:
    if hasattr(v, "tolist"): v = v.tolist()
    if isinstance(v, dict): return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return None if (isinstance(v, float) and not math.isfinite(v)) else v


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen statistics", description="Hypothesis tests, OLS/Logistic diagnostics, and fold-safe classification.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="Run statistical task on CSV --data and optional JSON --config.")
    p.add_argument("--data", type=Path); p.add_argument("--config", type=Path)
    p.add_argument("--out", "--output", dest="out", type=Path, default=Path("statistics-output"))
    p.add_argument("--task", default=None); p.add_argument("--target", default=None)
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
        task = (args.task or cfg.get("task", "describe")).strip().lower()
        target = args.target or cfg.get("target")
        feats = cfg.get("features") or ([c for c in df.columns if c != target] if target else list(df.columns))
        if task == "describe":
            res: dict[str, Any] = {"task": "describe", "summary": descriptive_stats(df, columns=cfg.get("columns"))}
            sdf = pd.DataFrame(res["summary"])
        elif task in {"ols", "logistic", "classify"}:
            if not target: raise ValueError(f"--target (or 'target' in --config) is required for task={task!r}.")
            if task == "ols":
                res = {"task": "ols", **fit_ols(df[feats].to_numpy(dtype=float), df[target].to_numpy(dtype=float), feature_names=feats)}
                sdf = pd.DataFrame(res["coefficients"])
            elif task == "logistic":
                res = {"task": "logistic", **fit_logistic(df[feats].to_numpy(dtype=float), df[target].to_numpy(dtype=float), feature_names=feats)}
                sdf = pd.DataFrame(res["coefficients"])
            else:
                res = {"task": "classify", **evaluate_tabular_classifiers(df[feats], df[target].to_numpy(), feature_names=feats, cv_splits=int(cfg.get("cv_splits", 5)), selection_metric=cfg.get("selection_metric", "macro_f1"), split_strategy=cfg.get("split_strategy", "stratified"), groups=df[cfg["group_column"]].tolist() if cfg.get("group_column") else None, missing_label_policy=cfg.get("missing_label_policy", "reject"), allow_metric_fallback=bool(cfg.get("allow_metric_fallback", False)))}
                sdf = pd.DataFrame([{"model": m, **{k: v for k, v in d.items() if k not in {"confusion_matrix", "fold_scores", "fold_roc_auc"}}} for m, d in res["models"].items()])
        elif task in {"anova", "kruskal"}:
            fn = one_way_anova if task == "anova" else kruskal_wallis_test
            res = {"task": task, **fn(df[cfg["value_column"]].to_numpy(dtype=float), df[cfg["group_column"]].tolist())}
            sdf = pd.DataFrame(res["groups"])
        elif task in {"ttest", "mwu", "wilcoxon"}:
            c1, c2 = df[cfg["first_column"]].dropna().to_numpy(dtype=float), (df[cfg["second_column"]].dropna().to_numpy(dtype=float) if cfg.get("second_column") else None)
            if task == "ttest": res = {"task": task, **t_test(c1, c2, paired=bool(cfg.get("paired", False)), popmean=float(cfg.get("popmean", 0.0)))}
            elif task == "mwu":
                if c2 is None: raise ValueError("second_column required for mwu.")
                res = {"task": task, **mann_whitney_test(c1, c2)}
            else:
                if c2 is None: raise ValueError("second_column required for wilcoxon.")
                res = {"task": task, **wilcoxon_paired_test(c1, c2)}
            sdf = pd.DataFrame([res])
        else:
            raise ValueError(f"Unsupported statistics task: {task!r}")
    except (ValueError, KeyError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr); return 1
    args.out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out / "result.json", _clean(res), allow_nan=False)
    sdf.to_csv(args.out / "summary.csv", index=False)
    write_text(args.out / "summary.md", f"# Statistics Summary (`{task}`)\n\n" + sdf.to_string(index=False) + "\n")
    print(json.dumps({"task": task, "out": str(args.out), **({"selected_model": res["selected_model"]} if "selected_model" in res else {})}, ensure_ascii=False))
    return 0
