"""Pre-draft section obligations derived from existing claims, without new forms."""
from __future__ import annotations

from ..paper_strategy.result_status import INVALID_RESULTS

import json
import re
from .evidence_freshness import evidence_snapshot, fingerprint, rewrite_reviewed

PURPOSES = {
    "abstract": "研究问题、模型及有界结果", "problem": "对象、目标与约束",
    "analysis": "问题困难与相对基线的改变", "assumptions": "假设及适用范围",
    "symbols": "定义所用符号", "data": "数据来源及处理",
    "model": "变量、关系与约束", "derivation": "推导及成立前提",
    "solve": "实现步骤", "experiment_design": "命题与验证设计",
    "results": "已登记结果及可支持的结论", "figure_notes": "图表与主张绑定",
    "sensitivity": "已执行参数扰动", "robustness": "已执行场景扰动",
    "advantages": "已采用贡献", "limitations": "证据范围与失败条件",
    "improvements": "未完成工作", "conclusion": "限定范围内的结论",
    "policy_memo": "面向决策者的可执行量化建议",
    "references": "核验文献", "original_insight": "保留用户原话",
}
ADOPTED = {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}


def plan_sections(pack: dict) -> dict:
    rows = {sid: {"section_id": sid, "purpose": purpose, "claims": [], "equations": [], "evidence": [], "required_text": [], "forbidden_text": [], "claim_obligations": []} for sid, purpose in PURPOSES.items()}
    for trace in pack.get("idea_argument_trace", []):
        sid = trace.get("paper_section")
        adopted = trace.get("adoption_status", "NOT_EVALUATED") in ADOPTED
        claim = trace.get("claim")
        if adopted and sid in rows:
            row = rows[sid]
            row["claims"].append(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id"))
            row["evidence"].extend(trace.get("required_evidence") or [])
            if claim:
                row["claim_obligations"].append({"claim_id": trace.get("claim_id") or trace.get("paper_sentence_or_claim_id"), "text": claim})
            if trace.get("failure_or_limit"):
                rows["limitations"]["required_text"].append(trace["failure_or_limit"])
        elif not adopted and claim:
            for key in ("abstract", "advantages", "conclusion"):
                rows[key]["forbidden_text"].append(claim)
    for eq in pack.get("equations", []):
        rows["model"]["equations"].append(eq.get("id"))
    for link in pack.get("formula_implementation_trace", []):
        if link.get("paper_section") in rows:
            rows[link["paper_section"]]["equations"].append(link.get("equation_id"))
    from .project_pack import requirement_context
    context = requirement_context(pack)
    exploration = [{"claim_id": t.get("claim_id") or t.get("paper_sentence_or_claim_id"),
                    "source": t.get("source"), "original_text": t.get("original_text"),
                    "adoption_status": t.get("adoption_status", "NOT_EVALUATED"),
                    "materials": {k: t[k] for k in ("claim", "premises", "formalization", "derivation", "counterexample", "mechanism", "selection_reason", "validation_plan", "failure_or_limit") if t.get(k)},
                    "open_questions": [k for k in ("premises", "formalization", "validation_plan", "failure_or_limit") if not t.get(k)]}
                   for t in pack.get("idea_argument_trace", [])
                   if t.get("adoption_status", "NOT_EVALUATED") not in ADOPTED | {"TESTED_REJECTED", "NOT_ADOPTED"}]
    return {"schema_version": 1, "sections": list(rows.values()), "evidence_snapshot": evidence_snapshot(pack),
            **({"requirement_context": context} if context else {}),
            **({"exploration": exploration} if exploration else {}),
            "limits": "Claim identity and evidence are strict; only finite editorial transformations are deterministic. Other rewrites require semantic review."}


_TRANSITION_PREFIXES = (
    "针对上述问题，", "针对该问题，", "针对这一问题，", "在此基础上，", "具体而言，",
    "进一步地，", "实验结果表明，", "数值实验表明，", "计算结果表明，", "求解结果表明，",
    "综合上述分析，", "由此可见，", "结合模型求解，", "由模型求解可得，", "经独立核验，",
)


def _strip_transitions(text: str) -> str:
    changed = True
    while changed:
        changed = False
        for prefix in _TRANSITION_PREFIXES:
            if text.startswith(prefix):
                text = text[len(prefix):].lstrip()
                changed = True
    return text


def editorial_key(text: str) -> str:
    """Finite editorial equivalence, not fuzzy similarity or a semantic proof.

    Preserve signs, numbers, formulas, units, negation, quantifiers and domain.
    Do not strip generic punctuation: a minus sign or decimal point is content.
    """
    text = _strip_transitions(text.strip().rstrip("。"))
    lead_match = re.match(r"^(对于[^\s，,：:]+[，,]\s*)", text)
    if lead_match:
        lead = lead_match.group(1)
        body = _strip_transitions(text[lead_match.end():])
        if body.startswith(lead.strip()):
            body = _strip_transitions(body[len(lead.strip()):].lstrip())
        text = lead + body
    return (
        text.replace("算例的结果", "算例结果")
        .replace("计算结果为", "结果为")
        .replace("求解结果为", "结果为")
        .replace("结果等于", "结果为")
        .replace("结果是", "结果为")
        .replace("数值等于", "为")
        .replace("数值为", "为")
        .replace("取值为", "为")
        .replace("其值为", "为")
    )


def claim_units(trace: dict, sections: dict, pack: dict) -> list[dict]:
    from .evidence_freshness import claim_context
    cid = trace.get("claim_id") or trace.get("paper_sentence_or_claim_id")
    return [u for u in json.loads(sections.get("_content_provenance", "[]"))
            if cid and u.get("claim_id") == cid
            and u.get("claim_context_sha256") == fingerprint(claim_context(pack, str(cid)))
            and u.get("claim_text") and u.get("claim_text") in u.get("text", "")
            and u.get("text") in sections.get(u.get("section"), "")]


def claim_present(trace: dict, sections: dict, pack: dict) -> bool:
    sid, claim = trace.get("paper_section"), trace.get("claim")
    if not claim:
        return False
    text = sections.get(sid, "")
    if text.count(claim) > 1:
        return False
    if text.count(claim) == 1:
        return True  # Legacy exact-text adapter; source/strength checks still apply.
    units = [u for u in claim_units(trace, sections, pack) if u.get("section") == sid and u.get("claim_role", "claim") == "claim"]
    return len(units) == 1 and text.count(units[0]["text"]) == 1


def realization_findings(trace: dict, unit: dict, pack: dict | None = None) -> list[str]:
    """Detect known changes; unknown semantic changes remain review-blocking."""
    role = unit.get("claim_role")
    if role == "boundary":
        field = "failure_or_limit"
    elif role == "context":
        ptr_leaf = str(unit.get("pointer") or "").rsplit("/", 1)[-1]
        field = ptr_leaf if ptr_leaf in {"pain_point", "selection_reason"} else "claim"
    else:
        field = "claim"
    original, revised = str(trace.get(field) or ""), str(unit.get("claim_text") or "")
    if editorial_key(original) == editorial_key(revised) or (pack is not None and rewrite_reviewed(pack, trace, unit)):
        return []
    codes = ["SECTION_SEMANTIC_REVIEW_REQUIRED"]
    if re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", original) != re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", revised):
        codes.append("SECTION_NUMBER_CHANGED")
    if re.findall(r"[A-Za-z_][A-Za-z_0-9]*|[%℃°]", original) != re.findall(r"[A-Za-z_][A-Za-z_0-9]*|[%℃°]", revised):
        codes.append("SECTION_SYMBOL_UNIT_OR_OBJECT_CHANGED")
    risks = {"SECTION_COMPARISON_REVIEW": r"相比|相对|优于|低于|高于|比较|对照|基线",
             "SECTION_SCOPE_OR_QUANTIFIER_REVIEW": r"条件|前提|仅|当|在|所有|任意|普遍|场景|样本|算例",
             "SECTION_CAUSAL_REVIEW": r"导致|因果|引起|造成",
             "SECTION_SIGNIFICANCE_REVIEW": r"显著|统计",
             "SECTION_OPTIMALITY_REVIEW": r"最优|最佳|上界|下界"}
    for code, pattern in risks.items():
        if re.search(pattern, original + revised):
            codes.append(code)
    return codes


def check_sections(plan: dict, sections: dict, pack: dict) -> list[dict[str, str]]:
    findings = []
    def add(code, detail):
        findings.append({"code": code, "detail": detail})
    if plan != plan_sections(pack):
        add("SECTION_CONTRACT_STALE", "The pre-draft contract no longer matches current claims/evidence")
    for context in plan_sections(pack).get("requirement_context", []):
        if context["status"] != "SOURCE_LOCATED_NOT_VERIFIED":
            add("PROFESSIONAL_CONTEXT_UNRESOLVED", str(context["source_ref"]) + ":" + context["status"])
        # Source location is not evidence of industry validity or application correctness.
        for sid, prose in context["application"].items():
            if prose and prose not in sections.get(sid, ""):
                add("CONTEXT_APPLICATION_REVIEW_REQUIRED", sid + ":" + str(context["source_ref"]))
    for row in plan.get("sections", []):
        text = sections.get(row["section_id"], "")
        for obligation in row.get("claim_obligations", []):
            matches = [t for t in pack.get("idea_argument_trace", []) if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == obligation["claim_id"]]
            if len(matches) != 1 or not claim_present(matches[0], sections, pack):
                add("SECTION_OBLIGATION_MISSING", row["section_id"] + ":" + str(obligation["claim_id"]))
        for required in row.get("required_text", []):
            if editorial_key(required) not in editorial_key(text) and not any(
                    t.get("failure_or_limit") == required and u.get("claim_role") == "boundary"
                    and u.get("section") == row["section_id"] and not realization_findings(t, u, pack)
                    for t in pack.get("idea_argument_trace", []) for u in claim_units(t, sections, pack)):
                add("SECTION_OBLIGATION_MISSING", row["section_id"] + ":" + required)
        for forbidden in row.get("forbidden_text", []):
            if forbidden in text:
                add("SECTION_FORBIDDEN_CLAIM", row["section_id"] + ":" + forbidden)
        for eq in row.get("equations", []):
            if eq and eq not in text:
                add("SECTION_EQUATION_MISSING", row["section_id"] + ":" + eq)
    for eq in pack.get("equations", []):
        if eq.get("latex") and eq["latex"] not in sections.get("model", ""):
            add("SECTION_FORMULA_CHANGED_OR_MISSING", str(eq.get("id")))
    traces = {t.get("claim_id") or t.get("paper_sentence_or_claim_id"): t for t in pack.get("idea_argument_trace", [])}
    units = json.loads(sections.get("_content_provenance", "[]"))
    for unit in units:
        if not unit.get("claim_id"):
            continue
        trace = traces.get(unit["claim_id"])
        if not trace or unit not in claim_units(trace, sections, pack):
            add("SECTION_CLAIM_BINDING_INVALID", str(unit.get("claim_id")))
            continue
        if trace.get("adoption_status", "NOT_EVALUATED") not in ADOPTED and unit.get("section") in {"abstract", "advantages", "conclusion"}:
            add("SECTION_FORBIDDEN_CLAIM", str(unit["claim_id"]))
        for code in realization_findings(trace, unit, pack):
            add(code, str(unit["claim_id"]) + ":" + str(unit.get("section")))
    # A paraphrased unadopted conclusion must not bypass an exact forbidden-text
    # search. New unbound abstract/conclusion assertions require review, even
    # when they contain no suspicious keywords.
    reviewed_sections = {"abstract", "advantages", "conclusion", "limitations"} | {
        str(t.get("paper_section")) for t in traces.values() if t.get("claim")}
    for sid in sorted(reviewed_sections):
        remaining = sections.get(sid, "")
        for u in sorted(units, key=lambda u: len(u.get("text", "")), reverse=True):
            if u.get("section") == sid:
                remaining = remaining.replace(u.get("text", ""), "")
        # Legacy exact realizations are still allowed; surrounding assertions
        # do not inherit their evidence simply by containing the registered text.
        for trace in traces.values():
            if trace.get("paper_section") == sid and trace.get("claim"):
                remaining = remaining.replace(trace["claim"], "")
            if sid == "limitations" and trace.get("failure_or_limit"):
                remaining = remaining.replace(trace["failure_or_limit"], "")
        for literal in ("关键命题尚未完成对应审查。", "关键结果尚未核验，当前设计的效果待检验。", "尚未形成可回答题目的模型与结果。", "目前尚无经过验证的答案。", "尚需明确结论的适用条件。"):
            remaining = remaining.replace(literal, "")
        if sid == "model":
            from .equations import registry_from_pack
            for gap in registry_from_pack(pack).to_dict()["missing"]:
                label = {"symbols": "符号", "equations": "公式", "symbol": "符号"}.get(gap["item"], gap["item"])
                remaining = remaining.replace("草稿缺项：" + label + "，" + gap["detail"] + "。", "")
        if remaining.strip():
            add("SECTION_UNBOUND_ASSERTION_REVIEW_REQUIRED", sid)
    seen = {}
    for sid, text in sections.items():
        if sid.startswith("_") or sid in {"abstract", "conclusion", "original_insight"}:
            continue
        for para in text.split("\n\n"):
            unit = para.strip()
            if len(unit) >= 80:
                if unit in seen and seen[unit] != sid:
                    add("SECTION_REPEATED_PARAGRAPH", seen[unit] + ":" + sid)
                seen[unit] = sid
    return findings


def build_question_spine(pack: dict) -> list[dict]:
    """Build a per-question 5-step argument spine from source-bound pack records."""
    from .evidence_freshness import claim_verification_status, adoption_confirmed

    traces = list(pack.get("idea_argument_trace") or [])
    equations = {str(eq.get("id")): eq for eq in pack.get("equations") or [] if eq.get("id")}
    links = list(pack.get("formula_implementation_trace") or [])
    experiments = {str(r.get("experiment_id")): r for r in pack.get("experiment_records") or [] if r.get("experiment_id")}

    question_order: list[str] = []
    for trace in traces:
        qid = str(trace.get("question_id") or "GLOBAL")
        if qid not in question_order:
            question_order.append(qid)
    if not question_order and (equations or experiments):
        question_order.append("GLOBAL")

    spine: list[dict] = []
    for qid in question_order:
        q_traces = [t for t in traces if str(t.get("question_id") or "GLOBAL") == qid]
        claim_ids = {str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")) for t in q_traces if t.get("claim_id") or t.get("paper_sentence_or_claim_id")}
        eq_ids: list[str] = []
        for t in q_traces:
            for eid in t.get("equation_ids") or []:
                if str(eid) not in eq_ids:
                    eq_ids.append(str(eid))
        for link in links:
            if str(link.get("claim_id")) in claim_ids and str(link.get("equation_id")) not in eq_ids:
                eq_ids.append(str(link.get("equation_id")))
        if qid == "GLOBAL" and not eq_ids:
            eq_ids = list(equations.keys())

        exp_ids: list[str] = []
        for t in q_traces:
            for key in ("experiment_id", "ablation_id"):
                if t.get(key) and str(t[key]) not in exp_ids:
                    exp_ids.append(str(t[key]))
        for eid, exp in experiments.items():
            if (str(exp.get("question_id") or "") == qid or bool(claim_ids.intersection(exp.get("claim_ids") or []))) and eid not in exp_ids:
                exp_ids.append(eid)

        pain_points = [
            {"claim_id": t.get("claim_id") or t.get("paper_sentence_or_claim_id"),
             "pain_point": t.get("pain_point"),
             "selection_reason": t.get("selection_reason"),
             "formalization": t.get("formalization")}
            for t in q_traces
            if t.get("pain_point") or t.get("selection_reason") or t.get("formalization")
        ]
        bearing_eqs = [equations[eid] for eid in eq_ids if eid in equations]
        bound_exps = [experiments[eid] for eid in exp_ids if eid in experiments]

        verified_claims = []
        pending_or_rejected = []
        boundaries = []
        for t in q_traces:
            cid = str(t.get("claim_id") or t.get("paper_sentence_or_claim_id") or "")
            status = claim_verification_status(pack, cid) if cid else "NOT_EVALUATED"
            adopted = t.get("adoption_status", "NOT_EVALUATED") in ADOPTED
            confirmed = adoption_confirmed(t, pack=pack) if adopted else False
            entry = {
                "claim_id": cid,
                "claim": t.get("claim"),
                "adoption_status": t.get("adoption_status", "NOT_EVALUATED"),
                "verification_status": status,
                "author_confirmed": confirmed,
                "result": t.get("result"),
                "failure_or_limit": t.get("failure_or_limit"),
            }
            exp = experiments.get(str(t.get("experiment_id") or ""))
            theoretical = t.get("claim_mode") == "PROOF" and t.get("evidence_mode") == "ANALYTIC"
            exp_bound = True if theoretical else (
                exp is not None
                and exp.get("result") is not None
                and str(exp.get("status") or exp.get("verification_status") or "").strip().upper()
                not in INVALID_RESULTS
                and exp.get("result") == t.get("result")
            )
            if adopted and status == "VERIFIED" and confirmed and exp_bound:
                verified_claims.append(entry)
            else:
                pending_or_rejected.append(entry)
            if t.get("failure_or_limit"):
                boundaries.append({"claim_id": cid, "boundary": t.get("failure_or_limit")})

        missing: list[str] = []
        if not pain_points:
            missing.append("missing_pain_point_or_formalization")
        if not bearing_eqs:
            missing.append("missing_bearing_equation")
        if not bound_exps:
            missing.append("missing_baseline_or_experiment")
        if not verified_claims:
            missing.append("missing_verified_claim")
        if not boundaries:
            missing.append("missing_boundary")

        spine.append({
            "question_id": qid,
            "pain_points": pain_points,
            "bearing_equations": bearing_eqs,
            "experiments": bound_exps,
            "verified_claims": verified_claims,
            "pending_or_rejected_claims": pending_or_rejected,
            "boundaries": boundaries,
            "missing_obligations": missing,
            "narrative_guide": [
                "1. 问题重述与边界：交代本问研究对象、已知条件与输入边界；",
                "2. 难点与核心假设：说明简单方法为何不足，给出必要假设与符号；",
                "3. 承重模型与公式：给出核心变量、约束与公式物理含义，不堆砌未引用符号；",
                "4. 同口径对照与消融：先报简单基线，再报增量改进与硬约束核验结果；",
                "5. 定量答案与适用边界：明确给出本问数值答案，紧邻说明成立前提与失效边界。",
            ],
            "spine_steps": [
                {"step": "1_problem_and_boundary", "items": [t.get("claim") for t in q_traces if t.get("claim")]},
                {"step": "2_pain_point_and_assumptions", "items": pain_points},
                {"step": "3_bearing_equations", "items": bearing_eqs},
                {"step": "4_same_protocol_experiments", "items": bound_exps},
                {"step": "5_verified_answers_and_limits", "items": verified_claims, "boundaries": boundaries},
            ],
        })
    return spine
