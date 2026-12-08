"""Compare a reconstructed paper with the existing B-task Stage6 manuscript.

The existing paper is a reference, never a source to copy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .extract import load_b_task_index
from .io import sha256_file, write_json


def _shingles(text: str, n: int = 20) -> set[str]:
    compact = "".join(text.split())
    if len(compact) < n:
        return {compact} if compact else set()
    return {compact[i : i + n] for i in range(len(compact) - n + 1)}


def _jaccard(a: str, b: str, n: int = 20) -> float:
    left, right = _shingles(a, n), _shingles(b, n)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _copy_risk(score: float, identical: bool) -> str:
    if identical or score >= 0.40:
        return "HIGH"
    if score >= 0.20:
        return "MEDIUM"
    if score >= 0.08:
        return "LOW"
    return "NONE"


def _read_existing_text(path: Path) -> str:
    if not path.is_file():
        return ""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        try:
            from docx import Document

            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)
        except Exception:
            return ""
    if suffix in {".md", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace")
    return ""


def compare_with_existing(run_dir: Path, markdown: str) -> dict[str, Any]:
    run_dir = Path(run_dir)
    index = load_b_task_index()
    pack_path = run_dir / "inputs" / "project-pack.json"
    pack_existing = None
    if pack_path.is_file():
        pack = __import__("json").loads(pack_path.read_text(encoding="utf-8"))
        if pack.get("existing_paper"):
            pack_existing = Path(str(pack["existing_paper"]))
    existing = pack_existing or index.get("existing_paper_docx", Path())
    existing_pdf = index.get("existing_paper_pdf", Path()) if not pack_existing else pack_existing
    candidate = run_dir / "paper" / "candidate.md"
    result: dict[str, Any] = {
        "existing_docx": str(existing),
        "existing_docx_present": existing.is_file() if existing else False,
        "existing_docx_sha256": sha256_file(existing) if existing and existing.is_file() else None,
        "existing_pdf_present": existing_pdf.is_file() if existing_pdf else False,
        "candidate_sha256": sha256_file(candidate) if candidate.is_file() else None,
        "copied_existing_paper": False,
        "byte_identical_to_existing_docx": False,
        "shingle_jaccard": 0.0,
        "EXISTING_PAPER_COPY_RISK": "NONE",
        "scores": {},
        "notes": [],
    }
    if candidate.is_file() and existing and existing.is_file():
        result["byte_identical_to_existing_docx"] = sha256_file(candidate) == sha256_file(existing)
        if result["byte_identical_to_existing_docx"]:
            result["notes"].append("FAIL: candidate is byte-identical to existing DOCX")
            result["copied_existing_paper"] = True

    existing_text = _read_existing_text(existing) if existing else ""
    if existing_text and markdown:
        score = _jaccard(markdown, existing_text, 20)
        result["shingle_jaccard"] = round(score, 4)
        result["existing_chars"] = len(existing_text)
        result["candidate_chars"] = len(markdown)
    result["EXISTING_PAPER_COPY_RISK"] = _copy_risk(
        float(result.get("shingle_jaccard") or 0.0),
        bool(result["copied_existing_paper"]),
    )

    required = ["摘要", "问题重述", "假设", "符号", "模型建立", "求解", "结果", "结论", "参考文献"]
    present = [name for name in required if name in markdown]
    result["scores"]["section_coverage"] = len(present) / len(required)
    result["scores"]["abstract_has_digit"] = any(ch.isdigit() for ch in _section(markdown, "摘要"))
    result["scores"]["insight_preserved"] = "骨架" in markdown and "20 m" in markdown
    result["scores"]["no_formal_contest_claim"] = "正式竞赛成绩" not in _section(markdown, "摘要") or "不得" in markdown
    result["notes"].append(
        "Existing Stage6 paper is comparison-only; reconstruction must not copy it as section source."
    )
    write_json(run_dir / "reviews" / "existing-paper-compare.json", result)
    return result


def _section(markdown: str, heading: str) -> str:
    marker = heading
    start = markdown.find(marker)
    if start < 0:
        return ""
    return markdown[start : start + 800]
