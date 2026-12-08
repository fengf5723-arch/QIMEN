from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .storage import sha256_file


DOCUMENT_SUFFIXES = {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf"}


@dataclass
class ParsedDocument:
    parse_method: str
    text: str
    title_candidates: list[str] = field(default_factory=list)
    headings: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    figure_captions: list[str] = field(default_factory=list)
    attachment_references: list[str] = field(default_factory=list)
    page_map: list[dict[str, Any]] = field(default_factory=list)
    failed_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def read_text_bytes(data: bytes) -> tuple[str, str, list[str]]:
    warnings: list[str] = []
    for encoding in ("utf-8-sig", "utf-16", "gb18030", "gbk"):
        try:
            return data.decode(encoding), encoding, warnings
        except UnicodeDecodeError:
            continue
    warnings.append("text decoded with replacement characters")
    return data.decode("utf-8", errors="replace"), "utf-8-replacement", warnings


def parse_document(path: Path, cache_root: Path) -> ParsedDocument:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(path)
    if suffix == ".doc":
        converted = convert_office(path, cache_root, "docx")
        parsed = _parse_docx(converted)
        parsed.parse_method = "libreoffice-doc-to-docx+python-docx"
        return parsed
    if suffix == ".docx":
        return _parse_docx(path)
    if suffix in {".txt", ".md", ".rtf"}:
        text, encoding, warnings = read_text_bytes(path.read_bytes())
        return _from_text(text, f"text:{encoding}", warnings)
    raise ValueError(f"unsupported document type: {suffix}")


def find_soffice() -> Path | None:
    """Locate the LibreOffice ``soffice`` executable portably.

    Resolution order: ``CUMCM_SOFFICE`` environment variable, ``PATH``
    lookup, then the common Windows default install location.
    """
    env_path = os.environ.get("CUMCM_SOFFICE")
    if env_path:
        candidate = Path(env_path)
        if candidate.is_file():
            return candidate
    for name in ("soffice", "soffice.exe"):
        located = shutil.which(name)
        if located:
            return Path(located)
    windows_default = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
    if windows_default.is_file():
        return windows_default
    return None


def convert_office(path: Path, cache_root: Path, target: str) -> Path:
    digest = sha256_file(path)
    conversion_root = cache_root / "office" / digest / target
    conversion_root.mkdir(parents=True, exist_ok=True)
    existing = list(conversion_root.glob(f"*.{target}"))
    if existing:
        return existing[0]
    source_copy = conversion_root / f"source{path.suffix.lower()}"
    shutil.copy2(path, source_copy)
    soffice = find_soffice()
    if soffice is None:
        raise RuntimeError(
            "LibreOffice soffice is unavailable; set the CUMCM_SOFFICE "
            "environment variable or add soffice to PATH"
        )
    command = [
        str(soffice),
        "--headless",
        "--convert-to",
        target,
        "--outdir",
        str(conversion_root),
        str(source_copy),
    ]
    result = subprocess.run(command, capture_output=True, check=False, timeout=180)
    converted = [item for item in conversion_root.glob(f"*.{target}") if item != source_copy]
    if result.returncode or not converted:
        message = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"LibreOffice conversion failed: {message}")
    return converted[0]


def _parse_pdf(path: Path) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - environment gate
        raise RuntimeError("pypdf is required for PDF parsing") from exc
    reader = PdfReader(str(path), strict=False)
    page_map: list[dict[str, Any]] = []
    failed: list[int] = []
    texts: list[str] = []
    warnings: list[str] = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # preserve readable pages when one page fails
            text = ""
            failed.append(page_number)
            warnings.append(f"page {page_number}: {type(exc).__name__}: {exc}")
        start = sum(len(item) + 1 for item in texts)
        texts.append(text)
        page_map.append(
            {
                "page": page_number,
                "char_start": start,
                "char_end": start + len(text),
                "text_length": len(text),
            }
        )
    parsed = _from_text("\n".join(texts), "pypdf", warnings)
    parsed.page_map = page_map
    parsed.failed_pages = failed
    if not parsed.text.strip():
        parsed.warnings.append("PDF contains no extractable text; OCR not substituted")
    return parsed


def _parse_docx(path: Path) -> ParsedDocument:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - environment gate
        raise RuntimeError("python-docx is required for Word parsing") from exc
    document = Document(str(path))
    paragraphs: list[str] = []
    headings: list[dict[str, Any]] = []
    for index, paragraph in enumerate(document.paragraphs):
        text = paragraph.text.strip()
        if not text:
            continue
        paragraphs.append(text)
        style_name = getattr(paragraph.style, "name", "") or ""
        if style_name.lower().startswith("heading") or _looks_like_heading(text):
            headings.append({"text": text, "paragraph": index, "style": style_name})
    tables: list[dict[str, Any]] = []
    table_texts: list[str] = []
    for index, table in enumerate(document.tables):
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        tables.append(
            {
                "table_index": index,
                "row_count": len(rows),
                "column_count": max((len(row) for row in rows), default=0),
                "sample": rows[:3],
            }
        )
        table_texts.extend(" | ".join(row) for row in rows if any(row))
    text = "\n".join(paragraphs + table_texts)
    parsed = _from_text(text, "python-docx", [])
    parsed.headings = headings or parsed.headings
    parsed.tables = tables
    image_count = len(document.inline_shapes)
    if image_count:
        parsed.warnings.append(f"Word contains {image_count} inline image(s); image pixels not OCRed")
    return parsed


def _from_text(text: str, method: str, warnings: list[str]) -> ParsedDocument:
    normalized = re.sub(r"\r\n?", "\n", text).replace("\x00", "")
    lines = [re.sub(r"\s+", " ", line).strip() for line in normalized.splitlines()]
    lines = [line for line in lines if line]
    headings = [
        {"text": line, "line": index + 1}
        for index, line in enumerate(lines)
        if _looks_like_heading(line)
    ]
    titles = [line for line in lines[:20] if 2 <= len(line) <= 80][:5]
    figures = [
        line
        for line in lines
        if re.match(r"^(图|Figure|Fig\.)\s*\d+", line, flags=re.IGNORECASE)
    ]
    references: list[str] = []
    for line in lines:
        if "附件" in line or re.search(r"\.(xlsx?|csv|txt|bmp|jpg|png|mp4)\b", line, re.I):
            references.append(line[:300])
    return ParsedDocument(
        parse_method=method,
        text="\n".join(lines),
        title_candidates=titles,
        headings=headings,
        figure_captions=figures,
        attachment_references=list(dict.fromkeys(references))[:100],
        warnings=warnings,
    )


def _looks_like_heading(text: str) -> bool:
    if len(text) > 100:
        return False
    return bool(
        re.match(
            r"^(\d{4}年.*(题|竞赛)|[A-FＡ-Ｆ]\s*题|问题\s*[一二三四五六七八九十\d]+|"
            r"[一二三四五六七八九十]+[、.]|\d+[、.]|附录|附件)",
            text,
            flags=re.IGNORECASE,
        )
    )
