"""Trace every generated paper number to the registered result ledger."""

from __future__ import annotations

import re
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any, Iterable

from ..core.io import atomic_write_json
from ._number_lint_extractors import (
    EXPERIMENT_PATTERN, MULTI_DOT_LITERAL_PATTERN, NUMBER_PATTERN, NUMBER_TRANSLATION,
    PROPRIETARY_CANONICAL_METRICS, STRUCTURAL_REF_PATTERN, UNIT_SUFFIX,
    _canonical_metric, _label, _mask_link_destinations, _matches_binding_target,
    _normalized_number, _number_literal, extract_numbers, labeled_numbers, normalize_unit,
)
from .result_status import INVALID_RESULTS


def source_number_ledger(sources: dict[str, Any]) -> dict[str, Any]:
    """Register original input quantities, never generated or revised prose."""
    claims: list[dict[str, Any]] = []
    bindings: list[dict[str, Any]] = []

    def register(text: str, path: str) -> None:
        items = []
        for token, offset in extract_numbers(text):
            unit_match = UNIT_SUFFIX.match(text, offset + len(token))
            unit = normalize_unit(unit_match[1]) if unit_match else ""
            value = _normalized_number(token)
            if value is None or not value.is_finite():
                translated = token.translate(NUMBER_TRANSLATION).strip()
                if MULTI_DOT_LITERAL_PATTERN.fullmatch(translated):
                    items.append({"source_value": translated, "display_value": token, "rounding_rule": "exact", "source_path": path, "unit": unit})
                continue
            source: int | float | str = int(value) if value == value.to_integral_value() else float(value)
            if Decimal(str(source)) != value:
                source = str(value)
            items.append({"source_value": source, "display_value": token, "rounding_rule": "exact", "source_path": path, "unit": unit})
        if items:
            claims.append({"claim_id": path, "number_evidence": items})

    not_run_exp_ids: set[str] = set()

    def _collect_not_run(node: Any) -> None:
        if isinstance(node, dict):
            for rec in node.get("experiment_records") or []:
                if isinstance(rec, dict) and rec.get("experiment_id"):
                    if str(rec.get("status") or rec.get("verification_status") or "").strip().upper() in INVALID_RESULTS:
                        not_run_exp_ids.add(str(rec["experiment_id"]))
            for child in node.values():
                _collect_not_run(child)
        elif isinstance(node, list):
            for child in node:
                _collect_not_run(child)

    _collect_not_run(sources)

    def walk(value: Any, path: str) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, dict):
            if any(str(value.get(k) or "").strip().upper() in INVALID_RESULTS for k in ("status", "verification_status", "evidence_status")):
                return
            exp_not_run = bool(value.get("experiment_id") and str(value.get("experiment_id")) in not_run_exp_ids)
            if not exp_not_run and re.search(r"/experiment_records/\d+$", path):
                name = value.get("model_name") or value.get("entity") or value.get("label")
                metric = value.get("primary_metric") or value.get("metric_name") or value.get("metric")
                scalar = value.get("metric_value", value.get("result", value.get("value")))
                if isinstance(scalar, dict) and isinstance(metric, str):
                    scalar = scalar.get(metric)
                if name and isinstance(scalar, (int, float, str)):
                    amount = str(scalar)
                    if value.get("unit") in ("%", "％") and not amount.endswith(("%", "％")):
                        amount += "%"
                    if (number := _normalized_number(amount)) is not None and number.is_finite():
                        bindings.append({"name": str(name), "metric": str(metric or ""), "value": str(number)})
            explicit = None if exp_not_run else value.get("number_evidence")
            if isinstance(explicit, list):
                claims.append({"claim_id": value.get("claim_id", path), "number_evidence": explicit})
            bound_prose = "result" in value and any(k in value for k in ("claim", "claim_text", "statement"))
            if bound_prose and not exp_not_run:
                result_items = traced_numbers(source_number_ledger({"result": value["result"]}))
                displays = []
                for key in ("claim", "claim_text", "statement"):
                    raw_s = str(value.get(key) or "")
                    for token, offset in extract_numbers(raw_s):
                        um = UNIT_SUFFIX.match(raw_s, offset + len(token))
                        unit = normalize_unit(um[1]) if um else ""
                        for orig in result_items:
                            orig_chk = lint_text_numbers(f"{orig.get('display_value', '')} {orig.get('unit', '')}", {"claims": [{"number_evidence": [orig]}]})
                            if orig_chk["traced_count"] != 1 or orig_chk["untraced_count"]:
                                continue
                            src_p = str(orig.get("source_path", "input/result"))
                            cand = {**orig, "display_value": token, "rounding_rule": "", "source_path": (path + src_p.removeprefix("input") if src_p.startswith("input/result") else orig["source_path"])}
                            cand.pop("claim_id", None)
                            src_dec = Decimal(str(orig["source_value"]))
                            if unit == normalize_unit(str(orig.get("unit", ""))) and _rendered_number(src_dec, cand, _rounding_spec(cand)) == _normalized_number(token):
                                if src_dec == _normalized_number(token):
                                    cand["rounding_rule"] = "exact"
                                displays.append(cand)
                                break
                if displays:
                    claims.append({"claim_id": value.get("claim_id", path), "number_evidence": displays})
            measurement = not exp_not_run and isinstance(value.get("value"), (int, float)) and not isinstance(value.get("value"), bool)
            if measurement:
                register(str(value["value"]) + str(value.get("unit") or ""), path + "/value")
            skip_keys = {
                "number_evidence", "display_value", "realizations", "boundary_realizations", "rounding_rule",
                "source", "source_path", "source_experiment", "path", "evidence", "required_evidence",
                "scientific_checks", "schema_version", "downstream_references", "provenance",
                "verified_count", "unverified_count", "variable_checks", "constraint_checks",
                "hard_constraint_violations", "unsourced_numbers", "warnings", "modeling_strategy",
            }
            for key, child in value.items():
                if (
                    key in skip_keys or key.startswith("_") or key.endswith(("_id", "_sha256", "_hash", "_at")) or key == "sha256"
                    or (exp_not_run and key in {"result", "metric_value", "max_violation", "value"})
                    or (measurement and key in {"value", "unit"})
                    or ((explicit is not None or bound_prose) and key in {"claim", "claim_text", "statement"})
                    or (key == "values" and isinstance(child, dict) and len(child) > 64)
                ):
                    continue
                walk(child[:50] if (key == "binding_constraints" and isinstance(child, list) and len(child) > 50) else child, f"{path}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}/{index}")
        elif isinstance(value, (int, float, str)):
            register(str(value), path)

    walk(sources, "input")
    return {"claims": claims, **({"bindings": bindings} if bindings else {})}


def traced_numbers(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"claim_id": claim.get("claim_id"), **item}
        for claim in ledger.get("claims", []) if isinstance(claim, dict)
        for item in claim.get("number_evidence", []) if isinstance(item, dict)
    ]


def _rounding_spec(item: dict[str, Any]) -> str:
    rule = str(item.get("rounding_rule", ""))
    if rule == "exact":
        return "exact"
    if rule == "integer":
        return ".0f"
    words = dict(zip("one two three four five six seven eight nine".split(), range(1, 10)))
    declared = re.fullmatch(r"(\w+)_(decimal|decimals|significant_digits)", rule)
    if declared and declared[1] in words:
        sci = "e" in _number_literal(str(item.get("display_value", ""))).lower()
        return f".{words[declared[1]]}{'g' if declared[2] == 'significant_digits' else ('e' if sci else 'f')}"
    lit = _number_literal(str(item.get("display_value", ""))).rstrip("%").lower()
    mantissa = lit.split("e", 1)[0]
    return f".{len(mantissa.split('.', 1)[1]) if '.' in mantissa else 0}{'e' if 'e' in lit else 'f'}"


def _rendered_number(value: Decimal, item: dict[str, Any], spec: str) -> Decimal | None:
    if spec == "exact":
        return value
    pct = str(item.get("display_value", "")).translate(NUMBER_TRANSLATION).endswith("%")
    sign, digits, exponent = value.as_tuple()
    units = Decimal((sign, digits, exponent + (2 if pct else 0)))
    try:
        if item.get("rounding_rule") == "five_significant_digits":
            reg = _normalized_number(str(item.get("display_value", "")))
            rendered = str(int(units)) if units == units.to_integral_value() and value == reg else format(units if abs(units) >= 2**53 else float(units), spec)
        else:
            rendered = format(units if abs(units) >= 2**53 else float(units), spec)
        return _normalized_number(rendered + ("%" if pct else ""))
    except (ValueError, OverflowError, DecimalException):
        return None


def lint_text_numbers(text: str, ledger: dict[str, Any]) -> dict[str, Any]:
    evidence: list[tuple[dict[str, Any], Decimal, Decimal, Decimal, str]] = []
    exact_literals: list[tuple[dict[str, Any], str]] = []
    for item in traced_numbers(ledger):
        display, source_value = str(item.get("display_value", "")), item.get("source_value")
        if isinstance(source_value, bool) or not isinstance(source_value, (int, float, str)):
            continue
        if isinstance(source_value, str):
            ns, nd = source_value.translate(NUMBER_TRANSLATION).strip(), display.translate(NUMBER_TRANSLATION).strip()
            if MULTI_DOT_LITERAL_PATTERN.fullmatch(ns) and nd == ns and str(item.get("rounding_rule", "exact")) in ("", "exact"):
                exact_literals.append((item, ns))
                continue
            if NUMBER_PATTERN.fullmatch(ns) is None:
                continue
        source, display_val = _normalized_number(str(source_value)), _normalized_number(display)
        if source is None or display_val is None or NUMBER_PATTERN.fullmatch(display.translate(NUMBER_TRANSLATION)) is None or not source.is_finite() or not display_val.is_finite():
            continue
        spec = _rounding_spec(item)
        if _rendered_number(source, item, spec) != display_val:
            continue
        if spec == "exact":
            tol = Decimal(0)
        elif spec.endswith("f"):
            tol = Decimal((0, (5,), -int(spec[1:-1]) - 1 - (2 if display.translate(NUMBER_TRANSLATION).endswith("%") else 0)))
        else:
            tol = Decimal((0, (5,), source.adjusted() - (int(spec[1:-1]) + (1 if spec.endswith("e") else 0)))) if source else Decimal(0)
        evidence.append((item, source, display_val, tol, spec))

    masked = _mask_link_destinations(text).replace(r"\%", " %")
    expected: dict[tuple[str, str], set[Decimal]] = {}
    for rec in ledger.get("bindings", []):
        expected.setdefault((_label(rec["name"]), _canonical_metric(rec["metric"])), set()).add(Decimal(rec["value"]))
    known_entities = {m for m, _ in expected}
    labels = labeled_numbers(masked, known_entities=known_entities) if expected else {}
    src_exps = {str(i.get("source_experiment")) for i in ledger.get("claims", []) if isinstance(i, dict) and i.get("source_experiment")}
    for exp in EXPERIMENT_PATTERN.findall(text):
        if exp in src_exps:
            masked = masked.replace(exp, "EXPERIMENT")

    checked, findings, untraced = 0, [], []
    for token, offset in extract_numbers(masked):
        value = _normalized_number(token)
        um = UNIT_SUFFIX.match(masked, offset + len(token))
        unit = normalize_unit(um[1]) if um else ""
        matched = next((it for it, _, _, _, _ in evidence if token == str(it.get("display_value", "")) and unit == normalize_unit(str(it.get("unit", "")))), None)
        if matched is None and value is None:
            nt = token.translate(NUMBER_TRANSLATION).strip()
            matched = next((it for it, lit in exact_literals if nt == lit and unit == normalize_unit(str(it.get("unit", "")))), None)
        if matched is None and value is not None and value.is_finite():
            for it, src_v, disp_v, tol, spec in evidence:
                if unit != normalize_unit(str(it.get("unit", ""))):
                    continue
                try:
                    if (value == src_v if spec == "exact" else (value - src_v).copy_abs() <= tol) and _rendered_number(value, it, spec) == disp_v:
                        matched = it
                        break
                except DecimalException:
                    continue
        finding: dict[str, Any] = {"token": token, "offset": offset, "unit": unit, "status": "traced" if matched else "UNTRACED_NUMBER", "claim_id": matched.get("claim_id") if matched else None}
        if offset in labels:
            name, metric, observed = labels[offset]
            cm = _canonical_metric(metric)
            targets = expected.get((name, cm), set()) or expected.get((name, ""), set())
            if not targets and cm in ("", "#1"):
                targets = {v for (m, _), vals in expected.items() if m == name for v in vals}
            if targets:
                checked += 1
                finding.update(entity=name, metric=metric)
                if not _matches_binding_target(token, observed, targets):
                    finding.update(status="ENTITY_VALUE_MISMATCH", claim_id=None, expected=", ".join(sorted(map(str, targets))))
                    matched = None
            elif name in known_entities and cm in PROPRIETARY_CANONICAL_METRICS:
                rec_m = sorted({m for (mod, m) in expected if mod == name and m})
                if rec_m and cm not in rec_m:
                    checked += 1
                    finding.update(entity=name, metric=metric, status="ENTITY_VALUE_MISMATCH", claim_id=None, expected=", ".join(rec_m))
                    matched = None
        findings.append(finding)
        if matched is None:
            untraced.append(finding)
    return {
        "binding_count": checked, "verification_scope": "entity_value" if checked else "number_presence",
        "number_count": len(findings), "traced_count": len(findings) - len(untraced),
        "untraced_count": len(untraced), "findings": findings,
    }


def lint_files(project: Path, question_id: str, ledger: dict[str, Any], paths: Iterable[Path]) -> tuple[Path, dict[str, Any]]:
    project_root = project.resolve()
    reports = []
    for raw_path in paths:
        path = Path(raw_path)
        resolved = path.resolve() if path.is_absolute() or path.exists() else (project_root / path).resolve()
        rel_str = resolved.relative_to(project_root).as_posix() if resolved.is_relative_to(project_root) else resolved.as_posix()
        reports.append({"path": rel_str, **lint_text_numbers(resolved.read_text(encoding="utf-8"), ledger)})
    payload = {"schema_version": 1, "question_id": question_id, "untraced_number_count": sum(r["untraced_count"] for r in reports), "documents": reports}
    output = project / "analysis" / f"{question_id}-paper-number-lint.json"
    atomic_write_json(output, payload, sort_keys=False, allow_nan=False)
    return output, payload
