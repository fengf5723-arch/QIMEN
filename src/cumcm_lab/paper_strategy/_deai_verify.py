"""Zero-drift lock verification and Markdown brief rendering for ``qimen paper deai``."""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ._deai_semantic_locks import (
    _NUM_BEFORE_METRIC_RE,
    _QUANT_NUMBER_RE,
    _TEX_CITE_RE,
    _TEX_REF_RE,
    _TEXT_XREF_RE,
    _canonical_entity_key,
    _detect_polarity_reversals,
    _entity_role,
    _extract_doc_proprietary_metrics,
    _extract_explicit_named_entities,
    _extract_split_info,
    _extract_trend_directions,
    _is_explicit_named_entity,
    _normalize_num_token,
)
from ._number_lint_extractors import (
    PROPRIETARY_CANONICAL_METRICS,
    _canonical_metric,
    _normalized_number,
    labeled_numbers,
)

_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_MD_BRACKET_CITE_RE = re.compile(r"(?<!\])\[(\d+(?:\s*[-–,]\s*\d+)*)\](?!\()")
_HEADING_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s+\d+(?:\.\d+)*\.?\s*|\\(?:sub)*section\*?\{[^}]*\}\s*|\d+\.\s+)")


def _diff_counter(before: Counter[str], after: Counter[str]) -> dict[str, Any]:
    missing = list((before - after).elements())
    added = list((after - before).elements())
    return {
        "locked": not missing and not added,
        "before_count": sum(before.values()),
        "after_count": sum(after.values()),
        "missing": missing[:25],
        "added": added[:25],
    }


def _is_significant_num_token(norm: str) -> bool:
    if any(ch in norm for ch in (".", "%", "e", "E", "-")):
        return True
    digits = norm.lstrip("+")
    return int(digits) >= 10 if digits.isdigit() else False


def evaluate_rewrite_locks(
    *,
    orig_surface: str,
    rev_surface: str,
    before_anchors: Mapping[str, Any],
    after_anchors: Mapping[str, Any],
    before_audit: Mapping[str, Any],
    after_audit: Mapping[str, Any],
    strip_preamble_fn: Callable[[str], tuple[str, int]],
    strip_math_fn: Callable[[str], tuple[str, list[str]]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Evaluate hard numeric, formula, citation, cross-ref, claim, and semantic locks."""
    num_lock = _diff_counter(before_anchors["numbers"], after_anchors["numbers"])
    num_lock["locked"] = not (num_lock["missing"] or num_lock["added"])

    def _collect_bindings(
        text: str, known_entities: Sequence[str] | None = None
    ) -> tuple[dict[tuple[str, str], Counter[Decimal]], dict[str, Counter[Decimal]]]:
        body, _ = strip_preamble_fn(text)
        clean_body = _CODE_FENCE_RE.sub("", body)
        ent_bindings: dict[tuple[str, str], Counter[Decimal]] = {}
        prop_metrics: dict[str, Counter[Decimal]] = {}
        raw_labels = labeled_numbers(clean_body, known_entities=known_entities)
        claimed_offsets = set(raw_labels.keys())
        for entity, metric, value in raw_labels.values():
            c_ent = _canonical_entity_key(entity) if entity else ""
            c_met = _canonical_metric(metric) if metric else ""
            if c_ent:
                ent_bindings.setdefault((c_ent, c_met), Counter())[value] += 1
            if c_met in PROPRIETARY_CANONICAL_METRICS:
                prop_metrics.setdefault(c_met, Counter())[value] += 1
        for m_nbm in _NUM_BEFORE_METRIC_RE.finditer(clean_body):
            if any(abs(m_nbm.start(1) - off) <= 2 for off in claimed_offsets):
                continue
            c_met = _canonical_metric(m_nbm.group(2))
            val = _normalized_number(m_nbm.group(1))
            if c_met in PROPRIETARY_CANONICAL_METRICS and val is not None:
                prop_metrics.setdefault(c_met, Counter())[val] += 1
        return ent_bindings, prop_metrics

    orig_prose = before_anchors["prose_surface"]
    rev_prose = after_anchors["prose_surface"]
    original, orig_prop_metrics = _collect_bindings(orig_surface)
    original_entities = sorted({entity for entity, _ in original if entity})
    revised, rev_prop_metrics = _collect_bindings(rev_surface, known_entities=original_entities or None)

    shared_set = set(original.keys() & revised.keys())
    if len(original) >= 2:
        shared_set.update(original.keys())
    for ent, met in original:
        if _is_explicit_named_entity(ent, orig_prose):
            shared_set.add((ent, met))
        elif met in PROPRIETARY_CANONICAL_METRICS and (orig_role := _entity_role(ent)):
            for (r_ent, _r_met), r_cnt in revised.items():
                r_role = _entity_role(r_ent)
                if r_role and r_role != orig_role and (original[(ent, met)] & r_cnt):
                    shared_set.add((ent, met))
    shared = sorted(shared_set)

    entity_metrics_orig: dict[str, set[str]] = {}
    for ent, met in original:
        entity_metrics_orig.setdefault(ent, set()).add(met)
    revised_by_entity: dict[str, Counter[Decimal]] = {}
    for (ent, _met), cnt in revised.items():
        revised_by_entity.setdefault(ent, Counter()).update(cnt)

    def _revised_for(key: tuple[str, str]) -> Counter[Decimal]:
        if key in revised:
            return revised[key]
        ent, met = key
        if met and (ent, "") in revised and len(entity_metrics_orig.get(ent, set())) == 1:
            if not [m for (e, m) in revised if e == ent and m and m != met]:
                return revised[(ent, "")]
        if not met and ent in revised_by_entity and len(entity_metrics_orig.get(ent, set())) == 1:
            return revised_by_entity[ent]
        return Counter()

    changed = [
        {"entity": key[0], "metric": key[1],
         "before": sorted(map(str, original[key].elements())),
         "after": sorted(map(str, _revised_for(key).elements()))}
        for key in shared if original[key] != _revised_for(key)
    ]
    matched_keys = [key for key in shared if original[key] == _revised_for(key)]
    verified_bound_values: Counter[Decimal] = Counter()
    for key in matched_keys:
        if key[0]:
            verified_bound_values.update(original[key])

    remaining_bound = Counter(verified_bound_values)
    unverified_numbers: list[str] = []
    for tok in before_anchors["numbers"].elements():
        if tok.startswith("significance:") or "→" in tok:
            continue
        m_num = re.match(r"^[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?", tok)
        dec = _normalized_number(m_num.group(0)) if m_num else None
        if dec is not None and remaining_bound[dec] > 0:
            remaining_bound[dec] -= 1
        else:
            unverified_numbers.append(tok)

    unverified_sentences: list[dict[str, Any]] = []
    if unverified_numbers:
        rev_body, rev_offset = strip_preamble_fn(rev_surface)
        rev_no_math, _ = strip_math_fn(rev_body)
        rem_line_bound = Counter(verified_bound_values)
        for rel_idx, raw_line in enumerate(rev_no_math.splitlines()):
            if not raw_line.strip():
                continue
            clean_ln = _TEXT_XREF_RE.sub(" ", _MD_BRACKET_CITE_RE.sub(" ", _TEX_REF_RE.sub(" ", _TEX_CITE_RE.sub(" ", raw_line))))
            clean_ln = _HEADING_PREFIX_RE.sub("", clean_ln)
            line_unverified: list[str] = []
            for m_q in _QUANT_NUMBER_RE.finditer(clean_ln):
                norm_tok = _normalize_num_token(m_q.group(1))
                if not _is_significant_num_token(norm_tok):
                    continue
                dec = _normalized_number(norm_tok)
                if dec is not None and rem_line_bound[dec] > 0:
                    rem_line_bound[dec] -= 1
                else:
                    line_unverified.append(norm_tok)
            if line_unverified:
                unverified_sentences.append({
                    "line": rev_offset + rel_idx + 1,
                    "numbers": line_unverified,
                    "excerpt": re.sub(r"\s+", " ", raw_line).strip()[:140],
                })

    num_lock["binding_count"] = len(matched_keys)
    num_lock["verification_scope"] = "entity_value" if matched_keys or changed else "number_presence"
    num_lock["binding_changes"] = changed
    num_lock["unverified_numbers"] = unverified_numbers
    num_lock["unverified_attribution_sentences"] = unverified_sentences
    if changed:
        num_lock["locked"] = False

    orig_named_ents = _extract_explicit_named_entities(orig_prose)
    rev_named_ents = _extract_explicit_named_entities(rev_prose)
    dropped_named_ents = sorted(orig_named_ents - rev_named_ents)
    entity_name_drifts = (
        [{"missing_entities": dropped_named_ents, "added_entities": sorted(rev_named_ents - orig_named_ents)}]
        if dropped_named_ents else []
    )

    orig_doc_metrics = _extract_doc_proprietary_metrics(orig_prose)
    rev_doc_metrics = _extract_doc_proprietary_metrics(rev_prose)
    metric_drifts: list[dict[str, Any]] = []
    for met in sorted(set(orig_prop_metrics) | set(rev_prop_metrics)):
        b_cnt, a_cnt = orig_prop_metrics.get(met, Counter()), rev_prop_metrics.get(met, Counter())
        if b_cnt == a_cnt:
            continue
        missing_vals = b_cnt - a_cnt
        if missing_vals and met in rev_doc_metrics and not (a_cnt - b_cnt):
            other_claimed = Counter()
            for o_met, o_cnt in rev_prop_metrics.items():
                if o_met != met:
                    other_claimed.update(o_cnt)
            if all(
                other_claimed[v] == 0
                and any(e and (e, "") in revised and revised[(e, "")][v] > 0 for (e, m) in original if m == met)
                for v in missing_vals
            ):
                continue
        metric_drifts.append({"metric": met, "before": sorted(map(str, b_cnt.elements())), "after": sorted(map(str, a_cnt.elements()))})
    missing_doc_metrics, added_doc_metrics = sorted(orig_doc_metrics - rev_doc_metrics), sorted(rev_doc_metrics - orig_doc_metrics)
    if missing_doc_metrics and added_doc_metrics and not metric_drifts:
        metric_drifts.append({"replaced_metrics": missing_doc_metrics, "with_metrics": added_doc_metrics})

    orig_trends, rev_trends = _extract_trend_directions(orig_prose), _extract_trend_directions(rev_prose)
    direction_reversals = [
        {"target": t_key[0], "value": str(t_key[1]), "before": next(iter(orig_dirs)), "after": sorted(rev_dirs)[0]}
        for t_key, orig_dirs in sorted(orig_trends.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))
        if len(orig_dirs) == 1 and (rev_dirs := rev_trends.get(t_key, set())) and rev_dirs != orig_dirs
    ]
    polarity_reversals = _detect_polarity_reversals(orig_prose, rev_prose)

    orig_splits, orig_num_splits = _extract_split_info(orig_prose)
    rev_splits, rev_num_splits = _extract_split_info(rev_prose)
    split_drifts: list[dict[str, Any]] = []
    if orig_splits and orig_splits != rev_splits:
        split_drifts.append({"before_splits": sorted(orig_splits), "after_splits": sorted(rev_splits)})
    else:
        for num_val, sp_set in sorted(orig_num_splits.items(), key=lambda kv: str(kv[0])):
            rev_sp_set = rev_num_splits.get(num_val, set())
            if len(sp_set) == 1 and (not rev_sp_set or not (sp_set <= rev_sp_set)):
                split_drifts.append({"value": str(num_val), "before_splits": sorted(sp_set), "after_splits": sorted(rev_sp_set)})

    semantic_lock = {
        "locked": not (entity_name_drifts or metric_drifts or direction_reversals or polarity_reversals or split_drifts),
        "before_count": len(orig_named_ents) + len(orig_doc_metrics) + len(orig_trends) + len(orig_splits),
        "after_count": len(rev_named_ents) + len(rev_doc_metrics) + len(rev_trends) + len(rev_splits),
        "entity_drifts": entity_name_drifts, "metric_drifts": metric_drifts,
        "direction_reversals": direction_reversals, "polarity_reversals": polarity_reversals,
        "dataset_split_drifts": split_drifts,
    }
    formula_lock = _diff_counter(before_anchors["formulas"], after_anchors["formulas"])
    cite_lock = _diff_counter(before_anchors["citations"], after_anchors["citations"])
    xref_lock = _diff_counter(before_anchors["crossrefs"], after_anchors["crossrefs"])

    before_overclaims = Counter(i["code"] for i in before_audit["overclaim_issues"])
    after_overclaims = Counter(i["code"] for i in after_audit["overclaim_issues"])
    new_overclaims = list((after_overclaims - before_overclaims).elements())
    claim_lock = {
        "locked": not new_overclaims, "before_count": before_audit["overclaim_count"],
        "after_count": after_audit["overclaim_count"], "new_overclaims": new_overclaims,
    }

    blocking_errors: list[dict[str, Any]] = []
    for lock_info, code, detail in (
        (num_lock, "LOCKED_NUMBER_DRIFT", f"Missing {num_lock['missing']}, added {num_lock['added']}, changed assignments {changed[:10]}."),
        (formula_lock, "LOCKED_FORMULA_DRIFT", f"Removed {formula_lock['missing']}, added {formula_lock['added']}."),
        (cite_lock, "LOCKED_CITATION_DRIFT", f"Removed {cite_lock['missing']}, added {cite_lock['added']}."),
        (xref_lock, "LOCKED_CROSSREF_DRIFT", f"Removed {xref_lock['missing']}, added {xref_lock['added']}."),
        (claim_lock, "NEW_OVERCLAIM_INTRODUCED", f"Rewrite introduced new overclaim / empty praise code(s): {new_overclaims}"),
    ):
        if not lock_info["locked"]:
            blocking_errors.append({"code": code, "detail": detail})
    for drifts, code, prefix in (
        (entity_name_drifts, "LOCKED_ENTITY_DRIFT", "Explicit model/scheme designators drifted"),
        (metric_drifts, "LOCKED_METRIC_DRIFT", "Proprietary evaluation metrics drifted"),
        (direction_reversals, "LOCKED_DIRECTION_REVERSAL", "Quantitative change direction reversed"),
        (polarity_reversals, "LOCKED_POLARITY_REVERSAL", "Comparative polarity reversed"),
        (split_drifts, "LOCKED_DATASET_SPLIT_DRIFT", "Declared dataset split scope drifted"),
    ):
        if drifts:
            blocking_errors.append({"code": code, "detail": f"{prefix}: {drifts}"})

    locks = {
        "numbers": num_lock, "formulas": formula_lock, "citations": cite_lock,
        "crossrefs": xref_lock, "claims": claim_lock, "semantics": semantic_lock,
    }
    return locks, blocking_errors


def format_deai_brief_markdown(
    report: Mapping[str, Any], *, source_path: str | Path, active_profile: str, disclaimer: str
) -> str:
    """Format zero-drift rewrite brief Markdown."""
    src = str(source_path)
    locks = report.get("locked_anchors") or {k: v.get("before_count", 0) for k, v in (report.get("locks") or {}).items()}
    findings: Sequence[Mapping[str, Any]] = report.get("findings") or report.get("after_summary", {}).get("findings") or []
    paragraph_plan: Sequence[Mapping[str, Any]] = (
        report.get("paragraph_plan") or report.get("after_summary", {}).get("paragraph_plan") or []
    )
    score = report.get("style_risk_score", report.get("risk_after", 0.0))
    band = report.get("risk_band", report.get("band_after", "LOW"))

    lines = [
        "# QIMEN Zero-Drift Academic Style (De-AI-ese) Rewrite Brief", "",
        f"- **Source Manuscript**: `{src}`", f"- **Profile**: `{active_profile}`",
        f"- **Detected Language**: `{report.get('language', 'auto')}`",
        f"- **Style Risk Index**: `{score} / 100` (`{band}`)", f"- **Scope Note**: {disclaimer}", "",
        "## Hard Preservation Locks (MUST NOT Change)", "",
        f"1. Keep every quantitative result number, unit, percentage, and sign identical (`{locks.get('numbers', 0)}` locked items).",
        f"2. Keep every LaTeX math formula (`$...$`, `$$...$$`, `equation`/`align`) intact (`{locks.get('formulas', 0)}` locked blocks).",
        f"3. Keep every bibliography citation (`\\cite{{...}}`, `[1]`, author-year) and cross-reference (`\\ref{{...}}`, Table/Figure refs) intact (`{locks.get('citations', 0)}` citations, `{locks.get('crossrefs', 0)}` cross-refs).",
        "4. Never upgrade correlation to causation, heuristic/time-limited solutions to global optima, or inject unverified explanations.",
        "5. Keep semantic attribution and polarity intact: never swap explicit model/scheme names, proprietary evaluation metrics (Accuracy/Precision/Recall/F1/RMSE/MAE/MAPE/R2), dataset split scopes (train/validation/test, in-sample/out-of-sample), or increase/decrease and comparative directions.", "",
        "## Paragraph-Level Surgical Plan", "",
    ]
    if not paragraph_plan:
        lines.append("- No prose paragraphs segmented.")
    else:
        locked_cnt = sum(1 for p in paragraph_plan if p.get("action") == "LOCKED")
        target_cnt = sum(1 for p in paragraph_plan if p.get("action") == "REWRITE_TARGET")
        lines.append(f"- Summary: `{locked_cnt}` `LOCKED (do not edit)` | `{target_cnt}` `REWRITE_TARGET` paragraphs.")
        for p in paragraph_plan:
            tag = "LOCKED (do not edit)" if p.get("action") == "LOCKED" else f"REWRITE_TARGET ({', '.join(p.get('finding_codes', []))})"
            lines.append(
                f"- **P{p.get('paragraph_index', '?')}** (Lines {p.get('start_line', '?')}-{p.get('end_line', '?')}, "
                f"{p.get('unit_count', 0)} units): `{tag}` — `{p.get('preview', '')}`"
            )
    table_targets = [f for f in findings if f.get("category") == "table_prose"]
    if table_targets:
        lines.append(f"- **Table-Cell Targets**: `{len(table_targets)}` flagged table-cell prose item(s) listed below.")
    lines.extend(["", "## Flagged Style & Rhythm Items", ""])
    if not findings:
        lines.append("- No high-risk AI-style patterns detected. Manuscript prose is clean.")
    else:
        for idx, item in enumerate(findings, start=1):
            lines.append(f"{idx}. **Line {item.get('line', '?')} · `{item.get('code')}`** — matched `{item.get('match')}`")
            lines.append(f"   - Excerpt: `{item.get('excerpt', '')}`")
            lines.append(f"   - Action: {item.get('suggestion', '')}")
    unverified_sents = (report.get("locks") or {}).get("numbers", {}).get("unverified_attribution_sentences") or []
    if unverified_sents:
        lines.extend(["", "## Presence-Only Number Attribution Notice", ""])
        lines.append(
            "- The following lines contain numbers verified by presence only (`unverified_numbers`); "
            "manually confirm their model, metric, dataset split, and trend/comparative direction:"
        )
        for item in unverified_sents:
            lines.append(f"  - Line {item.get('line', '?')} ({', '.join(item.get('numbers', []))}): `{item.get('excerpt', '')}`")
    profile_flag = f" --profile {active_profile}" if active_profile != "competition" else ""
    lines.extend([
        "", "## Post-Rewrite Verification Command", "",
        "After revising into a new file (keep the original manuscript untouched), verify zero drift "
        "and manually double-check model names, evaluation metrics, dataset splits (train/val/test), "
        "and increase/decrease directions on any presence-only numbers (`unverified_numbers`):", "",
        "```bash", f"qimen paper deai <rewritten_file> --verify-against {src}{profile_flag} --strict", "```", "",
    ])
    return "\n".join(lines)
