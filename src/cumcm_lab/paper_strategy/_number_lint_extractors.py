"""Number masking, metric normalization, and entity-metric-value prose/table extractors."""

from __future__ import annotations

import re
from decimal import Decimal, DecimalException, InvalidOperation
from typing import Iterable

NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])(?<!\d\.)[-+]?(?:(?:\d{1,3}(?:,\d{3})+(?:,\d+)*|\d+)(?:\.\d*)?|\.\d+)"
    r"(?:[eE][-+]?\d+|\s*×\s*10\s*\^\s*(?:\{\s*[-+]?\d+\s*\}|[-+]?\d+))?(?:\.\d+|[eE][-+]?\d*)*(?:\s*%)?"
)
MULTI_DOT_LITERAL_PATTERN = re.compile(r"^\d+(?:\.\d+){2,}$")
NUMBER_TRANSLATION = str.maketrans("０１２３４５６７８９．，％＋－−", "0123456789.,%+--")
UNIT_SUFFIX = re.compile(r"\s*((?:nm|μm|µm|um|mm|cm|km|m|kg|g|ns|μs|µs|us|ms|s|min|h|pa|kpa|mpa|℃|°c)[²³]?)(?![A-Za-z0-9µμ²³])", re.I)
EXPERIMENT_PATTERN = re.compile(r"EXP-[A-Z0-9_-]+-\d{3,}")
STRUCTURAL_REF_PATTERN = re.compile(
    r"(?<![0-9A-Za-z.])(?:(?:表|图|式|公式|定理|命题|引理|推论|算法|步骤|阶段|章节|问题|附录)"
    r"[ \t]*(?:[（(][0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?[）)]|[0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?)"
    r"(?:[ \t]*[~～—–\-、][ \t]*(?:[（(][0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?[）)]|[0-9]+(?:\.[0-9]+)*(?:[a-zA-Z]|\([a-zA-Z0-9]+\))?))*"
    r"|第[ \t]*[0-9]+(?:\.[0-9]+)*[ \t]*(?:节|章|部分|条|小节|问|步|阶段))(?![0-9A-Za-z.,_%％×])"
)


def _mask_span(masked: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        if masked[idx] != "\n":
            masked[idx] = " "


def _mask_link_destinations(text: str) -> str:
    masked = list(text)
    for match in re.finditer(r"\]\(", text):
        index, depth = match.end(), 1
        while index < len(text) and text[index] != "\n":
            if text[index] == "\\":
                index += 2
                continue
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
                if depth == 0:
                    _mask_span(masked, match.end(), index)
                    break
            index += 1
    for pattern in (
        r"(?m)^ {0,3}(`{3,}|~{3,})[\s\S]*?^ {0,3}\1[ \t]*$", r"```[\s\S]*?```", r"~~~[\s\S]*?~~~",
        r"\\begin\{(?:lstlisting|verbatim)\}[\s\S]*?\\end\{(?:lstlisting|verbatim)\}",
        r"(?ms)^#{1,6}[ \t]*(?:(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、.． \t]+)?参考文献(?:\b|[ \t]*$)[\s\S]*?(?=^#{1,6}[ \t]+|\Z)",
        r"\\begin\{thebibliography\}[\s\S]*?\\end\{thebibliography\}",
        r"\\(?:label|ref|eqref|cite|tag|bibitem)\{[^}]*\}", r"(?m)^[ \t]*[（(][0-9]+(?:\.[0-9]+)*[）)][ \t]*$",
        r"(?i)\b(?:python|sympy|numpy|scipy|pandas|statsmodels|matplotlib|xelatex|lualatex|pdflatex|texlive|ubuntu|windows|macos|linux|cuda|pytorch|sklearn|scikit-learn|version|ver\.?)[ \t]+\d+(?:\.\d+){2,}\b",
    ):
        for match in re.finditer(pattern, text):
            _mask_span(masked, match.start(), match.end())
    for match in STRUCTURAL_REF_PATTERN.finditer(text):
        if UNIT_SUFFIX.match(text, match.end()) is None and re.match(r"\s*(?:%|％|×\s*10)", text[match.end() :]) is None:
            _mask_span(masked, match.start(), match.end())
    for pattern in (r"(?m)^(#{1,6}[ \t]+)([0-9]+(?:\.[0-9]+)*)(?=[.、．]?[ \t])", r"(?m)^([ \t]*)([0-9]+)[.)、](?=[ \t]+\S)"):
        for match in re.finditer(pattern, text):
            _mask_span(masked, match.start(2), match.end(2))
    return "".join(masked)


def extract_numbers(text: str, *, equivalent: bool = False) -> list[tuple[str, int]]:
    result = []
    for match in NUMBER_PATTERN.finditer(_mask_link_destinations(text).translate(NUMBER_TRANSLATION)):
        token = text[match.start() : match.end()]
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
    if "," in text and re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d*)?", re.split(r"[eE×]", text, maxsplit=1)[0].rstrip("%")):
        text = text.replace(",", "")
    return re.sub(r"\s*×\s*10\s*\^\s*(?:\{\s*([-+]?\d+)\s*\}|([-+]?\d+))", lambda m: "e" + (m[1] or m[2]), text)


def _normalized_number(text: str) -> Decimal | None:
    try:
        lit = _number_literal(text)
        value = Decimal(lit.rstrip("%"))
        if lit.endswith("%") and value.is_finite():
            sign, digits, exponent = value.as_tuple()
            value = Decimal((sign, digits, exponent - 2))
        return value
    except InvalidOperation:
        return None


def normalize_unit(unit: str) -> str:
    u = unit.strip().casefold().replace("μ", "u")
    return "" if u in {"%", "％"} else u


def _label(text: str) -> str:
    return " ".join(re.sub(r"\\(?:textbf|mathbf|mathrm|emph)\{([^{}]*)\}", r"\1", text).strip(" *$").casefold().split())


PROPRIETARY_CANONICAL_METRICS: frozenset[str] = frozenset({
    "accuracy", "precision", "recall", "specificity", "f1", "macro_f1", "micro_f1", "weighted_f1",
    "roc_auc", "pr_auc", "map", "rmse", "mae", "mape", "smape", "mse", "r2",
})
_METRIC_CANONICAL: dict[str, str] = {
    "准确率": "accuracy", "正确率": "accuracy", "分类准确率": "accuracy", "分类正确率": "accuracy",
    "acc": "accuracy", "accuracy": "accuracy", "classification accuracy": "accuracy",
    "精确率": "precision", "查准率": "precision", "precision": "precision",
    "召回率": "recall", "查全率": "recall", "recall": "recall",
    "特异度": "specificity", "特异性": "specificity", "specificity": "specificity",
    "均方根误差": "rmse", "rmse": "rmse", "root mean square error": "rmse", "root mean squared error": "rmse",
    "平均绝对误差": "mae", "mae": "mae", "mean absolute error": "mae",
    "平均绝对百分比误差": "mape", "mape": "mape", "mean absolute percentage error": "mape",
    "对称平均绝对百分比误差": "smape", "smape": "smape",
    "均方误差": "mse", "mse": "mse", "mean square error": "mse", "mean squared error": "mse",
    "决定系数": "r2", "可决系数": "r2", "拟合优度": "r2", "r2": "r2", "r²": "r2", "r^2": "r2", "r-squared": "r2",
    "f1": "f1", "f1值": "f1", "f1分数": "f1", "f1得分": "f1", "f1-score": "f1", "f1 score": "f1", "f1_score": "f1",
    "macro-f1": "macro_f1", "macro f1": "macro_f1", "macro_f1": "macro_f1", "宏平均f1": "macro_f1", "宏平均f1值": "macro_f1", "宏f1": "macro_f1",
    "micro-f1": "micro_f1", "micro f1": "micro_f1", "micro_f1": "micro_f1", "微平均f1": "micro_f1", "微平均f1值": "micro_f1", "微f1": "micro_f1",
    "weighted-f1": "weighted_f1", "weighted f1": "weighted_f1", "weighted_f1": "weighted_f1", "加权f1": "weighted_f1",
    "roc-auc": "roc_auc", "roc auc": "roc_auc", "roc_auc": "roc_auc", "auc": "roc_auc", "auroc": "roc_auc",
    "pr-auc": "pr_auc", "pr auc": "pr_auc", "pr_auc": "pr_auc", "auprc": "pr_auc", "map": "map", "mean average precision": "map",
}
_METRIC_SPLIT_PREFIX_RE = re.compile(
    r"^(?:(?:在\s*)?(?:训练集|训练样本|训练数据(?:集)?|验证集|验证样本|验证数据(?:集)?|开发集|校验集|测试集|测试样本|测试数据(?:集)?|留出集|样本内|样本外)(?:上|中|内)?(?:的)?|"
    r"(?:(?:on|in|for)\s+(?:the\s+)?)?(?:train(?:ing)?|val(?:idation)?|dev(?:elopment)?|test(?:ing)?|hold-?out|in-sample|out-of-sample)(?:\s+(?:set|split|data(?:set)?|samples?|fold|subset))?\s+)",
    re.I,
)


def _canonical_metric(metric: str) -> str:
    norm = _label(metric)
    if not norm:
        return ""
    if norm in _METRIC_CANONICAL:
        return _METRIC_CANONICAL[norm]
    stripped = _METRIC_SPLIT_PREFIX_RE.sub("", norm).strip()
    if stripped in _METRIC_CANONICAL:
        return _METRIC_CANONICAL[stripped]
    return _METRIC_CANONICAL.get(re.sub(r"[\s_-]+", "_", stripped), stripped or norm)


_LEADING_CONNECTIVE_RE = re.compile(
    r"^(?:(?:实验|测试|结果)?(?:表明|显示|说明|可见|发现)|综上(?:所述)?|此外|另外|同时|其中|因此|并且|然而|但是|不过|而|但|且|"
    r"in\s+contrast|meanwhile|however|whereas|while|where|with|and|but)\s*[,，:：]?\s*",
    re.I,
)
_METRIC_TOKEN_PATTERN = (
    r"macro[\s_-]?f1|micro[\s_-]?f1|weighted[\s_-]?f1|roc[\s_-]?auc|pr[\s_-]?auc|auroc|auprc|"
    r"f1(?:[\s_-]?score|值|分数|得分)?|classification\s+accuracy|accuracy|acc|precision|recall|specificity|auc|"
    r"rmse|mae|mape|smape|mse|r\^2|r-squared|r2|r²|对称平均绝对百分比误差|平均绝对百分比误差|均方根误差|平均绝对误差|均方误差|"
    r"宏平均f1(?:值)?|微平均f1(?:值)?|宏f1|微f1|加权f1|决定系数|可决系数|拟合优度|"
    r"分类准确率|分类正确率|准确率|正确率|精确率|查准率|召回率|查全率|特异度|特异性|"
    r"预测精度|求解精度|精度|相对误差|求解误差|预测误差|误差|损失|得分|分数|loss|score|error"
)
_METRIC_SUFFIX_RE = re.compile(rf"(?:的|'s)?\s*({_METRIC_TOKEN_PATTERN})\s*$", re.I)
_SPLIT_ONLY_SUBJECT_RE = re.compile(
    r"^(?:(?:在|于)\s*)?(?:训练集|训练样本|训练数据(?:集)?|验证集|验证样本|验证数据(?:集)?|开发集|校验集|测试集|测试样本|测试数据(?:集)?|留出集|样本内|样本外)(?:上|中|内)?$|"
    r"^(?:(?:on|in|for|across)\s+)?(?:the\s+)?(?:train(?:ing)?|val(?:idation)?|dev(?:elopment)?|test(?:ing)?|hold-?out|in-sample|out-of-sample)(?:\s+(?:set|split|data(?:set)?|samples?|fold|subset))?$",
    re.I,
)
_TRAILING_SPLIT_QUALIFIER_RE = re.compile(
    r"(?:在\s*(?:训练集|训练样本|训练数据(?:集)?|验证集|验证样本|验证数据(?:集)?|开发集|校验集|测试集|测试样本|测试数据(?:集)?|留出集|样本内|样本外)(?:上|中|内)?|"
    r"\s+(?:on|in|for)\s+(?:the\s+)?(?:train(?:ing)?|val(?:idation)?|dev(?:elopment)?|test(?:ing)?|hold-?out|in-sample|out-of-sample)(?:\s+(?:set|split|data(?:set)?|samples?|fold|subset))?)\s*$",
    re.I,
)
_DELTA_PREFIX_RE = re.compile(r"(?:提升|提高|降低|下降|增加|减少|增长|高出|低出|超出|差值|差距|相差|多出|少于|\bby|\bmore\s+than|\bless\s+than|\bover|\bdelta|\bmargin\s+of|±|\+/-)\s*$", re.I)
_NON_METRIC_TAIL_RE = re.compile(r"^\s*(?:折|轮|次|层|维|步|期|个|组|例|份|年|月|日|天|小时|分钟|秒|毫秒|epochs?\b|folds?\b|layers?\b|runs?\b|steps?\b|samples?\b|groups?\b|seconds?\b|minutes?\b|hours?\b)", re.I)
_CLAUSE_SPLIT_RE = re.compile(r"[,，;；。！？]|优于|低于|高于|超过|落后于|相比于?|对比|\bwhile\b|\bwhereas\b|\bversus\b|\bvs\.?\b|\band\b", re.I)
_LATEX_CELL_WRAP_RE = re.compile(r"\\(?:textbf|mathbf|mathrm|emph)\{([^{}]*)\}")


def _clean_subject(text: str) -> str:
    cleaned = _label(text)
    while (updated := _LEADING_CONNECTIVE_RE.sub("", cleaned).strip(" ,，:：")) != cleaned:
        cleaned = updated
    return cleaned


def _normalize_subject_entity(subject: str) -> str:
    cleaned = _clean_subject(subject)
    if not cleaned or _SPLIT_ONLY_SUBJECT_RE.fullmatch(cleaned):
        return ""
    stripped = _TRAILING_SPLIT_QUALIFIER_RE.sub("", cleaned).strip()
    return stripped if (stripped and not _SPLIT_ONLY_SUBJECT_RE.fullmatch(stripped)) else cleaned


def _split_entity_metric(subject: str, known_entities: tuple[str, ...]) -> tuple[str, str]:
    cleaned = _clean_subject(subject)
    if not cleaned:
        return "", ""
    best: tuple[int, int, str] | None = None
    for entity in known_entities:
        if cleaned == entity:
            return entity, ""
        pat = rf"(?<![A-Za-z0-9_]){re.escape(entity)}(?![A-Za-z0-9_])" if entity.isascii() else re.escape(entity)
        for m in re.finditer(pat, cleaned, re.I):
            cand = (m.end(), len(entity), entity)
            if best is None or cand[:2] > best[:2]:
                best = cand
    if best is not None:
        rest = _TRAILING_SPLIT_QUALIFIER_RE.sub("", cleaned[best[0] :])
        return best[2], re.sub(r"^(?:的|'s|\s)+", "", rest).strip()
    if (fm := _METRIC_SUFFIX_RE.fullmatch(cleaned)) and _canonical_metric(fm.group(1)) in PROPRIETARY_CANONICAL_METRICS:
        return "", _label(fm.group(1))
    if "的" in cleaned:
        left, _, right = cleaned.rpartition("的")
        return _normalize_subject_entity(left), _label(right)
    if (m := _METRIC_SUFFIX_RE.search(cleaned)) and m.start() > 0:
        return _normalize_subject_entity(cleaned[: m.start()]), _label(m.group(1))
    return _normalize_subject_entity(cleaned), ""


def _token_rounding_tolerance(token: str) -> Decimal:
    lit = _number_literal(token).lower()
    is_pct = lit.endswith("%")
    core = lit[:-1] if is_pct else lit
    try:
        mantissa, exp = (core.split("e", 1)[0], int(core.split("e", 1)[1])) if "e" in core else (core, 0)
    except ValueError:
        return Decimal(0)
    decimals = len(mantissa.split(".", 1)[1]) if "." in mantissa else 0
    return Decimal((0, (5,), exp - decimals - (2 if is_pct else 0) - 1))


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
        st = seg.strip()
        left = seg.find("|") + 1 if st.startswith("|") else 0
        right = seg.rfind("|") if st.endswith("|") and seg.rfind("|") >= left else len(seg)
        cells, pos = [], left
        for part in seg[left:right].split("|"):
            cells.append((pos, part))
            pos += len(part) + 1
        return cells
    cells, pos = [], 0
    for sep in re.finditer(r"(?<!\\)&", seg):
        cells.append((pos, seg[pos : sep.start()]))
        pos = sep.end()
    cells.append((pos, seg[pos:]))
    return cells


def _extract_cell_number(cell_text: str) -> tuple[str, int] | None:
    unwrapped = _LATEX_CELL_WRAP_RE.sub(r"\1", cell_text.rstrip(" \\$*\r").lstrip(" $*")).strip(" $*")
    if not unwrapped or not NUMBER_PATTERN.fullmatch(unwrapped):
        return None
    idx = cell_text.find(unwrapped)
    return (unwrapped, idx) if idx >= 0 else None


def labeled_numbers(text: str, *, known_entities: Iterable[str] | None = None) -> dict[int, tuple[str, str, Decimal]]:
    result: dict[int, tuple[str, str, Decimal]] = {}
    headers: list[str] = []
    known = tuple(sorted({_label(i) for i in (known_entities or ()) if _label(i)}, key=len, reverse=True))
    text = text.replace(r"\%", " %").translate(NUMBER_TRANSLATION)
    num_tok = r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)"
    split_opt = rf"((?:(?:out-of-sample|in-sample|test(?:ing)?|train(?:ing)?|val(?:idation)?)\s+)?(?:{_METRIC_TOKEN_PATTERN}))"
    cite_note = r"(?:\s*(?:[（(](?:见|参见|如|see\b|cf\.?\b)[^）)\n]{0,40}[）)]))?"
    paired_zh = re.compile(rf"([^，,；。！？、和与]{{1,30}}?)(?:和|与|、)([^，,；。！？、]{{1,30}}?)的([^，,；。！？]{{1,25}}?)分别(?:为|是|达到|达)\s*{num_tok}\s*(?:和|与|、|，|,)\s*{num_tok}")
    paired_en = re.compile(rf"\b([A-Za-z][A-Za-z0-9 _-]{{0,28}}?)\s+and\s+([A-Za-z][A-Za-z0-9 _-]{{0,28}}?)\s+(?:achieved|reached|obtained|scored|had|yielded)\s+(?:an?\s+)?(?:({_METRIC_TOKEN_PATTERN}|[A-Za-z0-9_-]{{1,20}})\s+(?:of\s+)?)?{num_tok}\s+and\s+{num_tok}\s*,?\s*respectively\b", re.I)
    stmt_re = re.compile(rf"\s*([^:=：]{{1,60}}?)(?:为|是|达到|达|[:=：]|\s+(?:is|was|are|were|achieved|reached|obtained|scored|attained|yielded)\b)\s*{num_tok}{cite_note}\s*\.?\s*", re.I)
    possessive_re = re.compile(rf"\s*([^:=：]{{1,50}}?)(?:的|'s)\s*{num_tok}{cite_note}\s*\.?\s*", re.I)
    en_verb_metric_re = re.compile(rf"\s*(?:([A-Za-z0-9][A-Za-z0-9 _'()-]{{0,55}}?)\s+)?(?:achieved|achieves|reached|reaches|obtained|obtains|scored|scores|attained|attains|yielded|yields|delivered|delivers|recorded|records|had|has|holds|held|maintains|maintained|exhibits|exhibited|shows|showed)\s+(?:(?:an?|the)\s+)?{split_opt}\s+(?:of|at|=|:)\s*{num_tok}(?:\s+(?:on|in|across|for|under)\b[^,.;!?]*)?\s*\.?\s*", re.I)
    en_verb_num_metric_re = re.compile(rf"\s*([A-Za-z0-9][A-Za-z0-9 _'()-]{{0,55}}?)\s+(?:achieved|achieves|reached|reaches|obtained|obtains|scored|scores|attained|attains|yielded|yields|delivered|delivers|recorded|records|had|has)\s+{num_tok}\s+{split_opt}(?:\s+(?:on|in|across|for|under)\b[^,.;!?]*)?\s*\.?\s*", re.I)
    en_metric_of_ent_re = re.compile(rf"\s*(?:the\s+)?{split_opt}\s+(?:of|for)\s+([A-Za-z0-9][A-Za-z0-9 _'()-]{{0,45}}?)\s+(?:is|was|are|were|reached|reaches|achieved|achieves|equals|equaled|[:=])\s*{num_tok}(?:\s+(?:on|in|across|for|under)\b[^,.;!?]*)?\s*\.?\s*", re.I)
    zh_verb_num_metric_re = re.compile(rf"\s*([^:=：，,；。！？]{{0,40}}?)(?:取得|获得|达到|实现|保持|具有|录得)了?\s*{num_tok}\s*的\s*({_METRIC_TOKEN_PATTERN}){cite_note}\s*\.?\s*", re.I)
    inline_metric_eq_re = re.compile(rf"(?<![A-Za-z0-9_-]){split_opt}\s*(?:[:=：]|(?:\s+(?:of|at|is|was|equals)\s+))\s*{num_tok}", re.I)
    entity_res = [(ent, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(ent)}(?![A-Za-z0-9_])", re.I) if ent.isascii() else re.compile(re.escape(ent), re.I)) for ent in known]

    for line in re.finditer(r"[^\n]+", text):
        raw = line.group()
        if "|" in raw or "&" in raw:
            split = "|" if "|" in raw else "&"
            segments = [(line.start(), raw)]
            if split == "&" and r"\\" in raw:
                segments, seg_pos = [], 0
                for brk in re.finditer(r"\\\\", raw):
                    segments.append((line.start() + seg_pos, raw[seg_pos : brk.start()]))
                    seg_pos = brk.end()
                if seg_pos < len(raw):
                    segments.append((line.start() + seg_pos, raw[seg_pos:]))
            for seg_start, seg in segments:
                if split not in seg or (split == "|" and re.fullmatch(r"[\s|:-]+", seg)):
                    continue
                cells = _split_table_cells(seg, split)
                if len(cells) < 2:
                    continue
                label = _label(re.sub(r"\\(?:midrule|hline|toprule|bottomrule)\s*", "", cells[0][1]))
                extracted = [_extract_cell_number(c_text) for _, c_text in cells[1:]]
                if not any(extracted):
                    headers = [_label(c_text.rstrip(" \\$*\r").lstrip(" $*")) for _, c_text in cells[1:]]
                    continue
                for i, ((cell_start, _), parsed_num) in enumerate(zip(cells[1:], extracted)):
                    if label and parsed_num is not None and (num := _normalized_number(parsed_num[0])) is not None:
                        metric = headers[i] if len(headers) == len(extracted) and headers[i] else f"#{i + 1}"
                        result[seg_start + cell_start + parsed_num[1]] = (label, metric, num)
            continue
        if not re.match(r"\s*\\(?:midrule|hline|toprule|bottomrule)", raw):
            headers = []
        for pair in paired_zh.finditer(raw):
            for raw_name, pos in ((pair[1], 4), (pair[2], 5)):
                if (amt := _normalized_number(pair[pos])) is not None:
                    result[line.start() + pair.start(pos)] = (_clean_subject(raw_name), _label(pair[3]), amt)
        for pair in paired_en.finditer(raw):
            for raw_name, pos in ((pair[1], 4), (pair[2], 5)):
                if (amt := _normalized_number(pair[pos])) is not None:
                    result[line.start() + pair.start(pos)] = (_clean_subject(raw_name), _label(pair[3] or ""), amt)
        c_pos, sub_clauses = 0, []
        for sep in _CLAUSE_SPLIT_RE.finditer(raw):
            sub_clauses.append((c_pos, raw[c_pos : sep.start()]))
            c_pos = sep.end()
        sub_clauses.append((c_pos, raw[c_pos:]))
        for clause_start, clause_text in sub_clauses:
            if not clause_text.strip():
                continue
            hit: tuple[int, str, str, str] | None = None
            if m := en_verb_metric_re.fullmatch(clause_text):
                hit = (m.start(3), _normalize_subject_entity(m[1] or ""), _label(m[2]), m[3])
            elif m := en_verb_num_metric_re.fullmatch(clause_text):
                hit = (m.start(2), _normalize_subject_entity(m[1]), _label(m[3]), m[2])
            elif m := en_metric_of_ent_re.fullmatch(clause_text):
                hit = (m.start(3), _normalize_subject_entity(m[2]), _label(m[1]), m[3])
            elif m := zh_verb_num_metric_re.fullmatch(clause_text):
                hit = (m.start(2), _normalize_subject_entity(m[1]), _label(m[3]), m[2])
            if hit is not None:
                offset = line.start() + clause_start + hit[0]
                if offset not in result and (hit[1] or _canonical_metric(hit[2]) in PROPRIETARY_CANONICAL_METRICS) and (num := _normalized_number(hit[3])) is not None:
                    result[offset] = (hit[1], hit[2], num)
                continue
            if stmt := (stmt_re.fullmatch(clause_text) or possessive_re.fullmatch(clause_text)):
                offset = line.start() + clause_start + stmt.start(2)
                if offset in result or _DELTA_PREFIX_RE.search(clause_text[: stmt.start(2)]):
                    continue
                name, metric = _split_entity_metric(stmt[1], known)
                tail = raw[clause_start + stmt.end(2) :]
                if (name or _canonical_metric(metric) in PROPRIETARY_CANONICAL_METRICS) and not (_NON_METRIC_TAIL_RE.match(tail) and not (metric and tail.strip()[:1] in metric)):
                    if (num := _normalized_number(stmt[2])) is not None:
                        result[offset] = (name, metric, num)
                continue
            for m_inl in inline_metric_eq_re.finditer(clause_text):
                offset = line.start() + clause_start + m_inl.start(2)
                inl_m = _label(m_inl[1])
                if offset not in result and _canonical_metric(inl_m) in PROPRIETARY_CANONICAL_METRICS and (num := _normalized_number(m_inl[2])) is not None:
                    result[offset] = ("", inl_m, num)
        if entity_res:
            hits: list[tuple[int, int, str]] = []
            for ent, ent_re in entity_res:
                for m in ent_re.finditer(raw):
                    if not any(not (m.end() <= hs or m.start() >= he) for hs, he, _ in hits):
                        hits.append((m.start(), m.end(), ent))
            hits.sort(key=lambda item: item[0])
            for idx_h, (_, h_end, ent) in enumerate(hits):
                span_end = hits[idx_h + 1][0] if idx_h + 1 < len(hits) else len(raw)
                if punct := re.search(r"[。！？;；,，]", raw[h_end:span_end]):
                    span_end = h_end + punct.start()
                span = raw[h_end:span_end]
                for num_m in NUMBER_PATTERN.finditer(span):
                    offset = line.start() + h_end + num_m.start()
                    before_num, after_num = span[: num_m.start()], raw[h_end + num_m.end() :]
                    if offset in result or _DELTA_PREFIX_RE.search(before_num) or _NON_METRIC_TAIL_RE.match(after_num):
                        continue
                    if re.search(r"(?:为|是|达到|达|约|的|[:=：]|\bis\b|\bwas\b|\bachieved\b|\breached\b|\bobtained\b|\bscored\b|'s)", before_num, re.I):
                        mm = _METRIC_SUFFIX_RE.search(before_num) or re.search(_METRIC_SUFFIX_RE.pattern.rstrip("$"), before_num, re.I)
                        if (num := _normalized_number(num_m.group())) is not None:
                            result[offset] = (ent, _label(mm.group(1)) if mm else "", num)
    return result
