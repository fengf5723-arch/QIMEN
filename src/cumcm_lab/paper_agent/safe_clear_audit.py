"""Read-only independent audit of saved convex-envelope clearance events.

Uses serialized polygons and world positions only. No policy, belief, hull,
minimum-circle, or production certificate function is imported or executed.
"""
from __future__ import annotations
import hashlib
import json
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

CERTIFIED_PURPOSES = frozenset({"clear_region", "shared_clear", "certified_clear", "guaranteed_clear"})
PROBE_PURPOSES = frozenset({"value_clear", "finite_fallback"})


def _point(p: Any) -> tuple[Decimal, Decimal]:
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise ValueError("invalid point")
    q = tuple(Decimal(str(v)) for v in p)
    if not all(v.is_finite() for v in q):
        raise ValueError("nonfinite point")
    return q


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _distance2(a, b):
    return (a[0]-b[0])**2 + (a[1]-b[1])**2


def check_saved_polygon(*, polygon: list, clear_point: list, truth: list,
                        tolerance_m: str = "0.0000001") -> dict[str, Any]:
    """Audit all vertices of the convex hull of saved vertices at Decimal precision 60.

    Convex-hull semantics plus convexity of squared distance makes the vertex maximum an
    exhaustive bound, not sampling. Roundoff bands are NOT_CHECKABLE, never
    silently promoted to strict distance <= 20 certificates.
    """
    with localcontext() as ctx:
        ctx.prec = 60
        try:
            vertices = [_point(v) for v in polygon]
            if len(vertices) > 1 and vertices[0] == vertices[-1]:
                vertices.pop()
            q, g = _point(clear_point), _point(truth)
            eps = Decimal(tolerance_m)
            if len(set(vertices)) < 3 or eps < 0 or not eps.is_finite():
                raise ValueError("empty/degenerate polygon or invalid tolerance")
            # Production's declared object is conv(saved vertices), independent
            # of vertex order. Enumerate supporting lines, not production hulls.
            vertices = list(dict.fromkeys(vertices))
            signed_distances = []
            for i, a in enumerate(vertices):
                for b in vertices[i+1:]:
                    sides = [_cross(a, b, v) for v in vertices]
                    if min(sides) >= 0:
                        signed_distances.append(_cross(a, b, g)/_distance2(a, b).sqrt())
                    if max(sides) <= 0:
                        signed_distances.append(-_cross(a, b, g)/_distance2(a, b).sqrt())
            if not signed_distances or all(_cross(vertices[0], vertices[1], v) == 0 for v in vertices):
                raise ValueError("degenerate hull requires a lower-dimensional certificate")
            min_signed = min(signed_distances)
            max_squared = max(_distance2(q, v) for v in vertices)
            actual_squared = _distance2(q, g)
            def radius_state(squared):
                return "VERIFIED" if squared <= 400 else "FAILED" if squared > (20+eps)**2 else "NOT_CHECKABLE"
            containment = "VERIFIED" if min_signed >= 0 else "FAILED" if min_signed < -eps else "NOT_CHECKABLE"
            states = {"A_truth_in_outer_envelope": containment,
                      "B_all_envelope_points_within_20": radius_state(max_squared),
                      "C_actual_source_within_20": radius_state(actual_squared),
                      "D_separate_implementation": "VERIFIED"}
            status = "FAILED" if "FAILED" in states.values() else "NOT_CHECKABLE" if "NOT_CHECKABLE" in states.values() else "VERIFIED"
            return {"status": status, "checks": states, "vertices_checked": len(vertices),
                    "minimum_signed_edge_distance_m": str(min_signed),
                    "max_vertex_distance_squared_m2": str(max_squared),
                    "actual_distance_squared_m2": str(actual_squared),
                    "tolerance_m": str(eps), "roundoff_policy": "uncertain band is NOT_CHECKABLE"}
        except (ValueError, TypeError, ArithmeticError) as exc:
            return {"status": "NOT_CHECKABLE", "reason": str(exc)}


def audit_saved_runs(evidence_root: Path) -> dict[str, Any]:
    """Audit every clear action in the supplied paired-results six-world cohort."""
    import csv
    root = Path(evidence_root)
    paired = root / "paired-results.csv"
    support = root / "supporting"
    inputs: dict[str, str] = {}
    def read(path: Path) -> str:
        data = path.read_bytes(); inputs[str(path)] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8-sig")
    cohort = list(csv.DictReader(read(paired).splitlines()))
    if len(cohort) != 6 or len({r["world"] for r in cohort}) != 6:
        raise ValueError("EXPECTED_FIXED_SIX_WORLD_COHORT")
    events, excluded, gaps = [], [], []
    for entry in cohort:
        name = entry["world"]
        world = json.loads(read(support / "worlds" / (name + ".json")))
        sources = {s["channel"]: s for s in world["sources"]}
        if len(sources) != len(world["sources"]):
            raise ValueError("DUPLICATE_SOURCE_CHANNEL")
        for depth in (1, 4):
            run_id = f"paired-experiment-{name}-h{depth}"
            trace = support / "modeling-handoff" / run_id / "trace.jsonl"
            if not trace.is_file():
                gaps.append({"run_id": run_id, "status": "NOT_CHECKABLE", "reason": "MISSING_TRACE"}); continue
            latest = {}
            previous_step = -1
            for line_no, text in enumerate(read(trace).splitlines(), 1):
                row = json.loads(text); action = row["action"]
                if row["step"] <= previous_step:
                    raise ValueError("NON_MONOTONE_TRACE")
                previous_step = row["step"]
                for item in action.get("audit") or []:
                    latest[item["channel"]] = item["belief"]
                if action.get("action") != "clear":
                    continue
                event = {"event_id": f"{run_id}:{row['step']}", "run_id": run_id, "world": name,
                         "depth": depth, "step": row["step"], "trace_line": line_no,
                         "trace_path": str(trace), "channel": action.get("channel"),
                         "clear_point": action.get("point"), "purpose": action.get("purpose"),
                         "observation": row.get("observation")}
                purpose = action.get("purpose")
                if purpose in PROBE_PURPOSES:
                    excluded.append({**event, "reason": "explicit probe/fallback, not a safety certificate"}); continue
                if purpose not in CERTIFIED_PURPOSES:
                    events.append({**event, "status": "NOT_CHECKABLE", "reason": "UNKNOWN_CLEAR_PURPOSE"}); continue
                belief = latest.get(action.get("channel"))
                src = sources.get(action.get("channel"))
                if not belief or not src or not action.get("point"):
                    events.append({**event, "status": "NOT_CHECKABLE", "reason": "MISSING_MATCHED_SNAPSHOT_OR_TRUTH"}); continue
                if belief.get("at_action", -1) > row["step"] or belief.get("at_time", -1) > row["state"]["time"]:
                    events.append({**event, "status": "NOT_CHECKABLE", "reason": "FUTURE_SNAPSHOT"}); continue
                if belief.get("C_nonempty") is not True:
                    events.append({**event, "status": "NOT_CHECKABLE", "reason": "MISSING_CERTIFICATE_METADATA"}); continue
                result = check_saved_polygon(polygon=belief.get("poly") or [], clear_point=action["point"], truth=src["position"])
                events.append({**event, **result, "actual_source_position": src["position"],
                    "snapshot_at_action": belief.get("at_action"), "snapshot_at_time": belief.get("at_time"),
                    "snapshot_sha256": hashlib.sha256(json.dumps(belief, sort_keys=True).encode()).hexdigest(),
                    "certificate_metadata": {k: belief.get(k) for k in ("C_nonempty", "rho", "found", "cleared", "absent")}})
    counts = Counter(e["status"] for e in events)
    verdict = "FAIL" if counts["FAILED"] else "PARTIAL" if gaps or counts["NOT_CHECKABLE"] or not events else "PASS"
    return {"schema_version": 1, "SAFE_CLEAR_INDEPENDENT_CHECK": verdict,
            "counts": dict(counts), "events": events, "excluded_probe_events": excluded,
            "gaps": gaps, "inputs_sha256": inputs,
            "verification_path": "cumcm_lab.paper_agent.safe_clear_audit:check_saved_polygon",
            "production_path": "clearance_domain.ClearanceDomain / Controller.clear",
            "independent": True, "imports_production_certificate": False,
            "scope": "all saved certified-clear events, both depths, fixed six worlds; not arbitrary future runs"}
