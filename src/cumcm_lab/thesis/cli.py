"""Public thesis CLI supporting init, derive, build, and status."""
from __future__ import annotations

import argparse, json
from pathlib import Path
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="thesis", description="工科与数学毕业论文：初始化、安全符号推导、构建导出与状态审查")
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="初始化工科或数学毕业论文项目")
    init.add_argument("--project", type=Path, required=True)
    init.add_argument("--type", choices=["engineering", "mathematics"], required=True)
    drv = sub.add_parser("derive", help="SymPy 安全多项式展开与求导（禁 eval）")
    drv.add_argument("--expression", required=True)
    drv.add_argument("--variable", default=None)
    bld = sub.add_parser("build", help="汇总章节并导出 .md/.tex/.docx 及待审记录单")
    bld.add_argument("--project", type=Path, required=True)
    bld.add_argument("--run-id", default=None)
    bld.add_argument("--sections", type=Path, default=None, help="Markdown 文件/章节目录或 JSON 映射")
    bld.add_argument("--no-render", action="store_true")
    st = sub.add_parser("status", help="查看项目构建与人工待审状态")
    st.add_argument("--project", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.command == "init":
            from .workflow import initialize
            res = initialize(args.project, args.type)
        elif args.command == "derive":
            from .derivation import derive
            res = derive(args.expression, variable=args.variable)
        elif args.command == "build":
            from .workflow import build
            res = build(args.project, run_id=args.run_id, author_sections=args.sections, render=not args.no_render)
        else:
            from .workflow import status
            res = status(args.project)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return 0
    except (ValueError, OSError, KeyError, ImportError, SyntaxError) as exc:
        print(json.dumps({"status": "BLOCKED", "detail": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
