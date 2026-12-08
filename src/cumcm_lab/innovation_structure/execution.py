"""Bounded evaluator for explicitly grounded finite-action transition models.

This is not a domain simulator or a natural-language model generator. Unsupported
dynamics fail closed. No eval, generated Python execution, or implicit objective
weights are accepted.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import math
import operator
from pathlib import Path
from typing import Any

OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
       ast.Div:operator.truediv, ast.Lt:operator.lt, ast.LtE:operator.le,
       ast.Gt:operator.gt, ast.GtE:operator.ge, ast.Eq:operator.eq}


def expression(text: str, values: dict[str, float]) -> float | bool:
    tree=ast.parse(text, mode='eval')
    if len(list(ast.walk(tree))) > 128:
        raise ValueError('EXPRESSION_TOO_LARGE')
    def visit(node):
        if isinstance(node,ast.Expression): return visit(node.body)
        if isinstance(node,ast.Constant) and type(node.value) in (float,int,bool): return node.value
        if isinstance(node,ast.Name) and node.id in values: return values[node.id]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            return -visit(node.operand) if isinstance(node.op,ast.USub) else visit(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in OPS: return OPS[type(node.op)](visit(node.left),visit(node.right))
        if isinstance(node,ast.Compare) and len(node.ops)==1 and type(node.ops[0]) in OPS:
            return OPS[type(node.ops[0])](visit(node.left),visit(node.comparators[0]))
        raise ValueError('UNSUPPORTED_EXPRESSION')
    result=visit(tree)
    if type(result) not in (bool,int,float) or not math.isfinite(result):
        raise ValueError('NONFINITE_RESULT')
    return result


def _names(text: str) -> set[str]:
    return {n.id for n in ast.walk(ast.parse(text,mode='eval')) if isinstance(n,ast.Name)}


def evaluate_model(model: dict[str, Any], definition: dict[str, Any] | None,
                   *, bindings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Check one legal step, every constraint and objective for each candidate.

    DATA_USED is established through referenced parameters, not file-open counts.
    Definition rows must equal their grounded formal candidates. A computable
    model is not automatically a scientifically adequate model.
    """
    result: dict[str,Any]={'MODEL_EXECUTABLE':False,'status':'NOT_RUN','DATA_CONSUMED_BY_MODEL':False,
                           'data_consumption':[],'traces':[],'blockers':[]}
    if not model.get('grounding',{}).get('STRUCTURAL_MODEL_GROUNDED'):
        result['blockers']=['STRUCTURAL_MODEL_NOT_GROUNDED'];return result
    if not definition:
        result['blockers']=['MISSING_EXECUTABLE_TRANSITION_DEFINITION'];return result
    try:
        if definition.get('schema_version') != 1: raise ValueError('UNSUPPORTED_MODEL_VERSION')
        domain=model['domain_structure']
        for category in ('dynamic_quantities','actions','transitions','constraints','objectives'):
            expected=[x['formal_candidate'] for x in domain[category]]
            if definition.get(category) != expected: raise ValueError('DEFINITION_NOT_BOUND:'+category)
        states=definition['dynamic_quantities']; actions=definition['actions']
        transitions=definition['transitions']; constraints=definition['constraints']; objectives=definition['objectives']
        if len(objectives)!=1: raise ValueError('MULTIOBJECTIVE_POLICY_REQUIRED')
        objective=objectives[0]
        if objective['direction'] not in ('min','max'): raise ValueError('OBJECTIVE_DIRECTION_REQUIRED')
        initial={x['name']:x['initial'] for x in states}
        if not initial or len(initial)!=len(states): raise ValueError('INVALID_STATES')
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in initial.values()):raise ValueError('INVALID_INITIAL_STATE')
        if {x['state'] for x in transitions}!=set(initial) or len(transitions)!=len(initial):raise ValueError('INCOMPLETE_TRANSITION')
        if not actions or len(actions)>1000:raise ValueError('FINITE_ACTION_SET_REQUIRED')
        action_keys=set(actions[0])
        if not action_keys or action_keys & set(initial) or any(set(a)!=action_keys for a in actions):raise ValueError('INCONSISTENT_ACTIONS')
        for a in actions:
            if any(type(v) not in (int,float) or not math.isfinite(v) for v in a.values()):raise ValueError('INVALID_ACTION')
        parameters=dict(definition.get('parameters',{}))
        if set(parameters) & (set(initial)|action_keys):raise ValueError('NAMESPACE_COLLISION')
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in parameters.values()):raise ValueError('INVALID_PARAMETER')
        expressions=[x['expression'] for x in transitions]+[x['expression'] for x in constraints]+[objective['expression']]
        used=set().union(*(_names(x) for x in expressions))
        for binding in bindings or []:
            name=binding['parameter']
            if name in set(initial)|action_keys:raise ValueError('NAMESPACE_COLLISION')
            if name not in used:
                result['data_consumption'].append({'input_file':binding['path'],'DATA_USED':False,'reason':'Parameter absent from model expressions'})
                continue
            path=Path(binding['path']);h=hashlib.sha256()
            with path.open('rb') as f:
                for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
            if h.hexdigest()!=binding['sha256']:raise ValueError('STALE_DATA_HASH')
            total=0.;count=0;limit=binding['rows']
            if type(limit) is not int or not 0<limit<=1000000:raise ValueError('INVALID_ROW_LIMIT')
            with path.open(encoding=binding['encoding'],newline='') as f:
                for row in csv.DictReader(f):
                    value=float(row[binding['field']])
                    if not math.isfinite(value):raise ValueError('NONFINITE_DATA')
                    total+=value;count+=1
                    if count==limit:break
            if not count:raise ValueError('EMPTY_DATA')
            if binding['aggregation'] not in ('mean','sum'):raise ValueError('UNSUPPORTED_AGGREGATION')
            parameters[name]=total/count if binding['aggregation']=='mean' else total
            result['data_consumption'].append({'input_file':str(path),'fields_used':[binding['field']],
                'rows_used':count,'model_component':name,'transformation':binding['aggregation'],
                'hash':h.hexdigest(),'DATA_USED':True})
        initial_env={**parameters,**initial}
        def valid(env,phase):
            selected=[x for x in constraints if x['phase']==phase]
            if not selected:raise ValueError('MISSING_CONSTRAINT_PHASE:'+phase)
            return all(expression(x['expression'],env) is True for x in selected)
        if any(x['phase'] not in ('state','action') for x in constraints):raise ValueError('INVALID_CONSTRAINT_PHASE')
        if not valid(initial_env,'state'):raise ValueError('ILLEGAL_INITIAL_STATE')
        for action in actions:
            env={**initial_env,**action}
            if not valid(env,'action'):continue
            after={x['state']:expression(x['expression'],env) for x in transitions}
            if any(type(v) not in (float,int) for v in after.values()):raise ValueError('NONNUMERIC_STATE')
            final_env={**parameters,**after,**action}
            if not valid(final_env,'state'):continue
            score=expression(objective['expression'],final_env)
            if type(score) not in (float,int):raise ValueError('NONNUMERIC_OBJECTIVE')
            result['traces'].append({'pre_state':initial,'action':action,'exogenous_input':parameters,
                'transition_rule':transitions,'post_state':after,'objective':score,'constraints_satisfied':True})
        if not result['traces']:raise ValueError('NO_LEGAL_ACTION')
        result.update(MODEL_EXECUTABLE=True,status='EXECUTABLE_CHECKED',
            DATA_CONSUMED_BY_MODEL=any(x.get('DATA_USED') for x in result['data_consumption']),
            baseline=result['traces'][0], baseline_policy='first declared legal action; fairness must be audited separately',
            scope='ONE_STEP_FINITE_ACTION_EVALUATOR; not a full task simulation')
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,ZeroDivisionError,SyntaxError,OSError) as exc:
        result.update(MODEL_EXECUTABLE=False,status='NOT_RUN',DATA_CONSUMED_BY_MODEL=False,blockers=[str(exc)])
    return result
