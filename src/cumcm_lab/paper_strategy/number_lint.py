"""Trace every generated paper number to the claim ledger."""

from __future__ import annotations

import re
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any, Iterable

from ._number_lint_extractors import (
    EXPERIMENT_PATTERN,
    MULTI_DOT_LITERAL_PATTERN,
    NUMBER_PATTERN,
    NUMBER_TRANSLATION,
    PROPRIETARY_CANONICAL_METRICS,
    STRUCTURAL_REF_PATTERN,
    UNIT_SUFFIX,
    _CLAUSE_SPLIT_RE,
    _DELTA_PREFIX_RE,
    _LATEX_CELL_WRAP_RE,
    _LEADING_CONNECTIVE_RE,
    _METRIC_CANONICAL,
    _METRIC_SPLIT_PREFIX_RE,
    _METRIC_SUFFIX_RE,
    _METRIC_TOKEN_PATTERN,
    _NON_METRIC_TAIL_RE,
    _SPLIT_ONLY_SUBJECT_RE,
    _TRAILING_SPLIT_QUALIFIER_RE,
    _canonical_metric,
    _clean_subject,
    _extract_cell_number,
    _label,
    _mask_link_destinations,
    _mask_span,
    _matches_binding_target,
    _normalize_subject_entity,
    _normalized_number,
    _number_literal,
    _split_entity_metric,
    _split_table_cells,
    _token_rounding_tolerance,
    extract_numbers,
    labeled_numbers,
    normalize_unit,
)
from .config import atomic_write_object
from .result_status import INVALID_RESULTS


def source_number_ledger(sources: dict[str, Any]) -> dict[str, Any]:
    """Register original input quantities, never generated or revised prose."""
    claims: list[dict[str, Any]] = []
    bindings: list[dict[str, Any]] = []

    def register(text: str, path: str) -> None:
        items = []
        for token, offset in extract_numbers(text):
            unit_match = UNIT_SUFFIX.match(text, offset + len(token))
            value = _normalized_number(token)
            if value is None or not value.is_finite():
                translated_token = token.translate(NUMBER_TRANSLATION).strip()
                if MULTI_DOT_LITERAL_PATTERN.fullmatch(translated_token):
                    items.append({"source_value": translated_token, "display_value": token,
                                  "rounding_rule": "exact", "source_path": path,
                                  "unit": normalize_unit(unit_match[1]) if unit_match else ""})
                continue
            source = int(value) if value == value.to_integral_value() else float(value)
            if Decimal(str(source)) != value:
                source = str(value)
            items.append({"source_value": source, "display_value": token,
                          "rounding_rule": "exact", "source_path": path,
                          "unit": normalize_unit(unit_match[1]) if unit_match else ""})
        if items:
            claims.append({"claim_id": path, "number_evidence": items})

    not_run_statuses = INVALID_RESULTS
    not_run_exp_ids: set[str] = set()

    def _collect_not_run_experiments(node: Any) -> None:
        if isinstance(node, dict):
            for rec in node.get("experiment_records") or []:
                if isinstance(rec, dict) and rec.get("experiment_id"):
                    st = str(rec.get("status") or rec.get("verification_status") or "").strip().upper()
                    if st in not_run_statuses:
                        not_run_exp_ids.add(str(rec["experiment_id"]))
            for child in node.values():
                _collect_not_run_experiments(child)
        elif isinstance(node, list):
            for child in node:
                _collect_not_run_experiments(child)

    _collect_not_run_experiments(sources)

    def walk(value: Any, path: str) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, dict):
            if any(
                str(value.get(k) or "").strip().upper() in not_run_statuses
                for k in ("status", "verification_status", "evidence_status")
            ):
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
                    number = _normalized_number(amount)
                    if number is not None and number.is_finite():
                        bindings.append({"name": str(name), "metric": str(metric or ""), "value": str(number)})
            explicit = None if exp_not_run else value.get("number_evidence")
            if isinstance(explicit, list):
                claims.append({"claim_id": value.get("claim_id", path), "number_evidence": explicit})
            bound_prose = "result" in value and any(key in value for key in ("claim", "claim_text", "statement"))
            if bound_prose and not exp_not_run:
                result_items = traced_numbers(source_number_ledger({"result": value["result"]}))
                displays = []
                for key in ("claim", "claim_text", "statement"):
                    for token, offset in extract_numbers(str(value.get(key) or "")):
                        unit_match = UNIT_SUFFIX.match(str(value.get(key) or ""), offset + len(token))
                        unit = normalize_unit(unit_match[1]) if unit_match else ""
                        for original in result_items:
                            original_text = str(original.get("display_value", "")) + " " + str(original.get("unit", ""))
                            original_check = lint_text_numbers(original_text, {"claims": [{"number_evidence": [original]}]})
                            if original_check["traced_count"] != 1 or original_check["untraced_count"]:
                                continue
                            candidate = {**original, "display_value": token, "rounding_rule": "",
                                         "source_path": (path + str(original.get("source_path", "input/result")).removeprefix("input")
                                                         if str(original.get("source_path", "input/result")).startswith("input/result")
                                                         else original["source_path"])}
                            candidate.pop("claim_id", None)
                            source = Decimal(str(original["source_value"]))
                            if (unit == normalize_unit(str(original.get("unit", "")))
                                    and _rendered_number(source, candidate, _rounding_spec(candidate)) == _normalized_number(token)):
                                if source == _normalized_number(token):
                                    candidate["rounding_rule"] = "exact"
                                displays.append(candidate)
                                break
                if displays:
                    claims.append({"claim_id": value.get("claim_id", path), "number_evidence": displays})
            measurement = (
                not exp_not_run
                and isinstance(value.get("value"), (int, float))
                and not isinstance(value.get("value"), bool)
            )
            if measurement:
                register(str(value["value"]) + str(value.get("unit") or ""), path + "/value")
            if value.get("include_ablation_table") is True and isinstance(value.get("experiment_records"), list) and value["experiment_records"]:
                from ..paper_agent.evidence_freshness import render_ablation_table
                ablation = render_ablation_table(value)
                if ablation["rows"] and not ablation["protocol_warnings"]:
                    for r_idx, row in enumerate(ablation["rows"]):
                        if row.get("same_protocol") is True and row.get("verification_status") != "NOT_RUN":
                            register(str(row.get("value_display") or ""), f"{path}/experiment_records/{r_idx}/value_display")
                            register(str(row.get("delta_display") or ""), f"{path}/experiment_records/{r_idx}/ablation_delta")
                            register(str(row.get("max_violation_display") or ""), f"{path}/experiment_records/{r_idx}/max_violation_display")
            if isinstance(value.get("residual_diagnosis_rows"), list) and value["residual_diagnosis_rows"]:
                from ..paper_agent.evidence_freshness import diagnose_baseline_dominance
                diag = diagnose_baseline_dominance(
                    value["residual_diagnosis_rows"],
                    **(value.get("residual_diagnosis_options") or {}),
                )
                register(diag["markdown_report"], f"{path}/residual_diagnosis_rows/report")
            for key, child in value.items():
                if (key in {"number_evidence", "display_value", "realizations", "boundary_realizations", "rounding_rule",
                            "source", "source_path", "source_experiment", "path", "evidence", "required_evidence",
                            "scientific_checks", "schema_version", "downstream_references", "provenance",
                            "verified_count", "unverified_count", "variable_checks", "constraint_checks",
                            "hard_constraint_violations", "unsourced_numbers", "warnings", "modeling_strategy"}
                        or key.startswith("_") or key.endswith(("_id", "_sha256", "_hash", "_at")) or key == "sha256"
                        or (exp_not_run and key in {"result", "metric_value", "max_violation", "value"})
                        or (measurement and key in {"value", "unit"})
                        or ((explicit is not None or bound_prose) and key in {"claim", "claim_text", "statement"})
                        or (key == "values" and isinstance(child, dict) and len(child) > 64)):
                    continue
                if key == "binding_constraints" and isinstance(child, list) and len(child) > 50:
                    walk(child[:50], path + "/" + key)
                    continue
                walk(child, path + "/" + key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, path + "/" + str(index))
        elif isinstance(value, (int, float, str)):
            register(str(value), path)

    walk(sources, "input")
    return {"claims": claims, **({"bindings": bindings} if bindings else {})}


def traced_numbers(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for claim in ledger.get("claims", []):
        if not isinstance(claim, dict):
            continue
        for item in claim.get("number_evidence", []):
            if isinstance(item, dict):
                values.append({"claim_id": claim.get("claim_id"), **item})
    return values


def _rounding_spec(item: dict[str, Any]) -> str:
    """Translate existing ledger labels to the format specs used by numeric bindings."""
    rule = str(item.get("rounding_rule", ""))
    if rule == "exact":
        return "exact"
    if rule == "integer":
        return ".0f"
    words = dict(zip("one two three four five six seven eight nine".split(), range(1, 10)))
    declared = re.fullmatch(r"(\w+)_(decimal|decimals|significant_digits)", rule)
    if declared and declared[1] in words:
        scientific = "e" in _number_literal(str(item.get("display_value", ""))).lower()
        kind = "g" if declared[2] == "significant_digits" else ("e" if scientific else "f")
        return f".{words[declared[1]]}{kind}"
    literal = _number_literal(str(item.get("display_value", ""))).rstrip("%").lower()
    mantissa = literal.split("e", 1)[0]
    decimals = len(mantissa.split(".", 1)[1]) if "." in mantissa else 0
    return f".{decimals}{'e' if 'e' in literal else 'f'}"


def _rendered_number(value: Decimal, item: dict[str, Any], spec: str) -> Decimal | None:
    if spec == "exact":
        return value
    percentage = str(item.get("display_value", "")).translate(NUMBER_TRANSLATION).endswith("%")
    sign, digits, exponent = value.as_tuple()
    units = Decimal((sign, digits, exponent + (2 if percentage else 0)))
    try:
        if item.get("rounding_rule") == "five_significant_digits":
            registered = _normalized_number(str(item.get("display_value", "")))
            rendered = (str(int(units)) if units == units.to_integral_value() and value == registered
                        else format(units if abs(units) >= 2 ** 53 else float(units), spec))
        else:
            number = units if abs(units) >= 2 ** 53 else float(units)
            rendered = format(number, spec)
        return _normalized_number(rendered + ("%" if percentage else ""))
    except (ValueError, OverflowError, DecimalException):
        return None


def lint_text_numbers(text: str, ledger: dict[str, Any]) -> dict[str, Any]:
    evidence: list[tuple[dict[str, Any], Decimal, Decimal, Decimal, str]] = []
    exact_literal_evidence: list[tuple[dict[str, Any], str]] = []
    for item in traced_numbers(ledger):
        display = str(item.get("display_value", ""))
        source_value = item.get("source_value")
        if isinstance(source_value, bool) or not isinstance(source_value, (int, float, str)):
            continue
        if isinstance(source_value, str):
            norm_src_str = source_value.translate(NUMBER_TRANSLATION).strip()
            norm_disp_str = display.translate(NUMBER_TRANSLATION).strip()
            if (
                MULTI_DOT_LITERAL_PATTERN.fullmatch(norm_src_str)
                and norm_disp_str == norm_src_str
                and str(item.get("rounding_rule", "exact")) in ("", "exact")
            ):
                exact_literal_evidence.append((item, norm_src_str))
                continue
        if isinstance(source_value, str) and NUMBER_PATTERN.fullmatch(source_value.translate(NUMBER_TRANSLATION)) is None:
            continue
        source = _normalized_number(str(source_value))
        if source is None:
            continue
        display_value = _normalized_number(display)
        if (NUMBER_PATTERN.fullmatch(display.translate(NUMBER_TRANSLATION)) is None or display_value is None
                or not display_value.is_finite() or not source.is_finite()):
            continue
        spec = _rounding_spec(item)
        if _rendered_number(source, item, spec) != display_value:
            continue
        if spec == "exact":
            tolerance = Decimal(0)
        elif spec.endswith("f"):
            precision = int(spec[1:-1])
            tolerance = Decimal((0, (5,), -precision - 1 - (2 if display.translate(NUMBER_TRANSLATION).endswith("%") else 0)))
        else:
            precision = int(spec[1:-1]) + (1 if spec.endswith("e") else 0)
            tolerance = Decimal((0, (5,), source.adjusted() - precision)) if source else Decimal(0)
        evidence.append((item, source, display_value, tolerance, spec))
    source_experiments = {
        str(item.get("source_experiment"))
        for item in ledger.get("claims", [])
        if isinstance(item, dict) and item.get("source_experiment")
    }
    masked = _mask_link_destinations(text).replace(r"\%", " %")
    expected: dict[tuple[str, str], set[Decimal]] = {}
    for record in ledger.get("bindings", []):
        key = (_label(record["name"]), _canonical_metric(record["metric"]))
        expected.setdefault(key, set()).add(Decimal(record["value"]))
    known_entities = {model for model, _ in expected}
    labels = labeled_numbers(masked, known_entities=known_entities) if expected else {}
    checked = 0
    for experiment in EXPERIMENT_PATTERN.findall(text):
        if experiment in source_experiments:
            masked = masked.replace(experiment, "EXPERIMENT")
    findings: list[dict[str, Any]] = []
    untraced: list[dict[str, Any]] = []
    for token, offset in extract_numbers(masked):
        value = _normalized_number(token)
        unit_match = UNIT_SUFFIX.match(masked, offset + len(token))
        unit = normalize_unit(unit_match[1]) if unit_match else ""
        matched = next(
            (
                item
                for item, _, _, _, _ in evidence
                if token == str(item.get("display_value", ""))
                and unit == normalize_unit(str(item.get("unit", "")))
            ),
            None,
        )
        if matched is None and value is None:
            norm_tok_str = token.translate(NUMBER_TRANSLATION).strip()
            matched = next(
                (
                    item
                    for item, registered_literal in exact_literal_evidence
                    if norm_tok_str == registered_literal
                    and unit == normalize_unit(str(item.get("unit", "")))
                ),
                None,
            )
        if matched is None:
            for item, source_value, display_value, tolerance, spec in evidence:
                if value is None or not value.is_finite() or unit != normalize_unit(str(item.get("unit", ""))):
                    continue
                try:
                    within_precision = (value == source_value if spec == "exact"
                                        else (value - source_value).copy_abs() <= tolerance)
                    if within_precision and _rendered_number(value, item, spec) == display_value:
                        matched = item
                        break
                except DecimalException:
                    continue
        finding = {
            "token": token,
            "offset": offset,
            "unit": unit,
            "status": "traced" if matched else "UNTRACED_NUMBER",
            "claim_id": matched.get("claim_id") if matched else None,
        }
        if offset in labels:
            name, metric, observed = labels[offset]
            canon_metric = _canonical_metric(metric)
            targets = expected.get((name, canon_metric), set())
            if not targets:
                targets = expected.get((name, ""), set())
            if not targets and canon_metric in ("", "#1"):
                targets = {v for (model, _), values in expected.items() if model == name for v in values}
            if targets:
                checked += 1
                finding.update(entity=name, metric=metric)
                if not _matches_binding_target(token, observed, targets):
                    finding.update(status="ENTITY_VALUE_MISMATCH", claim_id=None, expected=", ".join(sorted(map(str, targets))))
                    matched = None
            elif name in known_entities and canon_metric in PROPRIETARY_CANONICAL_METRICS:
                recorded_metrics = sorted({m for (model, m) in expected if model == name and m})
                if recorded_metrics and canon_metric not in recorded_metrics:
                    checked += 1
                    finding.update(
                        entity=name,
                        metric=metric,
                        status="ENTITY_VALUE_MISMATCH",
                        claim_id=None,
                        expected=", ".join(recorded_metrics),
                    )
                    matched = None
        findings.append(finding)
        if matched is None:
            untraced.append(finding)
    return {
        "binding_count": checked,
        "verification_scope": "entity_value" if checked else "number_presence",
        "number_count": len(findings),
        "traced_count": len(findings) - len(untraced),
        "untraced_count": len(untraced),
        "findings": findings,
    }


def lint_files(
    project: Path,
    question_id: str,
    ledger: dict[str, Any],
    paths: Iterable[Path],
) -> tuple[Path, dict[str, Any]]:
    project_root = project.resolve()
    reports = []
    for raw_path in paths:
        path = Path(raw_path)
        resolved = (
            path.resolve()
            if path.is_absolute() or path.exists()
            else (project_root / path).resolve()
        )
        report = lint_text_numbers(resolved.read_text(encoding="utf-8"), ledger)
        rel_str = (
            resolved.relative_to(project_root).as_posix()
            if resolved.is_relative_to(project_root)
            else resolved.as_posix()
        )
        reports.append({"path": rel_str, **report})
    total = sum(item["untraced_count"] for item in reports)
    payload = {
        "schema_version": 1,
        "question_id": question_id,
        "untraced_number_count": total,
        "documents": reports,
    }
    output = project / "analysis" / f"{question_id}-paper-number-lint.json"
    atomic_write_object(output, payload)
    return output, payload
