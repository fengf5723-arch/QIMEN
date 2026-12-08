"""Build STRUCTURAL_MODEL.json: S, O, A, T, C, J, tau, Pi."""

from __future__ import annotations

import re
from typing import Any

from .classifier import classify_structural_innovation


def build_structural_model(
    problem: str,
    insight: str,
    *,
    classification: dict[str, Any] | None = None,
    spec: dict[str, Any] | None = None,
    domain: dict[str, Any] | None = None,
) -> dict[str, Any]:
    classification = classification or classify_structural_innovation(problem, insight)
    language = {
        "S": "state",
        "O": "observation",
        "A": "action",
        "T": "transition",
        "C": "constraint",
        "J": "objective",
        "tau": "termination",
        "Pi": "certificate",
    }
    if spec:
        required = (
            "objects",
            "state_variables",
            "observations",
            "actions",
            "transitions",
            "constraints",
            "objectives",
            "uncertainties",
            "termination_conditions",
            "certificates",
        )
        missing = [key for key in required if key not in spec]
        if missing:
            raise ValueError(f"STRUCTURAL_MODEL_SPEC_INCOMPLETE:{','.join(missing)}")
        payload = {
            "schema_version": 1,
            "language": language,
            **{key: spec[key] for key in required},
            "category": classification.get("category"),
            "feasible_first": True,
            "optimize_second": True,
            "layers": spec.get("layers")
            or ["guarantee", "efficiency", "adaptation", "optimization", "early_stop"],
            "user_insight_bound": True,
            "forced_generic_state": False,
        }
        for extra in ("notes", "not_forced_state"):
            if extra in spec:
                payload[extra] = spec[extra]
        return payload
    # Unknown domains are extracted before assigning S/O/A/T/C/J. The user's
    # general principle is not a source of physical rules or control authority.
    extraction = domain if domain is not None else extract_domain_structure(problem)
    grounding = ground_domain_structure(problem, extraction)
    return {
        "schema_version": 1, "language": language,
        "objects": extraction.get("entities", []),
        "state_variables": extraction.get("dynamic_quantities", []),
        "observations": extraction.get("observations", []),
        "actions": extraction.get("actions", []),
        "transitions": extraction.get("transitions", []),
        "constraints": extraction.get("constraints", []),
        "objectives": extraction.get("objectives", []),
        "uncertainties": extraction.get("uncertainties", []),
        "termination_conditions": extraction.get("termination", []),
        "certificates": [], "status": "NEEDS_FORMALIZATION",
        "executable": False, "category": classification.get("category"),
        "feasible_first": True, "optimize_second": True, "layers": [],
        "user_insight_bound": False, "forced_generic_state": True,
        "domain_structure": extraction, "grounding": grounding,
        "notes": "Source-grounded candidates are not a complete model. Missing dynamics must not be replaced by a search template.",
    }


def _span(problem: str, start: int, end: int) -> dict[str, Any]:
    return {"start": start, "end": end, "text": problem[start:end]}


def extract_domain_structure(problem: str) -> dict[str, Any]:
    """Conservative clause extraction; no domain dictionary chooses a model.

    These grammatical cues locate evidence for subsequent formalization, not
    semantic truth. In particular an observed change is never a control action.
    Unresolved transitions remain missing rather than invented conservation laws.
    """
    keys = ("entities", "relations", "dynamic_quantities", "actions", "events",
            "observations", "constraints", "objectives", "uncertainties", "transitions", "termination")
    out: dict[str, Any] = {key: [] for key in keys}
    cues = {
        "dynamic_quantities": r"变化|流量|需求|剩余|随时间|库存|排队|change|remaining|inventory|queue",
        "actions": r"(?:对.{1,80}进行.{0,12}(?:配置|分配|调度))|(?:决策者|控制者|管理者|operator|controller).{0,50}(?:选择|控制|分配|choose|allocate|control)",
        "events": r"到达|出现|消失|驶入|驶出|arrival|arrives|external|exogenous",
        "observations": r"记录|监控|拍摄|测量|观测|record|observed|measured",
        "constraints": r"必须|不得|至多|至少|保证|约束|限制|前提|must|at most|at least|subject to",
        "objectives": r"最大|最小|最少|最高|最低|maximi[sz]e|minimi[sz]e",
        "uncertainties": r"未知|不知道|估计|可能|不确定|unknown|uncertain|estimate",
        "termination": r"终止|结束条件|截止|terminate|horizon",
    }
    for match in re.finditer(r"[^。！？；;]+[。！？；;]?", problem):
        text = match.group()
        source = _span(problem, match.start(), match.end())
        normalized = re.sub(r"\s+", " ", text)
        for key, pattern in cues.items():
            if re.search(pattern, normalized, re.I):
                out[key].append({"id": f"{key}-{len(out[key])+1}", "name": normalized.strip(),
                    "source_span": source, "origin": "PROBLEM_GIVEN", "confidence": "CANDIDATE_ONLY",
                    "role": key, "verified": False, "downstream_use": [],
                    "formal_candidate": None})
        # Determiners and explicitly labelled objects identify noun phrase
        # candidates. No fixed list of traffic/search entities is inserted.
        for entity in re.finditer(r"(?:每个|所有|各个|两条|这些)([^，。；\n]{2,24}?)(?=的|上|可以|进行|包括|，)|(?:entity|object)\s*:\s*([A-Za-z_]\w*)", text, re.I):
            name = next(g for g in entity.groups() if g is not None)
            start = match.start()+entity.start(next(i for i,g in enumerate(entity.groups(),1) if g is not None))
            out['entities'].append({"id":f"entity-{len(out['entities'])+1}","name":name,
                "type_candidate":"UNRESOLVED", "source_span":_span(problem,start,start+len(name)),
                "role":"UNRESOLVED", "dynamic_static":"UNRESOLVED", "confidence":"CANDIDATE_ONLY",
                "origin":"PROBLEM_GIVEN", "downstream_use":[]})
        for relation in re.finditer(r"连接|流入|流出|通过|安装在|位于|包括|依赖|消耗|提供|connects to|flows to|depends on|consumes|served by", text, re.I):
            out['relations'].append({"id":f"relation-{len(out['relations'])+1}",
                "predicate_candidate":relation.group(),"source_span":source,"origin":"PROBLEM_GIVEN",
                "subject":None,"object":None,"confidence":"CANDIDATE_ONLY"})
    out.update(schema_version=1, status="PARTIAL", extraction_method="source_clause_candidates",
        missing_context=["entity/relation role disambiguation", "control-dependent transition law",
                         "legal initial state and control bounds", "computable objective with units"],
        limitations="Clause evidence is extracted automatically; complete semantic formalization is not certified.")
    return out


def ground_domain_structure(problem: str, domain: dict[str, Any]) -> dict[str, Any]:
    """Validate evidence spans and reject a claim of grounded placeholders."""
    issues: list[str] = []
    for key in ("entities", "dynamic_quantities", "actions", "transitions", "constraints", "objectives"):
        rows = domain.get(key, [])
        if not rows:
            issues.append("MISSING:"+key)
        for row in rows:
            span = row.get("source_span", {})
            a, b = span.get("start"), span.get("end")
            valid = (isinstance(a,int) and not isinstance(a,bool) and isinstance(b,int)
                     and 0 <= a < b <= len(problem) and problem[a:b] == span.get("text"))
            if not valid:
                issues.append("INVALID_SOURCE:"+str(row.get("id",key)))
            if row.get("origin") not in {"PROBLEM_GIVEN", "AI_FORMALIZATION", "AI_SUPPLEMENT", "LITERATURE_SUPPORTED"}:
                issues.append("INVALID_ORIGIN:"+str(row.get("id",key)))
            if not row.get("verified") or not row.get("formal_candidate"):
                issues.append("UNRESOLVED:"+str(row.get("id",key)))
    return {"schema_version":1,"status":"PASS" if not issues else "PARTIAL",
            "STRUCTURAL_MODEL_GROUNDED":not issues,"issues":issues,
            "scope":"Source binding and explicit formalization, not mathematical correctness certification"}


def capability_applicability(model: dict[str, Any]) -> dict[str, Any]:
    """Optional capabilities require source-bound semantics AND a model use.

    Keyword-derived candidates cannot supply this contract. A downstream use
    references an actual grounded model row, not an arbitrary label.
    """
    required = {
        "geometry":{"metric_geometry"}, "coverage":{"target_set","coverage_predicate"},
        "active_sensing":{"controllable_measurement","observation_update"},
        "certificate":{"verifiable_predicate"}, "VOI":{"controllable_measurement","decision_value","measurement_cost"},
        "path":{"controlled_motion","network_or_metric"},
        "scheduling":{"controllable_service","resource_conflict"},
        "simplification":{"equivalence_or_error_bound","reduced_representation"},
    }
    domain=model.get('domain_structure',{})
    rows=[row for key in ('entities','dynamic_quantities','actions','transitions','constraints','objectives') for row in domain.get(key,[])]
    ids={row['id'] for row in rows if row.get('id') and row.get('verified') and row.get('formal_candidate')}
    result={}
    for name, semantics in required.items():
        claims=domain.get('mechanisms',{}).get(name,{})
        grounded=model.get('grounding',{}).get('STRUCTURAL_MODEL_GROUNDED',False)
        uses=claims.get('downstream_use',[])
        ok=grounded and semantics <= set(claims.get('semantics',[])) and bool(uses) and set(uses) <= ids
        result[name]={'status':'APPLICABLE' if ok else ('CANDIDATE_ONLY' if claims else 'NOT_APPLICABLE'),
            'required_semantics':sorted(semantics),'downstream_use':uses,
            'reason':'Grounded semantic contract and model use' if ok else 'Missing grounded semantic contract or downstream use'}
    return result


def gate_optional(candidate: dict[str, Any], mechanism: str, model: dict[str, Any] | None,
                  product_keys: tuple[str, ...] = ()) -> dict[str, Any]:
    applicability = capability_applicability(model or {})[mechanism]
    applicable = applicability['status'] == 'APPLICABLE'
    result = dict(candidate)
    result['applicability'] = applicability
    result['status'] = 'APPLICABLE' if applicable else ('NOT_APPLICABLE' if model is not None else
        ('CANDIDATE_ONLY' if candidate.get('status') != 'NOT_APPLICABLE' else 'NOT_APPLICABLE'))
    result['execution_status'] = 'NOT_RUN'
    if not applicable:
        for key in product_keys:
            result['candidate_'+key] = result.get(key, [])
            result[key] = []
    return result
