from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .archives import ARCHIVE_SUFFIXES, extract_archive
from .storage import sha256_file, stable_id, utc_now


DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf"}
TABLE_EXTENSIONS = {".xls", ".xlsx", ".csv"}
IMAGE_EXTENSIONS = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
VIDEO_EXTENSIONS = {".avi", ".mov", ".mp4", ".mpeg", ".mpg"}


@dataclass
class InventoryItem:
    file_id: str
    year: str
    problem_code: str
    relative_path: str
    original_path: str
    file_name: str
    extension: str
    size_bytes: int
    sha256: str
    source_url: str
    document_type: str
    readable: bool
    extracted: bool
    parse_method: str
    parse_warning: str
    related_question: str
    attachment_role: str
    included_in_corpus: bool
    exclusion_reason: str
    source_root_id: str = "official_original_download"
    archive_chain: list[str] = field(default_factory=list)
    local_path: Path | None = field(default=None, repr=False)

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row.pop("local_path", None)
        return row


@dataclass
class SourceAudit:
    generated_at: str
    source_roots: dict[str, str]
    manifest_entry_count: int
    manifest_missing_files: list[dict[str, Any]]
    manifest_hash_mismatches: list[dict[str, Any]]
    manifest_size_mismatches: list[dict[str, Any]]
    failure_record_exists: bool
    download_report_declared_failures: int | None
    original_file_count: int
    extracted_mirror_file_count: int
    extracted_mirror_empty_directory_count: int
    independent_archive_count: int
    independent_archive_failures: list[dict[str, str]]
    independently_extracted_file_count: int
    zero_byte_files: list[str]
    duplicate_group_count: int
    official_2019_e_update_present: bool
    year_2024_placeholder_detected: bool
    year_2025_placeholder_detected: bool
    warnings: list[str]


class SourceScanner:
    def __init__(self, source_root: Path, cache_root: Path) -> None:
        self.source_root = source_root
        self.original_root = source_root / "原始下载"
        self.extracted_root = source_root / "解压后"
        self.records_root = source_root / "下载记录"
        self.cache_root = cache_root
        self.items: list[InventoryItem] = []
        self.archive_failures: list[dict[str, str]] = []
        self.archive_count = 0
        self.extracted_member_count = 0

    def scan(self) -> tuple[list[InventoryItem], SourceAudit, list[dict[str, Any]]]:
        manifest_path = self.records_root / "download-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        manifest_lookup = {(str(row["Year"]), row["FileName"]): row for row in manifest}
        missing: list[dict[str, Any]] = []
        hash_mismatches: list[dict[str, Any]] = []
        size_mismatches: list[dict[str, Any]] = []
        raw_files = [path for path in self.original_root.rglob("*") if path.is_file()]
        raw_files.sort(key=lambda path: (_year_rank(path.relative_to(self.original_root).parts[0]), path.as_posix()))
        actual_by_key: dict[tuple[str, str], Path] = {}
        for path in raw_files:
            relative = path.relative_to(self.original_root)
            year = relative.parts[0]
            actual_by_key[(year, path.name)] = path
        for key, row in manifest_lookup.items():
            path = actual_by_key.get(key)
            if path is None:
                missing.append({"year": key[0], "file_name": key[1]})
                continue
            digest = sha256_file(path).upper()
            if digest != str(row.get("SHA256", "")).upper():
                hash_mismatches.append({"year": key[0], "file_name": key[1], "actual": digest, "expected": row.get("SHA256")})
            if path.stat().st_size != int(row.get("SizeBytes", -1)):
                size_mismatches.append({"year": key[0], "file_name": key[1], "actual": path.stat().st_size, "expected": row.get("SizeBytes")})
        for path in raw_files:
            relative = path.relative_to(self.original_root)
            year = relative.parts[0]
            manifest_row = manifest_lookup.get((year, path.name), {})
            item = self._item(
                path,
                year,
                f"原始下载/{relative.as_posix()}",
                source_url=str(manifest_row.get("DownloadUrl", "")),
                extracted=False,
                source_root_id="official_original_download",
            )
            self.items.append(item)
            if path.suffix.lower() in ARCHIVE_SUFFIXES:
                self._walk_archive(path, year, item.relative_path, item.source_url, [item.relative_path])
        mirror_files = [path for path in self.extracted_root.rglob("*") if path.is_file()]
        independent_hashes = {item.sha256 for item in self.items if item.extracted}
        for path in sorted(mirror_files):
            relative = path.relative_to(self.extracted_root)
            year = relative.parts[0]
            item = self._item(
                path,
                year,
                f"解压后/{relative.as_posix()}",
                source_url="",
                extracted=True,
                source_root_id="provided_extracted_mirror",
            )
            if item.sha256 in independent_hashes:
                item.included_in_corpus = False
                item.exclusion_reason = "duplicate_extracted_mirror_copy"
            else:
                item.parse_warning = "not reproduced by independent archive extraction; retained as fallback"
            self.items.append(item)
        empty_directories = [
            path for path in self.extracted_root.rglob("*")
            if path.is_dir() and not any(path.iterdir())
        ]
        duplicate_groups = duplicate_file_groups(self.items)
        report_path = self.records_root / "下载报告.md"
        report_text = report_path.read_text(encoding="utf-8") if report_path.is_file() else ""
        declared_failures = None
        match = re.search(r"失败文件[：:]\s*(\d+)", report_text)
        if match:
            declared_failures = int(match.group(1))
        warnings: list[str] = []
        failure_record_exists = (self.records_root / "download-failures.json").is_file()
        if not failure_record_exists:
            warnings.append("download-failures.json is referenced by the task/report but absent")
        if "CUMCM历年赛题_1992-2025" in report_text and "CUMCM历年赛题和附件_1992-2025" not in report_text:
            warnings.append("download report embeds a different root directory name than the supplied corpus")
        audit = SourceAudit(
            generated_at=utc_now(),
            source_roots={
                "official_original_download": "<external-corpus>/原始下载",
                "provided_extracted_mirror": "<external-corpus>/解压后",
                "download_records": "<external-corpus>/下载记录",
                "independent_parse_cache": "<gitignored-work-cache>",
            },
            manifest_entry_count=len(manifest),
            manifest_missing_files=missing,
            manifest_hash_mismatches=hash_mismatches,
            manifest_size_mismatches=size_mismatches,
            failure_record_exists=failure_record_exists,
            download_report_declared_failures=declared_failures,
            original_file_count=len(raw_files),
            extracted_mirror_file_count=len(mirror_files),
            extracted_mirror_empty_directory_count=len(empty_directories),
            independent_archive_count=self.archive_count,
            independent_archive_failures=self.archive_failures,
            independently_extracted_file_count=self.extracted_member_count,
            zero_byte_files=[item.relative_path for item in self.items if item.size_bytes == 0],
            duplicate_group_count=len(duplicate_groups),
            official_2019_e_update_present=any(item.year == "2019" and "更新" in item.file_name for item in self.items),
            year_2024_placeholder_detected=self._placeholder("2024"),
            year_2025_placeholder_detected=self._placeholder("2025"),
            warnings=warnings,
        )
        return self.items, audit, duplicate_groups

    def _walk_archive(
        self,
        source: Path,
        year: str,
        parent_relative: str,
        source_url: str,
        chain: list[str],
    ) -> None:
        self.archive_count += 1
        try:
            result = extract_archive(source, self.cache_root)
        except Exception as exc:
            self.archive_failures.append(
                {"year": year, "archive": parent_relative, "error": f"{type(exc).__name__}: {exc}"}
            )
            return
        root = Path(result.extracted_root)
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            member = path.relative_to(root).as_posix()
            relative = f"{parent_relative}!/{member}"
            item = self._item(
                path,
                year,
                relative,
                source_url=source_url,
                extracted=True,
                source_root_id="independent_parse_cache",
                archive_chain=chain,
            )
            self.items.append(item)
            self.extracted_member_count += 1
            if path.suffix.lower() in ARCHIVE_SUFFIXES:
                self._walk_archive(path, year, relative, source_url, chain + [relative])

    def _item(
        self,
        path: Path,
        year: str,
        relative: str,
        source_url: str,
        extracted: bool,
        source_root_id: str,
        archive_chain: list[str] | None = None,
    ) -> InventoryItem:
        digest = sha256_file(path)
        suffix = path.suffix.lower()
        doc_type = document_type(suffix)
        code = infer_problem_code(relative)
        role = attachment_role(relative, doc_type)
        return InventoryItem(
            file_id=stable_id(year, relative, digest, prefix="FILE-"),
            year=year,
            problem_code=code,
            relative_path=relative,
            original_path=relative,
            file_name=path.name,
            extension=suffix,
            size_bytes=path.stat().st_size,
            sha256=digest,
            source_url=source_url,
            document_type=doc_type,
            readable=path.stat().st_size > 0,
            extracted=extracted,
            parse_method="pending",
            parse_warning="",
            related_question="",
            attachment_role=role,
            included_in_corpus=True,
            exclusion_reason="",
            source_root_id=source_root_id,
            archive_chain=archive_chain or [],
            local_path=path,
        )

    def _placeholder(self, year: str) -> bool:
        candidates = [item for item in self.items if item.year == year and item.source_root_id == "official_original_download"]
        return not candidates or all(item.size_bytes < 4096 for item in candidates)


def document_type(suffix: str) -> str:
    if suffix in ARCHIVE_SUFFIXES:
        return "archive"
    if suffix in {".pdf", ".doc", ".docx", ".rtf"}:
        return "problem_document_or_supporting_document"
    if suffix in TABLE_EXTENSIONS:
        return "tabular_attachment"
    if suffix == ".txt":
        return "text_document_or_data_attachment"
    if suffix in IMAGE_EXTENSIONS:
        return "image_attachment"
    if suffix in VIDEO_EXTENSIONS:
        return "video_attachment"
    return "other_attachment"


def infer_problem_code(relative_path: str) -> str:
    for probe in reversed(relative_path.replace("\\", "/").split("/")):
        normalized = Path(probe.rstrip("!")).stem.upper().replace(" ", "")
        patterns = (
            r"^([A-F])(?:题|\d{2,4}|[-_].*|$)",
            r"^(?:CUMCM[-_]?)?\d{2,4}[-_]?([A-F])(?:[-_].*|$)",
            r"^CUMCM[-_]?\d{2,4}([A-F])(?:[-_].*|$)",
        )
        for pattern in patterns:
            match = re.match(pattern, normalized)
            if match:
                return match.group(1)
    return ""


def attachment_role(relative_path: str, doc_type: str) -> str:
    normalized = relative_path.lower()
    if doc_type == "archive":
        return "source_package"
    if "format" in normalized:
        return "submission_format_template"
    if doc_type == "problem_document_or_supporting_document" and re.search(r"(?:^|[/!])(?:[a-f]题?|题目)[^/]*\.(pdf|docx?|rtf)$", normalized, re.I):
        return "problem_statement"
    if "附件" in relative_path or "data" in normalized or doc_type.endswith("attachment"):
        return "official_problem_attachment"
    return "candidate_problem_statement_or_supporting_material"


def duplicate_file_groups(items: Iterable[InventoryItem]) -> list[dict[str, Any]]:
    groups: dict[str, list[InventoryItem]] = defaultdict(list)
    for item in items:
        if item.size_bytes:
            groups[item.sha256].append(item)
    return [
        {
            "sha256": digest,
            "size_bytes": members[0].size_bytes,
            "file_ids": [item.file_id for item in members],
            "paths": [item.relative_path for item in members],
        }
        for digest, members in sorted(groups.items())
        if len(members) > 1
    ]


def extension_counts(items: Iterable[InventoryItem], included_only: bool = True) -> dict[str, int]:
    counts = Counter(
        item.extension or "<none>"
        for item in items
        if not included_only or item.included_in_corpus
    )
    return dict(sorted(counts.items()))


def _year_rank(value: str) -> int:
    if value == "1992-2000":
        return 10_000
    try:
        return 2025 - int(value)
    except ValueError:
        return 9_999
