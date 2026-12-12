"""Generate paper sections from frozen insight + certified numbers.  Never copy Stage6."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .io import sha256_file, write_json, write_text


from .io import _n


def build_sections(
    *,
    insight: dict[str, Any],
    formal: dict[str, Any],
    numbers: dict[str, Any],
    review_notes: list[str] | None = None,
) -> dict[str, str]:
    original = str(insight.get("raw_user_insight", "")).strip()
    q1 = numbers.get("q1_cases")
    q3 = numbers.get("q3_seed0_pooled_sec_per_source")
    practice = numbers.get("q3_practice_pooled")
    algo = numbers.get("q3_algorithm") or {}
    from .official_abstract import NOT_RUN, build_btask_fact_sheet, compose_abstract, reviewer_polish_abstract

    if str(numbers.get("status") or "") in NOT_RUN:
        abstract = "正式摘要未生成：实验状态为未运行，不得把计划中的结果写入摘要。"
    else:
        try:
            sheet = build_btask_fact_sheet(insight=insight, numbers=numbers, generated=None)
            draft = compose_abstract(sheet, digits=3)
            try:
                abstract = reviewer_polish_abstract(draft, sheet)
            except ValueError:
                abstract = draft
        except Exception:
            abstract = "正式摘要未生成：Abstract Fact Sheet 构建失败，不得静默自由生成。"
    problem = (
        "源位于半径1800 m的圆盘Ω内，20个频道各至多一个源，真实源数在10至16之间。"
        "Q3为全向接收，接收半径固定但未知，取值于[1000,1500] m；测向误差绝对值不超过1°，"
        "且同源同位置误差固定。机器人速度5 m/s，测量5 s，换频道1 s，清除成功5 s、失败3 s，"
        "清除半径20 m。目标是在发现、清除并合法退出的约束下减少虚拟时间。"
        "本文只结构化题意，不在本节给出解。"
    )
    assumptions = "\n".join(
        f"- {item}" for item in (formal.get("assumptions") or [
            "在线策略只消费公开协议回执",
            "真值坐标对策略进程不可见",
            "Q3接收为全向",
        ])
    )
    symbols = "\n".join(
        f"- ${item.get('symbol')}$：{item.get('meaning')}"
        for item in (formal.get("symbols") or [])
    ) or "- $P$：由观测导出的位置可行外包络\n- $C_{20}(P)$：20 m清除证书域"
    model = (
        "用户原话不作改写。形式化如下。\n\n"
        f"{formal.get('mathematical_translation') or ''}\n\n"
        "结构主张："
        f"{formal.get('structural_claim') or ''}\n\n"
        "相对密集扫点基线的差别："
        f"{formal.get('delta_from_baseline') or ''}\n\n"
        + "\n".join(f"({i+1}) {eq}" for i, eq in enumerate(formal.get("equations") or []))
    )
    solve = "算法步骤：\n" + "\n".join(
        f"{i+1}. {step}" for i, step in enumerate(formal.get("algorithm_steps") or [])
    )
    if algo:
        solve += (
            f"\n\n冻结实施参数：depth={algo.get('horizon')}，worlds={algo.get('worlds')}，"
            f"particles={algo.get('particles')}，beam={algo.get('beam')}，"
            f"max_roots={algo.get('max_roots')}。该实施是determinized rollout，"
            "不是精确POMDP，不得写成全局最优。"
        )
    results = (
        f"Q1：{q1}组几何算例通过，最大ρ差为{numbers.get('q1_max_rho_discrepancy')}。"
        "该数字只说明已登记算例，不构成人工复核声明。\n"
        f"Q2：八个已登记解析场景的面积比见表；保证域宽度按证书记录，不写成置信区间。\n"
        f"Q3离线seed0 pooled={_n(q3, 6)} s/源（18场景）。"
        f"练习三局等权{ _n(numbers.get('q3_practice_equal_weight'), 6)} s/源，"
        f"pooled={_n(practice, 6)} s/源，n=3。"
        "练习局与离线场景不得混称为正式竞赛成绩。"
    )
    robustness = (
        "值得做的稳健性来自已有认证材料，而不是为凑论文而新造扫描："
        f"Q1的{q1}组算例、Q2的八场景、Q3 freeze.json中90局/18个seed0精确回放。"
        "未对隐藏真值做新的官方对局。Phase 4 Agent对照实验标为未认证，不进入主结果。"
    )
    limitations = (
        "冻结Q3声明FORMAL_TEST_ALLOWED=false，正式成绩不在本文引用范围。"
        "n=3的练习统计不能外推。"
        "rollout不是精确最优。"
        "用户原始思想是骨架覆盖加证书停测；后续1123 m半径与rollout参数是对该思想的实施，"
        "不得把实施细节倒写回用户原话。"
    )
    conclusion = (
        "在用户原始思想不被替换的前提下，本文将稀疏骨架发现、可行集定位和20 m清除证书"
        "写成可追溯的模型—实验—主张链，并只引用已认证数字。"
        f"离线口径下单位源时间为{_n(q3, 3)} s。"
    )
    refs = (
        "[1] TOUSSAINT G. Solving geometric problems with the rotating calipers, IEEE MELECON, 1983.\n"
        "[2] WELZL E. Smallest enclosing disks (balls and ellipsoids), LNCS 555, 1991.\n"
        "[3] JUNG H. Ueber die kleinste Kugel, die eine räumliche Figur einschliesst, 1901.\n"
        "[4] WALTER E, PIET-LAHANIER H. Estimation of parameter bounds from bounded-error data, 1990.\n"
        "[5] BERTSEKAS D P, TSITSIKLIS J N, WU C. Rollout algorithms for combinatorial optimization, 1997.\n"
        "\n引用边界见已核验文献清单：不得把[5]写成精确POMDP，不得把[2]写成冻结代码的实现证据。"
    )
    notes = ""
    if review_notes:
        notes = "\n".join(review_notes)
    return {
        "abstract": abstract,
        "problem": problem,
        "assumptions": assumptions,
        "symbols": symbols,
        "model": model,
        "solve": solve,
        "results": results,
        "robustness": robustness,
        "limitations": limitations,
        "conclusion": conclusion,
        "references": refs,
        "review_notes": notes,
        "original_insight": original,
    }


def assemble_markdown(sections: dict[str, str], *, figures: list[dict[str, Any]]) -> str:
    fig_block = "\n".join(
        f"![{item.get('id')}]({item.get('path')})\n\n图 {i+1}  {item.get('binding','')}"
        for i, item in enumerate(figures)
    )
    return "\n\n".join(
        [
            "# 2026年全国大学生数学建模竞赛 B题",
            "## 摘要",
            sections["abstract"],
            "## 1 问题重述",
            sections["problem"],
            "## 2 假设",
            sections["assumptions"],
            "## 3 符号",
            sections["symbols"],
            "## 4 模型建立",
            sections["model"],
            "## 5 求解",
            sections["solve"],
            "## 6 结果",
            sections["results"],
            "## 7 图表",
            fig_block or "（无绑定图）",
            "## 8 灵敏度与稳健性",
            sections["robustness"],
            "## 9 优缺点",
            sections["limitations"],
            "## 10 结论",
            sections["conclusion"],
            "## 参考文献",
            sections["references"],
            "## 附录 用户原始思想（原文冻结）",
            sections["original_insight"],
        ]
    )


def write_markdown(run_dir: Path, markdown: str) -> dict[str, Any]:
    path = Path(run_dir) / "paper" / "candidate.md"
    write_text(path, markdown)
    return {"path": path.as_posix(), "sha256": sha256_file(path)}


def verified_b_result(pack, claim_id, value):
    """Consume an executed receipt bound to the current source files and scalar."""
    from .evidence_freshness import claim_verification_status
    if value is None or not pack or not pack.get("data_files"):
        return False
    traces = [row for row in pack.get("idea_argument_trace", [])
              if row.get("claim_id") == claim_id]
    return (len(traces) == 1 and traces[0].get("result") == value
            and claim_verification_status(pack, claim_id) == "VERIFIED")


def write_claim_ledger(run_dir: Path, numbers: dict[str, Any], insight: dict[str, Any], *, pack: dict | None = None) -> dict[str, Any]:
    from .project_pack import is_b_task_pack
    from ..paper_strategy.number_lint import source_number_ledger
    numeric_sources = {"numbers": numbers, "insight": insight, "pack": pack or {}}
    for name, relative in (("formal", "insight/formalization.json"),
                           ("literature", "literature/live-search.json"),
                           ("robustness", "experiments/robustness.json"),
                           ("generated", "experiments/experiment-plan.json")):
        source_path = Path(run_dir) / relative
        if source_path.is_file():
            source = __import__("json").loads(source_path.read_text(encoding="utf-8"))
            if name == "literature":
                source["records"] = [row for row in source.get("records", [])
                                     if row.get("verified") is True or row.get("status") == "VERIFIED"]
                source.pop("unverified", None)
            numeric_sources[name] = source
    numeric_ledger = source_number_ledger(numeric_sources)
    numeric_claims = numeric_ledger["claims"]
    def with_numeric_sources(claims):
        by_id = {claim["claim_id"]: claim for claim in claims}
        for numeric in numeric_claims:
            if numeric["claim_id"] in by_id:
                by_id[numeric["claim_id"]].setdefault("number_evidence", []).extend(numeric["number_evidence"])
            else:
                claims.append(numeric)
                by_id[numeric["claim_id"]] = numeric
        return claims

    if not is_b_task_pack(pack):
        from .fidelity import claim_verification_status, adoption_confirmed
        claims = [{"claim_id": t.get("claim_id") or t.get("paper_sentence_or_claim_id"),
                   "statement": t.get("claim"), "evidence": t.get("required_evidence", []),
                   "status": claim_verification_status(pack or {}, str(t.get("claim_id") or t.get("paper_sentence_or_claim_id"))),
                   "adoption_status": t.get("adoption_status", "NOT_EVALUATED"),
                   "author_confirmed": adoption_confirmed(t, pack=pack), "scope": t.get("failure_or_limit"),
                   "source": "inputs/project-pack.json"} for t in (pack or {}).get("idea_argument_trace", [])]
        payload = {"schema_version": 1, **numeric_ledger, "claims": with_numeric_sources(claims)}
        write_json(Path(run_dir) / "claims" / "claim-ledger.json", payload)
        return payload
    claims = [
        {
            "claim_id": "U-C01",
            "statement": insight.get("raw_user_insight"),
            "status": "USER_ORIGINATED",
            "confidence": "frozen-original",
            "source": "insight/original.txt",
            "evidence": ["RAW_USER_INSIGHT"],
            "paper_location": "附录 用户原始思想",
        },
        {
            "claim_id": "Q1-C04",
            "statement": f"Source-reported Q1 case count (independent verification required): {numbers.get('q1_cases')}",
            "status": "CERTIFIED" if verified_b_result(pack, "Q1-C04", numbers.get("q1_cases")) else "UNCERTIFIED" if numbers.get("q1_cases") is not None else "MISSING",
            "confidence": "file-hash",
            "source": "inputs/certified/Q1_VALIDATION_SUMMARY.json",
            "evidence": ["q1_validation"],
            "paper_location": "第6节",
        },
        {
            "claim_id": "Q3-C-OFFLINE",
            "statement": (
                "offline seed0 pooled seconds per source = "
                f"{numbers.get('q3_seed0_pooled_sec_per_source')}"
            ),
            "status": "CERTIFIED" if verified_b_result(pack, "Q3-C-OFFLINE", numbers.get("q3_seed0_pooled_sec_per_source")) else "UNCERTIFIED" if numbers.get("q3_seed0_pooled_sec_per_source") is not None else "MISSING",
            "confidence": "freeze.json evidence",
            "source": "inputs/certified/freeze.json",
            "evidence": ["q3_offline"],
            "paper_location": "摘要/第6节",
            "disclaimer": "practice/offline; not a formal contest score",
        },
        {
            "claim_id": "Q3-C-PRACTICE",
            "statement": f"practice pooled = {numbers.get('q3_practice_pooled')} s/source, n={numbers.get('q3_practice_n')}",
            "status": "UNCERTIFIED" if numbers.get("q3_practice_pooled") is not None else "MISSING",
            "confidence": "practice ledger",
            "source": "CLAIM_EVIDENCE_MATRIX Q3-C09",
            "evidence": ["q3_practice"],
            "paper_location": "第6节",
            "disclaimer": "sample size requires source evidence; not a population expectation",
        },
        {
            "claim_id": "P4-UNCERT",
            "statement": "Phase 4 agent-versus-frozen-policy deltas",
            "status": "UNCERTIFIED",
            "confidence": "experiment-only",
            "source": "inputs/uncertified/B_TASK_AGENT_PHASE4_AUDIT.json",
            "evidence": [],
            "paper_location": "不得进入主结果",
            "disclaimer": "must not be presented as contest performance",
        },
    ]
    payload = {"schema_version": 1, **numeric_ledger, "claims": with_numeric_sources(claims)}
    path = Path(run_dir) / "claims" / "claim-ledger.json"
    write_json(path, payload)
    return payload
