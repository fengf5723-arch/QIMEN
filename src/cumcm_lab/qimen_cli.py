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
_TERMINAL_NON_PAUSE_STATES = {
    "FAILED", "ERROR", "BLOCKED", "CANCELLED", "COMPLETED", "STOP",
    "blocked", "rejected", "REJECTED", "FAIL", "enhanced", "succeeded",
}
_DETERMINISTIC_PAUSE_CODES = {4, 5}
_CLOCK_SKEW_TOLERANCE_SECONDS = 15.0
_TOP_COMMANDS = [
    "project", "doctor", "smoke", "modeling", "prediction", "optimization",
    "evaluation", "statistics", "figure", "paper", "conference", "manifest",
    "delivery", "report", "competition", "solve", "timeline", "trace",
]
_HELP_GROUPS_ZH = """
命令分组速览 (Command Groups):
  ① 默认五步质检与封卷门禁 (Default 5-Step QA & Delivery Gates — 自由代码通吃所有赛题)
    1) qimen doctor                    环境与编译工具链体检 (快速冒烟: qimen smoke)
    2) qimen manifest collect --verify 登记表图产出并锁死 SHA-256 防漂移账本
    3) qimen figure audit              核查 300 DPI、黑白灰度对比度与英文赛零中文残留
    4) qimen paper deai / paper qa     零漂移去 AI 味硬锁校验与三段式 LaTeX/PDF 质检
    5) qimen delivery pack / report    赛事官方命名封卷打包与离线交卷体检驾驶舱

  ② 四大标准题型计算引擎 (Standard Domain Engines — 按需选用，内置同口径基线与防泄漏切分)
    qimen prediction / optimization / evaluation / statistics run
    (选题与立模辅助: competition, modeling, solve; 毕业论文独立入口: thesis)

  ③ 进度看板与论文转写扩展 (Progress Dashboard & Extensions)
    qimen timeline / trace             离线 8 阶段 × 分问闭环看板与会话留痕
    qimen conference                   竞赛论文转双栏 IEEE IEEEtran 会议论文与证据审计
    qimen project                      完整项目包初始化、构建与状态查看
""".strip("\n")
_HELP_GROUPS_ASCII = """
Command Groups:
  [1] Default 5-Step QA & Delivery Gates (works with any custom Python/MATLAB code)
    1) qimen doctor                    Environment & toolchain readiness check (smoke: quick check)
    2) qimen manifest collect --verify Register tables/figures & lock SHA-256 anti-drift ledger
    3) qimen figure audit              Verify 300 DPI, B&W grayscale contrast & zero CJK residue
    4) qimen paper deai / paper qa     Zero-drift anti-AI-ese lock & 3-stage LaTeX/PDF QA
    5) qimen delivery pack / report    Official contest naming archive & offline HTML cockpit

  [2] Standard Domain Engines (opt-in; built-in same-protocol baselines & leakage-free splits)
    qimen prediction / optimization / evaluation / statistics run
    (Intake & modeling helpers: competition, modeling, solve; graduate thesis CLI: thesis)

  [3] Progress Dashboard & Paper Extensions
    qimen timeline / trace             Offline 8-stage x per-question dashboard & CLI trace
    qimen conference                   Two-column IEEE IEEEtran conversion & evidence audit
    qimen project                      Project pack init, build & status inspection
""".strip("\n")


def _extract_final_option(args: list[str], flag: str) -> str | None:
    found: str | None = None
    prefix = f"{flag}="
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == flag and i + 1 < len(args):
            found = args[i + 1]
            i += 2
            continue
        if tok.startswith(prefix):
            found = tok.split("=", 1)[1]
        i += 1
    return found if found else None


def _extract_final_project(args: list[str]) -> Path | None:
    found = _extract_final_option(args, "--project")
    return Path(found) if found else None


def _safe_token(val: str | None) -> str | None:
    if not val or any(sep in val for sep in ("/", "\\", "*", "?")):
        return None
    return val


def _handoff_patterns(key: tuple[str, str], args: list[str], rc: int | None = None) -> list[str]:
    run_id = _safe_token(_extract_final_option(args, "--run-id"))
    qid = _safe_token(_extract_final_option(args, "--question"))
    if key == ("modeling", "run") and (rc is None or rc in {1, *_DETERMINISTIC_PAUSE_CODES}):
        return [f"modeling-agent/{run_id}/result.json"] if run_id else ["modeling-agent/*/result.json"]
    if key == ("paper", "build") and (rc is None or rc in {1, *_DETERMINISTIC_PAUSE_CODES}):
        if run_id:
            return [f"paper-run/{run_id}/state/run-result.json", f"paper-run/{run_id}/state/run.json"]
        return ["paper-run/*/state/run-result.json", "paper-run/*/state/run.json"]
    if key[0] in {"prediction", "optimization"} and "--agent" in args and (rc is None or rc in {1, *_DETERMINISTIC_PAUSE_CODES}):
        return [f"experiments/agent-runs/{run_id}/result.json"] if run_id else ["experiments/agent-runs/*/result.json"]
    if key in {("paper", "prepare"), ("paper", "enhance"), ("paper", "audit")} and (rc is None or rc in _DETERMINISTIC_PAUSE_CODES):
        if qid:
            return [
                f"analysis/{qid}-paper-gates.json",
                f"paper/strategy/{qid}-*.json",
                "paper/strategy/*.json",
                "outputs/paper-strategy/*.json",
            ]
        return ["analysis/*-paper-gates.json", "paper/strategy/*.json", "outputs/paper-strategy/*.json"]
    return []


def _file_signature(path: Path) -> tuple[int, bytes] | None:
    try:
        st = path.stat()
        payload = path.read_bytes() if st.st_size <= 1_048_576 else str(st.st_size).encode("ascii")
        return (st.st_mtime_ns, payload)
    except OSError:
        return None


def _capture_handoff_snapshot(args: list[str]) -> dict[Path, tuple[int, bytes]] | None:
    if os.environ.get("QIMEN_NO_AUTO_TRACE") == "1" or len(args) < 2 or "-h" in args or "--help" in args:
        return None
    key = (args[0], args[1])
    patterns = _handoff_patterns(key, args, rc=None)
    if not patterns:
        return None
    proj = _extract_final_project(args[2:])
    if proj is None or not proj.is_dir():
        return {}
    snap: dict[Path, tuple[int, bytes]] = {}
    for pat in [*patterns, "logs/cli-internal-error.log"]:
        for p in proj.glob(pat):
            if p.is_file():
                sig = _file_signature(p)
                if sig is not None:
                    snap[p.resolve()] = sig
    return snap


def _classify_handoff_payload(obj: dict) -> bool | None:
    state = obj.get("state")
    status = obj.get("status")
    if state in _HANDOFF_STATES or status in _HANDOFF_STATES:
        return True
    if state not in _TERMINAL_NON_PAUSE_STATES and (
        bool(obj.get("waiting_steps")) or bool(obj.get("human_required"))
    ):
        return True
    missing_gates = obj.get("missing_required_human_gates")
    if isinstance(missing_gates, list):
        if missing_gates:
            return True
        if obj.get("passed") is False:
            return False
    if state in _TERMINAL_NON_PAUSE_STATES or status in _TERMINAL_NON_PAUSE_STATES:
        return False
    return None


def _is_handoff_pause(
    proj: Path,
    key: tuple[str, str],
    args: list[str],
    rc: int,
    started_at: float,
    *,
    before_snapshot: dict[Path, tuple[int, bytes]] | None = None,
) -> bool:
    if rc == 0:
        return False
    patterns = _handoff_patterns(key, args, rc=rc)
    if not patterns:
        return False
    seen: set[Path] = set()
    records: list[tuple[Path, float, int]] = []
    for pat in patterns:
        for raw_path in proj.glob(pat):
            if not raw_path.is_file():
                continue
            resolved = raw_path.resolve()
            if resolved in seen:
                continue
            try:
                st = raw_path.stat()
            except OSError:
                continue
            seen.add(resolved)
            records.append((resolved, st.st_mtime, st.st_mtime_ns))
    records.sort(key=lambda item: (item[2], item[0].as_posix()), reverse=True)

    err_log = (proj / "logs" / "cli-internal-error.log").resolve()
    if before_snapshot is not None:
        err_sig = _file_signature(err_log)
        fresh_error = err_sig is not None and before_snapshot.get(err_log) != err_sig
        touched = [p for p, _, _ in records if _file_signature(p) != before_snapshot.get(p)]
        if touched:
            if fresh_error and err_log.is_file():
                err_ns = err_log.stat().st_mtime_ns
                touched = [p for p in touched if p.stat().st_mtime_ns >= err_ns]
            candidates = touched
        elif rc in _DETERMINISTIC_PAUSE_CODES and not fresh_error:
            candidates = [p for p, _, _ in records]
        else:
            return False
    else:
        err_mtime = err_log.stat().st_mtime if err_log.is_file() else None
        cutoff = started_at - _CLOCK_SKEW_TOLERANCE_SECONDS
        recent = [
            p for p, mtime, _ in records
            if mtime >= cutoff and (err_mtime is None or mtime >= err_mtime)
        ]
        if recent:
            candidates = recent
        elif rc in _DETERMINISTIC_PAUSE_CODES:
            candidates = [p for p, mtime, _ in records if err_mtime is None or mtime >= err_mtime]
        else:
            candidates = []

    for p in candidates:
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        verdict = _classify_handoff_payload(obj)
        if verdict is not None:
            return verdict
    return False


def _maybe_auto_trace(
    args: list[str],
    rc: int,
    started_at: float | None = None,
    *,
    before_snapshot: dict[Path, tuple[int, bytes]] | None = None,
) -> None:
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
    if rc != 0 and _is_handoff_pause(proj, key, args, rc, t0, before_snapshot=before_snapshot):
        event, status, note = "start", "进行中", f"qimen {key[0]} {key[1]}（等待确认/输入）"
    else:
        event = "end" if rc != 0 else default_ev
        status = "失败" if rc != 0 else ("进行中" if event == "start" else "完成")
        note = f"qimen {key[0]} {key[1]}"
    from .qimen_timeline import record_cli_trace
    record_cli_trace(proj, skill=skill, event=event, status=status, note=note)


def _print_grouped_help() -> None:
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        _HELP_GROUPS_ZH.encode(enc)
        print(_HELP_GROUPS_ZH)
    except UnicodeEncodeError:
        print(_HELP_GROUPS_ASCII)


def main() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        print(f"QIMEN {__version__}")
        return 0
    if not args or args == ["--help"] or args == ["-h"]:
        parser = argparse.ArgumentParser(prog="qimen", description="Human-guided mathematical modeling")
        parser.add_argument("command", nargs="?", choices=_TOP_COMMANDS)
        parser.add_argument("--version", action="store_true")
        parser.print_help()
        print()
        _print_grouped_help()
        print("\nUse qimen <command> --help for options. Existing scientific subcommands remain available.")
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
    before_snapshot = _capture_handoff_snapshot(args)
    t0 = time.time()
    rc = scientific_main()
    _maybe_auto_trace(args, rc, started_at=t0, before_snapshot=before_snapshot)
    return rc

if __name__ == "__main__":
    raise SystemExit(main())
