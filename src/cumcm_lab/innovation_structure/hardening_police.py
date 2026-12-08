"""Coverage-boundary candidate reduction on an explicitly supplied road graph."""
from __future__ import annotations

import heapq
import math
import time
from typing import Any


def distances(graph: dict[int, dict[int, float]], start: int) -> dict[int, float]:
    d = {i: math.inf for i in graph}
    d[start] = 0.0
    q = [(0.0, start)]
    while q:
        value, u = heapq.heappop(q)
        if value != d[u]:
            continue
        for v, weight in graph[u].items():
            if not math.isfinite(weight) or weight <= 0:
                raise ValueError('INVALID_ROAD_DISTANCE')
            candidate = value+weight
            if candidate < d[v]:
                d[v] = candidate
                heapq.heappush(q, (candidate, v))
    return d


def compare(graph: dict[int, dict[int, float]], existing: list[int], *, radius: float = 3,
            budget: int = 3, demand: dict[int, float] | None = None,
            frozen_candidates: list[int] | None = None) -> dict[str, Any]:
    if not existing or any(i not in graph for i in existing) or budget < 0 or radius <= 0:
        raise ValueError('INVALID_COVER_CONFIGURATION')
    started = time.perf_counter()
    ds = {i: distances(graph, i) for i in graph}
    preprocess = time.perf_counter()-started
    balls = {i: {j for j, d in row.items() if d <= radius+1e-10} for i, row in ds.items()}
    base_covered = set().union(*(balls[i] for i in existing))
    holes = set(graph)-base_covered
    candidates = sorted(set(graph)-set(existing))
    weights = demand or dict.fromkeys(graph, 1.0)
    if any(not math.isfinite(weights[i]) or weights[i] < 0 for i in graph):
        raise ValueError('INVALID_DEMAND')

    def reduce(boundary: bool, redundancy: bool) -> list[int]:
        pool = [i for i in candidates if not boundary or holes & balls[i]]
        if redundancy:
            # Equal-cost dominance on initially uncovered demand, no centrality cutoff.
            signatures = {i: holes & balls[i] for i in pool}
            pool = [i for i in pool if not any(signatures[i] < signatures[j] or
                    (signatures[i] == signatures[j] and j < i) for j in pool if j != i)]
        return pool

    def run(pool: list[int]) -> dict[str, Any]:
        then = time.perf_counter()
        remaining, selected = set(holes), []
        pool = list(pool)
        count = len(pool)
        while remaining and pool and len(selected) < budget:
            i = max(pool, key=lambda j: (sum(weights[k] for k in remaining & balls[j]), len(remaining & balls[j]), -j))
            if not remaining & balls[i]:
                break
            selected.append(i)
            remaining -= balls[i]
            pool.remove(i)
        plats = existing+selected
        response = {i: min(ds[p][i] for p in plats) for i in graph}
        return {'candidate_count': count, 'compression_ratio': 1-count/len(candidates) if candidates else 0,
                'selected_platform_count': len(selected), 'selected_platforms': selected,
                'covered_nodes': len(graph)-len(remaining), 'uncovered_nodes': sorted(remaining),
                'max_response_distance_km': max(response.values()),
                'mean_response_distance_km': sum(response.values())/len(response),
                'weighted_covered_demand': sum(weights[i] for i in set(graph)-remaining),
                'runtime_seconds': time.perf_counter()-then,
                'response_by_node_km': response}
    variants = {}
    for name, boundary, redundancy in [('FULL_CANDIDATE_GREEDY', False, False),
                                      ('REDUCED_CRITICAL_SET_GREEDY', True, True),
                                      ('no_boundary_filter', False, True),
                                      ('no_redundancy_pruning', True, False)]:
        then = time.perf_counter()
        pool = reduce(boundary, redundancy)
        reduction_time = time.perf_counter()-then
        variants[name] = run(pool)
        variants[name]['reduction_runtime_seconds'] = reduction_time
        variants[name]['total_runtime_seconds'] = preprocess+reduction_time+variants[name]['runtime_seconds']
    if frozen_candidates is not None:
        variants['STALE_REDUCTION'] = run([i for i in frozen_candidates if i in graph and i not in existing])
    return {'variants': variants, 'critical_candidates': reduce(True, True),
            'holes_before': sorted(holes), 'node_count': len(graph),
            'edge_count': sum(map(len, graph.values()))//2, 'radius_km': radius, 'budget': budget,
            'preprocess_seconds': preprocess,
            'coverage_preserved': variants['FULL_CANDIDATE_GREEDY']['covered_nodes'] == variants['REDUCED_CRITICAL_SET_GREEDY']['covered_nodes'],
            'no_critical_filter': 'NOT_APPLICABLE: boundary and dominance are the actual two components'}


def independent_coverage_check(graph: dict[int, dict[int, float]], existing: list[int], result: dict[str, Any]) -> bool:
    """Floyd-Warshall recomputation independent of Dijkstra and greedy implementation."""
    nodes = sorted(graph)
    idx = {u: i for i, u in enumerate(nodes)}
    n = len(nodes)
    matrix = [[math.inf]*n for _ in nodes]
    for u in nodes:
        matrix[idx[u]][idx[u]] = 0
        for v, w in graph[u].items():
            matrix[idx[u]][idx[v]] = w
    for k in range(n):
        for i in range(n):
            for j in range(n):
                matrix[i][j] = min(matrix[i][j], matrix[i][k]+matrix[k][j])
    for row in result['variants'].values():
        selected = existing+row['selected_platforms']
        response = [min(matrix[idx[p]][idx[u]] for p in selected) for u in nodes]
        holes = [u for u, d in zip(nodes, response) if d > result['radius_km']+1e-10]
        if holes != row['uncovered_nodes']:
            return False
        for u, d in zip(nodes, response):
            saved = row['response_by_node_km'][u]
            if d != saved and not math.isclose(d, saved, abs_tol=1e-9):
                return False
    return True
