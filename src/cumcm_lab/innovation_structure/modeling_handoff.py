"""Formal user/ChatGPT model handoff; no autonomous mathematical completion.

v1 binds the existing finite-action one-step evaluator. Unsupported models are
rejected, never approximated silently. Provenance labels are declarations, not
independent authentication of authorship or scientific evidence.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import itertools
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from ..runtime.resources import bundle_resource
from .execution import evaluate_model

STAGES = ('implementation','baseline','experiment','ablation','robustness','failure_case',
          'Nature','Evidence','Trust','Figure','Abstract','Paper','Review','Typesetter',
          'DOCX','PDF','supporting_package')
ROW_FIELDS = ('objects','state_variables','decision_variables','observations','exogenous_inputs',
              'transition_equations','constraints','objectives','data_bindings','innovation_claims',
              'ai_supplements','uncertainties','open_questions')


class HandoffBlocked(ValueError):
    """Missing, inconsistent or unsupported definitions must not be guessed."""


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
                                    separators=(',',':'),allow_nan=False).encode()).hexdigest()


def load_handoff(path: Path) -> dict[str, Any]:
    """Load YAML/JSON into the same strict JSON-compatible contract."""
    from .sequential_handoff import load_external
    return load_external(path)


def _unwrap(payload):
    values={key:copy.deepcopy(env['value']) for key,env in payload.items() if key not in ('schema_version','purpose')}
    for key in ROW_FIELDS:values[key]=[row['value'] for row in values[key]]
    return values


def _expressions(text: str, names: set[str]) -> set[str]:
    tree=ast.parse(text,mode='eval')
    nodes=list(ast.walk(tree))
    allowed=(ast.Expression,ast.BinOp,ast.UnaryOp,ast.Compare,ast.Name,ast.Load,ast.Constant,
             ast.Add,ast.Sub,ast.Mult,ast.Div,ast.UAdd,ast.USub,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.Eq)
    if len(nodes)>128 or any(not isinstance(n,allowed) for n in nodes):raise ValueError('UNSUPPORTED_EXPRESSION')
    for n in nodes:
        if isinstance(n,ast.Constant) and (type(n.value) not in (int,float) or not math.isfinite(n.value)):
            raise ValueError('INVALID_EXPRESSION_CONSTANT')
        if isinstance(n,ast.Compare) and len(n.ops)!=1:raise ValueError('UNSUPPORTED_CHAINED_COMPARISON')
    refs={n.id for n in nodes if isinstance(n,ast.Name)}
    if refs-names:raise ValueError('UNDEFINED_VARIABLE:'+','.join(sorted(refs-names)))
    return refs


def _compile(v, root):
    decisions=v['decision_variables']
    actions=[dict(zip((d['name'] for d in decisions),vals))
             for vals in itertools.product(*(d['values'] for d in decisions))]
    definition={'schema_version':1,
        'dynamic_quantities':[{'name':x['name'],'initial':x['initial']} for x in v['state_variables']],
        'actions':actions,'transitions':v['transition_equations'],
        'constraints':[{'phase':x['phase'],'expression':x['expression']} for x in v['constraints']],
        'objectives':[{'direction':x['direction'],'expression':x['expression']} for x in v['objectives']],
        'parameters':{x['name']:x['value'] for x in v['exogenous_inputs'] if 'value' in x}}
    # This binding comes from validated explicit mathematical definitions, not
    # invented problem spans, NLP output or user-original attribution.
    model={'grounding':{'STRUCTURAL_MODEL_GROUNDED':True,'scope':'VALIDATED_EXPLICIT_HANDOFF'},
           'domain_structure':{key:[{'formal_candidate':x} for x in definition[key]]
                               for key in ('dynamic_quantities','actions','transitions','constraints','objectives')}}
    bindings=[]
    for row in v['data_bindings']:
        path=(root/row['path']).resolve()
        if not path.is_relative_to(root):raise HandoffBlocked('DATA_PATH_OUTSIDE_PROJECT')
        bindings.append({**row,'path':str(path)})
    return model,definition,bindings


def validate_handoff(payload: Any, *, project: Path) -> dict[str, Any]:
    """Read-only integrity/closure/computability validation, not an experiment.

    A bounded numerical witness checks a legal baseline action. No scientific
    claim, result manifest, paper or output directory is created by validation.
    """
    if isinstance(payload, dict) and payload.get('schema_version') == '2.0':
        from .sequential_handoff import validate_sequential
        return validate_sequential(payload, project=project)
    report={'HANDOFF_READY':False,'HANDOFF_VALIDATION':'FAIL','errors':[], 'warnings':[],
            'authorized_stages':[], 'provenance_scope':'DECLARED_NOT_AUTHENTICATED'}
    schema=json.loads(bundle_resource('schemas','modeling-handoff.schema.json').read_text(encoding='utf-8'))
    errors=list(Draft202012Validator(schema).iter_errors(payload))
    if errors:
        report['errors']=['SCHEMA:'+('/'.join(map(str,e.absolute_path)) or '$')+':'+e.message for e in errors[:50]]
        return report
    try:
        fingerprint(payload)  # reject NaN/Infinity supplied through the Python API
        v=_unwrap(payload)
        for key in v:
            envs=[payload[key]]+ (payload[key]['value'] if key in ROW_FIELDS else [])
            for env in envs:
                prov=env['provenance']
                if not prov['source'].strip() or prov['source'].strip().upper() in ('TODO','UNKNOWN','UNRESOLVED'):
                    raise ValueError('PROVENANCE_SOURCE_REQUIRED:'+key)
                if 'content_sha256' in prov:
                    content=env['value']
                    actual=hashlib.sha256(content.encode()).hexdigest() if isinstance(content,str) else fingerprint(content)
                    if actual!=prov['content_sha256']:raise ValueError('PROVENANCE_HASH_MISMATCH:'+key)
        raw=payload['raw_user_insight']
        if raw['provenance']['origin']!='USER_ORIGINAL':raise ValueError('RAW_INSIGHT_MUST_BE_USER_ORIGINAL')
        if not raw['value'].strip():raise ValueError('EMPTY_RAW_INSIGHT')
        if 'content_sha256' not in raw['provenance']:raise ValueError('RAW_INSIGHT_HASH_REQUIRED')
        for key,origin in [('problem_identity','OFFICIAL_PROBLEM'),('data_bindings','OFFICIAL_DATA'),('ai_supplements','AI_SUPPLEMENT')]:
            for env in [payload[key]]+(payload[key]['value'] if key in ROW_FIELDS else []):
                if env['provenance']['origin']!=origin:raise ValueError('WRONG_PROVENANCE:'+key)
        for key in ('open_questions','uncertainties'):
            for row in v[key]:
                if not (row['resolution'] or '').strip():
                    if row['blocking']:raise ValueError('UNRESOLVED_BLOCKER:'+row['id'])
                    report['warnings'].append('OPEN_NONBLOCKING:'+row['id'])
        if v['termination_conditions']['steps']!=1:raise ValueError('UNSUPPORTED_EXECUTION_SCOPE:one_step_only')
        if len(v['objectives'])!=1:raise ValueError('UNSUPPORTED_MULTIOBJECTIVE_POLICY')
        for key in ('objects','constraints','objectives','innovation_claims','ai_supplements','open_questions','uncertainties'):
            ids=[x['id'] for x in v[key]]
            if len(ids)!=len(set(ids)):raise ValueError('DUPLICATE_ID:'+key)
        objects={x['id'] for x in v['objects']}
        for x in v['state_variables']+v['decision_variables']:
            if x['object_id'] not in objects:raise ValueError('UNDEFINED_OBJECT:'+x['object_id'])
        groups={k:{x['name'] for x in v[k]} for k in ('state_variables','decision_variables','exogenous_inputs','observations')}
        names=[x['name'] for k in groups for x in v[k]]
        if len(names)!=len(set(names)):raise ValueError('VARIABLE_NAMESPACE_COLLISION')
        states=groups['state_variables'];decisions=groups['decision_variables'];exo=groups['exogenous_inputs']
        numeric=states|decisions|exo
        targets=[x['state'] for x in v['transition_equations']]
        if len(targets)!=len(states) or set(targets)!=states:raise ValueError('TRANSITION_NOT_CLOSED')
        if math.prod(len(x['values']) for x in v['decision_variables'])>1000:raise ValueError('ACTION_SPACE_LIMIT')
        used=set()
        for row in v['transition_equations']+v['objectives']:
            used |= _expressions(row['expression'],numeric)
        if {x['phase'] for x in v['constraints']}!={'state','action'}:raise ValueError('STATE_AND_ACTION_CONSTRAINTS_REQUIRED')
        for row in v['constraints']:
            used |= _expressions(row['expression'],states|exo if row['phase']=='state' else numeric)
        binding_names=[x['parameter'] for x in v['data_bindings']]
        if len(binding_names)!=len(set(binding_names)):raise ValueError('DUPLICATE_DATA_BINDING')
        literals={x['name'] for x in v['exogenous_inputs'] if 'value' in x}
        if literals & set(binding_names):raise ValueError('AMBIGUOUS_PARAMETER_SOURCE')
        if literals|set(binding_names)!=exo:raise ValueError('EXOGENOUS_INPUT_UNBOUND')
        root=Path(project).resolve()
        for binding in v['data_bindings']:
            path=Path(binding['path'])
            if path.is_absolute() or not (root/path).resolve().is_relative_to(root):raise ValueError('DATA_PATH_OUTSIDE_PROJECT')
            if binding['parameter'] not in used:raise ValueError('UNUSED_DATA_BINDING:'+binding['parameter'])
        refs=numeric|{x['id'] for x in v['constraints']+v['objectives']}
        for claim in v['innovation_claims']:
            if set(claim['mechanism_refs'])-refs:raise ValueError('UNBOUND_INNOVATION_CLAIM:'+claim['id'])
        baseline=v['baseline_definition']
        if set(baseline['action'])!=decisions:raise ValueError('BASELINE_ACTION_VARIABLES_MISMATCH')
        if set(baseline['objective_ids'])!={x['id'] for x in v['objectives']}:raise ValueError('BASELINE_OBJECTIVE_MISMATCH')
        if set(baseline['constraint_ids'])!={x['id'] for x in v['constraints']}:raise ValueError('BASELINE_CONSTRAINT_MISMATCH')
        model,definition,bindings=_compile(v,root)
        probe=evaluate_model(model,definition,bindings=bindings)
        if not probe['MODEL_EXECUTABLE']:raise ValueError('MODEL_NOT_COMPUTABLE:'+','.join(probe['blockers']))
        if not any(t['action']==baseline['action'] for t in probe['traces']):raise ValueError('BASELINE_NOT_LEGAL')
        report.update(HANDOFF_READY=True,HANDOFF_VALIDATION='PASS',authorized_stages=list(STAGES),
            handoff_sha256=fingerprint(payload),raw_insight_sha256=raw['provenance']['content_sha256'],
            model_sha256=fingerprint(definition),normalized=v,
            normalization_provenance={'dynamic_quantities':'state_variables','actions':'decision_variables',
                'transitions':'transition_equations','constraints':'constraints','objectives':'objectives',
                'parameters':['exogenous_inputs','data_bindings'],
                'authority':'Original per-field envelopes in QIMEN_MODELING_HANDOFF.json'},
            validation_probe={'scope':'READ_ONLY_COMPUTABILITY_WITNESS_NOT_EXPERIMENT',
                              'MODEL_EXECUTABLE':True,'data_consumption':probe['data_consumption']},
            execution_scope='ONE_STEP_FINITE_ACTION_EXPLICIT_MODEL',purpose=payload['purpose'])
    except (ValueError,TypeError,KeyError,SyntaxError,OSError,LookupError,OverflowError) as exc:
        report['errors'].append(str(exc))
    return report


def require_handoff(payload: dict, *, project: Path, stage: str, execution_record: Path | None = None) -> dict:
    """Always revalidate current bytes; a saved PASS report is not authority."""
    if stage not in STAGES:raise HandoffBlocked('UNKNOWN_HANDOFF_STAGE')
    report=validate_handoff(payload,project=project)
    if not report['HANDOFF_READY']:raise HandoffBlocked(';'.join(report['errors']))
    if payload.get('schema_version') == '2.0' and stage != 'implementation':
        if execution_record is None:
            raise HandoffBlocked('SEQUENTIAL_DOWNSTREAM_EVIDENCE_GATE_REQUIRED')
        from .sequential_handoff import verify_execution_record
        try:
            report.update(verify_execution_record(payload, project=project, execution_record=execution_record))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise HandoffBlocked(str(exc)) from exc
    return report


def execute_handoff(payload: dict, *, project: Path, run_id: str='modeling-handoff', runtime=None) -> dict:
    """Bind the validated handoff to the existing evaluator, not a new solver.

    Outputs remain local/unreviewed. Full downstream scientific/publishing gates
    are NOT satisfied by this execution or by unit-test fixtures.
    """
    if isinstance(payload, dict) and payload.get('schema_version') == '2.0':
        from .sequential_handoff import execute_sequential
        try:
            return execute_sequential(payload, project=project, run_id=run_id, runtime=runtime)
        except ValueError as exc:
            raise HandoffBlocked(str(exc)) from exc
    started=time.perf_counter()
    payload=copy.deepcopy(payload)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',run_id):raise HandoffBlocked('INVALID_RUN_ID')
    report=require_handoff(payload,project=project,stage='implementation')
    root=Path(project).resolve();out=root/'modeling-handoff'/run_id
    if not out.resolve().is_relative_to(root):raise HandoffBlocked('OUTPUT_PATH_OUTSIDE_PROJECT')
    if out.exists():raise HandoffBlocked('RUN_ALREADY_EXISTS')
    v=report['normalized'];model,definition,bindings=_compile(v,root)
    evaluated=evaluate_model(model,definition,bindings=bindings)
    if not evaluated['MODEL_EXECUTABLE']:raise HandoffBlocked('DATA_OR_MODEL_CHANGED_AFTER_VALIDATION')
    baseline=next((x for x in evaluated['traces'] if x['action']==v['baseline_definition']['action']),None)
    if baseline is None:raise HandoffBlocked('BASELINE_INVALID_AFTER_VALIDATION')
    downstream={stage:'NOT_RUN' for stage in STAGES}
    downstream.update(implementation='PASS',baseline='PASS',experiment='PASS')
    result={'HANDOFF_READY':True,'handoff_sha256':report['handoff_sha256'],
            'raw_user_insight_sha256':report['raw_insight_sha256'],'model_sha256':report['model_sha256'],
            'MODEL_EXECUTABLE':True,'DATA_CONSUMED_BY_MODEL':evaluated['DATA_CONSUMED_BY_MODEL'],
            'BASELINE_EXECUTED':'PASS','EXPERIMENT_EXECUTED':'PASS',
            'execution_scope':'DECLARED_ONE_STEP_ACTION_EVALUATION_ONLY',
            'baseline':baseline,'evaluation':evaluated,'downstream':downstream,
            'scientific_claims_validated':False,'QIMEN_DOWNSTREAM_PIPELINE_READY':False,
            'QIMEN_READY_FOR_FREEZE':False,'purpose':payload['purpose'],'run_dir':str(out),
            'provenance':{'python':sys.version,'runtime_seconds':time.perf_counter()-started,
                'seed':None,'deterministic':True,
                'implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'evaluator_sha256':hashlib.sha256(Path(__file__).with_name('execution.py').read_bytes()).hexdigest()}}
    out.mkdir(parents=True,exist_ok=False)
    for name,value in [('QIMEN_MODELING_HANDOFF.json',payload),('HANDOFF_VALIDATION.json',report),('NORMALIZED_MODEL.json',definition),('RESULT.json',result)]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    (out/'RAW_USER_INSIGHT.txt').write_bytes(v['raw_user_insight'].encode('utf-8'))
    artifacts=[{'path':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
               for p in sorted(out.iterdir()) if p.is_file()]
    (out/'ARTIFACT_HASHES.json').write_text(json.dumps({'scope':'LOCAL_UNREVIEWED_HANDOFF_RUN',
        'handoff_sha256':report['handoff_sha256'],'files':artifacts},indent=2)+'\n',encoding='utf-8')
    return result
