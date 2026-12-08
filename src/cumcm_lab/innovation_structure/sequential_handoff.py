"""Versioned external serialization, quantized measurements and sequential binding.

No solver or domain policy lives here. Callers supply trusted runtime callbacks;
external documents never import or execute Python. Certificates remain the
responsibility of the bound scientific implementation and independent verifier.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Protocol
from jsonschema import Draft202012Validator
from ..runtime.resources import bundle_resource


def canonical_json(value: Any) -> str:
    def check(x, depth=0):
        if depth > 80: raise ValueError('HANDOFF_NESTING_LIMIT')
        if x is None or type(x) in (str, bool, int): return
        if type(x) is float:
            if not math.isfinite(x): raise ValueError('NONFINITE_VALUE')
            return
        if type(x) is list:
            for v in x: check(v, depth+1)
            return
        if type(x) is dict:
            for k,v in x.items():
                if type(k) is not str: raise ValueError('NONSTRING_KEY')
                check(v, depth+1)
            return
        raise ValueError('NOT_JSON_VALUE')
    check(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def load_external(path: Path) -> dict:
    path=Path(path)
    if path.stat().st_size > 8_000_000: raise ValueError('HANDOFF_TOO_LARGE')
    text=path.read_text(encoding='utf-8-sig')
    def pairs(rows):
        result={}
        for key,value in rows:
            if key in result: raise ValueError('DUPLICATE_JSON_KEY:'+str(key))
            result[key]=value
        return result
    def invalid(value): raise ValueError('INVALID_JSON_NUMBER:'+value)
    if path.suffix.lower() in ('.yaml','.yml'):
        import yaml
        class StrictLoader(yaml.SafeLoader):
            pass
        def mapping(loader,node):
            rows=[]
            for key,value in node.value:
                k=loader.construct_object(key,deep=True)
                if type(k) is not str: raise ValueError('NONSTRING_KEY')
                rows.append((k,loader.construct_object(value,deep=True)))
            return pairs(rows)
        StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,mapping)
        if any(isinstance(token,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken)) for token in yaml.scan(text)):
            raise ValueError('YAML_ALIASES_UNSUPPORTED')
        try: result=yaml.load(text,Loader=StrictLoader)
        except yaml.YAMLError as exc: raise ValueError('MALFORMED_YAML:'+str(exc)) from exc
    else:
        result=json.loads(text,object_pairs_hook=pairs,parse_constant=invalid)
    if type(result) is not dict: raise ValueError('HANDOFF_OBJECT_REQUIRED')
    return json.loads(canonical_json(result))


def circular_error(reported: float, truth: float, period: float=360.) -> float:
    if not all(math.isfinite(v) for v in (reported,truth,period)) or period<=0:
        raise ValueError('INVALID_CIRCULAR_MEASUREMENT')
    return abs((reported-truth+period/2)%period-period/2)


def reported_bound(physical_error: float, quantization_step: float, *, rounding: str='nearest') -> float:
    if rounding!='nearest' or not all(math.isfinite(x) and x>=0 for x in (physical_error,quantization_step)):
        raise ValueError('INVALID_QUANTIZATION')
    return physical_error+quantization_step/2


def measurement_contains(reported: float, truth: float, adapter: dict) -> bool:
    bound=reported_bound(adapter['physical_error'],adapter['quantization_step'],rounding=adapter['rounding'])
    return circular_error(reported,truth,adapter['period']) <= bound+1e-10


def validate_action(action: dict, constraints: list[dict]) -> None:
    """Fail closed before execution, for root and primitive actions alike."""
    canonical_json(action)
    for rule in constraints:
        field=rule['field']
        if field not in action: raise ValueError('ACTION_FIELD_MISSING:'+field)
        value=action[field]
        if rule['kind']=='enum':
            if value not in rule['values']: raise ValueError('ACTION_ENUM:'+field)
        elif rule['kind']=='ball':
            centre=rule['center'];radius=rule['radius']
            if not isinstance(value,(list,tuple)) or len(value)!=len(centre): raise ValueError('ACTION_DIMENSION:'+field)
            if any(type(x) not in (float,int) or not math.isfinite(x) for x in value): raise ValueError('ACTION_NONFINITE:'+field)
            if math.dist(value,centre)>radius: raise ValueError('ACTION_DOMAIN:'+field)
        elif rule['kind']=='interval':
            if type(value) not in (int,float) or not math.isfinite(value) or not rule['lower']<=value<=rule['upper']:
                raise ValueError('ACTION_INTERVAL:'+field)
        else: raise ValueError('UNKNOWN_ACTION_CONSTRAINT')


def _binding_path(project: Path, row: dict) -> Path:
    root=Path(project).resolve();p=(root/row['path']).resolve()
    if not p.is_relative_to(root): raise ValueError('DATA_PATH_OUTSIDE_PROJECT')
    if not p.is_file(): raise ValueError('BINDING_FILE_MISSING:'+row['path'])
    if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']: raise ValueError('BINDING_HASH_MISMATCH:'+row['id'])
    return p


def validate_sequential(payload: Any, *, project: Path) -> dict:
    report={'HANDOFF_READY':False,'HANDOFF_VALIDATION':'FAIL','errors':[], 'warnings':[], 'authorized_stages':[]}
    schema=json.loads(bundle_resource('schemas','sequential-modeling-handoff.schema.json').read_text(encoding='utf-8'))
    try:
        canonical_json(payload)
        errors=list(Draft202012Validator(schema).iter_errors(payload))
        if errors: raise ValueError('SCHEMA:'+str(errors[0].message))
        model=payload['source_document']
        if hashlib.sha256(canonical_json(model).encode()).hexdigest()!=payload['source_document_sha256']:
            raise ValueError('SOURCE_DOCUMENT_HASH_MISMATCH')
        ids=[x['id'] for x in payload['bindings']]
        if len(ids)!=len(set(ids)): raise ValueError('DUPLICATE_BINDING')
        for row in payload['bindings']: _binding_path(project,row)
        if not any(row['role']=='implementation' for row in payload['bindings']): raise ValueError('IMPLEMENTATION_BINDING_REQUIRED')
        for role,definition in payload['process'].items():
            if role in ('max_steps','action_constraints','measurement_adapters'): continue
            if not definition['description'].strip(): raise ValueError('EMPTY_PROCESS_DEFINITION:'+role)
            if any(i not in ids for i in definition['binding_ids']): raise ValueError('UNBOUND_PROCESS_ROLE:'+role)
        for adapter in payload['process']['measurement_adapters']:
            reported_bound(adapter['physical_error'],adapter['quantization_step'],rounding=adapter['rounding'])
            if adapter['period']<=0: raise ValueError('INVALID_PERIOD')
        for rule in payload['process']['action_constraints']:
            if rule['kind']=='ball' and (not rule['center'] or rule['radius']<0): raise ValueError('INVALID_BALL')
            if rule['kind']=='interval' and rule['lower']>rule['upper']: raise ValueError('INVALID_INTERVAL')
        if not payload['process']['action_constraints']: raise ValueError('ACTION_CONSTRAINT_REQUIRED')
        report.update(HANDOFF_READY=True,HANDOFF_VALIDATION='PASS',execution_scope='BOUND_SEQUENTIAL_PROCESS',
                      handoff_sha256=hashlib.sha256(canonical_json(payload).encode()).hexdigest(),
                      model_sha256=payload['source_document_sha256'],scientific_equivalence='REQUIRES_BOUND_RUNTIME_VERIFICATION',
                      authorized_stages=['implementation'],normalized=copy.deepcopy(payload))
    except (ValueError,TypeError,KeyError,OSError,RecursionError) as exc: report['errors'].append(str(exc))
    return report


class SequentialRuntime(Protocol):
    """Trusted application binding. Hidden exogenous data must not reach policy."""
    def initialize(self, data: dict[str,bytes]) -> dict: ...
    def next_action(self, state: dict) -> dict | None: ...
    def observe(self, action: dict) -> dict: ...
    def update(self, state: dict, action: dict, observation: dict) -> dict: ...
    def cost(self, state: dict, action: dict, observation: dict, next_state: dict) -> float: ...
    def certificate(self, state: dict, action: dict, observation: dict, next_state: dict) -> bool: ...
    def terminated(self, state: dict) -> bool: ...
    def close(self) -> None: ...


def execute_sequential(payload: dict, *, project: Path, run_id: str, runtime: SequentialRuntime | None, policy_role: str = "candidate") -> dict:
    import re
    report=validate_sequential(payload,project=project)
    if not report['HANDOFF_READY']: raise ValueError(';'.join(report['errors']))
    from .derivation import geometry_physics, strategy_boundary
    document = payload['source_document']
    policy = None
    if geometry_physics(document):
        gate = strategy_boundary(document)
        if gate['status'] != 'READY':
            return {'MODEL_EXECUTABLE': False, 'status': gate['status'], **gate}
        if policy_role not in {'baseline', 'candidate'} or gate.get('policy') is None:
            raise ValueError('AUTHOR_STRATEGY_REQUIRED_FOR_EXPERIMENT')
        policy = gate['baseline_policy' if policy_role == 'baseline' else 'policy']
        _validate_comparison_policy(document, policy)
    if runtime is None: raise ValueError('SEQUENTIAL_RUNTIME_BINDING_REQUIRED')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',run_id): raise ValueError('INVALID_RUN_ID')
    root=Path(project).resolve();out=root/'modeling-handoff'/run_id
    if not out.resolve().is_relative_to(root): raise ValueError('RUN_PATH_OUTSIDE_PROJECT')
    out.mkdir(parents=True,exist_ok=False)
    result={'MODEL_EXECUTABLE':False,'DATA_CONSUMED_BY_MODEL':False,'status':'pending','steps':0,'total_cost':0.,
            'handoff_sha256':report['handoff_sha256'],'source_document_sha256':payload['source_document_sha256'],
            'execution_scope':'BOUND_SEQUENTIAL_PROCESS','QIMEN_DOWNSTREAM_PIPELINE_READY':False,'QIMEN_READY_FOR_FREEZE':False}
    def save(): (out/'RESULT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    save();(out/'HANDOFF.json').write_text(canonical_json(payload)+'\n',encoding='utf-8')
    try:
        # Recheck at consumption. Only explicitly bound data bytes go to the runtime.
        data={r['id']:_binding_path(root,r).read_bytes() for r in payload['bindings'] if r['role']=='data'}
        state=runtime.initialize(data);canonical_json(state)
        result['initial_state_sha256'] = hashlib.sha256(canonical_json(state).encode()).hexdigest()
        with (out/'trace.jsonl').open('x',encoding='utf-8') as trace:
            for step in range(payload['process']['max_steps']):
                if policy is None:
                    action=runtime.next_action(copy.deepcopy(state))
                else:
                    from .dynamic_execution import scalar
                    visible = document['comparison_context']['information']['visible']
                    observed = {name: state[name] for name in visible}
                    action = None if runtime.terminated(copy.deepcopy(state)) else {
                        name: scalar(rule, observed) for name, rule in policy.items()}
                if action is None:
                    if not runtime.terminated(state): raise ValueError('UNCERTIFIED_TERMINATION')
                    result['MODEL_EXECUTABLE']=True;result['status']='completed';break
                validate_action(action,payload['process']['action_constraints'])
                previous=copy.deepcopy(state)
                observation=runtime.observe(copy.deepcopy(action));canonical_json(observation)
                next_state=runtime.update(copy.deepcopy(previous),copy.deepcopy(action),copy.deepcopy(observation));canonical_json(next_state)
                cost=runtime.cost(previous,action,observation,next_state)
                if type(cost) not in (int,float) or not math.isfinite(cost) or cost<0: raise ValueError('INVALID_STEP_COST')
                if runtime.certificate(previous,action,observation,next_state) is not True: raise ValueError('STEP_CERTIFICATE_FAILED')
                receipt=observation.get('consumed_binding_ids',[])
                if not isinstance(receipt,list) or any(i not in data for i in receipt): raise ValueError('INVALID_DATA_CONSUMPTION_RECEIPT')
                result['DATA_CONSUMED_BY_MODEL'] |= bool(receipt)
                result['total_cost']+=cost;result['steps']=step+1
                trace.write(canonical_json({'step':step,'state':previous,'action':action,'observation':observation,'next_state':next_state,'cost':cost,'certificate':True})+'\n');trace.flush()
                state=next_state
            else: raise ValueError('SEQUENTIAL_STEP_BUDGET')
        # Reverify binding identity before recording terminal success.
        for row in payload['bindings']: _binding_path(root,row)
    except Exception as exc:
        result.update(status='failed',MODEL_EXECUTABLE=False,error=type(exc).__name__+':'+str(exc))
    finally:
        try:runtime.close()
        except Exception as exc:result.update(status='failed',MODEL_EXECUTABLE=False,error='RUNTIME_CLOSE:'+str(exc))
        save()
    return result


def verify_execution_record(payload: dict, *, project: Path, execution_record: Path) -> dict:
    """Check execution continuity, not scientific claims or publishing approval."""
    root=Path(project).resolve();record=(root/execution_record).resolve()
    if not record.is_relative_to(root): raise ValueError('EXECUTION_RECORD_OUTSIDE_PROJECT')
    if record.name!='RESULT.json': raise ValueError('EXECUTION_RESULT_REQUIRED')
    result=load_external(record);saved=load_external(record.parent/'HANDOFF.json')
    if canonical_json(saved)!=canonical_json(payload): raise ValueError('EXECUTION_HANDOFF_MISMATCH')
    digest=hashlib.sha256(canonical_json(payload).encode()).hexdigest()
    if result.get('handoff_sha256')!=digest: raise ValueError('EXECUTION_HASH_MISMATCH')
    if result.get('status')!='completed' or result.get('MODEL_EXECUTABLE') is not True:
        raise ValueError('EXECUTION_NOT_COMPLETED')
    rows=[json.loads(line) for line in (record.parent/'trace.jsonl').read_text(encoding='utf-8').splitlines()]
    if not rows or len(rows)!=result.get('steps'): raise ValueError('EXECUTION_TRACE_INCOMPLETE')
    total=0.;consumed=False;prior=None
    data_ids={b['id'] for b in payload['bindings'] if b['role']=='data'}
    for i,row in enumerate(rows):
        canonical_json(row)
        if row['step']!=i or row['certificate'] is not True: raise ValueError('EXECUTION_TRACE_CERTIFICATE')
        if prior is not None and canonical_json(row['state'])!=canonical_json(prior): raise ValueError('EXECUTION_STATE_DISCONTINUITY')
        validate_action(row['action'],payload['process']['action_constraints'])
        cost=row['cost']
        if type(cost) not in (int,float) or not math.isfinite(cost) or cost<0: raise ValueError('INVALID_STEP_COST')
        total+=cost;prior=row['next_state']
        receipt=row['observation'].get('consumed_binding_ids',[])
        if not isinstance(receipt,list) or any(x not in data_ids for x in receipt): raise ValueError('INVALID_DATA_CONSUMPTION_RECEIPT')
        consumed|=bool(receipt)
    if not math.isclose(total,result['total_cost'],rel_tol=1e-12,abs_tol=1e-9): raise ValueError('EXECUTION_COST_MISMATCH')
    if consumed!=result.get('DATA_CONSUMED_BY_MODEL'): raise ValueError('EXECUTION_RECEIPT_MISMATCH')
    return {'execution_record_verified':True,'record_sha256':hashlib.sha256(record.read_bytes()).hexdigest(),
            'trace_sha256':hashlib.sha256((record.parent/'trace.jsonl').read_bytes()).hexdigest(),
            'scientific_trust_required':True,'publication_approved':False}


def _validate_comparison_policy(document, policy):
    from .execution import _names
    context = document.get('comparison_context', {})
    for field in ('rules', 'model_version', 'scenario', 'information', 'metric', 'billing'):
        if not context.get(field):
            raise ValueError('COMPARISON_CONTEXT_REQUIRED:' + field)
    if context['metric'] != {'name': 'total_cost', 'direction': 'min'}:
        raise ValueError('UNSUPPORTED_COMPARISON_METRIC')
    if context.get('significance_test'):
        raise ValueError('DETERMINISTIC_RULE_NOT_SIGNIFICANCE_TEST')
    information = context['information']
    visible, hidden = set(information['visible']), set(information['hidden'])
    if (visible & hidden or hidden != set(document.get('hidden', []))
            or not visible <= set(document.get('observed', []))):
        raise ValueError('HIDDEN_INFORMATION_EXPOSED')
    if not isinstance(policy, dict) or not policy:
        raise ValueError('EXPLICIT_ACTION_RULE_REQUIRED')
    for rule in policy.values():
        if not isinstance(rule, str) or _names(rule) - visible - {'min', 'max'}:
            raise ValueError('POLICY_INFORMATION_VIOLATION')


def compare_strategies(baseline_payload, candidate_payload, *, project, run_id, runtime_factory):
    """Replay authored policies through one trusted physical runtime and one scenario.

    The only strategy change is selected by policy_role; physical callbacks,
    scenario bytes, observation access, objective and billing cannot differ.
    No search policy or parameters are generated here.
    """
    from .derivation import geometry_physics, strategy_boundary
    if not geometry_physics(baseline_payload.get('source_document', {})):
        raise ValueError('GEOMETRY_PHYSICS_COMPARISON_ONLY')
    left = baseline_payload['source_document'].get('comparison_context', {})
    right = candidate_payload.get('source_document', {}).get('comparison_context', {})
    for field in ('rules', 'model_version', 'scenario', 'information', 'metric', 'billing'):
        if not left.get(field) or canonical_json(left[field]) != canonical_json(right.get(field)):
            raise ValueError('UNFAIR_COMPARISON:' + field)
    # Both roles consume the same bound handoff. The candidate's single changed
    # decision is applied inside execute_sequential, not by swapping the model.
    if canonical_json(baseline_payload) != canonical_json(candidate_payload):
        raise ValueError('UNFAIR_COMPARISON:bound_model_or_inputs')
    gate = strategy_boundary(baseline_payload['source_document'])
    if gate['status'] != 'READY':
        return gate
    if gate.get('policy') is None:
        raise ValueError('NO_FREE_STRATEGY_TO_COMPARE')
    for policy in (gate['baseline_policy'], gate['policy']):
        _validate_comparison_policy(baseline_payload['source_document'], policy)
    results = {}
    for role in ('baseline', 'candidate'):
        # Recreate the same trusted runtime; neither policy receives its object,
        # the full state, source position, or future scenario data.
        results[role] = execute_sequential(baseline_payload, project=project,
            run_id=run_id + '-' + role, runtime=runtime_factory(), policy_role=role)
    baseline, candidate = results['baseline'], results['candidate']
    if baseline.get('status') != 'completed':
        verdict = {'comparable': False, 'selected': None, 'failure_reason': 'BASELINE_EXECUTION_FAILED'}
    elif candidate.get('status') != 'completed':
        verdict = {'comparable': False, 'selected': 'baseline', 'failure_reason': 'CANDIDATE_EXECUTION_FAILED'}
    elif baseline['initial_state_sha256'] != candidate['initial_state_sha256']:
        verdict = {'comparable': False, 'selected': 'baseline', 'failure_reason': 'SCENARIO_INITIAL_STATE_MISMATCH'}
    else:
        won = candidate['total_cost'] < baseline['total_cost']
        verdict = {'comparable': True, 'selected': 'candidate' if won else 'baseline',
                   'failure_reason': None if won else 'CANDIDATE_NOT_BETTER'}
    verdict.update(scope='SAME_SCENARIO_COMPARISON_NOT_A_PROOF', runs={
        role: str(Path(project) / 'modeling-handoff' / (run_id + '-' + role) / 'RESULT.json') for role in results})
    # Existing experiment records own the numbers; this result only links them.
    path = Path(verdict['runs']['candidate'])
    saved = load_external(path)
    saved['comparison'] = verdict
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return verdict
