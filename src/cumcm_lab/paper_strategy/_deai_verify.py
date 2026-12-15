"""Zero-drift lock verification and Markdown brief rendering for ``qimen paper deai``."""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ._deai_semantic_locks import (
    _NUM_BEFORE_METRIC_RE, _QUANT_NUMBER_RE, _TEX_CITE_RE, _TEX_REF_RE, _TEXT_XREF_RE,
    _canonical_entity_key, _detect_polarity_reversals, _entity_role, _extract_doc_proprietary_metrics,
    _extract_explicit_named_entities, _extract_split_info, _extract_trend_directions,
    _is_explicit_named_entity, _normalize_num_token,
)
from ._number_lint_extractors import (
    PROPRIETARY_CANONICAL_METRICS, _canonical_metric, _normalized_number, labeled_numbers,
)

_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_MD_BRACKET_CITE_RE = re.compile(r"(?<!\])\[(\d+(?:\s*[-–,]\s*\d+)*)\](?!\()")
_HEADING_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s+\d+(?:\.\d+)*\.?\s*|\\(?:sub)*section\*?\{[^}]*\}\s*|\d+\.\s+)")


def _diff_counter(before: Counter[str], after: Counter[str]) -> dict[str, Any]:
    missing, added = list((before - after).elements()), list((after - before).elements())
    return {"locked": not missing and not added, "before_count": sum(before.values()), "after_count": sum(after.values()), "missing": missing[:25], "added": added[:25]}


def _is_sig_num(norm: str) -> bool:
    if any(ch in norm for ch in (".", "%", "e", "E", "-")):
        return True
    d = norm.lstrip("+")
    return int(d) >= 10 if d.isdigit() else False


def evaluate_rewrite_locks(
    *, orig_surface: str, rev_surface: str, before_anchors: Mapping[str, Any], after_anchors: Mapping[str, Any],
    before_audit: Mapping[str, Any], after_audit: Mapping[str, Any],
    strip_preamble_fn: Callable[[str], tuple[str, int]], strip_math_fn: Callable[[str], tuple[str, list[str]]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    num_lock = _diff_counter(before_anchors["numbers"], after_anchors["numbers"])
    num_lock["locked"] = not (num_lock["missing"] or num_lock["added"])

    def _collect_bindings(text: str, known_entities: Sequence[str] | None = None) -> tuple[dict[tuple[str, str], Counter[Decimal]], dict[str, Counter[Decimal]]]:
        clean_body = _CODE_FENCE_RE.sub("", strip_preamble_fn(text)[0])
        ent_b: dict[tuple[str, str], Counter[Decimal]] = {}
        prop_m: dict[str, Counter[Decimal]] = {}
        raw_labels = labeled_numbers(clean_body, known_entities=known_entities)
        claimed = set(raw_labels.keys())
        for entity, metric, value in raw_labels.values():
            ce, cm = (_canonical_entity_key(entity) if entity else ""), (_canonical_metric(metric) if metric else "")
            if ce:
                ent_b.setdefault((ce, cm), Counter())[value] += 1
            if cm in PROPRIETARY_CANONICAL_METRICS:
                prop_m.setdefault(cm, Counter())[value] += 1
        for m in _NUM_BEFORE_METRIC_RE.finditer(clean_body):
            if not any(abs(m.start(1) - off) <= 2 for off in claimed):
                cm, val = _canonical_metric(m.group(2)), _normalized_number(m.group(1))
                if cm in PROPRIETARY_CANONICAL_METRICS and val is not None:
                    prop_m.setdefault(cm, Counter())[val] += 1
        return ent_b, prop_m

    orig_prose, rev_prose = before_anchors["prose_surface"], after_anchors["prose_surface"]
    original, orig_prop_metrics = _collect_bindings(orig_surface)
    orig_ents = sorted({e for e, _ in original if e})
    revised, rev_prop_metrics = _collect_bindings(rev_surface, known_entities=orig_ents or None)

    shared_set = set(original.keys() & revised.keys())
    if len(original) >= 2:
        shared_set.update(original.keys())
    for ent, met in original:
        if _is_explicit_named_entity(ent, orig_prose):
            shared_set.add((ent, met))
        elif met in PROPRIETARY_CANONICAL_METRICS and (orig_role := _entity_role(ent)):
            if any((rr := _entity_role(re_e)) and rr != orig_role and (original[(ent, met)] & rc) for (re_e, _), rc in revised.items()):
                shared_set.add((ent, met))
    shared = sorted(shared_set)

    ent_metrics_orig: dict[str, set[str]] = {}
    for ent, met in original:
        ent_metrics_orig.setdefault(ent, set()).add(met)
    rev_by_ent: dict[str, Counter[Decimal]] = {}
    for (ent, _), cnt in revised.items():
        rev_by_ent.setdefault(ent, Counter()).update(cnt)

    def _rev_for(key: tuple[str, str]) -> Counter[Decimal]:
        if key in revised:
            return revised[key]
        ent, met = key
        if met and (ent, "") in revised and len(ent_metrics_orig.get(ent, set())) == 1 and not [m for (e, m) in revised if e == ent and m and m != met]:
            return revised[(ent, "")]
        if not met and ent in rev_by_ent and len(ent_metrics_orig.get(ent, set())) == 1:
            return rev_by_ent[ent]
        return Counter()

    changed = [{"entity": k[0], "metric": k[1], "before": sorted(map(str, original[k].elements())), "after": sorted(map(str, _rev_for(k).elements()))} for k in shared if original[k] != _rev_for(k)]
    matched_keys = [k for k in shared if original[k] == _rev_for(k)]
    verified_bound: Counter[Decimal] = Counter()
    for k in matched_keys:
        if k[0]:
            verified_bound.update(original[k])

    rem_bound = Counter(verified_bound)
    unverified_numbers: list[str] = []
    for tok in before_anchors["numbers"].elements():
        if tok.startswith("significance:") or "→" in tok:
            continue
        mn = re.match(r"^[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?", tok)
        dec = _normalized_number(mn.group(0)) if mn else None
        if dec is not None and rem_bound[dec] > 0:
            rem_bound[dec] -= 1
        else:
            unverified_numbers.append(tok)

    unverified_sentences: list[dict[str, Any]] = []
    if unverified_numbers:
        rev_body, rev_offset = strip_preamble_fn(rev_surface)
        rev_no_math, _ = strip_math_fn(rev_body)
        rem_ln = Counter(verified_bound)
        for rel_idx, raw_line in enumerate(rev_no_math.splitlines()):
            if not raw_line.strip():
                continue
            clean_ln = _HEADING_PREFIX_RE.sub("", _TEXT_XREF_RE.sub(" ", _MD_BRACKET_CITE_RE.sub(" ", _TEX_REF_RE.sub(" ", _TEX_CITE_RE.sub(" ", raw_line)))))
            ln_unv: list[str] = []
            for mq in _QUANT_NUMBER_RE.finditer(clean_ln):
                nt = _normalize_num_token(mq.group(1))
                if _is_sig_num(nt):
                    dec = _normalized_number(nt)
                    if dec is not None and rem_ln[dec] > 0:
                        rem_ln[dec] -= 1
                    else:
                        ln_unv.append(nt)
            if ln_unv:
                unverified_sentences.append({"line": rev_offset + rel_idx + 1, "numbers": ln_unv, "excerpt": re.sub(r"\s+", " ", raw_line).strip()[:140]})

    num_lock.update(binding_count=len(matched_keys), verification_scope=("entity_value" if matched_keys or changed else "number_presence"), binding_changes=changed, unverified_numbers=unverified_numbers, unverified_attribution_sentences=unverified_sentences)
    if changed:
        num_lock["locked"] = False

    orig_ne, rev_ne = _extract_explicit_named_entities(orig_prose), _extract_explicit_named_entities(rev_prose)
    dropped_ne = sorted(orig_ne - rev_ne)
    entity_drifts = [{"missing_entities": dropped_ne, "added_entities": sorted(rev_ne - orig_ne)}] if dropped_ne else []

    orig_dm, rev_dm = _extract_doc_proprietary_metrics(orig_prose), _extract_doc_proprietary_metrics(rev_prose)
    metric_drifts: list[dict[str, Any]] = []
    for met in sorted(set(orig_prop_metrics) | set(rev_prop_metrics)):
        bc, ac = orig_prop_metrics.get(met, Counter()), rev_prop_metrics.get(met, Counter())
        if bc == ac:
            continue
        mv = bc - ac
        if mv and met in rev_dm and not (ac - bc):
            other = Counter()
            for om, oc in rev_prop_metrics.items():
                if om != met:
                    other.update(oc)
            if all(other[v] == 0 and any(e and (e, "") in revised and revised[(e, "")][v] > 0 for (e, m) in original if m == met) for v in mv):
                continue
        metric_drifts.append({"metric": met, "before": sorted(map(str, bc.elements())), "after": sorted(map(str, ac.elements()))})
    if (mdm := sorted(orig_dm - rev_dm)) and (adm := sorted(rev_dm - orig_dm)) and not metric_drifts:
        metric_drifts.append({"replaced_metrics": mdm, "with_metrics": adm})

    orig_tr, rev_tr = _extract_trend_directions(orig_prose), _extract_trend_directions(rev_prose)
    dir_revs = [
        {"target": tk[0], "value": str(tk[1]), "before": next(iter(od)), "after": sorted(rd)[0]}
        for tk, od in sorted(orig_tr.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))
        if len(od) == 1 and (rd := rev_tr.get(tk, set())) and rd != od
    ]
    pol_revs = _detect_polarity_reversals(orig_prose, rev_prose)

    orig_sp, orig_nsp = _extract_split_info(orig_prose)
    rev_sp, rev_nsp = _extract_split_info(rev_prose)
    split_drifts: list[dict[str, Any]] = []
    if orig_sp and orig_sp != rev_sp:
        split_drifts.append({"before_splits": sorted(orig_sp), "after_splits": sorted(rev_sp)})
    else:
        for nv, sps in sorted(orig_nsp.items(), key=lambda kv: str(kv[0])):
            rsps = rev_nsp.get(nv, set())
            if len(sps) == 1 and (not rsps or not (sps <= rsps)):
                split_drifts.append({"value": str(nv), "before_splits": sorted(sps), "after_splits": sorted(rsps)})

    semantic_lock = {
        "locked": not (entity_drifts or metric_drifts or dir_revs or pol_revs or split_drifts),
        "before_count": len(orig_ne) + len(orig_dm) + len(orig_tr) + len(orig_sp),
        "after_count": len(rev_ne) + len(rev_dm) + len(rev_tr) + len(rev_sp),
        "entity_drifts": entity_drifts, "metric_drifts": metric_drifts,
        "direction_reversals": dir_revs, "polarity_reversals": pol_revs, "dataset_split_drifts": split_drifts,
    }
    formula_lock = _diff_counter(before_anchors["formulas"], after_anchors["formulas"])
    cite_lock = _diff_counter(before_anchors["citations"], after_anchors["citations"])
    xref_lock = _diff_counter(before_anchors["crossrefs"], after_anchors["crossrefs"])
    new_oc = list((Counter(i["code"] for i in after_audit["overclaim_issues"]) - Counter(i["code"] for i in before_audit["overclaim_issues"])).elements())
    claim_lock = {"locked": not new_oc, "before_count": before_audit["overclaim_count"], "after_count": after_audit["overclaim_count"], "new_overclaims": new_oc}

    blocking: list[dict[str, Any]] = []
    for li, code, detail in (
        (num_lock, "LOCKED_NUMBER_DRIFT", f"Missing {num_lock['missing']}, added {num_lock['added']}, changed assignments {changed[:10]}."),
        (formula_lock, "LOCKED_FORMULA_DRIFT", f"Removed {formula_lock['missing']}, added {formula_lock['added']}."),
        (cite_lock, "LOCKED_CITATION_DRIFT", f"Removed {cite_lock['missing']}, added {cite_lock['added']}."),
        (xref_lock, "LOCKED_CROSSREF_DRIFT", f"Removed {xref_lock['missing']}, added {xref_lock['added']}."),
        (claim_lock, "NEW_OVERCLAIM_INTRODUCED", f"Rewrite introduced new overclaim / empty praise code(s): {new_oc}"),
    ):
        if not li["locked"]:
            blocking.append({"code": code, "detail": detail})
    for drifts, code, prefix in (
        (entity_drifts, "LOCKED_ENTITY_DRIFT", "Explicit model/scheme designators drifted"),
        (metric_drifts, "LOCKED_METRIC_DRIFT", "Proprietary evaluation metrics drifted"),
        (dir_revs, "LOCKED_DIRECTION_REVERSAL", "Quantitative change direction reversed"),
        (pol_revs, "LOCKED_POLARITY_REVERSAL", "Comparative polarity reversed"),
        (split_drifts, "LOCKED_DATASET_SPLIT_DRIFT", "Declared dataset split scope drifted"),
    ):
        if drifts:
            blocking.append({"code": code, "detail": f"{prefix}: {drifts}"})
    return {"numbers": num_lock, "formulas": formula_lock, "citations": cite_lock, "crossrefs": xref_lock, "claims": claim_lock, "semantics": semantic_lock}, blocking


def format_deai_brief_markdown(report: Mapping[str, Any], *, source_path: str | Path, active_profile: str, disclaimer: str) -> str:
    src = str(source_path)
    locks = report.get("locked_anchors") or {k: v.get("before_count", 0) for k, v in (report.get("locks") or {}).items()}
    findings: Sequence[Mapping[str, Any]] = report.get("findings") or report.get("after_summary", {}).get("findings") or []
    plan: Sequence[Mapping[str, Any]] = report.get("paragraph_plan") or report.get("after_summary", {}).get("paragraph_plan") or []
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
    if not plan:
        lines.append("- No prose paragraphs segmented.")
    else:
        locked_cnt = sum(1 for p in plan if p.get("action") == "LOCKED")
        target_cnt = sum(1 for p in plan if p.get("action") == "REWRITE_TARGET")
        lines.append(f"- Summary: `{locked_cnt}` `LOCKED (do not edit)` | `{target_cnt}` `REWRITE_TARGET` paragraphs.")
        for p in plan:
            tag = "LOCKED (do not edit)" if p.get("action") == "LOCKED" else f"REWRITE_TARGET ({', '.join(p.get('finding_codes', []))})"
            lines.append(f"- **P{p.get('paragraph_index', '?')}** (Lines {p.get('start_line', '?')}-{p.get('end_line', '?')}, {p.get('unit_count', 0)} units): `{tag}` — `{p.get('preview', '')}`")
    if tbl_t := [f for f in findings if f.get("category") == "table_prose"]:
        lines.append(f"- **Table-Cell Targets**: `{len(tbl_t)}` flagged table-cell prose item(s) listed below.")
    lines.extend(["", "## Flagged Style & Rhythm Items", ""])
    if not findings:
        lines.append("- No high-risk AI-style patterns detected. Manuscript prose is clean.")
    else:
        for idx, item in enumerate(findings, start=1):
            lines.extend([
                f"{idx}. **Line {item.get('line', '?')} · `{item.get('code')}`** — matched `{item.get('match')}`",
                f"   - Excerpt: `{item.get('excerpt', '')}`", f"   - Action: {item.get('suggestion', '')}",
            ])
    if unv := (report.get("locks") or {}).get("numbers", {}).get("unverified_attribution_sentences") or []:
        lines.extend([
            "", "## Presence-Only Number Attribution Notice", "",
            "- The following lines contain numbers verified by presence only (`unverified_numbers`); manually confirm their model, metric, dataset split, and trend/comparative direction:",
            *[f"  - Line {it.get('line', '?')} ({', '.join(it.get('numbers', []))}): `{it.get('excerpt', '')}`" for it in unv],
        ])
    p_flag = f" --profile {active_profile}" if active_profile != "competition" else ""
    lines.extend([
        "", "## Post-Rewrite Verification Command", "",
        "After revising into a new file (keep the original manuscript untouched), verify zero drift and manually double-check model names, evaluation metrics, dataset splits (train/val/test), and increase/decrease directions on any presence-only numbers (`unverified_numbers`):",
        "", "```bash", f"qimen paper deai <rewritten_file> --verify-against {src}{p_flag} --strict", "```", "",
    ])
    return "\n".join(lines)
