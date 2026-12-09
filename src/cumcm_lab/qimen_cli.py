"""Public QIMEN entry point; scientific CLI and authority gates are unchanged."""
from __future__ import annotations
import argparse
import json
import os
import sys
import time
from pathlib import Path
from . import __version__
from .runtime.origin import inspect_runtime_origin
from .runtime.resources import locate_bundle_root

_CLI_TRACE_MAP: dict[tuple[str, str], tuple[str, str]] = {
    ("competition", "select-topic"): ("qimen-selection", "end"),
    ("modeling", "run"): ("qimen-modeling", "start"),
    ("prediction", "run"): ("qimen-experiment", "end"),
    ("optimization", "run"): ("qimen-experiment", "end"),
    ("evaluation", "run"): ("qimen-experiment", "end"),
    ("statistics", "run"): ("qimen-experiment", "end"),
    ("paper", "init-pack"): ("qimen-argument", "start"),
    ("paper", "prepare"): ("qimen-argument", "start"),
    ("paper", "enhance"): ("qimen-argument", "start"),
    ("paper", "realize-sections"): ("qimen-argument", "start"),
    ("paper", "abstract"): ("qimen-trust", "start"),
    ("paper", "build"): ("qimen-argument", "start"),
    ("paper", "audit"): ("qimen-review", "start"),
    ("paper", "check"): ("qimen-review", "end"),
    ("paper", "lint"): ("qimen-review", "end"),
    ("paper", "deai"): ("qimen-trust", "end"),
    ("paper", "qa"): ("qimen-review", "end"),
    ("paper", "visual-audit"): ("qimen-review", "end"),
    ("paper", "export-typst"): ("qimen-typesetter", "end"),
    ("paper", "to-conference"): ("qimen-delivery", "end"),
}
_REAL_PROJECT_MARKERS = (
    "qimen-trace.jsonl", "qimen-project.json", "outputs", "experiments",
    "paper-run", "modeling-agent", "selection",
)
_HANDOFF_STATES = {"WAITING_INPUT", "NEEDS_HUMAN", "author_input_required"}


def _extract_final_project(args: list[str]) -> Path | None:
    found: str | None = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--project" and i + 1 < len(args):
            found = args[i + 1]
            i += 2
            continue
        if tok.startswith("--project="):
            found = tok.split("=", 1)[1]
        i += 1
    return Path(found) if found else None


def _is_handoff_pause(proj: Path, key: tuple[str, str], args: list[str], rc: int, started_at: float) -> bool:
    if rc == 0:
        return False
    patterns: list[str] = []
    if key == ("modeling", "run") and rc == 1:
        patterns = ["modeling-agent/*/result.json"]
    elif key == ("paper", "build") and rc in {1, 5}:
        patterns = ["paper-run/*/state/run-result.json", "paper-run/*/state/run.json"]
    elif key[0] in {"prediction", "optimization"} and "--agent" in args and rc == 1:
        patterns = ["experiments/agent-runs/*/result.json"]
    elif key in {("paper", "enhance"), ("paper", "audit")} and rc == 4:
        patterns = ["paper/strategy/*.json", "outputs/paper-strategy/*.json"]
    for pat in patterns:
        recent = sorted(
            (p for p in proj.glob(pat) if p.is_file() and p.stat().st_mtime >= started_at - 2.0),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for p in recent[:3]:
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(obj, dict) and (obj.get("state") in _HANDOFF_STATES or obj.get("status") in _HANDOFF_STATES):
                return True
    return False


def _maybe_auto_trace(args: list[str], rc: int, started_at: float | None = None) -> None:
    if rc == 2 or os.environ.get("QIMEN_NO_AUTO_TRACE") == "1":
        return
    if len(args) < 2 or "-h" in args or "--help" in args:
        return
    key = (args[0], args[1])
    if key not in _CLI_TRACE_MAP:
        return
    proj = _extract_final_project(args[2:])
    if proj is None or not proj.is_dir() or (proj / "thesis-project.json").exists():
        return
    if not any((proj / m).exists() for m in _REAL_PROJECT_MARKERS):
        return
    skill, default_ev = _CLI_TRACE_MAP[key]
    t0 = (time.time() - 5.0) if started_at is None else started_at
    if rc != 0 and _is_handoff_pause(proj, key, args, rc, t0):
        event, status, note = "start", "进行中", f"qimen {key[0]} {key[1]}（等待确认/输入）"
    else:
        event = "end" if rc != 0 else default_ev
        status = "失败" if rc != 0 else ("进行中" if event == "start" else "完成")
        note = f"qimen {key[0]} {key[1]}"
    from .qimen_timeline import record_cli_trace
    record_cli_trace(proj, skill=skill, event=event, status=status, note=note)

def main() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        print(f"QIMEN {__version__}")
        return 0
    if not args or args == ["--help"] or args == ["-h"]:
        parser = argparse.ArgumentParser(prog="qimen", description="Human-guided mathematical modeling")
        parser.add_argument("command", nargs="?", choices=["project", "doctor", "smoke", "modeling", "prediction", "optimization", "evaluation", "statistics", "figure", "paper", "conference", "manifest", "delivery", "report", "competition", "solve", "timeline", "trace"])
        parser.add_argument("--version", action="store_true")
        parser.print_help()
        print("Use qimen <command> --help for options. Existing scientific subcommands remain available.")
        return 0
    try:
        origin = inspect_runtime_origin(locate_bundle_root())
    except Exception:
        origin = inspect_runtime_origin()
    if origin.get("contaminated"):
        print("ENVIRONMENT_CONTAMINATION_DETECTED", file=sys.stderr)
        print(origin.get("detail"), file=sys.stderr)
        return 2
    if args[0] == "project":
        from .qimen_project import main as project_main
        return project_main(args[1:])
    if args[0] == "figure":
        from .figures.origin import main as figure_main
        return figure_main(args[1:])
    if args[0] == "conference":
        from .conference.cli import main as conference_main
        return conference_main(args[1:])
    if args[0] == "manifest":
        from .experiments.sidecar_manifest import main as manifest_main
        return manifest_main(args[1:])
    if args[0] == "delivery":
        from .delivery_pack import main as delivery_main
        return delivery_main(args[1:])
    if args[0] == "report":
        from .html_report import main as report_main
        return report_main(args[1:])
    if args[0] in {"timeline", "trace"}:
        from .qimen_timeline import main as timeline_main
        return timeline_main(args)
    if args[0] == "doctor":
        from .qimen_doctor import main as doctor_main
        return doctor_main(args[1:])
    if args[0] == "smoke":
        from .qimen_smoke import main as smoke_main
        return smoke_main(args[1:])
    from .cli import main as scientific_main
    t0 = time.time()
    rc = scientific_main()
    _maybe_auto_trace(args, rc, started_at=t0)
    return rc

if __name__ == "__main__":
    raise SystemExit(main())
