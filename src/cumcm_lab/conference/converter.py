"""Evidence-grounded conversion from competition papers (.md/.tex) to IEEE English conference drafts."""
from __future__ import annotations

import json, re, shutil, struct, subprocess
from pathlib import Path
from typing import Any

from ..core.io import sha256_file, utc_now, write_json, write_text
from ..paper_agent._common import is_md_table, split_markdown_blocks, split_md_table_row, split_top_level_sections, strip_heading_number
from ..paper_agent._typeset_latex import escape_latex
from ..runtime.resources import locate_bundle_root

SCHEMA_VERSION = 1
DEFAULT_AUTHOR_BLOCK = "\\IEEEauthorblockN{[AUTHOR\\_NAME\\_TBD]}\n\\IEEEauthorblockA{[AFFILIATION\\_TBD]\\\\\nEmail: [EMAIL\\_TBD]}"
_IEEE_TEMPLATE = (
    "\\documentclass[conference]{IEEEtran}\n\\usepackage{amsmath,amssymb,booktabs,graphicx,flafter,cite}\n\\usepackage[hidelinks]{hyperref}\n"
    "\\graphicspath{{./}{./figures/}}\n\\title{{{TITLE}}}\n\\author{{{AUTHORS}}}\n\\begin{document}\n\\maketitle\n"
    "\\begin{abstract}\n{{ABSTRACT}}\n\\end{abstract}\n\\begin{IEEEkeywords}\n{{KEYWORDS}}\n\\end{IEEEkeywords}\n\n{{BODY}}\n\n{{REFERENCES}}\n\\end{document}\n"
)
SECTION_ORDER = (("introduction", "Introduction"), ("related_work", "Related Work"), ("methodology", "Problem Formulation and Methodology"),
                 ("experiments", "Experimental Setup and Results"), ("sensitivity_limitations", "Sensitivity Analysis and Limitations"), ("conclusion", "Conclusion"))
SECTION_ROMAN_TITLES = {"abstract": "Abstract", "introduction": "I. Introduction", "related_work": "II. Related Work",
                        "methodology": "III. Problem Formulation and Methodology", "experiments": "IV. Experimental Setup and Results",
                        "sensitivity_limitations": "V. Sensitivity Analysis and Limitations", "conclusion": "VI. Conclusion", "references": "References"}
_EXCLUDED_MD = frozenset({"readme.md", "problem-map.md", "assumptions.md", "decision-log.md", "review-report.md", "model-candidates.md", "ai-interaction-log.md", "conversion-audit.md"})
_BOILERPLATE = (
    (re.compile(r"(?:problem\s+restatement|restatement\s+of\s+the\s+problem|问题重述|题目重述|赛题重述)", re.I), "Problem restatement boilerplate omitted in IEEE format."),
    (re.compile(r"(?:^appendi(?:x|ces)\b|source\s+code|code\s+listing|supporting\s+materials?|附录|源程序|代码附录|支撑材料)", re.I), "Raw code/appendices excluded from IEEE main text."),
    (re.compile(r"(?:ai\s+usage|use\s+of\s+ai|report\s+on\s+use\s+of\s+ai|ai\s+declaration|人工智能|承诺书|编号专用页|参赛队号|自查清单|评审门禁)", re.I), "Competition compliance boilerplate excluded."),
)
_SECTION_RULES = (
    ("abstract", re.compile(r"^(?:abstract|summary(?:\s+sheet)?|摘要)$", re.I)),
    ("references", re.compile(r"^(?:references|bibliography|参考文献)$", re.I)),
    ("related_work", re.compile(r"(?:related\s+work|literature\s+review|prior\s+work|相关工作|文献综述|研究现状)", re.I)),
    ("conclusion", re.compile(r"(?:conclusions?|concluding\s+remarks|future\s+work|policy\s+memo|memorandum|management\s+recommendations?|结论|总结与展望|总结|政策建议|管理建议)", re.I)),
    ("sensitivity_limitations", re.compile(r"(?:sensitivity|robustness|ablation|limitations?|strengths?\s+and\s+weakness|error\s+analysis|model\s+evaluation|discussion|灵敏度|敏感性|稳健性|鲁棒性|误差分析|局限性|优缺点|模型评价|模型检验)", re.I)),
    ("experiments", re.compile(r"(?:experimental\s+setup|experiments?|numerical\s+results?|empirical\s+results?|results?\s+and\s+(?:analysis|validation|evaluation|discussion)|case\s+study|model\s+solving|solution\s+and\s+results?|results?$|实验设置|实验结果|数值实验|算例分析|模型求解|求解与结果|结果分析)", re.I)),
    ("introduction", re.compile(r"(?:introduction|background|motivation|problem\s+analysis|overview|引言|研究背景|问题分析|背景与动机)", re.I)),
    ("methodology", re.compile(r"(?:methodology|methods?|model(?:ing|s)?|formulation|assumptions?|notation|nomenclature|symbols?|data\s+(?:pre)?processing|algorithm|framework|problem\s*\d+|question\s*\d+|task\s*\d+|subproblem|模型假设|符号说明|假设|数据处理|模型建立|模型构建|数学模型|算法|方法|问题\s*[一二三四五六七八九十\d]+)", re.I)),
)
_WORKFLOW_RE = re.compile(r"(?:results-manifest\.json|claim-ledger\.json|project-pack\.json|artifact-index\.json|\b(?:GATE|PASS|FAIL|BLOCKED|NEEDS_HUMAN)\s*[:=]|\[(?:PASS|FAIL|GATE|VERIFIED|BLOCKED)\])", re.I)
_SLOGAN_RES = (
    re.compile(r"\b(?:CUMCM|MCM/ICM|APMCM|MathorCup)\b", re.I),
    re.compile(r"\b(?:EI\s+guaranteed|guaranteed\s+EI|guaranteed\s+acceptance|100%\s+acceptance)\b", re.I),
    re.compile(r"\b(?:national\s+first\s+prize|outstanding\s+winner|contest\s+judges?)\b", re.I),
    re.compile(r"(?:全国大学生数学建模竞赛|高教社杯|一等奖|必中\s*EI|保证录用|保录)"),
)
_MNAME = r"ROC[- ]?AUC|PR[- ]?AUC|AUC|RMSE|sMAPE|MAPE|MAE|MSE|R\^2|R²|R2|F1(?:-score|\s+score)?|accuracy|precision|recall|log[- ]?loss|brier(?:\s+score)?|objective(?:\s+value)?|spearman(?:\s+rho)?|kendall(?:\s+tau)?|pearson(?:\s+r)?|relative\s+gap|optimality\s+gap|gap|improvement|reduction"
_NUM, _DECPCT = r"[-+]?\d+(?:\.\d+)?%?", r"[-+]?(?:\d+\.\d+%?|\d+%)"
_M_VS_RE = re.compile(rf"\b({_MNAME})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)?\s*({_NUM})\s*(?:vs\.?|versus|compared\s+(?:to|with)|against|over)\s*(?:(?:a|the)\s+)?(?:(?:naive|simple|prior|existing)\s+)?(?:baseline(?:\s+of)?\s+)?({_NUM})", re.I)
_M_PAR_RE = re.compile(rf"\b({_MNAME})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)?\s*({_NUM})\s*\(\s*(?:baseline|naive|vs\.?|versus|ref(?:erence)?)\s*[:=]?\s*({_NUM})\s*\)", re.I)
_M_CLAIM_RE = re.compile(rf"\b({_MNAME})\s*(?:=|is|of|:|≈|reaches?|achieves?|attains?|yields?|equals?)\s*({_NUM})", re.I)
_M_BARE_RE = re.compile(rf"\b({_MNAME})\s+({_DECPCT})", re.I)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff01-\uff5e]")
_QA_PFX_RE = re.compile(r"^(?:(?:problem|question|task|subproblem|q)\s*[0-9]+|问题\s*[一二三四五六七八九十0-9]+)\s*[:：.\-—、\s]*", re.I)
_RES_TOK_RE, _TPL_TOK_RE, _TODO_TOK_RE = re.compile(r"\{\{result:([A-Za-z0-9_.-]+)\}\}"), re.compile(r"\{\{[A-Z0-9_]+\}\}"), re.compile(r"\[([A-Z][A-Z0-9_\\]*(?:TBD|TODO|REF))(?::[^\]]*)?\]")
_KW_RE = re.compile(r"^\s*(?:\*{1,2})?(?:Keywords?|Index\s+Terms?|关键词)\s*(?:(?:\*{1,2})?\s*[:：]|[:：]\s*(?:\*{1,2})?|—{1,2}|---)\s*(.+)$", re.I)
_MEMO_HEAD_RE = re.compile(r"(?:policy\s+memo|memorandum|management\s+recommendations?|executive\s+memo|政策建议|管理建议)", re.I)
_MEMO_HDR_RE = re.compile(r"^\s*(?:\*{1,2})?(?:To|From|Date|Subject|Re|Attn|Memo|Prepared\s+for|Prepared\s+by|Organization|致|发件人|收件人|日期|主题)\s*(?:(?:\*{1,2})?\s*[:：]|[:：]\s*(?:\*{1,2})?)\s*.*$", re.I)
_COMP_CUES = ("paired-raincloud", "paired_raincloud", "cv-roc-ci", "cv_roc_ci", "taylor-diagram", "taylor_diagram", "prediction-marginal-grid", "prediction_marginal_grid", "corr-split-violin", "corr_split_violin", "shap-summary-combo", "shap_summary_combo", "combo", "composite", "multipanel", "multi-panel", "multi_panel", "subplots", "dashboard")
_NON_METRIC = frozenset("seed random_state folds n_folds n_samples samples dpi png_dpi width height width_mm height_mm width_px height_px schema_version version year epoch epochs step steps iter iterations count n k rank index page pages horizon forecast_horizon bytes minimum_text_pt font_size_pt".split())
_METRIC_ALIASES = {"roc_auc": "auc", "rocauc": "auc", "pr_auc": "pr_auc", "prauc": "pr_auc", "root_mean_squared_error": "rmse", "mean_absolute_error": "mae", "r_2": "r2", "r_squared": "r2", "f1_score": "f1", "acc": "accuracy", "logloss": "log_loss", "brier_score": "brier", "objective_value": "objective", "spearman_rho": "spearman", "kendall_tau": "kendall", "pearson_r": "pearson", "relative_gap": "gap", "optimality_gap": "gap", "mip_gap": "gap"}
_DISPLAY = {"roc_auc": "ROC-AUC", "rocauc": "ROC-AUC", "auc": "AUC", "pr_auc": "PR-AUC", "rmse": "RMSE", "mae": "MAE", "mape": "MAPE", "smape": "sMAPE", "mse": "MSE", "r2": "$R^2$", "r_2": "$R^2$", "f1": "F1-Score", "f1_score": "F1-Score", "accuracy": "Accuracy", "precision": "Precision", "recall": "Recall", "log_loss": "Log-Loss", "brier": "Brier Score", "objective": "Objective Value", "objective_value": "Objective Value", "relative_gap": "Optimality Gap", "optimality_gap": "Optimality Gap", "spearman": "Spearman Correlation", "delta_pct": "Relative Improvement (%)"}

def _is_num(v: Any) -> bool: return isinstance(v, (int, float)) and not isinstance(v, bool)
def _fmt_num(v: int | float) -> str: return str(v) if (isinstance(v, int) and not isinstance(v, bool)) else f"{float(v):.4g}"
def _read_json(p: Path | None) -> dict[str, Any] | None:
    if p is None or not p.is_file(): return None
    d = json.loads(p.read_text(encoding="utf-8"))
    return d if isinstance(d, dict) else None

def _ensure_external(out: Path) -> Path:
    res = out.expanduser().resolve()
    try: bundle = locate_bundle_root().resolve()
    except Exception: bundle = None
    if bundle is not None and (res == bundle or bundle in res.parents):
        raise ValueError("CONFERENCE_OUTPUT_MUST_BE_OUTSIDE_REPO")
    return res

def _canon_metric(raw: str) -> tuple[str, bool]:
    norm = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    is_base = False
    for mk in ("baseline_", "_baseline", "naive_last_", "naive_", "control_", "reference_", "ref_"):
        if mk in norm: is_base, norm = True, norm.replace(mk, "_").strip("_")
    if norm in {"baseline", "naive"}: return "baseline", True
    for pf in ("mean_", "cv_", "test_", "val_", "oof_", "model_", "proposed_", "selected_"):
        if norm.startswith(pf): norm = norm[len(pf) :]
    if norm.endswith("_mean"): norm = norm[:-5]
    return _METRIC_ALIASES.get(norm, norm), is_base

def _humanize(raw: str) -> str:
    n = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    if n in _DISPLAY: return _DISPLAY[n]
    acr = {"roc", "auc", "pr", "rmse", "mae", "mape", "mse", "milp", "lp", "cv", "ci", "sd", "shap"}
    return " ".join(w.upper() if w in acr else w.capitalize() for w in n.split("_") if w) or raw

def _task_label(qid: str, qdata: dict[str, Any] | None = None) -> str:
    c = str(qid or "").strip()
    m = re.fullmatch(r"(?:[QqRr]|(?:task|problem|question|stage)[_\s-]*)(\d+)", c, re.I)
    base = f"Task {m.group(1)}" if m else (_humanize(c) if "_" in c else (c or "Task"))
    rt = str(qdata.get("result_type") or "").strip() if isinstance(qdata, dict) else ""
    return f"{base} ({rt.replace('_', ' ').title()})" if (rt and m and rt.lower() not in base.lower()) else base

def _tex_to_markdown(tex_text: str) -> str:
    body = tex_text.split(r"\begin{document}", 1)[1].split(r"\end{document}", 1)[0] if r"\begin{document}" in tex_text else tex_text
    mt = re.search(r"\\title\{([^}]+)\}|\\(?:new|renew)command\{\\papertitle\}\{([^}]+)\}", tex_text)
    title = (mt.group(1) or mt.group(2)).strip() if mt else ""
    lines = [f"# {title}"] if title else []
    if ma := re.search(r"\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}", body):
        lines.extend(["## Abstract", ma.group(1).strip()])
        body = body.replace(ma.group(0), "")
    body = re.sub(r"\\section\*?\{([^}]+)\}", lambda m: f"\n\n## {m.group(1).strip()}\n\n", body)
    body = re.sub(r"\\subsection\*?\{([^}]+)\}", lambda m: f"\n\n### {m.group(1).strip()}\n\n", body)
    body = re.sub(r"\\begin\{figure\*?\}[\s\S]*?\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}[\s\S]*?(?:\\caption\{([^}]*)\})?[\s\S]*?\\end\{figure\*?\}", lambda m: f"\n\n![{(m.group(2) or '').strip()}]({m.group(1).strip()})\n\n", body)
    if mb := re.search(r"\\begin\{thebibliography\}\{[^}]*\}([\s\S]*?)\\end\{thebibliography\}", body):
        items = [f"[{i}] {m.group(2).strip()}" for i, m in enumerate(re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}\s*([^\n]+(?:\n(?!\\bibitem)[^\n]+)*)", mb.group(1)), 1)]
        body = body.replace(mb.group(0), "\n\n## References\n\n" + "\n".join(items))
    body = re.sub(r"\\(?:maketitle|newpage|clearpage|tableofcontents|label\{[^}]*\}|addcontentsline\{[^}]*\}\{[^}]*\}\{[^}]*\})", "", body)
    body = re.sub(r"\\textbf\{([^}]*)\}", r"**\1**", re.sub(r"\\textit\{([^}]*)\}", r"*\1*", body))
    lines.append(body.strip())
    return "\n\n".join(lines)

def _discover_inputs(source: Path, results_path: Path | None, figures_dir: Path | None) -> dict[str, Any]:
    src = Path(source).expanduser().resolve()
    if not src.exists(): raise FileNotFoundError(f"SOURCE_NOT_FOUND: {src}")
    if src.is_file():
        md_p, root, mode = src, src.parent, ("standalone_tex" if src.suffix.lower() == ".tex" else "standalone_markdown")
        man_p, pack_p, clm_p = (results_path.expanduser().resolve() if results_path else None), None, None
    else:
        root, mode = src, "qimen_project"
        cands = [src / p for p in ("paper/candidate.md", "paper/paper.md", "paper/paper-draft.md", "outputs/paper.md", "outputs/paper-draft.md", "paper-draft.md", "paper.md", "paper/main.tex", "main.tex")]
        if (src / "paper-run").is_dir(): cands.extend(sorted((src / "paper-run").glob("*/paper/candidate.md"), reverse=True))
        md_p = next((p for p in cands if p.is_file()), None)
        if md_p is None:
            for d in (src / "paper", src / "outputs", src):
                if d.is_dir() and (found := [p for p in sorted(d.glob("*.md")) if p.name.casefold() not in _EXCLUDED_MD]):
                    md_p = found[0]; break
        if md_p is None: raise FileNotFoundError(f"NO_SOURCE_MARKDOWN_FOUND: {src}")
        man_p = results_path.expanduser().resolve() if results_path else next((p for p in (src / "outputs/results-manifest.json", src / "results-manifest.json") if p.is_file()), None)
        pack_p = next((p for p in (src / "inputs/project-pack.json", src / "project-pack.json", src / "materials.json") if p.is_file()), None)
        clm_p = next((p for p in (src / "outputs/claim-ledger.json", src / "claim-ledger.json") if p.is_file()), None)
    fig_roots = [c for c in dict.fromkeys([figures_dir.expanduser().resolve() if figures_dir else None, md_p.parent, md_p.parent / "figures", root / "figures", root / "figures/png", root / "figures/pdf", root / "outputs/figures", root / "paper/figures", root]) if c and c.is_dir()]
    return {"source_mode": mode, "source_root": root, "md_path": md_p, "manifest": _read_json(man_p), "pack": _read_json(pack_p), "claim_ledger": _read_json(clm_p), "fig_roots": fig_roots}

def _classify_heading(raw_h: str) -> tuple[str | None, str, str]:
    c = strip_heading_number(raw_h).strip("*").strip()
    for pat, rsn in _BOILERPLATE:
        if pat.search(c): return None, "dropped_competition_boilerplate", rsn
    for tgt, pat in _SECTION_RULES:
        if pat.search(c): return tgt, "kept", f"Mapped '{c}' to {SECTION_ROMAN_TITLES[tgt]}."
    return "methodology", "kept", f"Mapped '{c}' into {SECTION_ROMAN_TITLES['methodology']}."

def _clean_text(text: str, manifest: dict[str, Any] | None) -> str:
    def _sub(m: re.Match[str]) -> str:
        cur: Any = manifest.get("questions", {}) if manifest and m.group(1).split(".")[0] in (manifest.get("questions") or {}) else manifest
        for p in m.group(1).split("."): cur = cur.get(p) if isinstance(cur, dict) else None
        return _fmt_num(cur) if _is_num(cur) else (str(cur) if cur is not None else "[UNVERIFIED_RESULT_REF]")
    out = []
    for ln in _RES_TOK_RE.sub(_sub, text).splitlines():
        if _WORKFLOW_RE.search(ln): continue
        for p in _SLOGAN_RES: ln = p.sub("", ln)
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()

def _read_img_dims(p: Path) -> tuple[float, float] | None:
    try:
        hdr = p.read_bytes()[:64]
        if p.suffix.lower() == ".png" and len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", hdr[16:24]); return (float(w), float(h)) if w > 0 and h > 0 else None
        if p.suffix.lower() == ".pdf":
            m = re.search(rb"/MediaBox\s*\[\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*\]", p.read_bytes()[:65536])
            if m:
                w, h = abs(float(m.group(3)) - float(m.group(1))), abs(float(m.group(4)) - float(m.group(2)))
                return (w, h) if w > 0 and h > 0 else None
    except OSError: pass
    return None

def _build_manifest_index(manifest: dict[str, Any] | None) -> dict[str, Any]:
    idx: dict[str, Any] = {"all": [], "primary": [], "baseline": [], "by_canon": {}, "by_scope": {}}
    def add(scope: str, key: str, val: float, force_base: bool = False) -> None:
        c, ib = _canon_metric(key); is_b = force_base or ib
        idx["all"].append(val); idx["baseline" if is_b else "primary"].append(val)
        idx["by_canon"].setdefault((c, is_b), []).append(val)
        if scope: idx["by_scope"].setdefault((scope.lower(), c, is_b), []).append(val)
    if not isinstance(manifest, dict): return idx
    for qid, qd in (manifest.get("questions") or {}).items():
        if not isinstance(qd, dict): continue
        if isinstance(qd.get("baseline_comparison"), dict):
            for k, v in qd["baseline_comparison"].items():
                if _is_num(v): add(str(qid), str(k), float(v), True)
        for fld in ("metrics", "key_results", "primary_results", "rank_stability"):
            if isinstance(qd.get(fld), dict):
                for k, v in qd[fld].items():
                    if _is_num(v): add(str(qid), str(k), float(v))
        if _is_num(qd.get("objective_value")): add(str(qid), "objective", float(qd["objective_value"]))
    for i, r in enumerate(manifest.get("results") or [], 1):
        if not isinstance(r, dict): continue
        sc, mn = str(r.get("question_id") or r.get("task_id") or f"R{i}"), str(r.get("metric") or r.get("name") or "metric")
        if _is_num(r.get("value")): add(sc, mn, float(r["value"]))
        if _is_num(r.get("baseline_value")): add(sc, mn, float(r["baseline_value"]), True)
    return idx

def _cross_check_fig_manifest(rel: str, mp: Path, fm: dict[str, Any], midx: dict[str, Any]) -> list[dict[str, Any]]:
    extracted: list[tuple[str, str, bool, float]] = []
    def walk(obj: Any, base: bool = False) -> None:
        if isinstance(obj, dict):
            b = base or any(t in str(obj.get("name") or obj.get("label") or obj.get("role") or "").lower() for t in ("baseline", "naive", "control"))
            for k, v in obj.items():
                ks = str(k)
                if ks.lower() in _NON_METRIC or any(ks.lower().endswith(s) for s in ("_std", "_sd", "_se", "_ci", "_p", "_pval", "_delta", "_pct")): continue
                if _is_num(v):
                    c, ib = _canon_metric(ks); extracted.append((ks, c, b or ib, float(v)))
                elif isinstance(v, (dict, list)): walk(v, b or ("baseline" in ks.lower()))
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, (dict, list)): walk(it, base)
    for rk in ("metrics", "provenance"):
        if isinstance(fm.get(rk), dict): walk(fm[rk])
    mismatches = []
    for rk, c, is_b, fv in extracted:
        exp = list(midx["by_canon"].get((c, is_b), []))
        if exp and not any(abs(fv - ev) <= max(1e-3, 0.01 * max(abs(fv), abs(ev))) for ev in exp):
            mismatches.append({"code": "FIGURE_MANIFEST_MISMATCH", "severity": "high", "figure": rel, "figure_manifest": mp.name, "metric": rk,
                               "figure_value": fv, "results_manifest_value": exp[0] if len(exp) == 1 else exp,
                               "detail": f"Figure manifest '{mp.name}' reports {rk}={_fmt_num(fv)}, conflicting with results-manifest.json {exp}."})
    return mismatches

def _register_figure(raw_p: str, cap: str, fig_roots: list[Path], src_root: Path, out_d: Path, ledger: list[dict[str, Any]], copied: dict[str, dict[str, Any]], used: set[str], midx: dict[str, Any], warns: list[dict[str, Any]]) -> dict[str, Any] | None:
    p = Path(raw_p.strip().replace("\\", "/"))
    res = next((pr for r in fig_roots for cand in ([p] if p.is_absolute() else [r / p, r / p.name]) for pr in (cand.with_suffix(".pdf"), cand, cand.with_suffix(".png")) if pr.is_file() and pr.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg"}), None)
    if res is None:
        ledger.append({"original_path": raw_p.replace("\\", "/"), "target_relative_path": None, "sha256": None, "caption": cap, "status": "dropped_or_missing", "layout": None, "manifest_status": "not_applicable", "manifest_mismatches": []})
        return None
    skey = str(res.resolve())
    if skey in copied: return copied[skey]
    sha = sha256_file(res)
    stem, suf = re.sub(r"[^A-Za-z0-9_-]+", "_", res.stem).strip("_") or f"fig_{sha[:8]}", res.suffix.lower() or ".png"
    name, k = f"{stem}{suf}", 2
    while name in used: name, k = f"{stem}_{k}{suf}", k + 1
    used.add(name); dest = out_d / "figures" / name; dest.parent.mkdir(parents=True, exist_ok=True)
    if res.resolve() != dest.resolve(): shutil.copy2(res, dest)
    rel, dims = f"figures/{name}", _read_img_dims(res)
    fmp = next((c for c in (res.with_suffix(".manifest.json"), res.parent / f"{res.stem}.manifest.json", res.parent.parent / f"{res.stem}.manifest.json") if c.is_file()), None)
    fm = _read_json(fmp)
    prof = str((fm.get("profile") or {}).get("name") or "").lower() if isinstance(fm, dict) else ""
    tpl = str((fm.get("provenance") or {}).get("template") or "").lower() if isinstance(fm, dict) else ""
    use_star = ("double" in prof or "full" in prof or any(c in (res.stem.lower() + " " + cap.lower() + " " + tpl) for c in _COMP_CUES) or bool(dims and dims[1] > 0 and dims[0] / dims[1] >= 1.55))
    mm = _cross_check_fig_manifest(rel, fmp, fm, midx) if (fmp and fm and midx["all"]) else []
    warns.extend(mm)
    info = {"rel_target": rel, "use_double_column": use_star, "layout": "double_column_figure_star" if use_star else "single_column_figure"}
    copied[skey] = info
    try: orig = res.resolve().relative_to(src_root.resolve()).as_posix()
    except ValueError: orig = res.name
    ledger.append({"original_path": orig, "target_relative_path": rel, "sha256": sha, "caption": cap, "status": "kept", "layout": info["layout"],
                   "figure_manifest": fmp.name if fmp else None, "manifest_status": ("mismatch" if mm else "matched") if (fmp and fm and midx["all"]) else "no_manifest", "manifest_mismatches": mm})
    return info

def _render_fig(info: dict[str, Any], cap: str, idx: int) -> str:
    env, w = ("figure*", r"0.92\textwidth") if info["use_double_column"] else ("figure", r"0.95\columnwidth")
    return f"\\begin{{{env}}}[{'tbp' if env == 'figure*' else 'htbp'}]\n\\centering\n\\includegraphics[width={w},keepaspectratio]{{{info['rel_target']}}}\n\\caption{{{escape_latex(cap)}}}\n\\label{{fig:f{idx}}}\n\\end{{{env}}}"

def _ieee_table(blk: str, cap: str, tidx: int, sec_title: str = "") -> str:
    rows = [split_md_table_row(ln) for ln in blk.strip().splitlines() if ln.strip() and not re.search(r"^\s*\|?\s*:?-{3,}", ln)]
    if not rows: return escape_latex(blk)
    w = max(len(r) for r in rows); al = [r + [""] * (w - len(r)) for r in rows]
    hdrs = [_humanize(c) if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", c.strip()) or c.strip().lower() in _DISPLAY else c.strip() for c in al[0]]
    body = [" & ".join(escape_latex(c) for c in hdrs) + r" \\", r"\midrule", *(" & ".join(escape_latex(c) for c in r) + r" \\" for r in al[1:])]
    cc = re.sub(r"^(?:Table\s*\d+|表\s*\d+)\s*[:：.\-—\s]*", "", cap, flags=re.I).strip() or (f"Quantitative Comparison Across {', '.join(hdrs[:3])}" if hdrs else f"Verified Results in {sec_title or 'Study'}")
    tab = f"\\begin{{tabular}}{{l{'c' * max(0, w - 1)}}}\n\\toprule\n" + "\n".join(body) + "\n\\bottomrule\n\\end{tabular}"
    mlen = max((len("".join(r)) for r in [hdrs, *al[1:]]), default=0)
    wide = w >= 5 or mlen > 54
    if (wide and (mlen > 92 or w >= 7)) or (not wide and mlen > 42):
        box_w = r"\textwidth" if wide else r"\columnwidth"
        tab = f"\\resizebox{{{box_w}}}{{!}}{{%\n{tab}\n}}"
    env = "table*" if wide else "table"
    return f"\\begin{{{env}}}[{'tbp' if wide else 'htbp'}]\n\\centering\n\\caption{{{escape_latex(cc)}}}\n\\label{{tab:t{tidx}}}\n{tab}\n\\end{{{env}}}"

def _fmt_inline(text: str, bib_keys: set[str]) -> str:
    s = re.sub(r"\b(?:for|to\s+answer|in\s+response\s+to|addressing)\s+(?:problem|question|task)\s+([0-9]+)\b", r"in Task \1", text, flags=re.I)
    def rep_c(m: re.Match[str]) -> str:
        ks = [f"ref{t}" if t.isdigit() else t for t in (x.strip() for x in re.split(r"[,，]\s*", m.group(1))) if t]
        return f"\\cite{{{','.join(ks)}}}" if (ks and all(k in bib_keys for k in ks)) else m.group(0)
    out = []
    for p in re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$|\\cite(?:\[[^\]]*\])?\{[^}]+\}|~?\\(?:eq|auto|c|C)?ref\{[A-Za-z0-9_.:-]+\})", s):
        if not p: continue
        if p.startswith(("$", "\\cite", "~\\", "\\ref", "\\eqref", "\\autoref", "\\cref", "\\Cref")): out.append(p)
        else:
            toks: list[str] = []
            ph = re.sub(r"(?<!\\)\[([A-Za-z0-9_,-]+)\]", lambda m: (toks.append(r), f"\x00C{len(toks)-1}\x00")[1] if (r := rep_c(m)) != m.group(0) else m.group(0), p)
            esc = escape_latex(ph)
            for i, tk in enumerate(toks): esc = esc.replace(f"\x00C{i}\x00", tk)
            out.append(esc)
    return "".join(out)

def _render_md(md: str, *, sec_title: str, allow_figs: bool = True, deferred: list[str] | None = None, **kw: Any) -> str:
    chunks, pend, blks = [], "", split_markdown_blocks(md)
    for idx, blk in enumerate(blks):
        if re.match(r"^ {0,3}(`{3,}|~{3,})", blk): continue
        raw = blk.strip()
        if not raw: continue
        if mi := re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw):
            cap = mi.group(1).strip() or f"Quantitative illustration in {sec_title}"
            if info := _register_figure(mi.group(2), cap, kw["fig_roots"], kw["source_root"], kw["output_dir"], kw["figure_ledger"], kw["copied_by_src"], kw["used_target_names"], kw["manifest_index"], kw["warnings"]):
                kw["counters"]["fig"] += 1; tex = _render_fig(info, cap, kw["counters"]["fig"])
                (deferred if (not allow_figs and deferred is not None) else chunks).append(tex)
            continue
        if raw.startswith("$$") and raw.endswith("$$"): chunks.append("\\begin{equation}\n" + raw[2:-2].strip() + "\n\\end{equation}"); continue
        if "\n" not in raw and re.match(r"^(?:Table|表)\s*\d+", raw, re.I) and idx + 1 < len(blks) and is_md_table(blks[idx + 1]): pend = raw; continue
        if is_md_table(raw):
            kw["counters"]["tab"] += 1; chunks.append(_ieee_table(raw, pend, kw["counters"]["tab"], sec_title)); pend = ""; continue
        if raw.startswith(("### ", "#### ")):
            is_h3 = raw.startswith("### "); h, _, rest = raw[4 if is_h3 else 5 :].partition("\n")
            hc = _QA_PFX_RE.sub("", strip_heading_number(h)).strip() or strip_heading_number(h)
            chunks.append(f"\\{'subsection' if is_h3 else 'subsubsection'}{{{escape_latex(hc)}}}")
            if rest.strip(): chunks.append(_render_md(rest.strip(), sec_title=sec_title, allow_figs=allow_figs, deferred=deferred, **kw))
            continue
        ne = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if ne and all(ln.startswith(("- ", "* ")) for ln in ne): chunks.append("\\begin{itemize}\n" + "\n".join(r"\item " + _fmt_inline(ln[2:].strip(), kw["bib_keys"]) for ln in ne) + "\n\\end{itemize}")
        elif ne and all(re.match(r"^\d+[.)、]\s+", ln) for ln in ne): chunks.append("\\begin{enumerate}\n" + "\n".join(r"\item " + _fmt_inline(re.sub(r"^\d+[.)、]\s+", "", ln), kw["bib_keys"]) for ln in ne) + "\n\\end{enumerate}")
        else: chunks.append(_fmt_inline(raw, kw["bib_keys"]))
    return "\n\n".join(chunks)

def _parse_refs(ref_blocks: list[str], pack: dict[str, Any] | None) -> list[dict[str, Any]]:
    entries, seen, used = [], set(), set()
    def alloc(raw_k: str) -> str:
        c = re.sub(r"[^A-Za-z0-9_:-]+", "_", raw_k.strip()).strip("_") or f"ref{len(entries)+1}"
        if not c[0].isalpha(): c = f"ref_{c}"
        k, n = c, 2
        while k in used: k, n = f"{c}_{n}", n + 1
        used.add(k); return k
    for blk in ref_blocks:
        for s in (ln.strip() for ln in blk.splitlines() if ln.strip()):
            m = re.match(r"^(?:\[([A-Za-z0-9_-]+)\]|(\d+)[.)]|[-*])\s+(.+)$", s)
            rk, body = (m.group(1) or m.group(2), m.group(3).strip()) if m else (None, s)
            if not body or body.casefold() in seen: continue
            seen.add(body.casefold())
            key = alloc(f"ref{rk}" if (rk and rk.isdigit()) else (rk or f"ref{len(entries)+1}"))
            mdoi = re.search(r"\b(?:DOI\s*[:：]?\s*)?(10\.\d{4,9}/[^\s,;]+)", body, re.I)
            doi = mdoi.group(1).rstrip(".") if mdoi else ""
            work = re.sub(r"\b(?:DOI\s*[:：]?\s*)?" + re.escape(doi) + r"\.?", "", body, flags=re.I).strip().rstrip(".,; ") if doi else body
            mgbt = re.search(r"\[(J|C|M|D|R|S|P|A|N|Z|EB)(?:/[A-Z]+)?\](?:\s*//|\s*\.)?\s*", work, re.I)
            mq = re.search(r"[\"“]([^\"”]+)[\"”]", work)
            author = title = venue = gbt = ""
            if mq: author, title, venue = work[: mq.start()].strip(" ,.:;"), mq.group(1).strip(" ,."), work[mq.end() :].strip(" ,.:;")
            elif mgbt:
                gbt, pre, venue = mgbt.group(1).upper(), work[: mgbt.start()].strip(), work[mgbt.end() :].strip()
                parts = re.split(r"\.\s+", pre, maxsplit=1)
                author, title = (parts[0], parts[1]) if len(parts) == 2 else ("", pre)
            else:
                parts = [x.strip() for x in re.split(r"\.\s+", work, maxsplit=2) if x.strip()]
                author, title, venue = (parts[0], parts[1], parts[2]) if len(parts) >= 3 else ((parts[0], parts[1], "") if len(parts) == 2 else ("", work, ""))
            myr = re.search(r"\b((?:19|20)\d{2})\b", venue or work)
            yr = myr.group(1) if myr else ""
            mvol = re.search(r"(?:,\s*|\s+)(\d+)\s*\(([^)]+)\)\s*[:：]\s*(\d+\s*[-–—]\s*\d+)", venue)
            vol, num, pgs = (mvol.group(1), mvol.group(2), re.sub(r"\s*[-–—]\s*", "--", mvol.group(3))) if mvol else ("", "", "")
            etype = {"J": "article", "C": "inproceedings", "M": "book", "D": "phdthesis", "R": "techreport"}.get(gbt, "inproceedings" if re.search(r"\b(?:proc\.?|proceedings|conference|ieee|symposium)\b", venue, re.I) else ("article" if (vol or re.search(r"\b(?:journal|trans\.?|transactions|letters|review)\b", venue, re.I)) else "misc"))
            au_bib = " and ".join(a.strip() for a in re.split(r"\s*,\s*and\s+|\s+and\s+|,\s*|，|、", author) if a.strip() and a.strip().lower() not in {"et al", "et al.", "等"}) if author else ""
            vclean = re.sub(r",?\s*(?:19|20)\d{2}.*$", "", venue).strip(" ,.:;") if venue else ""
            entries.append({"key": key, "text": body, "entry_type": etype, "author": au_bib, "title": title.rstrip(".") or body, "venue": vclean, "volume": vol, "number": num, "pages": pgs, "year": yr, "doi": doi})
    for rec in ((pack or {}).get("literature") or {}).get("records") or []:
        if not isinstance(rec, dict) or not str(rec.get("title") or "").strip(): continue
        ts, ys, vs = str(rec["title"]).strip(), str(rec.get("year") or "").strip(), str(rec.get("journal") or rec.get("booktitle") or rec.get("venue") or "").strip()
        aus = [str(a).strip() for a in (rec.get("authors") or []) if str(a).strip()]
        txt = f'{", ".join(aus[:4]) or "Unknown"}, "{ts},"' + (f" {vs}," if vs else "") + (f" {ys}." if ys else ".")
        if txt.casefold() in seen: continue
        seen.add(txt.casefold())
        entries.append({"key": alloc(str(rec.get("id") or f"ref{len(entries)+1}")), "text": txt, "entry_type": "article" if rec.get("journal") else ("inproceedings" if rec.get("booktitle") else "misc"), "author": " and ".join(aus), "title": ts, "venue": vs, "volume": str(rec.get("volume") or ""), "number": str(rec.get("number") or ""), "pages": str(rec.get("pages") or ""), "year": ys, "doi": str(rec.get("doi") or "")})
    return entries

def _render_bib(entries: list[dict[str, Any]]) -> str:
    if not entries: return "% Generated by QIMEN IEEE Conference Exporter\n% [REFERENCES_TODO]: Add verified peer-reviewed BibTeX entries.\n"
    esc = lambda v: str(v).replace("&", r"\&").replace("%", r"\%").replace("#", r"\#").replace("_", r"\_")
    blks = ["% Generated by QIMEN IEEE Conference Exporter (cumcm_lab.conference)"]
    for r in entries:
        et, flds = r["entry_type"], []
        if r.get("author"): flds.append(f"  author = {{{esc(r['author'])}}}")
        flds.append(f"  title = {{{{{esc(r['title'])}}}}}")
        if r.get("venue"): flds.append(f"  {'journal' if et == 'article' else ('booktitle' if et == 'inproceedings' else 'howpublished')} = {{{esc(r['venue'])}}}")
        for k in ("volume", "number", "pages", "year", "doi"):
            if r.get(k): flds.append(f"  {k} = {{{esc(r[k])}}}")
        blks.append(f"@{et}{{{r['key']},\n" + ",\n".join(flds) + "\n}")
    return "\n\n".join(blks) + "\n"

def _float_match(val: float, is_pct: bool, cands: list[float]) -> bool:
    for c in cands:
        if abs(val - c) <= max(1e-3, 0.01 * max(abs(val), abs(c))): return True
        if is_pct and abs(val / 100.0 - c) <= max(1e-3, 0.01 * max(abs(val / 100.0), abs(c))): return True
    return False

def _extract_claims(manifest: dict[str, Any] | None, ledger: dict[str, Any] | None, prose: str, midx: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    claims, rows = [], []
    def add(m: str, v: Any, sp: str, nat: str, tier: str, st: str, note: str) -> None:
        claims.append({"claim_id": f"CLM-{len(claims)+1:03d}", "metric_or_claim": m, "value": v, "source_path": sp, "data_nature": nat, "tier": tier, "status": st, "note": note})
    def nature(obj: Any) -> str:
        for d in (obj, manifest, (manifest or {}).get("project") if isinstance(manifest, dict) else None):
            if isinstance(d, dict) and isinstance(d.get("data_nature"), str) and d["data_nature"].strip().lower() in {"measured", "official", "simulated", "synthetic", "synthetic_demo", "unverified"}:
                return d["data_nature"].strip().lower()
        return "measured" if manifest else "unverified"
    for qid, qd in ((manifest or {}).get("questions") or {}).items():
        if not isinstance(qd, dict): continue
        mdl, qst, nat = str(qd.get("selected_model") or "").strip(), str(qd.get("status") or "unverified"), nature(qd)
        tier, st = ("TIER_1_HEADLINE", "retained") if (qst == "validated" and qd.get("baseline_comparison")) else (("TIER_2_BOUNDED_BODY", "retained") if qst == "validated" else ("UNVERIFIED", "downgraded"))
        qbase: dict[str, float] = {}
        for bk, bv in (qd.get("baseline_comparison") or {}).items():
            if _is_num(bv):
                qbase[_canon_metric(str(bk))[0]] = float(bv)
                add(f"{qid} baseline {bk} = {_fmt_num(bv)}", bv, f"results-manifest.json#questions.{qid}.baseline_comparison.{bk}", nat, tier, st, f"Baseline ({qst})")
        for fld in ("metrics", "key_results", "primary_results"):
            for k, v in (qd.get(fld) or {}).items():
                if not _is_num(v): continue
                ck, is_b = _canon_metric(str(k))
                add(f"{qid} {k} = {_fmt_num(v)}", v, f"results-manifest.json#questions.{qid}.{fld}.{k}", nat, tier, st, f"Experiment ({qst})")
                if not is_b and str(k).lower() not in {"delta_pct", "improvement_pct"}:
                    bv = qbase.get(ck)
                    imp = f"{(float(v) - bv) / abs(bv) * 100.0:+.1f}%" if (bv is not None and bv != 0.0) else "---"
                    rows.append({"task": _task_label(str(qid), qd), "model": mdl, "metric": _humanize(str(k)), "proposed": _fmt_num(v), "baseline": _fmt_num(bv) if bv is not None else "---", "improvement": imp})
    for i, r in enumerate((manifest or {}).get("results") or [], 1):
        if not isinstance(r, dict) or not _is_num(r.get("value")): continue
        qid, mn, v, bv = str(r.get("question_id") or f"R{i}"), str(r.get("metric") or r.get("name") or "metric"), float(r["value"]), (float(r["baseline_value"]) if _is_num(r.get("baseline_value")) else None)
        ver, nat = bool(r.get("verified")), nature(r)
        tier, st = ("TIER_1_HEADLINE", "retained") if (ver and bv is not None) else (("TIER_2_BOUNDED_BODY", "retained") if ver else ("UNVERIFIED", "downgraded"))
        add(f"{qid} {mn} = {_fmt_num(v)}", v, f"results-manifest.json#results[{i-1}].value", nat, tier, st, f"verified={ver}")
        if bv is not None: add(f"{qid} baseline {mn} = {_fmt_num(bv)}", bv, f"results-manifest.json#results[{i-1}].baseline_value", nat, tier, st, f"baseline verified={ver}")
        imp = f"{float(r['delta_pct']):+.1f}%" if _is_num(r.get("delta_pct")) else (f"{(v - bv) / abs(bv) * 100.0:+.1f}%" if (bv is not None and bv != 0.0) else "---")
        rows.append({"task": _task_label(qid), "model": str(r.get("model") or r.get("selected_model") or ""), "metric": _humanize(mn), "proposed": _fmt_num(v), "baseline": _fmt_num(bv) if bv is not None else "---", "improvement": imp})
    prose_claims: list[tuple[str, str, str]] = []
    for pat in (_M_VS_RE, _M_PAR_RE):
        for m in pat.finditer(prose): prose_claims.extend([(m.group(1), m.group(2), "proposed"), (m.group(1), m.group(3), "baseline")])
    for pat in (_M_CLAIM_RE, _M_BARE_RE):
        for m in pat.finditer(prose): prose_claims.append((m.group(1), m.group(2), "proposed"))
    seen_p = set()
    for mn, mv, role in prose_claims:
        ck, _ = _canon_metric(mn); sig = (ck, mv, role)
        if sig in seen_p: continue
        is_pct = mv.endswith("%")
        try: num = float(mv.rstrip("%"))
        except ValueError: continue
        cands = (midx["by_canon"].get((ck, role == "baseline")) or (midx["baseline"] if role == "baseline" else (midx["primary"] or midx["all"]))) if manifest else []
        if manifest and _float_match(num, is_pct, cands): continue
        seen_p.add(sig)
        add(f"{mn}{' (baseline)' if role == 'baseline' else ''} = {mv}", mv, "manuscript_only_unreproduced", "unverified", "UNVERIFIED", "downgraded", "Metric in manuscript does not match results-manifest.json.")
    return claims, rows

def audit_tex_language(tex_text: str) -> dict[str, Any]:
    cjk, snips, slog, nc = 0, [], [], []
    for i, ln in enumerate(tex_text.splitlines(), 1):
        if ln.lstrip().startswith("%"): continue
        nc.append(ln)
        if h := _CJK_RE.findall(ln):
            cjk += len(h)
            if len(snips) < 20: snips.append({"line": i, "snippet": ln.strip()[:120]})
        for p in _SLOGAN_RES:
            for m in p.finditer(ln):
                if (t := m.group(0).strip()) and t not in slog: slog.append(t)
        if _WORKFLOW_RE.search(ln) and ln.strip()[:80] not in slog: slog.append(ln.strip()[:80])
    unres = sorted(set(_TPL_TOK_RE.findall(tex_text)))
    ph = sorted({f"[{m.group(1).replace(chr(92) + '_', '_')}]" for m in _TODO_TOK_RE.finditer("\n".join(nc))})
    return {"cjk_count": cjk, "cjk_snippets": snips, "unresolved_template_tokens": unres, "template_placeholders": ph, "ungrounded_slogans": slog, "clean_english": bool(cjk == 0 and not unres and not slog)}

def _claims_verified(claims: list[dict[str, Any]], warns: list[dict[str, Any]], has_manifest: bool) -> tuple[bool, int]:
    unv = [c for c in claims if isinstance(c, dict) and (c.get("data_nature") == "unverified" or c.get("tier") == "UNVERIFIED" or c.get("source_path") == "manuscript_only_unreproduced" or c.get("status") in {"downgraded", "dropped"})]
    return bool(has_manifest and not unv and not any(w.get("code") == "FIGURE_MANIFEST_MISMATCH" for w in warns if isinstance(w, dict))), len(unv)

def _compile_tex(out_d: Path, tex_p: Path, do_compile: bool) -> dict[str, Any]:
    base = {"compiler": None, "exit_code": None, "pdf_path": None, "pdf_sha256": None, "log_path": None}
    if not do_compile: return {"status": "COMPILE_SKIPPED", **base}
    cands = [(n, b) for n in ("latexmk", "pdflatex", "xelatex") if (b := shutil.which(n)) and (n != "latexmk" or shutil.which("perl"))]
    if not cands: return {"status": "COMPILER_UNAVAILABLE", **base}
    for n, b in cands:
        cmd = [b, "-pdf", "-interaction=nonstopmode", "-halt-on-error", tex_p.name] if n == "latexmk" else [b, "-interaction=nonstopmode", "-halt-on-error", tex_p.name]
        rc = -1
        for _ in range(1 if n == "latexmk" else 2):
            rc = subprocess.run(cmd, cwd=out_d, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).returncode
            if rc != 0: break
        pdf = out_d / "main.pdf"
        if rc == 0 and pdf.is_file() and pdf.stat().st_size > 0:
            return {"status": "COMPILE_SUCCESS", "compiler": n, "exit_code": 0, "pdf_path": "main.pdf", "pdf_sha256": sha256_file(pdf), "log_path": "main.log" if (out_d / "main.log").is_file() else None}
    return {"status": "COMPILE_FAILED", **base}

def convert_to_ieee_conference(source: Path | str, output_dir: Path | str | None = None, *, title: str | None = None, results_path: Path | str | None = None, figures_dir: Path | str | None = None, compile_pdf: bool = False, overwrite: bool = False) -> dict[str, Any]:
    """Convert a QIMEN competition project or Markdown/TeX paper into an IEEEtran conference package."""
    src_p = Path(source).expanduser().resolve()
    out_d = _ensure_external(Path(output_dir) if output_dir is not None else (src_p.parent / "conference_ieee"))
    if out_d.exists():
        if out_d.is_file(): raise ValueError(f"OUTPUT_PATH_IS_FILE: {out_d}")
        if any(out_d.iterdir()) and not overwrite: raise FileExistsError(f"OUTPUT_DIR_NOT_EMPTY: {out_d}")
    out_d.mkdir(parents=True, exist_ok=True)
    disc = _discover_inputs(src_p, Path(results_path) if results_path else None, Path(figures_dir) if figures_dir else None)
    raw_src = disc["md_path"].read_text(encoding="utf-8")
    raw_md = _tex_to_markdown(raw_src) if disc["md_path"].suffix.lower() == ".tex" else raw_src
    manifest, pack, clm_ledger = disc["manifest"], disc["pack"], disc["claim_ledger"]
    pre_md, secs = split_top_level_sections(raw_md)
    m_h1 = re.search(r"(?m)^#\s+(.+)$", pre_md)
    r_title = ((title or "").strip() or (m_h1.group(1).strip() if m_h1 else "") or str((pack or {}).get("title") or "").strip() or disc["md_path"].stem).strip("*").strip()
    buckets: dict[str, list[tuple[str, str]]] = {k: [] for k, _ in SECTION_ORDER}
    buckets["abstract"], buckets["references"], sec_map, warns, raw_kw = [], [], [], [], ""
    for ln in pre_md.splitlines():
        if (m := _KW_RE.match(ln)) and not raw_kw: raw_kw = m.group(1).strip()
    for rh, c in secs:
        tgt, act, rsn = _classify_heading(rh)
        if tgt is None: sec_map.append({"original_heading": rh, "conference_section": None, "action": act, "reason": rsn}); continue
        if tgt == "abstract":
            kept = []
            for ln in c.splitlines():
                if (m := _KW_RE.match(ln)) and not raw_kw: raw_kw = m.group(1).strip()
                else: kept.append(ln)
            c = "\n".join(kept).strip()
        buckets[tgt].append((rh, c)); sec_map.append({"original_heading": rh, "conference_section": SECTION_ROMAN_TITLES[tgt], "action": act, "reason": rsn})
    ref_entries = _parse_refs([c for _, c in buckets["references"]], pack)
    bib_keys = {r["key"] for r in ref_entries}
    if not ref_entries: warns.append({"code": "REFERENCES_MISSING", "severity": "medium", "detail": "No references extracted; placeholder emitted."})
    prose_all = "\n\n".join(_clean_text(c, manifest) for k in ("abstract", *(s for s, _ in SECTION_ORDER)) for _, c in buckets[k])
    midx = _build_manifest_index(manifest)
    claims, mrows = _extract_claims(manifest, clm_ledger, prose_all, midx)
    if any(c.get("data_nature") == "synthetic_demo" for c in claims):
        warns.append({"code": "SYNTHETIC_DEMO_DATA_USED", "severity": "medium", "detail": "Source manifest declares synthetic_demo data."})
    fig_ledger, copied, used_n, cnts, def_figs = [], {}, set(), {"fig": 0, "tab": 0}, []
    rkw: dict[str, Any] = dict(fig_roots=disc["fig_roots"], source_root=disc["source_root"], output_dir=out_d, figure_ledger=fig_ledger, copied_by_src=copied, used_target_names=used_n, manifest_index=midx, warnings=warns, bib_keys=bib_keys, counters=cnts)
    abs_md = _clean_text("\n\n".join(c for _, c in buckets["abstract"]), manifest)
    abs_tex = re.sub(r"\s*\\cite(?:\[[^\]]*\])?\{[^}]+\}", "", _render_md(abs_md, sec_title="Abstract", allow_figs=False, deferred=def_figs, **rkw)) if abs_md else escape_latex("[ABSTRACT_TODO: Summarize motivation, methodology, and verified findings.]")
    en_kw = [t for t in (x.strip("* ").rstrip(".") for x in re.split(r"[,;；、]+", raw_kw)) if t and not _CJK_RE.search(t)]
    kws = ", ".join(en_kw) if en_kw else "[KEYWORDS_TODO]"
    if not en_kw: warns.append({"code": "KEYWORDS_TODO_OR_NON_ENGLISH", "severity": "medium", "detail": "Missing/non-English keywords replaced with [KEYWORDS_TODO]."})
    body_parts = []
    for key, stitle in SECTION_ORDER:
        body_parts.append(f"\\section{{{escape_latex(stitle)}}}")
        sch: list[str] = []
        for oh, rc in buckets[key]:
            wc = "\n".join(ln for ln in rc.splitlines() if not _MEMO_HDR_RE.match(ln)) if (key == "conclusion" and _MEMO_HEAD_RE.search(oh)) else rc
            if cl := _clean_text(wc, manifest):
                if len(buckets[key]) > 1 and key in {"methodology", "experiments"}:
                    sh = _QA_PFX_RE.sub("", strip_heading_number(oh)).strip()
                    if sh and sh.casefold() != stitle.casefold(): sch.append(f"\\subsection{{{escape_latex(sh)}}}")
                if rd := _render_md(cl, sec_title=stitle, **rkw): sch.append(rd)
        if key == "related_work" and not sch:
            sch.append((f"Prior studies include \\cite{{{','.join(r['key'] for r in ref_entries[:5])}}}. " if ref_entries else "") + escape_latex("[RELATED_WORK_TODO: Expand literature synthesis.]"))
        elif key == "experiments":
            sch.extend(def_figs)
            if mrows:
                cnts["tab"] += 1
                hdr = "| Task | Model | Metric | Proposed | Baseline | Improvement |\n| --- | --- | --- | --- | --- | --- |\n" + "\n".join(f"| {r['task']} | {r['model'] or '---'} | {r['metric']} | {r['proposed']} | {r['baseline']} | {r['improvement']} |" for r in mrows)
                sch.append(_ieee_table(hdr, "Quantitative Performance Comparison Between Proposed Models and Baselines", cnts["tab"], stitle))
            for qid, qd in ((manifest or {}).get("questions") or {}).items():
                if not isinstance(qd, dict): continue
                for fg in qd.get("figures") or []:
                    if isinstance(fg, dict) and fg.get("path"):
                        cap = str(fg.get("caption") or f"Quantitative evaluation for {_task_label(str(qid), qd)}")
                        if info := _register_figure(str(fg["path"]), cap, disc["fig_roots"], disc["source_root"], out_d, fig_ledger, copied, used_n, midx, warns):
                            if not any(info["rel_target"] in s for s in sch):
                                cnts["fig"] += 1; sch.append(_render_fig(info, cap, cnts["fig"]))
        elif key == "sensitivity_limitations" and not sch: sch.append(escape_latex("[SENSITIVITY_AND_LIMITATIONS_TODO: Report sensitivity checks and scope boundaries.]"))
        elif key == "conclusion" and not sch: sch.append(escape_latex("[CONCLUSION_TODO: Summarize verified findings and future work.]"))
        body_parts.append("\n\n".join(sch))
    bib_p = write_text(out_d / "references.bib", _render_bib(ref_entries))
    ref_tex = "\\begin{thebibliography}{99}\n" + ("\n".join(f"\\bibitem{{{r['key']}}} {escape_latex(r['text'])}" for r in ref_entries) if ref_entries else "\\bibitem{ref_todo} " + escape_latex("[REFERENCES_TODO: Add verified references.]")) + "\n\\end{thebibliography}"
    tex_doc = _IEEE_TEMPLATE.replace("{{TITLE}}", escape_latex(r_title)).replace("{{AUTHORS}}", DEFAULT_AUTHOR_BLOCK).replace("{{ABSTRACT}}", abs_tex).replace("{{KEYWORDS}}", escape_latex(kws)).replace("{{BODY}}", "\n\n".join(body_parts)).replace("{{REFERENCES}}", ref_tex)
    tex_p = write_text(out_d / "main.tex", tex_doc)
    lang_aud = audit_tex_language(tex_doc)
    all_ver, unv_cnt = _claims_verified(claims, warns, manifest is not None)
    todos = [{"item": k, "required": "mandatory", "action": f"Replace [{k.upper()}_TBD] before submission."} for k in ("author_name", "affiliation", "email")]
    if lang_aud["cjk_count"] > 0: todos.append({"item": "english_translation", "required": "required", "action": f"Translate {lang_aud['cjk_count']} CJK char(s)."})
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "status": "CONVERTED", "generated_at": utc_now(), "source_mode": disc["source_mode"],
        "source_markdown": disc["md_path"].name, "title": r_title, "output_dir": str(out_d), "main_tex": str(tex_p),
        "main_tex_sha256": sha256_file(tex_p), "references_bib": str(bib_p), "references_bib_sha256": sha256_file(bib_p),
        "reference_keys": [r["key"] for r in ref_entries], "has_results_manifest": manifest is not None,
        "all_claims_verified": all_ver, "unverified_claims_count": unv_cnt,
        "figure_manifest_mismatches": [w for w in warns if w.get("code") == "FIGURE_MANIFEST_MISMATCH"],
        "warnings": warns, "section_map": sec_map, "claim_evidence": claims, "figure_ledger": fig_ledger,
        "language_audit": lang_aud, "submission_todos": todos, "compilation": _compile_tex(out_d, tex_p, compile_pdf),
    }
    payload["audit_json"] = str(write_json(out_d / "conversion-audit.json", payload))
    payload["audit_md"] = str(write_text(out_d / "conversion-audit.md", f"# IEEE Conference Conversion Audit\n\n- Title: {r_title}\n- Claims verified: `{all_ver}` ({len(claims)} claims, {unv_cnt} unverified)\n- Figures: {len(fig_ledger)}\n- CJK leaks: {lang_aud['cjk_count']}\n"))
    return payload

def audit_conference_dir(conference_dir: Path | str) -> dict[str, Any]:
    """Re-audit a generated IEEE conference directory for links, citations, CJK leaks, claims, and file sync."""
    cd = Path(conference_dir).expanduser().resolve()
    tp = cd / "main.tex"
    if not tp.is_file(): raise FileNotFoundError(f"MAIN_TEX_NOT_FOUND: {tp}")
    tex = tp.read_text(encoding="utf-8")
    nc = "\n".join(ln for ln in tex.splitlines() if not ln.lstrip().startswith("%"))
    sha, la = sha256_file(tp), audit_tex_language(tex)
    refs = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", nc)
    valid = [r for r in refs if (cd / r).is_file() or (cd / "figures" / r).is_file()]
    missing = [r for r in refs if r not in valid]
    bp = cd / "references.bib"; bib_ok = bp.is_file(); bib_sync = bib_ok
    defined = set(re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", nc))
    if bib_ok and re.search(r"\\bibliography\{[^}]+\}", nc): defined.update(re.findall(r"@\w+\s*\{\s*([^,\s}]+)\s*,", bp.read_text(encoding="utf-8")))
    unres_c = sorted({k.strip() for g in re.findall(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}", nc) for k in g.split(",") if k.strip() and k.strip() not in defined})
    aj, am = cd / "conversion-audit.json", cd / "conversion-audit.md"
    mpres = aj.is_file() and am.is_file()
    synced = all_ver = False; unv_cnt = 0; fhash_mm, mm_keys, fman_mm, swarns = [], [], [], []
    if aj.is_file():
        st = _read_json(aj) or {}
        mm_keys = [k for k in ("section_map", "claim_evidence", "figure_ledger", "language_audit", "submission_todos") if k not in st]
        synced = bool(mpres and not mm_keys and st.get("main_tex_sha256") == sha)
        if st.get("references_bib_sha256"): bib_sync = bool(bib_ok and sha256_file(bp) == st["references_bib_sha256"])
        for row in st.get("figure_ledger") or []:
            if isinstance(row, dict) and row.get("status") == "kept" and row.get("target_relative_path"):
                fp = cd / str(row["target_relative_path"])
                if not fp.is_file() or sha256_file(fp) != row.get("sha256"): fhash_mm.append(str(row["target_relative_path"]))
        swarns = [w for w in (st.get("warnings") or []) if isinstance(w, dict)]
        fman_mm = [w for w in swarns if w.get("code") == "FIGURE_MANIFEST_MISMATCH"]
        all_ver, unv_cnt = _claims_verified(st.get("claim_evidence") or [], swarns, bool(st.get("has_results_manifest")))
    struct_err = bool(missing or not mpres or not synced or mm_keys or fhash_mm or not bib_ok or not bib_sync or unres_c or fman_mm or la["unresolved_template_tokens"])
    pend_err = bool(la["cjk_count"] > 0 or la["template_placeholders"] or la["ungrounded_slogans"] or not all_ver or any(w.get("code") == "SYNTHETIC_DEMO_DATA_USED" for w in swarns))
    status = "AUDIT_ISSUES_FOUND" if struct_err else ("NEEDS_AUTHOR_ACTION" if pend_err else "READY_FOR_AUTHOR_REVIEW")
    return {"schema_version": SCHEMA_VERSION, "status": status, "conference_dir": str(cd), "main_tex_sha256": sha, "manifest_present": mpres,
            "tex_file_synced": synced, "manifest_in_sync": synced, "all_claims_verified": all_ver, "unverified_claims_count": unv_cnt,
            "references_bib_present": bib_ok, "references_bib_synced": bib_sync, "unresolved_citations": unres_c,
            "missing_manifest_keys": mm_keys, "figure_hash_mismatches": fhash_mm, "figure_manifest_mismatches": fman_mm,
            "warnings": swarns, "figure_links": {"total": len(refs), "valid": len(valid), "missing": missing}, "language_audit": la}
