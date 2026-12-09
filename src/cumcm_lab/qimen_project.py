"""Explicit competition/training entry over the existing QIMEN workflow."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .runtime.resources import (
    ResourceLocationError,
    bundle_resource,
    locate_bundle_root,
    package_root,
)
from .paper_agent.project_pack import load_project_pack
from .paper_agent.io import write_json
from .workflows.failures import ConfigurationError


def _resolve_pack_path(project: Path, config: dict) -> Path:
    raw_pack = config.get("pack")
    if not isinstance(raw_pack, str) or not raw_pack.strip():
        raise ValueError("INVALID_PROJECT_PACK_PATH")
    pack_path = (project / raw_pack).resolve()
    if not pack_path.is_relative_to(project.resolve()):
        raise ValueError("PROJECT_PACK_OUTSIDE_PROJECT")
    return pack_path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="qimen project", description="数学建模竞赛与训练；毕业论文使用 thesis")
    parser.add_argument("action", choices=["init", "build", "status"])
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--mode", choices=["competition", "training"], default="competition")
    parser.add_argument("--run-id", help="运行编号；续跑时必填")
    parser.add_argument("--resume", action="store_true", help="从指定运行的最近完整步骤续跑")
    parser.add_argument("--approve", action="append", help="明确批准记录：step_id=reference，可重复")
    args = parser.parse_args(argv)
    if args.action != "build" and (args.resume or args.approve):
        parser.error("--resume / --approve 仅用于 build")
    if args.resume and not args.run_id:
        parser.error("--resume 必须指定 --run-id")
    project = args.project.resolve()
    try:
        root: Path | None = locate_bundle_root().resolve()
    except ResourceLocationError:
        root = None
    pkg_root = package_root().resolve()
    if (
        (root is not None and (project == root or root in project.parents))
        or project == pkg_root
        or pkg_root in project.parents
        or (project / "thesis-project.json").exists()
    ):
        parser.error("项目必须位于源码外，且不能是 thesis 项目")
    try:
        if args.action == "init":
            project.mkdir(parents=True, exist_ok=False)
            pack = json.loads(
                bundle_resource("templates", "qimen", "project.json").read_text(encoding="utf-8")
            )
            pack["mode"] = args.mode
            write_json(project / "materials.json", pack)
            result = {"schema_version": 1, "system": "qimen", "mode": args.mode, "pack": "materials.json"}
            write_json(project / "qimen-project.json", result)
        elif args.action == "status":
            result = status(project)
        else:
            config = json.loads((project / "qimen-project.json").read_text(encoding="utf-8"))
            if config.get("system") != "qimen" or config.get("schema_version") != 1:
                raise ValueError("NOT_A_QIMEN_PROJECT")
            from .paper_agent.pipeline import build_paper
            pack_path = _resolve_pack_path(project, config)
            pack = load_project_pack(pack_path)
            if pack.get("system") != "qimen":
                raise ValueError("PROJECT_IDENTITY_MISMATCH")
            from .cli import parse_approval_tokens
            result = build_paper(project=project, pack=pack, run_id=args.run_id,
                                 resume=args.resume, approvals=parse_approval_tokens(args.approve))
            write_json(project / "qimen-latest.json", result)
        print(json.dumps(result, ensure_ascii=False, default=str))
        return 1 if args.action == "build" and result.get("state") != "COMPLETED" else 0
    except (OSError, ValueError, KeyError, ConfigurationError) as exc:
        print(json.dumps({"status": "BLOCKED", "detail": str(exc)}, ensure_ascii=False))
        return 2


def status(project: Path) -> dict:
    """Read existing records and files; never run work or persist derived status."""
    from .paper_agent.evidence_freshness import review_is_current
    from .paper_agent.io import sha256_file

    project = Path(project).resolve()
    config = json.loads((project / "qimen-project.json").read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("system") != "qimen" or config.get("schema_version") != 1:
        raise ValueError("NOT_A_QIMEN_PROJECT")
    pack_path = _resolve_pack_path(project, config)
    gaps = []
    result = {
        "当前项目": {"path": str(project), "mode": config.get("mode", "未知")},
        "最近运行": "尚无运行", "已完成": [],
        "现有成果": {"结果表": [], "关键图": [], "可修改稿": [], "导出文件": []},
        "尚未核验或已失效": gaps, "下一步": [],
    }

    def read(path):
        if not path.is_file():
            gaps.append("记录缺失，未知：" + str(path))
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("expected object")
            return value
        except (OSError, ValueError) as exc:
            gaps.append("记录损坏，未知：" + str(path) + "（" + str(exc) + "）")
            return {}

    latest_path = project / "qimen-latest.json"
    latest = read(latest_path) if latest_path.exists() else {}
    run = None
    if latest.get("run_dir"):
        candidate = (project / str(latest["run_dir"])).resolve()
        if candidate.is_relative_to(project / "paper-run") and candidate.is_dir():
            run = candidate
        else:
            gaps.append("最近运行路径错误，未知：" + str(candidate))
    records = list((project / "paper-run").glob("*/state/run.json"))
    if records:
        newest = max(records, key=lambda p: p.stat().st_mtime_ns)
        if ((run is None and not latest.get("run_dir"))
                or (run is not None and newest.stat().st_mtime_ns > latest_path.stat().st_mtime_ns)):
            selected = newest.parent.parent
            if selected != run:
                latest = {}  # An interrupted newer build has not updated qimen-latest yet.
            run = selected
    if run is None:
        if latest_path.exists():
            result["最近运行"] = "未知"
        gaps.append("科学核验未知：尚无可读取的运行")
        result["下一步"] = ["检查项目材料和运行路径，按当前任务继续"]
        return result

    state = read(run / "state/run.json")
    run_result_path = run / "state/run-result.json"
    run_result = read(run_result_path) if run_result_path.exists() else {}
    checkpoint = run / "checkpoints/checkpoint.json"
    if checkpoint.is_file() and (not run_result_path.exists() or checkpoint.stat().st_mtime_ns > run_result_path.stat().st_mtime_ns):
        from .agent.memory import RunMemory
        try:
            memory = RunMemory.resume(checkpoint)
            run_result = {
                **run_result,
                "completed_steps": sorted(memory.plan_passed_step_ids()),
                "state": memory.run_state or run_result.get("state"),
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            gaps.append("检查点记录损坏，未知：" + str(exc))
    completed = run_result.get("completed_steps", state.get("completed_steps", latest.get("completed_steps", [])))
    if isinstance(completed, list) and all(isinstance(step, str) for step in completed):
        result["已完成"] = completed
    else:
        gaps.append("已完成步骤记录损坏，未知")
    result["最近运行"] = {
        "path": str(run),
        "state": run_result.get("state") or state.get("status") or latest.get("state") or "未知",
        "stop_reason": run_result.get("stop_reason") or state.get("stop_reason") or latest.get("stop_reason") or "未知",
        "scientific_review": "未知",
    }
    from .paper_agent.pipeline import existing_results
    artifacts = result["现有成果"] = existing_results(run)
    for key in ("docx", "pdf"):
        if latest.get(key):
            path = (run / str(latest[key])).resolve()
            if path.is_file() and path.is_relative_to(run):
                if str(path) not in artifacts["导出文件"]:
                    artifacts["导出文件"].append(str(path))
            else:
                gaps.append("产物缺失：" + str(path))
    if "paper.content" in result["已完成"] and not (run / "paper/candidate.md").is_file():
        gaps.append("产物缺失：" + str(run / "paper/candidate.md"))

    stale = False
    sources_known = True
    baseline = read(run / "inputs/project-pack.json")
    try:
        current = load_project_pack(pack_path)
        if baseline and current != baseline:
            stale = True
            gaps.append("来源变更：当前材料与运行快照不同")
        if not baseline:
            sources_known = False
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sources_known = False
        gaps.append("材料来源未知：" + str(exc))
    index = read(run / "inputs/INPUT_INDEX.json")
    catalog = index.get("catalog")
    if not isinstance(catalog, list) or any(not isinstance(row, dict) for row in catalog):
        sources_known = False
        gaps.append("来源记录损坏或缺失，未知")
    else:
        for row in catalog:
            source = Path(str(row.get("source") or ""))
            if not source.is_absolute() or not row.get("sha256"):
                continue
            try:
                if not source.is_file() or sha256_file(source) != (row.get("source_sha256") or row["sha256"]):
                    stale = True
                    gaps.append("来源变更或缺失：" + str(source))
            except OSError as exc:
                sources_known = False
                gaps.append("来源未知：" + str(exc))
    review = read(run / "reviews/review.json")
    try:
        if review.get("subject_snapshot") and not review_is_current(run, review):
            stale = True
            gaps.append("审查已失效：稿件或证据与审查快照不同")
        findings = review.get("findings", [])
        passed = (sources_known and review_is_current(run, review)
                  and all(review.get(key) is True for key in ("passed", "math_ok", "numeric_ok", "evidence_ok"))
                  and isinstance(findings, list) and all(isinstance(f, dict) and f.get("severity") == "info" for f in findings))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        passed = False
        gaps.append("审查记录损坏，未知")
    scientific = "已失效" if stale else "当前审查通过" if passed else "未知"
    result["最近运行"]["scientific_review"] = scientific
    if scientific != "当前审查通过":
        gaps.append("科学核验" + scientific + "；文件存在和步骤完成不代表论文通过")
    result["下一步"] = (["按变化重审来源和受影响结果，保留旧成果"] if stale else
        ["补齐缺失记录或产物，完成尚未核验的内容"] if gaps else
        ["查看现有成果；程序拼接与导出不代表论文写完或获准提交"])
    return result
