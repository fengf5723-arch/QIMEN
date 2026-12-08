from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .competition import classify_competition_group, competition_group_evidence


TAXONOMY_RULES: dict[str, dict[str, Any]] = {
    "descriptive_statistics": {"name": "描述统计", "terms": ["描述统计", "分布", "均值", "方差", "统计特征"]},
    "statistical_inference": {"name": "统计推断", "terms": ["显著性", "假设检验", "置信区间", "推断", "统计检验"]},
    "regression": {"name": "回归", "terms": ["回归", "相关关系", "影响因素", "拟合关系"]},
    "parameter_estimation": {"name": "参数估计", "terms": ["参数估计", "估计参数", "标定", "拟合参数"]},
    "forecasting": {"name": "预测", "terms": ["预测", "预报", "未来", "趋势"]},
    "time_series": {"name": "时间序列", "terms": ["时间序列", "逐年", "逐月", "逐日", "周期", "时序"]},
    "inverse_problem": {"name": "反问题", "terms": ["反问题", "反演", "由观测", "逆向推断", "识别未知"]},
    "classification": {"name": "分类", "terms": ["分类", "判别", "类别", "识别"]},
    "clustering": {"name": "聚类", "terms": ["聚类", "分群", "簇"]},
    "dimension_reduction": {"name": "降维", "terms": ["降维", "主成分", "因子分析"]},
    "comprehensive_evaluation": {"name": "综合评价", "terms": ["综合评价", "评价指标", "综合评分", "排序", "优劣"]},
    "decision": {"name": "决策", "terms": ["决策", "方案选择", "制定方案", "建议"]},
    "linear_programming": {"name": "线性规划", "terms": ["线性规划", "线性约束"]},
    "integer_programming": {"name": "整数规划", "terms": ["整数规划", "整数变量", "0-1", "0－1"]},
    "mixed_integer_programming": {"name": "混合整数规划", "terms": ["混合整数", "连续变量和整数"]},
    "multiobjective_optimization": {"name": "多目标优化", "terms": ["多目标", "兼顾", "权衡", "Pareto"]},
    "optimization": {"name": "优化", "terms": ["最优", "优化", "最大化", "最小化", "最佳方案", "尽可能"]},
    "routing": {"name": "路径", "terms": ["最短路", "路径规划", "路线", "巡回"]},
    "scheduling": {"name": "调度", "terms": ["调度", "排班", "工序", "作业顺序", "赛程"]},
    "facility_location": {"name": "选址", "terms": ["选址", "设施位置", "布点"]},
    "network_flow": {"name": "网络流", "terms": ["网络流", "运输网络", "最大流", "最小费用流"]},
    "graph_theory": {"name": "图论", "terms": ["图论", "网络拓扑", "节点", "边权"]},
    "queueing": {"name": "排队", "terms": ["排队", "等待时间", "服务台", "到达率"]},
    "differential_equation": {"name": "微分方程", "terms": ["微分方程", "导数", "偏微分", "常微分"]},
    "difference_equation": {"name": "差分方程", "terms": ["差分方程", "递推关系", "离散动力"]},
    "dynamic_system": {"name": "动力系统", "terms": ["动力系统", "演化规律", "动态过程"]},
    "mechanistic_model": {"name": "机理模型", "terms": ["机理", "物理规律", "守恒", "受力", "动力学"]},
    "numerical_simulation": {"name": "数值模拟", "terms": ["数值模拟", "仿真", "数值求解", "模拟计算"]},
    "stochastic_process": {"name": "随机过程", "terms": ["随机过程", "概率转移", "Markov", "马尔可夫"]},
    "monte_carlo": {"name": "蒙特卡洛", "terms": ["蒙特卡洛", "随机模拟", "Monte Carlo"]},
    "reliability": {"name": "可靠性", "terms": ["可靠性", "失效概率", "故障率"]},
    "control": {"name": "控制", "terms": ["控制策略", "反馈控制", "控制系统"]},
    "game_theory": {"name": "博弈", "terms": ["博弈", "竞争策略", "对策"]},
    "spatial_analysis": {"name": "空间分析", "terms": ["空间分布", "空间位置", "经纬度", "地理", "区域"]},
    "image_processing": {"name": "图像处理", "terms": ["图像", "像素", "照片", "视觉", "影像"]},
    "signal_processing": {"name": "信号处理", "terms": ["信号", "频谱", "波形", "采样频率", "滤波"]},
    "text_analysis": {"name": "文本分析", "terms": ["文本", "语义", "词频", "舆情"]},
    "physical_modeling": {"name": "物理建模", "terms": ["物理", "力学", "热传导", "流体", "电磁"]},
    "multi_stage_hybrid": {"name": "多阶段混合题", "terms": ["分别建立", "进一步", "在此基础上", "综合上述"]},
}


MODEL_LIBRARY: dict[str, list[str]] = {
    "descriptive_statistics": ["稳健描述统计", "分布可视化"],
    "statistical_inference": ["效应量与置信区间", "参数或非参数检验"],
    "regression": ["线性/广义线性回归", "正则化回归"],
    "parameter_estimation": ["最小二乘参数估计", "Bootstrap区间估计"],
    "forecasting": ["朴素预测基线", "时间序列或监督学习预测"],
    "time_series": ["Rolling-origin回测", "趋势季节模型"],
    "inverse_problem": ["正问题约束反演", "正则化参数估计"],
    "classification": ["多数类/规则基线", "可解释分类器"],
    "clustering": ["标准化后聚类", "稳定性聚类比较"],
    "dimension_reduction": ["PCA", "因子模型"],
    "comprehensive_evaluation": ["等权基线", "熵权/CRITIC+TOPSIS"],
    "linear_programming": ["线性规划"],
    "integer_programming": ["整数规划"],
    "mixed_integer_programming": ["混合整数规划"],
    "optimization": ["可行基线方案", "约束优化"],
    "multiobjective_optimization": ["归一化加权目标", "Pareto敏感性分析"],
    "routing": ["最短路/网络优化"],
    "scheduling": ["规则调度基线", "整数规划调度"],
    "facility_location": ["贪心选址基线", "设施选址模型"],
    "network_flow": ["最小费用流"],
    "graph_theory": ["图指标与网络模型"],
    "queueing": ["排队论近似", "离散事件模拟"],
    "differential_equation": ["微分方程机理模型", "数值积分"],
    "difference_equation": ["差分递推模型"],
    "mechanistic_model": ["守恒/受力机理模型", "参数标定"],
    "numerical_simulation": ["数值仿真", "网格与步长收敛检查"],
    "stochastic_process": ["Markov/随机过程模型"],
    "monte_carlo": ["蒙特卡洛模拟"],
    "reliability": ["可靠性模型", "失效概率模拟"],
    "spatial_analysis": ["空间插值/空间统计"],
    "image_processing": ["图像特征提取", "视觉测量"],
    "signal_processing": ["滤波与频域分析"],
    "text_analysis": ["可解释文本特征", "文本分类/主题模型"],
}


BASELINES: dict[str, list[str]] = {
    "forecasting": ["Last Value", "Historical Mean", "Drift", "Seasonal Naive"],
    "optimization": ["现行方案复算", "首个可行解", "贪心规则"],
    "comprehensive_evaluation": ["等权线性加权", "单指标排序"],
    "regression": ["均值预测", "单变量线性回归"],
    "classification": ["多数类", "简单阈值规则"],
    "clustering": ["不分群总体统计", "随机/单簇参照"],
    "mechanistic_model": ["量纲一致的简化机理", "静态平衡近似"],
    "image_processing": ["人工可复核几何测量"],
    "signal_processing": ["原始信号统计量", "简单移动平均"],
}


VALIDATIONS: dict[str, list[str]] = {
    "forecasting": ["按时间顺序留出", "Rolling-origin回测", "与朴素基线同起点比较"],
    "optimization": ["约束逐项复算", "目标值独立重算", "可行性与敏感性分析"],
    "comprehensive_evaluation": ["权重扰动", "方法间排序一致性", "指标方向审计"],
    "statistical_inference": ["效应量与置信区间", "假设诊断", "多重比较控制"],
    "regression": ["残差诊断", "交叉验证", "多重共线性检查"],
    "parameter_estimation": ["参数不确定性", "留出观测拟合", "可辨识性检查"],
    "inverse_problem": ["回代正问题", "噪声扰动", "正则化敏感性"],
    "mechanistic_model": ["量纲检查", "守恒/边界条件检查", "参数敏感性"],
    "numerical_simulation": ["步长/网格收敛", "极端情景", "独立复算"],
    "classification": ["分层留出或交叉验证", "类别不平衡指标", "混淆矩阵"],
    "clustering": ["重采样稳定性", "多指标内部验证", "现实可解释性"],
    "image_processing": ["人工标注小样本", "像素到物理单位标定", "重复测量误差"],
    "signal_processing": ["保留时序的分割验证", "频域/时域交叉检查", "噪声敏感性"],
}


FIELD_RULES = {
    "transportation": ["交通", "车辆", "道路", "公交", "铁路", "航班"],
    "environment": ["污染", "生态", "环境", "水质", "气候", "排放"],
    "health_medicine": ["疾病", "医疗", "患者", "药物", "健康", "人体"],
    "sports": ["运动", "比赛", "跳远", "训练", "运动员"],
    "industry": ["生产", "制造", "企业", "设备", "工艺", "质量"],
    "agriculture": ["农业", "作物", "耕地", "种植", "养殖"],
    "energy": ["能源", "电力", "电网", "光伏", "风电", "燃料"],
    "economics": ["经济", "金融", "市场", "价格", "收益", "投资"],
    "public_management": ["公共", "城市", "政策", "管理", "人口", "教育"],
    "physics_engineering": ["物理", "工程", "力学", "材料", "热", "电磁"],
}


@dataclass
class ProblemSource:
    year: str
    code: str
    title: str
    text: str
    source_paths: list[str]
    parse_methods: list[str]
    page_evidence: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def split_document_problems(
    year_hint: str,
    path: Path,
    text: str,
    source_path: str,
    parse_method: str,
) -> list[ProblemSource]:
    default_codes = _codes_from_path(path)
    if year_hint == "1992-2000":
        segments = _split_historical_compendium(text)
        if segments:
            return [
                ProblemSource(year, code, _title(segment, code), segment, [source_path], [parse_method])
                for year, code, segment in segments
            ]
    if len(default_codes) > 1:
        segments = _split_by_codes(text, default_codes)
        if len(segments) == len(default_codes):
            return [
                ProblemSource(year_hint, code, _title(segment, code), segment, [source_path], [parse_method])
                for code, segment in segments.items()
            ]
    code = default_codes[0] if default_codes else _code_from_text(text)
    if not code:
        return []
    return [ProblemSource(year_hint, code, _title(text, code), text, [source_path], [parse_method])]


def is_excluded_nonproblem(path: Path, text: str = "") -> tuple[bool, str]:
    name_probe = path.name.lower()
    name_indicators = {
        "优秀论文": "solution_or_paper",
        "参考答案": "solution_or_answer",
        "答案": "solution_or_answer",
        "讲评": "commentary",
        "解析": "commentary",
        "solution": "solution_or_answer",
        "获奖论文": "solution_or_paper",
        "参赛规则": "official_rules_not_problem",
        "报名和参赛须知": "official_rules_not_problem",
        "论文格式规范": "official_format_template_not_problem",
    }
    for indicator, reason in name_indicators.items():
        if indicator.lower() in name_probe:
            return True, reason
    leading = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    leading = "\n".join(leading.splitlines()[:3]).lower()
    leading_indicators = {
        "参考答案": "solution_or_answer",
        "赛题答案": "solution_or_answer",
        "赛题解析": "commentary",
        "赛题讲评": "commentary",
        "优秀论文": "solution_or_paper",
        "获奖论文": "solution_or_paper",
    }
    for indicator, reason in leading_indicators.items():
        if indicator.lower() in leading:
            return True, reason
    if re.search(r"(^|[/\\])format\d*\.(doc|docx|pdf)$", str(path), re.I):
        return True, "official_format_template_not_problem"
    return False, ""


def analyze_problem(problem: ProblemSource, attachments: Sequence[dict[str, Any]]) -> dict[str, Any]:
    questions = extract_questions(problem)
    tags = classify_text(problem.text)
    fields = classify_fields(problem.text)
    models = dedupe(MODEL_LIBRARY.get(tag, []) for tag in tags)
    baselines = dedupe(BASELINES.get(tag, []) for tag in tags)
    validations = dedupe(VALIDATIONS.get(tag, []) for tag in tags)
    if not baselines:
        baselines = ["直接规则或常数参照", "可人工复核的简化方案"]
    if not validations:
        validations = ["量纲与边界检查", "极端情景与独立复算"]
    attachment_names = [item["relative_path"] for item in attachments]
    core_unsupported = [tag for tag in tags if tag in {
        "inverse_problem", "differential_equation", "dynamic_system", "image_processing",
        "signal_processing", "text_analysis", "spatial_analysis", "control", "game_theory",
    }]
    support = overall_support(tags)
    dependency_edges = []
    for question in questions:
        for upstream in question["upstream_questions"]:
            dependency_edges.append({"from": upstream, "to": question["question_id"], "type": "result_dependency"})
    shared_inputs = [name for name in attachment_names if len(questions) > 1]
    evidence = evidence_sentences(problem.text, tags)
    difficulty_score = min(5, 1 + len(tags) // 3 + bool(core_unsupported) + (len(questions) >= 4))
    return {
        "stable_id": f"CUMCM-{problem.year}-{problem.code}",
        "year": problem.year,
        "problem_code": problem.code,
        "title": problem.title,
        "competition_group": infer_group(problem.code, problem.year),
        "competition_group_evidence": competition_group_evidence(
            problem.year, problem.code, problem.source_paths
        ),
        "real_world_background": background_summary(problem.text),
        "question_count": len(questions),
        "questions": questions,
        "dependency_edges": dependency_edges,
        "parallel_questions": _parallel_questions(questions),
        "shared_inputs": shared_inputs,
        "shared_variables": infer_shared_variables(problem.text),
        "shared_attachments": shared_inputs,
        "error_propagation": _error_propagation(dependency_edges),
        "main_difficulty": core_unsupported[0] if core_unsupported else (tags[0] if tags else "task_formalization"),
        "innovation_focus": innovation_focus(tags),
        "implicit_conditions": extract_constraint_sentences(problem.text, ("假设", "认为", "忽略", "不考虑")),
        "real_world_constraints": extract_constraint_sentences(problem.text, ("必须", "不得", "要求", "限制", "约束")),
        "time_constraints": extract_constraint_sentences(problem.text, ("时间", "期限", "小时", "天内")),
        "spatial_constraints": extract_constraint_sentences(problem.text, ("空间", "位置", "区域", "距离")),
        "physical_constraints": extract_constraint_sentences(problem.text, ("物理", "守恒", "速度", "质量", "能量", "受力")),
        "business_constraints": extract_constraint_sentences(problem.text, ("成本", "预算", "收益", "产量", "需求")),
        "data_types": infer_data_types(problem.text, attachments),
        "data_scale": summarize_data_scale(attachments),
        "data_sources": ["official_problem_attachment"] if attachments else ["problem_statement_or_external_collection"],
        "data_units": dedupe(item.get("units", {}).values() for item in _sheets(attachments)),
        "time_structure": "time-indexed" if any(tag in tags for tag in ("time_series", "forecasting")) else "not_explicit",
        "spatial_structure": "spatial" if "spatial_analysis" in tags else "not_explicit",
        "network_structure": "network" if any(tag in tags for tag in ("graph_theory", "network_flow", "routing")) else "not_explicit",
        "capability_flags": capability_flags(tags),
        "taxonomy_tags": tags,
        "field_tags": fields,
        "baseline_methods": baselines,
        "candidate_models": models or ["由任务约束选择的可解释模型"],
        "alternative_models": alternative_models(tags),
        "not_recommended": not_recommended(tags),
        "validation_methods": validations,
        "robustness_requirements": robustness_requirements(tags),
        "data_leakage_risks": leakage_risks(tags),
        "wrong_assumption_risks": wrong_assumptions(tags),
        "model_piling_risk": "中：若未以同一验证切分比较候选模型",
        "low_award_risk": low_award_risk(tags),
        "real_innovation_opportunities": innovation_opportunities(tags),
        "competition_72h_risk": "high" if difficulty_score >= 4 else "medium" if difficulty_score >= 3 else "low",
        "difficulty_score": difficulty_score,
        "overall_skill_support": support,
        "fully_supported_parts": supported_parts(tags, "fully_supported"),
        "partially_supported_parts": supported_parts(tags, "partially_supported"),
        "unsupported_parts": core_unsupported,
        "requires_domain_expert": bool(set(tags) & {"mechanistic_model", "physical_modeling", "health_medicine"}),
        "v0_7_candidate_eligible": candidate_eligible(questions, attachments, support, difficulty_score),
        "source_paths": problem.source_paths,
        "parse_methods": problem.parse_methods,
        "parse_warnings": problem.warnings,
        "evidence_excerpts": evidence,
        "attachment_count": len(attachments),
    }


def extract_questions(problem: ProblemSource) -> list[dict[str, Any]]:
    lines = [line.strip() for line in problem.text.splitlines() if line.strip()]
    problem_heading = re.compile(r"^问题\s*([一二三四五六七八九十百\d]+)\s*[：:.、．)]?\s*(.*)$")
    numbered_heading = re.compile(r"^([一二三四五六七八九十百\d]+)\s*[：:.、．)]\s*(.*)$")
    parenthesized = re.compile(r"^[（(]([1-9]\d*)[）)]\s*(.*)$")
    starts: list[tuple[int, str, str]] = []
    for index, line in enumerate(lines):
        match = problem_heading.match(line)
        if match and len(line) >= 8:
            starts.append((index, match.group(1), match.group(2)))
    if not starts:
        for index, line in enumerate(lines):
            if "|" in line or re.match(r"^\d{1,2}:\d{2}(?:-|$)", line):
                continue
            match = parenthesized.match(line) or numbered_heading.match(line)
            if not match or len(line) < 6:
                continue
            nearby = " ".join(lines[index : min(len(lines), index + 3)])
            if not re.search(r"请|计算|讨论|设计|分析|建立|给出|确定|说明|评价|预测|回答|制定|研究|求|撰写|写一|提出", nearby):
                continue
            starts.append((index, match.group(1), match.group(2)))
    starts = _dedupe_question_starts(starts)
    if not starts:
        cue = re.compile(r"请|试|如何|要求|计算(?!机)|讨论|给出|确定|说明|评价|预测|回答|制定|求解|求出|是多少|撰写|写一|提出")
        task_markers = [
            index
            for index, line in enumerate(lines)
            if re.search(r"(?:解决|讨论|回答|完成)(?:下列|以下)问题|问题如下|任务如下", line)
        ]
        task_start = task_markers[-1] if task_markers else -1
        candidate_lines = [
            (index, line)
            for index, line in enumerate(lines)
            if 8 <= len(line) <= 400
            and index > task_start
            and "|" not in line
            and not re.match(r"^[A-FＡ-Ｆ]\s*题", line, re.I)
            and not re.search(r"(?:解决|讨论|回答|完成)(?:下列|以下)问题|问题如下|任务如下", line)
            and not re.search(r"下载|网址|可参考|http|给出的是|给出了", line, re.I)
            and not re.match(r"^\d{1,2}:\d{2}(?:-|$)", line)
            and cue.search(line)
        ]
        if len(candidate_lines) >= 2:
            selected = candidate_lines[-10:]
            starts = [(index, str(number), line) for number, (index, line) in enumerate(selected, start=1)]
        elif candidate_lines:
            index, line = candidate_lines[-1]
            starts = [(index, "1", line)]
        else:
            starts = [(0, "1", lines[0] if lines else "")]
    questions: list[dict[str, Any]] = []
    for position, (line_index, _, rest) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        chunk = "\n".join(lines[line_index + 1 : end]).strip()
        requirement = (lines[line_index] + ("\n" + chunk if chunk else ""))[:5000]
        qid = f"CUMCM-{problem.year}-{problem.code}-Q{position + 1}"
        upstream = _upstream_ids(requirement, problem.year, problem.code, position + 1)
        qtags = classify_text(requirement)
        questions.append(
            {
                "question_id": qid,
                "original_requirement": requirement,
                "real_objective": infer_objective(requirement),
                "input_data": extract_inputs(requirement),
                "expected_output": infer_outputs(requirement),
                "decision_variables": infer_variables(requirement, decision=True),
                "target_variables": infer_variables(requirement, decision=False),
                "constraints": extract_constraint_sentences(requirement, ("必须", "不得", "限制", "条件", "约束", "不超过", "至少")),
                "assumptions_needed": assumptions_needed(qtags),
                "upstream_questions": upstream,
                "downstream_questions": [],
                "baseline": dedupe(BASELINES.get(tag, []) for tag in qtags) or ["可人工复核的最简参照"],
                "candidate_models": dedupe(MODEL_LIBRARY.get(tag, []) for tag in qtags) or ["按输出合同选择的可解释模型"],
                "validation": dedupe(VALIDATIONS.get(tag, []) for tag in qtags) or ["边界检查", "独立复算"],
                "risks": question_risks(qtags),
                "taxonomy_tags": qtags,
                "current_skill_support": overall_support(qtags),
                "evidence_excerpt": requirement[:500],
            }
        )
    lookup = {question["question_id"]: question for question in questions}
    for question in questions:
        for upstream in question["upstream_questions"]:
            if upstream in lookup:
                lookup[upstream]["downstream_questions"].append(question["question_id"])
    return questions


def classify_text(text: str) -> list[str]:
    normalized = re.sub(r"\s+", "", text).lower()
    scored: list[tuple[int, str]] = []
    for tag, rule in TAXONOMY_RULES.items():
        score = sum(normalized.count(term.lower().replace(" ", "")) for term in rule["terms"])
        if score:
            scored.append((score, tag))
    tags = [tag for _, tag in sorted(scored, key=lambda item: (-item[0], item[1]))]
    if len(tags) >= 3 and "multi_stage_hybrid" not in tags:
        tags.append("multi_stage_hybrid")
    return tags[:12]


def classify_fields(text: str) -> list[str]:
    return [name for name, terms in FIELD_RULES.items() if any(term in text for term in terms)] or ["general"]


def evidence_sentences(text: str, tags: Sequence[str]) -> dict[str, list[str]]:
    sentences = re.split(r"(?<=[。！？!?])\s*|\n+", text)
    result: dict[str, list[str]] = {}
    for tag in tags:
        terms = TAXONOMY_RULES[tag]["terms"]
        matches = [sentence.strip()[:500] for sentence in sentences if any(term.lower() in sentence.lower() for term in terms)]
        result[tag] = list(dict.fromkeys(matches))[:3]
    return result


def overall_support(tags: Sequence[str]) -> str:
    unsupported = {"image_processing", "signal_processing", "text_analysis", "spatial_analysis", "control", "game_theory", "differential_equation", "dynamic_system", "inverse_problem"}
    partial = {"classification", "clustering", "dimension_reduction", "queueing", "stochastic_process", "monte_carlo", "reliability", "mechanistic_model", "numerical_simulation"}
    if set(tags) & unsupported:
        return "unsupported"
    if set(tags) & partial:
        return "partially_supported"
    if tags:
        return "fully_supported"
    return "partially_supported"


def supported_parts(tags: Sequence[str], status: str) -> list[str]:
    return [tag for tag in tags if overall_support([tag]) == status]


def capability_flags(tags: Sequence[str]) -> dict[str, bool]:
    flags = {
        "requires_physical_mechanism": {"mechanistic_model", "physical_modeling"},
        "requires_parameter_estimation": {"parameter_estimation", "regression", "inverse_problem"},
        "requires_inverse_problem": {"inverse_problem"},
        "requires_forecasting": {"forecasting", "time_series"},
        "requires_statistical_inference": {"statistical_inference", "regression"},
        "requires_comprehensive_evaluation": {"comprehensive_evaluation"},
        "requires_optimization": {"optimization", "linear_programming", "integer_programming", "mixed_integer_programming", "multiobjective_optimization"},
        "requires_classification": {"classification"},
        "requires_clustering": {"clustering"},
        "requires_dimension_reduction": {"dimension_reduction"},
        "requires_differential_equation": {"differential_equation"},
        "requires_difference_equation": {"difference_equation"},
        "requires_numerical_simulation": {"numerical_simulation"},
        "requires_stochastic_simulation": {"monte_carlo", "stochastic_process"},
        "requires_graph_theory": {"graph_theory", "routing", "network_flow"},
        "requires_image_processing": {"image_processing"},
        "requires_signal_processing": {"signal_processing"},
        "requires_text_processing": {"text_analysis"},
        "requires_spatial_analysis": {"spatial_analysis"},
    }
    selected = set(tags)
    return {name: bool(selected & accepted) for name, accepted in flags.items()}


def infer_group(code: str, year: str) -> str:
    """Backward-compatible entry point for the canonical evidence-backed enum."""

    return classify_competition_group(year, code).value


def background_summary(text: str) -> str:
    sentences = [item.strip() for item in re.split(r"(?<=[。！？])", text) if len(item.strip()) >= 12]
    return "".join(sentences[:3])[:800]


def infer_shared_variables(text: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_]{0,12}|[\u4e00-\u9fff]{2,8}(?:量|率|值|系数|参数|指标)", text)
    counts = Counter(tokens)
    return [token for token, count in counts.most_common(20) if count >= 2]


def infer_data_types(text: str, attachments: Sequence[dict[str, Any]]) -> list[str]:
    result = []
    for item in attachments:
        kind = item.get("profile", {}).get("kind") or item.get("document_type")
        if kind:
            result.append(str(kind))
    for cue, name in (("时间", "time_series"), ("图像", "image"), ("视频", "video"), ("文本", "text"), ("网络", "network")):
        if cue in text:
            result.append(name)
    return list(dict.fromkeys(result)) or ["statement_parameters"]


def summarize_data_scale(attachments: Sequence[dict[str, Any]]) -> dict[str, int]:
    sheets = list(_sheets(attachments))
    return {
        "attachment_count": len(attachments),
        "table_count": len(sheets),
        "data_rows": sum(int(item.get("data_row_count", 0)) for item in sheets),
        "data_columns": sum(int(item.get("column_count", 0)) for item in sheets),
    }


def _sheets(attachments: Sequence[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for attachment in attachments:
        yield from attachment.get("profile", {}).get("sheets", [])


def extract_constraint_sentences(text: str, terms: Sequence[str]) -> list[str]:
    sentences = re.split(r"(?<=[。；！？!?;])\s*|\n+", text)
    matches = [sentence.strip()[:500] for sentence in sentences if any(term in sentence for term in terms)]
    return list(dict.fromkeys(matches))[:20]


def innovation_focus(tags: Sequence[str]) -> str:
    if "inverse_problem" in tags:
        return "可辨识性、正则化与回代验证"
    if "mechanistic_model" in tags:
        return "可检验的机理假设与数据标定"
    if "optimization" in tags:
        return "现实约束、可行性证明与方案稳健性"
    if "forecasting" in tags:
        return "无泄漏回测与误差向决策传播"
    return "把真实任务转成可验证的输出合同"


def alternative_models(tags: Sequence[str]) -> list[str]:
    candidates = []
    if "forecasting" in tags:
        candidates += ["线性趋势", "树模型（仅在样本量与回测支持时）"]
    if "optimization" in tags:
        candidates += ["贪心/规则启发式", "精确求解器降级方案"]
    if "regression" in tags:
        candidates += ["稳健回归", "非参数平滑"]
    return candidates or ["更简单且可复核的结构化方案"]


def not_recommended(tags: Sequence[str]) -> list[str]:
    result = ["未定义输出与验证切分前直接堆叠复杂模型", "没有基线比较的黑箱算法"]
    if "forecasting" in tags:
        result.append("随机打乱时间顺序的交叉验证")
    if "optimization" in tags:
        result.append("未复算约束的启发式最优声称")
    if "comprehensive_evaluation" in tags:
        result.append("指标方向和量纲未经审计的直接加权")
    return result


def robustness_requirements(tags: Sequence[str]) -> list[str]:
    result = ["关键假设扰动", "输入误差传播"]
    if "optimization" in tags:
        result += ["约束右端与目标权重敏感性"]
    if "forecasting" in tags:
        result += ["测试起点与预测窗口敏感性"]
    return list(dict.fromkeys(result))


def leakage_risks(tags: Sequence[str]) -> list[str]:
    if set(tags) & {"forecasting", "time_series"}:
        return ["未来信息进入特征或标准化", "候选模型测试起点不一致"]
    if set(tags) & {"classification", "regression"}:
        return ["全数据预处理后再切分", "同一实体重复记录跨训练测试集"]
    return ["用后问答案或评价结果反向构造前问输入"]


def wrong_assumptions(tags: Sequence[str]) -> list[str]:
    result = ["将题面未声明条件当成事实", "忽略单位、边界或数据生成过程"]
    if "mechanistic_model" in tags:
        result.append("机理参数不可辨识却仍作唯一解释")
    return result


def low_award_risk(tags: Sequence[str]) -> str:
    if "optimization" in tags:
        return "给出目标值但不证明方案可行，也不复算约束"
    if "forecasting" in tags:
        return "只报拟合优度，不做时间有序外推验证"
    if "mechanistic_model" in tags:
        return "公式复杂但参数、量纲和边界条件不可检验"
    return "题意输出未逐问对齐，结论缺少证据链"


def innovation_opportunities(tags: Sequence[str]) -> list[str]:
    opportunities = [innovation_focus(tags), "将不确定性沿小问依赖传播"]
    if "multi_stage_hybrid" in tags:
        opportunities.append("跨问共享状态与联合验证")
    return opportunities


def candidate_eligible(questions: Sequence[dict[str, Any]], attachments: Sequence[dict[str, Any]], support: str, difficulty: int) -> bool:
    has_dependency = any(question["upstream_questions"] for question in questions)
    return len(questions) >= 3 and bool(attachments) and has_dependency and support != "unsupported" and difficulty <= 4


def infer_objective(text: str) -> str:
    verbs = re.findall(r"(?:请|试)?(建立|确定|计算|预测|评价|分析|设计|制定|给出|判断|优化|估计|解释)[^。；\n]{0,80}", text)
    return "；".join(dict.fromkeys(verbs)) if verbs else text[:200]


def infer_outputs(text: str) -> list[str]:
    mapping = {
        "预测": "future_predictions",
        "方案": "decision_plan",
        "排序": "ranking",
        "评价": "scores_and_interpretation",
        "参数": "parameter_estimates",
        "分类": "class_labels",
        "识别": "identified_objects_or_parameters",
        "建议": "evidence_based_recommendations",
        "计算": "computed_quantities",
        "模型": "model_definition_and_results",
    }
    result = [value for key, value in mapping.items() if key in text]
    return list(dict.fromkeys(result)) or ["question_specific_quantitative_or_explanatory_output"]


def extract_inputs(text: str) -> list[str]:
    result = re.findall(r"附件\s*[一二三四五六七八九十\d]*|表\s*\d+|图\s*\d+|数据\s*[一二三四五六七八九十\d]*", text)
    return list(dict.fromkeys(item.strip() for item in result))[:30] or ["problem_statement_inputs"]


def infer_variables(text: str, decision: bool) -> list[str]:
    terms = ("决策", "安排", "选择", "分配", "路径", "数量") if decision else ("目标", "结果", "指标", "参数", "预测值", "评分")
    sentences = extract_constraint_sentences(text, terms)
    return sentences[:5] or (["to_be_formalized_from_decision_output"] if decision else ["question_expected_output"])


def assumptions_needed(tags: Sequence[str]) -> list[str]:
    result = ["数据口径和单位一致", "题面未观测量的处理方式可检验"]
    if "time_series" in tags:
        result.append("训练期结构对预测期具有有限稳定性")
    if "mechanistic_model" in tags:
        result.append("简化机理在目标尺度内成立")
    return result


def question_risks(tags: Sequence[str]) -> list[str]:
    return leakage_risks(tags) + wrong_assumptions(tags)[:1]


def _upstream_ids(text: str, year: str, code: str, question_number: int) -> list[str]:
    numbers: set[int] = set()
    for token in re.findall(r"问题\s*([一二三四五六七八九十\d]+)", text):
        number = chinese_number(token)
        if 0 < number < question_number:
            numbers.add(number)
    if question_number > 1 and re.search(r"上述|前面|前一问|在此基础上|根据.*结果|利用.*结果", text):
        numbers.add(question_number - 1)
    return [f"CUMCM-{year}-{code}-Q{number}" for number in sorted(numbers)]


def chinese_number(token: str) -> int:
    if token.isdigit():
        return int(token)
    digits = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if token in digits:
        return digits[token]
    if token.startswith("十"):
        return 10 + digits.get(token[1:], 0)
    if "十" in token:
        left, right = token.split("十", 1)
        return digits.get(left, 1) * 10 + digits.get(right, 0)
    return 0


def _codes_from_path(path: Path) -> list[str]:
    probes = [path.stem, path.parent.name, *[part for part in path.parts[-4:] if part]]
    for probe in probes:
        normalized = Path(probe).stem.upper().replace(" ", "")
        patterns = (
            r"^([A-F]{1,2})(?:题|\d{2,4}|[-_].*|$)",
            r"^(?:CUMCM[-_]?)?\d{2,4}[-_]?([A-F]{1,2})(?:[-_].*|$)",
            r"^CUMCM[-_]?\d{2,4}([A-F]{1,2})(?:[-_].*|$)",
        )
        for pattern in patterns:
            match = re.match(pattern, normalized)
            if match:
                return list(match.group(1))
    return []


def _code_from_text(text: str) -> str:
    match = re.search(r"(?:^|\n)\s*([A-FＡ-Ｆ])\s*题", text)
    if not match:
        return ""
    return chr(ord(match.group(1)) - ord("Ａ") + ord("A")) if "Ａ" <= match.group(1) <= "Ｆ" else match.group(1)


def _split_by_codes(text: str, codes: Sequence[str]) -> dict[str, str]:
    matches: list[tuple[int, str]] = []
    for code in codes:
        candidates = list(re.finditer(rf"(?:^|\n)\s*{code}\s*题[^\n]*", text, re.I))
        match = next((candidate for candidate in candidates if "任选" not in candidate.group(0)), None)
        if match is not None:
            matches.append((match.start(), code))
    matches.sort()
    if len(matches) != len(codes):
        return {}
    result = {}
    for index, (start, code) in enumerate(matches):
        end = matches[index + 1][0] if index + 1 < len(matches) else len(text)
        result[code] = text[start:end].strip()
    return result


def _split_historical_compendium(text: str) -> list[tuple[str, str, str]]:
    year_pattern = re.compile(r"(?:^|\n)\s*((?:19\d{2}|2000))\s*年\s*赛题", re.I)
    year_matches = list(year_pattern.finditer(text))
    result: list[tuple[str, str, str]] = []
    for year_index, year_match in enumerate(year_matches):
        block_end = year_matches[year_index + 1].start() if year_index + 1 < len(year_matches) else len(text)
        block = text[year_match.start():block_end]
        problem_pattern = re.compile(r"(?:^|\n)\s*([A-DＡ-Ｄ])\s*题\s+[^\n]+", re.I)
        problem_matches = list(problem_pattern.finditer(block))
        for problem_index, problem_match in enumerate(problem_matches):
            end = problem_matches[problem_index + 1].start() if problem_index + 1 < len(problem_matches) else len(block)
            code = problem_match.group(1)
            if "Ａ" <= code <= "Ｄ":
                code = chr(ord(code) - ord("Ａ") + ord("A"))
            result.append((year_match.group(1), code.upper(), block[problem_match.start():end].strip()))
    return result


def _title(text: str, code: str) -> str:
    lines = [line.strip() for line in text.splitlines() if 3 <= len(line.strip()) <= 100]
    for line in lines[:25]:
        if re.match(rf"^\s*{code}\s*题", line, re.I):
            cleaned = re.sub(rf"^\s*{code}\s*题\s*[：:]?\s*", "", line, flags=re.I).strip()
            if cleaned:
                return cleaned
    for line in lines[:15]:
        cleaned = re.sub(r"^.*?[A-FＡ-Ｆ]\s*题\s*[：:]?\s*", "", line).strip()
        if cleaned and not re.search(r"\d{4}年.*竞赛", cleaned):
            return cleaned
    return f"{code}题（标题解析待核）"


def _dedupe_question_starts(starts: Sequence[tuple[int, str, str]]) -> list[tuple[int, str, str]]:
    result: list[tuple[int, str, str]] = []
    seen_numbers: set[int] = set()
    for item in starts:
        number = chinese_number(item[1])
        if not number or number in seen_numbers:
            continue
        if result and number <= chinese_number(result[-1][1]):
            continue
        seen_numbers.add(number)
        result.append(item)
    return result[:12]


def _parallel_questions(questions: Sequence[dict[str, Any]]) -> list[str]:
    return [question["question_id"] for question in questions if not question["upstream_questions"]]


def _error_propagation(edges: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {"from": edge["from"], "to": edge["to"], "risk": "upstream estimation or decision uncertainty must be propagated"}
        for edge in edges
    ]


def dedupe(groups: Iterable[Iterable[Any]]) -> list[Any]:
    result: list[Any] = []
    seen = set()
    for group in groups:
        for item in group:
            marker = str(item)
            if marker and marker not in seen:
                seen.add(marker)
                result.append(item)
    return result
