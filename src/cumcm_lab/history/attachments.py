from __future__ import annotations

import csv
import datetime as dt
import math
import re
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from .documents import convert_office, read_text_bytes


TABULAR_SUFFIXES = {".xls", ".xlsx", ".csv"}
IMAGE_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
VIDEO_SUFFIXES = {".avi", ".mov", ".mp4", ".mpeg", ".mpg"}


@dataclass
class TableRows:
    name: str
    rows: Iterable[Sequence[Any]]
    source_encoding: str = "binary-workbook"
    delimiter: str = ""


def profile_attachment(path: Path, cache_root: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".xls":
        converted = convert_office(path, cache_root, "xlsx")
        profile = profile_workbook(converted)
        profile["parse_method"] = "libreoffice-xls-to-xlsx+openpyxl"
        profile["converted_from"] = path.name
        return profile
    if suffix == ".xlsx":
        return profile_workbook(path)
    if suffix == ".csv":
        return profile_delimited(path)
    if suffix == ".txt":
        return profile_text_or_delimited(path)
    if suffix in IMAGE_SUFFIXES:
        return profile_image(path)
    if suffix in VIDEO_SUFFIXES:
        return {
            "kind": "video",
            "parse_method": "filesystem-metadata",
            "format": suffix.lstrip("."),
            "size_bytes": path.stat().st_size,
            "requires_visual_review": True,
            "warnings": ["video frames were not transcribed or treated as text"],
        }
    return {
        "kind": "binary_attachment",
        "parse_method": "filesystem-metadata",
        "format": suffix.lstrip("."),
        "size_bytes": path.stat().st_size,
        "warnings": ["no format-specific structural parser"],
    }


def profile_workbook(path: Path) -> dict[str, Any]:
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - environment gate
        raise RuntimeError("openpyxl is required for workbook profiling") from exc
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets: list[dict[str, Any]] = []
    for sheet in workbook.worksheets:
        rows = TableRows(sheet.title, sheet.iter_rows(values_only=True))
        sheets.append(profile_rows(rows))
    workbook.close()
    return {
        "kind": "workbook",
        "parse_method": "openpyxl-read-only",
        "format": "xlsx",
        "sheet_count": len(sheets),
        "row_count": sum(item["row_count"] for item in sheets),
        "data_row_count": sum(item["data_row_count"] for item in sheets),
        "column_count": sum(item["column_count"] for item in sheets),
        "sheets": sheets,
        "warnings": [],
    }


def profile_delimited(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    text, encoding, warnings = read_text_bytes(data)
    delimiter = detect_delimiter(text)
    reader = csv.reader(text.splitlines(), delimiter=delimiter)
    table = profile_rows(TableRows(path.name, reader, encoding, delimiter))
    return {
        "kind": "delimited_table",
        "parse_method": "python-csv",
        "format": path.suffix.lower().lstrip("."),
        "encoding": encoding,
        "delimiter": delimiter,
        "sheet_count": 1,
        "row_count": table["row_count"],
        "data_row_count": table["data_row_count"],
        "column_count": table["column_count"],
        "sheets": [table],
        "warnings": warnings,
    }


def profile_text_or_delimited(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    text, encoding, warnings = read_text_bytes(data)
    delimiter = detect_delimiter(text)
    nonempty = [line for line in text.splitlines() if line.strip()]
    widths = [len(next(csv.reader([line], delimiter=delimiter))) for line in nonempty[:50]]
    if widths and max(widths) > 1 and Counter(widths).most_common(1)[0][1] >= max(2, len(widths) // 2):
        return profile_delimited(path)
    fixed_width = _looks_fixed_width(nonempty[:100])
    unusual = sum(ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\r\t") for ch in text)
    return {
        "kind": "text",
        "parse_method": "encoding-detection",
        "format": "txt",
        "encoding": encoding,
        "delimiter": "",
        "line_count": len(text.splitlines()),
        "nonempty_line_count": len(nonempty),
        "fixed_width": fixed_width,
        "abnormal_character_count": unusual,
        "sample_head": nonempty[:5],
        "sample_tail": nonempty[-5:],
        "warnings": warnings,
    }


def profile_image(path: Path) -> dict[str, Any]:
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - environment gate
        raise RuntimeError("Pillow is required for image profiling") from exc
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        width, height = image.size
        mode = image.mode
        image_format = image.format or path.suffix.lstrip(".").upper()
    lower_name = path.name.lower()
    cues = {
        "contains_coordinates": any(word in lower_name for word in ("坐标", "position", "location")),
        "contains_curve": any(word in lower_name for word in ("曲线", "curve", "graph")),
        "contains_map": any(word in lower_name for word in ("地图", "map")),
        "contains_flow": any(word in lower_name for word in ("流程", "flow")),
        "contains_table": any(word in lower_name for word in ("表", "table")),
    }
    return {
        "kind": "image",
        "parse_method": "pillow-metadata",
        "format": image_format,
        "width": width,
        "height": height,
        "color_mode": mode,
        "size_bytes": path.stat().st_size,
        "likely_visual_content": cues,
        "requires_visual_review": not any(cues.values()),
        "warnings": ["OCR was not used and never replaces the original image"],
    }


def detect_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:30])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
    except csv.Error:
        counts = {token: sample.count(token) for token in ("\t", ",", ";", "|")}
        best = max(counts, key=counts.get)
        return best if counts[best] else "\t"


def profile_rows(table: TableRows) -> dict[str, Any]:
    iterator = iter(table.rows)
    raw_header: Sequence[Any] = []
    for candidate in iterator:
        if any(not _empty(value) for value in candidate):
            raw_header = candidate
            break
    header = _headers(raw_header)
    column_count = len(header)
    observed_types: list[Counter[str]] = [Counter() for _ in range(column_count)]
    missing = [0 for _ in range(column_count)]
    numeric_min: list[float | None] = [None for _ in range(column_count)]
    numeric_max: list[float | None] = [None for _ in range(column_count)]
    distinct_samples: list[set[str]] = [set() for _ in range(column_count)]
    head: list[list[str]] = []
    tail: deque[list[str]] = deque(maxlen=5)
    row_hashes: Counter[tuple[str, ...]] = Counter()
    data_rows = 0
    for raw_row in iterator:
        row = list(raw_row)
        if not any(not _empty(value) for value in row):
            continue
        if len(row) > column_count:
            growth = len(row) - column_count
            header.extend(f"column_{index + 1}" for index in range(column_count, len(row)))
            observed_types.extend(Counter() for _ in range(growth))
            missing.extend(data_rows for _ in range(growth))
            numeric_min.extend(None for _ in range(growth))
            numeric_max.extend(None for _ in range(growth))
            distinct_samples.extend(set() for _ in range(growth))
            column_count = len(row)
        row.extend([None] * (column_count - len(row)))
        display = [_display(value) for value in row]
        if len(head) < 5:
            head.append(display)
        tail.append(display)
        row_hashes[tuple(display)] += 1
        for index, value in enumerate(row):
            if _empty(value):
                missing[index] += 1
                continue
            value_type = _type_name(value)
            observed_types[index][value_type] += 1
            if len(distinct_samples[index]) < 2000:
                distinct_samples[index].add(_display(value))
            numeric = _numeric(value)
            if numeric is not None and math.isfinite(numeric):
                numeric_min[index] = numeric if numeric_min[index] is None else min(numeric_min[index], numeric)
                numeric_max[index] = numeric if numeric_max[index] is None else max(numeric_max[index], numeric)
        data_rows += 1
    inferred = [counter.most_common(1)[0][0] if counter else "empty" for counter in observed_types]
    missing_total = sum(missing)
    denominator = max(1, data_rows * max(1, column_count))
    numeric_columns = [header[i] for i, kind in enumerate(inferred) if kind in {"integer", "number"}]
    category_columns = [
        header[i]
        for i, kind in enumerate(inferred)
        if kind == "string" and len(distinct_samples[i]) <= max(20, int(data_rows * 0.05))
    ]
    time_columns = [
        name for i, name in enumerate(header) if inferred[i] in {"date", "datetime"} or _time_name(name)
    ]
    id_columns = [name for name in header if re.search(r"(^|[_\s])(id|编号|序号|代码)($|[_\s])", name, re.I)]
    units = {name: unit for name in header if (unit := _unit(name))}
    schema = [
        {
            "name": header[index],
            "inferred_type": inferred[index],
            "missing_count": missing[index],
            "missing_ratio": missing[index] / max(1, data_rows),
            "min": numeric_min[index],
            "max": numeric_max[index],
            "distinct_sample_count": len(distinct_samples[index]),
        }
        for index in range(column_count)
    ]
    return {
        "sheet_name": table.name,
        "row_count": data_rows + (1 if raw_header else 0),
        "data_row_count": data_rows,
        "column_count": column_count,
        "column_names": header,
        "inferred_types": inferred,
        "missing_count": missing_total,
        "missing_ratio": missing_total / denominator,
        "duplicate_rows": sum(count - 1 for count in row_hashes.values() if count > 1),
        "time_columns": time_columns,
        "id_columns": id_columns,
        "category_columns": category_columns,
        "numeric_columns": numeric_columns,
        "units": units,
        "basic_ranges": {
            header[index]: {"min": numeric_min[index], "max": numeric_max[index]}
            for index in range(column_count)
            if numeric_min[index] is not None
        },
        "encoding": table.source_encoding,
        "delimiter": table.delimiter,
        "schema": schema,
        "sample_head": head,
        "sample_tail": list(tail),
    }


def _headers(values: Sequence[Any]) -> list[str]:
    headers: list[str] = []
    seen: Counter[str] = Counter()
    for index, value in enumerate(values):
        base = _display(value).strip() or f"column_{index + 1}"
        seen[base] += 1
        headers.append(base if seen[base] == 1 else f"{base}_{seen[base]}")
    return headers


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _display(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    return str(value)


def _type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, dt.datetime):
        return "datetime"
    if isinstance(value, dt.date):
        return "date"
    text = str(value).strip()
    try:
        int(text)
        return "integer"
    except ValueError:
        pass
    try:
        float(text)
        return "number"
    except ValueError:
        return "string"


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or isinstance(value, (dt.date, dt.datetime)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time_name(name: str) -> bool:
    return bool(re.search(r"日期|时间|年份|月份|date|time|year|month", name, re.I))


def _unit(name: str) -> str:
    match = re.search(r"[（(\[]\s*([^）)\]]{1,12})\s*[）)\]]", name)
    return match.group(1) if match else ""


def _looks_fixed_width(lines: Sequence[str]) -> bool:
    lengths = [len(line) for line in lines if line]
    return len(lengths) >= 3 and max(lengths) - min(lengths) <= 2
