"""Evidence-grounded conversion from competition papers to IEEE English conference drafts."""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any

from ..paper_agent._typeset_latex import (
    _escape_text,
    _is_md_table,
    _split_markdown_blocks,
    _split_top_level_sections,
    _strip_heading_number,
)
from ..paper_agent.io import sha256_file, utc_now, write_json, write_text
from ..runtime.resources import bundle_resource, locate_bundle_root

SCHEMA_VERSION = 1
DEFAULT_AUTHOR_BLOCK = (
    r"\IEEEauthorblockN{[AUTHOR\_NAME\_TBD]}" + "\n"
    r"\IEEEauthorblockA{[AFFILIATION\_TBD]\\" + "\n"
    r"Email: [EMAIL\_TBD]}"
)
SECTION_ORDER: tuple[tuple[str, str], ...] = (
    ("introduction", "Introduction"),
    ("related_work", "Related Work"),
    ("methodology", "Problem Formulation and Methodology"),
    ("experiments", "Experimental Setup and Results"),
    ("sensitivity_limitations", "Sensitivity Analysis and Limitations"),
    ("conclusion", "Conclusion"),
)
SECTION_ROMAN_TITLES: dict[str, str] = {
    "abstract": "Abstract",
    "introduction": "I. Introduction",
    "related_work": "II. Related Work",
    "methodology": "III. Problem Formulation and Methodology",
    "experiments": "IV. Experimental Setup and Results",
    "sensitivity_limitations": "V. Sensitivity Analysis and Limitations",
    "conclusion": "VI. Conclusion",
    "references": "References",
}
_EXCLUDED_MD_NAMES = frozenset({
    "readme.md", "problem-map.md", "assumptions.md", "decision-log.md",
    "review-report.md", "model-candidates.md", "ai-interaction-log.md", "conversion-audit.md",
})
_BOILERPLATE_HEADINGS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:problem\s+restatement|restatement\s+of\s+the\s+problem|问题重述|题目重述|赛题重述)", re.I),
     "Competition problem restatement boilerplate is omitted in IEEE format; motivation belongs in Section I."),
    (re.compile(r"(?:^appendi(?:x|ces)\b|source\s+code|code\s+listing|supporting\s+materials?|附录|源程序|代码附录|支撑材料)", re.I),
     "Raw code listings and competition appendices are excluded from the IEEE conference main text."),
    (re.compile(r"(?:ai\s+usage|use\s+of\s+ai|report\s+on\s+use\s+of\s+ai|ai\s+declaration|人工智能|承诺书|编号专用页|参赛队号|自查清单|评审门禁)", re.I),
     "Competition compliance or internal workflow declarations are outside the IEEE technical body."),
)
_SECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("abstract", re.compile(r"^(?:abstract|summary(?:\s+sheet)?|摘要)$", re.I)),
    ("references", re.compile(r"^(?:references|bibliography|参考文献)$", re.I)),
    ("related_work", re.compile(r"(?:related\s+work|literature\s+review|prior\s+work|相关工作|文献综述|研究现状)", re.I)),
    ("conclusion", re.compile(r"(?:conclusions?|concluding\s+remarks|future\s+work|policy\s+memo|memorandum|management\s+recommendations?|结论|总结与展望|总结|政策建议|管理建议)", re.I)),
    ("sensitivity_limitations", re.compile(
        r"(?:sensitivity|robustness|ablation|limitations?|strengths?\s+and\s+weakness|error\s+analysis|"
        r"model\s+evaluation|discussion|灵敏度|敏感性|稳健性|鲁棒性|误差分析|局限性|优缺点|模型评价|模型检验|验证、评价与限制)", re.I)),
    ("experiments", re.compile(
        r"(?:experimental\s+setup|experiments?|numerical\s+results?|empirical\s+results?|"
        r"results?\s+and\s+(?:analysis|validation|evaluation|discussion)|"
        r"case\s+study|model\s+solving|solution\s+and\s+results?|results?$|实验设置|实验结果|数值实验|算例分析|模型求解|求解与结果|结果分析)", re.I)),
    ("introduction", re.compile(r"(?:introduction|background|motivation|problem\s+analysis|overview|引言|研究背景|问题分析|背景与动机)", re.I)),
    ("methodology", re.compile(
        r"(?:methodology|methods?|model(?:ing|s)?|formulation|assumptions?|notation|nomenclature|symbols?|"
        r"data\s+(?:pre)?processing|algorithm|framework|problem\s*\d+|question\s*\d+|task\s*\d+|subproblem|"
        r"模型假设|符号说明|假设|数据处理|模型建立|模型构建|数学模型|算法|方法|问题\s*[一二三四五六七八九十\d]+)", re.I)),
)
_WORKFLOW_LINE_RE = re.compile(
    r"(?:results-manifest\.json|claim-ledger\.json|project-pack\.json|artifact-index\.json|"
    r"\b(?:GATE|PASS|FAIL|BLOCKED|NEEDS_HUMAN)\s*[:=]|\[(?:PASS|FAIL|GATE|VERIFIED|BLOCKED)\])", re.I,
)
_SLOGAN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:CUMCM|MCM/ICM|APMCM|MathorCup)\b", re.I),
    re.compile(r"\b(?:EI\s+guaranteed|guaranteed\s+EI|guaranteed\s+acceptance|100%\s+acceptance)\b", re.I),
    re.compile(r"\b(?:national\s+first\s+prize|outstanding\s+winner|contest\s+judges?)\b", re.I),
    re.compile(r"(?:全国大学生数学建模竞赛|高教社杯|一等奖|必中\s*EI|保证录用|保录)"),
)

_METRIC_NAME_PAT = (
    r"ROC[- ]?AUC|PR[- ]?AUC|AUC|RMSE|sMAPE|MAPE|MAE|MSE|R\^2|R²|R2|"
    r"F1(?:-score|\s+score)?|accuracy|precision|recall|log[- ]?loss|brier(?:\s+score)?|"
    r"objective(?:\s+value)?|spearman(?:\s+rho)?|kendall(?:\s+tau)?|pearson(?:\s+r)?|"
    r"relative\s+gap|optimality\s+gap|gap|improvement|reduction"
)
_NUM_PAT = r"[-+]?\d+(?:\.\d+)?%?"
_DEC_OR_PCT_PAT = r"[-+]?(?:\d+\.\d+%?|\d+%)"
_METRIC_VS_RE = re.compile(
    rf"\b({_METRIC_NAME_PAT})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)?\s*"
    rf"({_NUM_PAT})\s*(?:vs\.?|versus|compared\s+(?:to|with)|against|over)\s*"
    rf"(?:(?:a|the)\s+)?(?:(?:naive|simple|prior|existing)\s+)?(?:baseline(?:\s+of)?\s+)?({_NUM_PAT})",
    re.I,
)
_METRIC_PAREN_BASE_RE = re.compile(
    rf"\b({_METRIC_NAME_PAT})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)?\s*"
    rf"({_NUM_PAT})\s*\(\s*(?:baseline|naive|vs\.?|versus|ref(?:erence)?)\s*[:=]?\s*({_NUM_PAT})\s*\)",
    re.I,
)
_METRIC_FROM_TO_RE = re.compile(
    rf"(?:\b({_METRIC_NAME_PAT})\s+(?:was\s+|is\s+)?)?"
    r"\b(?:improv(?:ed|es|ing)|increas(?:ed|es|ing)|reduc(?:ed|es|ing)|decreas(?:ed|es|ing)|"
    r"drop(?:ped|s|ping)|ros?e|fell|grew)\s+"
    rf"(?:(?:the|its|overall)\s+)?(?:({_METRIC_NAME_PAT})\s+)?from\s+({_NUM_PAT})\s+to\s+({_NUM_PAT})",
    re.I,
)
_METRIC_CLAIM_RE = re.compile(
    rf"\b({_METRIC_NAME_PAT})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)\s*({_NUM_PAT})",
    re.I,
)
_METRIC_BARE_RE = re.compile(
    rf"\b({_METRIC_NAME_PAT})\s+({_DEC_OR_PCT_PAT})",
    re.I,
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff01-\uff5e]")
_QA_PREFIX_RE = re.compile(
    r"^(?:(?:problem|question|task|subproblem|q)\s*[0-9]+|问题\s*[一二三四五六七八九十0-9]+)\s*[:：.\-—、\s]*", re.I
)
_QA_SENTENCE_RE = re.compile(r"\b(?:for|to\s+answer|in\s+response\s+to|addressing)\s+(?:problem|question|task)\s+([0-9]+)\b", re.I)
_RESULT_TOKEN_RE = re.compile(r"\{\{result:([A-Za-z0-9_.-]+)\}\}")
_TEMPLATE_TOKEN_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
_TODO_TOKEN_RE = re.compile(r"\[([A-Z][A-Z0-9_\\]*(?:TBD|TODO|REF))(?::[^\]]*)?\]")
_KW_LINE_RE = re.compile(
    r"^\s*(?:\*{1,2})?(?:Keywords?|Index\s+Terms?|关键词)\s*(?:(?:\*{1,2})?\s*[:：]|[:：]\s*(?:\*{1,2})?|—{1,2}|---)\s*(.+)$",
    re.I,
)
_MEMO_HEADING_RE = re.compile(
    r"(?:policy\s+memo|memorandum|management\s+recommendations?|executive\s+memo|政策建议|管理建议)", re.I
)
_MEMO_HEADER_LINE_RE = re.compile(
    r"^\s*(?:\*{1,2})?(?:To|From|Date|Subject|Re|Attn|Memo|Prepared\s+for|Prepared\s+by|Organization|"
    r"致|发件人|收件人|日期|主题)\s*(?:(?:\*{1,2})?\s*[:：]|[:：]\s*(?:\*{1,2})?)\s*.*$",
    re.I,
)
_MEMO_SALUTATION_RE = re.compile(r"^\s*(?:Dear\s+[^,\n:]+[,:]|Sincerely[,]?|Best\s+regards[,]?|Respectfully[,]?)\s*$", re.I)
_MEMO_ITEM_LINE_RE = re.compile(
    r"^(?:\*{0,2}(?:Recommendation|Action|Policy|Priority|Measure|Step|Short[- ]term|Medium[- ]term|Long[- ]term)"
    r"(?:\s*[0-9A-Za-z-]+)?\*{0,2}\s*[:：])\s*(.+)$",
    re.I,
)

_ALLOWED_DATA_NATURES = frozenset({"measured", "official", "simulated", "synthetic", "synthetic_demo", "unverified"})
_COMPOSITE_FIG_CUES = (
    "paired-raincloud", "paired_raincloud", "cv-roc-ci", "cv_roc_ci",
    "taylor-diagram", "taylor_diagram", "prediction-marginal-grid", "prediction_marginal_grid",
    "corr-split-violin", "corr_split_violin", "shap-summary-combo", "shap_summary_combo",
    "combo", "composite", "multipanel", "multi-panel", "multi_panel", "subplots", "dashboard",
)
_LOWER_IS_BETTER_METRICS = frozenset({
    "rmse", "mae", "mape", "smape", "mse", "logloss", "log_loss", "brier", "brier_score",
    "relative_gap", "optimality_gap", "gap", "cost", "error", "loss",
})
_NON_METRIC_MANIFEST_KEYS = frozenset({
    "seed", "random_state", "folds", "n_folds", "n_samples", "samples", "dpi", "png_dpi",
    "width", "height", "width_mm", "height_mm", "width_px", "height_px", "schema_version",
    "version", "year", "epoch", "epochs", "step", "steps", "iter", "iterations", "count",
    "n", "k", "rank", "index", "page", "pages", "horizon", "forecast_horizon", "bytes",
    "minimum_text_pt", "font_size_pt",
})
_UNCERTAINTY_SUFFIXES = (
    "_std", "_sd", "_se", "_sem", "_ci", "_ci_low", "_ci_high", "_lower", "_upper",
    "_err", "_var", "_p", "_pval", "_p_value", "_pvalue", "_delta", "_pct", "_diff",
)
_METRIC_DISPLAY_NAMES: dict[str, str] = {
    "roc_auc": "ROC-AUC",
    "rocauc": "ROC-AUC",
    "auc": "AUC",
    "pr_auc": "PR-AUC",
    "prauc": "PR-AUC",
    "rmse": "RMSE",
    "mae": "MAE",
    "mape": "MAPE",
    "smape": "sMAPE",
    "mse": "MSE",
    "r2": "$R^2$",
    "r_2": "$R^2$",
    "r_squared": "$R^2$",
    "f1": "F1-Score",
    "f1_score": "F1-Score",
    "accuracy": "Accuracy",
    "acc": "Accuracy",
    "precision": "Precision",
    "recall": "Recall",
    "logloss": "Log-Loss",
    "log_loss": "Log-Loss",
    "brier": "Brier Score",
    "brier_score": "Brier Score",
    "spearman": "Spearman Correlation",
    "spearman_rho": "Spearman Correlation",
    "kendall": "Kendall's Tau",
    "kendall_tau": "Kendall's Tau",
    "pearson": "Pearson Correlation",
    "pearson_r": "Pearson Correlation",
    "objective": "Objective Value",
    "objective_value": "Objective Value",
    "relative_gap": "Optimality Gap",
    "optimality_gap": "Optimality Gap",
    "mip_gap": "Optimality Gap",
    "delta_pct": "Relative Improvement (%)",
    "improvement_pct": "Relative Improvement (%)",
    "question_id": "Task",
    "task_id": "Task",
    "experiment_id": "Experiment",
    "selected_model": "Model",
    "baseline_value": "Baseline",
}


def _ensure_external_output_dir(output_dir: Path) -> Path:
    resolved = output_dir.expanduser().resolve()
    try:
        bundle = locate_bundle_root().resolve()
    except Exception:
        bundle = None
    if bundle is not None and (resolved == bundle or bundle in resolved.parents):
        raise ValueError("CONFERENCE_OUTPUT_MUST_BE_OUTSIDE_REPO")
    return resolved


def _safe_read_json(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def _first_file(candidates: list[Path]) -> Path | None:
    return next((p for p in candidates if p.is_file()), None)


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _parse_numeric_token(token: str) -> tuple[float | None, bool]:
    s = token.strip()
    is_pct = s.endswith("%")
    try:
        return float(s.rstrip("%")), is_pct
    except ValueError:
        return None, is_pct


def _canonical_metric_key(raw: str) -> tuple[str, bool]:
    """Normalize a metric identifier to (canonical_key, is_baseline)."""
    norm = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    is_baseline = False
    for marker in ("baseline_", "_baseline", "naive_last_", "naive_", "control_", "reference_", "ref_"):
        if marker in norm:
            is_baseline = True
            norm = norm.replace(marker, "_").strip("_")
    if norm in {"baseline", "naive"}:
        return "baseline", True
    for prefix in ("mean_", "cv_", "test_", "val_", "oof_", "model_", "proposed_", "selected_"):
        if norm.startswith(prefix):
            norm = norm[len(prefix):]
    if norm.endswith("_mean"):
        norm = norm[:-5]
    aliases = {
        "roc_auc": "auc",
        "rocauc": "auc",
        "auc": "auc",
        "pr_auc": "pr_auc",
        "prauc": "pr_auc",
        "root_mean_squared_error": "rmse",
        "rmse": "rmse",
        "mean_absolute_error": "mae",
        "mae": "mae",
        "mape": "mape",
        "smape": "smape",
        "mse": "mse",
        "r2": "r2",
        "r_2": "r2",
        "r_squared": "r2",
        "f1": "f1",
        "f1_score": "f1",
        "accuracy": "accuracy",
        "acc": "accuracy",
        "precision": "precision",
        "recall": "recall",
        "log_loss": "log_loss",
        "logloss": "log_loss",
        "brier": "brier",
        "brier_score": "brier",
        "objective": "objective",
        "objective_value": "objective",
        "spearman": "spearman",
        "spearman_rho": "spearman",
        "kendall": "kendall",
        "kendall_tau": "kendall",
        "pearson": "pearson",
        "pearson_r": "pearson",
        "relative_gap": "gap",
        "optimality_gap": "gap",
        "mip_gap": "gap",
    }
    return aliases.get(norm, norm), is_baseline


def _humanize_metric_name(raw: str) -> str:
    norm = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    if norm in _METRIC_DISPLAY_NAMES:
        return _METRIC_DISPLAY_NAMES[norm]
    for prefix, suffix_label in (
        ("baseline_", " (Baseline)"),
        ("naive_last_", " (Naive Baseline)"),
        ("naive_", " (Naive Baseline)"),
    ):
        if norm.startswith(prefix):
            base = norm[len(prefix):]
            return f"{_humanize_metric_name(base)}{suffix_label}"
    words = [w for w in norm.split("_") if w]
    acronyms = {"roc", "auc", "pr", "rmse", "mae", "mape", "mse", "usd", "milp", "lp", "cv", "ci", "sd", "iqr", "shap"}
    return " ".join(w.upper() if w in acronyms else w.capitalize() for w in words) or raw


def _extract_row_question_id(row: dict[str, Any], fallback_idx: int) -> str:
    for key in ("question_id", "question", "task_id", "task", "subproblem"):
        val = str(row.get(key) or "").strip()
        if val:
            return val
    return f"R{fallback_idx}" if fallback_idx > 0 else ""


def _humanize_task_label(qid: str, qdata: dict[str, Any] | None = None) -> str:
    clean = str(qid or "").strip()
    m_q = re.fullmatch(r"[Qq](\d+)", clean)
    m_r = re.fullmatch(r"[Rr](\d+)", clean)
    m_named = re.fullmatch(r"(?:task|problem|question|stage)[_\s-]*(\d+)", clean, re.I)
    if m_q:
        base = f"Task {m_q.group(1)}"
    elif m_r:
        base = f"Task {m_r.group(1)}"
    elif m_named:
        base = f"Task {m_named.group(1)}"
    else:
        base = _humanize_metric_name(clean) if "_" in clean else (clean or "Task")
    if isinstance(qdata, dict):
        rtype = str(qdata.get("result_type") or "").strip()
        if rtype and m_q and rtype.lower() not in base.lower():
            return f"{base} ({rtype.replace('_', ' ').title()})"
    return base


def _humanize_header_cell(cell: str) -> str:
    stripped = cell.strip()
    if not stripped:
        return stripped
    low = stripped.lower()
    if low in _METRIC_DISPLAY_NAMES:
        return _METRIC_DISPLAY_NAMES[low]
    if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", stripped):
        return _humanize_metric_name(stripped)
    return stripped


def _format_num(val: int | float) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        return str(val)
    return f"{float(val):.4g}"


def _format_improvement(
    metric_key: str,
    proposed: float | int,
    baseline: float | int | None,
    explicit_delta_pct: float | int | None = None,
) -> str:
    if _is_number(explicit_delta_pct):
        d = float(explicit_delta_pct)  # type: ignore[arg-type]
        return f"{d:+.2f}%" if abs(d) < 100 else f"{d:+.1f}%"
    if baseline is None or float(baseline) == 0.0:
        return "---"
    pct = (float(proposed) - float(baseline)) / abs(float(baseline)) * 100.0
    canon, _ = _canonical_metric_key(metric_key)
    if canon in _LOWER_IS_BETTER_METRICS:
        return f"{pct:+.1f}%"
    return f"{pct:+.1f}%"


def _discover_inputs(source: Path, results_path: Path | None, figures_dir: Path | None) -> dict[str, Any]:
    src = Path(source).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"SOURCE_NOT_FOUND: {src}")
    if src.is_file():
        md_path, project_root, source_mode = src, src.parent, "standalone_markdown"
        manifest_path = results_path.expanduser().resolve() if results_path else None
        pack_path = claim_path = None
    else:
        project_root, source_mode = src, "qimen_project"
        md_candidates = [
            src / "paper/candidate.md", src / "paper/paper.md", src / "paper/paper-draft.md",
            src / "outputs/paper.md", src / "outputs/paper-draft.md", src / "paper-draft.md", src / "paper.md",
        ]
        if (src / "paper-run").is_dir():
            md_candidates.extend(sorted((src / "paper-run").glob("*/paper/candidate.md"), reverse=True))
        md_path = _first_file(md_candidates)
        if md_path is None:
            for folder in (src / "paper", src / "outputs", src):
                if folder.is_dir():
                    found = [p for p in sorted(folder.glob("*.md")) if p.name.casefold() not in _EXCLUDED_MD_NAMES]
                    if found:
                        md_path = found[0]
                        break
        if md_path is None:
            raise FileNotFoundError(f"NO_SOURCE_MARKDOWN_FOUND: {src}")
        manifest_path = (
            results_path.expanduser().resolve() if results_path
            else _first_file([src / "outputs/results-manifest.json", src / "results-manifest.json"])
        )
        pack_path = _first_file([
            src / "inputs/project-pack.json", src / "project-pack.json",
            src / "materials.json", src / "inputs/materials.json",
        ])
        claim_path = _first_file([src / "outputs/claim-ledger.json", src / "claim-ledger.json"])

    fig_roots: list[Path] = []
    for cand in (
        figures_dir.expanduser().resolve() if figures_dir else None,
        md_path.parent, md_path.parent / "figures", project_root / "figures",
        project_root / "figures/png", project_root / "figures/pdf",
        project_root / "outputs/figures", project_root / "paper/figures", project_root,
    ):
        if cand is not None and cand.is_dir() and cand not in fig_roots:
            fig_roots.append(cand)
    return {
        "source_mode": source_mode, "source_root": project_root, "md_path": md_path,
        "manifest": _safe_read_json(manifest_path), "pack": _safe_read_json(pack_path),
        "claim_ledger": _safe_read_json(claim_path), "fig_roots": fig_roots,
    }


def _resolve_manifest_dotpath(manifest: dict[str, Any] | None, dotted: str) -> Any:
    if not manifest:
        return None
    parts = dotted.split(".")
    cur: Any = manifest.get("questions", {}) if parts and parts[0] in (manifest.get("questions") or {}) else manifest
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _classify_heading(raw_heading: str) -> tuple[str | None, str, str]:
    clean = _strip_heading_number(raw_heading).strip().strip("*").strip()
    for pat, reason in _BOILERPLATE_HEADINGS:
        if pat.search(clean):
            return None, "dropped_competition_boilerplate", reason
    for target, pat in _SECTION_RULES:
        if pat.search(clean):
            return target, "kept", f"Mapped '{clean}' to {SECTION_ROMAN_TITLES[target]}."
    return "methodology", "kept", f"Mapped domain section '{clean}' into {SECTION_ROMAN_TITLES['methodology']}."


def _extract_keywords_from_raw(raw_kw: str) -> tuple[list[str], list[str]]:
    en_items: list[str] = []
    cjk_items: list[str] = []
    for part in re.split(r"[,;；、]+", raw_kw):
        tok = part.strip().strip("*").strip().rstrip(".")
        if not tok:
            continue
        if _CJK_RE.search(tok):
            cjk_items.append(tok)
        else:
            en_items.append(tok)
    return en_items, cjk_items


def _clean_content_text(text: str, manifest: dict[str, Any] | None) -> str:
    def _replace_result(match: re.Match[str]) -> str:
        val = _resolve_manifest_dotpath(manifest, match.group(1))
        if val is None:
            return "[UNRESOLVED_RESULT_REF]"
        return _format_num(val) if _is_number(val) else str(val)

    def _replace_qa(match: re.Match[str]) -> str:
        prefix = "In" if match.group(0)[0].isupper() else "in"
        return f"{prefix} Stage {match.group(1)}"

    cleaned: list[str] = []
    in_fence = False
    for raw_line in (text or "").replace("\r\n", "\n").splitlines():
        if re.match(r"^ {0,3}(`{3,}|~{3,})", raw_line):
            in_fence = not in_fence
            continue
        if in_fence or _WORKFLOW_LINE_RE.search(raw_line.strip()):
            continue
        line = _RESULT_TOKEN_RE.sub(_replace_result, raw_line)
        for pat in _SLOGAN_PATTERNS:
            line = pat.sub("", line)
        line = _QA_SENTENCE_RE.sub(_replace_qa, line)
        line = re.sub(r"[ \t]{2,}", " ", line)
        line = re.sub(r"\s+([,.;:!?])", r"\1", line)
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _format_policy_memo(raw_heading: str, content: str) -> tuple[bool, str]:
    """Detect and normalize Policy Memo sections into clean IEEE conclusion prose/lists."""
    lines = (content or "").replace("\r\n", "\n").splitlines()
    top_nonempty = [ln for ln in lines if ln.strip()][:8]
    has_memo_headers = any(_MEMO_HEADER_LINE_RE.match(ln) for ln in top_nonempty)
    is_memo = bool(_MEMO_HEADING_RE.search(raw_heading or "") or has_memo_headers)
    if not is_memo:
        return False, content

    filtered: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            filtered.append("")
            continue
        if _MEMO_HEADER_LINE_RE.match(stripped) or _MEMO_SALUTATION_RE.match(stripped):
            continue
        if re.fullmatch(r"[-*_]{3,}", stripped):
            continue
        filtered.append(stripped)

    # Separate narrative paragraphs and structured recommendations cleanly.
    out_blocks: list[str] = []
    bullet_buf: list[str] = []
    para_buf: list[str] = []

    def _flush_para() -> None:
        if para_buf:
            out_blocks.append(" ".join(para_buf))
            para_buf.clear()

    def _flush_bullets() -> None:
        if bullet_buf:
            out_blocks.append("\n".join(bullet_buf))
            bullet_buf.clear()

    for ln in filtered:
        if not ln:
            _flush_para()
            _flush_bullets()
            continue
        if ln.startswith(("- ", "* ", "• ")):
            _flush_para()
            bullet_buf.append("- " + ln[2:].strip())
            continue
        m_num = re.match(r"^\d+[.)]\s+(.+)$", ln)
        if m_num:
            _flush_para()
            bullet_buf.append("- " + m_num.group(1).strip())
            continue
        m_lbl = _MEMO_ITEM_LINE_RE.match(ln)
        if m_lbl:
            _flush_para()
            label_part = ln[: ln.find(m_lbl.group(1))].strip().strip("*").rstrip(":：").strip()
            bullet_buf.append(f"- **{label_part}:** {m_lbl.group(1).strip()}")
            continue
        _flush_bullets()
        para_buf.append(ln)

    _flush_para()
    _flush_bullets()
    return True, "\n\n".join(b for b in out_blocks if b.strip()).strip()


def _resolve_figure(raw_path: str, fig_roots: list[Path]) -> Path | None:
    p = Path(raw_path.strip())
    if p.is_absolute() and p.is_file():
        return p
    for root in fig_roots:
        for cand in (root / p, root / p.name):
            if cand.is_file():
                return cand
    return None


def _find_figure_manifest(resolved: Path) -> Path | None:
    candidates = [
        resolved.with_suffix(".manifest.json"),
        resolved.parent.parent / f"{resolved.stem}.manifest.json",
    ]
    return _first_file(candidates)


def _read_image_dimensions(path: Path) -> tuple[float, float] | None:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            import fitz  # type: ignore[import-not-found]
            with fitz.open(path) as doc:
                if len(doc) > 0:
                    rect = doc[0].rect
                    if rect.width > 0 and rect.height > 0:
                        return float(rect.width), float(rect.height)
        except Exception:
            return None
        return None
    try:
        from PIL import Image  # type: ignore[import-not-found]
        with Image.open(path) as im:
            w, h = im.size
            if w > 0 and h > 0:
                return float(w), float(h)
    except Exception:
        pass
    if suffix == ".png":
        try:
            header = path.read_bytes()[:24]
            if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", header[16:24])
                if w > 0 and h > 0:
                    return float(w), float(h)
        except OSError:
            return None
    return None


def _should_use_double_column_figure(
    resolved: Path,
    caption: str,
    fig_manifest: dict[str, Any] | None,
    dims: tuple[float, float] | None,
) -> tuple[bool, str]:
    prof = (fig_manifest or {}).get("profile") if isinstance(fig_manifest, dict) else None
    prof_name = str(prof.get("name") or "").lower() if isinstance(prof, dict) else ""
    width_mm = prof.get("width_mm") if isinstance(prof, dict) else None
    if _is_number(width_mm) and float(width_mm) >= 120.0:  # type: ignore[arg-type]
        return True, f"manifest_profile_width_mm={width_mm}"
    if any(tok in prof_name for tok in ("double", "full", "wide")):
        return True, f"manifest_profile={prof_name}"

    prov = (fig_manifest or {}).get("provenance") if isinstance(fig_manifest, dict) else None
    tpl_hint = str((prov or {}).get("template") or (prov or {}).get("template_id") or "").lower() if isinstance(prov, dict) else ""
    hay = f"{resolved.stem.lower()} {caption.lower()} {tpl_hint}"
    if any(cue in hay for cue in _COMPOSITE_FIG_CUES):
        return True, "composite_or_multipanel_cue"
    if re.search(r"\(a\)", caption, re.I) and re.search(r"\(b\)", caption, re.I):
        return True, "multipanel_caption_labels"
    if "single" in prof_name and _is_number(width_mm) and float(width_mm) < 120.0:  # type: ignore[arg-type]
        return False, f"manifest_profile={prof_name}"
    if dims is not None and dims[1] > 0:
        ar = dims[0] / dims[1]
        if ar >= 1.50:
            return True, f"wide_aspect_ratio={ar:.2f}"
    return False, "single_column_default"


def _build_manifest_metric_index(manifest: dict[str, Any] | None) -> dict[str, Any]:
    """Index all proposed and baseline numeric values in results-manifest.json for reconciliation."""
    primary_vals: list[float] = []
    baseline_vals: list[float] = []
    all_vals: list[float] = []
    by_canon: dict[tuple[str, bool], list[float]] = {}
    by_scope: dict[tuple[str, str, bool], list[float]] = {}

    def _record(raw_key: str, value: float, *, force_baseline: bool | None = None, scopes: tuple[str, ...] = ()) -> None:
        canon, key_is_base = _canonical_metric_key(raw_key)
        is_base = key_is_base if force_baseline is None else force_baseline
        all_vals.append(value)
        if is_base:
            baseline_vals.append(value)
        else:
            primary_vals.append(value)
        by_canon.setdefault((canon, is_base), []).append(value)
        for sc in scopes:
            if sc:
                by_scope.setdefault((sc.lower(), canon, is_base), []).append(value)

    if isinstance(manifest, dict):
        questions = manifest.get("questions")
        if isinstance(questions, dict):
            for qid, qdata in questions.items():
                if not isinstance(qdata, dict):
                    continue
                exp_id = str(qdata.get("source_experiment") or "")
                scopes = (str(qid), exp_id)
                for field in ("metrics", "key_results", "primary_results", "rank_stability"):
                    mapping = qdata.get(field)
                    if isinstance(mapping, dict):
                        for k, v in mapping.items():
                            if _is_number(v):
                                _record(str(k), float(v), scopes=scopes)
                if _is_number(qdata.get("objective_value")):
                    _record("objective_value", float(qdata["objective_value"]), scopes=scopes)
                base_map = qdata.get("baseline_comparison")
                if isinstance(base_map, dict):
                    for k, v in base_map.items():
                        if _is_number(v):
                            _record(str(k), float(v), force_baseline=True, scopes=scopes)
        results_rows = manifest.get("results")
        if isinstance(results_rows, list):
            for row in results_rows:
                if not isinstance(row, dict):
                    continue
                metric = str(row.get("metric") or row.get("name") or "")
                scopes = (_extract_row_question_id(row, 0), str(row.get("experiment_id") or ""))
                if _is_number(row.get("value")):
                    _record(metric, float(row["value"]), force_baseline=False, scopes=scopes)
                if _is_number(row.get("baseline_value")):
                    _record(metric, float(row["baseline_value"]), force_baseline=True, scopes=scopes)
                if _is_number(row.get("delta_pct")):
                    all_vals.append(float(row["delta_pct"]))
    return {
        "primary": primary_vals,
        "baseline": baseline_vals,
        "all": all_vals,
        "by_canon": by_canon,
        "by_scope": by_scope,
    }


def _extract_figure_manifest_metrics(fig_manifest: dict[str, Any]) -> tuple[list[tuple[str, str, bool, float]], tuple[str, ...]]:
    """Extract (raw_key, canonical_key, is_baseline, value) tuples from a figure manifest's metrics/provenance."""
    extracted: list[tuple[str, str, bool, float]] = []
    seen: set[tuple[str, bool, float]] = set()
    prov = fig_manifest.get("provenance") if isinstance(fig_manifest.get("provenance"), dict) else {}
    scopes = tuple(
        s for s in (
            str(prov.get("question_id") or "").strip(),
            str(prov.get("experiment_id") or "").strip(),
            str(fig_manifest.get("question_id") or "").strip(),
            str(fig_manifest.get("experiment_id") or "").strip(),
        )
        if s
    )

    def _add(raw_key: str, val: float, path_has_baseline: bool) -> None:
        low = re.sub(r"[^a-z0-9]+", "_", raw_key.strip().lower()).strip("_")
        if not low or low in _NON_METRIC_MANIFEST_KEYS:
            return
        if any(low.endswith(suf) for suf in _UNCERTAINTY_SUFFIXES):
            return
        canon, key_is_base = _canonical_metric_key(raw_key)
        if not canon or canon in _NON_METRIC_MANIFEST_KEYS or canon == "baseline":
            return
        is_base = path_has_baseline or key_is_base
        sig = (canon, is_base, round(val, 6))
        if sig not in seen:
            seen.add(sig)
            extracted.append((raw_key, canon, is_base, val))

    def _walk(obj: Any, path_parts: tuple[str, ...]) -> None:
        path_low = " ".join(path_parts).lower()
        path_has_base = any(tok in path_low for tok in ("baseline", "naive", "control", "reference"))
        if isinstance(obj, dict):
            # Support model-name keys like {"name": "Baseline", "auc": 0.649}
            local_name = str(obj.get("name") or obj.get("label") or obj.get("role") or "").lower()
            local_base = path_has_base or any(tok in local_name for tok in ("baseline", "naive", "control"))
            for k, v in obj.items():
                k_str = str(k)
                k_low = k_str.lower()
                if k_low in _NON_METRIC_MANIFEST_KEYS:
                    continue
                if _is_number(v):
                    _add(k_str, float(v), local_base)
                elif isinstance(v, (dict, list)):
                    _walk(v, path_parts + (k_str,))
                elif isinstance(v, str) and len(v) <= 240:
                    str_base = local_base or any(tok in v.lower() for tok in ("baseline", "naive", "control"))
                    for m in _METRIC_CLAIM_RE.finditer(v):
                        num, _ = _parse_numeric_token(m.group(2))
                        if num is not None:
                            _add(m.group(1), num, str_base)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                if isinstance(item, (dict, list)):
                    _walk(item, path_parts + (str(idx),))
                elif isinstance(item, str) and len(item) <= 240:
                    str_base = path_has_base or any(tok in item.lower() for tok in ("baseline", "naive", "control"))
                    for m in _METRIC_CLAIM_RE.finditer(item):
                        num, _ = _parse_numeric_token(m.group(2))
                        if num is not None:
                            _add(m.group(1), num, str_base)

    for root_key in ("metrics", "provenance"):
        sub = fig_manifest.get(root_key)
        if isinstance(sub, dict):
            _walk(sub, (root_key,))
    return extracted, scopes


def _cross_check_figure_manifest(
    rel_target: str,
    fig_manifest_path: Path,
    fig_manifest: dict[str, Any],
    manifest_index: dict[str, Any],
) -> list[dict[str, Any]]:
    mismatches: list[dict[str, Any]] = []
    fig_metrics, scopes = _extract_figure_manifest_metrics(fig_manifest)
    for raw_key, canon, is_base, fig_val in fig_metrics:
        expected: list[float] = []
        for sc in scopes:
            expected.extend(manifest_index["by_scope"].get((sc.lower(), canon, is_base), []))
        if not expected:
            expected = list(manifest_index["by_canon"].get((canon, is_base), []))
        if not expected:
            continue
        matched = any(
            abs(fig_val - exp_val) <= max(1e-3, 0.01 * max(abs(fig_val), abs(exp_val)))
            for exp_val in expected
        )
        if not matched:
            role = "baseline" if is_base else "proposed"
            exp_repr = expected[0] if len(expected) == 1 else expected
            mismatches.append({
                "code": "FIGURE_MANIFEST_MISMATCH",
                "severity": "high",
                "figure": rel_target,
                "figure_manifest": fig_manifest_path.name,
                "metric": raw_key,
                "canonical_metric": canon,
                "role": role,
                "figure_value": fig_val,
                "results_manifest_value": exp_repr,
                "detail": (
                    f"Figure manifest '{fig_manifest_path.name}' reports {raw_key}={_format_num(fig_val)} ({role}), "
                    f"which conflicts with results-manifest.json value {exp_repr}."
                ),
            })
    return mismatches


def _register_figure(
    raw_path: str, caption: str, fig_roots: list[Path], source_root: Path,
    output_dir: Path, figure_ledger: list[dict[str, Any]], copied_by_src: dict[str, dict[str, Any]],
    used_target_names: set[str], manifest_index: dict[str, Any] | None,
    warnings: list[dict[str, Any]],
) -> dict[str, Any] | None:
    resolved = _resolve_figure(raw_path, fig_roots)
    if resolved is None:
        figure_ledger.append({
            "original_path": raw_path.replace("\\", "/"), "target_relative_path": None, "sha256": None,
            "caption": caption, "status": "dropped_or_missing", "layout": None,
            "manifest_status": "not_applicable", "manifest_mismatches": [],
            "rationale": "dropped_or_missing: source figure file not found",
        })
        return None
    src_key = str(resolved.resolve())
    if src_key in copied_by_src:
        return copied_by_src[src_key]
    try:
        orig_display = resolved.resolve().relative_to(source_root.resolve()).as_posix()
    except ValueError:
        orig_display = resolved.name
    src_sha = sha256_file(resolved)
    figs_out = output_dir / "figures"
    figs_out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", resolved.stem).strip("_") or f"fig_{src_sha[:8]}"
    suffix = resolved.suffix.lower() or ".png"
    safe_name = f"{stem}{suffix}"
    collision_idx = 2
    while safe_name in used_target_names:
        safe_name = f"{stem}_{collision_idx}{suffix}"
        collision_idx += 1
    used_target_names.add(safe_name)
    dest = figs_out / safe_name
    if resolved.resolve() != dest.resolve():
        shutil.copy2(resolved, dest)
    rel_target = f"figures/{safe_name}"

    dims = _read_image_dimensions(resolved)
    fig_manifest_path = _find_figure_manifest(resolved)
    fig_manifest = _safe_read_json(fig_manifest_path)
    use_star, layout_reason = _should_use_double_column_figure(resolved, caption, fig_manifest, dims)
    mismatches: list[dict[str, Any]] = []
    manifest_status = "no_manifest"
    if fig_manifest_path is not None and fig_manifest is not None:
        if manifest_index is not None and manifest_index["all"]:
            mismatches = _cross_check_figure_manifest(rel_target, fig_manifest_path, fig_manifest, manifest_index)
            manifest_status = "mismatch" if mismatches else "matched"
            warnings.extend(mismatches)
        else:
            manifest_status = "manifest_unchecked_no_results"

    info: dict[str, Any] = {
        "rel_target": rel_target,
        "use_double_column": use_star,
        "layout": "double_column_figure_star" if use_star else "single_column_figure",
        "layout_reason": layout_reason,
    }
    copied_by_src[src_key] = info
    figure_ledger.append({
        "original_path": orig_display,
        "target_relative_path": rel_target,
        "sha256": src_sha,
        "caption": caption,
        "status": "kept",
        "layout": info["layout"],
        "layout_reason": layout_reason,
        "dimensions": {"width": dims[0], "height": dims[1], "aspect_ratio": round(dims[0] / dims[1], 3)} if dims else None,
        "figure_manifest": fig_manifest_path.name if fig_manifest_path else None,
        "manifest_status": manifest_status,
        "manifest_mismatches": mismatches,
        "rationale": "kept_with_manifest_mismatch" if mismatches else "kept",
    })
    return info


def _render_figure_latex(fig_info: dict[str, Any], caption: str, fig_idx: int) -> str:
    rel = fig_info["rel_target"]
    if fig_info["use_double_column"]:
        return (
            f"\\begin{{figure*}}[tbp]\n\\centering\n"
            f"\\includegraphics[width=0.92\\textwidth,keepaspectratio]{{{rel}}}\n"
            f"\\caption{{{_escape_text(caption)}}}\n\\label{{fig:f{fig_idx}}}\n\\end{{figure*}}"
        )
    return (
        f"\\begin{{figure}}[htbp]\n\\centering\n"
        f"\\includegraphics[width=0.95\\columnwidth,keepaspectratio]{{{rel}}}\n"
        f"\\caption{{{_escape_text(caption)}}}\n\\label{{fig:f{fig_idx}}}\n\\end{{figure}}"
    )


def _derive_table_caption(headers: list[str], section_title: str = "") -> str:
    clean_headers = [h.replace("$", "").strip() for h in headers if h.strip()]
    low = {h.lower() for h in clean_headers}
    if {"proposed", "baseline"} <= low:
        return "Quantitative Performance Comparison of Proposed and Baseline Models"
    if clean_headers:
        cols = ", ".join(clean_headers[:3])
        if section_title:
            return f"Quantitative Comparison of {cols} in {section_title}"
        return f"Quantitative Comparison Across {cols}"
    return f"Verified Quantitative Results in {section_title}" if section_title else "Verified Quantitative Evaluation Results"


def _ieee_table_to_latex(block: str, caption: str, tab_idx: int, *, section_title: str = "") -> str:
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in block.strip().splitlines()
        if line.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", line)
    ]
    if not rows:
        return _escape_text(block)
    width = max(len(r) for r in rows)
    aligned = [r + [""] * (width - len(r)) for r in rows]
    display_headers = [_humanize_header_cell(c) for c in aligned[0]]
    colspec = "l" + "c" * max(0, width - 1)
    body = [" & ".join(_escape_text(c) for c in display_headers) + r" \\", r"\midrule"]
    body.extend(" & ".join(_escape_text(c) for c in row) + r" \\" for row in aligned[1:])
    clean_cap = re.sub(r"^(?:Table\s*\d+|表\s*\d+)\s*[:：.\-—\s]*", "", caption, flags=re.I).strip()
    if not clean_cap:
        clean_cap = _derive_table_caption(display_headers, section_title=section_title)
    tabular = f"\\begin{{tabular}}{{{colspec}}}\n\\toprule\n" + "\n".join(body) + "\n\\bottomrule\n\\end{tabular}"
    max_row_len = max((len("".join(r)) for r in [display_headers, *aligned[1:]]), default=0)
    use_wide = width >= 5 or max_row_len > 54
    if use_wide:
        if max_row_len > 92 or width >= 7:
            tabular = "\\resizebox{\\textwidth}{!}{%\n" + tabular + "\n}"
        return (
            f"\\begin{{table*}}[tbp]\n\\centering\n\\caption{{{_escape_text(clean_cap)}}}\n"
            f"\\label{{tab:t{tab_idx}}}\n{tabular}\n\\end{{table*}}"
        )
    if max_row_len > 42:
        tabular = "\\resizebox{\\columnwidth}{!}{%\n" + tabular + "\n}"
    return (
        f"\\begin{{table}}[htbp]\n\\centering\n\\caption{{{_escape_text(clean_cap)}}}\n"
        f"\\label{{tab:t{tab_idx}}}\n{tabular}\n\\end{{table}}"
    )


_INLINE_LATEX_REF_RE = re.compile(r"~?\\(?:eq|auto|c|C)?ref\{[A-Za-z0-9_.:-]+\}")


def _format_inline_text(text: str, bib_keys: set[str]) -> str:
    raw = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    saved_refs: list[str] = []

    def _stash_ref(match: re.Match[str]) -> str:
        idx = len(saved_refs)
        saved_refs.append(match.group(0))
        return f"QIMENREFTOKEN{idx}END"

    protected = _INLINE_LATEX_REF_RE.sub(_stash_ref, raw)
    escaped = _escape_text(protected)
    for idx, tok in enumerate(saved_refs):
        escaped = escaped.replace(f"QIMENREFTOKEN{idx}END", tok)
    if not bib_keys:
        return escaped

    def _sub_cite(match: re.Match[str]) -> str:
        expanded: list[str] = []
        for raw_tok in (x.strip() for x in match.group(1).split(",")):
            if not raw_tok:
                continue
            m_rng = re.fullmatch(r"(\d+)\s*-{1,2}\s*(\d+)", raw_tok)
            if m_rng:
                start, end = int(m_rng.group(1)), int(m_rng.group(2))
                if start < 1 or end < start or (end - start) > 50:
                    return match.group(0)
                for num in range(start, end + 1):
                    k = f"ref{num}"
                    if k not in expanded:
                        expanded.append(k)
            elif raw_tok.isdigit():
                k = f"ref{raw_tok}"
                if k not in expanded:
                    expanded.append(k)
            else:
                return match.group(0)
        return f"\\cite{{{','.join(expanded)}}}" if expanded and all(k in bib_keys for k in expanded) else match.group(0)

    parts = re.split(r"(\$[^$]+\$)", escaped)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\[([0-9,\s\-]+)\]", _sub_cite, parts[i])
    return "".join(parts)


def _render_md_to_ieee_latex(
    text: str, *, fig_roots: list[Path], source_root: Path, output_dir: Path,
    figure_ledger: list[dict[str, Any]], copied_by_src: dict[str, dict[str, Any]],
    used_target_names: set[str], manifest_index: dict[str, Any] | None,
    warnings: list[dict[str, Any]], bib_keys: set[str], counters: dict[str, int],
    section_title: str = "", allow_figures: bool = True, deferred_figures: list[str] | None = None,
) -> str:
    if not text.strip():
        return ""
    blocks = _split_markdown_blocks(text)
    chunks: list[str] = []
    pending_cap = ""
    for idx, block in enumerate(blocks):
        raw = block.strip()
        if not raw or re.match(r"^ {0,3}(`{3,}|~{3,})", raw):
            continue
        m_img = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw)
        if m_img:
            cap = re.sub(r"^(?:(?:Figure|Fig\.?|图)\s*\d+(?:\.\d+)*)\s*[:：.\-—\s]*", "", m_img.group(1).strip(), flags=re.I).strip()
            counters["fig"] += 1
            fig_idx = counters["fig"]
            caption = cap or f"Quantitative Illustration {fig_idx}"
            fig_info = _register_figure(
                m_img.group(2).strip(), caption, fig_roots, source_root, output_dir,
                figure_ledger, copied_by_src, used_target_names, manifest_index, warnings,
            )
            if fig_info:
                fig_tex = _render_figure_latex(fig_info, caption, fig_idx)
                if allow_figures:
                    chunks.append(fig_tex)
                elif deferred_figures is not None:
                    deferred_figures.append(fig_tex)
            continue
        if raw.startswith("$$") and raw.endswith("$$"):
            chunks.append("\\begin{equation}\n" + raw[2:-2].strip() + "\n\\end{equation}")
            continue
        if "\n" not in raw and re.match(r"^(?:Table|表)\s*\d+", raw, re.I) and idx + 1 < len(blocks) and _is_md_table(blocks[idx + 1]):
            pending_cap = raw
            continue
        if _is_md_table(raw):
            counters["tab"] += 1
            chunks.append(_ieee_table_to_latex(raw, pending_cap, counters["tab"], section_title=section_title))
            pending_cap = ""
            continue
        if raw.startswith(("### ", "#### ")):
            is_sub = raw.startswith("### ")
            head_raw, _, rest = raw[4 if is_sub else 5 :].partition("\n")
            head_clean = _QA_PREFIX_RE.sub("", _strip_heading_number(head_raw)).strip() or _strip_heading_number(head_raw)
            chunks.append((r"\subsection{" if is_sub else r"\subsubsection{") + _escape_text(head_clean) + "}")
            if rest.strip():
                chunks.append(_render_md_to_ieee_latex(
                    rest.strip(), fig_roots=fig_roots, source_root=source_root, output_dir=output_dir,
                    figure_ledger=figure_ledger, copied_by_src=copied_by_src, used_target_names=used_target_names,
                    manifest_index=manifest_index, warnings=warnings, bib_keys=bib_keys, counters=counters,
                    section_title=section_title, allow_figures=allow_figures, deferred_figures=deferred_figures,
                ))
            continue
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if lines and all(ln.startswith(("- ", "* ")) for ln in lines):
            chunks.append("\\begin{itemize}\n" + "\n".join(r"\item " + _format_inline_text(ln[2:].strip(), bib_keys) for ln in lines) + "\n\\end{itemize}")
        elif lines and all(re.match(r"^\d+[.)]\s+", ln) for ln in lines):
            chunks.append("\\begin{enumerate}\n" + "\n".join(r"\item " + _format_inline_text(re.sub(r"^\d+[.)]\s+", "", ln), bib_keys) for ln in lines) + "\n\\end{enumerate}")
        else:
            chunks.append(_format_inline_text(raw, bib_keys))
    return "\n\n".join(c for c in chunks if c.strip())


def _sanitize_bib_key(raw_key: str, used_keys: set[str], fallback_idx: int) -> str:
    base = re.sub(r"[^A-Za-z0-9_:-]+", "_", raw_key.strip()).strip("_") or f"ref{fallback_idx}"
    key = base
    suffix = 2
    while key in used_keys:
        key = f"{base}_{suffix}"
        suffix += 1
    used_keys.add(key)
    return key


_AUTHOR_PREFIX_ABBREVS = frozenset({"dr", "mr", "mrs", "ms", "prof", "st", "rev", "sir", "fr"})
_TITLE_NONBREAK_ABBREVS = frozenset({
    "e.g", "i.e", "vs", "etc", "dr", "mr", "mrs", "ms", "prof", "fig", "eq", "sec", "vol", "no", "st", "al",
})
_CONF_VENUE_RE = re.compile(
    r"(?:\bproc\.|\bconf\.|\b(?:proceedings|conference|symposium|workshop|meeting|congress|colloquium|"
    r"sigkdd|neurips|icml|cvpr|iccv|eccv|aaai|acl|emnlp|iclr|ijcai|kdd|www|icse)\b)",
    re.I,
)
_JOURNAL_VENUE_RE = re.compile(
    r"(?:\btrans\.|\bj\.\s|\b(?:journal|transactions|letters|review|nature|science|access|"
    r"computation|learning|research|mathematics|optimization|systems|engineering|statistics|"
    r"management|operations|physics|energy|annals|bulletin|quarterly|magazine|communications|"
    r"reports|frontiers|computing|informatics|forecasting)\b)",
    re.I,
)


def _escape_bibtex_value(val: str) -> str:
    clean = re.sub(r"\s+", " ", (val or "").strip())
    clean = (
        clean.replace("\u2013", "--")
        .replace("\u2014", "---")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )
    clean = clean.replace("\\", " ").replace("{", "(").replace("}", ")")
    for ch in ("%", "&", "#", "_"):
        clean = clean.replace(ch, f"\\{ch}")
    return clean


def _normalize_single_author(raw: str) -> str:
    s = re.sub(r"\s+", " ", (raw or "").strip()).strip(",;")
    if not s:
        return ""
    if "," in s:
        last, first = [p.strip() for p in s.split(",", 1)]
        if first and re.fullmatch(r"[A-Z]\.?(?:[\s-]+[A-Z]\.?)*", first):
            first = re.sub(r"\b([A-Z])(?!\.)", r"\1.", first)
        return f"{last}, {first}" if first else last
    s_nodot = s.rstrip(".")
    # Detect GB/T "Surname Initials" (e.g., "Pedregosa F", "Hall J A J", "van der Maaten L", "Zhang S-Y")
    m_gbt = re.fullmatch(
        r"((?:[a-z]{1,4}\s+)*[A-Za-z][A-Za-z'\-]+(?:\s+(?:[a-z]{1,4}\s+)*[A-Za-z][A-Za-z'\-]+)*)\s+"
        r"([A-Z]\.?(?:[\s-]+[A-Z]\.?){0,3})",
        s_nodot,
    )
    if m_gbt:
        surname = m_gbt.group(1).strip()
        if any(len(tok.rstrip(".")) >= 2 for tok in surname.split()):
            initials = re.sub(r"\b([A-Z])(?!\.)", r"\1.", m_gbt.group(2).strip())
            return f"{surname}, {initials}"
    if not re.search(r"\b[A-Z]\.$", s):
        s = s.rstrip(".")
    return s


def _format_bibtex_authors(raw: str) -> str:
    s = re.sub(r"\s+", " ", (raw or "").strip()).strip(",;:")
    if not s:
        return ""
    has_et_al = False
    m_etal = re.search(r"(?:,?\s*(?:and\s+|&\s*)?\bet\s+al\.?|\s*[,，、]?\s*等\.?)\s*$", s, re.I)
    if m_etal:
        has_et_al = True
        s = s[: m_etal.start()].strip().rstrip(",;&.")
    if not s:
        return "others" if has_et_al else ""

    major_parts = [p.strip() for p in re.split(r"\s*;\s*|\s+and\s+|\s*&\s*", s, flags=re.I) if p.strip()]
    authors: list[str] = []
    init_re = re.compile(r"^[A-Z]\.?(?:[\s-]+[A-Z]\.?)*$")
    for seg in major_parts:
        sub = [p.strip() for p in re.split(r"[,，、]+", seg) if p.strip()]
        if not sub:
            continue
        i = 0
        while i < len(sub):
            cur = sub[i]
            if (
                i + 1 < len(sub)
                and init_re.fullmatch(sub[i + 1])
                and not init_re.fullmatch(cur)
                and "." not in cur
                and len(cur.split()) <= 3
            ):
                authors.append(_normalize_single_author(f"{cur}, {sub[i + 1]}"))
                i += 2
            else:
                authors.append(_normalize_single_author(cur))
                i += 1
    authors = [a for a in authors if a]
    if has_et_al:
        authors.append("others")
    return " and ".join(authors)


def _split_author_and_rest(text: str) -> tuple[str, str] | None:
    """Split 'Authors. Title...' at the author boundary without breaking on initials."""
    m_etal = re.search(r"(?:\bet\s+al\.?(?:,)?|\s*等[.。]?)\s+", text, re.I)
    if m_etal:
        author_part = text[: m_etal.end()].strip().rstrip(",")
        rest_part = text[m_etal.end() :].strip()
        if author_part and rest_part:
            return author_part, rest_part

    for m in re.finditer(r"\.\s+", text):
        dot_pos = m.start()
        left = text[: dot_pos + 1].strip()
        right = text[m.end() :].strip()
        if not left or not right:
            continue
        m_tok = re.search(r"([A-Za-z\u4e00-\u9fff][A-Za-z0-9'\-\u4e00-\u9fff]*)\.$", left)
        if not m_tok:
            continue
        tok = m_tok.group(1)
        if len(tok) >= 2:
            if tok.lower() in _AUTHOR_PREFIX_ABBREVS:
                continue
            return left.rstrip("."), right

        if len(tok) == 1 and tok.isupper():
            # Require explicit period on continuing initial ('A.') so titles starting with 'A ' do not stall.
            if re.match(r"^(?:[A-Z]\.(?:\s|$)|and\b|&|et\s+al\b)", right, re.I):
                continue
            parts_sep = re.split(r"(?:[,;]|(?:\s+and\s+)|(?:\s*&\s*))", left[:-1], flags=re.I)
            cur_frag = parts_sep[-1].strip() if parts_sep else ""
            frag_tokens = [t.rstrip(".") for t in cur_frag.split() if t.strip()]
            has_surname_in_frag = any(len(t) >= 2 for t in frag_tokens[:-1])
            has_bare_surname_before_comma = False
            if len(parts_sep) >= 2:
                prefix_before_frag = left[:-1][: len(left[:-1]) - len(cur_frag)].rstrip()
                if prefix_before_frag.endswith(","):
                    prev_seg = parts_sep[-2].strip()
                    if (
                        prev_seg
                        and "." not in prev_seg
                        and re.fullmatch(r"(?:[a-z]{1,4}\s+)*[A-Za-z][A-Za-z'\-]+", prev_seg)
                    ):
                        has_bare_surname_before_comma = True
            if has_surname_in_frag or has_bare_surname_before_comma:
                return left, right
    return None


def _split_title_and_venue(text: str) -> tuple[str, str]:
    """Split 'Title. Venue, Year, ...' into (title, venue_raw)."""
    s = text.strip()
    if not s:
        return "", ""
    for m in re.finditer(r"([.?!])\s+", s):
        punct = m.group(1)
        left = s[: m.start()].strip()
        right = s[m.end() :].strip()
        if not left or not right:
            continue
        if punct == ".":
            m_tail = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)$", left)
            if m_tail and m_tail.group(1).lower() in _TITLE_NONBREAK_ABBREVS:
                continue
        title = left if punct == "." else (left + punct)
        return title.strip(), right.strip()
    parts = [p.strip() for p in s.split(",") if p.strip()]
    if len(parts) >= 2:
        return parts[0], ", ".join(parts[1:])
    return s.rstrip("."), ""


def _parse_venue_details(
    venue_raw: str,
    *,
    gbt_type: str = "",
    preset_year: str = "",
) -> tuple[str, str, str, str, str, str]:
    """Extract (entry_type, venue, year, volume, number, pages) from venue tail."""
    work = re.sub(r"\s+", " ", (venue_raw or "").strip()).lstrip(",.:;/ ")
    year = preset_year
    volume = ""
    number = ""
    pages = ""

    m_vol = re.search(r",?\s*\bvol\.\s*(\d+)\b", work, re.I)
    if m_vol:
        volume = m_vol.group(1)
        work = (work[: m_vol.start()] + work[m_vol.end() :]).strip()
    m_no = re.search(r",?\s*\bno\.\s*(\d+[A-Za-z0-9\-]*)\b", work, re.I)
    if m_no:
        number = m_no.group(1)
        work = (work[: m_no.start()] + work[m_no.end() :]).strip()
    m_pp = re.search(r",?\s*\bpp?\.\s*([A-Za-z]?\d+\s*[-–—]{1,2}\s*[A-Za-z]?\d+|\d+)\b", work, re.I)
    if m_pp:
        pages = m_pp.group(1)
        work = (work[: m_pp.start()] + work[m_pp.end() :]).strip()

    m_gbt_full = re.search(
        r",?\s*\b((?:19|20)\d{2})\b\s*,\s*(\d+)\s*(?:\(([^)]+)\))?\s*[:：,]\s*([A-Za-z]?\d+\s*[-–—]{1,2}\s*[A-Za-z]?\d+|\d+)\.?",
        work,
    )
    if m_gbt_full:
        year = year or m_gbt_full.group(1)
        volume = volume or m_gbt_full.group(2)
        number = number or (m_gbt_full.group(3) or "").strip()
        pages = pages or m_gbt_full.group(4)
        work = (work[: m_gbt_full.start()] + work[m_gbt_full.end() :]).strip()

    if not volume:
        m_vol_no = re.search(
            r",?\s*\b(\d+)\s*\(([^)]+)\)\s*[,:：]\s*([A-Za-z]?\d+\s*[-–—]{1,2}\s*[A-Za-z]?\d+|\d+)\.?",
            work,
        )
        if m_vol_no:
            volume = m_vol_no.group(1)
            number = number or m_vol_no.group(2).strip()
            pages = pages or m_vol_no.group(3)
            work = (work[: m_vol_no.start()] + work[m_vol_no.end() :]).strip()

    if not pages:
        m_yr_pg = re.search(
            r",?\s*\b((?:19|20)\d{2})\b\s*[:：]\s*([A-Za-z]?\d+\s*[-–—]{1,2}\s*[A-Za-z]?\d+|\d+)\.?",
            work,
        )
        if m_yr_pg:
            year = year or m_yr_pg.group(1)
            pages = m_yr_pg.group(2)
            work = (work[: m_yr_pg.start()] + work[m_yr_pg.end() :]).strip()

    if not volume and not pages:
        m_vp = re.search(r",?\s*\b(\d+)\s*[:：]\s*([A-Za-z]?\d+\s*[-–—]{1,2}\s*[A-Za-z]?\d+|\d+)\.?", work)
        if m_vp:
            volume = m_vp.group(1)
            pages = m_vp.group(2)
            work = (work[: m_vp.start()] + work[m_vp.end() :]).strip()

    if not year:
        m_yr = re.search(r"\b((?:19|20)\d{2})\b", work)
        if m_yr:
            year = m_yr.group(1)
    if year:
        work = re.sub(rf",?\s*\(?\b{re.escape(year)}\b\)?\.?", "", work).strip()

    venue = re.sub(r"\s*,\s*,+", ",", work).strip().strip(",;: ")
    if venue.endswith(".") and not re.search(r"(?:[A-Z][a-z]{0,4}|[A-Z])\.$", venue):
        venue = venue.rstrip(".")

    if pages:
        pages = re.sub(r"\s*[-–—]{1,2}\s*", "--", pages.strip())

    gbt_up = gbt_type.upper()
    if gbt_up == "C" or _CONF_VENUE_RE.search(venue):
        entry_type = "inproceedings"
    elif gbt_up == "J" or _JOURNAL_VENUE_RE.search(venue) or (volume and gbt_up not in {"M", "D", "R", "S", "P"}):
        entry_type = "article"
    else:
        entry_type = "misc"

    return entry_type, venue, year, volume, number, pages


def _parse_reference_entries(ref_blocks: list[str], pack: dict[str, Any] | None) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    used_keys: set[str] = set()

    for block in ref_blocks:
        for s in (ln.strip() for ln in block.splitlines() if ln.strip()):
            m = re.match(r"^(?:\[([A-Za-z0-9_-]+)\]|(\d+)[.)]|[-*])\s+(.+)$", s)
            raw_key, body = (m.group(1) or m.group(2), m.group(3).strip()) if m else (None, s)
            if not body or body.casefold() in seen_texts:
                continue
            seen_texts.add(body.casefold())
            cand_key = f"ref{raw_key}" if (raw_key and raw_key.isdigit()) else (raw_key or f"ref{len(entries) + 1}")
            key = _sanitize_bib_key(cand_key, used_keys, len(entries) + 1)

            m_doi = re.search(r"\b(?:DOI\s*[:：]?\s*)?(10\.\d{4,9}/[^\s,;]+)", body, re.I)
            doi = m_doi.group(1).rstrip(".") if m_doi else ""
            work = body
            if doi:
                work = re.sub(r"\b(?:DOI\s*[:：]?\s*)?" + re.escape(doi) + r"\.?", "", work, flags=re.I).strip().rstrip(".,; ")

            author_raw = title_raw = venue_raw = ""
            gbt_type = ""
            preset_year = ""

            m_quoted = re.search(r"[\"“]([^\"”]+)[\"”]", work)
            m_apa = re.match(r"^(.+?)\s*\(((?:19|20)\d{2})[a-z]?\)\.?\s+(.+)$", work)
            m_gbt_tag = re.search(r"\[(J|C|M|D|R|S|P|A|N|Z|EB)(?:/[A-Z]+)?\](?:\s*//|\s*\.)?\s*", work, re.I)

            if m_quoted:
                author_raw = work[: m_quoted.start()].strip().rstrip(",.:;")
                title_raw = m_quoted.group(1).strip().rstrip(",.")
                venue_raw = work[m_quoted.end() :].strip().lstrip(",.:; ")
            elif m_apa:
                author_raw = m_apa.group(1).strip().rstrip(",.:;")
                preset_year = m_apa.group(2)
                title_raw, venue_raw = _split_title_and_venue(m_apa.group(3))
            elif m_gbt_tag:
                gbt_type = m_gbt_tag.group(1).upper()
                before_tag = work[: m_gbt_tag.start()].strip()
                venue_raw = work[m_gbt_tag.end() :].strip()
                split_ar = _split_author_and_rest(before_tag)
                if split_ar is not None:
                    author_raw, title_raw = split_ar
                else:
                    title_raw = before_tag.rstrip(".")
            else:
                split_ar = _split_author_and_rest(work)
                if split_ar is not None:
                    author_raw, rest = split_ar
                    title_raw, venue_raw = _split_title_and_venue(rest)
                else:
                    parts = [p.strip().rstrip(".") for p in work.split(",") if p.strip()]
                    if len(parts) >= 2 and not re.fullmatch(r"(?:19|20)\d{2}", parts[1]):
                        # Keep comma-separated authors ending with 'and <Author>' together
                        author_end = 1
                        for idx_p in range(1, min(len(parts) - 1, 5)):
                            if re.match(r"^and\s+", parts[idx_p], re.I):
                                author_end = idx_p + 1
                                break
                        author_raw = ", ".join(parts[:author_end])
                        title_raw = parts[author_end] if author_end < len(parts) else ""
                        venue_raw = ", ".join(parts[author_end + 1 :])
                    else:
                        title_raw = work.rstrip(".")

            author = _format_bibtex_authors(author_raw)
            title = re.sub(r"\s+", " ", (title_raw or "").strip()).rstrip(".")
            entry_type, venue, year, volume, number, pages = _parse_venue_details(
                venue_raw, gbt_type=gbt_type, preset_year=preset_year,
            )
            if not year:
                m_yr_any = re.search(r"\b((?:19|20)\d{2})\b", work)
                year = m_yr_any.group(1) if m_yr_any else ""

            entries.append({
                "key": key, "text": body, "entry_type": entry_type,
                "author": author, "title": title or body, "venue": venue,
                "volume": volume, "number": number, "pages": pages,
                "year": year, "doi": doi,
            })

    for rec in ((pack or {}).get("literature") or {}).get("records") or []:
        if not isinstance(rec, dict) or not str(rec.get("title") or "").strip():
            continue
        authors_list = [str(a).strip() for a in (rec.get("authors") or []) if str(a).strip()]
        authors_display = ", ".join(authors_list[:4]) or "Unknown Author"
        authors_bib = " and ".join(_normalize_single_author(a) for a in authors_list if _normalize_single_author(a))
        title_s = str(rec["title"]).strip()
        year_s = str(rec.get("year") or "").strip()
        venue_s = str(rec.get("journal") or rec.get("booktitle") or rec.get("venue") or "").strip()
        volume_s = str(rec.get("volume") or "").strip()
        number_s = str(rec.get("number") or rec.get("issue") or "").strip()
        pages_s = re.sub(r"\s*[-–—]{1,2}\s*", "--", str(rec.get("pages") or "").strip())
        doi_s = str(rec.get("doi") or rec.get("citation_id") or "").strip()
        text = f'{authors_display}, "{title_s},"' + (f" {venue_s}," if venue_s else "") + (f" {year_s}." if year_s else ".") + (f" DOI: {doi_s}." if doi_s else "")
        if text.casefold() in seen_texts:
            continue
        seen_texts.add(text.casefold())
        key = _sanitize_bib_key(str(rec.get("id") or f"ref{len(entries) + 1}"), used_keys, len(entries) + 1)
        etype = "article" if rec.get("journal") else ("inproceedings" if rec.get("booktitle") else "misc")
        entries.append({
            "key": key, "text": text, "entry_type": etype,
            "author": authors_bib or authors_display, "title": title_s,
            "venue": venue_s, "volume": volume_s, "number": number_s, "pages": pages_s,
            "year": year_s, "doi": doi_s,
        })
    return entries


def _render_bibtex_database(ref_entries: list[dict[str, Any]]) -> str:
    if not ref_entries:
        return (
            "% Generated by QIMEN IEEE Conference Exporter (cumcm_lab.conference)\n"
            "% No verified references were extracted from the source manuscript or project metadata.\n"
            "% [REFERENCES_TODO]: Add verified peer-reviewed BibTeX entries before submission; never fabricate DOIs.\n"
        )
    blocks = [
        "% Generated by QIMEN IEEE Conference Exporter (cumcm_lab.conference)\n"
        "% Citation keys match main.tex \\cite{} and inline \\bibitem{} entries 1-to-1."
    ]
    for rec in ref_entries:
        etype = rec["entry_type"]
        fields: list[str] = []
        if rec.get("author"):
            fields.append(f"  author = {{{_escape_bibtex_value(rec['author'])}}}")
        fields.append(f"  title = {{{{{_escape_bibtex_value(rec['title'])}}}}}")
        if rec.get("venue"):
            vfield = "journal" if etype == "article" else ("booktitle" if etype == "inproceedings" else "howpublished")
            fields.append(f"  {vfield} = {{{_escape_bibtex_value(rec['venue'])}}}")
        if rec.get("volume"):
            fields.append(f"  volume = {{{_escape_bibtex_value(rec['volume'])}}}")
        if rec.get("number"):
            fields.append(f"  number = {{{_escape_bibtex_value(rec['number'])}}}")
        if rec.get("pages"):
            fields.append(f"  pages = {{{_escape_bibtex_value(rec['pages'])}}}")
        if rec.get("year"):
            fields.append(f"  year = {{{_escape_bibtex_value(rec['year'])}}}")
        if rec.get("doi"):
            fields.append(f"  doi = {{{_escape_bibtex_value(rec['doi'])}}}")
        blocks.append(f"@{etype}{{{rec['key']},\n" + ",\n".join(fields) + "\n}")
    return "\n\n".join(blocks) + "\n"


def _infer_data_nature(
    item: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    pack: dict[str, Any] | None,
) -> str:
    """Return explicit data_nature from manifest/pack if valid; otherwise strictly 'unverified'."""
    proj = manifest.get("project") if isinstance(manifest, dict) and isinstance(manifest.get("project"), dict) else {}
    for cand in (
        (item or {}).get("data_nature"),
        (manifest or {}).get("data_nature") if isinstance(manifest, dict) else None,
        proj.get("data_nature"),
        (pack or {}).get("data_nature"),
    ):
        if isinstance(cand, str) and cand.strip().lower() in _ALLOWED_DATA_NATURES:
            return cand.strip().lower()
    return "unverified"


def _float_matches_any(val: float, is_pct: bool, candidates: list[float]) -> bool:
    for c in candidates:
        if abs(val - c) <= max(1e-4, 1e-4 * abs(c)):
            return True
        if is_pct and 0.0 <= c <= 1.0 and abs(val - c * 100.0) <= 0.05:
            return True
    return False


def _extract_prose_metric_claims(prose_text: str) -> list[tuple[str, str, str]]:
    """Extract (metric_name, raw_value, role['proposed'|'baseline']) from natural English prose."""
    found: list[tuple[str, str, str]] = []
    seen_spans: list[tuple[int, int]] = []

    def _overlaps(span: tuple[int, int]) -> bool:
        return any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans)

    for m in _METRIC_VS_RE.finditer(prose_text):
        seen_spans.append(m.span())
        found.append((m.group(1).strip(), m.group(2).strip(), "proposed"))
        found.append((m.group(1).strip(), m.group(3).strip(), "baseline"))

    for m in _METRIC_PAREN_BASE_RE.finditer(prose_text):
        if _overlaps(m.span()):
            continue
        seen_spans.append(m.span())
        found.append((m.group(1).strip(), m.group(2).strip(), "proposed"))
        found.append((m.group(1).strip(), m.group(3).strip(), "baseline"))

    for m in _METRIC_FROM_TO_RE.finditer(prose_text):
        if _overlaps(m.span()):
            continue
        seen_spans.append(m.span())
        metric = (m.group(1) or m.group(2) or "metric").strip()
        found.append((metric, m.group(3).strip(), "baseline"))
        found.append((metric, m.group(4).strip(), "proposed"))

    for pat in (_METRIC_CLAIM_RE, _METRIC_BARE_RE):
        for m in pat.finditer(prose_text):
            if _overlaps(m.span()):
                continue
            seen_spans.append(m.span())
            prefix_ctx = prose_text[max(0, m.start() - 32) : m.start()]
            role = (
                "baseline"
                if re.search(r"\b(?:baseline|naive|reference|control|benchmark)(?:\s+[a-z0-9-]+){0,2}\s*$", prefix_ctx, re.I)
                else "proposed"
            )
            found.append((m.group(1).strip(), m.group(2).strip(), role))

    return found


def _extract_claim_evidence(
    manifest: dict[str, Any] | None,
    claim_ledger: dict[str, Any] | None,
    pack: dict[str, Any] | None,
    prose_text: str,
    manifest_index: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    claims: list[dict[str, Any]] = []
    table_rows: list[dict[str, str]] = []

    def _add(metric: str, value: Any, src_path: str, nature: str, tier: str, status: str, note: str) -> None:
        claims.append({
            "claim_id": f"CLM-{len(claims) + 1:03d}", "metric_or_claim": metric, "value": value,
            "source_path": src_path, "data_nature": nature, "tier": tier, "status": status, "note": note,
        })

    questions = manifest.get("questions") if isinstance(manifest, dict) and isinstance(manifest.get("questions"), dict) else {}
    for qid, qdata in questions.items():
        if not isinstance(qdata, dict):
            continue
        model_name = str(qdata.get("selected_model") or "").strip()
        exp_id = str(qdata.get("source_experiment") or "unknown")
        q_status = str(qdata.get("status") or "unverified")
        high_warn = any(isinstance(w, dict) and w.get("severity") == "high" and not w.get("resolved") for w in (qdata.get("unresolved_warnings") or []))
        nature = _infer_data_nature(qdata, manifest, pack)
        if q_status == "validated" and qdata.get("baseline_comparison") and (qdata.get("validation") or qdata.get("sensitivity") or qdata.get("robustness")) and not high_warn:
            tier, status = "TIER_1_HEADLINE", "retained"
        elif q_status == "validated" and not high_warn:
            tier, status = "TIER_2_BOUNDED_BODY", "retained"
        else:
            tier, status = "UNVERIFIED", "downgraded"

        # Collect baselines keyed by canonical metric name so table pairs Proposed vs Baseline cleanly.
        q_baselines: dict[str, float] = {}
        base_comp = qdata.get("baseline_comparison")
        if isinstance(base_comp, dict):
            for bk, bv in base_comp.items():
                if _is_number(bv):
                    b_canon, _ = _canonical_metric_key(str(bk))
                    q_baselines[b_canon] = float(bv)
                    bv_str = _format_num(bv)
                    _add(
                        f"{qid} baseline {bk} = {bv_str}", bv,
                        f"results-manifest.json#questions.{qid}.baseline_comparison.{bk}",
                        nature, tier, status,
                        f"Baseline comparison for {exp_id} ({model_name or 'model'}); status={q_status}.",
                    )

        metric_maps = [(f, qdata[f]) for f in ("metrics", "key_results", "primary_results", "rank_stability") if isinstance(qdata.get(f), dict)]
        if _is_number(qdata.get("objective_value")):
            metric_maps.append(("objective", {"objective_value": qdata["objective_value"]}))

        q_delta_pct: float | None = None
        for _, mapping in metric_maps:
            for k, v in mapping.items():
                if not _is_number(v):
                    continue
                k_low = str(k).lower()
                if k_low in {"delta_pct", "improvement_pct"}:
                    q_delta_pct = float(v)
                else:
                    c_key, is_b = _canonical_metric_key(str(k))
                    if is_b and c_key not in q_baselines:
                        q_baselines[c_key] = float(v)

        task_label = _humanize_task_label(str(qid), qdata)
        for field, mapping in metric_maps:
            for k, v in mapping.items():
                if not _is_number(v):
                    continue
                v_str = _format_num(v)
                src_p = f"results-manifest.json#questions.{qid}.{k}" if field == "objective" else f"results-manifest.json#questions.{qid}.{field}.{k}"
                _add(f"{qid} {k} = {v_str}", v, src_p, nature, tier, status, f"Experiment {exp_id} ({model_name or 'model'}); status={q_status}.")
                c_key, is_b = _canonical_metric_key(str(k))
                if is_b or str(k).lower() in {"delta_pct", "improvement_pct"}:
                    continue
                base_val = q_baselines.get(c_key)
                row_delta: float | None = None
                if base_val is not None and q_delta_pct is not None and base_val != 0.0:
                    computed_pct = (float(v) - float(base_val)) / abs(float(base_val)) * 100.0
                    if abs(computed_pct - q_delta_pct) <= 1.0:
                        row_delta = q_delta_pct
                table_rows.append({
                    "task": task_label,
                    "model": model_name,
                    "metric": _humanize_metric_name(str(k)),
                    "proposed": v_str,
                    "baseline": _format_num(base_val) if base_val is not None else "---",
                    "improvement": _format_improvement(str(k), float(v), base_val, row_delta),
                })

    results_list = manifest.get("results") if isinstance(manifest, dict) and isinstance(manifest.get("results"), list) else []
    for idx_r, row in enumerate(results_list, start=1):
        if not isinstance(row, dict):
            continue
        qid = _extract_row_question_id(row, idx_r)
        metric = str(row.get("metric") or row.get("name") or "metric")
        val = row.get("value")
        if not _is_number(val):
            continue
        v_str = _format_num(val)
        verified = bool(row.get("verified"))
        base_val = row.get("baseline_value") if _is_number(row.get("baseline_value")) else None
        has_base = base_val is not None
        tier, status = (
            ("TIER_1_HEADLINE", "retained") if (verified and has_base)
            else ("TIER_2_BOUNDED_BODY", "retained") if verified
            else ("UNVERIFIED", "downgraded")
        )
        nature = _infer_data_nature(row, manifest, pack)
        exp_id = str(row.get("experiment_id") or f"results[{idx_r - 1}]")
        model_label = str(row.get("model") or row.get("selected_model") or row.get("method") or "").strip()
        _add(f"{qid} {metric} = {v_str}", val, f"results-manifest.json#results[{idx_r - 1}].value", nature, tier, status, f"Experiment {exp_id}; verified={verified}.")
        if base_val is not None:
            b_str = _format_num(base_val)
            _add(
                f"{qid} baseline {metric} = {b_str}", base_val,
                f"results-manifest.json#results[{idx_r - 1}].baseline_value",
                nature, tier, status, f"Baseline for {exp_id}; verified={verified}.",
            )
        delta_pct = row.get("delta_pct") if _is_number(row.get("delta_pct")) else None
        table_rows.append({
            "task": _humanize_task_label(qid),
            "model": model_label,
            "metric": _humanize_metric_name(metric),
            "proposed": v_str,
            "baseline": _format_num(base_val) if base_val is not None else "---",
            "improvement": _format_improvement(metric, float(val), float(base_val) if base_val is not None else None, delta_pct),
        })

    for row in (claim_ledger.get("claims") if isinstance(claim_ledger, dict) and isinstance(claim_ledger.get("claims"), list) else []):
        if not isinstance(row, dict):
            continue
        vstat = str(row.get("verification_status") or "unsupported")
        tier, status = (
            ("TIER_1_HEADLINE", "retained") if vstat == "verified"
            else ("TIER_2_BOUNDED_BODY", "downgraded") if vstat == "partially_supported"
            else ("UNVERIFIED", "dropped")
        )
        src_ref = str(row.get("source_experiment") or "claim-ledger.json")
        _add(
            str(row.get("claim_text") or row.get("claim_id") or "claim"), None,
            f"results-manifest.json#claim_ledger:{src_ref}" if manifest else "manuscript_only_unreproduced",
            _infer_data_nature(row, manifest, pack), tier, status, f"Imported from claim-ledger.json ({vstat}).",
        )

    seen_ms: set[tuple[str, str, str]] = set()
    for m_name, m_val, role in _extract_prose_metric_claims(prose_text):
        canon, _ = _canonical_metric_key(m_name)
        sig = (canon, m_val, role)
        if sig in seen_ms:
            continue
        num, is_pct = _parse_numeric_token(m_val)
        if num is None:
            continue
        matched = False
        mismatch_note = "Metric appears in manuscript text without matching reproducible entry in results-manifest.json."
        if manifest:
            if role == "baseline":
                scoped_base = manifest_index["by_canon"].get((canon, True), [])
                if scoped_base:
                    matched = _float_matches_any(num, is_pct, scoped_base)
                    if not matched:
                        mismatch_note = (
                            f"Baseline value {m_val} for {m_name} conflicts with results-manifest.json "
                            f"baseline value(s) {[round(x, 6) for x in scoped_base]}."
                        )
                else:
                    matched = _float_matches_any(num, is_pct, manifest_index["baseline"])
                    if not matched:
                        mismatch_note = (
                            f"Baseline value {m_val} for {m_name} is not backed by any baseline entry in results-manifest.json."
                        )
            else:
                scoped_prop = manifest_index["by_canon"].get((canon, False), [])
                if scoped_prop:
                    matched = _float_matches_any(num, is_pct, scoped_prop)
                    if not matched:
                        mismatch_note = (
                            f"Proposed value {m_val} for {m_name} conflicts with results-manifest.json "
                            f"value(s) {[round(x, 6) for x in scoped_prop]}."
                        )
                else:
                    matched = _float_matches_any(num, is_pct, manifest_index["primary"] or manifest_index["all"])
        if matched:
            continue
        seen_ms.add(sig)
        label = f"{m_name} (baseline) = {m_val}" if role == "baseline" else f"{m_name} = {m_val}"
        _add(label, m_val, "manuscript_only_unreproduced", "unverified", "UNVERIFIED", "downgraded", mismatch_note)

    return claims, table_rows


def _build_manifest_results_table(table_rows: list[dict[str, str]], tab_idx: int) -> str:
    has_model = any(r.get("model") for r in table_rows)
    has_base = any(r.get("baseline") not in {"", "---"} for r in table_rows)
    if has_model and has_base:
        header = "| Task | Model | Metric | Proposed | Baseline | Improvement |"
        sep = "| --- | --- | --- | --- | --- | --- |"
        body = [f"| {r['task']} | {r['model'] or '---'} | {r['metric']} | {r['proposed']} | {r['baseline']} | {r['improvement']} |" for r in table_rows]
        caption = "Quantitative Performance Comparison Between Proposed Models and Baselines"
    elif has_base:
        header = "| Task | Metric | Proposed | Baseline | Improvement |"
        sep = "| --- | --- | --- | --- | --- |"
        body = [f"| {r['task']} | {r['metric']} | {r['proposed']} | {r['baseline']} | {r['improvement']} |" for r in table_rows]
        caption = "Quantitative Performance Comparison Between Proposed Models and Baselines"
    elif has_model:
        header = "| Task | Model | Metric | Value |"
        sep = "| --- | --- | --- | --- |"
        body = [f"| {r['task']} | {r['model'] or '---'} | {r['metric']} | {r['proposed']} |" for r in table_rows]
        caption = "Verified Quantitative Evaluation Metrics Across Modeling Tasks"
    else:
        header = "| Task | Metric | Value |"
        sep = "| --- | --- | --- |"
        body = [f"| {r['task']} | {r['metric']} | {r['proposed']} |" for r in table_rows]
        caption = "Verified Quantitative Evaluation Metrics Across Modeling Tasks"
    return _ieee_table_to_latex("\n".join([header, sep, *body]), caption, tab_idx)


def audit_tex_language(tex_text: str) -> dict[str, Any]:
    """Scan generated LaTeX for leftover CJK characters, placeholders, and slogans."""
    cjk_count = 0
    cjk_snippets: list[dict[str, Any]] = []
    ungrounded: list[str] = []
    non_comment_lines: list[str] = []
    for lineno, line in enumerate(tex_text.splitlines(), start=1):
        if line.lstrip().startswith("%"):
            continue
        non_comment_lines.append(line)
        hits = _CJK_RE.findall(line)
        if hits:
            cjk_count += len(hits)
            if len(cjk_snippets) < 20:
                cjk_snippets.append({"line": lineno, "snippet": line.strip()[:120]})
        for pat in _SLOGAN_PATTERNS:
            for m in pat.finditer(line):
                tok = m.group(0).strip()
                if tok and tok not in ungrounded:
                    ungrounded.append(tok)
        if _WORKFLOW_LINE_RE.search(line) and line.strip()[:80] not in ungrounded:
            ungrounded.append(line.strip()[:80])

    unresolved = sorted(set(_TEMPLATE_TOKEN_RE.findall(tex_text)))
    placeholders = sorted({
        f"[{m.group(1).replace(chr(92) + '_', '_')}]"
        for m in _TODO_TOKEN_RE.finditer("\n".join(non_comment_lines))
    })
    return {
        "cjk_count": cjk_count, "cjk_snippets": cjk_snippets,
        "unresolved_template_tokens": unresolved, "template_placeholders": placeholders,
        "ungrounded_slogans": ungrounded,
        "clean_english": bool(cjk_count == 0 and not unresolved and not ungrounded),
    }


def _compute_claims_verified(
    claim_evidence: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    *,
    has_manifest: bool,
) -> tuple[bool, int]:
    unverified = [
        c for c in claim_evidence
        if isinstance(c, dict) and (
            c.get("data_nature") == "unverified"
            or c.get("tier") == "UNVERIFIED"
            or c.get("source_path") == "manuscript_only_unreproduced"
            or c.get("status") in {"downgraded", "dropped"}
        )
    ]
    fig_mismatches = [w for w in warnings if isinstance(w, dict) and w.get("code") == "FIGURE_MANIFEST_MISMATCH"]
    verified_flag = bool(has_manifest and not unverified and not fig_mismatches)
    return verified_flag, len(unverified)


def _build_submission_todos(
    language_audit: dict[str, Any],
    claim_evidence: list[dict[str, Any]],
    figure_ledger: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> list[dict[str, str]]:
    todos = [
        {"item": "author_names", "required": "mandatory", "action": "Replace [AUTHOR_NAME_TBD] with verified author names in final submission order."},
        {"item": "affiliations", "required": "mandatory", "action": "Replace [AFFILIATION_TBD] with official institutional affiliations and locations."},
        {"item": "emails", "required": "mandatory", "action": "Replace [EMAIL_TBD] with verified author contact emails."},
        {"item": "funding", "required": "mandatory", "action": "Add verified grant/funding acknowledgments if applicable, or explicitly omit if unfunded."},
        {"item": "target_venue_and_page_limit", "required": "mandatory", "action": "Confirm target IEEE conference CFP, anonymity policy, and page limit (no acceptance or EI indexing is claimed)."},
    ]
    if any(w.get("code") == "KEYWORDS_TODO_OR_NON_ENGLISH" for w in warnings):
        todos.append({
            "item": "keywords",
            "required": "required_before_submission",
            "action": "Replace [KEYWORDS_TODO] (or dropped non-English terms) with 3-5 verified English IEEE Index Terms.",
        })
    if any(w.get("code") == "REFERENCES_MISSING" for w in warnings):
        todos.append({
            "item": "references",
            "required": "required_before_submission",
            "action": "Populate references.bib and main.tex with verified peer-reviewed references; never fabricate DOIs.",
        })
    if any(w.get("code") == "FIGURE_MANIFEST_MISMATCH" for w in warnings):
        todos.append({
            "item": "figure_manifest_mismatch",
            "required": "required_before_submission",
            "action": "Resolve conflicting metric values between copied figure *.manifest.json files and results-manifest.json.",
        })
    if any(w.get("code") == "SYNTHETIC_DEMO_DATA_USED" for w in warnings):
        todos.append({
            "item": "synthetic_demo_disclosure",
            "required": "required_before_submission",
            "action": "Disclose explicitly that reported metrics originate from synthetic demonstration data (data_nature='synthetic_demo') or replace with verified empirical runs.",
        })
    if language_audit["cjk_count"] > 0:
        todos.append({
            "item": "english_translation_completion", "required": "required_before_submission",
            "action": f"Translate remaining {language_audit['cjk_count']} CJK character(s) in main.tex into academic English.",
        })
    if any(c["source_path"] == "manuscript_only_unreproduced" for c in claim_evidence):
        todos.append({
            "item": "reproduce_unverified_metrics", "required": "recommended",
            "action": "Back manuscript-only metrics (including baseline values) with reproducible runs in results-manifest.json or qualify/remove them.",
        })
    if any(f["status"] == "dropped_or_missing" for f in figure_ledger):
        todos.append({
            "item": "missing_figures", "required": "required_before_submission",
            "action": "Supply missing figure files listed in figure_ledger or remove stale figure references.",
        })
    return todos


def _compile_conference_tex(output_dir: Path, tex_path: Path, compile_pdf: bool) -> dict[str, Any]:
    base = {"compiler": None, "exit_code": None, "pdf_path": None, "pdf_sha256": None, "log_path": None}
    if not compile_pdf:
        return {"status": "COMPILE_SKIPPED", **base}
    candidates: list[tuple[str, str]] = []
    for name in ("latexmk", "pdflatex", "xelatex"):
        binary = shutil.which(name)
        if not binary:
            continue
        if name == "latexmk" and shutil.which("perl") is None:
            continue
        candidates.append((name, binary))
    if not candidates:
        return {"status": "COMPILER_UNAVAILABLE", **base, "detail": "No runnable latexmk/pdflatex/xelatex binary found on PATH."}

    last_result: dict[str, Any] = {"status": "COMPILE_FAILED", **base}
    for name, binary in candidates:
        for stale in ("main.aux", "main.bbl", "main.blg", "main.log", "main.out", "main.pdf"):
            stale_path = output_dir / stale
            if stale_path.is_file():
                stale_path.unlink(missing_ok=True)
        cmd = (
            [binary, "-pdf", "-interaction=nonstopmode", "-halt-on-error", tex_path.name]
            if name == "latexmk" else [binary, "-interaction=nonstopmode", "-halt-on-error", tex_path.name]
        )
        last_proc: subprocess.CompletedProcess[str] | None = None
        try:
            for _ in range(1 if name == "latexmk" else 2):
                last_proc = subprocess.run(
                    cmd, cwd=output_dir, check=False, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=120,
                )
                if last_proc.returncode != 0:
                    break
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_result = {"status": "COMPILE_FAILED", **base, "compiler": name, "exit_code": -1, "detail": str(exc)}
            continue
        log_file = output_dir / "main.log"
        if not log_file.is_file() and last_proc is not None:
            log_file = write_text(output_dir / "compile.log", (last_proc.stdout or "") + "\n" + (last_proc.stderr or ""))
        pdf_file = output_dir / "main.pdf"
        has_pdf = pdf_file.is_file() and pdf_file.stat().st_size > 0
        exit_code = last_proc.returncode if last_proc is not None else -1
        ok = exit_code == 0 and has_pdf
        last_result = {
            "status": "COMPILE_SUCCESS" if ok else "COMPILE_FAILED", "compiler": name, "exit_code": exit_code,
            "pdf_path": "main.pdf" if has_pdf else None,
            "pdf_sha256": sha256_file(pdf_file) if has_pdf else None,
            "log_path": log_file.name if log_file.is_file() else None,
        }
        if ok:
            return last_result
    return last_result


def _render_audit_markdown(payload: dict[str, Any]) -> str:
    lang, comp = payload["language_audit"], payload["compilation"]
    warnings = payload.get("warnings") or []
    lines = [
        "# IEEE Conference Conversion Audit Ledger", "",
        f"- **Generated (UTC)**: `{payload['generated_at']}`",
        f"- **Source Mode**: `{payload['source_mode']}`",
        f"- **Title**: {payload['title']}",
        f"- **Main LaTeX SHA-256**: `{payload['main_tex_sha256']}`",
        f"- **BibTeX Database**: `references.bib` (`{payload['references_bib_sha256'][:16]}`, mode: `{payload['bibliography_mode']}`)",
        f"- **All Claims Verified**: `{payload['all_claims_verified']}` (unverified claims: `{payload['unverified_claims_count']}`)",
        f"- **Audit Warnings**: `{len(warnings)}`",
        f"- **Compilation Status**: `{comp['status']}`",
        f"- **Clean English Check**: `{lang['clean_english']}` (CJK count: `{lang['cjk_count']}`)", "",
        "## 1. Section Mapping", "", "| Original Heading | Conference Section | Action | Reason |", "| --- | --- | --- | --- |",
    ]
    lines.extend(f"| {r['original_heading']} | {r['conference_section'] or '—'} | `{r['action']}` | {r['reason']} |" for r in payload["section_map"])
    lines.extend(["", "## 2. Claim & Evidence Ledger", "", "| Claim ID | Metric / Claim | Source Path | Data Nature | Tier | Status |", "| --- | --- | --- | --- | --- | --- |"])
    lines.extend(f"| `{r['claim_id']}` | {r['metric_or_claim']} | `{r['source_path']}` | `{r['data_nature']}` | `{r['tier']}` | `{r['status']}` |" for r in payload["claim_evidence"])
    lines.extend(["", "## 3. Figure Ledger", "", "| Original Path | Target Relative Path | Layout | SHA-256 | Manifest Check | Caption | Rationale |", "| --- | --- | --- | --- | --- | --- | --- |"])
    lines.extend(
        f"| `{r['original_path']}` | `{r['target_relative_path'] or '—'}` | `{r.get('layout') or '—'}` | "
        f"`{(r['sha256'] or '—')[:16]}` | `{r.get('manifest_status') or '—'}` | {r['caption']} | `{r['rationale']}` |"
        for r in payload["figure_ledger"]
    )
    lines.extend(["", "## 4. Warnings & Cross-Verification Alerts", ""])
    if warnings:
        lines.extend(f"- **`{w['code']}`** ({w['severity']}): {w['detail']}" for w in warnings)
    else:
        lines.append("- None.")
    lines.extend([
        "", "## 5. Language & Boilerplate Audit", "",
        f"- **CJK Character Count**: `{lang['cjk_count']}`",
        f"- **Unresolved Template Tokens**: `{lang['unresolved_template_tokens']}`",
        f"- **Author Placeholders / TODOs**: `{lang['template_placeholders']}`",
        f"- **Ungrounded Slogans**: `{lang['ungrounded_slogans']}`", "",
        "## 6. Mandatory Author Submission TODOs", "",
    ])
    lines.extend(f"- **`{t['item']}`** ({t['required']}): {t['action']}" for t in payload["submission_todos"])
    return "\n".join(lines) + "\n"


_LATEX_CITE_RE = re.compile(r"(?:~|\s)*\\cite[a-zA-Z]*(?:\[[^\]]*\])?\{[^}]*\}")


def _strip_citations_from_text(text: str) -> str:
    """Remove \\cite{...} commands cleanly while preserving math spans and spacing."""
    parts = re.split(r"(\$[^$]+\$)", text)
    for i in range(0, len(parts), 2):
        cleaned = _LATEX_CITE_RE.sub("", parts[i])
        cleaned = re.sub(r"\(\s*\)", "", cleaned)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        parts[i] = cleaned
    return "\n".join(ln.lstrip(" \t") for ln in "".join(parts).splitlines()).strip()


def _format_ref_group(labels: list[str], singular: str, plural: str) -> str:
    if len(labels) == 1:
        return f"{singular}~\\ref{{{labels[0]}}}"
    if len(labels) == 2:
        return f"{plural}~\\ref{{{labels[0]}}} and \\ref{{{labels[1]}}}"
    head = ", ".join(f"\\ref{{{lbl}}}" for lbl in labels[:-1])
    return f"{plural}~{head}, and \\ref{{{labels[-1]}}}"


def _ensure_section_float_cross_references(sec_chunks: list[str]) -> list[str]:
    """Ensure every figure and table defined in Section IV is explicitly cross-referenced in prose."""
    flat_blocks: list[str] = []
    for chunk in sec_chunks:
        for blk in chunk.split("\n\n"):
            if blk.strip():
                flat_blocks.append(blk.strip())
    if not flat_blocks:
        return sec_chunks

    sec_text = "\n\n".join(flat_blocks)
    fig_labels = list(dict.fromkeys(re.findall(r"\\label\{(fig:[^}]+)\}", sec_text)))
    tab_labels = list(dict.fromkeys(re.findall(r"\\label\{(tab:[^}]+)\}", sec_text)))
    if not fig_labels and not tab_labels:
        return sec_chunks

    referenced = set(re.findall(r"\\(?:auto|c|C)?ref\{([^}]+)\}", sec_text))
    missing_figs = [lbl for lbl in fig_labels if lbl not in referenced]
    missing_tabs = [lbl for lbl in tab_labels if lbl not in referenced]
    if not missing_figs and not missing_tabs:
        return sec_chunks

    if missing_figs and missing_tabs:
        fig_s = _format_ref_group(missing_figs, "Fig.", "Figs.")
        tab_s = _format_ref_group(missing_tabs, "Table", "Tables")
        xref = (
            f"As shown in {fig_s} and summarized in {tab_s}, "
            "the empirical evaluation details the comparative performance of the proposed formulation against the baselines."
        )
    elif missing_figs:
        fig_s = _format_ref_group(missing_figs, "Fig.", "Figs.")
        xref = (
            f"As shown in {fig_s}, "
            "the visual diagnostics illustrate the quantitative behavior of the evaluated models."
        )
    else:
        tab_s = _format_ref_group(missing_tabs, "Table", "Tables")
        xref = (
            f"As summarized in {tab_s}, "
            "the quantitative metrics document the comparative performance across the evaluated tasks."
        )

    last_prose_idx: int | None = None
    for idx, blk in enumerate(flat_blocks):
        if blk.startswith((r"\begin{figure", r"\begin{table", r"\subsection{", r"\subsubsection{")):
            continue
        last_prose_idx = idx

    if last_prose_idx is None:
        return [xref, *flat_blocks]

    target_blk = flat_blocks[last_prose_idx]
    if target_blk.startswith(r"\begin{") or target_blk.endswith((r"\end{itemize}", r"\end{enumerate}", r"\end{equation}")):
        flat_blocks.insert(last_prose_idx + 1, xref)
    else:
        sep = " " if target_blk[-1] in ".!?" else ". "
        flat_blocks[last_prose_idx] = target_blk + sep + xref
    return flat_blocks


def convert_to_ieee_conference(
    source: Path | str, output_dir: Path | str | None = None, *,
    title: str | None = None, results_path: Path | str | None = None,
    figures_dir: Path | str | None = None, compile_pdf: bool = False, overwrite: bool = False,
) -> dict[str, Any]:
    """Convert a QIMEN competition project or Markdown manuscript into an IEEE conference package."""
    src_path = Path(source).expanduser().resolve()
    out_dir = _ensure_external_output_dir(Path(output_dir) if output_dir is not None else (src_path.parent / "conference_ieee"))
    if out_dir.exists():
        if out_dir.is_file():
            raise ValueError(f"OUTPUT_PATH_IS_FILE: {out_dir}")
        if any(out_dir.iterdir()) and not overwrite:
            raise FileExistsError(f"OUTPUT_DIR_NOT_EMPTY: {out_dir} (pass overwrite=True to replace)")
    out_dir.mkdir(parents=True, exist_ok=True)

    disc = _discover_inputs(src_path, Path(results_path) if results_path else None, Path(figures_dir) if figures_dir else None)
    raw_md, manifest, pack, claim_ledger = disc["md_path"].read_text(encoding="utf-8"), disc["manifest"], disc["pack"], disc["claim_ledger"]
    preamble_md, parsed_sections = _split_top_level_sections(raw_md)
    m_h1 = re.search(r"(?m)^#\s+(.+)$", preamble_md)
    resolved_title = (
        (title or "").strip() or (m_h1.group(1).strip() if m_h1 else "")
        or str((pack or {}).get("title") or "").strip()
        or str(((manifest or {}).get("project") or {}).get("name") or "").strip() or disc["md_path"].stem
    ).strip("*").strip()

    buckets: dict[str, list[tuple[str, str]]] = {k: [] for k, _ in SECTION_ORDER}
    buckets["abstract"], buckets["references"] = [], []
    section_map: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    raw_keywords = ""
    for line in preamble_md.splitlines():
        m_kw = _KW_LINE_RE.match(line)
        if m_kw and not raw_keywords:
            raw_keywords = m_kw.group(1).strip()

    for raw_heading, content in parsed_sections:
        target, action, reason = _classify_heading(raw_heading)
        if target is None:
            section_map.append({"original_heading": raw_heading, "conference_section": None, "action": action, "reason": reason})
            continue
        if target == "abstract":
            kept: list[str] = []
            for line in content.splitlines():
                m_kw = _KW_LINE_RE.match(line)
                if m_kw and not raw_keywords:
                    raw_keywords = m_kw.group(1).strip()
                else:
                    kept.append(line)
            content = "\n".join(kept).strip()
        buckets[target].append((raw_heading, content))
        section_map.append({"original_heading": raw_heading, "conference_section": SECTION_ROMAN_TITLES[target], "action": action, "reason": reason})

    sec_counts: dict[str, int] = {}
    for row in section_map:
        if row["conference_section"]:
            sec_counts[row["conference_section"]] = sec_counts.get(row["conference_section"], 0) + 1
    for row in section_map:
        if row["conference_section"] and sec_counts.get(row["conference_section"], 0) > 1 and row["action"] == "kept":
            row["action"] = "merged"

    ref_entries = _parse_reference_entries([c for _, c in buckets["references"]], pack)
    bib_keys = {r["key"] for r in ref_entries}
    if not ref_entries:
        warnings.append({
            "code": "REFERENCES_MISSING",
            "severity": "medium",
            "detail": "No references were found in the source manuscript or project metadata; references.bib contains an honest placeholder comment.",
        })

    # Clean kept prose before scanning quantitative claims (excludes dropped boilerplate and fenced code).
    kept_prose_parts = [_clean_content_text(c, manifest) for k in ("abstract", *(s for s, _ in SECTION_ORDER)) for _, c in buckets[k]]
    manifest_index = _build_manifest_metric_index(manifest)
    claim_evidence, manifest_table_rows = _extract_claim_evidence(
        manifest, claim_ledger, pack, "\n\n".join(kept_prose_parts), manifest_index,
    )
    proj_meta = manifest.get("project") if isinstance(manifest, dict) and isinstance(manifest.get("project"), dict) else {}
    uses_synthetic_demo = any(c.get("data_nature") == "synthetic_demo" for c in claim_evidence) or any(
        isinstance(v, str) and v.strip().lower() == "synthetic_demo"
        for v in (
            (manifest or {}).get("data_nature") if isinstance(manifest, dict) else None,
            proj_meta.get("data_nature"),
            (pack or {}).get("data_nature") if isinstance(pack, dict) else None,
        )
    )
    if uses_synthetic_demo:
        warnings.append({
            "code": "SYNTHETIC_DEMO_DATA_USED",
            "severity": "medium",
            "detail": (
                "Source manifest declares data_nature='synthetic_demo'; reported metrics come from "
                "synthetic demonstration data rather than measured or official empirical datasets."
            ),
        })

    figure_ledger: list[dict[str, Any]] = []
    copied_by_src: dict[str, dict[str, Any]] = {}
    used_target_names: set[str] = set()
    counters = {"fig": 0, "tab": 0}
    deferred_abstract_figs: list[str] = []
    render_kw: dict[str, Any] = dict(
        fig_roots=disc["fig_roots"], source_root=disc["source_root"], output_dir=out_dir,
        figure_ledger=figure_ledger, copied_by_src=copied_by_src, used_target_names=used_target_names,
        manifest_index=manifest_index, warnings=warnings, bib_keys=bib_keys, counters=counters,
    )

    abstract_md = _strip_citations_from_text(_clean_content_text("\n\n".join(c for _, c in buckets["abstract"]), manifest))
    if abstract_md:
        abstract_tex = _strip_citations_from_text(
            _render_md_to_ieee_latex(
                abstract_md, section_title="Abstract", allow_figures=False,
                deferred_figures=deferred_abstract_figs, **render_kw,
            )
        )
    else:
        abstract_tex = _escape_text("[ABSTRACT_TODO: Summarize motivation, methodology, verified quantitative findings, and scope limits.]")

    en_keywords, cjk_keywords = _extract_keywords_from_raw(raw_keywords)
    if en_keywords:
        keywords = ", ".join(en_keywords)
        if cjk_keywords:
            warnings.append({
                "code": "KEYWORDS_TODO_OR_NON_ENGLISH",
                "severity": "medium",
                "detail": f"Dropped {len(cjk_keywords)} non-English keyword(s) and retained only verified English keywords; review IEEE Index Terms before submission.",
            })
    else:
        keywords = "[KEYWORDS_TODO]"
        detail = (
            "Source keywords contained only non-English (CJK) terms; replaced with honest [KEYWORDS_TODO] placeholder instead of fabricating keywords."
            if cjk_keywords
            else "No keywords were found in the source manuscript; inserted honest [KEYWORDS_TODO] placeholder instead of fabricating keywords."
        )
        warnings.append({"code": "KEYWORDS_TODO_OR_NON_ENGLISH", "severity": "medium", "detail": detail})

    body_parts: list[str] = []
    for key, sec_title in SECTION_ORDER:
        body_parts.append(f"\\section{{{_escape_text(sec_title)}}}")
        sec_chunks: list[str] = []
        items = buckets[key]
        for orig_h, raw_c in items:
            work_c = raw_c
            is_memo = False
            if key == "conclusion":
                is_memo, work_c = _format_policy_memo(orig_h, raw_c)
            cleaned = _clean_content_text(work_c, manifest)
            if not cleaned:
                continue
            if is_memo and (sec_chunks or len(items) > 1):
                sec_chunks.append(r"\subsection{Policy and Management Implications}")
            elif len(items) > 1 and key in {"methodology", "experiments"}:
                sub_h = _QA_PREFIX_RE.sub("", _strip_heading_number(orig_h)).strip()
                if sub_h and sub_h.casefold() != sec_title.casefold():
                    sec_chunks.append(f"\\subsection{{{_escape_text(sub_h)}}}")
            rendered = _render_md_to_ieee_latex(cleaned, section_title=sec_title, **render_kw)
            if rendered:
                sec_chunks.append(rendered)

        if key == "introduction" and r"\begin{itemize}" not in "\n".join(sec_chunks):
            if manifest and isinstance(manifest.get("questions"), dict) and manifest["questions"]:
                models_s = ", ".join(
                    f"{_humanize_task_label(str(q), d)} ({d.get('selected_model', 'proposed model')})"
                    for q, d in manifest["questions"].items() if isinstance(d, dict)
                )
                contrib = [
                    r"\item Formulates a unified quantitative framework integrating " + _escape_text(models_s) + ".",
                    r"\item Evaluates proposed methods against explicit baselines under reproducible experimental records.",
                    r"\item Reports sensitivity boundaries and modeling limitations without overclaiming optimality or causality.",
                ]
                sec_chunks.append("The verifiable contributions of this paper are summarized as follows:\n\\begin{itemize}\n" + "\n".join(contrib) + "\n\\end{itemize}")
            else:
                sec_chunks.append(_escape_text("[CONTRIBUTIONS_TODO: Add bulleted verifiable contributions grounded in reproducible evidence.]"))
        elif key == "related_work" and not sec_chunks:
            if ref_entries:
                cites = ",".join(r["key"] for r in ref_entries[:5])
                sec_chunks.append(f"Prior studies relevant to this problem include \\cite{{{cites}}}. " + _escape_text("[RELATED_WORK_TODO: Expand critical synthesis comparing existing methods and open gaps.]"))
            else:
                sec_chunks.append(_escape_text("[RELATED_WORK_TODO: Add a grounded review of peer-reviewed prior work; never fabricate citations or DOIs.]"))
        elif key == "experiments":
            if deferred_abstract_figs:
                sec_chunks.extend(deferred_abstract_figs)
            if manifest_table_rows:
                counters["tab"] += 1
                sec_chunks.append(_build_manifest_results_table(manifest_table_rows, counters["tab"]))
            for qid, qdata in (manifest.get("questions") if isinstance(manifest, dict) and isinstance(manifest.get("questions"), dict) else {}).items():
                if not isinstance(qdata, dict):
                    continue
                for fig in qdata.get("figures") or []:
                    if not isinstance(fig, dict) or not fig.get("path"):
                        continue
                    r_src = _resolve_figure(str(fig["path"]), disc["fig_roots"])
                    if r_src is not None and str(r_src.resolve()) in copied_by_src:
                        continue
                    counters["fig"] += 1
                    f_idx = counters["fig"]
                    cap = str(fig.get("caption") or f"Quantitative evaluation figure for {_humanize_task_label(str(qid), qdata)}")
                    fig_info = _register_figure(
                        str(fig["path"]), cap, disc["fig_roots"], disc["source_root"], out_dir,
                        figure_ledger, copied_by_src, used_target_names, manifest_index, warnings,
                    )
                    if fig_info:
                        sec_chunks.append(_render_figure_latex(fig_info, cap, f_idx))
            sec_chunks = _ensure_section_float_cross_references(sec_chunks)
        elif key == "sensitivity_limitations":
            limits = [
                f"{_humanize_task_label(str(q), d)}: {lim}"
                for q, d in (manifest.get("questions") if isinstance(manifest, dict) and isinstance(manifest.get("questions"), dict) else {}).items()
                if isinstance(d, dict) for lim in (d.get("limitations") or [])
            ]
            if limits:
                sec_chunks.append("\\subsection{Documented Scope Boundaries}\n\\begin{itemize}\n" + "\n".join(r"\item " + _escape_text(x) for x in limits) + "\n\\end{itemize}")
            elif not sec_chunks:
                sec_chunks.append(_escape_text("[SENSITIVITY_AND_LIMITATIONS_TODO: Report parameter sensitivity checks, domain boundaries, and threats to validity.]"))
        elif key == "conclusion" and not sec_chunks:
            sec_chunks.append(_escape_text("[CONCLUSION_TODO: Summarize verified findings, practical implications, and scoped future directions.]"))
        body_parts.append("\n\n".join(sec_chunks))

    # Clean stale leftover figure files from prior runs (no accumulating _hash1/_hash2 duplicates).
    figs_out_dir = out_dir / "figures"
    if figs_out_dir.is_dir():
        protected_src = {Path(k).resolve() for k in copied_by_src}
        for existing in list(figs_out_dir.iterdir()):
            if existing.is_file() and existing.name not in used_target_names and existing.resolve() not in protected_src:
                existing.unlink(missing_ok=True)

    bib_text = _render_bibtex_database(ref_entries)
    bib_path = write_text(out_dir / "references.bib", bib_text)
    bib_comment = (
        "% Matching BibTeX database exported to references.bib (identical citation keys).\n"
        "% Inline thebibliography is embedded so standalone pdflatex compiles with zero [?] citations;\n"
        "% to switch to BibTeX, replace this environment with \\bibliographystyle{IEEEtran}\\bibliography{references}.\n"
    )
    if ref_entries:
        references_tex = (
            bib_comment + "\\begin{thebibliography}{99}\n"
            + "\n".join(f"\\bibitem{{{r['key']}}} {_escape_text(r['text'])}" for r in ref_entries)
            + "\n\\end{thebibliography}"
        )
    else:
        references_tex = (
            bib_comment + "\\begin{thebibliography}{99}\n\\bibitem{ref_todo} "
            + _escape_text("[REFERENCES_TODO: Add verified peer-reviewed references; never fabricate DOIs.]")
            + "\n\\end{thebibliography}"
        )

    template_text = bundle_resource("templates", "conference", "ieee_conference.tex").read_text(encoding="utf-8")
    tex_doc = (
        template_text.replace("{{TITLE}}", _escape_text(resolved_title)).replace("{{AUTHORS}}", DEFAULT_AUTHOR_BLOCK)
        .replace("{{ABSTRACT}}", abstract_tex).replace("{{KEYWORDS}}", _escape_text(keywords))
        .replace("{{BODY}}", "\n\n".join(body_parts)).replace("{{REFERENCES}}", references_tex)
    )
    tex_path = write_text(out_dir / "main.tex", tex_doc)
    language_audit = audit_tex_language(tex_doc)
    all_claims_verified, unverified_count = _compute_claims_verified(
        claim_evidence, warnings, has_manifest=manifest is not None,
    )
    fig_mismatches = [w for w in warnings if w.get("code") == "FIGURE_MANIFEST_MISMATCH"]

    audit_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "status": "CONVERTED", "generated_at": utc_now(),
        "source_mode": disc["source_mode"], "source_markdown": disc["md_path"].name, "title": resolved_title,
        "output_dir": str(out_dir), "main_tex": str(tex_path), "main_tex_sha256": sha256_file(tex_path),
        "references_bib": str(bib_path), "references_bib_sha256": sha256_file(bib_path),
        "reference_keys": [r["key"] for r in ref_entries],
        "bibliography_mode": "inline_thebibliography_with_synced_bibtex",
        "has_results_manifest": manifest is not None,
        "all_claims_verified": all_claims_verified,
        "unverified_claims_count": unverified_count,
        "figure_manifest_mismatches": fig_mismatches,
        "warnings": warnings,
        "section_map": section_map, "claim_evidence": claim_evidence, "figure_ledger": figure_ledger,
        "language_audit": language_audit,
        "submission_todos": _build_submission_todos(language_audit, claim_evidence, figure_ledger, warnings),
        "compilation": _compile_conference_tex(out_dir, tex_path, compile_pdf=compile_pdf),
    }
    audit_payload["audit_json"] = str(write_json(out_dir / "conversion-audit.json", audit_payload))
    audit_payload["audit_md"] = str(write_text(out_dir / "conversion-audit.md", _render_audit_markdown(audit_payload)))
    return audit_payload


def audit_conference_dir(conference_dir: Path | str) -> dict[str, Any]:
    """Re-audit a generated IEEE conference directory for links, citations, CJK leaks, claims, and file sync."""
    conf_dir = Path(conference_dir).expanduser().resolve()
    tex_path = conf_dir / "main.tex"
    if not tex_path.is_file():
        raise FileNotFoundError(f"MAIN_TEX_NOT_FOUND: {tex_path}")
    tex_text = tex_path.read_text(encoding="utf-8")
    non_comment_tex = "\n".join(ln for ln in tex_text.splitlines() if not ln.lstrip().startswith("%"))
    current_sha = sha256_file(tex_path)
    language_audit = audit_tex_language(tex_text)

    referenced = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", non_comment_tex)
    valid_figs = [r for r in referenced if (conf_dir / r).is_file() or (conf_dir / "figures" / r).is_file()]
    missing_figs = [r for r in referenced if r not in valid_figs]

    bib_path = conf_dir / "references.bib"
    references_bib_present = bib_path.is_file()
    references_bib_synced = references_bib_present

    defined_bibitems = set(re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", non_comment_tex))
    if references_bib_present and re.search(r"\\bibliography\{[^}]+\}", non_comment_tex):
        defined_bibitems.update(re.findall(r"@\w+\s*\{\s*([^,\s}]+)\s*,", bib_path.read_text(encoding="utf-8")))
    cited_keys = [
        k.strip()
        for grp in re.findall(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}", non_comment_tex)
        for k in grp.split(",")
        if k.strip()
    ]
    unresolved_citations = sorted({k for k in cited_keys if k not in defined_bibitems})

    audit_json_path, audit_md_path = conf_dir / "conversion-audit.json", conf_dir / "conversion-audit.md"
    manifest_present = audit_json_path.is_file() and audit_md_path.is_file()
    tex_file_synced = False
    all_claims_verified = False
    unverified_claims_count = 0
    figure_hash_mismatches: list[str] = []
    missing_manifest_keys: list[str] = []
    figure_manifest_mismatches: list[dict[str, Any]] = []
    stored_warnings: list[dict[str, Any]] = []

    if audit_json_path.is_file():
        stored = _safe_read_json(audit_json_path) or {}
        missing_manifest_keys = [
            k for k in ("section_map", "claim_evidence", "figure_ledger", "language_audit", "submission_todos")
            if k not in stored
        ]
        tex_file_synced = bool(manifest_present and not missing_manifest_keys and stored.get("main_tex_sha256") == current_sha)
        if stored.get("references_bib_sha256"):
            references_bib_synced = bool(references_bib_present and sha256_file(bib_path) == stored.get("references_bib_sha256"))
        for row in stored.get("figure_ledger") or []:
            if isinstance(row, dict) and row.get("status") == "kept" and row.get("target_relative_path"):
                fp = conf_dir / str(row["target_relative_path"])
                if not fp.is_file() or sha256_file(fp) != row.get("sha256"):
                    figure_hash_mismatches.append(str(row["target_relative_path"]))
        stored_warnings = [w for w in (stored.get("warnings") or []) if isinstance(w, dict)]
        figure_manifest_mismatches = [w for w in stored_warnings if w.get("code") == "FIGURE_MANIFEST_MISMATCH"]
        has_manifest = bool(stored.get("has_results_manifest")) or any(
            isinstance(c, dict) and str(c.get("source_path") or "").startswith("results-manifest.json")
            for c in (stored.get("claim_evidence") or [])
        )
        all_claims_verified, unverified_claims_count = _compute_claims_verified(
            stored.get("claim_evidence") or [], stored_warnings, has_manifest=has_manifest,
        )

    structural_issues = bool(
        missing_figs or not manifest_present or not tex_file_synced or missing_manifest_keys
        or figure_hash_mismatches or not references_bib_present or not references_bib_synced
        or unresolved_citations or figure_manifest_mismatches
        or language_audit["unresolved_template_tokens"]
    )
    author_pending = bool(
        language_audit["cjk_count"] > 0 or language_audit["template_placeholders"]
        or language_audit["ungrounded_slogans"] or not all_claims_verified
        or any(w.get("code") == "SYNTHETIC_DEMO_DATA_USED" for w in stored_warnings)
    )
    status = "AUDIT_ISSUES_FOUND" if structural_issues else ("NEEDS_AUTHOR_ACTION" if author_pending else "READY_FOR_AUTHOR_REVIEW")
    return {
        "schema_version": SCHEMA_VERSION, "status": status, "conference_dir": str(conf_dir),
        "main_tex_sha256": current_sha, "manifest_present": manifest_present,
        "tex_file_synced": tex_file_synced,
        "all_claims_verified": all_claims_verified,
        "unverified_claims_count": unverified_claims_count,
        "manifest_in_sync": tex_file_synced,
        "manifest_in_sync_note": "Backward-compatible alias for tex_file_synced (file-hash sync only; see all_claims_verified for numerical claim verification).",
        "references_bib_present": references_bib_present,
        "references_bib_synced": references_bib_synced,
        "unresolved_citations": unresolved_citations,
        "missing_manifest_keys": missing_manifest_keys, "figure_hash_mismatches": figure_hash_mismatches,
        "figure_manifest_mismatches": figure_manifest_mismatches,
        "warnings": stored_warnings,
        "figure_links": {"total": len(referenced), "valid": len(valid_figs), "missing": missing_figs},
        "language_audit": language_audit,
    }
