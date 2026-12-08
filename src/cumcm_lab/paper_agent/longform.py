"""Long-form CUMCM paper from frozen insight + certified/generated evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .equations import EquationRegistry
from .io import write_json
from .longform_generic import ENGLISH_SECTION_TITLES, build_generic_longform, is_english_mode
from .official_abstract import NOT_RUN, write_official_abstract
from .project_pack import is_b_task_pack
from .writers import _n


SECTION_ORDER = (
    "abstract",
    "problem",
    "analysis",
    "assumptions",
    "symbols",
    "data",
    "model",
    "derivation",
    "solve",
    "experiment_design",
    "results",
    "figure_notes",
    "sensitivity",
    "robustness",
    "advantages",
    "limitations",
    "improvements",
    "conclusion",
    "policy_memo",
    "references",
)

SECTION_PURPOSE = {
    "abstract": "竞赛摘要：对象、思想、分问方法、数字、创新点",
    "problem": "题意结构化，不求解",
    "analysis": "分问困难与用户思想如何进入主线",
    "assumptions": "每条假设的必要性、适用范围与影响",
    "symbols": "先定义后使用",
    "data": "认证输入与生成证据分类",
    "model": "分问模型：变量、目标、约束、几何对象",
    "derivation": "覆盖界、可行集、证书等价与 Jung 关系",
    "solve": "在线算法流程、停止条件与复杂度",
    "experiment_design": "复用哈希与缺口实验",
    "results": "数字含义，不堆表",
    "figure_notes": "图文绑定，每图至少一处正文解释",
    "sensitivity": "为何扫描骨架半径 a，结果如何变",
    "robustness": "扰动后结论是否翻转",
    "advantages": "结构优点",
    "limitations": "局限为何不推翻主结论",
    "improvements": "不改用户主线的后续",
    "conclusion": "与前文数字一致",
    "policy_memo": "面向决策者的量化行动建议与备忘录",
    "references": "仅 CrossRef 验证条目",
}

SECTION_CLAIMS = {
    "abstract": ["U-C01", "Q1-C04", "Q3-C-OFFLINE"],
    "problem": ["U-C01"],
    "analysis": ["U-C01"],
    "assumptions": ["U-C01"],
    "symbols": [],
    "data": ["Q1-C04", "Q3-C-OFFLINE"],
    "model": ["U-C01"],
    "derivation": ["U-C01"],
    "solve": ["U-C01"],
    "experiment_design": ["Q1-C04"],
    "results": ["Q1-C04", "Q3-C-OFFLINE", "Q3-C-PRACTICE"],
    "figure_notes": ["U-C01", "Q3-C-OFFLINE"],
    "sensitivity": ["U-C01"],
    "robustness": ["Q1-C04"],
    "advantages": ["U-C01"],
    "limitations": ["P4-UNCERT"],
    "improvements": ["U-C01"],
    "conclusion": ["U-C01", "Q1-C04", "Q3-C-OFFLINE"],
    "references": [],
}

SECTION_EVIDENCE = {
    "abstract": ["RAW_USER_INSIGHT", "q1_validation", "q3_offline"],
    "problem": ["structured-facts"],
    "analysis": ["RAW_USER_INSIGHT"],
    "assumptions": ["RAW_USER_INSIGHT"],
    "symbols": ["equation-registry"],
    "data": ["INPUT_INDEX", "freeze.json"],
    "model": ["formalization"],
    "derivation": ["covering_a1123"],
    "solve": ["formalization"],
    "experiment_design": ["experiment-plan"],
    "results": ["certified-numbers", "Q2_SCENARIO_RESULTS.csv"],
    "figure_notes": ["figure-index"],
    "sensitivity": ["sensitivity-a"],
    "robustness": ["robustness"],
    "advantages": ["RAW_USER_INSIGHT"],
    "limitations": ["freeze.json"],
    "improvements": ["RAW_USER_INSIGHT"],
    "conclusion": ["certified-numbers"],
    "references": ["live-search"],
}


def abstract_consistency_check(sections: dict[str, str], numbers: dict[str, Any], ledger: dict[str, Any]) -> dict[str, Any]:
    abstract = sections.get("abstract", "")
    findings: list[str] = []
    from ..paper_strategy.abstract_factsheet import _sentences, _equivalent, lint_abstract_numbers
    from .official_abstract import build_btask_fact_sheet
    # Validate selected result relations, not every registered number. Other
    # prose has its source mapping in the official fact-sheet receipt.
    sheet = build_btask_fact_sheet(insight={}, numbers=numbers)
    for cid, payload in sheet["questions"].items():
        statement = payload.get("statement")
        if statement and payload.get("status") not in NOT_RUN:
            if not any(_equivalent(sentence, statement, []) for sentence in _sentences(abstract)):
                findings.append("ABSTRACT_FACT_RELATION_MISMATCH:" + cid)
    if "全局最优" in abstract and "不得写成全局最优" not in abstract and "不得写全局最优" not in abstract:
        findings.append("ABSTRACT_OVERCLAIM_OPTIMAL")
    for claim in ledger.get("claims") or []:
        if claim.get("status") == "UNCERTIFIED" and str(claim.get("claim_id")) in abstract:
            findings.append("ABSTRACT_UNCERTIFIED:" + claim["claim_id"])
    number_lint = lint_abstract_numbers(abstract, ledger)
    findings.extend("UNTRACED_NUMBER:" + item["token"] for item in number_lint["findings"] if item["status"] == "UNTRACED_NUMBER")
    return {"passed": not findings, "findings": findings, "number_lint": number_lint}


def _q2_table(numbers: dict[str, Any]) -> str:
    rows = list(numbers.get("q2_scenarios") or [])
    if not rows:
        return "Q2 场景表缺失时不编造行，只保留认证文件缺口说明。"
    lines = [
        "表1  Q2 已登记解析场景（面积比无量纲，下界单位 m，来源 Q2_SCENARIO_RESULTS.csv）。",
        "",
        "场景 | 面积比 | 全域下界/m",
        "---|---|---",
    ]
    for row in rows:
        ratio = row.get("area_ratio")
        lower = row.get("global_lower_m")
        lines.append(f"{row.get('scenario')} | {_n(ratio, 4)} | {_n(lower, 6)}")
    lines.append("")
    lines.append(
        "面积比为 1 表示保证域与对照域重合，测点选择没有额外面积代价；"
        "大于 1 表示共享域扩大。全域下界是该场景证书给出的保守增益下界，不是置信区间，也不是点估计误差。"
    )
    return "\n".join(lines)


def _sens_table(robustness: dict[str, Any] | None) -> str:
    rows = list((robustness or {}).get("rows") or [])
    if not rows:
        return "灵敏度表在稳健性步未产出时标记为未评估，不得写成已验证。"
    lines = [
        "表2  骨架半径 a 的覆盖灵敏度（仅含 effective_input_changed 为真的行）。",
        "",
        "a/m | 最坏最近距离/m | 解析 h(a)/m | 是否覆盖 1000 m",
        "---|---|---|---",
    ]
    for row in rows:
        lines.append(
            f"{_n(row.get('a_m'), 3)} | {_n(row.get('worst_nearest_m'), 6)} | "
            f"{_n(row.get('analytic_h_a'), 6)} | {row.get('covers_1000')}"
        )
    return "\n".join(lines)


def _sens_row_notes(robustness: dict[str, Any] | None) -> str:
    rows = list((robustness or {}).get("rows") or [])
    if not rows:
        return ""
    parts = ["", "逐行说明只针对输入确实改变的 a。"]
    for row in rows:
        a = row.get("a_m")
        worst = row.get("worst_nearest_m")
        h_a = row.get("analytic_h_a")
        cover = row.get("covers_1000")
        changed = row.get("effective_input_changed")
        parts.append(
            f"a={_n(a, 3)} m 时最坏最近距离 {_n(worst, 6)} m，解析界 {_n(h_a, 6)} m，"
            f"covers_1000={cover}，effective_input_changed={changed}。"
            "若覆盖为假，发现义务在最小接收半径下不成立；若为真，只说明发现可能，不说明巡检最短。"
        )
    return "\n\n".join(parts)


def write_paper_plan(run_dir: Path) -> Path:
    payload = {
        "schema_version": 1,
        "outline": list(SECTION_ORDER),
        "purposes": dict(SECTION_PURPOSE),
        "path": [
            "Paper Outline",
            "Section Plan",
            "Claims",
            "Evidence",
            "Equations",
            "Results",
            "Figures",
            "Section Draft",
            "Section Review",
            "Revision",
            "Cross-section consistency",
            "Final Assembly",
        ],
    }
    path = Path(run_dir) / "paper" / "outline.json"
    write_json(path, payload)
    write_json(Path(run_dir) / "paper" / "section-plan.json", {
        "schema_version": 1,
        "sections": [
            {"section_id": sid, "purpose": SECTION_PURPOSE[sid], "claims": SECTION_CLAIMS.get(sid, []),
             "evidence": SECTION_EVIDENCE.get(sid, [])}
            for sid in SECTION_ORDER
        ],
    })
    return path


def write_section_index(
    run_dir: Path,
    sections: dict[str, str],
    *,
    equations: dict[str, Any],
    figures: list[dict[str, Any]],
    review_status: str = "drafted",
    literature: dict[str, Any] | None = None,
) -> Path:
    import json
    contract = json.loads(sections.get("_section_contract", "null"))
    planned = {r["section_id"]: r for r in contract["sections"]} if contract else {}
    source_units = json.loads(sections.get("_content_provenance", "[]"))
    ref_ids = [str(item.get("id") or "") for item in (literature or {}).get("records") or [] if item.get("id")]
    rows = []
    for section_id in SECTION_ORDER:
        text = sections.get(section_id, "")
        cited = [
            item["id"]
            for item in (equations.get("equations") or [])
            if section_id in (item.get("cited_in") or [])
        ]
        fig_ids = []
        if section_id in ("figure_notes", "results", "sensitivity", "model", "derivation"):
            fig_ids = [item.get("id") for item in figures]
        rows.append(
            {
                "section_id": section_id,
                "purpose": planned.get(section_id, {}).get("purpose", SECTION_PURPOSE.get(section_id, "")),
                "claims": list(planned[section_id]["claims"] if contract else SECTION_CLAIMS.get(section_id, [])),
                "evidence": list(planned[section_id]["evidence"] if contract else SECTION_EVIDENCE.get(section_id, [])),
                "equations": planned[section_id]["equations"] if contract else cited,
                "figures": [f.get("figure_id") or f.get("id") for f in figures if f.get("paper_section") == section_id] if contract else fig_ids,
                "results": [u["pointer"] for u in source_units if u["section"] == section_id and u["source"] == "EXPERIMENT_RESULT"] if contract else [key for key in ("q1_cases", "q3_seed0_pooled_sec_per_source", "covers_1000") if section_id in ("abstract", "results", "conclusion", "sensitivity")],
                "references": ref_ids if section_id in ("references", "derivation", "model") else [],
                "word_count": len(text),
                "review_status": review_status,
            }
        )
    payload = {"schema_version": 1, "sections": rows, "total_chars": sum(item["word_count"] for item in rows)}
    path = Path(run_dir) / "paper" / "section-index.json"
    write_json(path, payload)
    return path


def build_longform(
    *,
    insight: dict[str, Any],
    formal: dict[str, Any],
    numbers: dict[str, Any],
    equations: EquationRegistry,
    literature: dict[str, Any] | None = None,
    robustness: dict[str, Any] | None = None,
    generated: dict[str, Any] | None = None,
    figures: list[dict[str, Any]] | None = None,
    pack: dict[str, Any] | None = None,
    run_dir: Path | None = None,
    only_sections: set[str] | None = None,
) -> dict[str, str]:
    formal_b = is_b_task_pack(pack)
    if formal_b:
        from .equations import registry_from_pack
        if not registry_from_pack(pack).to_dict()["complete"]:
            raise ValueError("DERIVATION_BLOCKED_FROM_PAPER")
    if only_sections is not None and not formal_b:
        raise ValueError("SELECTIVE_GENERIC_SECTIONS_NOT_SUPPORTED")
    if not formal_b:
        pack = pack or {}
        sections = build_generic_longform(
            insight=insight,
            formal=formal,
            numbers=numbers,
            equations=equations,
            literature=literature,
            robustness=robustness,
            generated=generated,
            figures=figures,
            pack=pack,
        )
        if run_dir is not None:
            import json
            from .io import write_json
            write_json(Path(run_dir) / "paper" / "abstract-consistency.json", json.loads(sections["_abstract_review"]))
            write_json(Path(run_dir) / "paper" / "abstract-selection.json", json.loads(sections["_abstract_selection"]))
            from .fidelity import write_argument_report
            write_argument_report(run_dir, pack=pack, original=str(insight.get("raw_user_insight") or pack.get("user_insight") or ""), sections=sections, figures=figures, source_roots={"insight": insight, "formal": formal, "numbers": numbers, "literature": literature or {}, "robustness": robustness or {}})
        return sections
    original = str(insight.get("raw_user_insight") or "").strip()
    q1 = numbers.get("q1_cases")
    q3 = numbers.get("q3_seed0_pooled_sec_per_source")
    practice = numbers.get("q3_practice_pooled")
    equal_w = numbers.get("q3_practice_equal_weight")
    version = numbers.get("q3_version") or "q3_count_h4_v1"
    algo = numbers.get("q3_algorithm") or {}
    cover = (generated or {}).get("covers_1000")
    worst = (generated or {}).get("worst_nearest_m")
    h_a = (generated or {}).get("analytic_h_a")
    verified_n = int((literature or {}).get("verified_count") or 0)
    q1_disc = numbers.get("q1_max_rho_discrepancy")
    eq_sk = equations.cite("eq:skeleton", "model")
    eq_cover = equations.cite("eq:cover", "derivation")
    eq_wedge = equations.cite("eq:wedge", "model")
    eq_clear = equations.cite("eq:clear", "model")
    eq_time = equations.cite("eq:time", "abstract")
    eq_jung = equations.cite("eq:jung", "derivation")
    eq_wi = equations.cite("eq:wedge_i", "model")
    eq_r = equations.cite("eq:radius", "problem")
    eq_d = equations.cite("eq:diameter", "derivation")
    eq_mec = equations.cite("eq:mec", "derivation")
    from .writers import verified_b_result
    q1_verified = verified_b_result(pack, "Q1-C04", q1)
    q3_verified = verified_b_result(pack, "Q3-C-OFFLINE", q3)
    q1_txt = str(q1) if q1 is not None else "若干"
    lit_note = (
        f"方法理论出处经 Nature academic-search 检索并由 CrossRef 复核，正式参考文献 {verified_n} 条，"
        "只支撑最小包围圆、Jung 界、有界误差集合与 rollout 背景，不支撑问题三最优性。"
        if verified_n
        else "本次运行尚无新的已验证 DOI，正文不编造文献。"
    )

    if only_sections is None or 'abstract_legacy' in only_sections:
        abstract_legacy = (
            f"本文研究 2026 年全国大学生数学建模竞赛 B 题的干扰源搜索、定位与清除。"
            f"研究对象是半径 1800 m 圆盘内、20 个频道上的未知全向源，接收半径满足{eq_r}。"
            f"用户核心思想原文为：「{original}」。"
            "\n\n"
            "针对问题一，建立测向楔、集合直径、最小包围圆与 20 m 清除域的几何核，"
            f"用直径定义{eq_d}、包围半径定义{eq_mec}和 Jung 型界{eq_jung}连接三者，"
            f"并在已登记的 {q1_txt} 组几何算例上核对可复算误差。"
            "针对问题二，在未知接收半径的保证域内选择测点，用八个已登记解析场景给出面积比与全域下界，"
            "把下界解释为证书保守量而非置信区间。"
            f"针对问题三，把用户思想形式化为七点骨架{eq_sk}、历史测向可行集{eq_wedge}与清除证书{eq_clear}；"
            f"在线决策采用冻结策略 {version} 的 determinized rollout"
            f"（depth={algo.get('horizon')}，worlds={algo.get('worlds')}，beam={algo.get('beam')}，"
            f"particles={algo.get('particles')}），明确不是精确 POMDP。"
            f"虚拟时间口径为{eq_time}。"
            "\n\n"
            f"认证离线口径下 planner_seed=0 的 18 个场景 pooled 单位源时间为 {_n(q3, 6)} s/源；"
            f"官方练习三局等权 {_n(equal_w, 6)} s/源、pooled {_n(practice, 6)} s/源（n=3，不得写成总体期望）。"
            f"独立覆盖实验在 a=1123 m 时最坏最近距离 {_n(worst, 3)} m，解析界 h(a)={_n(h_a, 3)} m，"
            f"相对 1000 m 最小接收半径的覆盖判定为 {cover}。"
            f"{lit_note}"
            "主要创新点是把发现义务与清除证书分开，而不是加密集扫点。"
            "未认证的 Agent 对照实验和已消耗正式竞赛成绩不进入摘要结论。"
        )
    if only_sections is None or bool({'abstract', 'FORMAL_ABSTRACT_SOURCE'} & only_sections):
        abstract_source = "FACT_SHEET"
        if str(numbers.get("status") or "") in NOT_RUN:
            abstract = "正式摘要未生成：实验状态为未运行，不得把计划中的结果写入摘要。"
            abstract_source = "BLOCKED_NOT_RUN"
            if run_dir is not None:
                official = write_official_abstract(
                    Path(run_dir),
                    insight=insight,
                    numbers=numbers,
                    generated=generated,
                )
                abstract = str(official.get("text") or abstract)
                abstract_source = str(official.get("source") or abstract_source)
        elif run_dir is not None:
            official = write_official_abstract(
                Path(run_dir),
                insight=insight,
                numbers=numbers,
                generated=generated,
            )
            abstract_source = str(official.get("source") or "FACT_SHEET_BUILD_FAILED")
            abstract = str(official.get("text") or "")
            if not abstract:
                abstract = "正式摘要未生成：Abstract Fact Sheet 未能产出可发布文本。"
                abstract_source = abstract_source if abstract_source != "FACT_SHEET" else "FACT_SHEET_BUILD_FAILED"
        else:
            from .official_abstract import build_btask_fact_sheet, compose_abstract, reviewer_polish_abstract

            try:
                sheet = build_btask_fact_sheet(insight=insight, numbers=numbers, generated=generated)
                draft = compose_abstract(sheet, digits=3)
                try:
                    abstract = reviewer_polish_abstract(draft, sheet)
                    abstract_source = "FACT_SHEET"
                except ValueError:
                    abstract = "正式摘要未生成：摘要润色未通过保真检查。"
                    abstract_source = "FACT_SHEET_POLISH_BLOCKED"
            except Exception:
                abstract = "正式摘要未生成：Abstract Fact Sheet 构建失败，不得静默自由生成。"
                abstract_source = "FACT_SHEET_BUILD_FAILED"

    if only_sections is None or 'problem' in only_sections:
        problem = (
            "题面把未知干扰源限制在半径 1800 m 的平面圆盘 Omega 内。圆盘中心为坐标原点，"
            "任何策略输出的直角坐标绝对值不得超过 2e6 m。通信被划分成 20 个相互独立的频道，"
            "每频道至多一个源，真实源数介于 10 与 16。源在一局内位置与频道固定。"
            f"问题三采用全向接收，接收半径固定但未知，属于闭区间{eq_r}。"
            "机器人只有进入该半径才能收到该频道信号；在半径之外，该频道观测为无信号。"
            "\n\n"
            "测向一旦发生，回报一个平面方位角，误差绝对值不超过 1 度，并且同源同位置的误差固定。"
            "因此原地重复测向不能当作独立样本去噪，也不能用样本均值把误差写成小于 1 度。"
            "近场半径 5 m：进入近场后协议给出近场回执，但仍不能把近场坐标写成源的真值。"
            "清除半径 20 m：只有当清除动作落点能够覆盖可行位置集合时，一次清除才具有几何保证。"
            "\n\n"
            "运动与操作成本由题面给定，并进入统一的虚拟时间。速度 5 m/s，因此移动时间等于路程除以 5；"
            "每次测量 5 s，切换频道 1 s，清除成功 5 s、失败 3 s。"
            f"完整任务的虚拟时间按{eq_time}累计，其中 L 为移动距离，N_m 为测量次数，N_sw 为切换次数，"
            "N_ok 与 N_fail 分别为成功与失败清除次数。"
            "该口径同时约束在线策略与离线评价，不允许策略侧另设一套计时，也不允许把墙钟时间写进结果。"
            "\n\n"
            "输入是公开协议回执：测向角、有无信号、近场、清除成败。输出是下一合法动作及其落点与频道。"
            "合法动作家族包括移动、在指定频道测向、申请清除、以及协议允许的退出。"
            "硬约束包括：坐标界、频道属于 1 到 20、证书清除必须落在非空证书域内、策略进程不得读取隐藏真值、"
            "不得读取官方成绩库或加密日志。"
            "决策目标是在发现全部真实源、完成清除并合法退出的前提下减少虚拟时间。"
            "问题四涉及定向发射，几何对象不再是全向圆盘覆盖，本文不把它的成绩或反例写成正式结果。"
            "本节只重述对象、变量、约束与目标，不给出解，也不把后续实施参数 a=1123 m 或 rollout 深度写回题面。"
            "\n\n"
            "题面还隐含一条搜索完备性约束：在未知源数下，策略不能把“很久没听到新源”写成已经发现全部源。"
            "基数上界 16 与下界 10 只用于离线评价的场景生成，不能在在线阶段当作已经知道还剩几个源。"
            "因此发现义务必须由覆盖几何承担，而不是由计数器承担。"
            "输出动作若超出坐标界或频道集合，评测进程有权判非法；论文把这些约束写成硬约束，而不是写成求解器的 box bound 对象。"
            "虚拟时间的单位是秒，但那是协议规定的计时，不是墙钟。正文凡写 s/源，均指该虚拟时间除以该局真实源数。"
            "真实源数在评测结束前对策略不可见，所以在线目标只能是累计 T，单位源时间只用于离线汇总。"
        )

    if only_sections is None or 'analysis' in only_sections:
        analysis = (
            "若沿用固定密集扫点，发现义务与定位精度被绑在同一张点集上。点数增加时移动成本近似线性上升，"
            "却仍然无法回答一个关键停时问题：何时已经能够一次清除成功。用户思想把任务拆成两项："
            "用少量有几何保证的骨架点承担发现；一旦可行集被 20 m 清除圆覆盖，立即停止该频道的后续测向。"
            "由此必须同时维护三类状态：尚未履行的发现义务、由全部历史测向构成的外包络、以及证书域是否非空。"
            "这三类状态缺一不可。缺少发现义务，策略可能在未覆盖的区域漏源；缺少历史外包络，定位会退化成点估计；"
            "缺少证书，停测就变成不可检查的经验规则。"
            "\n\n"
            "### 问题一在解决什么\n\n"
            "问题一解决平面几何核。当前要回答的不是竞赛名次，而是：测向楔、集合直径、最小包围圆和 20 m 清除域"
            "之间究竟是什么关系，哪些量可以互相推出，哪些量不能替代。"
            "困难在于四个对象不能互相替换。楔的交集给出位置约束，它是锥形集合而不是椭圆置信域；"
            "直径给出集合的最远点对，但不决定圆心；包围圆给出清除可行性；Jung 型界只提供半径与直径的单向控制，"
            "不能单独充当算法。"
            "用户“20 m 圆覆盖则停测”直接对应证书域非空，而不是对应点估计误差小于某阈值。"
            "若把停测写成“估计点附近看起来很小”，就篡改了用户原话。"
            "本问输出是后续证书的数学前提，不输出在线动作。"
            "\n\n"
            "### 问题二在解决什么\n\n"
            "问题二解决未知接收半径下的测点选择。困难是半径属于区间而不是已知常数，保证域必须对区间内全部半径成立。"
            "一个只对 r=1500 m 成立的测点，在 r=1000 m 时可能收不到信号，因此不能把“某一次碰巧测到”写成保证。"
            "用户思想在此问的作用是：测点服务于后续证书，而不是为了画出更密的网格。"
            "本问输出进入问题三的观测动作，但不改骨架定义，也不把面积比写成覆盖实验的替代。"
            "\n\n"
            "### 问题三在解决什么\n\n"
            "问题三把几何核接到在线协议。困难是信息部分可观测、动作有切换成本、源数未知、接收半径未知。"
            "用户思想在此问成为主线：骨架覆盖证明发现、历史交证明定位、证书证明停测，rollout 只在有限根上排序。"
            "下一问若涉及定向源，则七点全向覆盖不再充分，必须另做同时覆盖位置与发射方向的对象；"
            "本文因此切断 Q4，避免把全向结论偷运到定向。"
            "\n\n"
            "从决策变量看，真正改变论文主线的不是求解器品牌，而是发现是否有覆盖证明、定位是否使用全部历史、清除是否要求证书。"
            "这三项一旦被替换，用户原话就被篡改。因此后续形式化只允许补充定义、推导与实施参数。"
            "信息边界也必须进入分析：策略进程与评测进程分离，隐藏源坐标不在可消费证据中。"
            "任何读取真值的对照，不论数字是否更好，都只能标为未认证，不能进入摘要和结论。"
            "\n\n"
            "与下一问的关系必须写清楚。问题一不输出动作，只输出几何对象；没有问题一的证书等价，问题三的停测就是口号。"
            "问题二不改骨架，只提供未知半径下仍然合法的观测点；没有问题二，问题三在 r 未知时可能把测点放在保证域外。"
            "问题三消费前两问：骨架来自覆盖界，测向来自保证域，停测来自证书。"
            "问题四若存在定向约束，则必须停止复用七点全向覆盖，而不是在正文里用类比一句带过。"
            "因此章节顺序不是模板，而是依赖。"
            "评委若只看结果表，会误以为单位源时间是主贡献；主贡献是用户提出的三对象分离，时间数字只是冻结实施在声明口径下的记录。"
        )

    if only_sections is None or 'assumptions' in only_sections:
        assumptions = (
            "假设 A1：问题三接收为全向，源位置与频道在一局内固定。"
            "必要性：覆盖证明与测向楔都依赖全向圆盘几何；若源可移动，历史交不再单调收缩。"
            "适用范围：仅问题三全向局。潜在影响：结论不能外推到定向发射或移动源，那是问题四的对象；"
            "若违反，七点骨架的覆盖界不再保证发现。"
            "\n\n"
            "假设 A2：测向误差同源同点固定，绝对值不超过 1 度，不因重复测量而独立缩小。"
            "必要性：题面明确重复检测不改变误差。适用范围：同一源、同一测量位置。"
            "潜在影响：禁止把多次同点测向写成独立样本平均；若误当作独立噪声，可行集会被人为缩小，证书会过早非空。"
            "\n\n"
            "假设 A3：在线决策不得读取隐藏真值、官方成绩库或加密日志。"
            "必要性：竞赛协议把真值放在评测进程。适用范围：全部正式主张。"
            "潜在影响：任何泄露源坐标的对照都不能进入正式主张；违反时数字即使更小也只是信息泄漏，不是策略能力。"
            "\n\n"
            "假设 A4：数值外包络包含真实可行集时，证书域偏保守。"
            "必要性：冻结实施使用 1.005 度余量和多边形包络，以吸收角度折合与顶点离散误差。"
            "适用范围：多边形外包络下的证书判定。潜在影响：空证书不能推出真实证书为空；非空证书在外包络前提下可清除。"
            "该保守性可能推迟停测，但不会把非法清除放行。"
            "\n\n"
            "假设 A5：冻结 rollout 是 determinization 近似，不是精确 POMDP 最优。"
            "必要性：深度、世界数和束宽都是有限的。适用范围：仅解释在线动作排序。"
            "潜在影响：正文禁止写全局最优；该假设不削弱覆盖几何与证书停测，因为后两者不依赖 rollout。"
            "\n\n"
            "假设 A6：FORMAL_TEST_ALLOWED 为假，正式竞赛成绩不得引用为本文结果。"
            "必要性：冻结清单如此声明。适用范围：全部时间数字。"
            "潜在影响：练习三局与离线 18 场景必须分口径叙述；把它们相加或升格为正式成绩会直接破坏主张强度。"
            "\n\n"
            "假设 A7：覆盖实验的边界与径向抽样足以核对解析界，但不替代连续域上的解析证明。"
            "必要性：解析界已经覆盖最坏几何位置，抽样用于核对实施。"
            "适用范围：骨架半径扫描。潜在影响：抽样最坏距离略小于解析界时，仍以解析界作为发现保证的充分条件。"
        )

    if only_sections is None or 'symbols' in only_sections:
        extra_symbols = [
            {"symbol": "Omega", "meaning": "半径 1800 m 的源分布圆盘"},
            {"symbol": "R", "meaning": "源域半径，题面取值 1800 m"},
            {"symbol": "a", "meaning": "骨架环半径，冻结实施取值 1123 m"},
            {"symbol": "S", "meaning": "七点发现骨架"},
            {"symbol": "z_i", "meaning": "第 i 次测向时的机器人位置"},
            {"symbol": "theta_i", "meaning": "第 i 次测向回报角"},
            {"symbol": "W_i", "meaning": "第 i 次测向楔，半角 1 度"},
            {"symbol": "P", "meaning": "位置可行外包络"},
            {"symbol": "r", "meaning": "未知接收半径，属于闭区间 1000 到 1500 m"},
            {"symbol": "rho", "meaning": "集合最小包围半径"},
            {"symbol": "D", "meaning": "集合直径"},
            {"symbol": "C_20", "meaning": "20 m 清除证书域"},
            {"symbol": "T", "meaning": "虚拟时间"},
            {"symbol": "L", "meaning": "累计移动距离"},
            {"symbol": "N_m", "meaning": "测量次数"},
            {"symbol": "N_sw", "meaning": "频道切换次数"},
            {"symbol": "N_ok", "meaning": "清除成功次数"},
            {"symbol": "N_fail", "meaning": "清除失败次数"},
            {"symbol": "h(a)", "meaning": "七点骨架相对圆盘的最坏最近距离上界"},
        ]
        merged = {item["symbol"]: item for item in extra_symbols}
        for item in formal.get("symbols") or []:
            merged[str(item.get("symbol"))] = item
        symbols = "符号在正文公式中首次出现前均已定义。下表给出关键符号、含义与单位。\n\n"
        symbols += "符号 | 含义 | 单位\n---|---|---\n"
        units = {
            "Omega": "—", "R": "m", "a": "m", "S": "—", "z_i": "m", "theta_i": "deg",
            "W_i": "—", "P": "—", "r": "m", "rho": "m", "D": "m", "C_20": "—",
            "T": "s", "L": "m", "N_m": "次", "N_sw": "次", "N_ok": "次", "N_fail": "次",
            "h(a)": "m",
        }
        for item in merged.values():
            sym = str(item.get("symbol"))
            symbols += f"${sym}$ | {item.get('meaning')} | {units.get(sym, '—')}\n"
        symbols += "\n角度在公式中以度为单位进入 1 度半角约束；计算时需折合到弧度只发生在三角函数内部，不改变题面误差定义。"

    if only_sections is None or 'data' in only_sections:
        data = (
            "本文不重新采集官方对局，也不解密竞赛日志。认证输入来自冻结清单："
            "Q1_VALIDATION_SUMMARY.json、Q2_SCENARIO_RESULTS.csv、freeze.json 的 evidence 字段，以及练习三局描述统计。"
            "所有文件在实验副本中按 SHA-256 快照，论文数字只引用快照中的字段。"
            "输入分类遵循 GROUND_TRUTH / USER_INSIGHT / CERTIFIED / UNCERTIFIED / EXISTING_PAPER。"
            "Existing Paper 只进入对照审计，不进入章节草稿。"
            "\n\n"
            "若某项认证文件缺失，则启动覆盖实验生成 GENERATED 证据并明确分类，不把生成结果冒充冻结认证。"
            "覆盖实验的输入是骨架半径 a、圆盘半径 1800 m 和边界抽样数，输出是最坏最近距离与解析界。"
            "实验记录必须包含 input hash、command、environment、seed、exit code、raw result、summary 与 claim binding。"
            "几何覆盖实验无随机性，seed 记为 NOT_APPLICABLE。"
            "Phase 4 Agent 对照实验若存在，仅进入未认证目录，不进入摘要、结果表和结论。"
            "\n\n"
            "数据处理的原则是口径隔离：离线 18 场景、练习三局、生成覆盖实验、未认证对照，四类数字不得相加后称为同一指标。"
            "时间序列不适用于本局内静态源问题，因此不划分训练测试集，也不做面向未来的标准化。"
            f"当前认证缺口：{', '.join((generated or {}).get('gaps') or []) or '无'}。"
            "缺口只触发与用户思想直接相关的覆盖实验，不触发重解问题三。"
        )

    if only_sections is None or 'model' in only_sections:
        model = (
            f"用户原话不作改写。形式化如下。{formal.get('mathematical_translation') or ''}\n\n"
            f"结构主张：{formal.get('structural_claim') or ''}\n\n"
            f"相对密集扫点的差别：{formal.get('delta_from_baseline') or ''}\n\n"
            "### 问题一 几何核\n\n"
            "对象是已发现频道的位置约束。决策变量在本问不出现；状态变量是历史测向序列。"
            f"观测一次测向后，真实源位置必须落在楔{eq_wi}中。wrap 把方位差折合到 (-180,180] 度，"
            "从而 0 度与 359 度之间的差不会被误写成 359 度。"
            "多次测向取交，得到理想可行集。评价指标不是竞赛名次，而是几何量的可复算误差："
            f"直径{eq_d}、最小包围半径{eq_mec}以及它们是否满足 Jung 型关系{eq_jung}。"
            "适用条件：平面、全向、误差上界已知。超出该条件，楔不再是 1 度半角。"
            "本问输出是后续清除证书的数学前提。"
            "\n\n"
            "几何解释：一次测向把平面切成一条宽 2 度的无限楔。第二次不同位置的测向把楔切成多边形或无界条带。"
            "当历史足够时，交集变成有界多边形。清除圆要盖住该多边形，当且仅当存在一个点到多边形每一点的距离不超过 20 m，"
            f"也就是包围半径不超过 20 m，即{eq_clear}。"
            "\n\n"
            "### 问题二 未知半径下的保证测点\n\n"
            f"决策变量是测点位置 z。约束是：对区间{eq_r}中的全部接收半径，测点必须保持保证域成员关系。"
            "保守覆盖要求距离目标点不超过区间下界 1000 m，否则在最小接收半径处会漏测。"
            "目标不是最小化某一次测量的点误差，而是给出可计算的可行测点，并报告面积比与全域下界。"
            "面积比是保证域面积相对对照域的无量纲扩张；全域下界是证书给出的保守增益，单位 m。"
            "下界进入正文时必须称为证书保守量，不得写成置信区间或标准误。"
            "本问不改骨架点数，也不声称测点全局最优。"
            "适用条件：接收半径在闭区间内恒定但未知。若半径随时间变化，保证域定义失效。"
            "\n\n"
            "### 问题三 在线搜索与清除\n\n"
            "状态变量包括当前位置、当前频道、各频道外包络 P、骨架义务和基数完成界。"
            "决策变量是下一动作家族及其落点与频道。动作家族包括 search、observe、clear、fallback、value_clear。"
            f"目标函数是虚拟时间 T，口径为{eq_time}。"
            f"硬约束是协议合法性、坐标界、证书清除必须满足{eq_clear}、以及不得读取真值。"
            f"发现义务由骨架{eq_sk}承担：原点加六个环点，环半径取冻结实施 a=1123 m。"
            f"定位由历史交{eq_wedge}承担。停测由证书承担。"
            "有限根 rollout 只排序，不创造新的几何对象。"
            "适用条件：全向、静态源、公开协议。切换成本使频道顺序成为有代价的决策，而不是可以忽略的标签。"
            "状态转移：测向成功则把新楔并入 P；无信号则从保证域中挖去对应接收圆；"
            "证书清除成功则关闭该频道义务；value_clear 失败只收缩可行集，成功才结束该频道。"
            "几何解释：骨架是发现网，外包络是定位网，20 m 圆是清除网。三张网不得并成一张密点集。"
            "\n\n"
            "问题二保证域可以写成集合语言。记 r_min=1000 m，r_max=1500 m。"
            "位置 g 能被测点 z 在全部未知半径下听到，当且仅当 ||z-g|| 不超过 r_min。"
            "若只要求存在某个 r 使 ||z-g|| 不超过 r，则在 r 接近 r_max 时域会扩大，但那不是保证。"
            "面积比把保证域面积与某对照域面积相除，无量纲，用来说明未知半径付出了多大的区域代价。"
            "全域下界则是该场景证书给出的保守增益，单位 m，不能当成均值、分位数或置信下限。"
            "把下界写成“显著缩短”或“平均改进”都会超过证据。"
            "\n\n"
            "问题三的状态转移可以按回执类型写。测向回执：P 变成 P 交 W_i，发现义务若该骨架点对该频道仍未完成则标记完成观测。"
            "无信号回执：从尚未发现集合中挖去以当前位置为圆心、r_max 为半径的开圆，因为若源在该圆内且半径不超过 r_max 则应当被听到；"
            "由于 r 未知，挖洞必须对保证逻辑保守，不能把 r_min 圆外的区域全部删掉后称为已搜索完毕。"
            "近场回执：提供附加约束，但仍不把近场坐标写成真值。"
            "清除成功：关闭该频道的发现义务与后续测向。"
            "清除失败：若动作为 value_clear，则从 P 中挖去落点的 20 m 圆；若动作为证书清除，则立即停机。"
            "这些转移都是集合运算，不依赖隐藏坐标。"
        )

    if only_sections is None or 'derivation' in only_sections:
        derivation = (
            f"先证发现覆盖。对半径 R=1800 m 的圆盘，七点骨架在环半径 a 下的最坏最近距离有解析上界{eq_cover}。"
            "把圆盘按 60 度分成六个扇形。每个扇形由原点与两个相邻环点构成等边结构。"
            "扇形内部到三点集的最远点是等边三角形的外心，也是重心，到三顶点距离均为 a/sqrt(3)。"
            "该点相对原点的径向距离为 a/sqrt(3)，对应第一项。"
            "第一项的几何意义是：环内 Voronoi 最坏点被中心与环点共同控制，不会跑到接收半径之外，"
            "只要 a/sqrt(3) 不超过 1000 m，即 a 不超过 1000 sqrt(3) 约 1732 m。"
            "\n\n"
            "第二项来自圆盘外边界。取相邻环点夹角的角平分线与圆盘边界的交点。"
            "该点到最近环点的欧氏距离平方为 R^2 + a^2 - sqrt(3) R a。"
            "径向平方距离对径向变量凸，最大值在端点，因此边界最坏点取在圆周上。"
            "两项取最大，得到 h(a)。当 h(a) 不超过 1000 m 时，每个可能源位置至少能被最小接收半径覆盖一次。"
            "这只保证发现可能性，不保证巡检最短，也不允许在未履行义务时删点。"
            "当 a=1123 m 时，第一项约 648 m，第二项约 1000 m 且略小，因此外边界项主导，覆盖临界在最小接收半径附近。"
            "把数字写开：a/sqrt(3)=1123/1.7320508 约 648.4 m，远小于 1000 m，环内最坏点不是瓶颈。"
            "第二项 R^2 + a^2 - sqrt(3) R a = 1800^2 + 1123^2 - 1.7320508*1800*1123。"
            "1800^2=3,240,000，1123^2=1,261,129，交叉项约 3,501,163，相减后约 999,966，开方约 999.98 m。"
            "因此 h(1123) 由外边界项单独决定，并且以约 0.02 m 的裕量低于最小接收半径。"
            "该裕量不能四舍五入成“大约 1 km”，否则覆盖判定会在舍入中翻转。"
            "覆盖实验的抽样最坏距离与该解析值重合，说明最坏点确实落在 30 度角平分线与圆周的交点附近，"
            "而不是落在某个未被解析式覆盖的内部空洞。"
            "\n\n"
            "若把 a 取成 1000 m，交叉项变为 sqrt(3)*1800*1000 约 3,117,691，"
            "R^2+a^2-交叉项约 1,122,309，开方约 1059 m，超过 1000 m，发现保证失败。"
            "这给出一个反例：把环半径直接设成最小接收半径，并不能让圆周最坏点被覆盖。"
            "用户要求的是“保证覆盖”，因此实施必须离开这个反例，而不是停留在直观的 a=r_min。"
            "\n\n"
            f"再证定位。单次测向给出楔{eq_wi}。全部历史取交得到{eq_wedge}。"
            "不能用最近两次测向或点估计替换历史：丢掉旧楔会放大可行集，从而缩小证书域，造成过早停测。"
            "角度 wrap 必须使用有符号最短差，否则跨越 0 度的楔会变成几乎整个平面。"
            "冻结实施使用 1.005 度数值余量和多边形外包络，因此正文中的 P 是安全外包而不是精确交。"
            "外包络变大只会使证书域变小；这是单向保守。"
            "\n\n"
            f"集合尺度用直径{eq_d}和最小包围半径{eq_mec}同时描述。"
            "对任意非空紧集，包围半径至少是直径的一半，因为最远两点必须被同一圆盘覆盖。"
            f"Jung 型关系{eq_jung}给出另一方向：平面集合的包围半径不超过直径除以 sqrt(3)，等号在等边三角形达到。"
            f"最后证停测。对非空紧集，20 m 证书域非空当且仅当最小包围半径不超过 20 m，即{eq_clear}。"
            "必要性：若存在点 c 到集合每一点距离不超过 20 m，则 c 属于所有闭圆盘的交。"
            "充分性：最小包围圆的圆心就是这样一个点。"
            "因此停测条件是可判定的几何命题，不是估计误差的经验阈值。"
            "\n\n"
            "直径小于 40 m 是 rho 不超过 20 m 的必要条件，因为 rho 至少为 D/2。"
            "直径不超过 20 sqrt(3) 约 34.64 m 时，Jung 界保证 rho 不超过 20 m，这是充分条件。"
            "它不是充要条件：存在直径更大但包围半径仍不超过 20 m 的集合。"
            "因此冻结实施直接计算外包络的包围半径，而不是用直径代替。"
            "多边形时，范数凸性保证检查全部顶点即可：若某圆盘覆盖全部顶点，则覆盖凸包。"
            "Welzl 型最小包围圆算法只作为计算背景，不写成冻结代码已经部署该算法的证据。"
            f"{lit_note}"
            "有界误差集合估计为“用交而不是用点估计”提供方法背景，测向楔是该背景在 1 度误差下的具体化。"
            "\n\n"
            "角度误差 1 度在距离 d 处对应的横向宽度约为 d * tan(1 度) 约 0.0175 d。"
            "在 1800 m 处横向宽度约 31.4 m，已经大于清除半径 20 m，因此单次远距离测向不足以给出证书。"
            "这正是必须用多次不同位置测向取交、并且用包围半径而不是用点估计的原因。"
            "若有人用“测向角指向的射线附近 20 m”当作清除域，会在远距离处把 31 m 的不确定写成 20 m 的证书，这是错误的。"
            "证书必须对楔里的每一个点成立，而不是对射线上某一个点成立。"
        )

    if only_sections is None or 'solve' in only_sections:
        steps = formal.get("algorithm_steps") or [
            "维护骨架节点乘未解决频道的发现义务",
            "用全部历史测向更新外包络 P",
            "当证书非空且落点合法时申请 clear",
            "在有限根动作上做 determinized rollout",
        ]
        solve = (
            "算法输入：公开协议回执、当前位姿、频道与历史测向。算法输出：下一合法动作。"
            "它不是“调用求解器得到最优解”，而是在用户规定的几何对象上做有限排序。"
            "设计理由是把用户停测条件做成硬门，而把搜索深度做成有界近似，避免把计算预算写进几何结论。"
            "\n\n"
            "### 算法流程\n\n"
            "第一步，根据尚未清除的频道维护骨架义务。骨架是七点集。某频道一旦被真实清除成功，"
            "取消它在剩余骨架点上的检测任务。义务未完成时，search 家族必须保留至少一个能降低未覆盖义务的动作。"
            "第二步，把新测向并入历史，更新外包络，禁止丢弃旧楔。无信号回执用于从保证域挖洞，不能当成测向楔。"
            "第三步，检查证书域。若非空且动作点落在全部顶点 20 m 内，则允许证书清除；"
            "value_clear 是无证书试探，失败只收缩可行集，成功才结束该频道。两类清除必须分开计数，"
            "因为失败成本 3 s 与成功成本 5 s 不同，而且无证书失败会改变几何，有证书失败则触发立即停机。"
            "第四步，在 search、observe、clear、fallback、value_clear 等家族中保留每家族代表，根动作不超过 10 个，"
            f"以 depth={algo.get('horizon')}、worlds={algo.get('worlds')}、beam={algo.get('beam')}、"
            f"particles={algo.get('particles')} 做 determinized rollout，按平均剩余虚拟时间排序。"
            "determinization 把粒子世界固定成有限场景，再沿有限深度展开，因此不是对连续信念的精确动态规划。"
            "\n\n"
            "### 停止条件\n\n"
            "停止条件有三。条件 S1：全部真实源清除并合法退出，这是任务成功。"
            "条件 S2：证书清除失败则立即停机，因为外包络前提下证书失败表示几何核或协议实现出现不一致。"
            "条件 S3：动作预算耗尽则失败关闭，不把超时写成成功。"
            "频道级停测条件 S0：该频道证书非空且清除成功，之后不再对该频道测向。"
            "S0 正是用户原话“一旦能被 20 m 清除圆完全覆盖，就立即停止继续测向”的算法化。"
            "\n\n"
            "### 复杂度\n\n"
            "根动作数量 O(1)，因为按家族抽样且上限 10。"
            f"深度固定为 {algo.get('horizon')}，世界数固定为 {algo.get('worlds')}，束宽固定为 {algo.get('beam')}。"
            "单步展开规模有界，与连续信念空间的维数无关。"
            "外包络更新与顶点包围半径检查相对顶点数线性。顶点数由楔交决定，实施上用多边形上限截断。"
            "因此单步决策是多项式的，不是对 POMDP 的精确求解。"
            "禁止把该算法写成全局最优或精确 POMDP。"
            "不得写成全局最优；冻结实施不是精确POMDP。"
            "\n\n"
            "步骤清单：" + "；".join(f"{i+1}. {step}" for i, step in enumerate(steps)) + "。"
            "每一步都可以在公开回执上执行，不需要隐藏坐标。"
            "\n\n"
            "### 搜索逻辑与不变量\n\n"
            "在线排序的目标是剩余虚拟时间的样本均值，不是发现概率的最大似然。"
            "根动作先按家族去重，是为了避免同一几何动作被 rollout 的随机并列放大。"
            "世界数有限，因此对未知源配置的覆盖是抽样而不是枚举。"
            "不变量 I1：每个未清除频道的外包络始终包含真实位置，只要测向楔与余量覆盖了真实误差。"
            "不变量 I2：证书非空时，存在合法落点使一次 20 m 清除覆盖当前外包络。"
            "不变量 I3：骨架义务未清空前，不得宣称发现完成。"
            "I1 保证安全，I2 保证用户停测条件可执行，I3 保证用户发现条件不被提前结束。"
            "rollout 可以违反“看起来更快”的贪心，但不能违反这三条不变量。"
            "若某动作会清空义务却破坏 I1，例如丢掉旧楔，则该动作不合法。"
            "时间复杂度方面，设根动作数为 A 不超过 10，深度 H，世界数 W，束宽 B，则展开节点不超过 A * W * B^{H-1} 量级。"
            f"代入冻结参数 A=10、W={algo.get('worlds')}、B={algo.get('beam')}、H={algo.get('horizon')}，"
            "展开是常数级的，与源连续位置无关。这是“有限根”的含义。"
            "空间上只需保存当前多边形顶点与义务表，不保存完整信念密度。"
        )

    if only_sections is None or 'experiment_design' in only_sections:
        experiment_design = (
            "认证结果能复用的，只做哈希核对，不重跑官方模拟器，以免把冻结数字改写成新实验。"
            "实验设计服从用户思想：需要验证的是“少量骨架能否保证覆盖”，而不是再调一次 rollout 参数。"
            "若缺 Q1 认证文件，则运行覆盖实验：在圆盘边界与径向抽样上计算到骨架的最坏最近距离，并与解析界对照。"
            "该实验直接服务用户“少量骨架保证覆盖”的思想，不求解问题三在线策略，也不读取隐藏坐标。"
            "抽样取 72 个角度与三档径向比例，用于核对解析界，不替代解析证明。"
            "\n\n"
            f"当前缺口：{', '.join((generated or {}).get('gaps') or []) or '无'}。"
            "覆盖实验记录 command、environment、exit code、原始结果、input hash 和分类 GENERATED 或 CORROBORATING。"
            "seed 为 NOT_APPLICABLE，因为该几何实验无随机数。"
            "灵敏度只扫描骨架半径 a，因为 a 同时改变解析界与最坏最近距离，可能翻转覆盖结论。"
            "rollout 深度与粒子数不改变该几何结论，标记为不扫描。"
            "对隐藏真值的扰动标记为 NOT_APPLICABLE，因为真值对策略进程不可读，硬造扰动会变成信息泄漏。"
            "claim binding 指向用户原话 U-C01 与覆盖判定，不指向单位源时间。"
        )

    if only_sections is None or 'results' in only_sections:
        results = (
            (f"已登记几何算例 {q1} 组通过当前独立核验，仅适用于这些算例。\n"
             if q1_verified else
             f"历史导入记录尚未绑定当前独立核验，不构成已验证结论。Q1 来源记录：算例数 {_n(q1)}，最大包围半径差 {_n(q1_disc)}。\n")
            + "\n问题二。"
            + _q2_table(numbers) + "\n"
            + (f"Q3 独立复算：离线 pooled {_n(q3, 3)} s/源，" if q3_verified else f"Q3 来源记录：离线 pooled {_n(q3, 6)} s/源，")
            +
            f"回放数 {_n(numbers.get('q3_offline_episodes'))}。\n"
            f"练习来源记录：pooled {_n(practice, 6)} s/源，"
            f"样本数 {_n(numbers.get('q3_practice_n'))}。\n"
            f"本次覆盖计算记录：最坏最近距离 {_n(worst, 6)} m，"
            f"解析界 {_n(h_a, 6)} m，覆盖判定 {cover}。"
        )

    if only_sections is None or 'figure_notes' in only_sections:
        figure_notes = (
            f"图1给出七点骨架与 1000 m 接收圆，对应式{eq_sk}。环点半径取冻结实施 1123 m，"
            "虚线圆是最小接收半径，单位 m，不是示意发明。该图用于解释发现义务：每个可能源位置都应落入至少一个虚线圆。"
            "读图时不要把虚线圆当成清除圆；清除半径是 20 m，在该图尺度上几乎看不见，必须另用证书域描述。"
            "\n\n"
            "图2绑定 Q2 场景 CSV 的面积比，横轴为登记场景名，纵轴无量纲。它解释表1，不重复引入新数字。"
            "柱子高于 1 表示未知半径造成保证域扩张。若某柱缺失，对应场景在认证文件中没有面积比，不得补画。"
            "\n\n"
            "图3对比离线 pooled 与练习 pooled，单位是秒每源，必须在图题中写出口径。不能把两根柱子读成正式竞赛成绩。"
            "两根柱子样本不同、权重不同，高度接近只说明口径内量级一致，不能做显著性检验，因为 n=3 的练习局不是随机样本设计。"
            "\n\n"
            "图4为方法流程：思想冻结、骨架覆盖、可行集、证书、有限根 rollout。它把用户原话翻译成五个不可替换的模块。"
            "箭头表示依赖，不表示时间序列训练。若去掉证书模块，停测条件就回到不可证明的点估计，这正是用户要避免的。"
            "\n\n"
            "图5为骨架半径 a 的灵敏度，纵轴是最坏最近距离，单位 m，水平虚线是 1000 m。只包含输入确实改变的行。"
            "当曲线位于虚线下方时覆盖成立；越过虚线则发现保证失败。该图与表2必须一致：同一 a 不得出现两种覆盖判定。"
            "正文不引用未生成的图。"
        )
        fig_block = "\n".join(
            f"图{i+1}（{item.get('id')}）：{item.get('caption') or item.get('binding') or ''}"
            for i, item in enumerate(figures or [])
        )

    if only_sections is None or 'sensitivity' in only_sections:
        sensitivity = (
            "选择骨架半径 a 的理由是：用户思想的第一项是“少量保证覆盖的骨架点”，覆盖是否成立由 a 相对 1000 m 接收半径决定。"
            "a 是真正能翻转发现保证的参数。a 变小，环点内收，外边界最坏距离上升，第二项增大；"
            "a 变大，外边界项中的 R^2+a^2-sqrt(3)Ra 先降后升，必须用解析界与抽样同时看。"
            "不选择 rollout 深度，是因为它只改变在线排序的计算预算，不改变覆盖几何，扫描它会变成凑图。"
            "不选择粒子数，理由相同。"
            "\n\n"
            + _sens_table(robustness)
            + "\n\n"
            "读表时先看 effective_input_changed。若某行 a 与上一行相同，该行不得进入正文。"
            "a=1000 m 时外边界项超过 1000 m，覆盖判定为否：这意味着把环半径直接取成最小接收半径并不能保证圆周最坏点被覆盖。"
            "a=1123 m 时最坏距离落到 1000 m 以下，覆盖成立。这是冻结实施取值的直接原因，不是调参好看。"
            "a 继续增大时，覆盖可以保持，但环点外移会改变巡检路程，本文不把路程最小写成已证。"
            "覆盖判定随 a 变化，说明发现保证对骨架半径敏感，因此冻结实施必须公布 a=1123 m，而不能把覆盖写成与 a 无关的定理。"
            "模型在 a=1123 m 处覆盖成立，并不蕴含任意 a 都成立。"
            "相对 1000 m 阈值的裕量在 a=1123 m 处只有约 0.02 m 量级，因此实施必须锁定该半径，不能在正文里改成“大约 1100 m”。"
            + _sens_row_notes(robustness)
        )

    if only_sections is None or 'robustness' in only_sections:
        robustness_text = (
            "稳健性分三层。第一层是问题一已登记算例，回答几何核是否可复算。第二层是问题二八场景，回答保证域在不同几何下是否仍可计算。"
            "第三层是覆盖实验对 a 的有意义扰动，回答发现保证会不会被骨架半径翻转。"
            "所有进入表2的场景均要求 effective_input_changed 为真。"
            "\n\n"
            "数据扰动方面，本文不扰动隐藏真值，因为真值不可读，记为 NOT_APPLICABLE。"
            "参数扰动只动 a。场景变化使用已登记 Q2 场景，不新造无来源案例。"
            "freeze.json 中的 90 局与 18 次 seed0 回放属于认证离线材料，用来说明冻结策略在登记场景上可复现，不是新跑的官方对局。"
            "rollout 深度扰动对覆盖结论 NOT_APPLICABLE：它不改变 h(a)。"
            "不存在有意义参数时允许 NOT_APPLICABLE；本次 a 有意义，故覆盖扫描不适用该标记。"
            "\n\n"
            "主要结论的稳定性：在 a=1123 m 且接收半径下界为 1000 m 时，发现覆盖成立；证书停测作为几何命题成立，与 rollout 参数无关。"
            "单位源时间只在声明口径内稳定，不能外推到正式竞赛。"
            "若把 a 降到 1000 m，发现保证翻转，这说明主结论对骨架半径不是无条件稳健，必须带着 a=1123 m 一起陈述。"
            "这种“有条件稳健”比假装对一切参数稳健更诚实。"
        )

    if only_sections is None or 'advantages' in only_sections:
        advantages = (
            "第一，发现与清除解耦。骨架只承担发现义务，证书只承担停测，避免用同一张密点集同时做两件事。"
            "移动成本因此有几何上界：发现阶段的最坏距离由 h(a) 控制，而不是随网格加密线性增加。"
            "第二，停测条件可证明。证书域非空等价于包围半径不超过 20 m，比“估计误差看起来很小”更可检查。"
            "第三，主张强度与证据分类绑定，生成结果、练习结果、离线结果、未认证对照不能互相升格。"
            "第四，用户原话全程可追溯：附录给出原文，形式化只增加符号，不替换句子。"
            "这些优点都依附于用户原话，而不是依附于某个求解器。"
            "第五，口径隔离使数字可辩护：同一个秒每源数字不会在摘要里变成竞赛成绩、在结论里又变成期望。"
        )
    if only_sections is None or 'limitations' in only_sections:
        limitations = (
            "外包络不是精确可行集，1.005 度余量会使证书更保守，可能推迟停测，但不会把非法清除放行。"
            "因此该局限不破坏“证书清除必须非空”的主结论。"
            "多边形顶点截断会丢掉一小部分真实交的细节，方向同样是保守。"
            "\n\n"
            "rollout 没有最优性证明。它只解释在线排序，不解释覆盖几何。因此该局限不破坏发现覆盖与证书停测。"
            "练习三局不能外推，正式成绩不可用，所以时间数字必须带着口径。口径隔离保护了“不把未认证或正式成绩写成结论”。"
            "覆盖实验是几何核验证，不是完整问题三策略回放，所以它只支撑骨架覆盖，不支撑单位源时间。"
            "Q2 下界不是效应量，不能写成“平均能近多少米”。"
            "Jung 界在实施中只作关系说明，真正判定用包围半径；若有人把 Jung 充分条件当成停测算法，会推迟停测，仍不破坏正确性。"
            f"用户原话不得被 a=1123 m 或 rollout 参数替换。"
            "未认证的 Phase 4 对照（P4-UNCERT）即使存在更小时间，也因为信息条件不合法而不能用来否定主线。"
        )
    if only_sections is None or 'improvements' in only_sections:
        improvements = (
            "在不改变用户核心思想的前提下，可以把外包络做成区间算术可验证的交，以缩小保守余量。"
            "可以把包围半径的实现对照到独立的最小包围圆例程，作为计算核的第二套复算，而不是新的竞赛实验。"
            "可以在独立场景集上解释在线排序的符号相反现象，但不得把该现象写入正式结论。"
            "定向源需要另一套同时覆盖位置与发射方向的骨架，那是问题四，不是把七点方案强行外推。"
            "若未来规则允许引用正式成绩，也必须另开口径，不能回写本次冻结清单。"
            "这些改进都不授权改写用户原话，也不授权把密集扫点重新设为默认。"
            "若要把定向源纳入同一框架，最小改动是把骨架从位置覆盖改成位置-方向覆盖，停测条件从 20 m 圆改成同时覆盖可行位置与可行朝向的清除域。"
            "那将是新的证书定义，不是参数扫描。"
            "在计算核上，可以用第二套独立实现复算包围半径，只比较 rho 的差，不比较竞赛时间。"
            "这些后续工作如果没有新的认证文件，就不得提前写入结果表。"
        )
    if only_sections is None or 'conclusion' in only_sections:
        conclusion = (
            f"当前独立核验支持已登记 {q1} 组几何算例及离线 pooled {_n(q3, 3)} s/源；"
            "仅限登记样本，不代表正式竞赛成绩，不保证全局最优。"
            if q1_verified and q3_verified else
            "正式结论未生成：历史导入结果缺少当前独立核验，不能由模板自动生成科学结论。"
        )
    if only_sections is None or 'references' in only_sections:
        refs = _references(literature)
    builders = {
        'abstract': lambda: abstract,
        'abstract_legacy': lambda: abstract_legacy,
        'FORMAL_ABSTRACT_SOURCE': lambda: abstract_source,
        'problem': lambda: problem,
        'analysis': lambda: analysis,
        'assumptions': lambda: assumptions,
        'symbols': lambda: symbols,
        'data': lambda: data,
        'model': lambda: model,
        'derivation': lambda: derivation,
        'solve': lambda: solve,
        'experiment_design': lambda: experiment_design,
        'results': lambda: results,
        'figure_notes': lambda: figure_notes + "\n\n" + fig_block,
        'sensitivity': lambda: sensitivity,
        'robustness': lambda: robustness_text,
        'advantages': lambda: advantages,
        'limitations': lambda: limitations,
        'improvements': lambda: improvements,
        'conclusion': lambda: conclusion,
        'references': lambda: refs,
        'original_insight': lambda: original,
        'review_notes': lambda: "",
        'q2_table': lambda: _q2_table(numbers),
        'sens_table': lambda: _sens_table(robustness),
    }
    if only_sections is not None and not only_sections <= set(builders):
        raise ValueError("UNKNOWN_SECTION_SELECTION")
    return {key: build() for key, build in builders.items() if only_sections is None or key in only_sections}


def _references(literature: dict[str, Any] | None) -> str:
    records = list((literature or {}).get("records") or [])
    if not records:
        return (
            "正式参考文献在本次运行中尚无新的已验证 DOI。"
            "不得把未验证检索结果或散文式 Nature 输出列入文末。"
        )
    lines = []
    for index, rec in enumerate(records, start=1):
        doi = rec.get("citation_id") or rec.get("doi")
        title = rec.get("title") or ""
        year = rec.get("year") or ""
        authors = rec.get("authors") or []
        author_s = ", ".join(str(item) for item in authors[:3]) if authors else "作者见 CrossRef"
        extra = f" {title}。" if title else ""
        ident = rec.get("id") or f"E{index:02d}"
        lines.append(
            f"[{index}] ({ident}) {author_s}.{extra}({year}). DOI:{doi}。CrossRef 已验证，来源 Nature academic-search。"
        )
    lines.append("以上仅含验证通过的条目。未验证 DOI 不进入正式参考文献。")
    lines.append("引用边界：Welzl/Jung 支撑包围圆与直径关系；有界误差支撑用交刻画可行集；rollout 支撑有限前瞻排序。均不得升格为问题三最优性。")
    return "\n".join(lines)


def assemble_longform(
    sections: dict[str, str],
    *,
    figures: list[dict[str, Any]],
    pack: dict[str, Any] | None = None,
) -> str:
    if not is_b_task_pack(pack):
        pack = pack or {}
        if "_section_contract" in sections:
            import json
            from ..paper_strategy.abstract_factsheet import _fingerprint, select_trace_abstract
            if "_abstract_review" not in sections or "_abstract_selection" not in sections:
                raise ValueError("ABSTRACT_REVIEW_MISSING")
            receipt = json.loads(sections["_abstract_review"])
            if not receipt.get("passed"):
                raise ValueError("ABSTRACT_REVIEW_REJECTED:" + ",".join(receipt.get("findings", [])))
            if sections.get("_abstract_host_run"):
                from ..paper_strategy.abstract_narrative import load_current_adoption
                current = load_current_adoption(sections["_abstract_host_run"], pack=pack)
                if current["candidate"]["text"] != sections.get("abstract", ""):
                    raise ValueError("ABSTRACT_REVIEW_STALE_TEXT")
            elif receipt.get("text_fingerprint") != _fingerprint(sections.get("abstract", "")):
                raise ValueError("ABSTRACT_REVIEW_STALE_TEXT")
            if json.loads(sections["_abstract_selection"]) != select_trace_abstract(pack):
                raise ValueError("ABSTRACT_SELECTION_STALE_SOURCE")
        from .fidelity import argument_report
        alignment = argument_report(pack, original=str(pack.get("user_insight") or ""), sections=sections, figures=figures)["figure_alignment"]
        main_ids = {r["figure_id"] for r in alignment if r["placement"] == "MAIN"}
        figures = [f for f in figures if (f.get("figure_id") or f.get("id")) in main_ids]
    english = is_english_mode(pack, language=sections.get("_language"))
    if "_section_contract" in sections:
        # Do not manufacture full chapters for unperformed sensitivity/robustness.
        import json
        plan = json.loads(sections["_section_contract"])
        sourced = {r["section"] for r in json.loads(sections.get("_content_provenance", "[]"))}
        required = {r["section_id"] for r in plan["sections"] if r["required_text"] or r.get("claim_obligations") or r["equations"]}
        core = {"abstract", "problem", "analysis", "model", "results", "conclusion"}
        titles = (
            dict(ENGLISH_SECTION_TITLES)
            if english
            else {"abstract": "摘要", "problem": "问题重述", "analysis": "问题分析", "assumptions": "模型假设", "symbols": "符号说明", "data": "数据处理", "model": "模型建立", "derivation": "数学推导", "solve": "算法与求解流程", "experiment_design": "实验设计", "results": "结果", "figure_notes": "图表解释", "sensitivity": "灵敏度分析", "robustness": "稳健性分析", "advantages": "模型优点", "limitations": "模型局限", "improvements": "改进方向", "conclusion": "结论", "policy_memo": "政策建议备忘录", "references": "参考文献"}
        )
        parts = ["# " + str((pack or {}).get("title") or ("Mathematical Modeling Paper" if english else "数学建模问题"))]
        omitted = []
        for sid in SECTION_ORDER:
            if sid == "limitations":
                # Suppress only exact boundary repetition already visible beside
                # a body claim. Do not merge different conditions by keywords.
                text = sections.get(sid, "").strip()
                body = sections.get("results", "") + sections.get("analysis", "")
                if text and text in body:
                    continue
            if sid in core | sourced | required or (sid == "figure_notes" and figures):
                parts.extend(["## " + titles[sid], sections.get(sid, "")])
                if sid == "figure_notes":
                    parts.extend(f"![{f.get('id')}]({Path(str(f.get('path') or '')).as_posix()})\n\n{f.get('caption') or ''}" for f in figures)
            elif sections.get(sid):
                omitted.append(titles[sid] + (": " if english else "：") + sections[sid])
        if (pack or {}).get("include_original_appendix"):
            parts.extend([
                "## Appendix: Original Author Insight (Frozen Verbatim)" if english else "## 附录 用户原始思想（原文冻结）",
                sections.get("original_insight", ""),
            ])
        if omitted:
            if english:
                parts.extend([
                    "## Pending Materials",
                    "The following sections lack corresponding materials and are not listed as completed chapters: "
                    + "; ".join(x.rstrip(".") for x in omitted)
                    + ".",
                ])
            else:
                parts.extend(["## 待补材料", "以下部分尚无对应材料，未单列为已完成章节：" + "；".join(x.rstrip("。") for x in omitted) + "。"])
        return "\n\n".join(parts)
    if english:
        fig_md = "\n".join(
            f"![{item.get('id')}]({Path(str(item.get('path') or '')).as_posix()})\n\nFigure {i+1}. {item.get('caption') or item.get('binding') or ''}"
            for i, item in enumerate(figures)
        )
        parts = [
            "# " + str((pack or {}).get("title") or (pack or {}).get("contest") or "Mathematical Modeling Paper"),
            "## Summary",
            sections["abstract"],
            "## 1. Introduction and Problem Restatement",
            sections["problem"],
            "## 2. Problem Analysis",
            sections["analysis"],
            "## 3. Assumptions and Justifications",
            sections["assumptions"],
            "## 4. Notations",
            sections["symbols"],
            "## 5. Data Processing",
            sections["data"],
            "## 6. Model Formulation and Solution",
            sections["model"],
            "## 7. Mathematical Derivation",
            sections["derivation"],
            "## 8. Algorithm and Solution Procedure",
            sections["solve"],
            "## 9. Experimental Design",
            sections["experiment_design"],
            "## 10. Results",
            sections["results"],
            "## 11. Figures and Discussion",
            sections["figure_notes"],
            fig_md or "(No bound figures)",
            "## 12. Sensitivity Analysis and Validation",
            sections["sensitivity"],
            "## 13. Robustness Analysis",
            sections["robustness"],
            "## 14. Strengths",
            sections["advantages"],
            "## 15. Weaknesses and Limitations",
            sections["limitations"],
            "## 16. Extensions and Improvements",
            sections["improvements"],
            "## 17. Conclusions",
            sections["conclusion"],
            "## References",
            sections["references"],
            "## Appendix: Original Author Insight (Frozen Verbatim)",
            sections["original_insight"],
        ]
        return "\n\n".join(parts)
    fig_md = "\n".join(
        f"![{item.get('id')}]({Path(str(item.get('path') or '')).as_posix()})\n\n图 {i+1}  {item.get('caption') or item.get('binding') or ''}"
        for i, item in enumerate(figures)
    )
    parts = [
        "# " + str((pack or {}).get("title") or (pack or {}).get("contest") or ("数学建模问题" if not is_b_task_pack(pack) else "2026年全国大学生数学建模竞赛 B题")),
        "## 摘要",
        sections["abstract"],
        "## 1 问题重述",
        sections["problem"],
        "## 2 问题分析",
        sections["analysis"],
        "## 3 模型假设",
        sections["assumptions"],
        "## 4 符号说明",
        sections["symbols"],
        "## 5 数据处理",
        sections["data"],
        "## 6 模型建立",
        sections["model"],
        "## 7 数学推导",
        sections["derivation"],
        "## 8 算法与求解流程",
        sections["solve"],
        "## 9 实验设计",
        sections["experiment_design"],
        "## 10 结果",
        sections["results"],
        "## 11 图表解释",
        sections["figure_notes"],
        fig_md or "（无绑定图）",
        "## 12 灵敏度分析",
        sections["sensitivity"],
        "## 13 稳健性分析",
        sections["robustness"],
        "## 14 模型优点",
        sections["advantages"],
        "## 15 模型局限",
        sections["limitations"],
        "## 16 改进方向",
        sections["improvements"],
        "## 17 结论",
        sections["conclusion"],
        "## 参考文献",
        sections["references"],
        "## 附录 用户原始思想（原文冻结）",
        sections["original_insight"],
    ]
    return "\n\n".join(parts)
