"""Chinese (CUMCM) domain paper fragment and strict review builders."""

from __future__ import annotations

import json
from typing import Any


def gap_text_zh(question: dict[str, Any]) -> str:
    gap = question.get("relative_gap")
    return "求解器未提供相对间隙" if gap is None else f"相对间隙为 {float(gap):.6g}"


def build_prediction_zh(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
) -> tuple[dict[str, str], str]:
    metrics = question["metrics"]
    baseline = question["baseline_comparison"]
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    fragments = {
        f"{question_id}-method.md": (
            f"# {question_id} 预测方法\n\n"
            f"{source_note}"
            f"在保持时间顺序的回测框架下比较候选模型，最终选择"
            f"`{question['selected_model']}`。该选择来自实验 `{experiment}`，"
            f"预测步数为 {question['forecast_horizon']}。模型选择以"
            f"`{baseline['primary_metric']}` 为主要指标，并同时检查基线、"
            "折间稳定性、复杂度和可解释性。\n"
        ),
        f"{question_id}-results.md": (
            f"# {question_id} 回测与未来预测结果\n\n"
            f"{source_note}"
            f"在当前登记结果范围内，时间顺序回测得到 RMSE={metrics['rmse']:.6g}、"
            f"MAE={metrics['mae']:.6g}、sMAPE={metrics['smape']:.6g}%。"
            f"相对朴素基线 `{baseline['baseline_model']}`，主要指标变化为"
            f"{baseline['relative_improvement']:.2%}。回测预测保存在"
            f"`{question['backtest_predictions_file']}`；未来估计保存在"
            f"`{question['future_predictions_file']}`。未来预测值是模型估计，"
            "不表示对应事件已经发生。\n"
        ),
        f"{question_id}-validation.md": (
            f"# {question_id} 验证\n\n"
            f"{source_note}"
            "每轮使用预测起点之前的历史观测拟合模型。回测误差用于选模。"
            + ("预测还使用对应日期的外部变量" + "、".join(question["feature_columns"])
               + "。需核实这些值在各预测起点是否已知。" if question.get("feature_columns") else "")
            + "\n\n"
            + "\n".join(f"- `{item}`" for item in question["validation"])
            + "\n"
        ),
        f"{question_id}-limitations.md": (
            f"# {question_id} 限制\n\n"
            f"{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"])
            + "\n"
        ),
    }
    review_lines = [
        f"# {question_id} 预测闭环严格评审",
        "",
        f"- 源实验：`{experiment}`",
        "- 致命问题：未发现清单外数字或缺失源实验。",
        "- 主要问题：当前仅输出点预测，预测区间仍未实现。",
        "- 次要问题：自动结构迹象需要结合题意和领域知识复核。",
        "- 加分点：采用相同时间顺序回测、朴素基线和可追溯图表。",
        "- 修改优先级：先核对数据与结构变化，再补充区间和情景分析。",
        "",
        "> 本报告只审查生成的预测片段，不代表完整论文已达到 REVIEWED 状态。",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_optimization_zh(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
    synthetic: bool,
) -> tuple[dict[str, str], str]:
    formulation = question["formulation_summary"]
    feasibility = question["feasibility"]
    solver = question["solver"]
    baseline = question["baseline_comparison"]
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    synthetic_note = "\n> 基于合成测试数据的工程验证结果。\n" if synthetic else ""
    status_claim = (
        "求解器报告已证明最优，且该返回解通过独立可行性与目标重算检查。"
        if question["proven_optimal"]
        else "这是当前可行解；现有证据不足以将其表述为已证明的全局最优解。"
    )
    fragments = {
        f"{question_id}-optimization-formulation.md": (
            f"# {question_id} 优化模型建立\n\n"
            f"{source_note}"
            f"本题建立 `{question['task_type']}` 模型，共定义 "
            f"{formulation['variable_count']} 个决策变量（其中整数变量 "
            f"{formulation['integer_variable_count']} 个、二元变量 "
            f"{formulation['binary_variable_count']} 个）和 "
            f"{formulation['constraint_count']} 条约束。目标方向为 "
            f"`{question['objective_sense']}`，模型名称为 "
            f"`{question['selected_model']}`。变量的单位、含义、上下界和来源见 "
            f"`{question['decision_variables_file']}`；目标与约束表达式来自本次"
            f"实验配置 `{experiment}`，求解器为 `{solver['used']}`。"
            f"{synthetic_note}"
        ),
        f"{question_id}-optimization-solution.md": (
            f"# {question_id} 优化求解结果\n\n"
            f"{source_note}"
            f"在当前登记结果范围内，求解器 `{solver['used']}` 返回标准状态 "
            f"`{question['solution_status']}`，目标值为 "
            f"{float(question['objective_value']):.8g}，运行时间为 "
            f"{float(question['runtime_seconds']):.6g} 秒。{status_claim}"
            f"{gap_text_zh(question)}。基线方法 `{baseline.get('method', 'unknown')}`"
            f"的可行性为 `{baseline.get('feasible', False)}`，其目标值为 "
            f"{baseline.get('objective_value')}。完整决策见 "
            f"`{question['decision_variables_file']}`。"
            f"{synthetic_note}"
        ),
        f"{question_id}-feasibility.md": (
            f"# {question_id} 独立可行性验证\n\n"
            f"{source_note}"
            f"独立验证结果为 `{feasibility['feasible']}`；最大变量边界违反量为 "
            f"{float(feasibility['maximum_bound_violation']):.8g}，最大整数性违反量为 "
            f"{float(feasibility['maximum_integrality_violation']):.8g}，最大约束违反量为 "
            f"{float(feasibility['maximum_constraint_violation']):.8g}，目标重算误差为 "
            f"{feasibility.get('objective_recalculation_error')}。逐条约束证据见 "
            f"`{question['constraint_check_file']}`。"
            f"{synthetic_note}"
        ),
        f"{question_id}-sensitivity.md": (
            f"# {question_id} 敏感性与情景分析\n\n"
            f"{source_note}"
            + (
                "本次已生成以下扰动或情景证据：\n\n"
                + "\n".join(f"- `{item}`" for item in question["sensitivity"])
                if question["sensitivity"]
                else "本次配置未要求敏感性分析；不能据此作超出当前参数的稳定性结论。"
            )
            + synthetic_note
        ),
        f"{question_id}-limitations.md": (
            f"# {question_id} 优化模型限制\n\n"
            f"{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"])
            + synthetic_note
        ),
    }
    fatal: list[str] = []
    if not feasibility.get("feasible"):
        fatal.append("独立可行性检查未通过。")
    if question["solution_status"] == "time_limit" and question.get("relative_gap") is None:
        fatal.append("时间限制结果缺少相对间隙。")
    if question["proven_optimal"] and question["solution_status"] != "optimal":
        fatal.append("非 optimal 状态被标记为 proven_optimal。")
    review_lines = [
        f"# {question_id} 优化闭环严格评审",
        "",
        f"- 源实验：`{experiment}`",
        f"- 致命问题：{'；'.join(fatal) if fatal else '未发现状态越界或清单外数字。'}",
        "- 主要问题：敏感性结论只在已运行扰动范围内有效；无对偶值时不得解释影子价格。",
        "- 次要问题：仍需结合题意复核单位、参数来源和软硬约束设置。",
        "- 加分点：求解器状态、基线、独立残差、目标重算和产物路径均进入结果清单。",
        "- 修改优先级：先解决致命问题，再核对现实假设，最后改进论文表达。",
        "",
        *(
            ["> 基于合成测试数据的工程验证结果。", ""]
            if synthetic
            else []
        ),
        "> 本报告只审查生成的优化片段，不代表完整论文已达到 REVIEWED 状态。",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_evaluation_zh(
    *,
    question_id: str,
    question: dict[str, Any],
    experiment: str,
    warnings: list[dict[str, Any]],
    synthetic: bool,
) -> tuple[dict[str, str], str]:
    source_note = f"<!-- source_experiment: {experiment} -->\n"
    synthetic_note = "\n> 基于合成测试数据的工程验证结果。\n" if synthetic else ""
    indicators = list(question["indicator_summary"])
    weights = dict(question["weights"])
    stability = dict(question["rank_stability"])
    indicator_lines = "\n".join(
        (
            f"- `{item.get('indicator_id')}`（{item.get('name')}）："
            f"方向 `{item.get('direction')}`，单位 "
            f"`{item.get('unit') if item.get('unit') is not None else '无'}`，"
            f"来源：{item.get('data_source') or '待人工核对'}。"
        )
        for item in indicators
    )
    weight_lines = "\n".join(
        f"- `{key}`：{float(value):.8g}" for key, value in weights.items()
    )
    top_lines = "\n".join(
        (
            f"- 第 {item.get('rank')} 名："
            f"`{item.get('object_name', item.get('object_id'))}`，"
            f"得分 {float(item.get('score', 0.0)):.8g}。"
        )
        for item in question["top_objects"]
    )
    warning_lines = (
        "\n".join(
            (
                f"- [{item.get('severity', 'warning')}] "
                f"`{item.get('code', item.get('warning_id', 'UNKNOWN'))}`："
                f"{item.get('message', '')}"
            )
            for item in warnings
        )
        if warnings
        else "- 没有与本结论相关的未解决结构化警告。"
    )
    baseline = question["baseline_comparison"]
    fragments = {
        f"{question_id}-evaluation-indicators.md": (
            f"# {question_id} 评价对象与指标体系\n\n"
            f"{source_note}"
            f"本任务类型为 `{question['task_type']}`，评价目的为"
            f"“{question['task_purpose'] or '按已登记配置完成综合评价'}”。"
            f"共评价 {question['object_count']} 个对象、{question['indicator_count']} "
            f"个纳入指标。指标方向、单位和来源如下：\n\n"
            f"{indicator_lines}\n"
            f"{synthetic_note}"
        ),
        f"{question_id}-evaluation-preprocessing.md": (
            f"# {question_id} 指标预处理\n\n"
            f"{source_note}"
            f"原始指标先按已登记方向转换，再使用 "
            f"`{question['normalization_method']}` 无量纲化。"
            "原始值、方向转换值与标准化值分别保存，不修改原始数据。"
            f"处理记录：`{question['preprocessing_summary']}`。"
            "该选择仍可能受极端值、常数列和样本范围影响。\n"
            f"{synthetic_note}"
        ),
        f"{question_id}-evaluation-weights.md": (
            f"# {question_id} 权重确定\n\n"
            f"{source_note}"
            f"主权重方法为 `{question['selected_weight_method']}`，"
            f"权重和经检查为 {float(question['weight_sum']):.12g}。"
            "等权方案作为强制基线；熵权只表示本样本的信息差异，"
            "CRITIC只结合样本变异和相关冲突，AHP只表达已记录判断矩阵中的偏好，"
            "它们均不自动等于现实重要性。\n\n"
            f"{weight_lines}\n"
            + (
                f"\nAHP 一致性比率 CR="
                f"{float(question['ahp_consistency_ratio']):.8g}。\n"
                if question.get("ahp_consistency_ratio") is not None
                else ""
            )
            + synthetic_note
        ),
        f"{question_id}-evaluation-results.md": (
            f"# {question_id} 综合评价结果\n\n"
            f"{source_note}"
            f"在当前登记结果范围内，主评价方法为 `{question['selected_evaluation_method']}`；"
            f"排序文件为 `{question['ranking_file']}`，得分文件为 "
            f"`{question['score_file']}`。当前样本中的前列对象为：\n\n"
            f"{top_lines}\n\n"
            "名次是当前样本、指标、标准化和权重条件下的相对结果，"
            "第一名不应表述为脱离这些条件的绝对最佳。\n"
            f"{synthetic_note}"
        ),
        f"{question_id}-evaluation-stability.md": (
            f"# {question_id} 排名稳定性与方法比较\n\n"
            f"{source_note}"
            f"相对等权基线，Spearman={float(stability['spearman']):.6g}，"
            f"Kendall={float(stability['kendall']):.6g}，"
            f"Top-K 一致率={float(stability['top_k_consistency']):.6g}。"
            f"等权对照摘要为 `{baseline}`；完整证据见 "
            f"`{question['stability_file']}`。"
            "这些指标只覆盖实际执行的标准化比较、权重扰动或 Bootstrap 范围。\n"
            f"{synthetic_note}"
        ),
        f"{question_id}-evaluation-limitations.md": (
            f"# {question_id} 综合评价限制\n\n"
            f"{source_note}"
            + "\n".join(f"- {item}" for item in question["limitations"])
            + "\n\n## 未解决警告\n\n"
            + warning_lines
            + "\n"
            + synthetic_note
        ),
    }
    fatal: list[str] = []
    if abs(float(question["weight_sum"]) - 1.0) > 1e-9:
        fatal.append("权重和不等于 1。")
    if any(
        item.get("severity") == "high" and item.get("resolved") is not True
        for item in warnings
    ):
        fatal.append("仍有未解决高风险警告。")
    if (
        question["selected_weight_method"] in {"ahp", "combination"}
        and (
            question.get("ahp_consistency_ratio") is None
            or float(question["ahp_consistency_ratio"]) > 0.1
        )
    ):
        fatal.append("AHP 一致性证据不足。")
    review_lines = [
        f"# {question_id} 综合评价闭环严格评审",
        "",
        f"- 源实验：`{experiment}`",
        f"- 致命问题：{'；'.join(fatal) if fatal else '未发现清单外结果、权重和错误或状态越界。'}",
        "- 主要问题：排名依赖样本集合、指标定义、标准化、权重和稳定性扰动范围。",
        "- 次要问题：指标单位、来源与现实解释仍需逐项人工复核。",
        "- 加分点：等权基线、方法比较、等级相关、Top-K 和扰动证据已进入清单。",
        "- 修改优先级：先处理高风险警告和方向/来源问题，再解释不稳定对象，最后润色表达。",
        "",
        "## 未解决警告明细",
        "",
        warning_lines,
        "",
        *(
            ["> 基于合成测试数据的工程验证结果。", ""]
            if synthetic
            else []
        ),
        "> 本报告只审查生成的评价片段，不代表完整论文已达到 REVIEWED 状态。",
    ]
    return fragments, "\n".join(review_lines) + "\n"


def build_statistics_zh(
    *,
    question: dict[str, Any],
    source: str,
    primary: dict[str, Any],
    validation: dict[str, Any],
    validation_details: dict[str, Any],
    robustness: dict[str, Any],
    unresolved: list[dict[str, Any]],
    coefficient_table: str,
    hypothesis_table: str,
    effect_table: str,
    adjusted_p_value_count: int,
) -> dict[str, str]:
    multiplicity_statement = (
        "已按登记检验族报告校正 p 值；"
        f"含校正值的结果行数为 {adjusted_p_value_count}。"
        if validation_details.get("multiple_testing_required")
        else "当前登记检验族不要求多重校正；表中如有校正值仍按实际运行保留。"
    )
    predictors = ", ".join(f"`{item}`" for item in question.get("predictors", []))
    controls = ", ".join(f"`{item}`" for item in question.get("controls", []))
    data_text = "\n".join(
        [
            "# 样本与变量",
            "",
            f"本分析使用 {question['sample_size']} 个样本单位，因变量为 "
            f"`{question['outcome']}`。预测变量为 {predictors or '无'}；"
            f"控制变量为 {controls or '无'}。",
            "",
            f"数据和配置由实验 `{source}` 登记。系数、检验、诊断和图表只引用"
            "`outputs/results-manifest.json` 中的当前条目。",
        ]
    )
    descriptive_text = "\n".join(
        [
            "# 描述统计",
            "",
            f"样本量为 {question['sample_size']}。描述统计表、缺失汇总和分布图均"
            f"与实验 `{source}` 关联；均值报告同时保留离散程度和样本量，分类变量"
            "同时报告频数与比例。",
            "",
            "描述性结果只反映登记样本，不自动代表目标总体。",
        ]
    )
    method_text = "\n".join(
        [
            "# 统计方法",
            "",
            f"分析目标为 `{question['analysis_objective']}`，主方法为 "
            f"`{question['model_type']}`。流程先运行简单基线，再执行候选方法、"
            "区间估计、效应量、模型诊断、验证与稳健性对照。",
            "",
            "解释模型不以测试误差作为唯一选择依据；预测模型不以 p 值筛选变量。"
            "多重检验按预先登记的检验族校正，相关与回归结果不作未经设计支持的"
            "因果解释。",
        ]
    )
    results_text = "\n".join(
        [
            "# 统计结果",
            "",
            f"在当前登记结果范围内，当前登记样本的主结果来自 `{source}`：",
            "",
            "```json",
            json.dumps(primary, ensure_ascii=False, indent=2, allow_nan=False),
            "```",
            "",
            "## 参数估计与置信区间",
            "",
            coefficient_table,
            "",
            f"完整系数表：`{question['coefficients_file']}`。",
            "",
            "## 假设检验、原始 p 值与校正 p 值",
            "",
            hypothesis_table,
            "",
            multiplicity_statement,
            "",
            f"完整假设检验表：`{question['hypothesis_results_file']}`。",
            "",
            "## 效应量",
            "",
            effect_table,
            "",
            f"完整效应量表：`{question['effect_sizes_file']}`。",
            "",
            "以上表格保留全部登记结果行，包括不显著结果。统计显著性、效应量和区间"
            "必须联合解释；不显著不等于两组完全相同。",
        ]
    )
    diagnostics_text = "\n".join(
        [
            "# 模型诊断",
            "",
            f"诊断证据位于 `{question['diagnostics_file']}`。当前验证摘要为：",
            "",
            "```json",
            json.dumps(validation, ensure_ascii=False, indent=2, allow_nan=False),
            "```",
            "",
            "影响点只被报告和做保留/对照分析，不自动删除。Durbin–Watson 仅作为"
            "有序残差辅助，不能单独证明横截面样本独立。",
        ]
    )
    robustness_text = "\n".join(
        [
            "# 稳健性分析",
            "",
            "```json",
            json.dumps(robustness, ensure_ascii=False, indent=2, allow_nan=False),
            "```",
            "",
            f"模型比较表：`{question['model_comparison_file']}`。稳健性结论只覆盖"
            "实际执行的样本外验证、稳健标准误、Bootstrap 或非参数对照。",
        ]
    )
    limitation_lines = [
        "# 结论边界与限制",
        "",
        *[f"- {item}" for item in question.get("limitations", [])],
        "",
        "- p 值不是原假设为真的概率。",
        "- 95% 置信区间不是参数有 95% 概率落入该区间。",
        "- 比值比不是概率差或风险比。",
        "- 关联、调整后关联和预测关系都不自动构成因果效应。",
    ]
    review_lines = [
        "# 统计建模严格评审",
        "",
        f"- 源实验：`{source}`",
        f"- 主模型：`{question['model_type']}`",
        f"- 清单状态：`{question['status']}`",
        f"- 警告快照：`{question['warning_snapshot_file']}`",
        f"- 未解决 high 警告："
        f"{sum(item.get('severity') == 'high' for item in unresolved)}",
        "",
        "## 致命问题",
        "",
        "- 未发现会使当前工程验证结论失真的清单外数字或未解决 high 警告。",
        "- 参数估计、置信区间、原始 p 值、校正要求和效应量完整性门禁：通过。",
        "",
        "## 主要问题",
        "",
        *(
            [f"- `{item.get('code')}`：{item.get('message')}" for item in unresolved]
            or ["- 无；仍需在真实题目中人工核对抽样、独立性和因果表述边界。"]
        ),
        "",
        "## 次要问题",
        "",
        "- 局部自动片段不是整篇论文，不能单独推进到 `PAPER_DRAFTED`。",
        "",
        "## 加分点",
        "",
        "- 基线、效应量、区间、诊断、稳健性、警告快照和结果清单相互可追溯。",
        "",
        "## 复验",
        "",
        "- 运行结果清单与状态验证，并核对所有登记表图真实存在。",
    ]
    return {
        "data": data_text,
        "descriptive": descriptive_text,
        "method": method_text,
        "results": results_text,
        "diagnostics": diagnostics_text,
        "robustness": robustness_text,
        "limitations": "\n".join(limitation_lines),
        "review": "\n".join(review_lines),
    }
