"""Model identity normalization and claim-vs-evidence semantic coverage helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from .evaluator import _finding

_MODEL_ID_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[+_-][A-Za-z0-9]+)+")
_COMPARATIVE_MARKERS = (
    "相较",
    "相比",
    "对比",
    " versus ",
    " vs. ",
    " vs ",
    " against ",
)
_IDENTITY_CHAR = r"A-Za-z0-9+_\-"
_NUMBER_TOKEN = re.compile(r"\d+(?:\.\d+)?")
_ASCII_WORD = re.compile(r"^[a-z]+$")
_MATH_KEEP_CHARS = frozenset("+-*/^=()[]{},._")
_FUNCTION_APPLY = re.compile(r"[^\W\d]\w*\(")
_BINARY_MULDIVPOW = re.compile(r"[\w)\]]\s*(?:\*\*|[/*^])\s*[\w(\[]")
_ASSIGN_EXPR = re.compile(r"[\w)\]]\s*=\s*[^\W\d(\[]")
_PLUSMINUS_EXPR = re.compile(
    r"(?:[^\W\d)\]]\s*[+-]\s*[\w(\[]|[\w)\]]\s*[+-]\s*[^\W\d(\[])"
)
_FACTUAL_REPORT_PHRASES = frozenset(
    {
        "在本实验中",
        "当前实验口径",
        "当前登记结果",
        "已验证结构候选",
        "当前样本上",
        "当前样本",
        "实验口径",
        "登记结果",
        "登记比较",
        "等权基线",
        "主方法",
        "稳定性",
        "排名",
        "样本",
        "指标",
        "结果",
        "方法",
        "基线",
        "比较",
        "口径",
        "实验",
        "当前",
        "登记",
        "选定",
        "选用",
        "验证",
        "数值",
        "系数",
        "相关",
        "改变",
        "变化",
        "提高",
        "改善",
        "提升",
        "表现",
        "进行了",
        "进行",
        "模型",
        "取值",
        "等于",
        "相较",
        "相比",
        "对比",
        "优于",
        "好于",
        "弱于",
        "高于",
        "低于",
        "versus",
        "against",
        "compare",
        "compared",
        "comparing",
        "registered",
        "baseline",
        "selected",
        "method",
        "model",
        "current",
        "sample",
        "experiment",
        "result",
        "metric",
        "value",
        "score",
        "rank",
        "ranking",
        "stability",
        "spearman",
        "kendall",
        "retention",
        "consistency",
        "indicator",
        "weight",
        "weighting",
        "evaluation",
        "equal",
        "under",
        "into",
        "from",
        "with",
        "that",
        "this",
        "were",
        "been",
        "are",
        "was",
        "the",
        "and",
        "for",
        "not",
        "only",
        "than",
        "then",
        "its",
        "both",
        "using",
        "used",
        "between",
        "on",
        "in",
        "at",
        "by",
        "or",
        "to",
        "as",
        "an",
        "of",
        "is",
        "基于",
        "根据",
        "通过",
        "使用",
        "采用",
        "得到",
        "以及",
        "r^2",
        "r²",
        "χ^2",
        "chi^2",
    }
)
_FACTUAL_REPORT_SORTED = tuple(
    sorted(_FACTUAL_REPORT_PHRASES, key=len, reverse=True)
)
_FACTUAL_PARTICLES = frozenset(
    "的了在中与和是为上后并且其将把被对从到等及或则也都就还很更着过地得于以而但如若此该本之所有无不会能要让使向按下内间时前"
)


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value


def _load_mapping(path: Path) -> Mapping[str, Any] | None:
    if not path.is_file():
        return None
    try:
        payload = _load_json(path)
    except (OSError, ValueError):
        return None
    return payload


def normalize_model_identity(value: object) -> str:
    """Canonicalize an existing model/config id without inventing a new registry."""

    text = " ".join(str(value or "").split()).casefold()
    if not text:
        return ""
    text = text.replace(" + ", "+").replace("+ ", "+").replace(" +", "+")
    cleaned: list[str] = []
    for char in text:
        if char.isalnum() or char in "+-":
            cleaned.append(char)
        else:
            cleaned.append("-")
    collapsed = "".join(cleaned)
    while "--" in collapsed:
        collapsed = collapsed.replace("--", "-")
    return collapsed.strip("+-")


def _unique_identities(*values: object) -> tuple[str, ...]:
    seen: list[str] = []
    for value in values:
        if isinstance(value, (list, tuple, set, frozenset)):
            for item in _unique_identities(*value):
                if item not in seen:
                    seen.append(item)
            continue
        key = normalize_model_identity(value)
        if key and key not in seen:
            seen.append(key)
    return tuple(seen)


def extract_claimed_model_identities(*values: object) -> tuple[str, ...]:
    """Read explicit ids and model-id-like tokens from existing claim/insight fields."""

    collected: list[object] = []
    for value in values:
        if value is None or value is False:
            continue
        if isinstance(value, Mapping):
            for key in (
                "model_id",
                "selected_model_id",
                "selected_model",
                "model_name",
                "claimed_model_id",
            ):
                if value.get(key):
                    collected.append(value[key])
            continue
        if isinstance(value, (list, tuple, set, frozenset)):
            collected.extend(value)
            continue
        text = str(value)
        stripped = text.strip()
        if stripped and _MODEL_ID_TOKEN.fullmatch(stripped):
            collected.append(stripped)
        collected.extend(_MODEL_ID_TOKEN.findall(text))
    return _unique_identities(*collected)


def _claim_texts_and_ids(candidate: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    texts: list[str] = []
    explicit: list[object] = []
    for attr in (
        "model_id",
        "selected_model_id",
        "claimed_model_id",
        "mathematical_translation",
        "delta_from_baseline",
        "raw_user_insight",
        "structural_claim",
        "equations",
    ):
        value = getattr(candidate, attr, None)
        if not value:
            continue
        explicit.append(value)
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, (list, tuple)):
            texts.extend(str(item) for item in value if item)
    claim = getattr(candidate, "claim", None)
    if claim is not None:
        text = getattr(claim, "text", None)
        if text:
            texts.append(str(text))
            explicit.append(text)
        explicit.append(getattr(claim, "model_id", None))
    payload = getattr(candidate, "insight_payload", None)
    if isinstance(payload, Mapping):
        explicit.append(payload)
        for key in ("structural_claim", "mathematical_translation", "delta_from_baseline"):
            item = payload.get(key)
            if item:
                texts.append(str(item))
    return tuple(texts), extract_claimed_model_identities(*explicit)


def claim_is_comparative(texts: Sequence[str], claimed: Sequence[str]) -> bool:
    if len(tuple(_unique_identities(*claimed))) >= 2:
        return True
    blob = f" {' '.join(str(item) for item in texts)} ".casefold()
    return any(marker in blob for marker in _COMPARATIVE_MARKERS)


_UNEXECUTED_QUESTION_STATUSES = frozenset(
    {
        "not_run",
        "pending",
        "planned",
        "designed_not_run",
        "skipped",
        "failed",
        "unverified",
        "unsupported",
        "unvalidated",
    }
)


def _question_has_unexecuted_status(question: Mapping[str, Any]) -> bool:
    for key in ("status", "validation_status", "verification_status"):
        token = str(question.get(key) or "").strip().lower()
        if token in _UNEXECUTED_QUESTION_STATUSES:
            return True
    return False


def collect_result_model_identities(question: Mapping[str, Any] | None) -> dict[str, Any]:
    """Structured result-model identities from an authoritative manifest question."""

    empty = {
        "selected_model_id": "",
        "selected_identities": (),
        "executed_identities": (),
        "source_experiment": "",
        "has_executed_result": False,
    }
    if not isinstance(question, Mapping):
        return dict(empty)
    not_executed = _question_has_unexecuted_status(question)
    selected_raw: list[object] = [
        question.get("selected_model"),
        question.get("model_type"),
        question.get("model_name"),
    ]
    weight = question.get("selected_weight_method")
    evaluation = question.get("selected_evaluation_method")
    if weight and evaluation:
        selected_raw.append(f"{weight}+{evaluation}")
    executed_raw: list[object] = []
    baseline = question.get("baseline_comparison")
    if isinstance(baseline, Mapping):
        executed_raw.extend(
            [
                baseline.get("reference_method"),
                baseline.get("candidate_method"),
                baseline.get("baseline_model"),
                baseline.get("method"),
            ]
        )
    selection = question.get("selection")
    if isinstance(selection, Mapping):
        executed_raw.append(selection.get("baseline_model"))
        selected_raw.append(selection.get("selected_model"))
    selected_ids = _unique_identities(*selected_raw)
    executed_ids = () if not_executed else _unique_identities(*selected_raw, *executed_raw)
    return {
        "selected_model_id": selected_ids[0] if selected_ids else "",
        "selected_identities": selected_ids,
        "executed_identities": executed_ids,
        "source_experiment": str(question.get("source_experiment") or ""),
        "has_executed_result": bool(selected_ids) and not not_executed,
    }


def collect_executed_model_identities(
    project: Path,
    question_id: str,
    source_experiment: str | None = None,
    question: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Identities of the model that actually ran. The reasoning contract is not evidence."""

    selected_raw: list[object] = []
    executed_raw: list[object] = []
    experiment_id = str(source_experiment or "").strip()
    config_hash = ""
    live_question: Mapping[str, Any] | None = None
    manifest = _load_mapping(project / "outputs" / "results-manifest.json")
    if isinstance(manifest, Mapping):
        questions = manifest.get("questions")
        if isinstance(questions, Mapping):
            loaded = questions.get(question_id)
            if isinstance(loaded, Mapping):
                live_question = loaded
    for payload in (live_question, question):
        result = collect_result_model_identities(payload)
        if result["has_executed_result"]:
            selected_raw.extend(result["selected_identities"])
            executed_raw.extend(result["executed_identities"])
        if not experiment_id:
            experiment_id = result["source_experiment"]
    if experiment_id:
        run_dir = project / "experiments" / "runs" / experiment_id
        detail = _load_mapping(run_dir / "experiment.json")
        if isinstance(detail, Mapping):
            selected_raw.append(detail.get("model_name"))
            executed_raw.append(detail.get("model_name"))
            digest = detail.get("configuration_hash")
            context = detail.get("workflow_context")
            if not digest and isinstance(context, Mapping):
                digest = context.get("config_hash") or context.get("configuration_hash")
            if isinstance(digest, str) and digest.strip():
                config_hash = digest.strip().lower()
        summary = _load_mapping(run_dir / "run-summary.json")
        if isinstance(summary, Mapping):
            weight = summary.get("selected_weight_method")
            evaluation = summary.get("selected_evaluation_method")
            if weight and evaluation:
                selected_raw.append(f"{weight}+{evaluation}")
            selected_raw.append(summary.get("selected_model"))
        effective = _load_mapping(run_dir / "effective-config.json")
        if isinstance(effective, Mapping):
            weighting = effective.get("weighting")
            evaluation_cfg = effective.get("evaluation")
            if isinstance(weighting, Mapping) and isinstance(evaluation_cfg, Mapping):
                weight = weighting.get("selected_method")
                evaluation = evaluation_cfg.get("selected_method")
                if weight and evaluation:
                    selected_raw.append(f"{weight}+{evaluation}")
    selected_ids = _unique_identities(*selected_raw)
    executed_ids = _unique_identities(*selected_raw, *executed_raw)
    return {
        "selected_model_id": selected_ids[0] if selected_ids else "",
        "selected_identities": selected_ids,
        "executed_identities": executed_ids,
        "source_experiment": experiment_id,
        "config_hash": config_hash,
        "has_executed_result": bool(selected_ids),
    }


def candidate_matches_executed_model(
    candidate_model_id: object,
    executed: Mapping[str, Any],
) -> bool:
    needle = normalize_model_identity(candidate_model_id)
    selected = set(executed.get("selected_identities") or ())
    return bool(needle) and needle in selected


def evidence_covers_claimed_models(
    claimed: Sequence[str],
    executed: Mapping[str, Any],
    *,
    comparative: bool = False,
) -> bool:
    claimed_ids = _unique_identities(*claimed)
    if not claimed_ids or not executed.get("has_executed_result"):
        return False
    selected = set(executed.get("selected_identities") or ())
    covered = set(executed.get("executed_identities") or selected)
    if comparative or len(claimed_ids) >= 2:
        return all(item in covered for item in claimed_ids)
    return any(item in selected for item in claimed_ids)


def _identity_surface_forms(identity: str) -> tuple[str, ...]:
    key = normalize_model_identity(identity)
    if not key:
        return ()
    forms = {key, key.replace("-", "_"), key.replace("_", "-")}
    return tuple(item for item in forms if item)


def _add_evidence_token(tokens: set[str], value: object) -> None:
    text = str(value or "").strip()
    if not text:
        return
    folded = text.casefold()
    tokens.add(folded)
    for form in _identity_surface_forms(text):
        tokens.add(form.casefold())
    for part in re.split(r"[+_\-]+", folded):
        if len(part) >= 2:
            tokens.add(part)


def _harvest_evidence_tokens(value: object, tokens: set[str], *, depth: int = 0) -> None:
    if depth > 4 or value is None or isinstance(value, bool):
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _add_evidence_token(tokens, key)
            _harvest_evidence_tokens(item, tokens, depth=depth + 1)
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _harvest_evidence_tokens(item, tokens, depth=depth + 1)
        return
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        tokens.add(str(value).casefold())
        return
    if isinstance(value, str):
        _add_evidence_token(tokens, value)


def collect_evidence_semantics(question: Mapping[str, Any] | None) -> dict[str, Any]:
    """Scientific objects actually present in authoritative result evidence."""

    executed = collect_result_model_identities(question)
    tokens: set[str] = set()
    for identity in (
        *(executed.get("selected_identities") or ()),
        *(executed.get("executed_identities") or ()),
    ):
        _add_evidence_token(tokens, identity)
    if isinstance(question, Mapping):
        for key in (
            "selected_model",
            "selected_weight_method",
            "selected_evaluation_method",
            "model_type",
            "model_name",
            "normalization_method",
            "source_experiment",
        ):
            _add_evidence_token(tokens, question.get(key))
        for key in (
            "rank_stability",
            "baseline_comparison",
            "metrics",
            "key_results",
            "selection",
        ):
            _harvest_evidence_tokens(question.get(key), tokens)
    return {
        **executed,
        "semantic_tokens": tuple(sorted(tokens)),
    }


def _strip_identity_form(blob: str, form: str) -> str:
    token = str(form or "").strip().casefold()
    if not token:
        return blob
    escaped = re.escape(token)
    pattern = rf"(?<![{_IDENTITY_CHAR}]){escaped}(?![{_IDENTITY_CHAR}])"
    return re.sub(pattern, " ", blob)


def _strip_report_phrase(blob: str, phrase: str) -> str:
    token = str(phrase or "").strip().casefold()
    if not token:
        return blob
    if _ASCII_WORD.fullmatch(token):
        return re.sub(rf"\b{re.escape(token)}\b", " ", blob)
    return blob.replace(token, " ")


def _compact_math_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _has_load_bearing_math(blob: str) -> bool:
    """True when leftover text still asserts a transformation, not metric punctuation."""

    compact = _compact_math_text(blob)
    if not compact:
        return False
    if _FUNCTION_APPLY.search(compact):
        return True
    if _BINARY_MULDIVPOW.search(compact):
        return True
    if _ASSIGN_EXPR.search(compact):
        return True
    return bool(_PLUSMINUS_EXPR.search(compact))


def _strip_math_token(blob: str, token: str) -> str:
    compact = _compact_math_text(token)
    if len(compact) < 3 or not _has_load_bearing_math(compact):
        return blob
    pattern = r"\s*".join(re.escape(char) for char in compact)
    return re.sub(pattern, " ", blob)


def _math_residue_text(blob: str) -> str:
    if not _has_load_bearing_math(blob):
        return ""
    kept: list[str] = []
    for char in blob:
        if char.isspace():
            kept.append(" ")
        elif char.isalnum() or char in _MATH_KEEP_CHARS:
            kept.append(char)
    return re.sub(r"\s+", " ", "".join(kept)).strip()


def assertion_remainder_after_evidence(text: object, evidence: Mapping[str, Any]) -> str:
    """Return claim content not accounted for by executed evidence or report glue."""

    blob = " ".join(str(text or "").split()).casefold()
    if not blob:
        return ""
    identities = (
        *(evidence.get("selected_identities") or ()),
        *(evidence.get("executed_identities") or ()),
    )
    forms = sorted(
        {
            surface
            for identity in identities
            for surface in _identity_surface_forms(identity)
        },
        key=len,
        reverse=True,
    )
    for form in forms:
        blob = _strip_identity_form(blob, form)
    for phrase in _FACTUAL_REPORT_SORTED:
        blob = _strip_report_phrase(blob, phrase)
    extra_tokens = sorted(
        {
            str(item).casefold()
            for item in evidence.get("semantic_tokens") or ()
            if str(item).strip() and len(str(item).strip()) >= 2
        },
        key=len,
        reverse=True,
    )
    math_blob = blob
    for token in extra_tokens:
        if _has_load_bearing_math(token):
            math_blob = _strip_report_phrase(math_blob, token)
            math_blob = _strip_math_token(math_blob, token)
        blob = _strip_report_phrase(blob, token)
        if any(char in token for char in "+-_"):
            blob = _strip_identity_form(blob, token)
        blob = _strip_math_token(blob, token)
    math_residue = _math_residue_text(math_blob)
    blob = _NUMBER_TOKEN.sub(" ", blob)
    cleaned: list[str] = []
    for char in blob:
        if char in _FACTUAL_PARTICLES:
            cleaned.append(" ")
            continue
        if char.isalnum() or "\u4e00" <= char <= "\u9fff":
            cleaned.append(char)
            continue
        cleaned.append(" ")
    parts: list[str] = []
    for part in "".join(cleaned).split():
        if _ASCII_WORD.fullmatch(part) and len(part) == 1:
            continue
        parts.append(part)
    prose = " ".join(parts).strip()
    return " ".join(item for item in (math_residue, prose) if item)


def _payload_mapping(candidate: Any) -> Mapping[str, Any] | None:
    payload = getattr(candidate, "insight_payload", None)
    return payload if isinstance(payload, Mapping) else None


def _assertion_texts(candidate: Any) -> tuple[str, ...]:
    """Load-bearing asserted semantics; raw user insight is provenance, not coverage."""

    texts: list[str] = []
    seen: set[str] = set()

    def add(value: object) -> None:
        if isinstance(value, (list, tuple, set, frozenset)):
            for item in value:
                add(item)
            return
        text = str(value or "").strip()
        if not text or text in seen:
            return
        seen.add(text)
        texts.append(text)

    for attr in (
        "structural_claim",
        "mathematical_translation",
        "delta_from_baseline",
        "equations",
    ):
        add(getattr(candidate, attr, None))
    claim = getattr(candidate, "claim", None)
    if claim is not None:
        add(getattr(claim, "text", None))
    payload = _payload_mapping(candidate)
    if payload is not None:
        for key in (
            "structural_claim",
            "mathematical_translation",
            "delta_from_baseline",
            "equations",
        ):
            add(payload.get(key))
    return tuple(texts)


def claim_semantics_covered_by_evidence(
    candidate: Any,
    question: Mapping[str, Any] | None,
) -> bool:
    """True only when required claim semantics are a subset of evidence semantics."""

    evidence = collect_evidence_semantics(question)
    covered = set(evidence.get("executed_identities") or ())
    if not evidence.get("has_executed_result"):
        return False
    remainders = [
        assertion_remainder_after_evidence(text, evidence)
        for text in _assertion_texts(candidate)
    ]
    if any(remainders):
        return False
    equation_ids = extract_claimed_model_identities(
        getattr(candidate, "equations", ()),
        (_payload_mapping(candidate) or {}).get("equations"),
    )
    return all(item in covered for item in equation_ids)


def result_evidence_covers_claim(
    candidate: Any,
    question: Mapping[str, Any] | None,
) -> bool:
    texts, claimed = _claim_texts_and_ids(candidate)
    executed = collect_result_model_identities(question)
    if not evidence_covers_claimed_models(
        claimed,
        executed,
        comparative=claim_is_comparative(texts, claimed),
    ):
        return False
    return claim_semantics_covered_by_evidence(candidate, question)


def _model_identity_findings(
    project: Path,
    question_id: str,
    contract: Mapping[str, Any],
    question: Mapping[str, Any] | None,
) -> list[dict[str, str]]:
    executed = collect_executed_model_identities(
        project,
        question_id,
        str(contract.get("source_experiment") or ""),
        question,
    )
    if not executed["has_executed_result"]:
        return []
    selection = contract.get("selection") if isinstance(contract.get("selection"), Mapping) else {}
    contract_selected = normalize_model_identity(
        selection.get("selected_model_id") if isinstance(selection, Mapping) else ""
    )
    if not contract_selected:
        return [
            _finding(
                "MR_MODEL_IDENTITY_MISMATCH",
                "BLOCK",
                "canonical Modeling Reasoning selected_model_id is missing while an executed result exists",
            )
        ]
    if contract_selected not in set(executed["selected_identities"]):
        return [
            _finding(
                "MR_MODEL_IDENTITY_MISMATCH",
                "BLOCK",
                "canonical selected model is not the executed result model "
                f"({contract_selected} vs {executed['selected_model_id']})",
            )
        ]
    return []
