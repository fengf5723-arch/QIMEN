from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge" / "cumcm-history"
VALIDATION = KNOWLEDGE / "validation"
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.history.render import PROBLEM_ARTIFACTS  # noqa: E402
from cumcm_lab.history.storage import utc_now, write_json, write_text  # noqa: E402


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Validate CUMCM history corpus and index contracts.")
    parser.add_argument("--output-dir", type=Path, help="Optional directory to write validation-results.json and validation-report.md.")
    parser.add_argument("--write-validation", action="store_true", help="Write results into knowledge/cumcm-history/validation.")
    args = parser.parse_args()
    checks: list[Check] = []
    schema_validator = _schema_validator()
    audit = _json(KNOWLEDGE / "source-audit.json")
    checks.append(Check("manifest_entries", audit.get("manifest_entry_count") == 66, str(audit.get("manifest_entry_count"))))
    checks.append(Check("source_hashes", not audit.get("manifest_hash_mismatches") and not audit.get("manifest_missing_files"), "no missing/hash mismatch"))
    checks.append(Check("archive_failures", not audit.get("independent_archive_failures"), str(audit.get("independent_archive_failures"))))
    checks.append(Check("unreadable_damaged_missing", all(audit.get(key, -1) == 0 for key in ("unreadable_file_count", "damaged_file_count", "missing_attachment_count")), f"unreadable={audit.get('unreadable_file_count')} damaged={audit.get('damaged_file_count')} missing={audit.get('missing_attachment_count')}"))
    metadata_paths = sorted((KNOWLEDGE / "problems").glob("*/*/problem-metadata.json"))
    checks.append(Check("official_problem_count", len(metadata_paths) == 129, str(len(metadata_paths))))
    expected_years = {str(year) for year in range(1992, 2026)}
    actual_years = {path.parent.parent.name for path in metadata_paths}
    checks.append(Check("problem_year_coverage", actual_years == expected_years, f"missing={sorted(expected_years - actual_years)} extra={sorted(actual_years - expected_years)}"))
    indexed_questions_by_problem: dict[str, list[dict[str, Any]]] = {}
    questions_index_path = KNOWLEDGE / "index" / "questions.jsonl"
    if questions_index_path.is_file():
        for row in _jsonl(questions_index_path):
            problem_id = str(row.get("problem_id") or str(row.get("question_id") or "").rsplit("-Q", 1)[0])
            if problem_id:
                indexed_questions_by_problem.setdefault(problem_id, []).append(row)
    question_count = 0
    materialized_question_files = 0
    problem_schema_errors = []
    artifact_errors = []
    id_errors = []
    for metadata_path in metadata_paths:
        metadata = _json(metadata_path)
        problem_schema_errors += schema_validator("history-problem.schema.json", metadata, metadata_path)
        root = metadata_path.parent
        missing = [name for name in PROBLEM_ARTIFACTS if not (root / name).is_file()]
        if missing:
            artifact_errors.append(f"{metadata['stable_id']}: {missing}")
        questions = _json(root / "question-structure.json")
        if isinstance(questions, list):
            materialized_question_files += 1
            question_rows = questions
        else:
            question_rows = indexed_questions_by_problem.get(metadata["stable_id"], [])
        question_count += len(question_rows)
        if len(question_rows) != metadata["question_count"]:
            id_errors.append(f"{metadata['stable_id']}: count mismatch")
        expected_ids = [f"{metadata['stable_id']}-Q{index}" for index in range(1, len(question_rows) + 1)]
        actual_ids = [question.get("question_id") for question in question_rows]
        if expected_ids != actual_ids:
            id_errors.append(f"{metadata['stable_id']}: unstable question IDs")
    checks.append(Check("problem_schema", not problem_schema_errors, "; ".join(problem_schema_errors[:10])))
    checks.append(Check("problem_artifact_contract", not artifact_errors, "; ".join(artifact_errors[:10])))
    checks.append(Check("question_ids_and_counts", not id_errors and question_count == 445, f"questions={question_count}; errors={id_errors[:10]}"))
    year_dirs = {path.parent.name for path in (KNOWLEDGE / "years").glob("*/year-summary.json") if path.parent.name != "1992-2000"}
    checks.append(Check("year_summaries", year_dirs == expected_years, f"missing={sorted(expected_years - year_dirs)}"))
    attachment_profiles = sorted((KNOWLEDGE / "attachments").glob("*/profile.json"))
    attachment_errors = []
    for path in attachment_profiles:
        attachment_errors += schema_validator("history-attachment.schema.json", _json(path), path)
    checks.append(Check("attachment_profiles", len(attachment_profiles) == 1647 and not attachment_errors, f"profiles={len(attachment_profiles)} errors={attachment_errors[:10]}"))
    completed = _json(KNOWLEDGE / "progress/completed.json")
    failed = _json(KNOWLEDGE / "progress/failed.json")
    pending = _json(KNOWLEDGE / "progress/task-queue.json")
    task_errors = []
    for row in completed:
        task_errors += schema_validator("history-task.schema.json", row, Path(row["task_id"]))
        for output in row.get("output_paths", []):
            if not (ROOT / output).is_file():
                task_errors.append(f"{row['task_id']}: missing {output}")
    checks.append(Check("checkpoint_resume_contract", not failed and not pending and not task_errors, f"completed={len(completed)} failed={len(failed)} pending={len(pending)} errors={task_errors[:10]}"))
    index_errors = []
    index_counts = {}
    for name in ("problems.jsonl", "questions.jsonl", "attachments.jsonl"):
        rows = list(_jsonl(KNOWLEDGE / "index" / name))
        index_counts[name] = len(rows)
        for row in rows:
            index_errors += schema_validator("history-index.schema.json", row, Path(name))
    checks.append(Check("index_schema", not index_errors and index_counts == {"problems.jsonl": 129, "questions.jsonl": 445, "attachments.jsonl": 1647}, f"counts={index_counts}; errors={index_errors[:10]}"))
    with (KNOWLEDGE / "v0.7.0-candidates.csv").open(encoding="utf-8-sig", newline="") as handle:
        candidates = list(csv.DictReader(handle))
    checks.append(Check("five_candidates", len(candidates) == 5, str(len(candidates))))
    evaluation = _json(ROOT / "evals/history-corpus/results/summary.json")
    checks.append(Check("isolated_evaluation", evaluation.get("case_count") == 9 and evaluation.get("after", {}).get("task_identification_recall", 0) > evaluation.get("before", {}).get("task_identification_recall", 0), json.dumps(evaluation.get("improvement", {}), ensure_ascii=False)))
    privacy_hits = _privacy_hits()
    checks.append(Check("privacy_paths", not privacy_hits, str(privacy_hits[:20])))
    history_tests = _json(VALIDATION / "history-tests.json", {})
    regression = _json(VALIDATION / "full-regression.json", {})
    skills = _json(VALIDATION / "skill-validation.json", {})
    smoke = _json(VALIDATION / "smoke-regression.json", {})
    checks.append(Check("history_unit_tests", bool(history_tests.get("success")), f"passed={history_tests.get('passed', 0)} failed={history_tests.get('failed', 0)} errors={history_tests.get('errors', 0)}"))
    checks.append(Check("full_regression", bool(regression.get("success")), f"passed={regression.get('passed', 0)} failed={regression.get('failed', 0)} errors={regression.get('errors', 0)}"))
    checks.append(Check("eight_skill_validation", skills.get("passed") == 8 and skills.get("failed") == 0, json.dumps(skills, ensure_ascii=False)))
    checks.append(Check("historical_smoke_read_only", smoke.get("passed") == 7 and smoke.get("failed") == 0, json.dumps(smoke, ensure_ascii=False)))
    corpus_mode = (
        "full_materialized"
        if not artifact_errors and len(attachment_profiles) == 1647
        else "indexed_slim"
    )
    status = "HISTORICAL_CORPUS_VALIDATED" if all(check.passed for check in checks) else "PARTIAL_COMPLETION"
    report = {
        "status": status,
        "corpus_mode": corpus_mode,
        "materialized_question_structure_files": materialized_question_files,
        "generated_at": utc_now(),
        "checks": [asdict(check) for check in checks],
        "passed": sum(check.passed for check in checks),
        "failed": sum(not check.passed for check in checks),
        "problem_count": len(metadata_paths),
        "question_count": question_count,
        "attachment_count": len(attachment_profiles),
        "resume_command": 'python scripts/build_cumcm_history.py --source-root "$env:USERPROFILE\\Downloads\\CUMCM历年赛题一键下载器_1992-2025\\CUMCM历年赛题和附件_1992-2025" --resume',
    }
    target_dir = args.output_dir or (VALIDATION if args.write_validation else None)
    if target_dir is not None:
        target_dir.mkdir(parents=True, exist_ok=True)
        write_json(target_dir / "validation-results.json", report)
        write_text(target_dir / "validation-report.md", _markdown(report))
    if status == "HISTORICAL_CORPUS_VALIDATED" and args.write_validation:
        _publish_validated_status(report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if status == "HISTORICAL_CORPUS_VALIDATED" else 1


def _publish_validated_status(report: dict[str, Any]) -> None:
    summary_path = KNOWLEDGE / "build-summary.json"
    summary = _json(summary_path, {})
    summary["build_status"] = "HISTORICAL_CORPUS_VALIDATED"
    summary["status_reason"] = "all 20 corpus, Schema, regression, Skill, and smoke gates passed"
    summary["validated_at"] = report["generated_at"]
    write_json(summary_path, summary)
    checkpoint_path = KNOWLEDGE / "progress/current-checkpoint.json"
    checkpoint = _json(checkpoint_path, {})
    checkpoint["status"] = "HISTORICAL_CORPUS_VALIDATED"
    checkpoint["build_status"] = "HISTORICAL_CORPUS_VALIDATED"
    checkpoint["status_reason"] = summary["status_reason"]
    checkpoint["validated_at"] = report["generated_at"]
    checkpoint["updated_at"] = report["generated_at"]
    write_json(checkpoint_path, checkpoint)


def _schema_validator():
    try:
        import jsonschema
    except ImportError:
        def unavailable(name: str, payload: Any, path: Path) -> list[str]:
            return [f"jsonschema unavailable for {path}"]
        return unavailable
    cache: dict[str, Any] = {}
    def validate(name: str, payload: Any, path: Path) -> list[str]:
        validator = cache.get(name)
        if validator is None:
            schema = _json(ROOT / "schemas" / name)
            cls = jsonschema.validators.validator_for(schema)
            validator = cls(schema)
            cache[name] = validator
        try:
            validator.validate(payload)
            return []
        except jsonschema.ValidationError as exc:
            return [f"{path}: {exc.message}"]
    return validate


def _privacy_hits() -> list[str]:
    roots = [KNOWLEDGE, ROOT / "references/history", ROOT / "evals/history-corpus"]
    pattern = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"]+")
    hits = []
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".pdf"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if pattern.search(text):
                hits.append(path.relative_to(ROOT).as_posix())
    return hits


def _json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _jsonl(path: Path) -> Iterable[dict[str, Any]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            yield json.loads(line)


def _markdown(report: dict[str, Any]) -> str:
    lines = [f"# {report['status']}", "", f"- 通过：{report['passed']}", f"- 失败：{report['failed']}", "", "| 检查 | 状态 | 详情 |", "|---|---|---|"]
    for check in report["checks"]:
        detail = str(check["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {check['name']} | {'PASS' if check['passed'] else 'FAIL'} | {detail} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
