from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .aggregate import (
    write_candidates,
    write_cross_year_analysis,
    write_skill_gaps,
    write_skill_mapping,
    write_taxonomy,
    write_year_summary,
)
from .analysis import ProblemSource, analyze_problem, is_excluded_nonproblem, split_document_problems
from .attachments import profile_attachment
from .capabilities import capability_evidence, coverage_for
from .documents import DOCUMENT_SUFFIXES, ParsedDocument, parse_document
from .evaluation import run_isolated_evaluation
from .indexing import build_indexes
from .queue import HistoryTask, TaskLedger
from .render import write_attachment_artifacts, write_problem_artifacts
from .source import InventoryItem, SourceAudit, SourceScanner, duplicate_file_groups, extension_counts
from .storage import read_json, stable_id, utc_now, write_csv, write_json, write_text


DEFAULT_YEAR_ORDER = tuple(str(year) for year in range(2025, 2000, -1)) + ("1992-2000",)


@dataclass(frozen=True)
class PipelineConfig:
    repo_root: Path
    source_root: Path
    cache_root: Path
    year_order: tuple[str, ...] = DEFAULT_YEAR_ORDER
    resume: bool = True

    @property
    def knowledge_root(self) -> Path:
        return self.repo_root / "knowledge" / "cumcm-history"


class HistoryPipeline:
    def __init__(self, config: PipelineConfig) -> None:
        self.config = config
        self.knowledge_root = config.knowledge_root
        self.progress_root = self.knowledge_root / "progress"
        self.ledger = TaskLedger(self.progress_root, config.repo_root)
        self.items: list[InventoryItem] = []
        self.audit: SourceAudit | None = None
        self.duplicates: list[dict[str, Any]] = []
        self.problem_sources: dict[str, ProblemSource] = {}
        self.problems: list[dict[str, Any]] = []
        self.attachments: list[dict[str, Any]] = []
        self.attachments_by_problem: dict[str, list[dict[str, Any]]] = {}
        self.coverage: dict[str, dict[str, Any]] = {}
        self.started_at = utc_now()

    def run(self) -> dict[str, Any]:
        self._startup_gate()
        self.knowledge_root.mkdir(parents=True, exist_ok=True)
        scanner = SourceScanner(self.config.source_root, self.config.cache_root)
        self.items, self.audit, self.duplicates = scanner.scan()
        self._write_source_outputs()
        self._register_archive_tasks()
        evidence = capability_evidence(self.config.repo_root, self._smoke_roots())
        yearly_progress: dict[str, Any] = read_json(self.progress_root / "yearly-progress.json", {}) or {}
        for phase_year in self.config.year_order:
            self._process_phase_year(phase_year, evidence)
            summary_years = self._summary_years(phase_year)
            for year in summary_years:
                outputs = self.ledger.run(
                    HistoryTask(
                        task_id=f"YEAR-{year}",
                        task_type="year_summary",
                        year=year,
                        input_sha256=self._year_input_hash(year),
                    ),
                    lambda year=year: self._write_year(year),
                )
                yearly_progress[year] = {
                    "status": outputs["status"],
                    "finished_at": outputs["finished_at"],
                    "problem_count": sum(str(problem["year"]) == year for problem in self.problems),
                }
            write_json(self.progress_root / "yearly-progress.json", yearly_progress)
            build_indexes(self.knowledge_root, self.problems, self.attachments, self.coverage)
            self.ledger.checkpoint(
                {
                    "status": "running",
                    "last_completed_phase": phase_year,
                    "processed_years": list(yearly_progress),
                    "problem_count": len(self.problems),
                    "question_count": sum(problem["question_count"] for problem in self.problems),
                    "attachment_count": len(self.attachments),
                    "next_phase": self._next_phase(phase_year),
                    "resume_command": self._resume_command(),
                    "updated_at": utc_now(),
                }
            )
        self._write_global_outputs(evidence)
        self._write_source_outputs()
        summary = self._pipeline_summary()
        self.ledger.checkpoint(
            {
                "status": "corpus_build_complete_pending_full_regression",
                **summary,
                "resume_command": self._resume_command(),
                "updated_at": utc_now(),
            }
        )
        write_json(self.knowledge_root / "build-summary.json", summary)
        (self.progress_root / "fatal-error.json").unlink(missing_ok=True)
        return summary

    def _startup_gate(self) -> None:
        if not self.config.repo_root.is_dir():
            raise FileNotFoundError(f"project directory does not exist: {self.config.repo_root}")
        for required in ("原始下载", "解压后", "下载记录"):
            if not (self.config.source_root / required).is_dir():
                raise FileNotFoundError(f"corpus directory missing: {required}")
        self.config.cache_root.mkdir(parents=True, exist_ok=True)
        probe = self.config.repo_root / ".history-write-probe"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
        free = shutil.disk_usage(self.config.repo_root).free
        if free < 2 * 1024**3:
            raise RuntimeError(f"insufficient free disk space: {free} bytes")

    def _process_phase_year(self, phase_year: str, evidence: Mapping[str, Any]) -> None:
        year_items = [item for item in self.items if item.year == phase_year and item.included_in_corpus]
        document_items = [item for item in year_items if item.extension in DOCUMENT_SUFFIXES and item.document_type != "archive"]
        parsed_by_id: dict[str, ParsedDocument] = {}
        statement_ids: set[str] = set()
        phase_problem_ids: set[str] = set()
        embedded_records: list[dict[str, Any]] = []
        for item in document_items:
            parsed = self._parse_item(item)
            if parsed is None:
                continue
            parsed_by_id[item.file_id] = parsed
            excluded, reason = is_excluded_nonproblem(item.local_path or Path(item.file_name), parsed.text)
            if excluded:
                item.included_in_corpus = False
                item.exclusion_reason = reason
                continue
            if not self._is_problem_statement(item, parsed.text):
                continue
            sources = split_document_problems(
                phase_year,
                Path(item.relative_path),
                parsed.text,
                item.relative_path,
                parsed.parse_method,
            )
            if not sources:
                item.parse_warning = _join_warning(item.parse_warning, "document looked like a statement but no problem code was segmented")
                continue
            statement_ids.add(item.file_id)
            item.attachment_role = "problem_statement"
            if parsed.tables and parsed.attachment_references:
                embedded = self._embedded_attachment_record(item, parsed)
                if len(sources) == 1:
                    embedded["problem_code"] = sources[0].code
                self._upsert_attachment(embedded)
                embedded_records.append(embedded)
            for source in sources:
                problem_id = f"CUMCM-{source.year}-{source.code}"
                self._merge_source(problem_id, source)
                phase_problem_ids.add(problem_id)
        phase_attachments: list[dict[str, Any]] = list(embedded_records)
        for item in year_items:
            if item.file_id in statement_ids or item.document_type == "archive" or not item.included_in_corpus:
                continue
            profile = self._profile_item(item, parsed_by_id.get(item.file_id))
            if profile is None:
                continue
            record = self._attachment_record(item, profile)
            self._upsert_attachment(record)
            phase_attachments.append(record)
        for problem_id in sorted(phase_problem_ids):
            source = self.problem_sources[problem_id]
            linked = self._linked_attachments(source.year, source.code, phase_attachments)
            analysis = analyze_problem(source, linked)
            analysis["attachment_formats"] = sorted({item["extension"].lstrip(".") for item in linked})
            coverage = coverage_for(analysis["taxonomy_tags"], evidence)
            self.coverage[problem_id] = coverage
            self._upsert_problem(analysis)
            self.attachments_by_problem[problem_id] = linked
            task = HistoryTask(
                task_id=f"PROBLEM-{source.year}-{source.code}",
                task_type="problem_analysis",
                year=source.year,
                problem_code=source.code,
                source_path=";".join(source.source_paths),
                input_sha256=stable_id(
                    json.dumps(analysis, ensure_ascii=False, sort_keys=True),
                    *(item["sha256"] for item in linked),
                ),
            )
            self.ledger.run(task, lambda analysis=analysis, linked=linked, coverage=coverage: self._write_problem(analysis, linked, coverage))
            for question in analysis["questions"]:
                self.ledger.run(
                    HistoryTask(
                        task_id=f"QUESTION-{question['question_id']}",
                        task_type="question_analysis",
                        year=source.year,
                        problem_code=source.code,
                        source_path=";".join(source.source_paths),
                        input_sha256=stable_id(question["original_requirement"]),
                    ),
                    lambda analysis=analysis: [self._relative(self.knowledge_root / "problems" / str(analysis["year"]) / str(analysis["problem_code"]) / "question-structure.json")],
                )
            question_ids = [question["question_id"] for question in analysis["questions"]]
            for attachment in linked:
                attachment["related_questions"] = question_ids
                write_attachment_artifacts(
                    self.knowledge_root,
                    attachment["attachment_id"],
                    attachment["relative_path"],
                    attachment["profile"],
                    question_ids,
                )

    def _parse_item(self, item: InventoryItem) -> ParsedDocument | None:
        output = self.knowledge_root / "documents" / f"{item.file_id}.json"
        task = HistoryTask(
            task_id=f"DOCUMENT-{item.file_id}",
            task_type="document_parse",
            year=item.year,
            problem_code=item.problem_code,
            source_path=item.relative_path,
            input_sha256=item.sha256,
        )

        def operation() -> list[str]:
            parsed = parse_document(item.local_path or Path(item.file_name), self.config.cache_root)
            write_json(output, parsed.as_json())
            return [self._relative(output)]

        result = self.ledger.run(task, operation)
        if result["status"] != "completed":
            item.readable = False
            item.parse_method = "failed"
            item.parse_warning = result["error"]
            return None
        payload = read_json(output)
        parsed = ParsedDocument(**payload)
        item.readable = bool(parsed.text.strip()) or item.extension in {".txt", ".md"}
        item.parse_method = parsed.parse_method
        item.parse_warning = _join_warning(item.parse_warning, *parsed.warnings)
        return parsed

    def _profile_item(self, item: InventoryItem, parsed: ParsedDocument | None) -> dict[str, Any] | None:
        attachment_id = item.file_id.replace("FILE-", "ATT-")
        profile_path = self.knowledge_root / "attachments" / attachment_id / "profile.json"
        task = HistoryTask(
            task_id=f"ATTACHMENT-{attachment_id}",
            task_type="attachment_profile",
            year=item.year,
            problem_code=item.problem_code,
            source_path=item.relative_path,
            input_sha256=item.sha256,
        )

        def operation() -> list[str]:
            if parsed is not None:
                profile = {
                    "kind": "document_attachment",
                    "format": item.extension.lstrip("."),
                    "parse_method": parsed.parse_method,
                    "character_count": len(parsed.text),
                    "heading_count": len(parsed.headings),
                    "table_count": len(parsed.tables),
                    "figure_caption_count": len(parsed.figure_captions),
                    "attachment_reference_count": len(parsed.attachment_references),
                    "failed_pages": parsed.failed_pages,
                    "warnings": parsed.warnings,
                }
            else:
                profile = profile_attachment(item.local_path or Path(item.file_name), self.config.cache_root)
            outputs = write_attachment_artifacts(self.knowledge_root, attachment_id, item.relative_path, profile, [])
            return [self._relative(path) for path in outputs]

        result = self.ledger.run(task, operation)
        if result["status"] != "completed":
            item.readable = False
            item.parse_method = "failed"
            item.parse_warning = result["error"]
            return None
        profile = read_json(profile_path)
        item.parse_method = str(profile.get("parse_method", "filesystem-metadata"))
        item.parse_warning = _join_warning(item.parse_warning, *profile.get("warnings", []))
        for sheet in profile.get("sheets", []):
            self.ledger.run(
                HistoryTask(
                    task_id=f"SHEET-{attachment_id}-{stable_id(sheet.get('sheet_name', ''))}",
                    task_type="spreadsheet_sheet",
                    year=item.year,
                    problem_code=item.problem_code,
                    source_path=f"{item.relative_path}#{sheet.get('sheet_name', '')}",
                    input_sha256=stable_id(item.sha256, sheet.get("sheet_name", "")),
                ),
                lambda profile_path=profile_path: [self._relative(profile_path)],
            )
        return profile

    def _attachment_record(self, item: InventoryItem, profile: Mapping[str, Any]) -> dict[str, Any]:
        attachment_id = item.file_id.replace("FILE-", "ATT-")
        sheets = profile.get("sheets", [])
        units = {}
        for sheet in sheets:
            units.update(sheet.get("units", {}))
        return {
            "attachment_id": attachment_id,
            "file_id": item.file_id,
            "year": item.year,
            "problem_code": item.problem_code,
            "relative_path": item.relative_path,
            "file_name": item.file_name,
            "extension": item.extension,
            "size_bytes": item.size_bytes,
            "sha256": item.sha256,
            "document_type": item.document_type,
            "readable": item.readable,
            "related_question": item.related_question,
            "profile": dict(profile),
            "profile_path": f"knowledge/cumcm-history/attachments/{attachment_id}/profile.json",
            "units": units,
        }

    def _embedded_attachment_record(self, item: InventoryItem, parsed: ParsedDocument) -> dict[str, Any]:
        attachment_id = f"ATT-EMBEDDED-{item.file_id.removeprefix('FILE-')}"
        profile = {
            "kind": "embedded_document_appendix",
            "format": item.extension.lstrip("."),
            "parse_method": parsed.parse_method,
            "source_file_id": item.file_id,
            "table_count": len(parsed.tables),
            "tables": parsed.tables,
            "attachment_references": parsed.attachment_references,
            "warnings": ["appendix is embedded in the official problem document; it is not a missing external file"],
        }
        outputs = write_attachment_artifacts(
            self.knowledge_root,
            attachment_id,
            f"{item.relative_path}#embedded-appendices",
            profile,
            [],
        )
        self.ledger.run(
            HistoryTask(
                task_id=f"ATTACHMENT-{attachment_id}",
                task_type="attachment_profile",
                year=item.year,
                problem_code=item.problem_code,
                source_path=f"{item.relative_path}#embedded-appendices",
                input_sha256=stable_id(item.sha256, json.dumps(parsed.tables, ensure_ascii=False, sort_keys=True)),
            ),
            lambda outputs=outputs: [self._relative(path) for path in outputs],
        )
        return {
            "attachment_id": attachment_id,
            "file_id": item.file_id,
            "year": item.year,
            "problem_code": item.problem_code,
            "relative_path": f"{item.relative_path}#embedded-appendices",
            "file_name": f"{item.file_name}#embedded-appendices",
            "extension": item.extension,
            "size_bytes": 0,
            "sha256": item.sha256,
            "document_type": "embedded_official_attachment",
            "readable": True,
            "related_question": "",
            "profile": profile,
            "profile_path": f"knowledge/cumcm-history/attachments/{attachment_id}/profile.json",
            "units": {},
        }

    def _is_problem_statement(self, item: InventoryItem, text: str) -> bool:
        if item.size_bytes == 0 or len(text) < 120:
            return False
        lower = item.file_name.lower()
        logical = item.relative_path.lower()
        if re.search(r"(?:data|数据|附件)\.(?:rar|zip|7z)!/", logical):
            return False
        if any(token in lower for token in ("data", "table", "附件", "数据", "format")):
            return False
        if item.year == "1992-2000" and item.extension == ".pdf":
            return True
        task_cues = len(re.findall(r"建立|模型|问题|请|计算|分析|预测|评价|确定|给出", text))
        return item.attachment_role == "problem_statement" or (
            item.attachment_role == "candidate_problem_statement_or_supporting_material"
            and task_cues >= 3
            and bool(re.search(r"[A-FＡ-Ｆ]\s*题|竞赛", text))
        )

    def _merge_source(self, problem_id: str, new: ProblemSource) -> None:
        current = self.problem_sources.get(problem_id)
        if current is None:
            self.problem_sources[problem_id] = new
            return
        primary, secondary = (new, current) if len(new.text) > len(current.text) else (current, new)
        primary.source_paths = list(dict.fromkeys(current.source_paths + new.source_paths))
        primary.parse_methods = list(dict.fromkeys(current.parse_methods + new.parse_methods))
        primary.warnings = list(dict.fromkeys(current.warnings + new.warnings + ["multiple official statement copies merged; longest text retained"]))
        self.problem_sources[problem_id] = primary

    def _linked_attachments(self, year: str, code: str, phase: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        exact = [item for item in phase if item["problem_code"] == code and (item["year"] == year or item["year"] == "1992-2000")]
        return exact

    def _upsert_problem(self, analysis: dict[str, Any]) -> None:
        self.problems = [item for item in self.problems if item["stable_id"] != analysis["stable_id"]]
        self.problems.append(analysis)
        self.problems.sort(key=lambda item: (int(item["year"]), item["problem_code"]))

    def _upsert_attachment(self, record: dict[str, Any]) -> None:
        self.attachments = [item for item in self.attachments if item["attachment_id"] != record["attachment_id"]]
        self.attachments.append(record)

    def _write_problem(self, analysis: Mapping[str, Any], linked: Sequence[Mapping[str, Any]], coverage: Mapping[str, Any]) -> list[str]:
        return [self._relative(path) for path in write_problem_artifacts(self.knowledge_root, analysis, linked, coverage)]

    def _write_year(self, year: str) -> list[str]:
        outputs = write_year_summary(self.knowledge_root, year, self.problems, self.attachments, self.coverage)
        return [self._relative(path) for path in outputs]

    def _write_global_outputs(self, evidence: Mapping[str, Any]) -> None:
        self._remove_stale_problem_artifacts()
        self._remove_stale_attachment_artifacts()
        skill_outputs, mapping = write_skill_mapping(self.knowledge_root, self.problems, evidence)
        self.coverage = mapping
        for problem in self.problems:
            linked = self.attachments_by_problem.get(problem["stable_id"], [])
            write_problem_artifacts(self.knowledge_root, problem, linked, mapping[problem["stable_id"]])
        linked_questions: dict[str, list[str]] = {}
        for problem in self.problems:
            question_ids = [question["question_id"] for question in problem["questions"]]
            for attachment in self.attachments_by_problem.get(problem["stable_id"], []):
                linked_questions.setdefault(attachment["attachment_id"], []).extend(question_ids)
        for attachment in self.attachments:
            write_attachment_artifacts(
                self.knowledge_root,
                attachment["attachment_id"],
                attachment["relative_path"],
                attachment["profile"],
                list(dict.fromkeys(linked_questions.get(attachment["attachment_id"], []))),
            )
        outputs = []
        outputs += skill_outputs
        outputs += write_taxonomy(self.knowledge_root, self.problems)
        outputs += write_cross_year_analysis(self.knowledge_root, self.problems, self.attachments)
        outputs += write_skill_gaps(self.knowledge_root, self.problems)
        outputs += write_candidates(self.knowledge_root, self.problems)
        outputs += build_indexes(self.knowledge_root, self.problems, self.attachments, self.coverage)
        outputs += run_isolated_evaluation(
            self.config.repo_root,
            self.problems,
            self.problem_sources,
            self.attachments_by_problem,
        )
        for task_id, task_type, selected in (
            ("CROSS-YEAR-ANALYSIS", "cross_year_analysis", [path for path in outputs if "analysis" in path.parts]),
            ("INDEX-BUILD", "index_build", [path for path in outputs if "index" in path.parts]),
            ("HISTORY-EVALUATION", "evaluation", [path for path in outputs if "history-corpus" in path.parts]),
        ):
            self.ledger.run(
                HistoryTask(task_id=task_id, task_type=task_type, input_sha256=stable_id(*(problem["stable_id"] for problem in self.problems))),
                lambda selected=selected: [self._relative(path) for path in selected],
            )

    def _write_source_outputs(self) -> None:
        assert self.audit is not None
        root = self.knowledge_root
        unreadable = [item.to_row() for item in self.items if not item.readable]
        damaged = [
            {"year": row["year"], "relative_path": row["archive"], "error": row["error"]}
            for row in self.audit.independent_archive_failures
        ] + [
            {"year": item.year, "relative_path": item.relative_path, "error": item.parse_warning}
            for item in self.items
            if not item.readable and item.size_bytes > 0
        ]
        excluded = [item.to_row() for item in self.items if not item.included_in_corpus]
        missing = self._missing_attachments()
        payload = asdict(self.audit)
        payload.update(
            {
                "inventory_file_count": len(self.items),
                "included_file_count": sum(item.included_in_corpus for item in self.items),
                "extension_counts": extension_counts(self.items),
                "unreadable_file_count": len(unreadable),
                "damaged_file_count": len(damaged),
                "missing_attachment_count": len(missing),
                "excluded_nonproblem_material_count": len(excluded),
            }
        )
        write_json(root / "source-audit.json", payload)
        write_text(root / "source-audit.md", self._source_audit_markdown(payload))
        write_csv(root / "file-inventory.csv", [item.to_row() for item in self.items])
        write_json(root / "duplicate-files.json", self.duplicates or duplicate_file_groups(self.items))
        write_json(root / "unreadable-files.json", unreadable)
        write_json(root / "damaged-files.json", damaged)
        write_json(root / "missing-attachments.json", missing)
        write_json(root / "excluded-nonproblem-materials.json", excluded)

    def _remove_stale_problem_artifacts(self) -> None:
        problems_root = (self.knowledge_root / "problems").resolve()
        valid = {problem["stable_id"] for problem in self.problems}
        stale: set[str] = set()
        for metadata_path in problems_root.glob("*/*/problem-metadata.json"):
            payload = read_json(metadata_path, {}) or {}
            problem_id = payload.get("stable_id", "")
            if problem_id and problem_id not in valid:
                target = metadata_path.parent.resolve()
                if os.path.commonpath([problems_root, target]) != str(problems_root):
                    raise RuntimeError(f"refusing to remove problem artifacts outside root: {target}")
                shutil.rmtree(target)
                stale.add(problem_id)
        for row in self.ledger.tasks.values():
            if row.get("task_type") == "problem_analysis" and str(row.get("task_id", "")).startswith("PROBLEM-"):
                problem_id = "CUMCM-" + str(row["task_id"]).removeprefix("PROBLEM-")
                if problem_id not in valid:
                    stale.add(problem_id)
        if stale:
            for row in self.ledger.tasks.values():
                task_id = str(row.get("task_id", ""))
                task_type = row.get("task_type")
                problem_id = (
                    "CUMCM-" + task_id.removeprefix("PROBLEM-")
                    if task_type == "problem_analysis" and task_id.startswith("PROBLEM-")
                    else ""
                )
                is_stale = problem_id in stale or (
                    task_type == "question_analysis"
                    and any(candidate in task_id for candidate in stale)
                )
                if is_stale:
                    row["status"] = "skipped"
                    row["error"] = "obsolete generated problem removed after stricter official-statement classification"
                    row["output_paths"] = []
                    row["finished_at"] = utc_now()
            self.ledger.flush()

    def _remove_stale_attachment_artifacts(self) -> None:
        attachments_root = (self.knowledge_root / "attachments").resolve()
        valid = {attachment["attachment_id"] for attachment in self.attachments}
        stale: set[str] = set()
        if attachments_root.is_dir():
            for target in attachments_root.iterdir():
                if not target.is_dir() or target.name in valid:
                    continue
                resolved = target.resolve()
                if os.path.commonpath([attachments_root, resolved]) != str(attachments_root):
                    raise RuntimeError(f"refusing to remove attachment artifacts outside root: {resolved}")
                shutil.rmtree(resolved)
                stale.add(target.name)
        for row in self.ledger.tasks.values():
            if row.get("task_type") != "attachment_profile":
                continue
            task_id = str(row.get("task_id", ""))
            if task_id.startswith("ATTACHMENT-"):
                attachment_id = task_id.removeprefix("ATTACHMENT-")
                if attachment_id not in valid:
                    stale.add(attachment_id)
        if stale:
            for row in self.ledger.tasks.values():
                task_id = str(row.get("task_id", ""))
                if row.get("task_type") in {"attachment_profile", "spreadsheet_sheet"} and any(
                    attachment_id in task_id for attachment_id in stale
                ):
                    row["status"] = "skipped"
                    row["error"] = "obsolete generated attachment removed after statement classification"
                    row["output_paths"] = []
                    row["finished_at"] = utc_now()
            self.ledger.flush()

    def _missing_attachments(self) -> list[dict[str, Any]]:
        missing = []
        for problem in self.problems:
            text = self.problem_sources[problem["stable_id"]].text
            reference_sentences = [
                sentence.strip()[:500]
                for sentence in re.split(r"(?<=[。；！？!?;])\s*|\n+", text)
                if "附件" in sentence
                and re.search(r"附件.*(?:给出|提供|数据|文件|下载)|(?:根据|利用|读取|见)附件", sentence)
            ]
            if not reference_sentences:
                continue
            linked = self.attachments_by_problem.get(problem["stable_id"], [])
            if not linked:
                missing.append(
                    {
                        "problem_id": problem["stable_id"],
                        "reference": reference_sentences,
                        "reason": "statement explicitly depends on an attachment, but no official attachment was linked at problem-package level",
                    }
                )
        return missing

    def _register_archive_tasks(self) -> None:
        audit_path = self.knowledge_root / "source-audit.json"
        failed_paths = {row["archive"]: row["error"] for row in (self.audit.independent_archive_failures if self.audit else [])}
        for item in self.items:
            if item.document_type != "archive":
                continue
            self.ledger.run(
                HistoryTask(
                    task_id=f"ARCHIVE-{item.file_id}",
                    task_type="archive",
                    year=item.year,
                    problem_code=item.problem_code,
                    source_path=item.relative_path,
                    input_sha256=item.sha256,
                ),
                lambda item=item: (_raise(RuntimeError(failed_paths[item.relative_path])) if item.relative_path in failed_paths else [self._relative(audit_path)]),
            )

    def _summary_years(self, phase_year: str) -> list[str]:
        if phase_year == "1992-2000":
            return [str(year) for year in range(2000, 1991, -1)] + [phase_year]
        return [phase_year]

    def _year_input_hash(self, year: str) -> str:
        problem_payloads = [
            json.dumps(problem, ensure_ascii=False, sort_keys=True)
            for problem in self.problems
            if str(problem["year"]) == year
        ]
        attachment_ids = [item["attachment_id"] for item in self.attachments if str(item["year"]) == year]
        return stable_id(*problem_payloads, *attachment_ids)

    def _next_phase(self, phase_year: str) -> str:
        index = self.config.year_order.index(phase_year)
        return self.config.year_order[index + 1] if index + 1 < len(self.config.year_order) else "global-aggregation"

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.config.repo_root).as_posix()

    def _resume_command(self) -> str:
        source = str(self.config.source_root)
        user_profile = os.environ.get("USERPROFILE", "")
        if user_profile and source.lower().startswith(user_profile.lower() + os.sep):
            source = "$env:USERPROFILE" + source[len(user_profile):]
        return f'python scripts/build_cumcm_history.py --source-root "{source}" --resume'

    def _smoke_roots(self) -> list[Path]:
        root = self.config.repo_root.parent / "work"
        names = (
            "prediction-phase2-smoke", "optimization-phase3-smoke", "evaluation-phase4-smoke",
            "statistics-phase5-smoke", "stabilization-v0.5.1-smoke", "phase6-artifact-v2-smoke",
            "paper-quality-v0.6.0-smoke",
        )
        return [root / name for name in names]

    def _pipeline_summary(self) -> dict[str, Any]:
        table_sheets = [sheet for item in self.attachments for sheet in item.get("profile", {}).get("sheets", [])]
        return {
            "started_at": self.started_at,
            "finished_at": utc_now(),
            "build_status": "PARTIAL_COMPLETION",
            "status_reason": "corpus outputs built; full unit/regression/Skill validation must still be recorded",
            "problem_count": len(self.problems),
            "question_count": sum(problem["question_count"] for problem in self.problems),
            "attachment_count": len(self.attachments),
            "spreadsheet_file_count": sum(item["extension"] in {".xls", ".xlsx", ".csv"} for item in self.attachments),
            "spreadsheet_sheet_count": len(table_sheets),
            "table_total_rows": sum(int(sheet.get("row_count", 0)) for sheet in table_sheets),
            "table_total_columns": sum(int(sheet.get("column_count", 0)) for sheet in table_sheets),
            "taxonomy_tag_count": len({tag for problem in self.problems for tag in problem["taxonomy_tags"]}),
            "support_counts": _support_counts(self.problems),
            "extension_counts": extension_counts(self.items),
            "failed_task_count": len([task for task in self.ledger.tasks.values() if task.get("status") == "failed"]),
            "resume_command": self._resume_command(),
        }

    def _source_audit_markdown(self, payload: Mapping[str, Any]) -> str:
        return f"""# 历年赛题来源与完整性审计

- 下载清单：{payload['manifest_entry_count']} 条
- 原始下载：{payload['original_file_count']} 个
- 独立解包档案：{payload['independent_archive_count']} 个
- 独立解包成员：{payload['independently_extracted_file_count']} 个
- 提供的解压镜像：{payload['extracted_mirror_file_count']} 个文件，{payload['extracted_mirror_empty_directory_count']} 个空目录
- SHA不一致：{len(payload['manifest_hash_mismatches'])}
- 清单缺失：{len(payload['manifest_missing_files'])}
- 解包失败：{len(payload['independent_archive_failures'])}
- 不可读：{payload['unreadable_file_count']}
- 损坏：{payload['damaged_file_count']}
- 排除非赛题材料/重复镜像：{payload['excluded_nonproblem_material_count']}

原始路径只以 `<external-corpus>` 别名记录；原始题面、附件和下载记录均保持只读。
"""


def _support_counts(problems: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    statuses = ("fully_supported", "partially_supported", "unsupported", "requires_domain_expert", "requires_new_plugin")
    return {status: sum(problem["overall_skill_support"] == status for problem in problems) for status in statuses}


def _join_warning(*values: str) -> str:
    return "; ".join(dict.fromkeys(value for value in values if value))


def _raise(error: Exception):
    raise error
