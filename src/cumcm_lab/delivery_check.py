"""Bind the paper QA decision and the packed files to the current project."""
from __future__ import annotations

from pathlib import Path

from .core.io import file_hash


def _normalize_contest(contest: str) -> str:
    norm = contest.strip().lower().replace("_", "-")
    if norm in {"mcm", "icm", "mcm-icm"}:
        return "mcm-icm"
    return norm or "apmcm"


def source_hashes(tex: Path | None, pdf: Path | None) -> dict[str, str]:
    if not tex:
        return {}
    from .paper_check import collect_tex_dependencies
    return {str(p): file_hash(p) for p in collect_tex_dependencies(tex, exclude={pdf} if pdf else set())}


def qa_problem(qa: dict, pdf: Path, tex: Path | None, contest: str) -> str | None:
    if qa.get("workflow") != "paper_qa" or qa.get("status") != "PASS":
        return "论文综合质检未通过或未完成，请查看 paper qa 的结果。"
    summary = qa.get("stage_summary") or {}
    if not isinstance(summary, dict) or summary.get("visual_audit") != "PASS":
        return "本次论文质检缺少通过的版面检查。"
    if qa.get("contest") and _normalize_contest(str(qa["contest"])) != _normalize_contest(contest):
        return "质检与打包的赛事不一致。"
    if not pdf.is_file() or qa.get("pdf_sha256") != file_hash(pdf):
        return "论文 PDF 与综合质检记录不一致。"
    if tex or qa.get("tex"):
        if not tex or not tex.is_file() or str(tex.resolve()) != qa.get("tex"):
            return "请对本次打包的 TeX 源文件执行完整质检。"
        if any(summary.get(key) != "PASS" for key in ("paper_check", "language_lint")):
            return "本次质检缺少通过的正文或语言检查。"
        if qa.get("tex_sha256") != source_hashes(tex, pdf):
            return "质检后论文源文件或引用内容已变化，请重新编译并质检。"
    return None
