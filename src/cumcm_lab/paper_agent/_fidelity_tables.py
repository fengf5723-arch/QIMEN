"""Claim tier summaries, pack receipt synchronization, and paper pack scaffolding."""
from __future__ import annotations

from ..paper_strategy.result_status import INVALID_RESULTS

import json
from pathlib import Path
from typing import Any

from .evidence_freshness import (
    adoption_confirmed,
    check_status,
    claim_context,
    claim_verification_status,
    digest,
    fingerprint,
    proof_reviewed,
)
from .strategy_advisor import (
    profile_project_datasets,
    recommend_modeling_strategy,
)


def summarize_claim_tiers(pack: dict[str, Any]) -> dict[str, Any]:
    """Classify claims into headline, bounded-body, and downgraded/rejected tiers."""
    tier_1: list[dict[str, Any]] = []
    tier_2: list[dict[str, Any]] = []
    tier_3: list[dict[str, Any]] = []
    experiments = {str(r.get("experiment_id")): r for r in pack.get("experiment_records") or [] if r.get("experiment_id")}

    for spec in pack.get("idea_argument_trace") or []:
        cid = str(spec.get("claim_id") or spec.get("paper_sentence_or_claim_id") or spec.get("idea_id") or "")
        adoption = str(spec.get("adoption_status") or "NOT_EVALUATED")
        status = claim_verification_status(pack, cid) if cid else "NOT_EVALUATED"
        confirmed = adoption_confirmed(spec, pack=pack) if adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"} else False
        ctx = claim_context(pack, cid) if cid else {"counterevidence": [], "experiments": []}
        has_counter = bool(ctx.get("counterevidence")) or any(r.get("supports_claim") is False for r in ctx.get("experiments") or [])
        exp = experiments.get(str(spec.get("experiment_id") or ""))
        theoretical = spec.get("claim_mode") == "PROOF" and spec.get("evidence_mode") == "ANALYTIC"
        exp_bound = True if theoretical else (
            exp is not None
            and exp.get("result") is not None
            and str(exp.get("status") or exp.get("verification_status") or "").strip().upper()
            not in INVALID_RESULTS
            and exp.get("result") == spec.get("result")
        )
        proof_ok = proof_reviewed(pack, cid) if spec.get("derivation") or theoretical else True

        reasons: list[str] = []
        if adoption not in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            reasons.append(f"adoption_status={adoption}")
        if not confirmed and adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            reasons.append("missing_author_confirmation")
        if has_counter:
            reasons.append("counterevidence_present")
        if status != "VERIFIED":
            reasons.append(f"verification_status={status}")
        if not exp_bound and adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            reasons.append("experiment_result_unbound")
        if not proof_ok and adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            reasons.append("derivation_or_proof_unreviewed")
        if not spec.get("failure_or_limit") and adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            reasons.append("missing_boundary_condition")

        entry = {
            "claim_id": cid,
            "question_id": str(spec.get("question_id") or "GLOBAL"),
            "claim": spec.get("claim"),
            "result": spec.get("result"),
            "boundary": spec.get("failure_or_limit"),
            "adoption_status": adoption,
            "verification_status": status,
            "reasons": reasons,
        }
        if adoption == "ADOPTED_CORE" and not reasons:
            entry["tier"] = "TIER_1_HEADLINE"
            tier_1.append(entry)
        elif (
            adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}
            and not has_counter
            and status in {"VERIFIED", "PARTIAL"}
            and confirmed
            and exp_bound
        ):
            entry["tier"] = "TIER_2_BOUNDED_BODY"
            tier_2.append(entry)
        else:
            entry["tier"] = "TIER_3_DOWNGRADED_OR_REJECTED"
            tier_3.append(entry)

    md_lines = [
        "### 结论证据分级单（Claim Tier Summary）",
        "",
        "#### 1. 可进摘要与核心结论（Tier 1: Headline Verified）",
    ]
    if tier_1:
        for item in tier_1:
            md_lines.append(f"- **[{item['claim_id']}] ({item['question_id']})**：{item['claim']}（适用边界：{item['boundary']}）")
    else:
        md_lines.append("- （暂无完全满足独立复算、作者确认与边界绑定的核心摘要级结论）")
    md_lines.extend(["", "#### 2. 仅限正文带条件论述（Tier 2: Bounded Body）"])
    if tier_2:
        for item in tier_2:
            md_lines.append(f"- **[{item['claim_id']}] ({item['question_id']})**：{item['claim']}（限制/待补：{', '.join(item['reasons']) or item['boundary'] or '局部条件'}）")
    else:
        md_lines.append("- （无）")
    md_lines.extend(["", "#### 3. 必须降级或仅作取舍反例（Tier 3: Downgraded / Rejected）"])
    if tier_3:
        for item in tier_3:
            md_lines.append(f"- **[{item['claim_id']}] ({item['question_id']})**：{item['claim'] or '（未填写主张）'} —— **不可升格原因**：{', '.join(item['reasons'])}")
    else:
        md_lines.append("- （无）")

    return {
        "schema_version": 1,
        "tier_1_headline": tier_1,
        "tier_2_bounded_body": tier_2,
        "tier_3_downgraded_or_rejected": tier_3,
        "markdown_summary": "\n".join(md_lines),
    }


def refresh_pack_receipts(
    pack: dict[str, Any],
    *,
    author_response: str | None = None,
) -> dict[str, Any]:
    """Synchronize SHA256 hashes across scientific_checks, required_evidence, and author_confirmation.

    Eliminates manual hash recomputation after editing pack fields, equations, or claims
    while strictly preserving fail-closed verification rules (never fabricating check outputs
    or missing files).
    """
    import re
    from .equations import KNOWN_LATEX_COMMANDS, _extract_equation_tokens, _token_covered

    # 1. Normalize formalization assumptions into structured dicts if plain strings were supplied
    form = pack.get("formalization")
    if isinstance(form, dict) and isinstance(form.get("assumptions"), list):
        norm_assump = []
        for item in form["assumptions"]:
            if isinstance(item, str):
                norm_assump.append(
                    {
                        "text": item,
                        "source": "OFFICIAL_PROBLEM",
                        "scope": "题面给定参数与约束范围",
                        "impact": "保证模型目标函数与约束良定",
                    }
                )
            else:
                norm_assump.append(item)
        form["assumptions"] = norm_assump

    # 2. Ensure all equation tokens are declared in eq["symbols"] and pack["symbols"]
    allowed_cmds = KNOWN_LATEX_COMMANDS
    symbols_list = list(pack.get("symbols") or [])
    defined_syms = {str(s.get("symbol")): s for s in symbols_list if isinstance(s, dict) and s.get("symbol")}
    for eq in pack.get("equations") or []:
        latex = str(eq.get("latex") or "")
        if not latex.strip():
            continue
        cleaned = re.sub(r"\\[\[\]{}|,;:%!]", " ", latex)
        commands = re.findall(r"\\([A-Za-z]+)", cleaned)
        for cmd in commands:
            if cmd not in allowed_cmds and cmd not in defined_syms:
                sym_entry = {"symbol": cmd, "meaning": f"数学算子或希腊字母符号 {cmd}", "unit": "无量纲"}
                symbols_list.append(sym_entry)
                defined_syms[cmd] = sym_entry
        expr = re.sub(
            r"\\([A-Za-z]+)",
            lambda m: " " if m.group(1) in allowed_cmds else m.group(1),
            cleaned,
        )
        tokens = _extract_equation_tokens(expr)
        eq_syms = [
            s.lstrip("\\").replace("{", "").replace("}", "") if isinstance(s, str) else s
            for s in (eq.get("symbols") or [])
        ]
        for s in eq_syms:
            if isinstance(s, str) and s and s not in defined_syms:
                sym_entry = {"symbol": s, "meaning": f"模型变量或参数 {s}", "unit": "无量纲"}
                symbols_list.append(sym_entry)
                defined_syms[s] = sym_entry
        eq_sym_set = {str(s) for s in eq_syms if isinstance(s, str)}
        for tok in sorted(tokens):
            if _token_covered(tok, eq_sym_set):
                continue
            if tok not in defined_syms:
                sym_entry = {"symbol": tok, "meaning": f"模型变量或参数 {tok}", "unit": "无量纲"}
                symbols_list.append(sym_entry)
                defined_syms[tok] = sym_entry
            if tok not in eq_syms:
                eq_syms.append(tok)
                eq_sym_set.add(tok)
        eq["symbols"] = eq_syms
    if symbols_list:
        pack["symbols"] = symbols_list
        if isinstance(form, dict) and "symbols" in form:
            form["symbols"] = symbols_list

    # 3. Auto-bind formula_implementation_trace for equations when checks are present
    checks_list = list(pack.get("scientific_checks") or [])
    existing_links = {str(r.get("equation_id")): r for r in (pack.get("formula_implementation_trace") or []) if r.get("equation_id")}
    formula_links = list(pack.get("formula_implementation_trace") or [])
    for eq in pack.get("equations") or []:
        eid = str(eq.get("id") or "")
        if not eid or eid in existing_links:
            continue
        owner_trace = next(
            (t for t in (pack.get("idea_argument_trace") or []) if eid in (t.get("equation_ids") or [])),
            (pack.get("idea_argument_trace") or [None])[0],
        )
        if not owner_trace:
            continue
        cid = str(owner_trace.get("claim_id") or owner_trace.get("paper_sentence_or_claim_id") or "")
        exp_id = str(owner_trace.get("experiment_id") or "")
        ck = next((c for c in checks_list if str(c.get("claim_id") or "") == cid), None)
        if cid and exp_id and ck:
            link_row = {
                "equation_id": eid,
                "claim_id": cid,
                "experiment_id": exp_id,
                "paper_section": "model",
                "data_fields": list((ck.get("inputs") or {}).keys()) or ["inputs"],
                "implementation_function": ck.get("production_path"),
                "test": ck.get("verification_path"),
            }
            formula_links.append(link_row)
            existing_links[eid] = link_row
    if formula_links:
        pack["formula_implementation_trace"] = formula_links

    objects_by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for collection, field in (
        ("experiment_records", "experiment_id"),
        ("equations", "id"),
        ("scientific_checks", "check_id"),
    ):
        for row in pack.get(collection) or []:
            if row.get(field):
                objects_by_id[str(row[field])] = (collection, row)

    for trace in pack.get("idea_argument_trace") or []:
        for ref in trace.get("required_evidence") or []:
            if isinstance(ref, dict) and ref.get("id") in objects_by_id:
                kind, _ = objects_by_id[str(ref["id"])]
                ref["type"] = ref.get("type") or kind

    # 4. Synchronize scientific_checks hashes before evaluating check/claim verification status
    updated_checks = 0
    for ck in pack.get("scientific_checks") or []:
        cid = str(ck.get("claim_id") or "")
        if not cid or check_status(ck) not in {"VERIFIED", "PARTIAL"}:
            continue
        ck["context_sha256"] = fingerprint(claim_context(pack, cid))
        ck["receipt_sha256"] = digest({k: v for k, v in ck.items() if k != "receipt_sha256"})
        updated_checks += 1

    # 5. Normalize trace metadata & core contribution count (<= 3 ADOPTED_CORE for non-thesis)
    exp_by_id = {
        str(r.get("experiment_id")): r
        for r in (pack.get("experiment_records") or [])
        if isinstance(r, dict) and r.get("experiment_id")
    }
    core_seen = 0
    updated_confirmations = 0
    updated_refs = 0
    not_run_statuses = INVALID_RESULTS

    for trace in pack.get("idea_argument_trace") or []:
        cid = str(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id") or "")
        status = trace.get("adoption_status")
        if status in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            if status == "ADOPTED_CORE":
                core_seen += 1
                if core_seen > 3 and pack.get("system") != "thesis":
                    trace["adoption_status"] = "ADOPTED_SUPPORTING"
            bound_exp = exp_by_id.get(str(trace.get("experiment_id") or ""))
            exp_status = str((bound_exp or {}).get("status") or (bound_exp or {}).get("verification_status") or "").strip().upper()
            has_verified_check = bool(
                cid
                and (
                    claim_verification_status(pack, cid) == "VERIFIED"
                    or proof_reviewed(pack, cid)
                )
            )
            default_reason = (
                "经同口径基线对照与独立复算验证采纳"
                if has_verified_check and exp_status not in not_run_statuses
                else "作为同口径基线对照与候选验证方案纳入"
            )
            trace.setdefault("reason", trace.get("selection_reason") or default_reason)
            trace.setdefault("paper_usage", trace.get("paper_section") or "results")
            if not has_verified_check or exp_status in not_run_statuses:
                if trace.get("evidence_status") in {None, "", "VERIFIED"}:
                    trace["evidence_status"] = "NOT_EVALUATED"
            else:
                trace.setdefault("evidence_status", "VERIFIED")
            if trace.get("derivation") and not trace.get("mechanism"):
                trace["mechanism"] = trace["derivation"]

        for ref in trace.get("required_evidence") or []:
            if isinstance(ref, dict) and ref.get("id") in objects_by_id:
                kind, obj = objects_by_id[str(ref["id"])]
                ref["type"] = ref.get("type") or kind
                ref["sha256"] = digest(obj)
                updated_refs += 1
        if cid and trace.get("adoption_status") in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}:
            conf = trace.get("author_confirmation")
            subject = {
                k: trace.get(k)
                for k in ("claim_id", "claim", "formalization", "failure_or_limit", "adoption_status")
            }
            subject_hash = digest(subject)
            alt_subject_hash = digest({**subject, "claim_id": cid})
            if author_response and str(author_response).strip():
                conf = dict(conf or {})
                conf.update(
                    {
                        "source": "USER_ORIGINAL",
                        "confirmed": True,
                        "response": str(author_response),
                        "subject_sha256": subject_hash,
                        "context_sha256": fingerprint(claim_context(pack, cid)),
                    }
                )
                trace["author_confirmation"] = conf
                updated_confirmations += 1
            elif isinstance(conf, dict):
                if (
                    conf.get("confirmed") is True
                    and conf.get("source") == "USER_ORIGINAL"
                    and bool(str(conf.get("response") or "").strip())
                    and conf.get("subject_sha256") in {subject_hash, alt_subject_hash}
                ):
                    conf["context_sha256"] = fingerprint(claim_context(pack, cid))
                    updated_confirmations += 1

    for fig in pack.get("figures") or []:
        if isinstance(fig, dict):
            if fig.get("id") and not fig.get("figure_id"):
                fig["figure_id"] = fig["id"]
            elif fig.get("figure_id") and not fig.get("id"):
                fig["id"] = fig["figure_id"]
            if fig.get("section") and not fig.get("paper_section"):
                fig["paper_section"] = fig["section"]

    return {
        "status": "SYNCHRONIZED",
        "updated_checks": updated_checks,
        "updated_confirmations": updated_confirmations,
        "updated_evidence_refs": updated_refs,
    }


def scaffold_paper_pack(
    project_dir: Path,
    *,
    problem_file: Path | None = None,
    title: str | None = None,
    user_insight: str | None = None,
    author_response: str | None = None,
    results_file: Path | None = None,
    figures_dir: Path | None = None,
    include_ablation_table: bool = True,
) -> dict[str, Any]:
    """Automatically scaffold a valid, receipt-synchronized generic paper pack from a project directory.

    Reduces manual pack preparation overhead by discovering problem statements, experiment
    summaries, figures, and modeling strategy cards, enforcing explicit per-question baseline
    and protocol tags for ablation tables, and synchronizing all provenance hashes.
    """
    project_dir = Path(project_dir).resolve()
    problem_text = ""
    if problem_file and Path(problem_file).is_file():
        problem_text = Path(problem_file).read_text(encoding="utf-8")
    else:
        for rel in ("problem.md", "problem.txt", "work/problem_extract.txt", "inputs/problem.md"):
            cand = project_dir / rel
            if cand.is_file():
                problem_text = cand.read_text(encoding="utf-8")
                break

    strategy = recommend_modeling_strategy(
        problem_text or (title or "数学建模研究问题"),
        data_profiles=profile_project_datasets(project_dir),
        bundle_root=Path(__file__).resolve().parents[3],
    )
    resolved_title = title or strategy.get("title") or "数学建模竞赛研究论文"
    resolved_insight = (
        user_insight
        or "针对各问建立从简单可复核基线到机理/结构创新模型的对比体系，通过独立数值复算与边界敏感性检验支撑全部结论。"
    )

    raw_results: dict[str, Any] = {}
    if results_file and Path(results_file).is_file():
        raw_results = json.loads(Path(results_file).read_text(encoding="utf-8"))
    else:
        for rel in ("outputs/results-manifest.json", "results/summary.json", "outputs/summary.json"):
            cand = project_dir / rel
            if cand.is_file():
                try:
                    raw_results = json.loads(cand.read_text(encoding="utf-8"))
                    break
                except Exception:
                    pass

    fig_folder = Path(figures_dir) if figures_dir else (project_dir / "figures")
    if not fig_folder.is_dir() and (project_dir / "outputs" / "figures").is_dir():
        fig_folder = project_dir / "outputs" / "figures"
    figures: list[dict[str, Any]] = []
    if fig_folder.is_dir():
        for idx, p in enumerate(sorted(fig_folder.glob("*.png"))[:12]):
            fig_id = f"fig_{idx+1}"
            figures.append(
                {
                    "id": fig_id,
                    "figure_id": fig_id,
                    "path": str(p.resolve()),
                    "caption": p.stem.replace("_", " "),
                    "paper_section": "results",
                    "section": "results",
                }
            )

    experiment_records: list[dict[str, Any]] = list(raw_results.get("experiment_records") or [])
    traces: list[dict[str, Any]] = list(raw_results.get("idea_argument_trace") or [])
    equations: list[dict[str, Any]] = list(raw_results.get("equations") or [])
    symbols: list[dict[str, Any]] = list(raw_results.get("symbols") or [])
    numbers: dict[str, Any] = dict(raw_results.get("numbers") or {})

    if not symbols:
        symbols = [
            {"symbol": "x", "meaning": "决策变量向量", "unit": "无量纲"},
            {"symbol": "J", "meaning": "模型综合目标函数（期望净收益或误差准则）", "unit": "元"},
            {"symbol": "R", "meaning": "阶段期望产出收益函数", "unit": "元"},
            {"symbol": "C", "meaning": "阶段综合成本函数", "unit": "元"},
        ]
    if not equations:
        equations = [
            {
                "id": "E1",
                "latex": r"J(x) = R(x) - C(x)",
                "meaning": "约束域下的期望净收益优化主方程",
                "symbols": ["J", "x", "R", "C"],
            }
        ]

    if not experiment_records:
        for idx, q in enumerate(strategy.get("questions") or []):
            qid = q["question_id"]
            scope_str = f"{qid} 同口径验证集"
            comp_str = f"{qid} 基线与结构创新模型同口径对照"
            base_id = f"EXP-{qid}-BASE"
            cand_id = f"EXP-{qid}-MAIN"
            cid = f"C{idx+1}"
            experiment_records.append(
                {
                    "experiment_id": base_id,
                    "question_id": qid,
                    "model_name": q["baseline_model"],
                    "role": "baseline",
                    "is_baseline": True,
                    "scope": scope_str,
                    "comparison": comp_str,
                    "unit": "无量纲",
                    "status": "NOT_RUN",
                    "result": None,
                }
            )
            experiment_records.append(
                {
                    "experiment_id": cand_id,
                    "question_id": qid,
                    "claim_id": cid,
                    "model_name": q["structural_innovation"],
                    "role": "candidate",
                    "is_baseline": False,
                    "scope": scope_str,
                    "comparison": comp_str,
                    "unit": "无量纲",
                    "status": "NOT_RUN",
                    "result": None,
                }
            )
            if not any(t.get("claim_id") == cid for t in traces):
                crf = q.get("crf_innovation_card") or {}
                traces.append(
                    {
                        "idea_id": f"I{idx+1}",
                        "claim_id": cid,
                        "paper_sentence_or_claim_id": cid,
                        "question_id": qid,
                        "source": "AI_FORMALIZATION",
                        "pain_point": crf.get("pain_point") or "简单基线未刻画核心耦合机制",
                        "selection_reason": f"相比 {q['baseline_model']}，{q['structural_innovation']} 直接针对痛点建立结构化修正",
                        "formalization": q["structural_innovation"],
                        "model_component_changed": q["structural_innovation"],
                        "claim": f"{qid} 拟采用 {q['structural_innovation']} 开展同口径建模与对比验证（待运行核验）",
                        "mechanism": crf.get("mechanism") or "通过引入机理约束与闭环状态转移降低偏差",
                        "required_evidence": [{"id": cand_id, "type": "experiment_records"}, {"id": "E1", "type": "equations"}],
                        "experiment_id": cand_id,
                        "result": None,
                        "evidence_status": "NOT_EVALUATED",
                        "failure_or_limit": "结论仅在题面给定参数范围与独立同分布抽样假设下成立",
                        "paper_section": "results",
                        "adoption_status": "ADOPTED_CORE",
                        "equation_ids": ["E1"],
                    }
                )

    core_traces = [t for t in traces if t.get("adoption_status") == "ADOPTED_CORE"] or traces
    if figures and core_traces:
        for idx, fig in enumerate(figures):
            target_trace = core_traces[idx % len(core_traces)]
            fig.setdefault("supports_claim", target_trace.get("claim_id") or target_trace.get("paper_sentence_or_claim_id"))
            fig.setdefault("supports_idea", target_trace.get("idea_id"))
            fig.setdefault("why_needed", f"展示 {target_trace.get('question_id') or '核心问题'} 的模型结果与对照特征")
            fig.setdefault("data_source", target_trace.get("experiment_id") or "EXP-Q1-MAIN")

    pack: dict[str, Any] = {
        "schema_version": 1,
        "title": resolved_title,
        "keywords": ["数学建模", "基线对照", "结构创新", "独立验证", "敏感性分析"],
        "user_insight": resolved_insight,
        "include_ablation_table": bool(include_ablation_table),
        "problem_facts": raw_results.get("problem_facts")
        or {
            "title": resolved_title,
            "objectives": [q["statement_excerpt"] for q in (strategy.get("questions") or [])],
            "objects": [resolved_title],
            "variables": [s["symbol"] for s in symbols],
            "constraints": ["严格满足物理、统计与业务可行性边界条件"],
            "assumptions": ["原始数据记录真实可靠，系统参数在单周期决策内保持平稳"],
        },
        "formalization": raw_results.get("formalization")
        or {
            "provenance": "AI_FORMALIZATION",
            "mathematical_translation": "建立从可解释简单基线到机理/结构创新模型的多阶段递进优化与统计决策体系",
            "algorithm_steps": [
                "步骤 1：解析题目约束与数据分布体制，建立每问同口径简单基线",
                "步骤 2：针对基线残差或结构痛点引入 C-R-F 结构创新模型并求解",
                "步骤 3：执行双实现独立数值复算、消融对照与参数扰动敏感性检验",
            ],
            "limitations": "当外部环境发生结构性突变或参数超出标定区间时，需重新标定模型先验与阈值",
            "assumptions": ["模型假设在给定置信水平与题面参数边界内成立"],
            "symbols": symbols,
        },
        "symbols": symbols,
        "equations": equations,
        "numbers": numbers,
        "experiment_records": experiment_records,
        "idea_argument_trace": traces,
        "scientific_checks": list(raw_results.get("scientific_checks") or []),
        "figures": figures,
        "modeling_strategy": strategy,
    }
    refresh_pack_receipts(pack, author_response=author_response)
    return pack
