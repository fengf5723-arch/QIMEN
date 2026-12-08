"""Internal Modeling closure loop. Candidates are not scientific certificates.

No task names, generated code, or user-question fallback for ordinary gaps.
The deterministic rules are deliberately bounded; unsupported formalization
remains a system capability gap, never an invented human decision.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Callable

ORIGINS = frozenset(('USER_ORIGINAL','USER_TRANSFERRED_PRINCIPLE','OFFICIAL_PROBLEM',
    'OFFICIAL_DATA','DATA_DERIVED','AI_FORMALIZATION','AI_SUPPLEMENT','LITERATURE_SUPPORTED',
    'USER_CHATGPT_FORMALIZATION'))
FIELDS = ('problem_core','system_boundary','entities','relations','observed','hidden',
    'controllable','exogenous','state','transition','constraints','objective','termination',
    'sufficient_condition','uncertainties','candidate_structures','simplest_baseline','innovation_opportunities')
GATES = {'STATE_CLEAR':'state','TRANSITION_CLEAR':'transition','CONTROL_CLEAR':'controllable',
    'OBJECTIVE_CLEAR':'objective','OBSERVATION_CLEAR':'observed','CONSTRAINTS_CLEAR':'constraints',
    'DIMENSIONS_CLEAR':'dimensions','TERMINATION_CLEAR':'termination','DATA_BINDING_CLEAR':'data_bindings'}
HUMAN_REASONS = frozenset(('CORE_MODEL_CHOICE','INSIGHT_CHANGE','UNRESOLVABLE_AMBIGUITY','EXPERIMENT_CONTRADICTION'))

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()

@dataclass(frozen=True)
class HumanSeed:
    raw: bytes
    origin: str
    sha256: str

    @classmethod
    def receive(cls, raw: bytes, origin: str, expected_hash: str | None = None):
        actual=hashlib.sha256(raw).hexdigest()
        if origin not in ('USER_ORIGINAL','USER_TRANSFERRED_PRINCIPLE') or not raw.strip():
            raise ValueError('INVALID_HUMAN_SEED')
        raw.decode('utf-8')
        if expected_hash is not None and actual!=expected_hash:raise ValueError('SEED_HASH_MISMATCH')
        return cls(raw,origin,actual)

def dimensions(text: str, units: dict[str, dict[str,int]]) -> dict[str,int]:
    """Small dimensional algebra; units are exponent dictionaries, not labels."""
    tree=ast.parse(text,mode='eval')
    if len(list(ast.walk(tree)))>128:raise ValueError('EXPRESSION_TOO_LARGE')
    def norm(x):return {k:v for k,v in x.items() if v}
    def walk(n):
        if isinstance(n,ast.Expression):return walk(n.body)
        if isinstance(n,ast.Name) and n.id in units:return norm(units[n.id])
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):return {} if n.value else None
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd)):return walk(n.operand)
        if isinstance(n,ast.BinOp):
            a,b=walk(n.left),walk(n.right)
            if isinstance(n.op,(ast.Add,ast.Sub)):
                if a is None:return b
                if b is None:return a
                if a!=b:raise ValueError('INCOMPATIBLE_UNITS')
                return a
            if isinstance(n.op,(ast.Mult,ast.Div)):
                a,b=a or {},b or {};sign=1 if isinstance(n.op,ast.Mult) else -1
                return norm({k:a.get(k,0)+sign*b.get(k,0) for k in a.keys()|b.keys()})
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in ('min','max') and not n.keywords and 1<=len(n.args)<=16:
            dims=[walk(x) for x in n.args];nz=[d for d in dims if d is not None]
            if nz and any(d!=nz[0] for d in nz):raise ValueError('INCOMPATIBLE_UNITS')
            return nz[0] if nz else None
        raise ValueError('UNSUPPORTED_DIMENSION_EXPRESSION')
    return walk(tree) or {}

def close_capacity(expression, units, expected, time_symbol):
    """Only repair the uniquely specified rate→count conversion, once."""
    if dimensions(expression,units)==expected:return expression,False
    if time_symbol not in units or units[time_symbol]!={'time':1}:raise ValueError('TIME_UNIT_REQUIRED')
    if time_symbol in {n.id for n in ast.walk(ast.parse(expression,mode='eval')) if isinstance(n,ast.Name)}:
        raise ValueError('INCOMPATIBLE_UNITS')
    repaired=f'({expression}) * {time_symbol}'
    if dimensions(repaired,units)!=expected:raise ValueError('INCOMPATIBLE_UNITS')
    return repaired,True

def contradictions(model):
    """Check typed declarations, not keywords; missing evidence stays missing."""
    problems=[]
    roles=model.get('roles',{})
    groups={k:set(v) for k,v in roles.items()}
    for a,b,code in [('state','observation','STATE_OBSERVATION_CONFLATION'),('control','exogenous','CONTROL_EXOGENOUS_CONFLATION'),('hidden','truth','LATENT_AS_TRUTH')]:
        if groups.get(a,set()) & groups.get(b,set()):problems.append(code)
    states=set(model.get('states',[]))
    if states-set(model.get('transitions',{})):problems.append('INCOMPLETE_TRANSITION')
    if states-set(model.get('initial',{})):problems.append('MISSING_INITIAL_STATE')
    if states-set(model.get('terminal_accounted',[])):problems.append('MISSING_TERMINAL_ACCOUNTING')
    seen=set()
    for flow in model.get('flows',[]):
        key=flow.get('physical_id')
        if not key:problems.append('FLOW_IDENTITY_REQUIRED')
        elif key in seen:problems.append('DUPLICATE_PHYSICAL_FLOW')
        seen.add(key)
        if flow.get('kind') not in ('internal','external_source','external_sink'):problems.append('INVALID_FLOW_ROLE')
    if model.get('index_sets') and len({tuple(x) for x in model['index_sets']})!=1:problems.append('INCOMPATIBLE_INDEX_SETS')
    for item in model.get('equations',[]):
        try:
            if dimensions(item['expression'],model['units'])!=item['unit']:problems.append('INCOMPATIBLE_UNITS')
        except (ValueError,SyntaxError,KeyError):problems.append('INCOMPATIBLE_UNITS')
    return sorted(set(problems))

def parameter_route(official=None, data=None, literature=None, sensitivity=None):
    for origin,value in [('OFFICIAL_DATA',official),('DATA_DERIVED',data),('LITERATURE_SUPPORTED',literature),('AI_FORMALIZATION',sensitivity)]:
        if value is not None:return {'origin':origin,'value':value,'status':'CANDIDATE_REQUIRES_VALIDATION','HUMAN_REQUIRED':False}
    return {'status':'MISSING_EVIDENCE','next':['OFFICIAL_DATA','DATA_DERIVED','LITERATURE','SENSITIVITY'],'HUMAN_REQUIRED':False}

def conservative_flow_closure(*, stock, external_sources, internal_delays, sinks,
                              capacity, units, dt, terminal_time):
    """Compile a grounded stock/flow partition, independent of application.

    Each physical flow has one identity. Duplicate roles are contradictions,
    not evidence that the compiler can guess which measurement was intended.
    terminal_time is an explicit sensitivity/calibration parameter, not a
    silently chosen coefficient. Generated expressions have dimensional proofs.
    """
    flows=external_sources+internal_delays+sinks
    identities=[x['physical_id'] for x in flows]
    if len(identities)!=len(set(identities)):raise ValueError('DUPLICATE_PHYSICAL_FLOW')
    names=[x['symbol'] for x in flows]
    if len(names)!=len(set(names)):raise ValueError('DUPLICATE_FLOW_SYMBOL')
    amount=units[stock]
    if any(units[x]!=amount for x in names):raise ValueError('INCOMPATIBLE_UNITS')
    if units[terminal_time]!={'time':1}:raise ValueError('TERMINAL_TIME_REQUIRED')
    cap,repaired=close_capacity(capacity,units,amount,dt)
    arrivals=' + '.join(x['symbol'] for x in external_sources+internal_delays) or '0'
    # External losses are part of available stock and must satisfy the declared
    # feasibility inequality; never clamp an impossible loss to hide imbalance.
    loss=' + '.join(x['symbol'] for x in sinks) or '0'
    available=f'({stock} + ({arrivals}) - ({loss}))'
    departure=f'min({available}, {cap})'
    transition=f'{available} - {departure}'
    if dimensions(transition,units)!=amount:raise ValueError('INCOMPATIBLE_UNITS')
    return {'arrival':arrivals,'departure':departure,'transition':transition,
            'constraints':[f'{available} >= 0'],
            'terminal_objective':f'{stock} * {terminal_time}',
            'capacity':cap,'capacity_repaired':repaired,'provenance':'AI_FORMALIZATION',
            'reason':'Disjoint physical-flow partition, stock conservation and dimensional algebra',
            'limitations':['Requires grounded flow identities and source placement',
                          'Terminal time is a sensitivity parameter, not observed travel time']}

def observation_allocation(observed_symbol, latent_symbols, units):
    """Observed total over a supplied partition; no claim of identifiable parts."""
    if not latent_symbols or len(set(latent_symbols))!=len(latent_symbols):raise ValueError('INVALID_PARTITION')
    if observed_symbol in latent_symbols:raise ValueError('LATENT_AS_TRUTH')
    expression=' + '.join(latent_symbols)
    if dimensions(expression,units)!=units[observed_symbol]:raise ValueError('INCOMPATIBLE_UNITS')
    return {'observed':observed_symbol,'prediction':expression,'provenance':'AI_FORMALIZATION',
            'identifiable_from_total_alone':len(latent_symbols)==1,
            'unresolved_dependencies':[] if len(latent_symbols)==1 else ['independent allocation evidence or validated regularization'],
            'reason':'Count over a disjoint exhaustive partition; one total does not identify several hidden components'}

class DerivationLoop:
    """Dependency-scoped 1–3 candidate loop with independently supplied checks.

    A provider is a host/internal callable, not a new agent. Evidence text must
    match its immutable source; this authenticates quotations, not entailment.
    A candidate is accepted only after the task's scientific checker passes.
    """
    def __init__(self, seed: HumanSeed, sources: dict[str,str], dependencies: dict[str,list[str]]):
        self.seed=seed;self.sources=copy.deepcopy(sources);self.dependencies=copy.deepcopy(dependencies)
        self.nodes={};self.events=[];self.human_interventions=[];self.pending_human=[]
        visiting=set();done=set()
        def visit(k):
            if k in visiting:raise ValueError('DERIVATION_CYCLE')
            if k in done:return
            visiting.add(k)
            for dep in self.dependencies.get(k,[]):
                if dep not in self.dependencies:raise ValueError('UNKNOWN_DEPENDENCY')
                visit(dep)
            visiting.remove(k);done.add(k)
        for k in self.dependencies:visit(k)

    def invalidate(self, changed: str):
        affected={changed}
        while True:
            new={k for k,v in self.dependencies.items() if affected.intersection(v)}-affected
            if not new:break
            affected|=new
        for k in affected:self.nodes.pop(k,None)
        self.events.append({'event':'INVALIDATE','nodes':sorted(affected)})
        return affected

    def _ground(self, candidate):
        if candidate.get('provenance') not in ('AI_FORMALIZATION','AI_SUPPLEMENT','DATA_DERIVED','LITERATURE_SUPPORTED'):
            return False
        for key in ('value','source','reason','dependency','units','alternative_considered','rejection_reason','confidence','unresolved_dependencies','evidence'):
            if key not in candidate:return False
        if not candidate['reason'] or not candidate['evidence'] or candidate['unresolved_dependencies']:return False
        if type(candidate['confidence']) not in (int,float) or not 0<=candidate['confidence']<=1:return False
        for e in candidate['evidence']:
            text=self.sources.get(e.get('source'))
            if text is None or e.get('source_hash')!=hashlib.sha256(text.encode()).hexdigest():return False
            if not e.get('quote') or e['quote'] not in text:return False
        return True

    def derive(self, node: str, propose: Callable, check: Callable, max_rounds=3):
        if node not in self.dependencies:raise ValueError('UNKNOWN_DERIVATION_NODE')
        if node in self.nodes:
            if self._ground(self.nodes[node]):return self.nodes[node]
            self.invalidate(node)
        deps=self.dependencies[node]
        if any(k not in self.nodes for k in deps):return None
        packet={'node':node,'seed_sha256':self.seed.sha256,'seed':self.seed.raw.decode('utf-8'),
                'dependencies':{k:copy.deepcopy(self.nodes[k]) for k in deps}}
        prior=set();stalls=0
        for turn in range(min(max_rounds,8)):
            candidates=propose(copy.deepcopy(packet))
            if not isinstance(candidates,list) or len(candidates)>3:raise ValueError('CANDIDATE_LIMIT')
            accepted=[];new=False
            for candidate in candidates:
                identity=digest(candidate);new|=identity not in prior;prior.add(identity)
                valid=self._ground(candidate) and candidate['dependency']==deps
                findings=check(copy.deepcopy(candidate)) if valid else ['GROUNDING_OR_DEPENDENCY_FAILED']
                self.events.append({'node':node,'round':turn,'candidate_hash':identity,'findings':findings})
                if not findings:accepted.append(candidate)
            if accepted:
                # Complexity only breaks ties with the same semantic signature.
                meanings={c.get('semantic_signature') for c in accepted}
                if len(meanings)>1 or None in meanings:
                    self.events.append({'node':node,'event':'UNRESOLVED_CANDIDATE_EQUIVALENCE'})
                    return None
                selected=min(accepted,key=lambda c:len(json.dumps(c['value'])))
                self.nodes[node]=copy.deepcopy(selected)
                return self.nodes[node]
            stalls=0 if new else stalls+1
            packet['missing_checks']=self.events[-3:]
            if stalls>=2:break
        self.events.append({'node':node,'event':'SYSTEM_DERIVATION_UNRESOLVED','HUMAN_REQUIRED':False})
        return None

    def human_required(self, reason, evidence, alternatives=()):
        if reason not in HUMAN_REASONS:raise ValueError('ORDINARY_GAP_IS_NOT_HUMAN_REQUIRED')
        if not evidence or not all(x in self.sources for x in evidence):raise ValueError('HUMAN_REASON_EVIDENCE_REQUIRED')
        if reason=='CORE_MODEL_CHOICE' and len(set(alternatives))<2:raise ValueError('MUTUALLY_EXCLUSIVE_CHOICES_REQUIRED')
        request={'HUMAN_REQUIRED':True,'reason':reason,'evidence':list(evidence),'alternatives':list(alternatives)}
        self.pending_human.append(request)
        return request

    def record_human_decision(self, request_index, response_source):
        if response_source not in self.sources:raise ValueError('HUMAN_RESPONSE_EVIDENCE_REQUIRED')
        request=self.pending_human.pop(request_index)
        self.human_interventions.append({**request,'response_source':response_source})

    def structure_card(self):
        fields={k:copy.deepcopy(self.nodes.get(k,{'value':None,'provenance':'AI_FORMALIZATION',
            'evidence':[],'confidence':0,'unresolved_dependencies':[k]})) for k in FIELDS}
        gates={gate:key in self.nodes for gate,key in GATES.items()}
        return {'kind':'QIMEN_INTERNAL_DERIVED_STATE','seed_sha256':self.seed.sha256,
            'fields':fields,'gates':gates,'STRUCTURE_READY':all(gates.values()),
            'HUMAN_REQUIRED':bool(self.pending_human),'HUMAN_INTERVENTION_COUNT':len(self.human_interventions),
            'scope':'Validated candidates only; an empty/missing field is never a scientific PASS.'}


def geometry_physics(document):
    """Explicit task scope; keywords never activate a scientific workflow."""
    return (document.get("problem_family") in {"geometry", "physics"}
            or document.get("problem_type") in {"huashucup-2026-a", "cumcm-2026-b"})


def check_derivation_steps(equations):
    """Check the existing equation records in dependency order, without proposing math.

    Supported rule: algebraic equivalence under declared symbol assumptions.
    Substitution is an additional falsification check, never a proof by sampling.
    """
    import math
    from ..reasoning.symbolic_verifier import verify_equivalence, verify_equation_solution
    from .execution import _names
    receipts = {}
    for row in equations:
        eid = row.get("id")
        if not isinstance(eid, str) or not eid or eid in receipts:
            raise ValueError("DERIVATION_ID_REQUIRED_OR_DUPLICATE")
        receipt = {"id": eid, "status": "BLOCKED"}
        receipts[eid] = receipt
        try:
            step = row["derivation"]
            required = ("premises", "domain", "input", "rule", "depends_on", "checks")
            if any(key not in step for key in required) or not step["premises"] or not step["domain"]:
                raise ValueError("DERIVATION_STEP_INCOMPLETE")
            if any(dep == eid or receipts.get(dep, {}).get("status") != "VERIFIED" for dep in step["depends_on"]):
                raise ValueError("DERIVATION_DEPENDENCY_BLOCKED")
            if not row.get("expression") or row.get("latex"):
                raise ValueError("ONE_EXPRESSION_SOURCE_REQUIRED")
            if step["rule"] != "algebraic_equivalence":
                raise ValueError("UNSUPPORTED_DERIVATION_RULE")
            if not isinstance(step["domain"], dict) or not set(row.get("symbols", [])) <= set(step["domain"]):
                raise ValueError("DERIVATION_DOMAIN_REQUIRED")
            names = _names(step["input"]) | _names(row["expression"])
            if not names <= set(step["domain"]) or not names <= set(row.get("symbols", [])):
                raise ValueError("DERIVATION_DOMAIN_REQUIRED")
            check = verify_equivalence(step["input"], row["expression"], assumptions=step["domain"])
            receipt["symbolic"] = check.to_dict()
            if check.status != "VERIFIED":
                raise ValueError("SYMBOLIC_STEP_NOT_VERIFIED:" + check.status)
            if not isinstance(step["checks"], list) or not step["checks"]:
                raise ValueError("BACK_SUBSTITUTION_REQUIRED")
            receipt["substitution_checks"] = []
            for values in step["checks"]:
                if not isinstance(values, dict) or any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
                    raise ValueError("INVALID_SUBSTITUTION")
                for name, flags in step["domain"].items():
                    flags = [flags] if isinstance(flags, str) else flags
                    value = values[name]
                    tests = {"real": True, "positive": value > 0, "negative": value < 0,
                             "nonzero": value != 0, "nonnegative": value >= 0,
                             "nonpositive": value <= 0, "integer": float(value).is_integer()}
                    if not flags or any(flag not in tests or not tests[flag] for flag in flags):
                        raise ValueError("SUBSTITUTION_OUTSIDE_DOMAIN")
                back = verify_equation_solution(["(" + step["input"] + ")-(" + row["expression"] + ")"],
                                                values, assumptions=step["domain"])
                receipt["substitution_checks"].append(back.to_dict())
                if back.status != "VERIFIED":
                    raise ValueError("BACK_SUBSTITUTION_FAILED:" + back.status)
            receipt.update(status="VERIFIED", scope="IDENTITY_UNDER_DECLARED_PREMISES", substitution="PASS")
        except (ValueError, KeyError, TypeError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
            receipt["reason"] = str(exc)
    return receipts


def strategy_boundary(document):
    """Return only the four requested discussion items at a genuine strategy fork."""
    if not geometry_physics(document):
        return {"status": "NOT_APPLICABLE"}
    equations = document.get("equations", [])
    checked = check_derivation_steps(equations)
    if not equations or any(row["status"] != "VERIFIED" for row in checked.values()):
        return {"status": "BLOCKED", "reason": "GEOMETRY_PHYSICS_DERIVATION_REQUIRED", "checks": checked}
    branch = (document.get("formalization") or {}).get("strategy_boundary")
    if not isinstance(branch, dict) or not isinstance(branch.get("free_decisions"), list):
        return {"status": "BLOCKED", "reason": "FREE_DECISIONS_NOT_DEFINED"}
    if not branch["free_decisions"]:
        return {"status": "READY", "policy": None}
    if not branch.get("baseline") or not branch.get("discriminating_experiment"):
        return {"status": "BLOCKED", "reason": "BASELINE_AND_EXPERIMENT_REQUIRED"}
    pause = {"已经推出的后果": [dict(expression=e["expression"], premises=e["derivation"]["premises"], domain=e["derivation"]["domain"]) for e in equations],
             "仍然自由的决策": branch["free_decisions"], "现有基线": branch["baseline"],
             "区分高低的实验": branch["discriminating_experiment"]}
    decision = branch.get("author_decision")
    if not decision:
        return {"status": "NEEDS_HUMAN", "pause": pause}
    raw = document.get("user_insight", "")
    def quoted_rule(quote, name, expression):
        import re
        compact = re.sub(r"\s+", "", quote)
        rule = re.escape(re.sub(r"\s+", "", expression))
        return re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?:=|改为)" + rule
                         + r"(?=$|[，。；,;])", compact) is not None
    # The explicit source quote must name the decision and its replacement rule.
    # This is a bounded source-binding check, not semantic authorship authentication.
    if (decision.get("origin") != "USER_ORIGINAL" or not decision.get("quote")
            or decision["quote"] not in raw or decision.get("decision") not in branch["free_decisions"]
            or not isinstance(decision.get("expression"), str) or not decision["expression"].strip()
            or not quoted_rule(decision["quote"], decision["decision"], decision["expression"])):
        return {"status": "NEEDS_HUMAN", "reason": "EXPLICIT_AUTHOR_STRATEGY_REQUIRED", "pause": pause}
    baseline = branch["baseline"]
    problem = document.get("problem_statement", "")
    if (not isinstance(baseline, dict) or not baseline.get("source_quote")
            or baseline["source_quote"] not in problem or not baseline.get("action")
            or not isinstance(baseline["action"], dict) or decision["decision"] not in baseline["action"]
            or any(not isinstance(rule, str) or not quoted_rule(baseline["source_quote"], name, rule)
                   for name, rule in baseline["action"].items())):
        return {"status": "BLOCKED", "reason": "PROBLEM_BOUND_BASELINE_REQUIRED"}
    policy = copy.deepcopy(baseline["action"])
    policy[decision["decision"]] = decision["expression"]
    return {"status": "READY", "policy": policy, "baseline_policy": baseline["action"]}
