"""Generic, deterministic vector-state replay. No generated Python or eval.

Vector coordinates are named scalars. Continuous actions are supplied schedules,
not an assertion of optimal control. Positive-lag kernels are causal and require
explicit prehistory. Numerical executability is separate from model grounding.
"""
from __future__ import annotations
import ast
import math
from .execution import OPS

def scalar(text, values):
    tree=ast.parse(text,mode='eval')
    if len(list(ast.walk(tree)))>128:raise ValueError('EXPRESSION_TOO_LARGE')
    def visit(n):
        if isinstance(n,ast.Expression):return visit(n.body)
        if isinstance(n,ast.Constant) and type(n.value) in (int,float,bool):return n.value
        if isinstance(n,ast.Name) and n.id in values:return values[n.id]
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd)):
            return -visit(n.operand) if isinstance(n.op,ast.USub) else visit(n.operand)
        if isinstance(n,ast.BinOp) and type(n.op) in OPS:return OPS[type(n.op)](visit(n.left),visit(n.right))
        if isinstance(n,ast.Compare) and len(n.ops)==1 and type(n.ops[0]) in OPS:return OPS[type(n.ops[0])](visit(n.left),visit(n.comparators[0]))
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in ('min','max') and not n.keywords and 1<=len(n.args)<=16:
            return (min if n.func.id=='min' else max)(visit(x) for x in n.args)
        raise ValueError('UNSUPPORTED_EXPRESSION')
    result=visit(tree)
    if type(result) not in (int,float,bool) or not math.isfinite(result):raise ValueError('NONFINITE_RESULT')
    return result

def evaluate_dynamic(definition, actions):
    result={'MODEL_EXECUTABLE':False,'status':'BLOCKED','traces':[],'errors':[],
            'DATA_CONSUMED_BY_MODEL':False,'scope':'GENERIC_NUMERICAL_REPLAY_NOT_SCIENTIFIC_ACCEPTANCE'}
    try:
        d=definition
        if d['schema_version']!=2:raise ValueError('UNSUPPORTED_DYNAMIC_VERSION')
        horizon=d['horizon']
        if type(horizon) is not int or not 1<=horizon<=100000:raise ValueError('INVALID_HORIZON')
        def number(x):
            if type(x) not in (int,float) or not math.isfinite(x):raise ValueError('INVALID_NUMBER')
            return x
        state={k:number(v) for k,v in d['initial'].items()}
        if not state or set(state)!=set(d['transition']):raise ValueError('INCOMPLETE_TRANSITION')
        if set(d['terminal_accounted'])!=set(state):raise ValueError('MISSING_TERMINAL_ACCOUNTING')
        terminal_refs={n.id for n in ast.walk(ast.parse(d['terminal_objective'],mode='eval')) if isinstance(n,ast.Name)}
        if set(state)-terminal_refs:raise ValueError('UNUSED_TERMINAL_STATE')
        params={k:number(v) for k,v in d['parameters'].items()}
        if 'dt' in params:raise ValueError('NAMESPACE_COLLISION')
        if number(d['dt'])<=0:raise ValueError('INVALID_TIME_STEP')
        params['dt']=d['dt']
        exo=d['exogenous'];bounds=d['action_bounds'];delays=d['delays'];algebra=d.get('algebra',{})
        names=list(state)+list(params)+list(exo)+list(bounds)+list(delays)+list(algebra)
        if len(names)!=len(set(names)):raise ValueError('NAMESPACE_COLLISION')
        if any(not isinstance(k,str) or not k.isidentifier() or k in ('min','max') for k in names):raise ValueError('INVALID_NAME')
        if len(actions)!=horizon or any(len(v)!=horizon for v in exo.values()):raise ValueError('HORIZON_MISMATCH')
        for vals in exo.values():
            for v in vals:number(v)
        for lo,hi in bounds.values():
            if number(lo)>number(hi):raise ValueError('INVALID_ACTION_BOUND')
        history={}
        for name,spec in delays.items():
            weights=spec['kernel']
            if not weights or any(type(lag) is not int or lag<1 or number(w)<0 for lag,w in weights):raise ValueError('INVALID_DELAY_KERNEL')
            if len({lag for lag,w in weights})!=len(weights):raise ValueError('DUPLICATE_LAG')
            if not math.isclose(sum(w for lag,w in weights),1,abs_tol=1e-9):raise ValueError('DELAY_KERNEL_MASS')
            history[name]=[number(x) for x in spec['prehistory']]
            if len(history[name])<max(lag for lag,w in weights):raise ValueError('MISSING_DELAY_INITIAL_STATE')
        if set(d['terminal_delays_accounted'])!=set(delays):raise ValueError('MISSING_IN_TRANSIT_ACCOUNTING')
        if not d['state_constraints'] or not d['action_constraints']:raise ValueError('MISSING_CONSTRAINTS')
        def check(expressions,env,code):
            if not all(scalar(e,env) is True for e in expressions):raise ValueError(code)
        # These checks must depend on states/parameters, not uninitialised actions.
        check(d['state_constraints'],{**params,**state},'INITIAL_STATE_CONSTRAINT')
        total=0.;stopped=False
        for t,action in enumerate(actions):
            if set(action)!=set(bounds):raise ValueError('ACTION_NAMESPACE')
            for k,v in action.items():
                if not bounds[k][0]<=number(v)<=bounds[k][1]:raise ValueError('INVALID_CONTINUOUS_ACTION')
            delayed={k:sum(w*history[k][-lag] for lag,w in spec['kernel']) for k,spec in delays.items()}
            env={**params,**state,**{k:v[t] for k,v in exo.items()},**action,**delayed}
            check(d['action_constraints'],env,'ACTION_CONSTRAINT')
            for name,expression in algebra.items():env[name]=number(scalar(expression,env))
            after={k:number(scalar(e,env)) for k,e in d['transition'].items()}
            check(d['state_constraints'],{**env,**after},'STATE_CONSTRAINT')
            total+=number(scalar(d['stage_objective'],env))
            for name,spec in delays.items():history[name].append(number(scalar(spec['source'],env)))
            result['traces'].append({'step':t,'before':state,'action':action,'delayed':delayed,'after':after,'accumulated_objective':total})
            state=after
            terminal_env={**env,**state}
            stopped=scalar(d['termination'],terminal_env)
            if type(stopped) is not bool:raise ValueError('NONBOOLEAN_TERMINATION')
            if stopped:break
        # Outstanding delay mass must be charged, even when the horizon ends.
        pending={k:sum(w*sum(history[k][-lag:]) for lag,w in spec['kernel']) for k,spec in delays.items()}
        terminal=number(scalar(d['terminal_objective'],terminal_env))
        transit=sum(number(d['terminal_delay_cost'][k])*v for k,v in pending.items())
        if any(d['terminal_delay_cost'][k]<0 for k in pending):raise ValueError('INVALID_TERMINAL_COST')
        result.update(MODEL_EXECUTABLE=True,status='NUMERICALLY_EXECUTABLE',final_state=state,
            pending_delays=pending,terminal_objective=terminal+transit,objective=total+terminal+transit,
            termination='CONDITION' if stopped else 'FINITE_HORIZON',steps=len(result['traces']))
    except (ValueError,TypeError,KeyError,IndexError,SyntaxError,ZeroDivisionError,OverflowError) as exc:
        result['errors']=[str(exc)]
    return result
