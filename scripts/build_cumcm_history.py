from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.history import HistoryPipeline, PipelineConfig  # noqa: E402
from cumcm_lab.history.storage import utc_now, write_json  # noqa: E402


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description="Build the persistent CUMCM 1992-2025 history corpus.")
    command.add_argument("--source-root", type=Path, required=True, help="External read-only corpus root.")
    command.add_argument("--cache-root", type=Path, default=ROOT / "work" / "cumcm-history-cache")
    command.add_argument("--year", action="append", default=[], help="Process selected phase year(s).")
    command.add_argument("--resume", action="store_true", help="Verify checkpoints and skip unchanged completed tasks.")
    return command


def main() -> int:
    args = parser().parse_args()
    order = tuple(args.year) if args.year else None
    config_kwargs = {
        "repo_root": ROOT,
        "source_root": args.source_root.resolve(),
        "cache_root": args.cache_root.resolve(),
        "resume": args.resume,
    }
    if order:
        config_kwargs["year_order"] = order
    try:
        summary = HistoryPipeline(PipelineConfig(**config_kwargs)).run()
    except Exception as exc:
        progress = ROOT / "knowledge" / "cumcm-history" / "progress"
        if ROOT.is_dir():
            progress.mkdir(parents=True, exist_ok=True)
            write_json(
                progress / "fatal-error.json",
                {
                    "status": "PARTIAL_COMPLETION",
                    "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc(),
                    "failed_at": utc_now(),
                    "resume_command": _portable_resume_command(args.source_root),
                },
            )
        print(json.dumps({"status": "PARTIAL_COMPLETION", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _portable_resume_command(source_root: Path) -> str:
    source = str(source_root)
    user_profile = os.environ.get("USERPROFILE", "")
    if user_profile and source.lower().startswith(user_profile.lower() + os.sep):
        source = "$env:USERPROFILE" + source[len(user_profile):]
    return f'python scripts/build_cumcm_history.py --source-root "{source}" --resume'


if __name__ == "__main__":
    raise SystemExit(main())
