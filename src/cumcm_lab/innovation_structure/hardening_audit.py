"""Reproducible, bounded official-data audit for 2018-B and 2011-B only.

Run with --output NEW_DIRECTORY --xls ORIGINAL_XLS --xlsx FRESH_CONVERSION.
Does not modify releases, prior runs, or scientific source data.
"""
from __future__ import annotations
import argparse
import csv
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

from .hardening_rgv import Rules, POLICIES, simulate, verify_trace
from .hardening_police import compare, independent_coverage_check, distances
from ..runtime.resources import locate_bundle_root

POLICE_HASH = '708adfaa734b093d2ea94927d17e5fa7071ed79dd6ab838a8242d42664600e66'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return 'UNREACHABLE'
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(data), ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def official_rgv(root: Path) -> tuple[list[Rules], dict]:
    a = root/'knowledge/cumcm-history/documents/FILE-b59ec7073bb6423f.json'
    b = root/'knowledge/cumcm-history/documents/FILE-e98533d788096c8f.json'
    text = json.loads(a.read_text(encoding='utf-8'))['text']
    rows = [line.split(' | ') for line in text.splitlines() if ' | ' in line][1:]
    assert len(rows) == 9 and all(len(r) == 4 for r in rows)
    nums = [[float(x) for x in row[1:]] for row in rows]
    rules = [Rules((0, nums[0][i], nums[1][i], nums[2][i]), *(nums[j][i] for j in range(3, 9))) for i in range(3)]
    identity = {'status': 'CONFIRMED_LOCAL_OFFICIAL_EXTRACT', 'statement': str(a), 'statement_sha256': sha(a),
                'workflow': str(b), 'workflow_sha256': sha(b),
                'parameters': [{'name': row[0], 'values': row[1:], 'source': 'statement Table 1 row '+str(i+2), 'unit': 'second'} for i, row in enumerate(rows)],
                'cnc_count': {'value': 8, 'source': 'workflow section 2'},
                'horizon_seconds': {'value': 28800, 'source': 'statement Table 1 note: 8 hours'},
                'fixed_tools': {'value': True, 'source': 'workflow section 2(1)'},
                'positions': {'value': [0,0,1,1,2,2,3,3], 'source': 'workflow section 2 and initial position section 3(1)'},
                'serial_rgv_actions': {'value': True, 'source': 'workflow section 2(2)'},
                'finished_definition': {'value': 'stage2 complete, unloaded and cleaned by shift end', 'source': 'workflow section 1 and 3(4)'},
                'policy_restrictions': ['one carried semi-finished part; no external buffer', 'paired load/unload only; no terminal unload-only optimization', 'atomic load/unload completion; processing overlaps subsequent cleaning', 'reserve return-to-origin time within shift', 'normal operation only; official 1% failures NOT evaluated'],
                'cleaning_convention': 'finished credited at end of stated cleaning service; last-piece conveyor/tank micro-timing not separately specified in extracted timings'}
    return rules, identity


def ledger(insight: str, formalization: str, supplement: str) -> dict:
    return {'raw_insight': insight, 'sha256': hashlib.sha256(insight.encode()).hexdigest(),
            'items': [{'id': 'U-CORE', 'origin': 'HUMAN_SEEDED', 'text': insight},
                      {'id': 'F-MODEL', 'origin': 'AI_FORMALIZATION', 'text': formalization},
                      {'id': 'S-POLICY', 'origin': 'AI_SUPPLEMENT', 'text': supplement}],
            'LITERATURE_SUPPORTED': [], 'literature_note': 'No novelty claim or external literature support asserted.'}


def rgv_audit(root: Path, out: Path) -> dict:
    rules, official = official_rgv(root)
    write(out/'OFFICIAL_RULES.json', official)
    write(out/'INNOVATION_LEDGER.json', ledger('先保证基本可行和设备供给，再补当前生产链中的等待和空闲缺口。',
        'part-conserving fixed-tool event simulation; B3 idle age minus 0.15 travel',
        'B4 capacity bottleneck weights 120/40, downstream weights 200/100 and 0.5 future availability penalty; no tuning on these runs'))
    model = {'S': {'RGV': ['position', 'available_time', 'current_action', 'carried_part'],
                   'CNC': ['position', 'stage', 'status', 'remaining_time', 'current_part'],
                   'parts': ['raw', 'stage1_processing', 'semi_finished', 'waiting_transport', 'stage2_processing', 'finished'],
                   'system': ['current_time', 'pending_stage1', 'pending_stage2', 'finished_products', 'queue_state', 'bottleneck_state']},
             'O': 'known CNC ready times, tool assignments, part ownership and clock',
             'A': ['wait', 'move', 'load raw material', 'unload stage1', 'transport semi-finished', 'load stage2', 'unload final product', 'cleaning'],
             'T': 'paired atomic load/unload; each new CNC part starts processing at service end; stage1 unloaded part is carried to fixed stage2 CNC; final cleaning increments output',
             'C': official['policy_restrictions'], 'J': 'maximize finished_products; other metrics diagnostic only',
             'tau': '8 hours with RGV returned to origin', 'Pi': 'independent action replay and conserved part identities',
             'bottleneck_definitions': 'stage-specific integrated empty-machine time (starvation exposure) and completed-part machine time (congestion exposure); service time included as nonprocessing, not causal attribution',
             'scoring': 'B3=wait_age - 0.15*travel. B4 adds stage capacity and downstream completion-time terms. All methods share physical action feasibility and configurations.'}
    write(out/'RGV_TWO_STAGE_STRUCTURAL_MODEL.json', model)
    rows, checks = [], []
    def execute(label, r, stages, two=True, horizon=28800):
        for policy, omit in [(p, '') for p in POLICIES] + [('B4_bottleneck', o) for o in ('bottleneck','downstream','travel','wait')]:
            start = time.perf_counter()
            result = simulate(r, stages, policy=policy, horizon=horizon, two_stage=two, omit=omit)
            runtime = time.perf_counter()-start
            check = verify_trace(result, r)
            if check['status'] != 'PASS':
                raise ValueError(check)
            key = label+'-'+policy+('-no_'+omit if omit else '')
            write(out/'traces'/f'{key}.json', {**result, 'rules': asdict(r), 'verification': check})
            rows.append({'case': label, 'policy': policy, 'omit': omit, 'configuration': list(stages),
                         'horizon': horizon, 'two_stage': two, 'runtime_seconds': runtime,
                         **result['metrics'], 'trace': f'traces/{key}.json'})
            checks.append(check)
    execute('debug4', rules[0], (1,2,1,2), horizon=3600)
    for group, r in enumerate(rules, 1):
        execute(f'official_g{group}_single', r, (1,)*8, False)
        execute(f'official_g{group}_two_balanced', r, (1,2)*4)
        # Fixed engineering allocation from processing-time ratio, shared by every policy.
        count = max(1, min(7, round(8*r.first/(r.first+r.second))))
        config = tuple(1 if i in (0,2,4,6,1,3,5,7)[:count] else 2 for i in range(8))
        if config != (1,2)*4:
            execute(f'official_g{group}_two_capacity', r, config)
    execute('stress_stage1_slow', replace(rules[0], first=4000), (1,2)*4)
    execute('stress_stage2_slow', replace(rules[0], second=4000), (1,2)*4)
    execute('stress_long_travel', replace(rules[0], move=(0,200,330,460)), (1,2)*4)
    execute('stress_short_process', replace(rules[0], first=20, second=20), (1,2)*4)
    execute('stress_severe_imbalance', rules[0], (1,2,2,2,2,2,2,2))
    write(out/'RESULTS.json', rows)
    with (out/'BASELINE_ABLATION.csv').open('w',encoding='utf-8',newline='') as f:
        fields = ['case','policy','omit','finished_products','stage1_completed','stage2_completed','rgv_service_count','idle_time','blocking_time','starvation_time','travel_time','runtime_seconds']
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader(); writer.writerows(rows)
    official_rows = [r for r in rows if r['case'].startswith('official') and r['two_stage'] and not r['omit']]
    cases = sorted({r['case'] for r in official_rows})
    comparisons = []
    for case in cases:
        rs = [r for r in official_rows if r['case'] == case]
        baseline = max(r['finished_products'] for r in rs if r['policy'] in POLICIES[:3])
        comparisons.append({'case': case, 'best_baseline': baseline,
                            'B3': next(r['finished_products'] for r in rs if r['policy'] == 'B3_human'),
                            'B4': next(r['finished_products'] for r in rs if r['policy'] == 'B4_bottleneck')})
    weak = []
    for case in sorted({r['case'] for r in rows}):
        rs = [r for r in rows if r['case'] == case and not r['omit']]
        best = max(r['finished_products'] for r in rs if r['policy'] in POLICIES[:3])
        for r in rs:
            if r['policy'] in POLICIES[3:] and r['finished_products'] < best:
                weak.append({'case': case, 'policy': r['policy'], 'finished_products': r['finished_products'], 'best_baseline': best})
    write(out/'FAILURE_CASES.json', weak)
    wins = sum(c['B3'] > c['best_baseline'] for c in comparisons)
    losses = sum(c['B3'] < c['best_baseline'] for c in comparisons)
    verdict = 'SUPPORTED' if wins and not losses else 'PARTIALLY_SUPPORTED' if wins or any(c['B3']==c['best_baseline'] for c in comparisons) else 'NOT_SUPPORTED'
    result = {'comparisons': comparisons, 'verdict': verdict, 'runs': len(rows), 'trace_checks': len(checks),
              'weak_cases': weak, 'rules': official, 'scope': 'full scale normal operation; restricted no-buffer policy family; not global scheduling optimum'}
    write(out/'AUDIT.json',result)
    return result


def police_audit(root: Path, out: Path, xls: Path, xlsx: Path) -> dict:
    identity = {'source': str(xls), 'source_hash': sha(xls), 'expected_source_hash': POLICE_HASH,
                'converted_source': str(xlsx), 'converted_sha256': sha(xlsx)}
    if identity['source_hash'] != POLICE_HASH:
        identity['status'] = 'AMBIGUOUS'
        write(out/'CUMCM_2011B_OFFICIAL_IDENTITY.json', identity)
        return {'status': 'AMBIGUOUS', 'full_network': 'NOT_COMPLETED'}
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    sheets = [list(s.values) for s in wb]
    nodes = {int(r[0]): (float(r[1]), float(r[2]), float(r[4])) for r in sheets[0][1:] if r[3]=='A'}
    roads = sorted({tuple(sorted((int(r[0]),int(r[1])))) for r in sheets[1][1:] if isinstance(r[0],(int,float)) and r[0] in nodes and r[1] in nodes})
    platforms = [int(r[1]) for r in sheets[2][1:] if isinstance(r[0], str) and r[0].startswith('A')]
    assert len(nodes)==92 and len(platforms)==20
    notes = ' '.join(str(v) for row in sheets[0] for v in row if v is not None)
    assert '1毫米对应100米' in notes and '坐标的长度单位为毫米' in notes
    graph = {i: {} for i in nodes}
    for u,v in roads:
        graph[u][v] = graph[v][u] = math.hypot(nodes[u][0]-nodes[v][0],nodes[u][1]-nodes[v][1])*.1
    identity.update(status='CONFIRMED',node_count=len(nodes),edge_count=len(roads),platform_count=len(platforms),
                    coordinate_source=wb.sheetnames[0]+' A:E; G9:G10 scale notes', road_source=wb.sheetnames[1]+' A:B', platform_source=wb.sheetnames[2]+' A:B',
                    domain='A-district induced official graph; not all-city 582-node problem',
                    distance='Euclidean road segment lengths between official linked endpoints, summed by shortest path; 0.1 km per coordinate unit',
                    response_speed='60 km/h from official problem statement; 3 min = 3 km')
    write(out/'CUMCM_2011B_OFFICIAL_IDENTITY.json',identity)
    write(out/'OFFICIAL_GRAPH.json',{'nodes': nodes,'edges': [(u,v,graph[u][v]) for u,v in roads], 'platforms': platforms})
    write(out/'INNOVATION_LEDGER.json',ledger('不要遍历所有候选节点，只保留真正决定覆盖边界的关键路口。',
        'uncovered-demand boundary filter and equal-cost coverage-set dominance',
        'deterministic tie breaks, revalidate after graph/radius/demand change; no centrality-based cutoff'))
    results = {}
    for budget in range(2,6):
        results[f'official_budget{budget}'] = compare(graph,platforms,budget=budget)
    base = results['official_budget3']
    frozen = base['critical_candidates']
    results['radius_reduced'] = compare(graph,platforms,radius=1.5,budget=3,frozen_candidates=frozen)
    # Find actual articulation, not an invented bridge label.
    cuts = []
    for cut in nodes:
        reduced = {u:{v:w for v,w in nbr.items() if v!=cut} for u,nbr in graph.items() if u!=cut}
        d = distances(reduced,next(iter(reduced)))
        if any(not math.isfinite(v) for v in d.values()):
            cuts.append(cut)
    cut = next((u for u in cuts if u not in platforms), cuts[0] if cuts else None)
    if cut is not None:
        g = {u:{v:w for v,w in nbr.items() if v!=cut} for u,nbr in graph.items() if u!=cut}
        ex = [i for i in platforms if i!=cut]
        results['bridge_node_removed'] = compare(g,ex,budget=3,frozen_candidates=frozen)
        results['bridge_node_removed']['removed_node'] = cut
    hotspot = max(base['holes_before'], key=lambda i:nodes[i][2])
    g = {u:{v:w for v,w in nbr.items() if u!=hotspot and v!=hotspot} for u,nbr in graph.items()}
    results['road_disconnection'] = compare(g,platforms,budget=3,frozen_candidates=frozen)
    results['road_disconnection']['isolated_node'] = hotspot
    demand = {i:(100.0 if i==hotspot else nodes[i][2]) for i in nodes}
    results['hotspot_shifted'] = compare(graph,platforms,budget=3,demand=demand,frozen_candidates=frozen)
    # Extra harsh radius explicitly demonstrates stale compression's weak regime.
    results['radius_severe_stale'] = compare(graph,platforms,radius=.1,budget=5,frozen_candidates=frozen)
    for name,r in results.items():
        if name == 'bridge_node_removed':
            gcheck = {u:{v:w for v,w in nbr.items() if v!=cut} for u,nbr in graph.items() if u!=cut}
            excheck = [i for i in platforms if i!=cut]
        elif name == 'road_disconnection':
            gcheck = {u:{v:w for v,w in nbr.items() if u!=hotspot and v!=hotspot} for u,nbr in graph.items()}
            excheck = platforms
        else:
            gcheck,excheck = graph,platforms
        r['independent_floyd_warshall_check'] = independent_coverage_check(gcheck,excheck,r)
        assert r['independent_floyd_warshall_check']
    write(out/'RESULTS.json',results)
    result = {'status':'CONFIRMED','identity':identity,'results':results,
              'verdict': 'SUPPORTED' if all(r['coverage_preserved'] for r in results.values()) else 'PARTIALLY_SUPPORTED',
              'compression_ratio':base['variants']['REDUCED_CRITICAL_SET_GREEDY']['compression_ratio'],
              'coverage_preserved':base['coverage_preserved'], 'articulation_nodes':cuts,
              'limitations': ['dominance preserves available cover options, not identical greedy trajectories, optimality or response-distance tie quality',
                             'candidate sets are invalidated by graph/radius/existing-platform changes',
                             'covers nodes only; workload fairness, exit blocking and all-city pursuit are out of this subproblem']}
    write(out/'AUDIT.json',result)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--xls', type=Path, required=True)
    parser.add_argument('--xlsx', type=Path, required=True)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True,exist_ok=False)
    root = locate_bundle_root(start=__file__)
    write(args.output/'experiment.json',{'status':'pending','command':sys.argv,'python':sys.version,'platform':platform.platform(),
          'source_hashes':{p.name:sha(p) for p in Path(__file__).parent.glob('hardening_*.py')}, 'bank':'predeclared deterministic audit; no statistical holdout or probability claim'})
    snapshots = args.output/'source-snapshots'
    snapshots.mkdir()
    for p in Path(__file__).parent.glob('hardening_*.py'):
        (snapshots/p.name).write_bytes(p.read_bytes())
    try:
        b = rgv_audit(root,args.output/'2018b')
        a = police_audit(root,args.output/'2011b',args.xls,args.xlsx)
        write(args.output/'RESULTS.json',{'rgv':b,'police':a,'status':'RAN'})
        write(args.output/'completion.json',{'status':'succeeded','exit_code':0})
        print(json.dumps({'rgv_verdict':b['verdict'],'rgv_comparisons':b['comparisons'],'rgv_runs':b['runs'],
                          'police_identity':a['status'],'police_verdict':a.get('verdict'),'compression_ratio':a.get('compression_ratio')}))
    except Exception as exc:
        write(args.output/'completion.json',{'status':'failed','exit_code':1,'error':repr(exc)})
        raise
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
