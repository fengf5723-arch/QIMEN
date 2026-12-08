from __future__ import annotations

import os
import shutil
import stat
import subprocess
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from .storage import sha256_file, write_json


ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z"}
MAX_MEMBERS = 10_000
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_COMPRESSION_RATIO = 1_000
TAR_TIMEOUT_SECONDS = 60
MAX_LISTING_BYTES = 8 * 1024 * 1024


def _limit(value, maximum, kind):
    if value > maximum:
        raise ValueError(f"ARCHIVE_RESOURCE_LIMIT:{kind}:{value}>{maximum}")


def _copy_bounded(reader, writer, total, compressed_size):
    written = 0
    while True:
        chunk = reader.read(min(64 * 1024, MAX_MEMBER_BYTES - written + 1,
                                MAX_TOTAL_BYTES - total + 1))
        if not chunk:
            return total
        written += len(chunk)
        total += len(chunk)
        _limit(written, MAX_MEMBER_BYTES, "member_bytes")
        _limit(total, MAX_TOTAL_BYTES, "total_bytes")
        _limit(written / max(1, compressed_size), MAX_COMPRESSION_RATIO, "compression_ratio")
        writer.write(chunk)



@dataclass(frozen=True)
class ArchiveMember:
    name: str
    size_bytes: int | None
    is_directory: bool


@dataclass
class ArchiveResult:
    archive_sha256: str
    format: str
    member_count: int
    members: list[ArchiveMember]
    extracted_root: str
    readable: bool
    warnings: list[str]

    def as_json(self) -> dict:
        payload = asdict(self)
        return payload


def _safe_member(name: str) -> bool:
    normalized = name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if not normalized or normalized.startswith(("/", "\\")):
        return False
    if len(normalized) >= 2 and normalized[1] == ":":
        return False
    return not any(part in {"", ".", ".."} for part in pure.parts)


def _decode_output(data: bytes) -> str:
    for encoding in ("utf-8", "gb18030", "cp936"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _verify_extracted_tree(root: Path) -> None:
    root_resolved = root.resolve()
    for path in root.rglob("*"):
        resolved = path.resolve()
        if os.path.commonpath([root_resolved, resolved]) != str(root_resolved):
            raise ValueError(f"archive member escaped extraction root: {path}")
        if path.is_symlink():
            raise ValueError(f"archive links are not accepted: {path}")


def extract_archive(source: Path, cache_root: Path) -> ArchiveResult:
    suffix = source.suffix.lower()
    if suffix not in ARCHIVE_SUFFIXES:
        raise ValueError(f"unsupported archive format: {suffix}")
    digest = sha256_file(source)
    archive_root = cache_root / "archives" / digest
    extract_root = archive_root / "files"
    metadata_path = archive_root / "archive.json"
    completed_marker = archive_root / ".complete"
    if (completed_marker.is_file() and metadata_path.is_file()
            and completed_marker.read_text(encoding="ascii").strip() == digest + ":bounded-v1"):
        import json

        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        payload["members"] = [ArchiveMember(**item) for item in payload["members"]]
        return ArchiveResult(**payload)
    if archive_root.exists():
        shutil.rmtree(archive_root)
    extract_root.mkdir(parents=True)
    try:
        if suffix == ".zip":
            result = _extract_zip(source, digest, extract_root)
        else:
            result = _extract_with_bsdtar(source, digest, suffix, archive_root, extract_root)
        _verify_extracted_tree(extract_root)
        write_json(metadata_path, result.as_json())
        completed_marker.write_text(digest + ":bounded-v1\n", encoding="ascii")
    except Exception:
        if archive_root.resolve().is_relative_to((cache_root / "archives").resolve()):
            shutil.rmtree(archive_root)
        raise
    return result


def _extract_zip(source: Path, digest: str, extract_root: Path) -> ArchiveResult:
    members: list[ArchiveMember] = []
    with zipfile.ZipFile(source) as archive:
        entries = archive.infolist()
        _limit(len(entries), MAX_MEMBERS, "member_count")
        _limit(sum(info.file_size for info in entries), MAX_TOTAL_BYTES, "total_bytes")
        for info in entries:
            _limit(info.file_size, MAX_MEMBER_BYTES, "member_bytes")
            _limit(info.file_size / max(1, info.compress_size), MAX_COMPRESSION_RATIO, "compression_ratio")
            if not _safe_member(info.filename.rstrip("/")):
                raise ValueError(f"unsafe archive member: {info.filename}")
            unix_mode = info.external_attr >> 16
            if unix_mode and stat.S_ISLNK(unix_mode):
                raise ValueError(f"archive links are not accepted: {info.filename}")
            members.append(ArchiveMember(info.filename, info.file_size, info.is_dir()))
        total = 0
        for info in entries:
            destination = extract_root / PurePosixPath(info.filename)
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as reader, destination.open("wb") as writer:
                # Reading to EOF performs ZipExtFile CRC verification within this budget.
                total = _copy_bounded(reader, writer, total, info.compress_size)
    return ArchiveResult(
        archive_sha256=digest,
        format="zip",
        member_count=sum(not item.is_directory for item in members),
        members=members,
        extracted_root=str(extract_root),
        readable=True,
        warnings=[],
    )


def _tar_read(command, limit, writer=None):
    """Bound both elapsed time and stdout bytes, including metadata listings."""
    import time
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    executor = ThreadPoolExecutor(max_workers=1)
    deadline = time.monotonic() + TAR_TIMEOUT_SECONDS
    chunks = []
    size = 0
    try:
        while True:
            pending = executor.submit(process.stdout.read, min(64 * 1024, limit - size + 1))
            try:
                chunk = pending.result(timeout=max(0.001, deadline - time.monotonic()))
            except TimeoutError as exc:
                raise ValueError("ARCHIVE_RESOURCE_LIMIT:tar_timeout") from exc
            if not chunk:
                break
            size += len(chunk)
            _limit(size, limit, "tar_output_bytes")
            if writer is None:
                chunks.append(chunk)
            else:
                writer.write(chunk)
        try:
            code = process.wait(timeout=max(0.001, deadline - time.monotonic()))
        except subprocess.TimeoutExpired as exc:
            raise ValueError("ARCHIVE_RESOURCE_LIMIT:tar_timeout") from exc
        if code:
            raise RuntimeError(f"archive tar read failed: exit_code={code}")
        return b"".join(chunks) if writer is None else size
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        executor.shutdown(wait=True)
        process.stdout.close()


def _extract_with_bsdtar(source, digest, suffix, archive_root, extract_root) -> ArchiveResult:
    import re
    tar = shutil.which("tar") or shutil.which("bsdtar")
    if not tar:
        raise RuntimeError("7-Zip and bsdtar are unavailable")
    ascii_source = archive_root / f"source{suffix}"
    shutil.copy2(source, ascii_source)
    names = _decode_output(_tar_read([tar, "-tf", str(ascii_source)], MAX_LISTING_BYTES)).splitlines()
    details = _decode_output(_tar_read([tar, "-tvf", str(ascii_source)], MAX_LISTING_BYTES)).splitlines()
    _limit(len(names), MAX_MEMBERS, "member_count")
    if len(names) != len(details):
        raise ValueError("archive metadata could not be bounded")
    members = []
    for name, detail in zip(names, details):
        if not _safe_member(name.rstrip("/")):
            raise ValueError(f"unsafe archive member: {name}")
        if detail[:1] not in {"-", "d"}:
            raise ValueError(f"archive links or special files are not accepted: {name}")
        size = re.match(r"^\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s+", detail)
        if not size:
            raise ValueError("archive declared size unavailable: " + name)
        declared = int(size[1])
        _limit(declared, MAX_MEMBER_BYTES, "member_bytes")
        members.append(ArchiveMember(name, declared, detail.startswith("d")))
    declared_total = sum(item.size_bytes for item in members)
    _limit(declared_total, MAX_TOTAL_BYTES, "total_bytes")
    _limit(declared_total / max(1, source.stat().st_size), MAX_COMPRESSION_RATIO, "compression_ratio")
    total = 0
    for member in members:
        destination = extract_root / PurePosixPath(member.name)
        if member.is_directory:
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        limit = min(MAX_MEMBER_BYTES, MAX_TOTAL_BYTES - total,
                    max(1, source.stat().st_size) * MAX_COMPRESSION_RATIO - total)
        with destination.open("wb") as writer:
            escaped_name = re.sub(r"([\[\]*?\\])", r"\\\1", member.name)
            total += _tar_read([tar, "-xOf", str(ascii_source), "--", escaped_name], limit, writer)
    return ArchiveResult(digest, suffix.lstrip("."), sum(not m.is_directory for m in members),
                         members, str(extract_root), True, [])
