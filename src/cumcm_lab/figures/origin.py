"""Export selected CSV columns as an editable desktop Origin graph and paper PNG."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .backend import origin_status


PLOT_TYPES = {"line": "l", "scatter": "s", "column": "c"}


def _read_columns(path: Path, x: str, ys: list[str], kind: str):
    import numpy as np
    import pandas as pd

    from ..io.tabular import read_csv_robust

    frame = read_csv_robust(path).frame
    columns = [x, *ys]
    if len(set(columns)) != len(columns):
        raise ValueError("X 和各 Y 列必须不同")
    missing = [name for name in columns if name not in frame]
    if missing:
        raise ValueError("CSV 缺少列：" + "、".join(missing))
    data = frame.loc[:, columns].copy()
    if data.empty or data.isna().any().any():
        raise ValueError("所选列为空或含有缺失值，请核对 CSV")
    for name in columns:
        if name == x and kind == "column" and not pd.api.types.is_numeric_dtype(data[x]):
            data[x] = pd.Categorical(data[x], categories=pd.unique(data[x]), ordered=True)
            continue
        values = pd.to_numeric(data[name], errors="coerce")
        if not np.isfinite(values).all():
            raise ValueError(f"列 {name} 需要有限数值")
        data[name] = values
    return data


def _draw(op, data, kind: str, destination: Path, xlabel: str, ylabel: str) -> None:
    sheet = op.new_sheet("w", lname="Data")
    sheet.from_df(data, addindex=False)
    sheet.cols_axis("X" + "Y" * (len(data.columns) - 1))
    graph = op.new_graph(lname=destination.stem, template=kind)
    layer = graph[0]
    for column in range(1, len(data.columns)):
        if layer.add_plot(sheet, colx=0, coly=column, type=PLOT_TYPES[kind]) is None:
            raise RuntimeError(f"Origin 无法绘制列 {data.columns[column]}")
    if len(data.columns) > 2:
        layer.group()
    layer.rescale()
    layer.axis("x").title = xlabel
    layer.axis("y").title = ylabel
    layer.lt_exec("legend -r")
    png = destination.with_suffix(".png")
    if not graph.save_fig(str(png), width=2400) or not png.is_file() or not png.stat().st_size:
        raise RuntimeError("Origin 未成功导出 PNG")
    if not op.save(str(destination)) or not destination.is_file() or not destination.stat().st_size:
        raise RuntimeError("Origin 未成功保存 OPJU 工程")


def export_origin(csv_path: Path, output_directory: Path, *, x: str, ys: list[str],
                  kind: str = "line", xlabel: str | None = None, ylabel: str | None = None) -> Path:
    """Write figure.opju and figure.png together into a new directory."""
    if kind not in PLOT_TYPES or not ys:
        raise ValueError("请选择 line、scatter 或 column，并指定至少一个 Y 列")
    target = output_directory.resolve()
    if target.exists():
        raise FileExistsError(f"输出目录已存在，请选择新目录：{target}")
    status = origin_status()
    if not status.available:
        raise RuntimeError(status.detail)
    data = _read_columns(csv_path, x, ys, kind)
    import originpro as op

    if not op.oext:
        raise RuntimeError("请从外部 QIMEN 命令运行，以免修改已打开的 Origin 工程")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        stage = Path(temporary) / "graph"
        stage.mkdir()
        try:
            op.set_show(False)
            _draw(op, data, kind, stage / "figure.opju", xlabel or x, ylabel or " / ".join(ys))
        finally:
            op.exit()
        stage.rename(target)
    return target / "figure.opju"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(prog="qimen figure")
    actions = parser.add_subparsers(dest="action", required=True)
    origin = actions.add_parser("origin", help="将结果 CSV 导出为 Origin 工程和 PNG")
    origin.add_argument("--csv", type=Path, required=True)
    origin.add_argument("--x", required=True, help="X 列名称")
    origin.add_argument("--y", required=True, nargs="+", help="一个或多个 Y 列名称")
    origin.add_argument("--kind", choices=PLOT_TYPES, default="line")
    origin.add_argument("--xlabel")
    origin.add_argument("--ylabel")
    origin.add_argument("--output-directory", type=Path, required=True, help="新输出目录")

    audit = actions.add_parser("audit", help="审查自定义图表目录的分辨率、灰度对比度与语言规范")
    audit.add_argument("target_dir", nargs="?", type=Path, metavar="DIR", help="待检查图片目录（位置参数，也可使用 --dir）")
    audit.add_argument("--dir", dest="dir_opt", type=Path, help="待检查图片目录（--dir 别名）")
    audit.add_argument("--min-dpi", type=int, default=300, help="最低分辨率阈值 DPI（默认 300）")
    audit.add_argument("--english-only", action="store_true", help="强制全英文检查，检出中文字符即报错")
    audit.add_argument("--no-grayscale", dest="check_grayscale", action="store_false", default=True, help="跳过灰度打印对比度检查")
    audit.add_argument("--output", "--out", dest="output", type=Path, help="可选 JSON 报告输出路径")
    audit.add_argument("--strict", action="store_true", help="严格模式：将 WARN 提升为 FAIL 并返回退出码 1")

    args = parser.parse_args(argv)
    if args.action == "audit":
        from .audit import audit_figures_dir

        raw_dir = args.dir_opt or args.target_dir
        if raw_dir is None:
            print("图片审查失败：请提供待检查目录（位置参数 <dir> 或 --dir）", file=sys.stderr)
            return 2
        try:
            report = dict(
                audit_figures_dir(
                    raw_dir.resolve(),
                    min_dpi=args.min_dpi,
                    english_only=bool(args.english_only),
                    check_grayscale=bool(args.check_grayscale),
                    output=args.output.resolve() if args.output is not None else None,
                )
            )
        except Exception as exc:
            print(f"图片审查失败：{exc}", file=sys.stderr)
            return 1
        status = str(report.get("status") or "PASS").upper()
        if args.strict and status == "WARN":
            status = "FAIL"
        report["status"] = status
        report["strict"] = bool(args.strict)
        if args.output is not None and args.strict:
            out_path = args.output.resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        out_text = json.dumps(report, ensure_ascii=False, indent=2)
        try:
            print(out_text)
        except UnicodeEncodeError:
            print(json.dumps(report, ensure_ascii=True, indent=2))
        return 1 if status == "FAIL" else 0

    try:
        project = export_origin(args.csv, args.output_directory, x=args.x, ys=args.y,
                                kind=args.kind, xlabel=args.xlabel, ylabel=args.ylabel)
    except Exception as exc:
        print(f"Origin 导出失败：{exc}", file=sys.stderr)
        return 1
    print(project)
    print(project.with_suffix(".png"))
    return 0
