"""Trace every generated paper number to the claim ledger."""

from __future__ import annotations

from .result_status import INVALID_RESULTS

import re
from pathlib import Path
from decimal import Decimal, DecimalException, InvalidOperation
from typing import Any, Iterable

from .config import atomic_write_object


NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])(?<!\d\.)[-+]?(?:(?:\d{1,3}(?:,\d{3})+(?:,\d+)*|\d+)(?:\.\d*)?|\.\d+)"
    r"(?:[eE][-+]?\d+|\s*×\s*10\s*\^\s*(?:\{\s*[-+]?\d+\s*\}|[-+]?\d+))?"
    r"(?:\.\d+|[eE][-+]?\d*)*(?:\s*%)?"
)
MULTI_DOT_LITERAL_PATTERN = re.compile(r"^\d+(?:\.\d+){2,}$")
NUMBER_TRANSLATION = str.maketrans("０１２３４５６７８９．，％＋－−", "0123456789.,%+--")
UNIT_SUFFIX = re.compile(
    r"\s*((?:nm|μm|µm|um|mm|cm|km|m|kg|g|ns|μs|µs|us|ms|s|min|h|pa|kpa|mpa|℃|°c)[²³]?)(?![A-Za-z0-9µμ²³])",
    re.IGNORECASE,
)
EXPERIMENT_PATTERN = re.compile(r"EXP-[A-Z0-9_-]+-\d{3,}")


STRUCTURAL_REF_PATTERN = re.compile(
    r"(?<![0-9A-Za-z.])(?:(?:表|图|式|公式|定理|命题|引理|推论|算法|步骤|阶段|章节|问题|附录)"
    r"[ \t]*(?:[（(][0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?[）)]"
    r"|[0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?)"
    r"(?:[ \t]*[~～—–\-、][ \t]*(?:[（(][0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?[）)]"
    r"|[0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?))*"
    r"|第[ \t]*[0-9]+(?:\.[0-9]+)*[ \t]*(?:节|章|部分|条|小节|问|步|阶段))"
    r"(?![0-9A-Za-z.,_%％×])"
)


def _mask_span(masked: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        if masked[idx] != "\n":
            masked[idx] = " "


def _mask_link_destinations(text: str) -> str:
    masked = list(text)
    for match in re.finditer(r"\]\(", text):
        start = match.end()
        index, depth = start, 1
        while index < len(text) and text[index] != "\n":
            if text[index] == "\\":
                index += 2
                continue
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
                if depth == 0:
                    _mask_span(masked, start, index)
                    break
            index += 1
    for pattern in (
        r"(?m)^ {0,3}(`{3,}|~{3,})[\s\S]*?^ {0,3}\1[ \t]*$",
        r"```[\s\S]*?```",
        r"~~~[\s\S]*?~~~",
        r"\\begin\{(?:lstlisting|verbatim)\}[\s\S]*?\\end\{(?:lstlisting|verbatim)\}",
        r"(?ms)^#{1,6}[ \t]*(?:(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.． \t]+)?参考文献(?:\b|[ \t]*$)[\s\S]*?(?=^#{1,6}[ \t]+|\Z)",
        r"\\begin\{thebibliography\}[\s\S]*?\\end\{thebibliography\}",
        r"\\(?:label|ref|eqref|cite|tag|bibitem)\{[^}]*\}",
        r"(?m)^[ \t]*[（(][0-9]+(?:\.[0-9]+)*[）)][ \t]*$",
        r"(?i)\b(?:python|sympy|numpy|scipy|pandas|statsmodels|matplotlib|xelatex|lualatex|pdflatex|texlive|ubuntu|windows|macos|linux|cuda|pytorch|sklearn|scikit-learn|version|ver\.?)[ \t]+\d+(?:\.\d+){2,}\b",
    ):
        for match in re.finditer(pattern, text):
            _mask_span(masked, match.start(), match.end())
    for match in STRUCTURAL_REF_PATTERN.finditer(text):
        if UNIT_SUFFIX.match(text, match.end()) is not None:
            continue
        if re.match(r"\s*(?:%|％|×\s*10)", text[match.end() :]) is not None:
            continue
        _mask_span(masked, match.start(), match.end())
    for pattern in (
        r"(?m)^(#{1,6}[ \t]+)([0-9]+(?:\.[0-9]+)*)(?=[.、．]?[ \t])",
        r"(?m)^([ \t]*)([0-9]+)[.)、](?=[ \t]+\S)",
    ):
        for match in re.finditer(pattern, text):
            _mask_span(masked, match.start(2), match.end(2))
    return "".join(masked)


def extract_numbers(text: str, *, equivalent: bool = False) -> list[tuple[str, int]]:
    """Extract signed/exponential numbers; normalize only when formatting may vary."""
    result = []
    for match in NUMBER_PATTERN.finditer(_mask_link_destinations(text).translate(NUMBER_TRANSLATION)):
        token = text[match.start():match.end()]
        if equivalent:
            value = _normalized_number(token)
            if value is not None and value.is_finite():
                sign, digits, exponent = value.as_tuple()
                if not any(digits):
                    exponent = 0
                while len(digits) > 1 and digits[-1] == 0:
                    digits, exponent = digits[:-1], exponent + 1
                token = str(Decimal((sign, digits, exponent)))
        result.append((token, match.start()))
    return result


def _number_literal(text: str) -> str:
    text = re.sub(r"\s+", "", text.translate(NUMBER_TRANSLATION))
    if "," in text:
        mantissa = re.split(r"[eE×]", text, maxsplit=1)[0].rstrip("%")
        if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d*)?", mantissa):
            text = text.replace(",", "")
    return re.sub(r"\s*×\s*10\s*\^\s*(?:\{\s*([-+]?\d+)\s*\}|([-+]?\d+))",
                  lambda m: "e" + (m[1] or m[2]), text)


def _normalized_number(text: str) -> Decimal | None:
    try:
        text = _number_literal(text)
        value = Decimal(text.rstrip("%"))
        if text.endswith("%") and value.is_finite():
            sign, digits, exponent = value.as_tuple()
            value = Decimal((sign, digits, exponent - 2))
        return value
    except InvalidOperation:
        return None


def normalize_unit(unit: str) -> str:
    unit = unit.strip().casefold().replace("μ", "u")
    return "" if unit in {"%", "％"} else unit


def _label(text: str) -> str:
    cleaned = re.sub(r"\\(?:textbf|mathbf|mathrm|emph)\{([^{}]*)\}", r"\1", text)
    return " ".join(cleaned.strip(" *$").casefold().split())


_METRIC_CANONICAL: dict[str, str] = {
    "准确率": "accuracy", "正确率": "accuracy", "精度": "accuracy", "acc": "accuracy", "accuracy": "accuracy",
    "精确率": "precision", "查准率": "precision", "precision": "precision",
    "召回率": "recall", "查全率": "recall", "recall": "recall",
    "均方根误差": "rmse", "rmse": "rmse",
    "平均绝对误差": "mae", "mae": "mae",
    "平均绝对百分比误差": "mape", "mape": "mape",
    "均方误差": "mse", "mse": "mse",
    "决定系数": "r2", "拟合优度": "r2", "r2": "r2", "r²": "r2", "r^2": "r2",
    "f1": "f1", "f1值": "f1", "f1分数": "f1", "f1得分": "f1", "f1-score": "f1", "f1 score": "f1",
    "macro-f1": "macro_f1", "macro f1": "macro_f1", "macro_f1": "macro_f1", "宏平均f1": "macro_f1",
    "roc-auc": "roc_auc", "roc auc": "roc_auc", "roc_auc": "roc_auc", "auc": "roc_auc",
}


def _canonical_metric(metric: str) -> str:
    norm = _label(metric)
    return _METRIC_CANONICAL.get(norm, norm)


_LEADING_CONNECTIVE_RE = re.compile(
    r"^(?:(?:实验|测试|结果)?(?:表明|显示|说明|可见|发现)|综上(?:所述)?|"
    r"此外|另外|同时|其中|因此|并且|然而|但是|不过|而|但|且|"
    r"in\s+contrast|meanwhile|however|whereas|while|where|with|and|but)\s*[,，:：]?\s*",
    re.I,
)
_METRIC_SUFFIX_RE = re.compile(
    r"(?:的|'s)?\s*(macro[\s_-]?f1|micro[\s_-]?f1|weighted[\s_-]?f1|roc[\s_-]?auc|pr[\s_-]?auc|"
    r"f1(?:[\s_-]?score)?|accuracy|precision|recall|auc|rmse|mae|mape|smape|mse|r2|r²|loss|score|"
    r"均方根误差|平均绝对百分比误差|平均绝对误差|决定系数|准确率|精确率|召回率|精度|误差|损失|得分|分数)\s*$",
    re.I,
)
_DELTA_PREFIX_RE = re.compile(
    r"(?:提升|提高|降低|下降|增加|减少|增长|高出|低出|超出|差值|差距|相差|多出|少于|"
    r"\bby|\bmore\s+than|\bless\s+than|\bover|\bdelta|\bmargin\s+of|±|\+/-)\s*$",
    re.I,
)
_NON_METRIC_TAIL_RE = re.compile(
    r"^\s*(?:折|轮|次|层|维|步|期|个|组|例|份|年|月|日|天|小时|分钟|秒|毫秒|"
    r"epochs?\b|folds?\b|layers?\b|runs?\b|steps?\b|samples?\b|groups?\b|seconds?\b|minutes?\b|hours?\b)",
    re.I,
)
_CLAUSE_SPLIT_RE = re.compile(
    r"[,，;；。！？]|优于|低于|高于|超过|落后于|相比于?|对比|\bwhile\b|\bwhereas\b|\bversus\b|\bvs\.?\b|\band\b",
    re.I,
)
_LATEX_CELL_WRAP_RE = re.compile(r"\\(?:textbf|mathbf|mathrm|emph)\{([^{}]*)\}")


def _clean_subject(text: str) -> str:
    cleaned = _label(text)
    while True:
        updated = _LEADING_CONNECTIVE_RE.sub("", cleaned).strip(" ,，:：")
        if updated == cleaned:
            return cleaned
        cleaned = updated


def _split_entity_metric(subject: str, known_entities: tuple[str, ...]) -> tuple[str, str]:
    cleaned = _clean_subject(subject)
    if not cleaned:
        return "", ""
    best_match: tuple[int, int, str] | None = None
    for entity in known_entities:
        if cleaned == entity:
            return entity, ""
        pattern = (
            rf"(?<![A-Za-z0-9_]){re.escape(entity)}(?![A-Za-z0-9_])"
            if entity.isascii()
            else re.escape(entity)
        )
        for match in re.finditer(pattern, cleaned, re.I):
            cand = (match.end(), len(entity), entity)
            if best_match is None or cand[:2] > best_match[:2]:
                best_match = cand
    if best_match is not None:
        end_pos, _, entity = best_match
        rest = cleaned[end_pos:]
        metric = re.sub(r"^(?:的|'s|\s)+", "", rest).strip()
        return entity, metric
    if "的" in cleaned:
        left, _, right = cleaned.rpartition("的")
        return _clean_subject(left), _label(right)
    match = _METRIC_SUFFIX_RE.search(cleaned)
    if match and match.start() > 0:
        prefix = _clean_subject(cleaned[:match.start()])
        if prefix:
            return prefix, _label(match.group(1))
    return cleaned, ""


def _token_rounding_tolerance(token: str) -> Decimal:
    literal = _number_literal(token).lower()
    is_pct = literal.endswith("%")
    core = literal[:-1] if is_pct else literal
    try:
        if "e" in core:
            mantissa, exp_str = core.split("e", 1)
            exp = int(exp_str)
        else:
            mantissa, exp = core, 0
    except ValueError:
        return Decimal(0)
    decimals = len(mantissa.split(".", 1)[1]) if "." in mantissa else 0
    shift = exp - decimals - (2 if is_pct else 0)
    return Decimal((0, (5,), shift - 1))


def _matches_binding_target(token: str, observed: Decimal, targets: set[Decimal]) -> bool:
    if observed in targets:
        return True
    tol = _token_rounding_tolerance(token)
    for target in targets:
        try:
            if (observed - target).copy_abs() <= tol:
                return True
        except DecimalException:
            continue
    return False


def _split_table_cells(seg: str, split: str) -> list[tuple[int, str]]:
    if split == "|":
        stripped = seg.strip()
        left = seg.find("|") + 1 if stripped.startswith("|") else 0
        right = seg.rfind("|") if stripped.endswith("|") and seg.rfind("|") >= left else len(seg)
        cells: list[tuple[int, str]] = []
        pos = left
        for part in seg[left:right].split("|"):
            cells.append((pos, part))
            pos += len(part) + 1
        return cells
    cells = []
    pos = 0
    for sep in re.finditer(r"(?<!\\)&", seg):
        cells.append((pos, seg[pos:sep.start()]))
        pos = sep.end()
    cells.append((pos, seg[pos:]))
    return cells


def _extract_cell_number(cell_text: str) -> tuple[str, int] | None:
    stripped = cell_text.rstrip(" \\$*\r").lstrip(" $*")
    unwrapped = _LATEX_CELL_WRAP_RE.sub(r"\1", stripped).strip(" $*")
    if not unwrapped or not NUMBER_PATTERN.fullmatch(unwrapped):
        return None
    idx = cell_text.find(unwrapped)
    return (unwrapped, idx) if idx >= 0 else None


def labeled_numbers(
    text: str,
    *,
    known_entities: Iterable[str] | None = None,
) -> dict[int, tuple[str, str, Decimal]]:
    """Index unambiguous row/column cells and explicit statements by number offset."""
    result: dict[int, tuple[str, str, Decimal]] = {}
    headers: list[str] = []
    known = tuple(sorted({_label(item) for item in (known_entities or ()) if _label(item)}, key=len, reverse=True))
    # Keep the original offsets for TeX percent escapes.
    text = text.replace(r"\%", " %").translate(NUMBER_TRANSLATION)
    paired_zh = re.compile(
        r"([^，,；。！？、和与]{1,30}?)(?:和|与|、)([^，,；。！？、]{1,30}?)的"
        r"([^，,；。！？]{1,25}?)分别(?:为|是|达到|达)\s*"
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s*(?:和|与|、|，|,)\s*"
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)"
    )
    paired_en = re.compile(
        r"\b([A-Za-z][A-Za-z0-9 _-]{0,28}?)\s+and\s+([A-Za-z][A-Za-z0-9 _-]{0,28}?)\s+"
        r"(?:achieved|reached|obtained|scored|had|yielded)\s+(?:an?\s+)?"
        r"(?:([A-Za-z0-9_-]{1,20})\s+(?:of\s+)?)?"
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s+and\s+"
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s*,?\s*respectively\b",
        re.I,
    )
    stmt_re = re.compile(
        r"\s*([^:=：]{1,60}?)(?:为|是|达到|达|[:=：]|\s+(?:is|was|are|were|achieved|reached|obtained|scored|attained|yielded)\b)\s*"
        r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s*\.?\s*",
        re.I,
    )
    possessive_re = re.compile(
        r"\s*([^:=：]{1,50}?)(?:的|'s)\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s*\.?\s*",
        re.I,
    )
    entity_res = [
        (ent, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(ent)}(?![A-Za-z0-9_])", re.I) if ent.isascii() else re.compile(re.escape(ent), re.I))
        for ent in known
    ]
    for line in re.finditer(r"[^\n]+", text):
        raw = line.group()
        if "|" in raw or "&" in raw:
            split = "|" if "|" in raw else "&"
            segments: list[tuple[int, str]] = [(line.start(), raw)]
            if split == "&" and r"\\" in raw:
                segments = []
                seg_pos = 0
                for brk in re.finditer(r"\\\\", raw):
                    segments.append((line.start() + seg_pos, raw[seg_pos:brk.start()]))
                    seg_pos = brk.end()
                if seg_pos < len(raw):
                    segments.append((line.start() + seg_pos, raw[seg_pos:]))
            for seg_start, seg in segments:
                if split not in seg:
                    continue
                if split == "|" and re.fullmatch(r"[\s|:-]+", seg):
                    continue
                cells = _split_table_cells(seg, split)
                if len(cells) < 2:
                    continue
                label_raw = re.sub(r"\\(?:midrule|hline|toprule|bottomrule)\s*", "", cells[0][1])
                label = _label(label_raw)
                extracted = [_extract_cell_number(c_text) for _, c_text in cells[1:]]
                if not any(extracted):
                    headers = [_label(c_text.rstrip(" \\$*\r").lstrip(" $*")) for _, c_text in cells[1:]]
                    continue
                for i, ((cell_start, _cell_text), parsed_num) in enumerate(zip(cells[1:], extracted)):
                    if not label or parsed_num is None:
                        continue
                    value, rel_idx = parsed_num
                    metric = headers[i] if len(headers) == len(extracted) and headers[i] else f"#{i + 1}"
                    offset = seg_start + cell_start + rel_idx
                    number = _normalized_number(value)
                    if number is not None:
                        result[offset] = (label, metric, number)
            continue
        if not re.match(r"\s*\\(?:midrule|hline|toprule|bottomrule)", raw):
            headers = []
        # Preserve model order when two separate claims are combined into one sentence.
        for pair in paired_zh.finditer(raw):
            for raw_name, pos in ((pair[1], 4), (pair[2], 5)):
                amount = _normalized_number(pair[pos])
                if amount is not None:
                    result[line.start() + pair.start(pos)] = (_clean_subject(raw_name), _label(pair[3]), amount)
        for pair in paired_en.finditer(raw):
            metric_tok = _label(pair[3] or "")
            for raw_name, pos in ((pair[1], 4), (pair[2], 5)):
                amount = _normalized_number(pair[pos])
                if amount is not None:
                    result[line.start() + pair.start(pos)] = (_clean_subject(raw_name), metric_tok, amount)
        # Split into sub-clauses (punctuation + comparative/conjunction connectors).
        c_pos = 0
        sub_clauses: list[tuple[int, str]] = []
        for sep in _CLAUSE_SPLIT_RE.finditer(raw):
            sub_clauses.append((c_pos, raw[c_pos:sep.start()]))
            c_pos = sep.end()
        sub_clauses.append((c_pos, raw[c_pos:]))
        for clause_start, clause_text in sub_clauses:
            if not clause_text.strip():
                continue
            stmt = stmt_re.fullmatch(clause_text) or possessive_re.fullmatch(clause_text)
            if stmt:
                offset = line.start() + clause_start + stmt.start(2)
                if offset in result:
                    continue
                prefix_before_num = clause_text[:stmt.start(2)]
                tail_after_num = raw[clause_start + stmt.end(2):]
                if _DELTA_PREFIX_RE.search(prefix_before_num):
                    continue
                name, metric = _split_entity_metric(stmt[1], known)
                if not name:
                    continue
                if _NON_METRIC_TAIL_RE.match(tail_after_num) and not (metric and tail_after_num.strip()[:1] in metric):
                    continue
                number = _normalized_number(stmt[2])
                if number is not None:
                    result[offset] = (name, metric, number)
        if entity_res:
            hits: list[tuple[int, int, str]] = []
            for ent, ent_re in entity_res:
                for m in ent_re.finditer(raw):
                    if any(not (m.end() <= hs or m.start() >= he) for hs, he, _ in hits):
                        continue
                    hits.append((m.start(), m.end(), ent))
            hits.sort(key=lambda item: item[0])
            for idx_h, (h_start, h_end, ent) in enumerate(hits):
                span_end = hits[idx_h + 1][0] if idx_h + 1 < len(hits) else len(raw)
                punct = re.search(r"[。！？;；,，]", raw[h_end:span_end])
                if punct:
                    span_end = h_end + punct.start()
                span = raw[h_end:span_end]
                for num_m in NUMBER_PATTERN.finditer(span):
                    offset = line.start() + h_end + num_m.start()
                    if offset in result:
                        continue
                    before_num = span[:num_m.start()]
                    after_num = raw[h_end + num_m.end():]
                    if _DELTA_PREFIX_RE.search(before_num):
                        continue
                    if _NON_METRIC_TAIL_RE.match(after_num):
                        continue
                    if not re.search(
                        r"(?:为|是|达到|达|约|的|[:=：]|\bis\b|\bwas\b|\bachieved\b|\breached\b|\bobtained\b|\bscored\b|'s)",
                        before_num,
                        re.I,
                    ):
                        continue
                    metric_m = _METRIC_SUFFIX_RE.search(before_num)
                    if not metric_m:
                        metric_m = re.search(_METRIC_SUFFIX_RE.pattern.rstrip("$"), before_num, re.I)
                    metric = _label(metric_m.group(1)) if metric_m else ""
                    number = _normalized_number(num_m.group())
                    if number is not None:
                        result[offset] = (ent, metric, number)
    return result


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
    # The existing hand-built ledger interface infers precision from its display.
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
            # Keep the producer's exact integer display and allow declared
            # significant-digit rounding of an integer into scientific notation.
            registered = _normalized_number(str(item.get("display_value", "")))
            rendered = (str(int(units)) if units == units.to_integral_value() and value == registered
                        else format(units if abs(units) >= 2 ** 53 else float(units), spec))
        else:
            # Use the existing format engine; large integers retain their decimal identity.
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
                    # A number outside the arithmetic context cannot acquire evidence.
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
