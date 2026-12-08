"""Finite-horizon RGV simulation with fixed tools and conserved part identities.

Rules are injected from the official statement, never inferred from a policy.
The no-buffer policy carries at most one intermediate part between CNCs.
Load/unload is atomic at its completion; processing overlaps RGV cleaning.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import math


@dataclass(frozen=True)
class Rules:
    move: tuple[float, ...]
    single: float
    first: float
    second: float
    odd: float
    even: float
    wash: float


POLICIES = ('B0_fixed', 'B1_nearest_ready', 'B2_longest_wait', 'B3_human', 'B4_bottleneck')


def simulate(rules: Rules, stages: tuple[int, ...], *, policy: str,
             horizon: float = 28800, omit: str = '', two_stage: bool = True,
             demand_only: bool = True, travel_weight: float = 0.15) -> dict[str, Any]:
    if policy not in POLICIES or omit not in ('', 'bottleneck', 'downstream', 'travel', 'wait'):
        raise ValueError('UNKNOWN_POLICY_OR_ABLATION')
    if not 2 <= len(stages) <= 8 or any(s not in (1, 2) for s in stages):
        raise ValueError('INVALID_CNC_CONFIGURATION')
    if two_stage and set(stages) != {1, 2}:
        raise ValueError('BOTH_STAGES_REQUIRED')
    if not two_stage and set(stages) != {1}:
        raise ValueError('SINGLE_STAGE_CONFIGURATION')
    if not math.isfinite(horizon) or horizon <= 0:
        raise ValueError('INVALID_HORIZON')
    if len(rules.move) != 4 or rules.move[0] != 0 or any(not math.isfinite(x) or x < 0 for x in rules.move):
        raise ValueError('INVALID_MOVE_TIMES')
    if any(not math.isfinite(x) or x <= 0 for x in (rules.single, rules.first, rules.second, rules.odd, rules.even, rules.wash)):
        raise ValueError('INVALID_PROCESS_TIMES')
    n = len(stages)
    ready = [0.0] * n
    part: list[int | None] = [None] * n
    records: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    t, pos, cursor = 0.0, 0, 0
    carried = None
    service_count = 0
    cycles = [0] * n
    idle = [0.0] * n
    blocking = [0.0] * n
    starvation = [0.0] * n
    bottleneck = {'stage1_starvation': 0.0, 'stage1_congestion': 0.0,
                  'stage2_starvation': 0.0, 'stage2_congestion': 0.0}

    def advance(end: float, action: str, cnc: int | None = None, **extra: Any) -> None:
        nonlocal t
        assert t <= end <= horizon
        # Split at completion events to integrate queue-state exposure exactly.
        knots = sorted({t, end, *(x for x in ready if t < x < end)})
        for left, right in zip(knots, knots[1:]):
            states = ['processing' if ready[i] > left else ('blocked' if part[i] is not None else 'empty') for i in range(n)]
            for i, state in enumerate(states):
                if state != 'processing':
                    idle[i] += right-left
                    if state == 'blocked':
                        blocking[i] += right-left
                    else:
                        starvation[i] += right-left
                key = f'stage{stages[i]}_' + ('congestion' if state == 'blocked' else 'starvation')
                if state != 'processing':
                    bottleneck[key] += right-left
        actions.append(dict(start=t, end=end, action=action, cnc=cnc, position=pos, **extra))
        t = end

    while t < horizon:
        feasible = [i for i in range(n) if (not two_stage or (stages[i] == 1 and carried is None) or (stages[i] == 2 and carried is not None))]
        # Arrival-aware future availability is common to all policies for fairness.
        def arrival(i: int) -> float:
            return max(t + rules.move[abs(pos-i//2)], ready[i])
        def cost(i: int) -> float:
            return rules.odd if i % 2 == 0 else rules.even
        available = [i for i in feasible if ready[i] <= t]
        pool = (available or feasible) if demand_only else feasible
        if policy == 'B0_fixed':
            chosen = min(pool, key=lambda i: (i-cursor) % n)
        elif policy == 'B1_nearest_ready':
            chosen = min(pool, key=lambda i: (arrival(i), i))
        elif policy == 'B2_longest_wait':
            chosen = min(pool, key=lambda i: (ready[i], rules.move[abs(pos-i//2)], i))
        else:
            def score(i: int) -> float:
                wait = max(0.0, t-ready[i]) if omit != 'wait' else 0.0
                travel = rules.move[abs(pos-i//2)] if omit != 'travel' else 0.0
                value = wait - travel_weight * travel
                if policy == 'B4_bottleneck' and two_stage:
                    # All additions are AI_SUPPLEMENT; coefficients preregistered.
                    if omit != 'bottleneck':
                        capacity1 = stages.count(1)/rules.first
                        capacity2 = stages.count(2)/rules.second
                        slow = 1 if capacity1 < capacity2 else 2
                        value += (120.0 if stages[i] == slow else 40.0) * (1.0 if part[i] is not None else 0.5)
                    if omit != 'downstream' and stages[i] == 1 and part[i] is not None:
                        destination = min(max(arrival(i)+cost(i)+rules.move[abs(i//2-j//2)], ready[j])
                                          for j in range(n) if stages[j] == 2)
                        value += 200.0 - 0.5 * (destination-t)
                    elif omit != 'downstream' and stages[i] == 2:
                        value += 200.0 if part[i] is not None else 100.0
                return value
            chosen = max(pool, key=lambda i: (score(i), -i))
        move = rules.move[abs(pos-chosen//2)]
        end_service = max(t+move, ready[chosen]) + cost(chosen)
        # Reserve travel home and, when unloading a final part, complete cleaning.
        final_unload = part[chosen] is not None and (not two_stage or stages[chosen] == 2)
        if end_service + (rules.wash if final_unload else 0) + rules.move[chosen//2] > horizon:
            break
        if move:
            advance(t+move, 'move', chosen, destination=chosen//2, carried=carried)
        pos = chosen//2
        if ready[chosen] > t:
            advance(ready[chosen], 'wait', chosen, carried=carried)
        old = part[chosen]
        new = carried if two_stage and stages[chosen] == 2 else len(records)
        if not two_stage or stages[chosen] == 1:
            records.append({'id': new, 'stage1_cnc': chosen, 'stage1_load': end_service,
                            'stage1_done': end_service+(rules.first if two_stage else rules.single)})
        else:
            assert new is not None
            records[new].update(stage2_cnc=chosen, stage2_load=end_service, stage2_done=end_service+rules.second)
        advance(end_service, 'load_unload', chosen, unloaded=old, loaded=new, stage=stages[chosen])
        service_count += 1
        cycles[chosen] += 1
        if old is not None:
            records[old][f'stage{stages[chosen]}_unload'] = t
        part[chosen] = new
        ready[chosen] = t + (rules.second if stages[chosen] == 2 else rules.first if two_stage else rules.single)
        if two_stage:
            carried = old if stages[chosen] == 1 else None
        if final_unload:
            advance(t+rules.wash, 'cleaning', chosen, part=old)
            records[old]['finished'] = t
        cursor = (chosen+1) % n
    if pos:
        advance(t+rules.move[pos], 'return_home', destination=0, carried=carried)
        pos = 0
    if t < horizon:
        advance(horizon, 'wait_shift_end', carried=carried)
    metrics = {
        'stage1_completed': sum(p['stage1_done'] <= horizon for p in records),
        'stage2_completed': sum(p.get('stage2_done', math.inf) <= horizon for p in records),
        'finished_products': sum(p.get('finished', math.inf) <= horizon for p in records),
        'rgv_service_count': service_count, 'machine_cycles': cycles,
        'idle_time': sum(idle), 'blocking_time': sum(blocking), 'starvation_time': sum(starvation),
        'travel_time': sum(a['end']-a['start'] for a in actions if a['action'] in ('move', 'return_home')),
        'bottleneck_state_time': bottleneck,
        'pending_stage1': sum(stages[i] == 1 and ready[i] <= horizon for i in range(n)),
        'pending_stage2': sum(stages[i] == 2 and ready[i] <= horizon for i in range(n)),
        'queue_state': {'carried_semi_finished': carried, 'cnc_parts': part},
    }
    result = dict(policy=policy, omit=omit, horizon=horizon, stages=stages, two_stage=two_stage,
                  metrics=metrics, parts=records, actions=actions,
                  state={'rgv': {'position': pos, 'available_time': t, 'current_action': 'shift_end'},
                         'cnc': [{'position': i//2, 'stage': stages[i], 'status': 'processing' if ready[i] > t else 'waiting_transport' if part[i] is not None else 'empty',
                                  'remaining_time': max(0, ready[i]-t), 'current_part': part[i]} for i in range(n)]})
    return result


def verify_trace(result: dict[str, Any], rules: Rules) -> dict[str, Any]:
    """Independent replay of physical actions; no policy or simulator helper used."""
    errors: list[str] = []
    stages, horizon = result['stages'], result['horizon']
    two = result['two_stage']
    machine: dict[int, tuple[int, float]] = {}
    part_stage: dict[int, int] = {}
    carried = None
    unwashed = None
    finished: set[int] = set()
    clock = 0.0
    pos = 0
    services = 0
    replay_parts: dict[int, dict[str, Any]] = {}
    replay_cycles = [0]*len(stages)
    for a in result['actions']:
        try:
            assert a['start'] == clock and a['end'] >= clock and a['end'] <= horizon
            assert a['position'] == pos
            duration = a['end']-a['start']
            kind = a['action']
            if kind in ('move', 'return_home'):
                assert unwashed is None
                assert duration == rules.move[abs(pos-a['destination'])]
                pos = a['destination']
            elif kind == 'load_unload':
                i, new, old = a['cnc'], a['loaded'], a['unloaded']
                assert pos == i//2 and unwashed is None
                assert duration == (rules.odd if i % 2 == 0 else rules.even)
                assert a['stage'] == stages[i]
                prior = machine.get(i)
                assert (prior[0] if prior else None) == old
                assert prior is None or prior[1] <= a['start']
                if two and stages[i] == 2:
                    assert new == carried and new is not None and part_stage[new] == 1
                    carried = None
                    part_stage[new] = 2
                else:
                    assert carried is None and new not in part_stage
                    part_stage[new] = 1
                if old is not None:
                    if two and stages[i] == 1:
                        carried = old
                    else:
                        unwashed = old
                process = rules.second if stages[i] == 2 else rules.first if two else rules.single
                stage = stages[i]
                row = replay_parts.setdefault(new, {'id': new})
                row.update({f'stage{stage}_cnc': i, f'stage{stage}_load': a['end'], f'stage{stage}_done': a['end']+process})
                if old is not None:
                    replay_parts[old][f'stage{stage}_unload'] = a['end']
                machine[i] = (new, a['end']+process)
                services += 1
                replay_cycles[i] += 1
            elif kind == 'cleaning':
                assert a['part'] == unwashed and unwashed is not None and duration == rules.wash
                assert unwashed not in finished
                finished.add(unwashed)
                replay_parts[unwashed]['finished'] = a['end']
                unwashed = None
            else:
                assert kind in ('wait', 'wait_shift_end') and unwashed is None
            clock = a['end']
        except (AssertionError, KeyError, TypeError):
            errors.append(f'INVALID_ACTION:{a}')
            break
    if clock != horizon or pos != 0:
        errors.append('SHIFT_OR_RETURN_INVALID')
    if len(finished) != result['metrics']['finished_products'] or services != result['metrics']['rgv_service_count']:
        errors.append('METRIC_MISMATCH')
    if {p['id'] for p in result['parts'] if 'finished' in p} != finished:
        errors.append('PART_LEDGER_MISMATCH')
    if result['parts'] != [replay_parts[k] for k in sorted(replay_parts)]:
        errors.append('PART_TIMING_MISMATCH')
    metrics = result['metrics']
    for stage in (1, 2):
        completed = sum(p.get(f'stage{stage}_done', math.inf) <= horizon for p in replay_parts.values())
        if metrics[f'stage{stage}_completed'] != completed:
            errors.append(f'STAGE{stage}_COUNT_MISMATCH')
    if metrics['machine_cycles'] != replay_cycles:
        errors.append('MACHINE_CYCLES_MISMATCH')
    return {'status': 'PASS' if not errors else 'FAIL', 'errors': errors,
            'replayed_finished_products': len(finished), 'replayed_services': services}
