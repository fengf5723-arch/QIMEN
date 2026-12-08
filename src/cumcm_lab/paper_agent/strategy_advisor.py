"""General bilingual modeling-strategy advisor and C-R-F innovation card generator.

Provides problem-agnostic mathematical-structure classification across English
(APMCM / MCM / ICM) and Chinese (CUMCM) competition statements, empirical
dataset-regime profiling, cross-lingual historical knowledge-base retrieval,
and structured Candidate-Rival-Falsifier (C-R-F) modeling guidance.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Dataset profiling
# ---------------------------------------------------------------------------

_ID_LIKE_HEADERS = frozenset(
    {
        "id",
        "index",
        "idx",
        "day",
        "date",
        "time",
        "timestamp",
        "step",
        "period",
        "year",
        "month",
        "序号",
        "编号",
        "日期",
        "时间",
        "样本",
    }
)

_MISSING_TOKENS = frozenset({"", "na", "n/a", "nan", "null", "none", "-", "--", "missing"})


def _is_missing_cell(raw: str) -> bool:
    return raw.strip().lower() in _MISSING_TOKENS


def _parse_finite_float(raw: str) -> float | None:
    if _is_missing_cell(raw):
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _max_pairwise_abs_corr(columns: list[list[float | None]]) -> float:
    """Compute maximum |Pearson r| across numeric columns using complete pairs."""
    n_cols = len(columns)
    if n_cols < 2:
        return 0.0
    max_corr = 0.0
    for i in range(n_cols):
        col_i = columns[i]
        for j in range(i + 1, n_cols):
            col_j = columns[j]
            xs: list[float] = []
            ys: list[float] = []
            for a, b in zip(col_i, col_j):
                if a is not None and b is not None:
                    xs.append(a)
                    ys.append(b)
            if len(xs) < 5:
                continue
            mean_x = sum(xs) / len(xs)
            mean_y = sum(ys) / len(ys)
            sxx = sum((x - mean_x) ** 2 for x in xs)
            syy = sum((y - mean_y) ** 2 for y in ys)
            if sxx <= 1e-18 or syy <= 1e-18:
                continue
            sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
            r = abs(sxy / math.sqrt(sxx * syy))
            if math.isfinite(r) and r > max_corr:
                max_corr = min(r, 1.0)
    return max_corr


def profile_project_datasets(project_dir: Path | None) -> list[dict[str, Any]]:
    """Scan up to 10 CSV files under project_dir and summarize data-regime diagnostics."""
    if project_dir is None:
        return []
    root = Path(project_dir)
    if not root.is_dir():
        return []

    seen: set[Path] = set()
    csv_files: list[Path] = []
    for pattern in ("data/raw/*.csv", "data/*.csv", "*.csv"):
        for cand in sorted(root.glob(pattern)):
            if not cand.is_file():
                continue
            resolved = cand.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            csv_files.append(resolved)
            if len(csv_files) >= 10:
                break
        if len(csv_files) >= 10:
            break

    profiles: list[dict[str, Any]] = []
    for csv_path in csv_files:
        try:
            with csv_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
                raw_rows = [
                    [cell.strip() for cell in row]
                    for row in csv.reader(handle)
                    if any(cell.strip() for cell in row)
                ]
        except OSError:
            continue
        if not raw_rows:
            continue

        first_row = raw_rows[0]
        has_header = any(cell and _parse_finite_float(cell) is None for cell in first_row)
        headers = [c.lower() for c in first_row] if has_header else []
        data_rows = raw_rows[1:] if has_header else raw_rows
        n_rows = len(data_rows)
        if n_rows == 0:
            continue

        max_cols = max(len(r) for r in data_rows)
        numeric_cols: list[tuple[str, list[float], list[float | None]]] = []
        missing_rates: list[float] = []

        for col_idx in range(max_cols):
            col_name = headers[col_idx] if col_idx < len(headers) else f"col_{col_idx}"
            aligned: list[float | None] = []
            present_vals: list[float] = []
            missing_count = 0
            for r in data_rows:
                raw_cell = r[col_idx] if col_idx < len(r) else ""
                if _is_missing_cell(raw_cell):
                    missing_count += 1
                    aligned.append(None)
                else:
                    parsed = _parse_finite_float(raw_cell)
                    aligned.append(parsed)
                    if parsed is not None:
                        present_vals.append(parsed)
            if col_name not in _ID_LIKE_HEADERS:
                missing_rates.append(missing_count / n_rows)
            if present_vals:
                numeric_cols.append((col_name, present_vals, aligned))

        value_entries = [
            (vals, aligned)
            for name, vals, aligned in numeric_cols
            if name not in _ID_LIKE_HEADERS
        ]
        if not value_entries and numeric_cols:
            value_entries = [(numeric_cols[-1][1], numeric_cols[-1][2])]

        zero_rate = 0.0
        cv = 0.0
        max_abs_corr = 0.0
        if value_entries:
            zero_rates: list[float] = []
            cvs: list[float] = []
            for vals, _ in value_entries:
                zr = sum(1 for v in vals if abs(v) <= 1e-12) / len(vals)
                zero_rates.append(zr)
                if len(vals) > 1:
                    mean_v = sum(vals) / len(vals)
                    var_v = sum((v - mean_v) ** 2 for v in vals) / (len(vals) - 1)
                    cvs.append((math.sqrt(var_v) / abs(mean_v)) if abs(mean_v) > 1e-12 else 0.0)
                else:
                    cvs.append(0.0)
            zero_rate = max(zero_rates)
            cv = max(cvs)
            max_abs_corr = _max_pairwise_abs_corr([aligned for _, aligned in value_entries])

        missing_rate = max(missing_rates) if missing_rates else 0.0
        profiles.append(
            {
                "name": csv_path.stem,
                "n_rows": n_rows,
                "n_numeric_cols": len(value_entries),
                "zero_rate": round(zero_rate, 4),
                "cv": round(cv, 4),
                "missing_rate": round(missing_rate, 4),
                "max_abs_corr": round(max_abs_corr, 4),
            }
        )
    return profiles


# ---------------------------------------------------------------------------
# Bilingual language detection, title & question parsing
# ---------------------------------------------------------------------------

_CN_NUM_MAP = {
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
}

_ROMAN_NUM_MAP = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
}

_EN_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "onto",
        "your", "their", "have", "has", "had", "are", "was", "were", "will",
        "would", "should", "could", "can", "may", "might", "must", "shall",
        "using", "use", "used", "based", "given", "problem", "problems",
        "question", "questions", "task", "tasks", "part", "model", "models",
        "modeling", "modelling", "data", "results", "result", "analysis",
        "analyze", "analyse", "please", "develop", "build", "construct",
        "formulate", "establish", "design", "provide", "give", "show",
        "determine", "find", "calculate", "compute", "discuss", "explain",
        "describe", "paper", "report", "team", "appendix", "table", "figure",
        "each", "all", "any", "some", "more", "most", "other", "such", "than",
        "then", "when", "where", "which", "while", "under", "over", "between",
        "across", "through", "about", "above", "below", "following",
    }
)

_ZH_STOPWORDS = frozenset(
    {
        "问题", "模型", "数学模型", "数据", "分析", "方案", "计算", "给出",
        "建立", "设计", "讨论", "说明", "研究", "结果", "附件", "表格",
        "假设", "条件", "情况", "方法", "进行", "需要", "要求", "根据",
        "利用", "结合", "考虑", "合理", "相应", "相关", "具体", "实际",
    }
)

_EXPLICIT_Q_HEADER = (
    r"(?:^|\n)\s*(?:(?:#{1,4}\s*)|(?:\*\*\s*)|(?:[-*]\s*))?"
    r"(?:"
    r"问题\s*([一二三四五六七八1-8])"
    r"|第\s*([一二三四五六七八1-8])\s*问"
    r"|任务\s*([一二三四五六七八1-8])"
    r"|\(?([1-8])\)?[\.、\)]\s*问题"
    r"|(?:Problem|Task|Question|Part|Sub-?problem|Requirement)\s*([1-8]|[IVX]{1,4})\b"
    r"|Q([1-8])(?=\s*[:：\.\-\)]|\s+)"
    r")"
    r"\s*(?:\*\*)?\s*[:：\.\-\)]?\s*"
)

_EXPLICIT_Q_PATTERN = re.compile(
    _EXPLICIT_Q_HEADER
    + r"([^\n]*(?:\n(?!" + _EXPLICIT_Q_HEADER.lstrip(r"(?:^|\n)") + r")[^\n]*)*)",
    re.IGNORECASE,
)

_NUMBERED_ITEM_PATTERN = re.compile(
    r"(?:^|\n)\s*(?:\(?([1-8])\)?[\.\)、])\s+([^\n]*(?:\n(?!\s*(?:\(?[1-8]\)?[\.\)、])\s+)[^\n]*)*)"
)


def _detect_language(text: str) -> str:
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    en_words = re.findall(r"\b[A-Za-z]{2,}\b", text)
    if cjk_count >= 8 and cjk_count >= len(en_words) * 0.5:
        return "zh"
    if len(en_words) >= 4:
        return "en"
    return "zh" if cjk_count > 0 else "en"


def _normalize_q_number(raw: str) -> str:
    token = raw.strip()
    if token in _CN_NUM_MAP:
        return _CN_NUM_MAP[token]
    lower = token.lower()
    if lower in _ROMAN_NUM_MAP:
        return _ROMAN_NUM_MAP[lower]
    return token


def _extract_title(text: str, language: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    fallback = "Unnamed Modeling Problem" if language == "en" else "未命名赛题"
    title = lines[0].lstrip("#").strip() if lines else fallback
    for ln in lines[:8]:
        cleaned = ln.lstrip("#").strip()
        m_en = re.search(
            r"(?:(?:\d{4}\s+)?(?:APMCM|MCM|ICM|CUMCM)\s+)?(?:Problem|Question)\s+[A-F]\s*[:\-–—]\s*(.+)",
            cleaned,
            re.IGNORECASE,
        )
        if m_en and len(m_en.group(1).strip()) >= 3:
            return m_en.group(1).strip()
        m_title = re.search(r"(?:Title|题目)\s*[:：]\s*(.+)", cleaned, re.IGNORECASE)
        if m_title and len(m_title.group(1).strip()) >= 3:
            return m_title.group(1).strip()
        m_zh = re.search(r"[A-F]\s*题\s*[:：\-–—]?\s*(.+)", cleaned)
        if m_zh and len(m_zh.group(1).strip()) >= 3:
            return m_zh.group(1).strip()
    return title or fallback


def _extract_questions(text: str) -> list[dict[str, str]]:
    questions: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for match in _EXPLICIT_Q_PATTERN.finditer(text):
        raw_num = next((g for g in match.groups()[:6] if g), str(len(questions) + 1))
        q_num = _normalize_q_number(raw_num)
        qid = f"Q{q_num}"
        if qid in seen_ids:
            continue
        body = " ".join(line.strip() for line in (match.group(7) or "").splitlines() if line.strip())
        if not body:
            continue
        seen_ids.add(qid)
        questions.append({"question_id": qid, "statement": body[:600]})

    if not questions:
        numbered = list(_NUMBERED_ITEM_PATTERN.finditer(text))
        if len(numbered) >= 2 and numbered[0].group(1) == "1":
            for match in numbered:
                qid = f"Q{match.group(1)}"
                if qid in seen_ids:
                    continue
                body = " ".join(line.strip() for line in (match.group(2) or "").splitlines() if line.strip())
                if body:
                    seen_ids.add(qid)
                    questions.append({"question_id": qid, "statement": body[:600]})

    if not questions:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        questions.append({"question_id": "Q1", "statement": " ".join(lines[:10])[:600]})
    return questions


# ---------------------------------------------------------------------------
# General bilingual mathematical-structure archetypes (6 structural families)
# ---------------------------------------------------------------------------


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_ARCHETYPES: list[dict[str, Any]] = [
    {
        "id": "mechanistic_ode",
        "structure_family": "mechanistic_dynamical",
        "domain": "mechanism",
        "kb_tags": ("mechanistic_model", "physical_modeling", "parameter_estimation", "control"),
        "en_signals": (
            (_rx(r"\bode(?:s)?\b"), 4),
            (_rx(r"\bpde(?:s)?\b"), 4),
            (_rx(r"\bdifferential\s+equation"), 4),
            (_rx(r"\bdynamic(?:al|s)\b"), 3),
            (_rx(r"\bmechanis(?:m|tic)\b"), 3),
            (_rx(r"\bkinetic(?:s)?\b"), 3),
            (_rx(r"\bconservation(?:\s+law)?\b"), 3),
            (_rx(r"\bheat\s+(?:transfer|conduction|dissipation|equation)\b"), 3),
            (_rx(r"\bthermal\b"), 2),
            (_rx(r"\bdiffusion\b"), 3),
            (_rx(r"\breaction(?:\s+rate)?\b"), 2),
            (_rx(r"\b(?:sir|seir|lotka|predator[- ]prey|epidemic)\b"), 3),
            (_rx(r"\btrajectory\b"), 2),
            (_rx(r"\b(?:velocity|acceleration|torque|momentum|stress|strain)\b"), 2),
            (_rx(r"\b(?:fluid|flow\s+rate|pressure|viscosity|convection)\b"), 2),
            (_rx(r"\b(?:geometr(?:y|ic)|angle|incidence|reflection|refraction|optics|ray)\b"), 2),
            (_rx(r"\b(?:temperature|concentration|radiation|solar|circuit|voltage|current)\b"), 1),
            (_rx(r"\b(?:equilibrium|oscillat\w*|decay|growth\s+rate|calibrat\w*)\b"), 2),
            (_rx(r"\bphysics|physical\s+model\b"), 3),
        ),
        "zh_signals": (
            ("微分方程", 4),
            ("动力学", 4),
            ("机理", 3),
            ("守恒", 3),
            ("演化方程", 3),
            ("状态方程", 3),
            ("热传导", 3),
            ("传热", 2),
            ("扩散", 2),
            ("流体", 2),
            ("力学", 2),
            ("运动学", 2),
            ("轨迹", 2),
            ("几何", 2),
            ("角度", 2),
            ("反射", 2),
            ("折射", 2),
            ("光学", 2),
            ("速率", 2),
            ("温度", 1),
            ("浓度", 1),
            ("压强", 1),
            ("平衡态", 2),
            ("参数标定", 2),
        ),
        "cards": {
            "zh": {
                "baseline_model": "静态平衡近似 / 线性化降阶基线 (Static Equilibrium / Linearized Baseline)",
                "rival_model": "无物理约束黑箱多项式或通用代理回归 (Unconstrained Black-Box Surrogate)",
                "structural_innovation": "守恒律与边界条件嵌入的耦合微分方程机理模型与可识别性参数标定 (Conservation-Constrained Mechanistic ODE & Identifiable Calibration)",
                "pain_point": "纯数据黑箱拟合违背质量/能量守恒、单调性或几何边界条件，在有限样本外推与极端工况下易出现反物理震荡",
                "mechanism": "由第一性原理建立耦合微分/代数方程，将守恒律与物理边界作为结构先验嵌入非线性最小二乘参数标定，并量化雅可比协方差与参数置信区间",
                "falsifier": "开展解析特例/极限边界复算、积分步长与容差加密收敛验证（如 RK45 vs Radau 刚性校核）及守恒残差检验",
                "pitfalls": [
                    "严禁在未核验量纲一致性、积分容差收敛性与极限特例的情况下直接外推数值拟合结果",
                    "参数标定须报告雅可比条件数与不确定区间，不得隐藏参数不可识别性",
                ],
            },
            "en": {
                "baseline_model": "Static Equilibrium / Linearized Reduced-Order Baseline",
                "rival_model": "Unconstrained Black-Box Polynomial or Surrogate Fit",
                "structural_innovation": "Conservation-Constrained Coupled ODE/Mechanistic Model with Identifiability-Checked Parameter Calibration",
                "pain_point": "Pure black-box regression violates conservation laws, monotonicity, or geometric boundaries and produces non-physical extrapolation under sparse telemetry.",
                "mechanism": "Encode physical/geometric balance laws as coupled differential-algebraic equations, calibrate parameters via bounded nonlinear least squares with Jacobian covariance, and propagate boundary constraints.",
                "falsifier": "Verify analytical limiting cases, run solver tolerance-refinement convergence checks (RK45 vs Radau stiffness test), and audit conservation-invariant residuals.",
                "pitfalls": [
                    "Never extrapolate fitted curves without checking dimensional consistency, solver tolerance convergence, and limiting-case behavior.",
                    "Always report Jacobian condition number and parameter confidence intervals to surface identifiability limits.",
                ],
            },
        },
    },
    {
        "id": "constrained_optimization",
        "structure_family": "constrained_optimization",
        "domain": "optimization",
        "kb_tags": ("optimization", "integer_programming", "scheduling", "routing", "graph_theory"),
        "en_signals": (
            (_rx(r"\boptimi[sz](?:e|ation|ing)\b"), 3),
            (_rx(r"\boptimal\b"), 2),
            (_rx(r"\bminimi[sz](?:e|ing|ation)\b"), 2),
            (_rx(r"\bmaximi[sz](?:e|ing|ation)\b"), 2),
            (_rx(r"\bschedul(?:e|ing)\b"), 3),
            (_rx(r"\b(?:shift|roster|timetable|staffing)\b"), 3),
            (_rx(r"\b(?:rout(?:e|ing)|vrp|tsp|shortest\s+path|network\s+flow)\b"), 3),
            (_rx(r"\b(?:facility\s+location|site\s+selection|layout)\b"), 3),
            (_rx(r"\b(?:allocat(?:e|ion)|assign(?:ment)?|dispatch(?:ing)?)\b"), 3),
            (_rx(r"\b(?:integer\s+program\w*|milp|linear\s+program\w*|lp\b|cp-?sat|convex\s+opt\w*|nonlinear\s+program\w*)\b"), 4),
            (_rx(r"\bconstraint(?:s)?\b"), 2),
            (_rx(r"\b(?:capacity|budget|inventory|knapsack|packing|resource)\b"), 2),
            (_rx(r"\b(?:pareto|multi-?objective|trade-?off)\b"), 3),
            (_rx(r"\bfeasible|feasibility\b"), 2),
        ),
        "zh_signals": (
            ("优化", 3),
            ("整数规划", 4),
            ("线性规划", 4),
            ("非线性规划", 4),
            ("规划", 2),
            ("调度", 3),
            ("排班", 3),
            ("排程", 3),
            ("路径", 3),
            ("选址", 3),
            ("分配", 3),
            ("指派", 3),
            ("配送", 3),
            ("网络流", 3),
            ("装箱", 3),
            ("多目标", 3),
            ("帕累托", 3),
            ("约束", 2),
            ("容量", 2),
            ("预算", 2),
            ("最大化", 2),
            ("最小化", 2),
            ("资源配置", 3),
        ),
        "cards": {
            "zh": {
                "baseline_model": "贪心规则启发式 / 线性松弛基线 (Greedy Rule / LP Relaxation Baseline)",
                "rival_model": "截断候选子集规划或无可行性复核的元启发式搜索 (Truncated Heuristic / Unverified Metaheuristic)",
                "structural_innovation": "稀疏矩阵精确 MILP/CP-SAT（或确定性多起点约束 NLP）与 epsilon-约束帕累托前沿分解 (Exact Sparse MILP/CP-SAT & Pareto Frontier Decomposition)",
                "pain_point": "大规模时空/资源耦合约束采用贪心或截断启发式易丢失全局结构、拉大对偶间隙，且常漏检时序前缀容量等硬约束",
                "mechanism": "显式分离决策变量、硬/软约束与量纲，采用稀疏线性/整数规划（HiGHS/OR-Tools CP-SAT）或多起点约束优化求解，并独立复算全部变量边界、整数性与硬约束残差",
                "falsifier": "对比精确模型与规则贪心基线的同口径目标改进，核查相对对偶间隙（MIP gap）与可行性违约量，并执行关键参数扰动敏感性分析",
                "pitfalls": [
                    "严禁只检查周期末总量而漏检过程时序/前缀容量硬约束，所有硬约束违约量必须独立复算",
                    "未证明全局最优或存在非零 MIP gap / 限时终止时，严禁使用无限定条件的“全局最优”表述",
                ],
            },
            "en": {
                "baseline_model": "Rule-Based Greedy Heuristic / LP Relaxation Baseline",
                "rival_model": "Truncated Candidate Subset MILP or Unverified Metaheuristic Search",
                "structural_innovation": "Exact Sparse MILP / CP-SAT (or Deterministic Multi-Start Constrained NLP) with Epsilon-Constraint Pareto Decomposition",
                "pain_point": "Greedy heuristics and truncated formulations miss coupled resource/temporal interactions, widen optimality gaps, and frequently violate prefix-capacity or integrality constraints.",
                "mechanism": "Separate decision variables, hard/soft constraints, and units cleanly; solve with sparse MILP/CP-SAT (HiGHS/OR-Tools) or multi-start constrained NLP; independently recompute bound, integrality, and constraint residuals.",
                "falsifier": "Benchmark against the transparent greedy/LP baseline under identical constraints, inspect duality gap and independent feasibility residuals, and run parameter-perturbation sensitivity sweeps.",
                "pitfalls": [
                    "Never trust solver status flags without independently verifying variable bounds, integrality, and every hard constraint.",
                    "Never claim global optimality when a time limit is hit, MIP gap is nonzero, or a nonconvex NLP solver is used.",
                ],
            },
        },
    },
    {
        "id": "time_series_forecasting",
        "structure_family": "time_series_forecasting",
        "domain": "prediction",
        "kb_tags": ("forecasting", "time_series"),
        "en_signals": (
            (_rx(r"\bforecast(?:ing|ed|s)?\b"), 4),
            (_rx(r"\btime[- ]series\b"), 4),
            (_rx(r"\b(?:arima|sarima|ets|holt[- ]winters|prophet|garch)\b"), 4),
            (_rx(r"\bpredict(?:ing|ion|ive|s)?\b"), 2),
            (_rx(r"\bseasonal(?:ity)?\b"), 3),
            (_rx(r"\b(?:trend|temporal|autocorrelation|lag(?:ged)?)\b"), 2),
            (_rx(r"\b(?:future|horizon|next\s+\d+\s+(?:hour|day|week|month|quarter|year)s?)\b"), 3),
            (_rx(r"\b(?:hourly|daily|weekly|monthly|quarterly|annual)\b"), 2),
            (_rx(r"\b(?:demand|load|sales|traffic|price)\s+(?:forecast|prediction|trend)\b"), 3),
            (_rx(r"\b(?:regime\s+shift|structural\s+break|rolling[- ]origin|backtest\w*)\b"), 3),
        ),
        "zh_signals": (
            ("时间序列", 4),
            ("时序", 3),
            ("预测", 3),
            ("季节", 3),
            ("周期性", 2),
            ("趋势", 2),
            ("未来", 2),
            ("走势", 2),
            ("销量", 2),
            ("需求", 2),
            ("负荷", 2),
            ("客流", 2),
            ("日均", 2),
            ("月度", 2),
            ("年度", 2),
            ("滞后", 2),
            ("滚动回测", 3),
            ("体制转换", 3),
        ),
        "cards": {
            "zh": {
                "baseline_model": "季节朴素 / 历史滚动均值 / 末值漂移基线 (Seasonal Naive / Rolling Mean Baseline)",
                "rival_model": "全局单一体制 ARIMA / GBDT / 指数平滑模型 (Unstratified Global ARIMA/GBDT)",
                "structural_innovation": "按体制与变异系数 (CV) 分层的门控混合时序预测与滚动回测残差归因 (Regime-Gated Stratified Hybrid & Rolling-Origin Residual Diagnosis)",
                "pain_point": "存在结构突变、高变异系数或稀疏零值的序列在全局统一复杂模型下易发生方差膨胀与先验错配，导致复杂模型整体误差反输简单基线",
                "mechanism": "严格按时间顺序切分并执行滚动原点回测（Rolling-Origin Backtest），基于残差分解识别体制差异，在同质低噪子集启用结构化外生/跨序列特征，在高噪稀疏体制回退稳健局部基线",
                "falsifier": "在严格时间留出滚动窗口下对比分层门控模型与朴素基线的 WMAPE/MAE/RMSE 及分位数区间覆盖率，检验复杂化是否带来稳健净增益",
                "pitfalls": [
                    "严禁将未来期特征或全样本标准化统计量泄漏至训练窗口",
                    "未确认稳定季节周期时不得盲目启用季节模型；若复杂模型未在滚动回测中击败基线，必须如实诊断而非强行宣称更优",
                ],
            },
            "en": {
                "baseline_model": "Seasonal Naive / Rolling Mean / Drift Baseline",
                "rival_model": "Global Single-Regime ARIMA / Exponential Smoothing / GBDT",
                "structural_innovation": "Regime-Gated Stratified Hybrid Forecasting with Rolling-Origin Backtesting & Residual Dominance Diagnostics",
                "pain_point": "Heterogeneous, intermittent, or regime-shifting series suffer variance inflation and prior mismatch under one-size-fits-all global models, frequently underperforming simple temporal baselines.",
                "mechanism": "Enforce strict chronological splits and rolling-origin cross-validation; diagnose subgroup residual dominance to apply structured covariates only on low-noise regimes while retaining robust local shrinkage on sparse/volatile tails.",
                "falsifier": "Compare WMAPE, MAE, RMSE, and prediction-interval coverage against the seasonal-naive/rolling baseline across multiple rolling origins and regime breakpoints.",
                "pitfalls": [
                    "Never leak future observations or full-series scaling/imputation statistics into training folds.",
                    "Do not activate seasonal terms without verified periodicity; if a complex model fails to beat the simple baseline, diagnose why instead of overclaiming.",
                ],
            },
        },
    },
    {
        "id": "statistical_sampling_testing",
        "structure_family": "statistical_inference",
        "domain": "statistical_decision",
        "kb_tags": ("statistical_inference", "reliability", "decision"),
        "en_signals": (
            (_rx(r"\bacceptance\s+sampling\b"), 4),
            (_rx(r"\bsequential\s+(?:sampling|test|probability\s+ratio)\b"), 4),
            (_rx(r"\bsprt\b"), 4),
            (_rx(r"\bsample\s+size\b"), 3),
            (_rx(r"\bsampling\s+(?:plan|scheme|inspection|strategy)\b"), 4),
            (_rx(r"\b(?:type\s+i|type\s+ii)\s+error\b"), 3),
            (_rx(r"\b(?:operating\s+characteristic|oc\s+curve)\b"), 3),
            (_rx(r"\b(?:reject|accept)\b"), 2),
            (_rx(r"\b(?:confidence\s+level|significance\s+level)\b"), 3),
            (_rx(r"\binspection\b"), 2),
            (_rx(r"\b(?:batch|lot)\b"), 2),
            (_rx(r"\bdefect\s+rate\b"), 2),
        ),
        "zh_signals": (
            ("抽样", 3),
            ("抽样方案", 4),
            ("样本量", 3),
            ("检测次数", 3),
            ("序贯", 4),
            ("OC曲线", 4),
            ("信度", 3),
            ("置信", 2),
            ("显著性", 2),
            ("拒收", 3),
            ("接收", 2),
            ("标称值", 3),
            ("第一类错误", 3),
            ("第二类错误", 3),
            ("检验功效", 3),
            ("批次", 1),
        ),
        "cards": {
            "zh": {
                "baseline_model": "固定样本量二项分布精确检验 / 正态近似抽样方案 (Fixed-Sample Exact Binomial / Z-Test)",
                "rival_model": "Beta-Binomial 共轭后验贝叶斯抽样模型 (Bayesian Conjugate Sampling)",
                "structural_innovation": "Wald 序贯概率比检验 (SPRT) 与截尾动态规划最优停时抽样策略 (Wald SPRT & Truncated Optimal Stopping)",
                "pain_point": "固定样本量方案须一次性抽取全部样本，在真实参数偏离检验阈值时造成不必要的检测样本与成本浪费，且正态近似在小样本或边界概率下存在第一/二类错误漂移",
                "mechanism": "构造对数似然比累积统计量在上下吸收边界 (A, B) 间的随机游走，按观测序列实时决策继续抽样、接收或拒收，在严格控制 (alpha, beta) 误差界的同时最小化期望样本量 E[N]",
                "falsifier": "在原假设/备择假设边界点及极端参数下执行大样本蒙特卡洛模拟，检验实际第一/二类错误率、OC 曲线与截尾上限对最坏样本量的约束效果",
                "pitfalls": [
                    "禁止在 np < 5 等小样本边界仅用正态近似替代精确二项分布累计概率",
                    "必须同时校核第一类错误 alpha 与第二类错误 beta，不得只顾单侧信度而忽略检验功效",
                ],
            },
            "en": {
                "baseline_model": "Fixed-Sample Exact Binomial / Normal-Approximation Sampling Plan",
                "rival_model": "Beta-Binomial Conjugate Bayesian Sampling Plan",
                "structural_innovation": "Wald Sequential Probability Ratio Test (SPRT) with Truncated Optimal Stopping",
                "pain_point": "Fixed-sample plans pay the full sample-size cost even when true rates lie far from the decision boundary, while normal approximations distort Type I/II error rates in small-sample or boundary regimes.",
                "mechanism": "Track the cumulative log-likelihood ratio between upper and lower stopping thresholds (A, B), updating accept/reject/continue decisions online to minimize expected sample size E[N] under strict (alpha, beta) error bounds.",
                "falsifier": "Run Monte Carlo operating-characteristic (OC) simulations at both null and alternative boundaries to verify empirical Type I/II error control and truncated worst-case sample size.",
                "pitfalls": [
                    "Never rely solely on normal approximation when np < 5 or near boundary rates; verify against exact binomial probabilities.",
                    "Check both Type I error (alpha) and Type II error (beta) jointly rather than reporting one-sided confidence alone.",
                ],
            },
        },
    },
    {
        "id": "statistical_regression_inference",
        "structure_family": "statistical_inference",
        "domain": "statistical_inference",
        "kb_tags": ("statistical_inference", "descriptive_statistics", "classification"),
        "en_signals": (
            (_rx(r"\bregression\b"), 4),
            (_rx(r"\b(?:ols|glm|logistic\s+regression|mixed[- ]effects|panel\s+regression|cox|survival)\b"), 4),
            (_rx(r"\b(?:hypothesis\s+test\w*|t-?test|anova|mann[- ]whitney|kruskal|wilcoxon|chi[- ]square)\b"), 4),
            (_rx(r"\b(?:p-?value|effect\s+size|confidence\s+interval|bootstrap)\b"), 3),
            (_rx(r"\b(?:correlation|collinearity|vif|heteroscedasticity|residual)\b"), 3),
            (_rx(r"\b(?:confounder|causal|difference[- ]in[- ]differences|propensity|treatment\s+effect)\b"), 3),
            (_rx(r"\b(?:significant\w*|statistically|association|relationship|factor\w*)\b"), 2),
            (_rx(r"\b(?:distribution|normality|variance|inference)\b"), 2),
        ),
        "zh_signals": (
            ("回归", 4),
            ("逻辑回归", 4),
            ("方差分析", 4),
            ("假设检验", 4),
            ("效应量", 3),
            ("置信区间", 3),
            ("显著差异", 3),
            ("组间差异", 3),
            ("相关分析", 3),
            ("相关性", 3),
            ("共线性", 3),
            ("混杂", 3),
            ("影响因素", 3),
            ("卡方", 3),
            ("非参数检验", 3),
            ("生存分析", 3),
            ("面板", 2),
            ("多重检验", 3),
            ("统计推断", 4),
        ),
        "cards": {
            "zh": {
                "baseline_model": "均值/截距或多数类基线 + 标准 OLS/Logistic 回归或单变量检验 (Intercept/Majority Baseline + Standard GLM/Test)",
                "rival_model": "无诊断全变量回归或未校正的多重检验 (Unregularized Kitchen-Sink Regression / Unadjusted Multiple Tests)",
                "structural_innovation": "诊断门控正则化/混合效应统计推断与折内预处理 + BH-FDR 多重校正 + Bootstrap 效应量区间 (Diagnostic-Gated Regularized Inference with BH-FDR & Bootstrap CI)",
                "pain_point": "在共线性、异方差、类别不平衡或多重检验下直接汇报原始 p 值易引发假阳性与系数符号反转，且把观测相关误述为因果效应",
                "mechanism": "在训练折内隔离插补、缩放与特征筛选，联合检查 VIF、残差异方差、影响点/完全分离与校准度，保留原始与校正 p 值并报告效应量及其固定种子 Bootstrap 置信区间",
                "falsifier": "对比复杂模型与截距/多数类基线的折外预测力（R²/AUC/Brier），进行残差与影响点敏感性复核并检验异常值保留与否对效应方向的影响",
                "pitfalls": [
                    "严禁看到“影响因素”或显著 p 值即宣称因果关系，也不得通过反复删变量/删异常点/换检验追求显著",
                    "p 值不是原假设为真的概率，不显著不等于无差异；所有主要推断必须附带效应量与区间估计",
                ],
            },
            "en": {
                "baseline_model": "Mean/Intercept or Majority-Class Null Baseline + Plain OLS/Logistic/Group Test",
                "rival_model": "Unregularized Full-Feature Regression or Unadjusted Multiple Hypothesis Tests",
                "structural_innovation": "Diagnostic-Gated Regularized/Mixed-Effects Inference with Fold-Isolated Preprocessing, BH-FDR Multiplicity Control & Bootstrap Effect-Size Intervals",
                "pain_point": "Reporting raw p-values under collinearity, heteroscedasticity, class imbalance, or multiple testing inflates false positives, destabilizes coefficients, and risks conflating observational association with causality.",
                "mechanism": "Isolate imputation, scaling, and variable selection strictly inside training folds; audit VIF, residual heteroscedasticity, Cook's influence, separation, and calibration; report both raw and BH-FDR-adjusted p-values with fixed-seed bootstrap effect-size CIs.",
                "falsifier": "Verify out-of-fold lift over the intercept/majority baseline (R^2/MAE or AUC/Brier), check influential-point sensitivity without deleting outliers silently, and test robustness across parametric and rank-based alternatives.",
                "pitfalls": [
                    "Never claim causality from observational correlation or p-hack by iteratively dropping variables, switching tests, or silently deleting outliers.",
                    "A p-value is not the probability that the null hypothesis is true, and non-significance is not proof of zero effect; always report effect sizes and confidence intervals.",
                ],
            },
        },
    },
    {
        "id": "uncertainty_propagation_robust",
        "structure_family": "stochastic_sequential_decision",
        "domain": "uncertainty_propagation_robust_decision",
        "kb_tags": ("monte_carlo", "decision", "reliability", "multi_stage_hybrid"),
        "en_signals": (
            (_rx(r"\buncertaint(?:y|ies)\b"), 4),
            (_rx(r"\buncertain\b"), 3),
            (_rx(r"\brobust(?:ness)?\b"), 3),
            (_rx(r"\berror\s+propagat\w*|propagat(?:e|ion)\s+(?:of\s+)?uncertaint\w*\b"), 4),
            (_rx(r"\bposterior\b"), 3),
            (_rx(r"\b(?:cvar|conditional\s+value[- ]at[- ]risk|expected\s+regret|minimax\s+regret)\b"), 4),
            (_rx(r"\b(?:worst[- ]case|chance[- ]constraint|distributionally\s+robust)\b"), 4),
            (_rx(r"\b(?:monte\s+carlo|stochastic\s+perturbation|scenario\s+tree)\b"), 3),
            (_rx(r"\bsensitivit(?:y|ies)\b"), 2),
            (_rx(r"\b(?:re-?optimiz\w*|re-?evaluat\w*|re-?solv\w*)\b"), 3),
            (_rx(r"\b(?:interval\s+estimat\w*|estimation\s+error|parameter\s+uncertaint\w*)\b"), 3),
        ),
        "zh_signals": (
            ("不确定性", 4),
            ("不确定", 3),
            ("误差传播", 4),
            ("鲁棒", 3),
            ("稳健", 2),
            ("敏感性", 2),
            ("区间估计", 3),
            ("后验", 3),
            ("波动", 2),
            ("扰动", 2),
            ("最坏情形", 3),
            ("机会约束", 3),
            ("风险厌恶", 3),
            ("蒙特卡洛", 3),
            ("重新完成", 3),
            ("重新决策", 3),
        ),
        "cards": {
            "zh": {
                "baseline_model": "点估计直接代入确定性策略 (Plug-in Point-Estimate Deterministic Baseline)",
                "rival_model": "最坏情形盒式区间鲁棒优化 (Worst-Case Box Robust Optimization)",
                "structural_innovation": "后验/重抽样端到端蒙特卡洛不确定性传播与期望遗憾/CVaR 鲁棒决策模型 (Posterior Propagation & CVaR Regret Minimization)",
                "pain_point": "直接将上游有限样本点估计代入下游决策，忽略了参数估计误差的非对称长尾风险；当真实参数邻近决策相变阈值时极易发生策略误判与尾部损失放大",
                "mechanism": "将上游观测或参数估计转化为后验/Bootstrap 分布，沿下游模型端到端蒙特卡洛传播至目标分布，联合权衡期望收益与下侧 CVaR_0.05 或极小化最大期望遗憾",
                "falsifier": "计算候选策略集在参数分布下的决策翻转概率 (Decision Flip Rate) 与完全信息期望价值 (EVPI)，并量化上游样本量增加时决策方差的收敛速率",
                "pitfalls": [
                    "严禁忽略上游估计方差而把点估计当作无误差真值汇报单一确定性答案",
                    "必须区分参数不确定性传播与模型结构敏感性，并给出可复现随机种子与抽样次数",
                ],
            },
            "en": {
                "baseline_model": "Plug-in Point-Estimate Deterministic Policy Baseline",
                "rival_model": "Worst-Case Box Robust Optimization (Over-Conservative)",
                "structural_innovation": "End-to-End Posterior/Bootstrap Uncertainty Propagation & Expected-Regret / CVaR Robust Decision Model",
                "pain_point": "Plugging finite-sample point estimates directly into downstream decisions ignores asymmetric tail estimation risk and causes abrupt policy flips near decision phase-transition thresholds.",
                "mechanism": "Convert upstream parameter estimates into posterior or bootstrap ensembles, propagate draws via fixed-seed Monte Carlo through the downstream decision model, and jointly optimize expected value and tail CVaR / minimax regret.",
                "falsifier": "Quantify Decision Flip Rate across posterior draws, compute the Expected Value of Perfect Information (EVPI), and verify convergence of decision variance as upstream sample size grows.",
                "pitfalls": [
                    "Never treat upstream point estimates as noiseless truth or report a single deterministic number without uncertainty intervals.",
                    "Record fixed random seeds, sample counts, and sensitivity bounds for every Monte Carlo propagation experiment.",
                ],
            },
        },
    },
    {
        "id": "stochastic_multistage_decision",
        "structure_family": "stochastic_sequential_decision",
        "domain": "stochastic_production_optimization",
        "kb_tags": ("decision", "multi_stage_hybrid", "queueing", "reliability", "optimization"),
        "en_signals": (
            (_rx(r"\bmulti-?stage\b"), 4),
            (_rx(r"\bsequential\s+decision\b"), 4),
            (_rx(r"\b(?:markov|mdp|dynamic\s+programming|bellman|renewal[- ]reward)\b"), 4),
            (_rx(r"\b(?:recourse|rework|disassembl\w*|remanufactur\w*|maintenance|replacement)\b"), 3),
            (_rx(r"\b(?:stochastic\s+(?:control|decision|process|programming)|queue(?:ing)?)\b"), 4),
            (_rx(r"\b(?:stage|stages|phase|phases|workflow|pipeline|assembly)\b"), 2),
            (_rx(r"\b(?:failure\s+rate|defect\s+rate|scrap|yield|survival\s+probability)\b"), 2),
            (_rx(r"\b(?:expected\s+cost|expected\s+profit|policy|strategy)\b"), 2),
            (_rx(r"\bproduction\s+(?:process|line|stage)\b"), 3),
        ),
        "zh_signals": (
            ("多阶段", 4),
            ("各阶段", 4),
            ("多工序", 4),
            ("工序", 3),
            ("生产过程", 3),
            ("状态转移", 4),
            ("马尔可夫", 4),
            ("动态规划", 4),
            ("序贯决策", 4),
            ("拆解", 3),
            ("返工", 3),
            ("装配", 2),
            ("报废", 2),
            ("次品率", 2),
            ("失效率", 3),
            ("故障率", 3),
            ("排队", 3),
            ("随机决策", 4),
            ("策略", 1),
            ("决策", 2),
        ),
        "cards": {
            "zh": {
                "baseline_model": "逐级独立近视贪心基线 / 无回流确定性近似 (Myopic Stage-Wise Greedy Baseline)",
                "rival_model": "单次无反馈静态混合整数规划 (Single-Pass Open-Loop Static MILP)",
                "structural_innovation": "吸收态马尔可夫更新报酬不动点规划与多阶段有向图随机动态规划 (Renewal-Reward Markov Fixed-Point & Multi-Stage DAG-DP)",
                "pain_point": "多阶段随机流程中，检测、返工、回流或状态转移会改变下游有效转移概率与单位产出期望成本；逐级近视或静态单次模型忽略闭环回流与跨阶段风险耦合放大",
                "mechanism": "将阶段转移与回流/返工闭环刻画为更新报酬过程或随机动态规划（MDP/DAG-DP），精确求解单周期期望净收益不动点 E[R]/E[Y]，并在全策略空间联合搜索最优状态-动作策略",
                "falsifier": "对比解析不动点/动态规划解与有限轮次蒙特卡洛离散事件仿真，检验当阶段成本、失效率或回流费用跨越临界阈值时最优策略是否发生相变翻转",
                "pitfalls": [
                    "严禁漏计返工/回流环路的二次处理成本或错误叠加非独立阶段概率",
                    "严禁将耦合的多阶段流程拆成孤立局部决策而忽略上游漏检或失效向下游传递的放大效应",
                ],
            },
            "en": {
                "baseline_model": "Myopic Stage-Wise Greedy Policy / Single-Pass Deterministic Approximation",
                "rival_model": "Open-Loop Static MILP without Recourse or Feedback Loops",
                "structural_innovation": "Renewal-Reward Markov Fixed-Point & Multi-Stage Stochastic Dynamic Programming (MDP / DAG-DP)",
                "pain_point": "In multi-stage stochastic systems, inspection, rework, maintenance, or feedback loops alter downstream effective transition rates and expected unit cost; myopic stage-by-stage heuristics miss cross-stage coupling and risk amplification.",
                "mechanism": "Formulate stage transitions and recourse/feedback loops as a Markov renewal-reward process or DAG dynamic program, solving the exact cycle-level expected net value E[R]/E[Y] jointly across all decision nodes.",
                "falsifier": "Cross-check analytical/DP policy values against finite-horizon discrete-event Monte Carlo rollouts and map policy phase-transition thresholds under cost and transition-rate perturbations.",
                "pitfalls": [
                    "Never omit secondary handling/rework costs inside feedback cycles or multiply correlated stage probabilities as if independent.",
                    "Never decouple interdependent stages without quantifying how upstream errors amplify downstream losses.",
                ],
            },
        },
    },
    {
        "id": "multicriteria_evaluation",
        "structure_family": "multicriteria_evaluation",
        "domain": "evaluation",
        "kb_tags": ("comprehensive_evaluation", "classification", "descriptive_statistics"),
        "en_signals": (
            (_rx(r"\bmulti-?criteria\b"), 4),
            (_rx(r"\bmcdm\b"), 4),
            (_rx(r"\b(?:topsis|ahp|critic|entropy\s+weight|fuzzy\s+evaluation|pca)\b"), 4),
            (_rx(r"\bevaluat(?:e|ion|ing)\b"), 3),
            (_rx(r"\bassess(?:ment|ing)?\b"), 2),
            (_rx(r"\brank(?:ing|ings|ed)?\b"), 3),
            (_rx(r"\b(?:score|scoring|composite\s+index|sustainability\s+index|performance\s+index|resilience\s+index)\b"), 3),
            (_rx(r"\b(?:indicator(?:s)?|criteria|criterion|metric\s+system)\b"), 3),
            (_rx(r"\b(?:weight(?:s|ing)?|grade|grading|tier|tiers|risk\s+level)\b"), 2),
            (_rx(r"\b(?:cluster(?:ing)?|k-?means|hierarchical\s+clustering|segmentation)\b"), 3),
            (_rx(r"\b(?:comprehensive|benchmark(?:ing)?)\b"), 2),
        ),
        "zh_signals": (
            ("综合评价", 4),
            ("评价体系", 4),
            ("指标体系", 4),
            ("评价", 3),
            ("评估", 2),
            ("排序", 3),
            ("排名", 3),
            ("打分", 3),
            ("评分", 3),
            ("指标", 2),
            ("权重", 3),
            ("赋权", 3),
            ("层次分析", 4),
            ("熵权", 4),
            ("模糊评价", 4),
            ("主成分", 3),
            ("聚类", 3),
            ("分级", 3),
            ("等级", 2),
            ("综合得分", 3),
            ("竞争力", 2),
            ("绩效", 2),
        ),
        "cards": {
            "zh": {
                "baseline_model": "同预处理口径等权线性加权基线 (Equal-Weight Additive Composite Baseline)",
                "rival_model": "无方向/共线性与稳定性审计的机械串联法 (Unvalidated Stacked Entropy+TOPSIS+PCA)",
                "structural_innovation": "结构匹配单主方法评价（等权/CRITIC/熵权/实源AHP + 加权/TOPSIS/模糊分级）与标准化/扰动/Bootstrap 排序稳定性闭环 (Structure-Matched MCDM with Mandatory Equal Baseline & Rank-Stability Audit)",
                "pain_point": "默认串联熵权、TOPSIS、AHP 与 PCA 或猜测指标方向，会掩盖指标共线性冗余与标准化敏感性，导致名次在微小权重扰动下剧烈翻转",
                "mechanism": "先显式核验指标方向、量纲与相关性矩阵，由数据结构与输出类型（排序/分级）选择唯一主赋权与主评价算子，并始终保留同口径等权基线对照",
                "falsifier": "执行多标准化方法对照、权重蒙特卡洛扰动与对象 Bootstrap 重抽样，核查 Spearman/Kendall 秩相关、Top-k 一致率与首位保持率",
                "pitfalls": [
                    "严禁自动猜测指标正负方向，严禁编造专家 AHP 判断矩阵或模糊隶属度",
                    "客观赋权仅反映样本离散度或冲突度，不等价于现实重要性；综合排名必须附带样本与方法边界说明",
                ],
            },
            "en": {
                "baseline_model": "Equal-Weight Additive Composite Baseline (Uniform Preprocessing)",
                "rival_model": "Unvalidated Stacked Heuristic (Arbitrary Entropy + TOPSIS + PCA Chain)",
                "structural_innovation": "Structure-Matched Single-Main Evaluation (CRITIC/Entropy/Sourced AHP + Additive/TOPSIS/Fuzzy) with Equal Baseline & Bootstrap Rank-Stability Audit",
                "pain_point": "Blindly chaining entropy, TOPSIS, AHP, and PCA without auditing indicator direction, collinearity, or normalization sensitivity produces fragile rankings that flip under minor perturbations.",
                "mechanism": "Audit indicator directions, units, and correlation structure first; select one justified weight source and one main scoring operator aligned to ranking/grading output while retaining equal weights as a transparent control.",
                "falsifier": "Run normalization sensitivity comparisons, weight-perturbation Monte Carlo, and object bootstrap to verify Spearman/Kendall correlation, top-k consistency, and first-place retention.",
                "pitfalls": [
                    "Never guess indicator polarity or fabricate expert AHP judgment matrices or fuzzy membership degrees.",
                    "Objective weights reflect sample dispersion/conflict rather than policy truth; always state that rankings are conditional on sample, indicators, and normalization.",
                ],
            },
        },
    },
]

_UPSTREAM_REF_RE = re.compile(
    r"(?:(?:problem|task|question|part)\s*[1-8]|Q[1-8]\b|upstream|previous\s+(?:problem|task|question|stage)"
    r"|问题\s*[一二三四五六七八1-8]|第\s*[一二三四五六七八1-8]\s*问|前问|上游)",
    re.IGNORECASE,
)
_UNCERTAINTY_CUE_RE = re.compile(
    r"(?:uncertaint|error|propagat|sensitiv|robust|posterior|interval|re-?eval|re-?opt|re-?solv|cvar|regret|monte\s+carlo|estimat"
    r"|不确定|误差|波动|区间|后验|鲁棒|稳健|敏感|重新完成|重新决策|蒙特卡洛|抽样|估计)",
    re.IGNORECASE,
)
_SAMPLING_CUE_RE = re.compile(
    r"(?:sampling|sample\s+size|acceptance|sequential\s+test|sprt|inspection\s+(?:plan|count)|抽样|样本量|检测次数|序贯|OC曲线)",
    re.IGNORECASE,
)
_TESTING_BOUND_RE = re.compile(
    r"(?:confidence|significance|reject|accept|type\s+i|type\s+ii|error\s+rate|alpha|beta|信度|置信|显著性|拒收|接收|第一类错误|第二类错误|标称值)",
    re.IGNORECASE,
)
_MULTISTAGE_CUE_RE = re.compile(
    r"(?:multi-?stage|sequential\s+decision|markov|mdp|recourse|rework|disassembl|renewal|stages?|多阶段|各阶段|多工序|工序|流程|状态转移|马尔可夫|拆解|返工)",
    re.IGNORECASE,
)
_STOCHASTIC_DECISION_CUE_RE = re.compile(
    r"(?:probabil|stochast|random|defect\s+rate|failure\s+rate|cost|profit|decision|policy|strategy|概率|随机|次品率|失效率|故障率|成本|费用|收益|决策|策略)",
    re.IGNORECASE,
)
_ODE_CUE_RE = re.compile(
    r"(?:\bodes?\b|\bpdes?\b|d[a-z]/dt|differential\s+equation|dynamical\s+system|conservation\s+law|heat\s+equation|diffusion\s+equation|微分方程|动力学|演化方程|状态方程|守恒)",
    re.IGNORECASE,
)
_EVAL_ACTION_RE = re.compile(
    r"(?:evaluat|assess|rank|score|grade|cluster|topsis|ahp|mcdm|综合评价|评价|评估|排序|排名|打分|评分|聚类|分级)",
    re.IGNORECASE,
)
_EVAL_OBJECT_RE = re.compile(
    r"(?:index|indicator|criteria|criterion|weight|tier|level|multi-?criteria|comprehensive|指标|权重|赋权|等级|体系|综合)",
    re.IGNORECASE,
)
_FORECAST_ACTION_RE = re.compile(
    r"(?:forecast|predict|time[- ]series|arima|sarima|ets|预测|时间序列|时序)",
    re.IGNORECASE,
)
_FORECAST_HORIZON_RE = re.compile(
    r"(?:future|horizon|next\s+\d+\s+(?:hour|day|week|month|quarter|year)|seasonal|trend|hourly|daily|monthly|annual|regime|未来|趋势|季节|周期|日均|月度|年度|滚动)",
    re.IGNORECASE,
)
_OPT_ACTION_RE = re.compile(
    r"(?:optimi[sz]|minimi[sz]|maximi[sz]|schedul|rout(?:e|ing)|allocat|assign|dispatch|milp|integer\s+program|linear\s+program|优化|最大化|最小化|调度|排班|路径|选址|分配|规划)",
    re.IGNORECASE,
)
_OPT_CONSTRAINT_RE = re.compile(
    r"(?:constraint|capacity|budget|feasible|pareto|inventory|fleet|depot|shift|约束|容量|预算|可行|帕累托|库存|目标)",
    re.IGNORECASE,
)
_INFER_CUE_RE = re.compile(
    r"(?:regression|logistic|anova|hypothesis\s+test|p-?value|effect\s+size|confounder|causal|correlation|collinearity|survival|cox|回归|方差分析|假设检验|效应量|显著差异|组间差异|影响因素|相关性|混杂)",
    re.IGNORECASE,
)


def _structural_bonuses(stmt: str) -> dict[str, int]:
    """Compute problem-agnostic structural compound cues on one sub-question."""
    bonuses: dict[str, int] = {}
    if _UPSTREAM_REF_RE.search(stmt) and _UNCERTAINTY_CUE_RE.search(stmt):
        bonuses["uncertainty_propagation_robust"] = 24
    if _SAMPLING_CUE_RE.search(stmt) and _TESTING_BOUND_RE.search(stmt):
        bonuses["statistical_sampling_testing"] = 18
    if _MULTISTAGE_CUE_RE.search(stmt) and _STOCHASTIC_DECISION_CUE_RE.search(stmt):
        bonuses["stochastic_multistage_decision"] = 16
    if _ODE_CUE_RE.search(stmt):
        bonuses["mechanistic_ode"] = 14
    if _EVAL_ACTION_RE.search(stmt) and _EVAL_OBJECT_RE.search(stmt):
        bonuses["multicriteria_evaluation"] = 16
    if _FORECAST_ACTION_RE.search(stmt) and _FORECAST_HORIZON_RE.search(stmt):
        bonuses["time_series_forecasting"] = 16
    if _OPT_ACTION_RE.search(stmt) and _OPT_CONSTRAINT_RE.search(stmt):
        bonuses["constrained_optimization"] = 14
    if _INFER_CUE_RE.search(stmt):
        bonuses["statistical_regression_inference"] = 12
    return bonuses


def _score_archetype(
    archetype: dict[str, Any],
    stmt: str,
    full_text: str,
    bonuses: dict[str, int],
) -> tuple[int, list[str]]:
    score = bonuses.get(archetype["id"], 0)
    matched: list[str] = []
    for pattern, weight in archetype["en_signals"]:
        if pattern.search(stmt):
            score += weight * 5
            matched.append(pattern.pattern)
        elif pattern.search(full_text):
            score += weight
    for kw, weight in archetype["zh_signals"]:
        if kw in stmt:
            score += weight * 5
            matched.append(kw)
        elif kw in full_text:
            score += weight
    return score, matched


# ---------------------------------------------------------------------------
# Cross-lingual historical knowledge-base retrieval
# ---------------------------------------------------------------------------

_EN_TO_KB_CONCEPTS: dict[str, tuple[str, ...]] = {
    "differential": ("微分方程", "mechanistic_model", "physical_modeling"),
    "ode": ("微分方程", "动力学", "mechanistic_model"),
    "thermal": ("热", "温度", "physical_modeling"),
    "heat": ("热", "温度", "physical_modeling"),
    "fluid": ("流体", "水流", "physical_modeling"),
    "geometry": ("几何", "角度", "spatial_analysis"),
    "optical": ("光", "反射", "physical_modeling"),
    "schedule": ("调度", "排班", "scheduling"),
    "scheduling": ("调度", "排班", "scheduling"),
    "routing": ("路径", "配送", "routing"),
    "route": ("路径", "routing"),
    "allocation": ("分配", "配置", "optimization"),
    "location": ("选址", "optimization"),
    "inventory": ("库存", "optimization"),
    "forecast": ("预测", "forecasting", "time_series"),
    "forecasting": ("预测", "forecasting", "time_series"),
    "seasonal": ("季节", "time_series"),
    "demand": ("需求", "forecasting"),
    "evaluate": ("评价", "comprehensive_evaluation"),
    "evaluation": ("评价", "comprehensive_evaluation"),
    "ranking": ("排名", "排序", "comprehensive_evaluation"),
    "rank": ("排名", "排序", "comprehensive_evaluation"),
    "cluster": ("聚类", "classification"),
    "clustering": ("聚类", "classification"),
    "regression": ("回归", "statistical_inference"),
    "hypothesis": ("检验", "statistical_inference"),
    "sampling": ("抽样", "statistical_inference"),
    "uncertainty": ("不确定", "monte_carlo", "decision"),
    "robust": ("鲁棒", "decision"),
    "stochastic": ("随机", "monte_carlo", "decision"),
    "markov": ("马尔可夫", "decision"),
    "queue": ("排队", "queueing"),
    "reliability": ("可靠", "reliability"),
}


def _extract_query_tokens(text: str) -> tuple[set[str], set[str]]:
    zh_tokens = {
        tok
        for tok in re.findall(r"[\u4e00-\u9fff]{2,4}", text)
        if tok not in _ZH_STOPWORDS
    }
    en_tokens = {
        tok.lower()
        for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9_-]{2,}\b", text)
        if tok.lower() not in _EN_STOPWORDS
    }
    return zh_tokens, en_tokens


def _retrieve_similar_history(
    text: str,
    *,
    inferred_tags: set[str],
    bundle_root: Path | None,
    top_k: int,
) -> list[dict[str, Any]]:
    if top_k <= 0:
        return []
    roots_to_try: list[Path] = []
    if bundle_root is not None:
        roots_to_try.append(Path(bundle_root))
    roots_to_try.append(Path(__file__).resolve().parents[3])

    kb_questions: list[dict[str, Any]] = []
    for cand_root in roots_to_try:
        q_jsonl = cand_root / "knowledge" / "cumcm-history" / "index" / "questions.jsonl"
        if q_jsonl.is_file():
            try:
                kb_questions = [
                    json.loads(line)
                    for line in q_jsonl.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                break
            except Exception:
                kb_questions = []
    if not kb_questions:
        return []

    zh_tokens, en_tokens = _extract_query_tokens(text)
    bridged_concepts: set[str] = set()
    for tok in en_tokens:
        if tok in _EN_TO_KB_CONCEPTS:
            bridged_concepts.update(_EN_TO_KB_CONCEPTS[tok])
        else:
            for stem, concepts in _EN_TO_KB_CONCEPTS.items():
                if len(stem) >= 5 and tok.startswith(stem):
                    bridged_concepts.update(concepts)

    scored: list[tuple[int, dict[str, Any]]] = []
    for row in kb_questions:
        row_tags = {str(t).strip().lower() for t in (row.get("tags") or []) if str(t).strip()}
        hay_raw = " ".join(
            str(row.get(k) or "")
            for k in ("title", "summary", "tags", "baselines", "candidate_models", "risks", "competition_group", "contest")
        )
        hay_lower = hay_raw.lower()
        hay_en_words = set(re.findall(r"\b[a-z][a-z0-9_-]{2,}\b", hay_lower))

        score = 0
        # Direct Chinese token hits
        score += sum(2 for tok in zh_tokens if tok in hay_raw)
        # Direct English token hits (for English APMCM/MCM records & tags)
        for tok in en_tokens:
            if tok in hay_en_words or (len(tok) >= 5 and any(w.startswith(tok[:5]) for w in hay_en_words)):
                score += 2
        # Structural tag overlap (bridges English APMCM <-> CUMCM/MCM history cleanly)
        score += 3 * len(inferred_tags & row_tags)
        # Bilingual concept bridge hits
        for concept in bridged_concepts:
            if concept in row_tags:
                score += 2
            elif concept in hay_raw:
                score += 1

        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda item: (-item[0], str(item[1].get("stable_id") or "")))
    similar_history: list[dict[str, Any]] = []
    seen_problems: set[str] = set()
    for score, row in scored:
        contest = str(row.get("contest") or "").strip()
        year = row.get("year")
        code = row.get("problem_code")
        pid = f"{contest}-{year}-{code}" if contest and contest.upper() != "CUMCM" else f"{year}-{code}"
        if pid in seen_problems:
            continue
        seen_problems.add(pid)
        similar_history.append(
            {
                "problem_id": pid,
                "question_id": row.get("stable_id"),
                "title": row.get("title"),
                "tags": row.get("tags") or [],
                "recommended_baselines": row.get("baselines") or [],
                "recommended_models": row.get("candidate_models") or [],
                "historical_risks": row.get("risks") or [],
                "match_score": score,
            }
        )
        if len(similar_history) >= top_k:
            break
    return similar_history


# ---------------------------------------------------------------------------
# Data-profile regime diagnostics
# ---------------------------------------------------------------------------


def _diagnose_data_profiles(
    data_profiles: list[dict[str, Any]] | None,
    language: str,
) -> list[str]:
    notes: list[str] = []
    for prof in data_profiles or []:
        name = str(prof.get("name") or "dataset")
        n_rows = int(prof.get("n_rows") or 0)
        zero_rate = float(prof.get("zero_rate") or 0.0)
        cv = float(prof.get("cv") or 0.0)
        missing_rate = float(
            prof.get("missing_rate")
            if prof.get("missing_rate") is not None
            else (prof.get("missing_ratio") or prof.get("na_rate") or 0.0)
        )
        max_abs_corr = float(
            prof.get("max_abs_corr")
            if prof.get("max_abs_corr") is not None
            else (prof.get("max_corr") or 0.0)
        )
        collinear_pairs = prof.get("collinear_pairs") or []
        high_collinearity = bool(prof.get("high_collinearity")) or max_abs_corr >= 0.85 or bool(collinear_pairs)
        skewness = float(prof.get("skewness") or 0.0)
        heavy_tail = bool(prof.get("heavy_tail")) or cv >= 1.0 or abs(skewness) >= 2.0

        if missing_rate >= 0.20:
            notes.append(
                f"Dataset `{name}` has high missingness ({missing_rate:.1%}): do not silently drop rows or perform global pre-split imputation; audit missingness mechanism, add missingness indicators, and run fold-isolated imputation with sensitivity checks."
                if language == "en"
                else f"数据集 `{name}` 缺失率达 {missing_rate:.1%}（高缺失体制）：严禁静默删行或跨训练/测试集全量插补，须审计缺失机制、记录缺失指示并在训练折内隔离插补与敏感性复核。"
            )
        elif missing_rate >= 0.05:
            notes.append(
                f"Dataset `{name}` has moderate missingness ({missing_rate:.1%}): report exact per-column missing counts and restrict imputation strictly to training folds."
                if language == "en"
                else f"数据集 `{name}` 存在中等缺失（缺失率 {missing_rate:.1%}）：须汇报逐列缺失统计，并仅在训练折内执行插补以避免数据泄漏。"
            )

        if zero_rate >= 0.20:
            notes.append(
                f"Dataset `{name}` exhibits zero-inflation / intermittency (zero rate {zero_rate:.1%}): avoid MAPE and unadjusted ARIMA; use WMAPE with hurdle/zero-inflated, Croston/TSB, or regime-gated baselines."
                if language == "en"
                else f"数据集 `{name}` 零值占比达 {zero_rate:.1%}（零膨胀/间歇体制）：严禁直接套用无零膨胀处理的标准 ARIMA/MAPE，应使用 WMAPE 并采用分层门控、障碍/零膨胀或 Croston/TSB 结构。"
            )

        if heavy_tail:
            detail = f"CV={cv:.2f}" if cv >= 1.0 else f"skewness={skewness:.2f}"
            notes.append(
                f"Dataset `{name}` shows heavy-tail / high-heterogeneity dispersion ({detail}): pooled global shrinkage or unrobust OLS can suffer tail distortion; stratify by scale quantiles or apply log/robust-loss estimators."
                if language == "en"
                else f"数据集 `{name}` 呈现重尾/高异质体制（{detail}）：全局同质先验或普通最小二乘易受尾部污染，建议按体量分位分层建模或采用稳健损失/分位数回归。"
            )

        if 0 < n_rows < 50:
            notes.append(
                f"Dataset `{name}` has a small sample size (N={n_rows}): avoid high-DOF black-box overfitting; prefer exact distributions, mechanistic constraints, regularized models, or LOOCV/repeated CV."
                if language == "en"
                else f"数据集 `{name}` 样本量较小 (N={n_rows})：严禁高自由度黑箱过拟合，应优先采用精确概率分布、机理约束、正则化模型或留一交叉验证。"
            )

        if high_collinearity:
            corr_note = f"max |r|={max_abs_corr:.2f}" if max_abs_corr > 0 else f"{len(collinear_pairs)} collinear pair(s)"
            notes.append(
                f"Dataset `{name}` shows strong feature collinearity ({corr_note}): audit VIF and correlation structure without silently dropping variables; prefer CRITIC weighting, Ridge/elastic-net regularization, or auxiliary PCA diagnostics."
                if language == "en"
                else f"数据集 `{name}` 存在强共线性提示（{corr_note}）：须核验 VIF 与相关系数矩阵且不得静默删变量，建议在评价中采用 CRITIC 冲突赋权或在回归中采用岭回归/主成分辅助诊断。"
            )
    return notes


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def recommend_modeling_strategy(
    problem_text: str,
    *,
    data_profiles: list[dict[str, Any]] | None = None,
    bundle_root: Path | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Recommend per-question Baseline, Rival, and C-R-F structural innovations for an unfamiliar problem.

    Supports both English (APMCM / MCM / ICM) and Chinese (CUMCM) problems via a
    problem-agnostic bilingual mathematical-structure classifier, empirical
    data-regime diagnostics, and cross-lingual historical knowledge-base retrieval.
    """
    text = str(problem_text or "").strip()
    if not text:
        raise ValueError("PROBLEM_TEXT_REQUIRED")

    language = _detect_language(text)
    title = _extract_title(text, language)
    questions = _extract_questions(text)

    question_strategies: list[dict[str, Any]] = []
    inferred_tags: set[str] = set()
    default_archetype = _ARCHETYPES[0]

    for q in questions:
        qid = q["question_id"]
        stmt = q["statement"]
        bonuses = _structural_bonuses(stmt)
        best_archetype = default_archetype
        best_score = -1
        best_matched: list[str] = []

        for archetype in _ARCHETYPES:
            score, matched = _score_archetype(archetype, stmt, text, bonuses)
            if score > best_score:
                best_score = score
                best_archetype = archetype
                best_matched = matched

        inferred_tags.update(best_archetype["kb_tags"])
        spec = best_archetype["cards"][language]
        card = {
            "question_id": qid,
            "structure_family": best_archetype["structure_family"],
            "domain": best_archetype["domain"],
            "statement_excerpt": stmt[:240],
            "baseline_model": spec["baseline_model"],
            "rival_model": spec["rival_model"],
            "structural_innovation": spec["structural_innovation"],
            "crf_innovation_card": {
                "pain_point": spec["pain_point"],
                "candidate_structure": spec["structural_innovation"],
                "rival_structure": spec["rival_model"],
                "mechanism": spec["mechanism"],
                "falsifier_plan": spec["falsifier"],
            },
            "pitfalls": list(spec["pitfalls"]),
            "matched_signal_count": len(best_matched),
        }
        question_strategies.append(card)

    similar_history = _retrieve_similar_history(
        text,
        inferred_tags=inferred_tags,
        bundle_root=bundle_root,
        top_k=top_k,
    )
    data_regime_notes = _diagnose_data_profiles(data_profiles, language)

    result = {
        "schema_version": 1,
        "language": language,
        "title": title,
        "question_count": len(question_strategies),
        "questions": question_strategies,
        "similar_historical_problems": similar_history,
        "data_regime_notes": data_regime_notes,
    }
    result["markdown_report"] = render_modeling_strategy_markdown(result)
    return result


def render_modeling_strategy_markdown(strategy: dict[str, Any]) -> str:
    """Render a structured Markdown modeling & C-R-F innovation guide."""
    language = str(strategy.get("language") or "zh")
    if language == "en":
        lines = [
            f"### Modeling Strategy & C-R-F Structural Innovation Plan: {strategy.get('title') or 'Unnamed Modeling Problem'}",
            "",
            "#### 1. Per-Question Model Ladder (Baseline -> Rival -> Structural Innovation)",
            "",
            "| Question | Family / Domain | Mandatory Baseline | Rival Control | Structural Innovation (C-R-F Candidate) |",
            "|---|---|---|---|---|",
        ]
        for q in strategy.get("questions") or []:
            fam = q.get("structure_family") or q.get("domain")
            lines.append(
                f"| {q['question_id']} | `{fam}` / `{q['domain']}` | {q['baseline_model']} | {q['rival_model']} | **{q['structural_innovation']}** |"
            )
        lines.append("")
        lines.append("#### 2. Pain Points, Mathematical Mechanisms, and Falsifier Plans")
        for q in strategy.get("questions") or []:
            crf = q.get("crf_innovation_card") or {}
            lines.extend(
                [
                    "",
                    f"- **{q['question_id']} ({q['structural_innovation']})**:",
                    f"  - **Pain Point**: {crf.get('pain_point')}",
                    f"  - **Mathematical Mechanism**: {crf.get('mechanism')}",
                    f"  - **Falsifier & Ablation Plan**: {crf.get('falsifier_plan')}",
                    f"  - **Pitfalls**: {'; '.join(q.get('pitfalls') or [])}",
                ]
            )
        if strategy.get("data_regime_notes"):
            lines.extend(["", "#### 3. Empirical Data-Regime Diagnostics & Modeling Constraints", ""])
            for note in strategy["data_regime_notes"]:
                lines.append(f"- {note}")
        if strategy.get("similar_historical_problems"):
            lines.extend(["", "#### 4. Similar Historical Contest Problems (Cross-Lingual Retrieval)", ""])
            for item in strategy["similar_historical_problems"]:
                lines.append(
                    f"- **{item['problem_id']} ({item['title']})** (`{item['question_id']}`, score {item['match_score']}): baselines `{', '.join(item['recommended_baselines'])}`; historical risks: `{'; '.join(item['historical_risks'])}`"
                )
        return "\n".join(lines)

    lines = [
        f"### 陌生赛题建模选型与 C-R-F 结构创新处方：《{strategy.get('title') or '未命名赛题'}》",
        "",
        "#### 1. 逐问模型阶梯与结构创新设计（Baseline → Rival → Structural Innovation）",
        "",
        "| 题号 | 结构族 / 识别域 | 必选简单基线 (Baseline) | 竞争对照模型 (Rival) | 机理/结构创新方案 (C-R-F Candidate) |",
        "|---|---|---|---|---|",
    ]
    for q in strategy.get("questions") or []:
        fam = q.get("structure_family") or q.get("domain")
        lines.append(
            f"| {q['question_id']} | `{fam}` / `{q['domain']}` | {q['baseline_model']} | {q['rival_model']} | **{q['structural_innovation']}** |"
        )
    lines.append("")
    lines.append("#### 2. 逐问痛点归因、承重机制与证伪检验方案")
    for q in strategy.get("questions") or []:
        crf = q.get("crf_innovation_card") or {}
        lines.extend(
            [
                "",
                f"- **{q['question_id']}（{q['structural_innovation']}）**：",
                f"  - **基线痛点（Pain Point）**：{crf.get('pain_point')}",
                f"  - **数学机制（Mechanism）**：{crf.get('mechanism')}",
                f"  - **证伪与消融检验（Falsifier）**：{crf.get('falsifier_plan')}",
                f"  - **防坑红线（Pitfalls）**：{'；'.join(q.get('pitfalls') or [])}",
            ]
        )
    if strategy.get("data_regime_notes"):
        lines.extend(["", "#### 3. 数据分布体制诊断与选模约束", ""])
        for note in strategy["data_regime_notes"]:
            lines.append(f"- {note}")
    if strategy.get("similar_historical_problems"):
        lines.extend(["", "#### 4. 历史相似赛题经验卡检索对照", ""])
        for item in strategy["similar_historical_problems"]:
            lines.append(
                f"- **{item['problem_id']}《{item['title']}》**（`{item['question_id']}`，匹配分 {item['match_score']}）：推荐基线 `{', '.join(item['recommended_baselines'])}`；常见失分风险：`{'；'.join(item['historical_risks'])}`"
            )
    return "\n".join(lines)


__all__ = [
    "profile_project_datasets",
    "recommend_modeling_strategy",
    "render_modeling_strategy_markdown",
]
