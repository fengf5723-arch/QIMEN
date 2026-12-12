"""Problem-independent long-form writer.

Uses only pack fields: insight, facts, formalization, certified numbers,
equations, literature, robustness.  No contest-specific constants live here.
"""

from __future__ import annotations

from ..paper_strategy.result_status import INVALID_RESULTS

import re
from typing import Any

from .equations import EquationRegistry


ENGLISH_CONTESTS = frozenset({"apmcm", "mcm", "icm"})

ENGLISH_SECTION_TITLES: dict[str, str] = {
    "abstract": "Summary",
    "problem": "Introduction and Problem Restatement",
    "analysis": "Problem Analysis",
    "assumptions": "Assumptions and Justifications",
    "symbols": "Notations",
    "data": "Data Processing",
    "model": "Model Formulation and Solution",
    "derivation": "Mathematical Derivation",
    "solve": "Algorithm and Solution Procedure",
    "experiment_design": "Experimental Design",
    "results": "Results",
    "figure_notes": "Figures and Discussion",
    "sensitivity": "Sensitivity Analysis and Validation",
    "robustness": "Robustness Analysis",
    "advantages": "Strengths",
    "limitations": "Weaknesses and Limitations",
    "improvements": "Extensions and Improvements",
    "conclusion": "Conclusions",
    "policy_memo": "Policy Memo",
    "references": "References",
}

CHINESE_TO_ENGLISH_HEADINGS: dict[str, str] = {
    "摘要": "Summary",
    "关键词": "Keywords",
    "关键字": "Keywords",
    "目录": "Contents",
    "问题重述": "Introduction and Problem Restatement",
    "问题背景与重述": "Introduction and Problem Restatement",
    "问题分析": "Problem Analysis",
    "问题分析与模型假设": "Problem Analysis and Assumptions",
    "模型假设": "Assumptions and Justifications",
    "假设": "Assumptions and Justifications",
    "符号说明": "Notations",
    "符号": "Notations",
    "数据处理": "Data Processing",
    "数据预处理": "Data Preprocessing",
    "模型建立": "Model Formulation and Solution",
    "模型建立与求解": "Model Formulation and Solution",
    "模型的建立与求解": "Model Formulation and Solution",
    "数学推导": "Mathematical Derivation",
    "算法与求解流程": "Algorithm and Solution Procedure",
    "求解流程": "Algorithm and Solution Procedure",
    "求解": "Algorithm and Solution Procedure",
    "实验设计": "Experimental Design",
    "结果": "Results",
    "图表解释": "Figures and Discussion",
    "图表": "Figures and Discussion",
    "灵敏度分析": "Sensitivity Analysis and Validation",
    "灵敏度与稳健性": "Sensitivity Analysis and Validation",
    "稳健性分析": "Robustness Analysis",
    "模型评价": "Strengths, Weaknesses, and Extensions",
    "模型检验与评价": "Sensitivity Analysis and Model Evaluation",
    "模型优点": "Strengths",
    "模型局限": "Weaknesses and Limitations",
    "优缺点": "Strengths and Weaknesses",
    "改进方向": "Extensions and Improvements",
    "结论": "Conclusions",
    "参考文献": "References",
    "附录": "Appendices",
    "待补材料": "Pending Materials",
    "AI 工具使用声明": "AI Usage Declaration",
    "AI工具使用声明": "AI Usage Declaration",
    "人工智能工具使用声明": "AI Usage Declaration",
}


def is_english_mode(
    pack: dict[str, Any] | None = None,
    *,
    contest: str | None = None,
    language: str | None = None,
) -> bool:
    """Return True when the contest or explicit language selects English academic output."""
    lang = str(language if language is not None else (pack or {}).get("language") or "").strip().casefold()
    if lang in {"en", "en-us", "en-gb", "english"}:
        return True
    if lang in {"zh", "zh-cn", "zh-hans", "chinese"}:
        return False
    raw_contest = str(contest if contest is not None else (pack or {}).get("contest") or "").strip().casefold()
    if not raw_contest:
        return False
    tokens = set(re.sub(r"[^a-z]+", " ", raw_contest).split())
    return bool(tokens & ENGLISH_CONTESTS)


def translate_heading_to_english(heading: str) -> str:
    """Translate known Chinese boilerplate section headings into idiomatic English equivalents."""
    cleaned = heading.strip()
    if cleaned in CHINESE_TO_ENGLISH_HEADINGS:
        return CHINESE_TO_ENGLISH_HEADINGS[cleaned]
    if cleaned.startswith("附录"):
        rest = re.sub(r"^附录\s*[：:.\-\s]*", "", cleaned).strip()
        if not rest:
            return "Appendices"
        if "用户原始思想" in rest:
            return "Appendix: Original Author Insight (Frozen Verbatim)"
        if "代码" in rest or "程序" in rest:
            return "Appendix: Core Implementation Code"
        return f"Appendix: {rest}"
    if re.search(r"(?:AI|人工智能).*使用声明", cleaned, re.IGNORECASE):
        return "AI Usage Declaration"
    return cleaned


def _translate_equation_gap_detail(detail: str) -> str:
    parts = [p.strip() for p in re.split(r"[、;；]+", str(detail or "")) if p.strip()]
    exact = {
        "同名符号含义冲突": "conflicting definitions for the same symbol",
        "符号或定义缺失": "symbol or definition missing",
        "几何/物理推导记录缺失": "geometry/physics derivation record missing",
        "推导未通过": "derivation verification failed",
        "未登记公式": "no equations registered",
        "草稿不能据此视为模型完整": "draft cannot be treated as a complete model",
        "公式 ID": "equation ID missing",
        "公式正文": "equation body missing",
        "符号使用声明": "declared symbol list missing",
        "公式语法超出可核查范围": "equation syntax exceeds verifiable subset",
    }
    mapped: list[str] = []
    for part in parts:
        if part in exact:
            mapped.append(exact[part])
        elif part.startswith("未定义符号："):
            mapped.append("undefined symbols: " + part.split("：", 1)[1])
        elif part.startswith("公式中未声明的符号："):
            mapped.append("undeclared symbols in equation: " + part.split("：", 1)[1])
        else:
            mapped.append(part)
    return "; ".join(mapped)


def _eq_registry(pack: dict[str, Any]) -> EquationRegistry:
    from .equations import registry_from_pack
    return registry_from_pack(pack)


def _prose(value: Any, *, english: bool = False) -> str:
    """Render supplied material without serializing internal field names as prose."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        sep = "; " if english else "；"
        strip_chars = ".;" if english else "。；"
        return sep.join(filter(None, (_prose(v, english=english).rstrip(strip_chars) for v in value)))
    if isinstance(value, dict):
        if "value" in value:
            label = str(value.get("description") or value.get("text") or "")
            unit = str(value.get("unit") or "").strip()
            if english:
                unit_part = "" if not unit else (unit if unit.startswith(("%", "°", "/")) else " " + unit)
                quantity = (label + " is " if label else "") + str(value["value"]) + unit_part
                prefixes = (
                    ("scope", "scope: "),
                    ("sample", "sample: "),
                    ("sample_size", "sample size: "),
                    ("comparison", "comparator: "),
                    ("uncertainty", "uncertainty: "),
                    ("interval", "interval: "),
                    ("confidence_level", "confidence level: "),
                    ("source", "source: "),
                )
            else:
                quantity = label + ("为" if label else "") + str(value["value"]) + str(value.get("unit") or "")
                prefixes = (
                    ("scope", "适用范围："),
                    ("sample", "样本："),
                    ("sample_size", "样本量："),
                    ("comparison", "比较对象："),
                    ("uncertainty", "不确定性："),
                    ("interval", "区间："),
                    ("confidence_level", "置信水平："),
                    ("source", "来源："),
                )
            details = []
            for key, prefix in prefixes:
                if value.get(key) is not None:
                    details.append(prefix + _prose(value[key], english=english))
            if english:
                return quantity + (" (" + "; ".join(details) + ")" if details else "")
            return quantity + ("（" + "；".join(details) + "）" if details else "")
        if "symbol" in value:
            if english:
                return str(value["symbol"]) + " denotes " + str(value.get("meaning") or "(definition missing)")
            return str(value["symbol"]) + " 表示" + str(value.get("meaning") or "（定义缺失）")
        # Human descriptions are preferred; unknown records remain in provenance.
        parts = [value[k] for k in ("text", "description", "statement", "scope", "impact") if value.get(k)]
        if parts:
            return _prose(parts, english=english)
        sep, kv_sep = ("; ", ": ") if english else ("；", "：")
        return sep.join(str(k) + kv_sep + _prose(v, english=english) for k, v in value.items())
    return str(value)


def build_generic_longform(
    *, insight: dict[str, Any], formal: dict[str, Any], numbers: dict[str, Any],
    equations: EquationRegistry, literature: dict[str, Any] | None = None,
    robustness: dict[str, Any] | None = None, generated: dict[str, Any] | None = None,
    figures: list[dict[str, Any]] | None = None, pack: dict[str, Any] | None = None,
    language: str | None = None,
) -> dict[str, str]:
    """Compose the available argument, never invent the missing reasoning.

    Trace-linked sentences use current independent-check receipts. A receipt
    verifies only its Claim, not every formalization field or a universal proof.
    Source values, user originals and Claim context remain in the same sidecar.
    """
    import json
    from .evidence_freshness import ContentLedger, bounded_proposal, claim_verification_status, digest, adoption_confirmed
    from .evidence_freshness import claim_context, fingerprint, proof_reviewed, rewrite_reviewed
    from .section_contracts import plan_sections, ADOPTED

    pack = pack or {}
    english = is_english_mode(pack, language=language)
    end_punct = "." if english else "\u3002"
    end_tuple = (".", "!", "?", "$$", "\n") if english else ("\u3002", "\uff01", "\uff1f", "$$", "\n")

    from ..innovation_structure.derivation import geometry_physics
    if geometry_physics(pack):
        equations = _eq_registry(pack)
        if not equations.to_dict()["complete"]:
            raise ValueError("DERIVATION_BLOCKED_FROM_PAPER")
    thesis = pack.get("system") == "thesis"
    mathematical = thesis and pack.get("thesis_type") == "mathematics"
    original = str(insight.get("raw_user_insight") or pack.get("user_insight") or "")
    facts, form = pack.get("problem_facts") or {}, pack.get("formalization") or formal or {}
    roots = {"pack": pack, "insight": insight, "formal": formal, "numbers": numbers,
             "literature": literature or {}, "robustness": robustness or {}}
    ledger = ContentLedger(roots, original)
    from ..paper_strategy.abstract_factsheet import select_trace_abstract, check_abstract_against_fact_sheet
    abstract_selection = select_trace_abstract(pack)
    abstract_ids = set(abstract_selection["selected_claim_ids"])
    contract = plan_sections(pack)
    sections: dict[str, str] = {}
    form_root = "pack/formalization/" if pack.get("formalization") else "formal/"
    source = form.get("provenance") or "AI_FORMALIZATION"
    if source == "AGENT_FORMALIZED_USER_INSIGHT":
        source = "AI_FORMALIZATION"
    if source not in {"AI_FORMALIZATION", "AI_SUPPLEMENT", "USER_CHATGPT_FORMALIZATION"}:
        raise ValueError("FORMALIZATION_MUST_NOT_BECOME_USER_ORIGINAL")

    def add(sid, prefix, value, owner, pointer, *, proposal=False, text=None, trace=None, role="claim"):
        if sid == "abstract" and trace is not None:
            cid = trace.get("claim_id") or trace.get("paper_sentence_or_claim_id")
            if cid not in abstract_ids:
                return
        raw = (
            value
            if owner == "USER_ORIGINAL" and isinstance(value, str)
            else (_prose(value, english=True) if english else _prose(value))
        ) if text is None else text
        if not raw:
            return
        raw = bounded_proposal(raw) if proposal else raw
        rendered = prefix + raw
        if (
            owner != "USER_ORIGINAL"
            and not rendered.endswith(end_tuple)
            and not rendered.rstrip().endswith("|")
        ):
            rendered += end_punct
        ledger.add(sid, rendered, owner, pointer, value, exact_user_quote=owner == "USER_ORIGINAL")
        if trace is not None:
            cid = trace.get("claim_id") or trace.get("paper_sentence_or_claim_id")
            ledger.rows[-1].update(claim_id=cid, claim_text=raw, claim_role=role,
                claim_context_sha256=fingerprint(claim_context(pack, str(cid))))
        separator = "\n\n" if sid in {"model", "derivation", "solve", "symbols", "references", "original_insight"} else ""
        existing = sections.get(sid, "")
        joiner = " " if english and existing and not existing.endswith((" ", "\n")) and not rendered.startswith(("\n", " ")) else ""
        sections[sid] = existing + joiner + rendered + separator

    title = pack.get("title") or facts.get("title")
    tp = "pack/title" if pack.get("title") else "pack/problem_facts/title"
    add("abstract", "This study investigates " if english else "本文研究", title, "OFFICIAL_PROBLEM", tp)
    problem_fields = (
        (("objectives", "This study addresses " if thesis else "This problem requires "),
         ("objects", "The study objects are "),
         ("variables", "The quantities to be determined include "),
         ("constraints", "The model must satisfy "))
        if english
        else (("objectives", "本研究关注" if thesis else "本问要求"),
              ("objects", "研究对象为"),
              ("variables", "需要确定的量包括"),
              ("constraints", "模型须满足"))
    )
    for key, prefix in problem_fields:
        add("problem", prefix, facts.get(key), "OFFICIAL_PROBLEM", "pack/problem_facts/" + key)
    add("original_insight", "", original, "USER_ORIGINAL",
        "insight/raw_user_insight" if insight.get("raw_user_insight") else "pack/user_insight")

    # Reuse material provenance and the section contract; do not invent professional facts.
    for context in contract.get("requirement_context", []):
        record = context["requirement"]
        # Locate the original material, not the derived contract copy.
        def find_pointer(value, path):
            if value is record:
                return path
            children = enumerate(value) if isinstance(value, list) else value.items() if isinstance(value, dict) else []
            for key, child in children:
                found = find_pointer(child, path + "/" + str(key))
                if found:
                    return found
            return None
        pointer = find_pointer(facts, "pack/problem_facts")
        if not pointer:
            continue
        located = context["status"] == "SOURCE_LOCATED_NOT_VERIFIED"
        req_prefix = (
            ("Requirement from project materials: " if located else "Requirement pending source confirmation: ")
            if english
            else ("项目材料提出的要求：" if located else "来源待确认的要求：")
        )
        add("problem", req_prefix, record.get("text"), "AI_FORMALIZATION", pointer + "/text")
        for sid, prose in context["application"].items():
            app_prefix = (
                ("Proposed interpretation (pending verification): " if located else "Source unconfirmed; provisional interpretation retained: ")
                if english
                else ("据此拟作如下解释（尚需核验）：" if located else "来源待确认，暂保留如下解释：")
            )
            add(sid, app_prefix, prose, "AI_FORMALIZATION", pointer + "/application/" + sid, proposal=True)

    traces = [(i, t) for i, t in enumerate(pack.get("idea_argument_trace") or [])
              if t.get("adoption_status", "NOT_EVALUATED") in ADOPTED]
    for i, candidate in enumerate(pack.get("idea_argument_trace") or []):
        state = candidate.get("adoption_status", "NOT_EVALUATED")
        if state not in ADOPTED and candidate.get("claim"):
            origin = candidate.get("source", "AI_SUPPLEMENT")
            owner = origin if origin in {"USER_CHATGPT_FORMALIZATION", "AI_FORMALIZATION", "AI_SUPPLEMENT"} else "AI_SUPPLEMENT"
            if english:
                label = "Author candidate" if origin in {"USER_ORIGINAL", "USER_CHATGPT_FORMALIZATION"} else "AI suggestion"
            else:
                label = "作者候选" if origin in {"USER_ORIGINAL", "USER_CHATGPT_FORMALIZATION"} else "AI 建议"
            if origin == "USER_ORIGINAL":
                owner = "USER_ORIGINAL" if candidate["claim"] in original else "USER_CHATGPT_FORMALIZATION"
            rejected = state in {"TESTED_REJECTED", "NOT_ADOPTED"}
            if english:
                prefix = (
                    "Not adopted (retained for trade-off analysis): "
                    if rejected
                    else label + " (pending comparison, not adopted): "
                )
            else:
                prefix = ("未采用方案（用于说明取舍）：" if rejected else label + "（待比较，尚未采用）：")
            add("analysis", prefix, candidate["claim"], owner,
                f"pack/idea_argument_trace/{i}/claim", trace=candidate)
            if rejected:
                add("analysis", "Selection rationale: " if english else "取舍依据：", candidate.get("reason"),
                    "AI_FORMALIZATION", f"pack/idea_argument_trace/{i}/reason")
            else:
                # Keep development of an unadopted idea visible without promoting it.
                cand_fields = (
                    (("premises", "assumptions", "Candidate premises: "),
                     ("formalization", "model", "Candidate model: "),
                     ("derivation", "derivation", "Candidate derivation (pending verification): "),
                     ("mechanism", "analysis", "Candidate explanation: "),
                     ("counterexample", "limitations", "Candidate counterexample material (pending verification): "),
                     ("failure_or_limit", "limitations", "Candidate validity boundary: "),
                     ("selection_reason", "analysis", "Candidate comparison rationale: "))
                    if english
                    else (("premises", "assumptions", "候选成立所需前提："),
                          ("formalization", "model", "候选模型："),
                          ("derivation", "derivation", "候选推导（待核验）："),
                          ("mechanism", "analysis", "候选解释："),
                          ("counterexample", "limitations", "候选反例材料（待核验）："),
                          ("failure_or_limit", "limitations", "候选适用边界："),
                          ("selection_reason", "analysis", "候选比较依据："))
                )
                for key, sid, lead in cand_fields:
                    add(sid, lead, candidate.get(key), "AI_FORMALIZATION",
                        f"pack/idea_argument_trace/{i}/{key}", proposal=True)
                add("experiment_design", "Discriminating validation: " if english else "判别验证：",
                    candidate.get("validation_plan"), "AI_SUPPLEMENT",
                    f"pack/idea_argument_trace/{i}/validation_plan")
    # A global field matched to a Claim is rendered once, with that Claim's evidence.
    claims = {str(t.get("claim")) for t in pack.get("idea_argument_trace", []) if t.get("claim")}
    trace_material = {str(t.get(k)) for t in pack.get("idea_argument_trace", []) for k in ("formalization", "derivation", "mechanism") if t.get(k)}
    global_form_fields = (
        (("mathematical_translation", "model", "We formulate the following model: "),
         ("structural_claim", "analysis", "Proposed testable proposition: "),
         ("delta_from_baseline", "analysis", "Relative to the baseline, we introduce the following modification: "),
         ("mechanism", "derivation", "Proposed mechanistic explanation (pending verification): "),
         ("derivation", "derivation", "Derivation materials (conditions and conclusions pending verification): "),
         ("algorithm_steps", "solve", "The solution procedure executes in the following order: "),
         ("limitations", "limitations", "Model validity boundaries: "))
        if english
        else (("mathematical_translation", "model", "提出如下模型："),
              ("structural_claim", "analysis", "提出待检验命题："),
              ("delta_from_baseline", "analysis", "相对于基线，拟作如下改变："),
              ("mechanism", "derivation", "待检验的机制解释为："),
              ("derivation", "derivation", "推导材料如下，其成立条件与结论仍需核验："),
              ("algorithm_steps", "solve", "求解按以下顺序进行："),
              ("limitations", "limitations", "模型适用边界为："))
    )
    for key, sid, prefix in global_form_fields:
        if isinstance(form.get(key), str) and form[key] in trace_material:
            continue
        if key == "mathematical_translation" and any(t.get("formalization") for _, t in traces):
            continue
        if form.get(key) not in (None, "") and (not isinstance(form[key], str) or form[key] not in claims):
            if key == "derivation" and any(proof_reviewed(pack, str(t.get("claim_id"))) for _, t in traces if not t.get("derivation") or t.get("derivation") == form.get(key)):
                prefix = "Under the stated premises, " if english else "在列明的前提下，"
            add(sid, prefix, form.get(key), source, form_root + key, proposal=key not in {"limitations", "algorithm_steps"})
    detail_form_fields = (
        (("definitions", "symbols", ""),
         ("design_basis", "analysis", "Design basis: "),
         ("objective_function", "model", "Objective function: "),
         ("parameters", "model", "Model parameters and values: "),
         ("computational_convention", "solve", "Computational convention: "),
         ("implementation", "solve", "Implementation scheme: "))
        if english
        else (("definitions", "symbols", ""),
              ("design_basis", "analysis", "方案依据为"),
              ("objective_function", "model", "目标函数为"),
              ("parameters", "model", "参数与取值为"),
              ("computational_convention", "solve", "计算口径为"),
              ("implementation", "solve", "实现方案为"))
    )
    for key, sid, prefix in detail_form_fields:
        add(sid, prefix, form.get(key), source, form_root + key)
    rejected_claims = {t.get("claim") for t in pack.get("idea_argument_trace", []) if t.get("adoption_status") in {"TESTED_REJECTED", "NOT_ADOPTED"}}
    if form.get("mathematical_translation") not in rejected_claims:
        add("abstract", "Accordingly, " if english else "为此，", form.get("mathematical_translation"), source,
            form_root + "mathematical_translation", proposal=True)

    for i, trace in traces:
        base = f"pack/idea_argument_trace/{i}/"
        cid = str(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id"))
        sid = trace.get("paper_section") or "results"
        q = str(trace.get("question_id") or "")
        lead = (f"For {q}, " if english else f"对于{q}，") if q and not thesis else ""
        add("analysis", lead, trace.get("pain_point"), "AI_FORMALIZATION", base + "pain_point")
        add("analysis", "The selection rationale is " if english else "选择依据为",
            trace.get("selection_reason"), "AI_FORMALIZATION", base + "selection_reason")
        add("model", lead, trace.get("formalization"), "AI_FORMALIZATION", base + "formalization", proposal=True)
        status = claim_verification_status(pack, cid)
        empirical = next(
            (
                r
                for r in pack.get("experiment_records", [])
                if r.get("experiment_id") == trace.get("experiment_id")
                and r.get("result") is not None
                and str(r.get("status") or r.get("verification_status") or "").strip().upper()
                not in INVALID_RESULTS
                and r.get("result") == trace.get("result")
            ),
            None,
        )
        proof_ok = proof_reviewed(pack, cid)
        verified = status == "VERIFIED" and (empirical is not None or proof_ok) and adoption_confirmed(trace, pack=pack)
        prefix = "" if verified else ("Proposition pending verification: " if english else "待检验命题：")
        add(sid, lead + prefix, trace.get("claim"), "VERIFIED_EVIDENCE" if verified else "AI_FORMALIZATION", base + "claim", proposal=not verified, trace=trace)
        # Preserve the additional formalization source even when the same
        # proposition is emitted once through its Claim.
        for key in ("mathematical_translation", "structural_claim", "derivation"):
            if form.get(key) == trace.get("claim") and trace.get("claim"):
                rendered_claim = str(trace["claim"]) if verified else bounded_proposal(str(trace["claim"]))
                ledger.add(sid, rendered_claim, source, form_root + key, form[key])
        deriv_prefix = (
            ("Under the above premises, " if proof_ok else "Derivation pending verification: ")
            if english
            else ("在上述前提下，" if proof_ok else "待核验的推导为：")
        )
        add("derivation", deriv_prefix, trace.get("derivation"), "AI_FORMALIZATION", base + "derivation", proposal=True)
        add("analysis", "Explanatory hypothesis: " if english else "解释假设：",
            trace.get("mechanism"), "AI_FORMALIZATION", base + "mechanism", proposal=True)
        boundary = trace.get("failure_or_limit")
        if boundary and not any(u["section"] == "limitations" and u["text"].rstrip(end_punct) == str(boundary).rstrip(end_punct) for u in ledger.rows):
            add("limitations", "", boundary, "AI_FORMALIZATION", base + "failure_or_limit", trace=trace, role="boundary")
        # Keep the answer and its essential limit together; do not append all limitations.
        if verified:
            if cid in abstract_ids:
                add("abstract", "Prior analysis notes that " if english else "已有分析指出，",
                    trace.get("pain_point"), "AI_FORMALIZATION", base + "pain_point", trace=trace, role="context")
                add("abstract", "The adoption rationale is " if english else "采用依据为",
                    trace.get("selection_reason"), "AI_FORMALIZATION", base + "selection_reason", trace=trace, role="context")
            if cid in abstract_ids and not form.get("mathematical_translation"):
                add("abstract", "Accordingly, " if english else "为此，",
                    trace.get("formalization"), "AI_FORMALIZATION", base + "formalization", proposal=True)
            for dest in ("abstract", "results", "conclusion"):
                if dest != sid:
                    dest_lead = (
                        "In summary, "
                        if (english and dest == "conclusion" and not sections.get("conclusion"))
                        else ""
                    )
                    add(dest, dest_lead + lead + prefix, trace.get("claim"), "VERIFIED_EVIDENCE", base + "claim", trace=trace)
                if boundary and str(boundary).rstrip(end_punct) not in sections.get(dest, ""):
                    add(dest, "", boundary, "AI_FORMALIZATION", base + "failure_or_limit", trace=trace, role="boundary")
        else:
            if cid in abstract_ids:
                add("abstract", "We propose " if english else "提出",
                    trace.get("formalization"), "AI_FORMALIZATION", base + "formalization", proposal=True)
            add("conclusion", lead + ("The current candidate is: " if english else "目前提出的候选是："),
                trace.get("claim"), "AI_FORMALIZATION", base + "claim", proposal=True, trace=trace)
            add("conclusion", "", boundary, "AI_FORMALIZATION", base + "failure_or_limit", trace=trace, role="boundary")
        # Verification is described only when the records actually describe it.
        if empirical is not None:
            ei = pack["experiment_records"].index(empirical)
            emp_fields = (
                (("scope", "Validation scope: "), ("comparison", "Comparator setup: "), ("description", "Validation design: "))
                if english
                else (("scope", "验证范围为"), ("comparison", "对照设置为"), ("description", "验证设计为"))
            )
            for key, label in emp_fields:
                add("experiment_design", label, empirical.get(key), "EXPERIMENT_RESULT", f"pack/experiment_records/{ei}/{key}")

    assump_prefix = "The model adopts the following assumptions: " if english else "模型采用以下前提："
    for owner, value, pointer in (("OFFICIAL_PROBLEM", facts.get("assumptions"), "pack/problem_facts/assumptions"),
                                  (source, form.get("assumptions"), form_root + "assumptions")):
        rendered_val = (_prose(value, english=True) if english else _prose(value)) if value else ""
        if value and rendered_val.rstrip(end_punct) not in sections.get("assumptions", ""):
            add("assumptions", assump_prefix, value, owner, pointer)
    seen_symbols = set()
    for pointer, symbols in (("pack/symbols", pack.get("symbols") or []), (form_root + "symbols", form.get("symbols") or [])):
        for i, symbol in enumerate(symbols):
            name = symbol.get("symbol")
            if name not in seen_symbols:
                add("symbols", "", symbol, source, pointer + "/" + str(i))
                seen_symbols.add(name)
    registered = {r["id"]: r for r in equations.to_dict()["equations"]}
    for i, spec in enumerate(pack.get("equations") or []):
        eid = str(spec.get("id") or "")
        if eid in registered:
            text = (
                "$$" + str(registered[eid]["latex"]) + "$$\n\n(" + eid + ")"
                if english
                else "$$" + str(registered[eid]["latex"]) + "$$\n\n（" + eid + "）"
            )
            add("model", "", spec, source, f"pack/equations/{i}", text=text)
            equations.cite(eid, "model")
    for gap in equations.to_dict().get("missing", []):
        if english:
            label = {"symbols": "symbol", "equations": "equation", "symbol": "symbol"}.get(gap["item"], gap["item"])
            detail_en = _translate_equation_gap_detail(gap["detail"])
            sections["model"] = sections.get("model", "") + f"Draft gap: {label}, {detail_en}.\n\n"
        else:
            label = {"symbols": "符号", "equations": "公式", "symbol": "符号"}.get(gap["item"], gap["item"])
            sections["model"] = sections.get("model", "") + "草稿缺项：" + label + "，" + gap["detail"] + "。\n\n"
    # Raw result payloads are data, not Claim-authorized scientific assertions.
    not_run_statuses = INVALID_RESULTS
    if str(numbers.get("status") or numbers.get("verification_status") or "").strip().upper() not in not_run_statuses:
        for key, value in numbers.items():
            if key in {"title", "contest", "domain", "headline", "missing", "q2_scenarios", "status", "verification_status"}:
                continue
            if (
                isinstance(value, dict)
                and str(value.get("status") or value.get("verification_status") or "").strip().upper() in not_run_statuses
            ):
                continue
            add("data", (str(key) + ": ") if english else (str(key) + "为"), value, "EXPERIMENT_RESULT", "numbers/" + key)
    if not traces and form.get("mathematical_translation") not in rejected_claims:
        add("conclusion", "To address the above objectives, this study proposes " if english else "针对上述目标，本文提出",
            form.get("mathematical_translation"), source, form_root + "mathematical_translation", proposal=True)
    # Internal execution flags stay in experiments/robustness.json.
    if (robustness or {}).get("rows"):
        add("robustness", "", robustness["rows"], "EXPERIMENT_RESULT", "robustness/rows")
    if pack.get("include_ablation_table") is True and pack.get("experiment_records"):
        from .evidence_freshness import render_ablation_table
        ablation = render_ablation_table(pack)
        if ablation["rows"] and not ablation["protocol_warnings"]:
            add("results", "", pack["experiment_records"], "EXPERIMENT_RESULT",
                "pack/experiment_records", text="\n\n" + ablation["markdown"] + "\n\n")
    if isinstance(pack.get("residual_diagnosis_rows"), list) and pack["residual_diagnosis_rows"]:
        from .evidence_freshness import diagnose_baseline_dominance
        diag = diagnose_baseline_dominance(
            pack["residual_diagnosis_rows"],
            **(pack.get("residual_diagnosis_options") or {}),
        )
        add("results", "", pack["residual_diagnosis_rows"], "EXPERIMENT_RESULT",
            "pack/residual_diagnosis_rows", text="\n\n" + diag["markdown_report"] + "\n\n")
    for i, rec in enumerate((literature or {}).get("records") or []):
        if rec.get("verified") is True or rec.get("status") == "VERIFIED":
            sep = ", " if english else "，"
            text = sep.join(str(rec[k]) for k in ("authors", "title", "year", "doi") if rec.get(k))
            add("references", "", rec, "LITERATURE_SUPPORTED", f"literature/records/{i}", text=text)
    memo_spec = pack.get("policy_memo")
    if isinstance(memo_spec, str) and memo_spec.strip():
        add("policy_memo", "", memo_spec, "AI_FORMALIZATION", "pack/policy_memo", text=memo_spec.strip())
    elif isinstance(memo_spec, dict):
        memo_lines: list[str] = []
        for header_key, label in (("to", "To"), ("subject", "Subject"), ("date", "Date")):
            val = str(memo_spec.get(header_key) or "").strip()
            if val:
                memo_lines.append(f"{label}: {val}")
        body_parts: list[str] = []
        intro = str(memo_spec.get("intro") or "").strip()
        if intro:
            body_parts.append(intro)
        recs = memo_spec.get("recommendations")
        if isinstance(recs, list):
            body_parts.extend(str(item).strip() for item in recs if str(item).strip())
        elif isinstance(recs, str) and recs.strip():
            body_parts.append(recs.strip())
        body_text = str(memo_spec.get("body") or "").strip()
        if body_text:
            body_parts.append(body_text)
        chunks = []
        if memo_lines:
            chunks.append("\n".join(memo_lines))
        chunks.extend(body_parts)
        memo_rendered = "\n\n".join(chunks).strip()
        if memo_rendered:
            add("policy_memo", "", memo_spec, "AI_FORMALIZATION", "pack/policy_memo", text=memo_rendered)

    # Reorder only the abstract projection. Body sections and their provenance
    # stay in their original order; trace registration order is not priority.
    abstract_order = {cid: i for i, cid in enumerate(abstract_selection["selected_claim_ids"])}
    abstract_rows = [row for row in ledger.rows if row["section"] == "abstract"]
    abstract_rows.sort(key=lambda row: (abstract_order.get(row.get("claim_id"), -1),
        {"context": 0, "method": 1, "claim": 2, "boundary": 3}.get(row.get("claim_role"), 1)))
    if abstract_rows:
        sections["abstract"] = (" " if english else "").join(row["text"] for row in abstract_rows)

    # Consume explicitly reviewed realizations while keeping the original source pointer.
    for unit in ledger.rows:
        trace = next((t for t in pack.get("idea_argument_trace", [])
                      if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == unit.get("claim_id")), None)
        if not trace or unit.get("claim_role") not in {"claim", "boundary"}:
            continue
        if unit.get("claim_role") == "boundary":
            revised = (trace.get("boundary_realizations") or {}).get(unit["section"])
            if not revised and unit["section"] == "limitations" and trace.get("paper_section") != "limitations":
                revised = (trace.get("realizations") or {}).get("limitations")
        else:
            revised = (trace.get("realizations") or {}).get(unit["section"])
        if not revised:
            continue
        old_claim_text = unit["claim_text"]
        clean_revised = revised.rstrip(end_punct) if not old_claim_text.endswith(end_punct) else revised
        q = str(trace.get("question_id") or "")
        lead = (f"For {q}, " if english else f"对于{q}，") if q and not thesis else ""
        if lead and unit["text"].startswith(lead) and clean_revised.startswith(lead):
            clean_revised = clean_revised[len(lead):].lstrip()
        if not clean_revised or clean_revised == old_claim_text:
            continue
        proposal_unit = dict(unit, claim_text=clean_revised, text=unit["text"].replace(old_claim_text, clean_revised, 1))
        proposal_unit["text_sha256"] = digest(proposal_unit["text"])
        from .section_contracts import realization_findings
        if not realization_findings(trace, proposal_unit, pack):
            sections[unit["section"]] = sections[unit["section"]].replace(unit["text"], proposal_unit["text"], 1)
            unit.update(proposal_unit)
            for alias in ledger.rows:
                if alias is not unit and alias["section"] == unit["section"] and alias["text"] == old_claim_text:
                    alias["text"] = clean_revised
                    alias["text_sha256"] = digest(clean_revised)

    if english:
        gaps = {
            "abstract": "No model and verified results have been formed yet to answer the problem.",
            "problem": "Problem objects, objectives, or constraints have not yet been supplied.",
            "analysis": "Modeling challenges and selection rationale are not yet supplied.",
            "assumptions": "Model assumptions have not yet been specified.",
            "symbols": "Symbol definitions have not yet been supplied.",
            "model": "The mathematical model has not yet been formalized.",
            "derivation": "No independently verified derivation has been supplied.",
            "solve": "Solution procedure steps have not yet been supplied.",
            "experiment_design": "No discriminating validation design has been supplied.",
            "results": "No experimental results have been supplied; candidate effects remain unverified.",
            "limitations": "Validity conditions and scope boundaries remain to be specified.",
            "conclusion": "No verified conclusions are available yet.",
        }
        if mathematical:
            gaps.update(
                results="No formal propositions have completed corresponding review.",
                experiment_design="",
                solve="",
                model="Definitions, propositions, and premises have not yet been supplied.",
            )
    else:
        gaps = {"abstract": "尚未形成可回答题目的模型与结果。", "problem": "题目对象、目标或约束尚未提供。",
            "analysis": "尚缺建模困难与选择理由。", "assumptions": "尚未明确模型前提。",
            "symbols": "未提供符号定义。", "model": "模型尚未形式化。",
            "derivation": "未提供独立核验的推导。", "solve": "尚缺求解步骤。",
            "experiment_design": "尚缺区分候选解释的验证设计。", "results": "未提供实验结果，候选效果待检验。",
            "limitations": "尚需明确结论的适用条件。", "conclusion": "目前尚无经过验证的答案。"}
        if mathematical:
            gaps.update(results="尚无完成对应审查的正式命题。", experiment_design="", solve="", model="尚未提供定义、命题及其前提。")
    abstract_diagnostics = [gaps["abstract"]] if "abstract" not in sections else []
    for sid, text in gaps.items():
        sections.setdefault(sid, text)
    if not any(r["source"] == "VERIFIED_EVIDENCE" and r["section"] == "abstract" for r in ledger.rows):
        if english:
            diagnostic = (
                "Key propositions have not yet completed corresponding review."
                if mathematical
                else "Key results have not yet been verified; the effectiveness of the current design remains to be tested."
            )
            sections["abstract"] = (sections["abstract"].rstrip() + " " + diagnostic).strip()
        else:
            diagnostic = "关键命题尚未完成对应审查。" if mathematical else "关键结果尚未核验，当前设计的效果待检验。"
            sections["abstract"] += diagnostic
        abstract_diagnostics.append(diagnostic)
    # Preserve interfaces, but leave irrelevant chapters empty instead of padding them.
    for row in contract["sections"]:
        sections.setdefault(row["section_id"], "")
    sections.update(review_notes="", q2_table="", sens_table="")
    sections["abstract"] = sections["abstract"].replace("\n\n", "")
    sections["conclusion"] = sections["conclusion"].replace("\n\n", "")
    abstract_rows = [row for row in ledger.rows if row["section"] == "abstract"]
    from ..paper_strategy.abstract_factsheet import trace_abstract_fact_sheet
    abstract_sheet = trace_abstract_fact_sheet(abstract_rows, abstract_selection, abstract_diagnostics)
    abstract_review = check_abstract_against_fact_sheet(sections["abstract"], abstract_sheet)
    from ..paper_strategy.abstract_factsheet import lint_abstract_numbers
    from ..paper_strategy.number_lint import source_number_ledger
    abstract_review["number_lint"] = lint_abstract_numbers(sections["abstract"], source_number_ledger(roots))
    for item in abstract_review["number_lint"]["findings"]:
        if item["status"] == "UNTRACED_NUMBER":
            abstract_review["issues"].append({"code": "UNTRACED_NUMBER", "fact_id": None,
                                              "location": "abstract/number/" + str(item["offset"])})
            abstract_review["findings"].append("UNTRACED_NUMBER:" + item["token"])
    # Check coverage against independently selected current traces, not just
    # equality with whichever sentences the writer happened to emit.
    realized_ids = {row.get("claim_id") for row in abstract_rows
                    if row["source"] == "VERIFIED_EVIDENCE" and row.get("claim_role") == "claim"}
    for cid in sorted(abstract_ids - realized_ids):
        issue = {"code": "SELECTED_ANSWER_NOT_REALIZED", "fact_id": cid,
                 "location": "abstract/selection/" + cid}
        abstract_review["issues"].append(issue)
        abstract_review["findings"].append(": ".join(issue.values()))
    abstract_review["passed"] = not abstract_review["issues"]
    abstract_review["coverage_status"] = "CURRENT_SELECTED_TRACES_COMPARED"
    abstract_review["diagnostic_messages"] = abstract_diagnostics
    sections["_abstract_selection"] = json.dumps(abstract_selection, ensure_ascii=False)
    sections["_abstract_review"] = json.dumps(abstract_review, ensure_ascii=False)
    sections["_content_provenance"] = json.dumps(ledger.rows, ensure_ascii=False)
    sections["_section_contract"] = json.dumps(contract, ensure_ascii=False)
    if english:
        sections["_language"] = "en"
    return sections
