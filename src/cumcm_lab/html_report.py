"""Unified QIMEN HTML audit dashboard builder and ``qimen report`` CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .core.io import file_hash, utc_now
from .experiments.sidecar_manifest import collect_sidecar_manifest
from .figures.audit import audit_figures_dir
from .paper_visual_audit import DEFAULT_MIN_MARGIN_MM, audit_pdf_visual
from .report_renderer import render_html_report, write_html_report


def _load_json_if_file(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def _load_explicit_json(path: Path, label: str) -> dict[str, Any]:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Explicit {label} file not found: {resolved}")
    try:
        obj = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Explicit {label} file is unreadable or invalid JSON ({resolved}): {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Explicit {label} JSON must be an object: {resolved}")
    return obj


def _discover_latest_visual_report(project: Path) -> Path | None:
    project_root = project.resolve()
    candidates: list[Path] = []
    for base in (project_root / "outputs", project_root / "paper"):
        if not base.is_dir():
            continue
        for match in base.glob("*/visual-audit-report.json"):
            if match.parent.name.lower() in {"history", "delivery"}:
                continue
            resolved = match.resolve()
            if resolved.is_file() and resolved.is_relative_to(project_root) and resolved not in candidates:
                candidates.append(resolved)
    for match in project_root.glob("*-visual-audit/visual-audit-report.json"):
        resolved = match.resolve()
        if resolved.is_file() and resolved.is_relative_to(project_root) and resolved not in candidates:
            candidates.append(resolved)
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item.stat().st_mtime, item.as_posix()), reverse=True)
    return candidates[0]


def _discover_pdf(project: Path) -> Path | None:
    project_root = project.resolve()
    candidates: list[Path] = []
    for base in (project_root / "paper", project_root / "outputs"):
        if not base.is_dir():
            continue
        for pdf in base.rglob("*.pdf"):
            try:
                resolved = pdf.resolve()
            except OSError:
                continue
            if not resolved.is_file() or not resolved.is_relative_to(project_root):
                continue
            low_parts = {p.lower() for p in resolved.relative_to(project_root).parts[:-1]}
            if low_parts & {"figures", "figure", "history", "delivery", "visual-audit"}:
                continue
            if any(part.endswith("-visual-audit") for part in low_parts):
                continue
            stem_low = resolved.stem.lower()
            if stem_low.endswith("ai") or "control" in stem_low or stem_low.startswith("fig"):
                continue
            candidates.append(resolved)
    if not candidates:
        for pdf in project_root.glob("*.pdf"):
            try:
                resolved = pdf.resolve()
            except OSError:
                continue
            if not resolved.is_file() or not resolved.is_relative_to(project_root):
                continue
            stem_low = resolved.stem.lower()
            if stem_low.endswith("ai") or "control" in stem_low or stem_low.startswith("fig"):
                continue
            candidates.append(resolved)
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item.stat().st_mtime, item.as_posix()), reverse=True)
    return candidates[0]


def _discover_figures_dir(project: Path) -> Path | None:
    for rel in ("figures", "outputs/figures", "paper/figures"):
        cand = project / rel
        if cand.is_dir():
            return cand
    return None


_UNVERIFIED_QUESTION_STATUSES: frozenset[str] = frozenset(
    {
        "not_run",
        "pending",
        "planned",
        "designed_not_run",
        "skipped",
        "failed",
        "infeasible",
        "unbounded",
        "error",
        "rejected",
        "cancelled",
        "unverified",
        "unsupported",
        "unvalidated",
        "draft",
        "incomplete",
    }
)
_VERIFIED_QUESTION_STATUSES: frozenset[str] = frozenset(
    {"validated", "completed", "verified", "passed", "pass"}
)


def _is_verified_question_record(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    for key in ("status", "validation_status", "verification_status"):
        raw = str(record.get(key) or "").strip().lower()
        if raw in _UNVERIFIED_QUESTION_STATUSES:
            return False
    raw_status = str(record.get("status") or "").strip().lower()
    if raw_status in _VERIFIED_QUESTION_STATUSES:
        return True
    selected_model = record.get("selected_model")
    if isinstance(selected_model, str) and selected_model.strip():
        return True
    for field in ("metrics", "key_results"):
        val = record.get(field)
        if isinstance(val, (dict, list)) and bool(val):
            return True
    return False


def _has_verified_question_records(manifest_obj: dict[str, Any] | None) -> bool:
    if not isinstance(manifest_obj, dict):
        return False
    questions = manifest_obj.get("questions")
    if not isinstance(questions, dict) or not questions:
        return False
    return any(_is_verified_question_record(q) for q in questions.values())


def build_audit_dashboard_data(
    project: Path,
    *,
    pdf: Path | None = None,
    visual_report_path: Path | None = None,
    manifest_path: Path | None = None,
    delivery_manifest_path: Path | None = None,
    figure_audit_path: Path | None = None,
    paper_check_path: Path | None = None,
    run_checks: bool = False,
    strict: bool = False,
    dpi: int = 120,
    min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    visual_data_override: dict[str, Any] | None = None,
    paper_check_override: dict[str, Any] | None = None,
    language_lint_override: dict[str, Any] | None = None,
    allow_disk_fallback: bool = True,
) -> dict[str, Any]:
    """Collect (or run) QIMEN audit evidence and assemble a unified dashboard payload."""
    project_root = Path(project).resolve()
    if not project_root.is_dir():
        raise FileNotFoundError(f"Project directory does not exist: {project_root}")

    resolved_pdf: Path | None = None
    if pdf is not None:
        cand_pdf = Path(pdf)
        resolved_pdf = cand_pdf.resolve() if cand_pdf.is_absolute() else (project_root / cand_pdf).resolve()
        if not resolved_pdf.is_file():
            raise FileNotFoundError(f"PDF file not found: {resolved_pdf}")

    visual_data: dict[str, Any] | None = None
    if visual_data_override is not None:
        visual_data = dict(visual_data_override)
    elif visual_report_path is not None:
        visual_data = _load_explicit_json(visual_report_path, "visual_report")
    elif run_checks or (resolved_pdf is not None and allow_disk_fallback):
        target_pdf = resolved_pdf or _discover_pdf(project_root)
        if target_pdf is not None:
            resolved_pdf = target_pdf
            visual_data = audit_pdf_visual(
                target_pdf,
                project_root / "outputs" / "visual-audit",
                dpi=dpi,
                min_margin_mm=min_margin_mm,
                strict=strict,
            )
    elif allow_disk_fallback:
        found_visual = _discover_latest_visual_report(project_root)
        visual_data = _load_json_if_file(found_visual)

    if resolved_pdf is None and isinstance(visual_data, dict) and visual_data.get("pdf_path"):
        resolved_pdf = Path(str(visual_data["pdf_path"]))

    # Sidecar results manifest + live SHA-256 verification when present
    m_path: Path | None = None
    if manifest_path is not None:
        m_path = Path(manifest_path).resolve()
        manifest_obj = _load_explicit_json(m_path, "manifest")
    elif allow_disk_fallback:
        m_path = project_root / "outputs" / "results-manifest.json"
        manifest_obj = _load_json_if_file(m_path)
    else:
        manifest_obj = None
    sidecar_summary: dict[str, Any] = {
        "present": False,
        "verified": None,
        "tables": [],
        "figures": [],
        "scripts": [],
        "drifted": [],
        "missing": [],
        "added": [],
    }
    sidecar_findings: list[dict[str, Any]] = []
    if isinstance(manifest_obj, dict) and isinstance(manifest_obj.get("sidecar_artifacts"), dict):
        sc_obj = manifest_obj["sidecar_artifacts"]
        sidecar_summary["collected_at"] = sc_obj.get("collected_at")
        sidecar_summary["tables"] = list(sc_obj.get("tables") or ())
        sidecar_summary["figures"] = list(sc_obj.get("figures") or ())
        sidecar_summary["scripts"] = list(sc_obj.get("scripts") or ())
        try:
            ver = collect_sidecar_manifest(project_root, output=m_path, verify=True)
            sidecar_summary["verified"] = bool(ver.get("verified"))
            sidecar_summary["present"] = ver.get("error_code") != "EMPTY_SIDECAR_MANIFEST"
            if not sidecar_summary["present"]:
                sidecar_findings.append({
                    "source": "sidecar", "code": "EMPTY_SIDECAR_MANIFEST",
                    "severity": "warning", "page": None,
                    "message": "冻结清单没有可核验的表格、图件或脚本，不能作为交卷依据。",
                })
            sidecar_summary["drifted"] = list(ver.get("drifted") or ())
            sidecar_summary["missing"] = list(ver.get("missing") or ())
            sidecar_summary["added"] = list(ver.get("added") or ())
            for rel in sidecar_summary["drifted"]:
                sidecar_findings.append({
                    "source": "sidecar",
                    "code": "SIDECAR_ARTIFACT_DRIFT",
                    "severity": "error",
                    "page": None,
                    "message": f"冻结产物哈希漂移（已被修改）：{rel}",
                })
            for rel in sidecar_summary["missing"]:
                sidecar_findings.append({
                    "source": "sidecar",
                    "code": "SIDECAR_ARTIFACT_MISSING",
                    "severity": "error",
                    "page": None,
                    "message": f"冻结产物缺失：{rel}",
                })
            for rel in sidecar_summary["added"]:
                sidecar_findings.append({
                    "source": "sidecar",
                    "code": "SIDECAR_ARTIFACT_ADDED",
                    "severity": "error",
                    "page": None,
                    "message": f"冻结后新增未登记产物：{rel}",
                })
        except Exception as exc:
            sidecar_findings.append({
                "source": "sidecar",
                "code": "SIDECAR_VERIFICATION_ERROR",
                "severity": "error",
                "page": None,
                "message": f"账本校验失败：{exc}",
            })
        for table in sidecar_summary["tables"]:
            if not isinstance(table, dict):
                continue
            t_path = str(table.get("path") or "<table?>")
            if table.get("parse_error"):
                sidecar_findings.append({
                    "source": "sidecar",
                    "code": "SIDECAR_TABLE_QUALITY_WARNING",
                    "severity": "warning",
                    "page": None,
                    "message": f"{t_path}: 解析失败: {table['parse_error']}",
                })
            for msg in table.get("data_quality_warnings") or ():
                sidecar_findings.append({
                    "source": "sidecar",
                    "code": "SIDECAR_TABLE_QUALITY_WARNING",
                    "severity": "warning",
                    "page": None,
                    "message": f"{t_path}: {msg}",
                })

    has_sidecar_error = bool(
        sidecar_summary["drifted"]
        or sidecar_summary["missing"]
        or sidecar_summary["added"]
        or any(f.get("severity") == "error" for f in sidecar_findings)
        or (sidecar_summary["present"] and sidecar_summary["verified"] is not True)
    )
    has_verified_questions = _has_verified_question_records(manifest_obj)
    content_verified = bool(
        isinstance(manifest_obj, dict)
        and not has_sidecar_error
        and (
            (sidecar_summary["present"] is True and sidecar_summary["verified"] is True)
            or has_verified_questions
        )
    )

    # Figure directory audit: re-run fresh when run_checks=True instead of serving stale JSON cache
    fig_audit_data: dict[str, Any] | None = None
    if figure_audit_path is not None:
        fig_audit_data = _load_explicit_json(figure_audit_path, "figure_audit")
    elif run_checks:
        fig_dir = _discover_figures_dir(project_root)
        if fig_dir is not None:
            fig_audit_data = audit_figures_dir(fig_dir)
    elif allow_disk_fallback:
        fig_audit_data = _load_json_if_file(project_root / "outputs" / "figure-audit.json")

    # Delivery manifest & optional paper_check report
    delivery_data = (
        _load_explicit_json(delivery_manifest_path, "delivery_manifest")
        if delivery_manifest_path is not None
        else (
            _load_json_if_file(project_root / "outputs" / "delivery" / "delivery-manifest.json")
            if allow_disk_fallback
            else None
        )
    )
    paper_check_data = (
        dict(paper_check_override)
        if paper_check_override is not None
        else (
            _load_explicit_json(paper_check_path, "paper_check")
            if paper_check_path is not None
            else (
                _load_json_if_file(project_root / "outputs" / "paper-check.json")
                if allow_disk_fallback
                else None
            )
        )
    )
    language_lint_data = dict(language_lint_override) if language_lint_override is not None else None

    qa_data = _load_json_if_file(project_root / "outputs/paper-qa.json") if allow_disk_fallback else None
    if qa_data:
        stages = qa_data.get("stages") or {}
        if isinstance(stages, dict):
            if not paper_check_data and isinstance(stages.get("paper_check"), dict):
                paper_check_data = stages["paper_check"]
            if not language_lint_data and isinstance(stages.get("language_lint"), dict):
                language_lint_data = stages["language_lint"]
            qa_va = stages.get("visual_audit")
            if (
                visual_data is None
                and isinstance(qa_va, dict)
                and str(qa_va.get("status") or "").strip().lower() != "skipped"
            ):
                visual_data = qa_va
                if resolved_pdf is None and visual_data.get("pdf_path"):
                    resolved_pdf = Path(str(visual_data["pdf_path"]))
    evidence_sources: list[str] = []
    if visual_data is not None:
        evidence_sources.append("visual-audit")
    if sidecar_summary["present"]:
        evidence_sources.append("sidecar")
    elif has_verified_questions:
        evidence_sources.append("results-manifest")
    if fig_audit_data is not None:
        evidence_sources.append("figure-audit")
    if delivery_data is not None:
        evidence_sources.append("delivery")
    if paper_check_data is not None:
        evidence_sources.append("paper-check")
    if language_lint_data is not None:
        evidence_sources.append("language-lint")

    # Merge findings with clear source tags, preserving failed sub-report verdicts
    findings: list[dict[str, Any]] = []
    source_failed = False
    has_delivery_problems = False
    if qa_data and qa_data.get("status") != "PASS":
        findings.append({"source": "paper-qa", "code": "PAPER_QA_FAILED", "severity": "error",
                         "page": None, "message": "最新一次论文综合质检未通过或未完成。"})
    if allow_disk_fallback and delivery_data and delivery_data.get("status") == "PASS":
        from .delivery_pack import delivery_problems
        try:
            problems = delivery_problems(project_root, delivery_data, qa_data)
        except (OSError, TypeError, ValueError) as exc:
            problems = [("DELIVERY_INVALID", f"无法核验交付文件 {exc}")]
        has_delivery_problems = bool(problems)
        for code, message in problems:
            findings.append({"source": "delivery", "code": code, "severity": "error",
                             "page": None, "message": message})

    def _is_failed_status(report_obj: dict[str, Any] | None) -> bool:
        if not isinstance(report_obj, dict):
            return False
        raw_st = str(report_obj.get("status") or "").strip().upper()
        return raw_st in {"FAIL", "FAILED"}

    if isinstance(visual_data, dict):
        before = len(findings)
        for item in visual_data.get("findings") or ():
            if isinstance(item, dict):
                findings.append({
                    "source": "visual-audit",
                    "code": item.get("code", "VISUAL_ISSUE"),
                    "severity": item.get("severity", "warning"),
                    "page": item.get("page"),
                    "message": item.get("message", ""),
                })
        if _is_failed_status(visual_data):
            source_failed = True
            if not any(f.get("severity") == "error" for f in findings[before:]):
                findings.append({
                    "source": "visual-audit",
                    "code": "VISUAL_AUDIT_FAILED",
                    "severity": "error",
                    "page": None,
                    "message": "Visual audit report recorded status=FAIL.",
                })
    findings.extend(sidecar_findings)
    if isinstance(fig_audit_data, dict):
        before = len(findings)
        for item in fig_audit_data.get("findings") or ():
            if isinstance(item, dict):
                path_prefix = f"{item['path']}: " if item.get("path") else ""
                findings.append({
                    "source": "figure-audit",
                    "code": item.get("code", "FIGURE_ISSUE"),
                    "severity": item.get("severity", "warning"),
                    "page": None,
                    "message": f"{path_prefix}{item.get('message', '')}",
                })
        if _is_failed_status(fig_audit_data):
            source_failed = True
            if not any(f.get("severity") == "error" for f in findings[before:]):
                findings.append({
                    "source": "figure-audit",
                    "code": "FIGURE_AUDIT_FAILED",
                    "severity": "error",
                    "page": None,
                    "message": "Figure audit report recorded status=FAIL.",
                })
    if isinstance(delivery_data, dict):
        before = len(findings)
        for item in delivery_data.get("findings") or ():
            if isinstance(item, dict):
                findings.append({
                    "source": "delivery",
                    "code": item.get("code", "DELIVERY_ISSUE"),
                    "severity": item.get("severity", "warning"),
                    "page": None,
                    "message": item.get("message", ""),
                })
        if _is_failed_status(delivery_data):
            source_failed = True
            if not any(f.get("severity") == "error" for f in findings[before:]):
                findings.append({
                    "source": "delivery",
                    "code": "DELIVERY_PACK_FAILED",
                    "severity": "error",
                    "page": None,
                    "message": "Delivery manifest recorded status=FAIL.",
                })
    if isinstance(paper_check_data, dict):
        before = len(findings)
        for check in paper_check_data.get("checks") or ():
            if isinstance(check, dict) and str(check.get("status") or "").lower() in {"failed", "fail"}:
                for err in check.get("errors") or ():
                    findings.append({
                        "source": "paper-check",
                        "code": str(check.get("name") or "PAPER_CHECK"),
                        "severity": "error",
                        "page": None,
                        "message": str(err),
                    })
        for err in paper_check_data.get("errors") or ():
            findings.append({
                "source": "paper-check",
                "code": "PAPER_CHECK_ERROR",
                "severity": "error",
                "page": None,
                "message": str(err),
            })
        for warn in paper_check_data.get("warnings") or ():
            findings.append({
                "source": "paper-check",
                "code": "PAPER_CHECK_WARNING",
                "severity": "warning",
                "page": None,
                "message": str(warn),
            })
        if _is_failed_status(paper_check_data):
            source_failed = True
            if not any(f.get("severity") == "error" for f in findings[before:]):
                findings.append({
                    "source": "paper-check",
                    "code": "PAPER_CHECK_FAILED",
                    "severity": "error",
                    "page": None,
                    "message": "Paper check report recorded status=FAIL (e.g., strict warning gate).",
                })
    if isinstance(language_lint_data, dict):
        before = len(findings)
        for item in language_lint_data.get("findings") or language_lint_data.get("issues") or ():
            if isinstance(item, dict):
                sev = str(item.get("severity") or "warning").lower()
                findings.append({
                    "source": "language-lint",
                    "code": str(item.get("code") or item.get("rule_id") or "LANGUAGE_LINT"),
                    "severity": "error" if sev in {"error", "fail", "high"} else "warning",
                    "page": None,
                    "message": str(item.get("message") or item.get("detail") or item),
                })
            elif item:
                findings.append({
                    "source": "language-lint",
                    "code": "LANGUAGE_LINT",
                    "severity": "warning",
                    "page": None,
                    "message": str(item),
                })
        if _is_failed_status(language_lint_data):
            source_failed = True
            if not any(f.get("severity") == "error" for f in findings[before:]):
                findings.append({
                    "source": "language-lint",
                    "code": "LANGUAGE_LINT_FAILED",
                    "severity": "error",
                    "page": None,
                    "message": "Language lint stage recorded status=FAIL.",
                })

    if not evidence_sources:
        findings.append({
            "source": "report",
            "code": "NO_AUDIT_EVIDENCE",
            "severity": "error" if strict else "warning",
            "page": None,
            "message": "未检测到任何 QIMEN 审查或数据冻结证据，不能判定可交卷；请先运行检查或附加 --run。",
        })

    # Only a project report can certify delivery. Standalone QA keeps its own result.
    files_verified = False
    if allow_disk_fallback and evidence_sources:
        paper = next((d for d in (delivery_data or {}).get("deliverables", [])
                      if isinstance(d, dict) and d.get("role") == "paper_pdf"), {})
        visual = visual_data or {}
        expected = visual.get("pdf_sha256")
        packed_raw = str(paper.get("path") or "")
        packed = Path(packed_raw) if packed_raw else None
        if packed is not None and not packed.is_absolute():
            packed = project_root / packed
        if (visual.get("status") == "PASS" and (delivery_data or {}).get("status") == "PASS"
                and expected and paper.get("sha256") and visual.get("page_count")
                and visual.get("page_count") == paper.get("page_count")):
            pdf_matched = bool(
                resolved_pdf and resolved_pdf.is_file() and packed is not None and packed.is_file()
                and expected == paper["sha256"] == file_hash(resolved_pdf) == file_hash(packed)
            )
            if not pdf_matched:
                findings.append({
                    "source": "delivery", "code": "DELIVERY_PDF_MISMATCH", "severity": "error",
                    "page": None, "message": "质检与打包的 PDF 不一致或文件已缺失，请重新核对。",
                })
            else:
                files_verified = not has_delivery_problems
        elif not source_failed:
            findings.append({
                "source": "report", "code": "INCOMPLETE_DELIVERY", "severity": "warning",
                "page": None, "message": "尚缺同一份 PDF 的版面质检或打包通过记录，暂不能确认交卷。",
            })

    if files_verified and not content_verified:
        findings.append({
            "source": "report",
            "code": "CONTENT_VERIFICATION_PENDING",
            "severity": "warning",
            "page": None,
            "message": "文件与版面检查通过，但缺少结果清单（results-manifest.json）或逐问实验核对记录；请核对每问作答与实验数据后再确认交卷。",
        })

    findings.sort(
        key=lambda f: (
            0 if f.get("severity") == "error" else 1,
            f.get("page") if isinstance(f.get("page"), int) else 999999,
            str(f.get("code") or ""),
        )
    )

    pages = list((visual_data or {}).get("pages") or ())
    ok_pages = sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "OK")
    warn_pages = sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "WARN")
    fail_pages = sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "FAIL")
    error_count = sum(1 for f in findings if f.get("severity") == "error")
    warning_count = sum(1 for f in findings if f.get("severity") == "warning")

    if source_failed or error_count > 0 or (strict and warning_count > 0):
        status = "FAIL"
    elif warning_count > 0:
        status = "WARN"
    else:
        status = "PASS"

    submission_ready = bool(files_verified and content_verified and status == "PASS")
    if status == "FAIL":
        readiness_state = "BLOCKED"
    elif submission_ready:
        readiness_state = "READY"
    elif files_verified and not content_verified:
        readiness_state = "FILES_PASSED_CONTENT_PENDING"
    else:
        readiness_state = "INCOMPLETE"

    return {
        "schema_version": 1,
        "status": status,
        "submission_ready": submission_ready,
        "files_verified": files_verified,
        "content_verified": content_verified,
        "readiness_state": readiness_state,
        "project_name": project_root.name,
        "project_root": str(project_root),
        "pdf_name": resolved_pdf.name if resolved_pdf is not None else "未指定 PDF",
        "generated_at": utc_now(),
        "strict": bool(strict),
        "summary": {
            "page_count": int((visual_data or {}).get("page_count") or len(pages)),
            "ok_pages": ok_pages,
            "warn_pages": warn_pages,
            "fail_pages": fail_pages,
            "error_count": error_count,
            "warning_count": warning_count,
        },
        "findings": findings,
        "visual_audit": visual_data,
        "sidecar": sidecar_summary,
        "figure_audit": fig_audit_data,
        "delivery": delivery_data,
        "paper_check": paper_check_data,
    }


def generate_html_report(
    project: Path,
    output_path: Path | None = None,
    *,
    pdf: Path | None = None,
    run_checks: bool = False,
    strict: bool = False,
    dpi: int = 120,
    min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    embed_images: bool = True,
    max_page_width: int = 920,
) -> dict[str, Any]:
    """Build unified audit evidence and write a single-file offline HTML report."""
    project_root = Path(project).resolve()
    data = build_audit_dashboard_data(
        project_root,
        pdf=pdf,
        run_checks=run_checks,
        strict=strict,
        dpi=dpi,
        min_margin_mm=min_margin_mm,
    )
    if output_path is None:
        target = (project_root / "outputs" / "qimen-report.html").resolve()
    else:
        cand = Path(output_path)
        target = cand.resolve() if cand.is_absolute() else (project_root / cand).resolve()

    written = write_html_report(
        data,
        target,
        embed_images=embed_images,
        max_page_width=max_page_width,
        allowed_preview_roots=(project_root,),
    )
    return {
        "status": data["status"],
        "submission_ready": data["submission_ready"],
        "files_verified": data["files_verified"],
        "content_verified": data["content_verified"],
        "readiness_state": data["readiness_state"],
        "html_path": str(written),
        "size_bytes": int(written.stat().st_size),
        "project_name": data["project_name"],
        "pdf_name": data["pdf_name"],
        **data["summary"],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qimen report",
        description="Generate a self-contained offline interactive HTML paper audit dashboard.",
    )
    parser.add_argument(
        "project_pos",
        nargs="?",
        type=Path,
        default=None,
        metavar="PROJECT",
        help="Project directory (positional alias for --project).",
    )
    parser.add_argument("--project", dest="project_opt", type=Path, default=None, help="Project directory.")
    parser.add_argument("--pdf", type=Path, default=None, help="Optional paper PDF to audit and embed.")
    parser.add_argument("--out", "--output", dest="output", type=Path, default=None, help="Output HTML file path.")
    parser.add_argument("--run", action="store_true", help="Run visual & figure audits before building HTML.")
    parser.add_argument("--strict", action="store_true", help="Escalate warnings to FAIL status.")
    parser.add_argument("--dpi", type=int, default=120, help="PDF preview rendering DPI when running audit (default: 120).")
    parser.add_argument(
        "--no-embed-images",
        action="store_true",
        help="Reference page PNG paths instead of base64-embedding them into HTML.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary to stdout.")
    return parser


def _print_utf8(text: str) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass
    print(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.project_pos is not None and args.project_opt is not None:
        if args.project_pos.resolve() != args.project_opt.resolve():
            print("Conflicting project arguments: pass either PROJECT or --project.", file=sys.stderr)
            return 2
    project = args.project_opt if args.project_opt is not None else (args.project_pos or Path("."))
    if not project.is_dir():
        print(f"Project directory does not exist: {project}", file=sys.stderr)
        return 2

    try:
        summary = generate_html_report(
            project,
            output_path=args.output,
            pdf=args.pdf,
            run_checks=bool(args.run),
            strict=bool(args.strict),
            dpi=int(args.dpi),
            embed_images=not bool(args.no_embed_images),
        )
    except (FileNotFoundError, ValueError, ImportError, OSError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        _print_utf8(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_utf8(
            f"[{summary['status']}] HTML Report: {summary['html_path']} "
            f"({summary['size_bytes'] / 1024:.1f} KB, {summary['page_count']} page(s), "
            f"{summary['error_count']} error(s), {summary['warning_count']} warning(s))"
        )
    return 1 if summary["status"] == "FAIL" else 0


__all__ = [
    "build_audit_dashboard_data",
    "generate_html_report",
    "main",
    "render_html_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
