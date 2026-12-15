"""Semantic anti-tamper extractors for zero-drift de-AI-ese rewrite verification."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from ._number_lint_extractors import (
    PROPRIETARY_CANONICAL_METRICS,
    _METRIC_TOKEN_PATTERN,
    _canonical_metric,
    _normalized_number,
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_TEX_CITE_RE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}")
_TEX_REF_RE = re.compile(r"\\(?:eq|page|auto|c|C)?ref\{([^}]+)\}")
_TEXT_XREF_RE = re.compile(
    r"(?:\b(?:Table|Tab\.|Figure|Fig\.|Equation|Eq\.)\s*(\d+(?:\.\d+)?)|([图表公式])\s*(\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
_QUANT_NUMBER_RE = re.compile(
    r"(?<![A-Za-z_\\{])"
    r"([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*\\?[%％])?)"
    r"(?![A-Za-z_}])"
)

_KNOWN_ALGO_NAMES: frozenset[str] = frozenset({
    "lstm", "bi-lstm", "bilstm", "gru", "bigru", "rnn", "cnn", "gcn", "gat", "gnn", "mlp",
    "svm", "svr", "rf", "gbdt", "xgboost", "lightgbm", "lgbm", "catboost", "adaboost",
    "arima", "sarima", "arimax", "arch", "garch", "var", "prophet", "ets", "ewma", "kalman",
    "knn", "kmeans", "k-means", "dbscan", "pca", "pls", "lasso", "ridge", "elasticnet",
    "ols", "did", "psm", "ahp", "topsis", "dea", "gm(1,1)", "sir", "seir",
    "nsga-ii", "nsga-iii", "nsga2", "pso", "ga", "aco", "milp",
    "transformer", "bert", "roberta", "resnet", "unet", "u-net", "yolo", "yolov5", "yolov8",
    "vit", "mamba", "tcn", "informer", "patchtst", "dlinear", "n-beats", "deepar",
    "random forest", "decision tree", "naive bayes", "linear regression", "logistic regression",
    "ridge regression", "lasso regression", "gradient boosting", "support vector machine",
    "随机森林", "决策树", "支持向量机", "逻辑回归", "线性回归", "岭回归", "梯度提升", "朴素贝叶斯",
    "卷积神经网络", "图神经网络", "长短期记忆网络", "门控循环单元", "灰色预测",
    "层次分析法", "熵权法", "粒子群", "粒子群算法", "遗传算法", "模拟退火", "蚁群算法", "禁忌搜索",
})
_NON_MODEL_ACRONYMS: frozenset[str] = frozenset({
    "RMSE", "MAE", "MAPE", "SMAPE", "MSE", "AUC", "ROC", "AUROC", "AUPRC", "F1", "R2", "ACC",
    "CI", "SD", "SE", "CV", "LP", "QP", "MATH", "II", "III", "IV", "VI", "VII", "VIII", "IX",
    "AI", "ML", "DL", "NLP", "LLM", "AIGC", "IoT", "IT", "OR", "OM", "GIS", "GPS", "EV", "PV",
    "ESS", "SOC", "KPI", "ROI", "PDF", "CSV", "JSON", "HTML", "XML", "URL", "API", "CPU", "GPU",
    "RAM", "ISO", "IEEE", "USA", "UK", "EU", "GDP", "COVID",
})
_ZH_EXPLICIT_DESIGNATOR_RE = re.compile(
    r"(?:模型|方案|算法|方法|策略|基线|实验组|对照组|情景|场景|工况)\s*"
    r"(?:[甲乙丙丁戊己庚辛壬癸]|[二三四五六七八九十]+|"
    r"一(?!(?:般|致|旦|定|直|律|同|起|样|体|系列|方面|部分|阶段|步|贯|经|并|度|再|览|刀切|脉))|"
    r"[A-Za-z]\d*|\d+(?:\.\d+)*)(?![A-Za-z0-9])|"
    r"[甲乙丙丁戊己庚辛壬癸]\s*(?:模型|方案|算法|方法|策略|组)"
)
_EN_EXPLICIT_DESIGNATOR_RAW_RE = re.compile(
    r"\b(?:Model|Scheme|Algorithm|Method|Baseline|Variant|Strategy|Scenario|Case|Group)\s+"
    r"(?:[A-Z]\d*|\d+(?:[.-]\d+)*|[IVX]{1,4})\b"
)
_EN_EXPLICIT_DESIGNATOR_NORM_RE = re.compile(
    r"^(?:model|scheme|algorithm|method|baseline|variant|strategy|scenario|case|group)\s+"
    r"(?:[a-z]\d*|\d+(?:[.-]\d+)*|[ivx]{1,4})$"
)
_BARE_DESIGNATOR_NORM_RE = re.compile(r"^(?:[甲乙丙丁戊己庚辛壬癸]|[a-z]+\d+)$")
_ALGO_SUFFIX_RE = re.compile(
    r"(?:\s*(?:模型|算法|网络|方法|分类器|回归器)|\s+(?:model|algorithm|network|method|classifier|regressor))$",
    re.I,
)
_DOC_PROPRIETARY_METRIC_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("macro_f1", re.compile(r"\bmacro[\s_-]?f1\b|宏平均\s*f1(?:值)?|宏\s*f1", re.I)),
    ("micro_f1", re.compile(r"\bmicro[\s_-]?f1\b|微平均\s*f1(?:值)?|微\s*f1", re.I)),
    ("weighted_f1", re.compile(r"\bweighted[\s_-]?f1\b|加权\s*f1", re.I)),
    ("f1", re.compile(r"(?<![A-Za-z_-])f1(?:[\s_-]?score|值|分数|得分)?(?![A-Za-z0-9_-])", re.I)),
    ("roc_auc", re.compile(r"\b(?:roc[\s_-]?auc|auroc|auc)\b", re.I)),
    ("pr_auc", re.compile(r"\b(?:pr[\s_-]?auc|auprc)\b", re.I)),
    ("accuracy", re.compile(r"\baccuracy\b|\bACC\b|分类准确率|分类正确率|准确率|正确率")),
    ("precision", re.compile(r"\bprecision\b|精确率|查准率", re.I)),
    ("recall", re.compile(r"\brecall\b(?!\s+(?:that|from|how|the\b|eq))|召回率|查全率", re.I)),
    ("specificity", re.compile(r"\bspecificity\b|特异度|特异性", re.I)),
    ("rmse", re.compile(r"\brmse\b|均方根误差", re.I)),
    ("mape", re.compile(r"\bmape\b|平均绝对百分比误差", re.I)),
    ("smape", re.compile(r"\bsmape\b|对称平均绝对百分比误差", re.I)),
    ("mae", re.compile(r"\bmae\b|平均绝对误差", re.I)),
    ("mse", re.compile(r"\bmse\b|均方误差", re.I)),
    ("r2", re.compile(r"\br\^2\b|\br2\b|r²|决定系数|可决系数", re.I)),
)
_NUM_BEFORE_METRIC_RE = re.compile(
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%％]?)\s*(?:的\s*)?"
    rf"({_METRIC_TOKEN_PATTERN})(?![A-Za-z])",
    re.I,
)
_SPLIT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "train",
        re.compile(
            r"训练集|训练样本|训练数据(?:集)?|样本内|"
            r"\btrain(?:ing)?\s+(?:set|split|data(?:set)?|samples?|fold|subset)\b|"
            r"\bin-sample\b|\bon\s+(?:the\s+)?train(?:ing)?\b",
            re.I,
        ),
    ),
    (
        "val",
        re.compile(
            r"验证集|验证样本|验证数据(?:集)?|开发集|校验集|"
            r"\b(?:val(?:idation)?|dev(?:elopment)?)\s+(?:set|split|data(?:set)?|samples?|fold|subset)\b|"
            r"\bon\s+(?:the\s+)?(?:val(?:idation)?|dev)\b",
            re.I,
        ),
    ),
    (
        "test",
        re.compile(
            r"测试集|测试样本|测试数据(?:集)?|留出集|盲测集|样本外|"
            r"\b(?:test(?:ing)?|hold-?out)\s+(?:set|split|data(?:set)?|samples?|fold|subset)\b|"
            r"\bout-of-sample\b|\bon\s+(?:the\s+)?test(?:ing)?\b",
            re.I,
        ),
    ),
)
_ZH_HEAD_NOUN_RE = re.compile(
    r"(均方根误差|平均绝对百分比误差|平均绝对误差|均方误差|决定系数|拟合优度|"
    r"准确率|正确率|精确率|查准率|召回率|查全率|特异度|误差率|错误率|失效率|违约率|越限率|"
    r"收敛速度|响应时间|计算时间|运行时间|峰谷差|吞吐量|"
    r"精度|误差|偏差|残差|损失|成本|费用|开销|能耗|功耗|油耗|电耗|耗时|延迟|时延|"
    r"效率|收益|利润|产值|产量|销量|容量|负荷|负载|裕度|方差|标准差|得分|分数|概率|风险|比例|占比|比率)$"
)
_ZH_UP_VERBS = r"上升|升高|提高|提升|增加|增长|扩大|上涨|攀升|上浮|升至|升到|增至|提高到|提升至"
_ZH_DOWN_VERBS = r"下降|降低|减少|缩减|缩短|压缩|下跌|回落|下调|压低|降至|降到|减至"
_ZH_UP_NOUNS = r"涨幅|升幅|增幅|提升幅度|增长幅度|上升幅度|增加幅度"
_ZH_DOWN_NOUNS = r"降幅|跌幅|缩减幅度|下降幅度|降低幅度|减少幅度"
_ZH_TREND_VERB_RE = re.compile(
    rf"([\u4e00-\u9fffA-Za-z0-9²^_()-]{{1,24}}?)\s*"
    rf"(?:显著|明显|大幅|略微|进一步|分别|累计|平均|约|共)?"
    rf"({_ZH_UP_VERBS}|{_ZH_DOWN_VERBS})(?:了|约|达|近)?\s*"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%％]?)(?!\s*的\s*[\u4e00-\u9fffA-Za-z])"
)
_ZH_TREND_TRANS_RE = re.compile(
    rf"({_ZH_UP_VERBS}|{_ZH_DOWN_VERBS})(?:了|约)?\s*"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%％]?)\s*的\s*"
    r"([\u4e00-\u9fffA-Za-z0-9²^_-]{1,16})"
)
_ZH_TREND_NOUN_RE = re.compile(
    rf"([\u4e00-\u9fffA-Za-z0-9²^_()-]{{1,20}}?)\s*(?:的)?\s*"
    rf"({_ZH_UP_NOUNS}|{_ZH_DOWN_NOUNS})\s*(?:为|是|达|达到|约)?\s*"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%％]?)"
)
_EN_INTRANS_UP = r"increased|increases|rose|risen|grew|grown|climbed|climbs|improved|improves|expanded|expands"
_EN_INTRANS_DOWN = r"decreased|decreases|dropped|drops|fell|fallen|declined|declines|reduced|reduces|shrunk|shrank|lowered"
_EN_TREND_INTRANS_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9 _-]{1,40}?)\s+(?:was\s+|is\s+|were\s+|are\s+|has\s+been\s+|have\s+been\s+)?"
    r"(?:significantly\s+|markedly\s+|substantially\s+|slightly\s+)?"
    rf"({_EN_INTRANS_UP}|{_EN_INTRANS_DOWN})\s+(?:by\s+)"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)",
    re.I,
)
_EN_TRANS_UP = r"increases?|increased|increasing|raises?|raised|raising|improves?|improved|improving|boosts?|boosted|boosting|elevates?|elevated|elevating"
_EN_TRANS_DOWN = r"decreases?|decreased|decreasing|reduces?|reduced|reducing|cuts?|cutting|lowers?|lowered|lowering|drops?|dropped|dropping|curbs?|curbed|curbing"
_EN_TREND_TRANS_RE = re.compile(
    rf"\b({_EN_TRANS_UP}|{_EN_TRANS_DOWN})\s+([A-Za-z][A-Za-z0-9 _-]{{1,40}}?)\s+by\s+"
    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)",
    re.I,
)
_EN_TREND_NOMINAL_RE = re.compile(
    r"\b(?:an?\s+)?(?:([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s+)?"
    r"(increase|rise|growth|gain|decrease|reduction|drop|decline)\s+"
    r"(?:of\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?)\s+)?in\s+"
    r"([A-Za-z][A-Za-z0-9 _-]{1,35}?)(?=\s*(?:[,.;!?]|\bon\b|\bin\b|\bacross\b|\bunder\b|$))",
    re.I,
)
_POLARITY_OPPOSITE = {"LOW": "HIGH", "HIGH": "LOW", "BETTER": "WORSE", "WORSE": "BETTER"}
_COMPARATOR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("LOW", re.compile(r"(?:不超过|不高于|不大于)|(?<![不未非])(?:显著|明显|大幅|略|远|均|普遍)?(?<![不未非])(?:低于|小于|少于|短于|慢于)")),
    ("HIGH", re.compile(r"(?:不低于|不小于)|(?<![不未非])(?:显著|明显|大幅|略|远|均|普遍)?(?<![不未非])(?:高于|大于|多于|长于|快于|超出|超过)")),
    ("BETTER", re.compile(r"(?<![不未非])(?:显著|明显|大幅|全面|略|远|均)?(?<![不未非])(?:优于|好于|强于|胜过|领先于?)")),
    ("WORSE", re.compile(r"(?<![不未非])(?:显著|明显|大幅|全面|略|远|均)?(?:(?<![不未非])(?:劣于|差于|弱于|逊于|次于|落后于?)|不如)")),
    (
        "LOW",
        re.compile(
            r"(?:(?:significantly|markedly|substantially|slightly|much|far|consistently)\s+)?"
            r"(?<!no\s)(?<!not\s)\b(?:lower|smaller|less|fewer|shorter|slower)\s+than\b|"
            r"\bbelow\b(?=\s*(?:[-+]?\d|the\b|baseline\b|threshold\b))",
            re.I,
        ),
    ),
    (
        "HIGH",
        re.compile(
            r"(?:(?:significantly|markedly|substantially|slightly|much|far|consistently)\s+)?"
            r"(?<!no\s)(?<!not\s)\b(?:higher|larger|greater|more|longer|faster)\s+than\b|"
            r"\babove\b(?=\s*(?:[-+]?\d|the\b|baseline\b|threshold\b))",
            re.I,
        ),
    ),
    (
        "BETTER",
        re.compile(
            r"(?<!not\s)\b(?:outperforms?|outperformed|outperforming|surpasses?|surpassed)\b|"
            r"(?:(?:significantly|markedly|substantially|slightly|much|far|consistently)\s+)?(?<!not\s)\bbetter\s+than\b|"
            r"(?<!not\s)\bsuperior\s+to\b",
            re.I,
        ),
    ),
    (
        "WORSE",
        re.compile(
            r"(?<!not\s)\b(?:underperforms?|underperformed|underperforming|lags?\s+behind|lagged\s+behind)\b|"
            r"(?:(?:significantly|markedly|substantially|slightly|much|far|consistently)\s+)?(?<!not\s)\bworse\s+than\b|"
            r"(?<!not\s)\binferior\s+to\b",
            re.I,
        ),
    ),
)


def _normalize_num_token(token: str) -> str:
    cleaned = token.strip().replace(",", "").replace(r"\%", "%").replace("％", "%")
    return re.sub(r"\s+%", "%", cleaned)


def _canonical_entity_key(entity: str) -> str:
    ent = re.sub(r"\s+", " ", entity.strip().casefold())
    ent = re.sub(r"^(?:the|our|this)\s+", "", ent)
    ent = re.sub(
        r"(?<=[\u4e00-\u9fff])\s+(?=[a-z0-9甲乙丙丁戊己庚辛壬癸一二三四五六七八九十])",
        "",
        ent,
    )
    stem = _ALGO_SUFFIX_RE.sub("", ent).strip()
    if stem and stem != ent and (stem in _KNOWN_ALGO_NAMES or _BARE_DESIGNATOR_NORM_RE.fullmatch(stem)):
        return stem
    return ent


def _is_explicit_named_entity(entity: str, raw_prose: str = "") -> bool:
    ent = _canonical_entity_key(entity)
    if not ent:
        return False
    if (
        ent in _KNOWN_ALGO_NAMES
        or _ZH_EXPLICIT_DESIGNATOR_RE.fullmatch(ent)
        or _EN_EXPLICIT_DESIGNATOR_NORM_RE.fullmatch(ent)
        or _BARE_DESIGNATOR_NORM_RE.fullmatch(ent)
    ):
        return True
    if raw_prose and ent.isascii() and re.fullmatch(r"[a-z][a-z0-9_-]{1,18}", ent):
        for m in re.finditer(rf"\b{re.escape(ent)}\b", raw_prose, re.I):
            tok = m.group(0)
            if tok.upper() in _NON_MODEL_ACRONYMS:
                continue
            if sum(1 for c in tok if c.isupper()) >= 2 or any(c.isdigit() for c in tok):
                return True
    return False


def _entity_role(entity: str) -> str:
    if re.search(r"基线|对照|benchmark|\bbaseline\b", entity, re.I):
        return "baseline"
    if re.search(r"改进|所提|本文|本模型|\bproposed\b|\bimproved\b|\bour\s+model\b", entity, re.I):
        return "proposed"
    return ""


def _extract_explicit_named_entities(raw_prose: str) -> set[str]:
    cleaned = _TEX_REF_RE.sub(" ", _TEX_CITE_RE.sub(" ", _TEXT_XREF_RE.sub(" ", raw_prose)))
    found: set[str] = set()
    for m in _ZH_EXPLICIT_DESIGNATOR_RE.finditer(cleaned):
        found.add(_canonical_entity_key(m.group(0)))
    for m in _EN_EXPLICIT_DESIGNATOR_RAW_RE.finditer(cleaned):
        found.add(_canonical_entity_key(m.group(0)))
    for algo in _KNOWN_ALGO_NAMES:
        pat = rf"(?<![A-Za-z0-9_-]){re.escape(algo)}(?![A-Za-z0-9_-])" if algo.isascii() else re.escape(algo)
        if re.search(pat, cleaned, re.I):
            found.add(algo)
    for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9-]{1,15}\b", cleaned):
        tok = m.group(0)
        if tok.upper() in _NON_MODEL_ACRONYMS or _canonical_metric(tok) in PROPRIETARY_CANONICAL_METRICS:
            continue
        if sum(1 for c in tok if c.isupper()) >= 2:
            found.add(_canonical_entity_key(tok))
    return found


def _extract_doc_proprietary_metrics(prose: str) -> set[str]:
    return {canon for canon, pat in _DOC_PROPRIETARY_METRIC_PATTERNS if pat.search(prose)}


def _zh_target_head(raw_np: str) -> str:
    np_clean = re.sub(
        r"^.*?(?:且|并|而|但|后|使|将|把|令|表明|显示|说明|表现为|其中|同时|此外|模型|方案|系统|算法)",
        "",
        raw_np.strip(),
    ).strip(" 的")
    if not np_clean:
        np_clean = raw_np.strip(" 的")
    canon = _canonical_metric(np_clean)
    if canon in PROPRIETARY_CANONICAL_METRICS:
        return canon
    if m := _ZH_HEAD_NOUN_RE.search(np_clean):
        h_canon = _canonical_metric(m.group(1))
        return h_canon if h_canon in PROPRIETARY_CANONICAL_METRICS else m.group(1)
    cjk = "".join(_CJK_RE.findall(np_clean))
    return cjk[-2:] if len(cjk) >= 2 else ""


def _en_target_head(raw_np: str) -> str:
    cleaned = re.sub(r"\s+(?:of|for|on|in|across|under|at)\b.*$", "", raw_np.strip(), flags=re.I)
    cleaned = re.sub(r"^(?:the|a|an|our|this|its|overall|average|mean|total)\s+", "", cleaned, flags=re.I).strip()
    if not cleaned:
        return ""
    canon = _canonical_metric(cleaned)
    if canon in PROPRIETARY_CANONICAL_METRICS:
        return canon
    words = re.findall(r"[A-Za-z0-9²^_-]+", cleaned)
    if not words:
        return ""
    last_canon = _canonical_metric(words[-1])
    return last_canon if last_canon in PROPRIETARY_CANONICAL_METRICS else words[-1].casefold()


def _extract_trend_directions(prose: str) -> dict[tuple[str, Decimal], set[str]]:
    trends: dict[tuple[str, Decimal], set[str]] = {}
    up_zh_set = set((_ZH_UP_VERBS + "|" + _ZH_UP_NOUNS).split("|"))
    for clause in re.split(r"[。！？!?；;\n,，]+", prose):
        for m in _ZH_TREND_VERB_RE.finditer(clause):
            head, val = _zh_target_head(m.group(1)), _normalized_number(m.group(3))
            if head and val is not None:
                trends.setdefault((head, val), set()).add("up" if m.group(2) in up_zh_set else "down")
        for m in _ZH_TREND_TRANS_RE.finditer(clause):
            head, val = _zh_target_head(m.group(3)), _normalized_number(m.group(2))
            if head and val is not None:
                trends.setdefault((head, val), set()).add("up" if m.group(1) in up_zh_set else "down")
        for m in _ZH_TREND_NOUN_RE.finditer(clause):
            head, val = _zh_target_head(m.group(1)), _normalized_number(m.group(3))
            if head and val is not None:
                trends.setdefault((head, val), set()).add("up" if m.group(2) in up_zh_set else "down")
        for m in _EN_TREND_INTRANS_RE.finditer(clause):
            head, val = _en_target_head(m.group(1)), _normalized_number(m.group(3))
            if head and val is not None:
                is_up = bool(re.fullmatch(_EN_INTRANS_UP, m.group(2), re.I))
                trends.setdefault((head, val), set()).add("up" if is_up else "down")
        for m in _EN_TREND_TRANS_RE.finditer(clause):
            head, val = _en_target_head(m.group(2)), _normalized_number(m.group(3))
            if head and val is not None:
                is_up = bool(re.fullmatch(_EN_TRANS_UP, m.group(1), re.I))
                trends.setdefault((head, val), set()).add("up" if is_up else "down")
        for m in _EN_TREND_NOMINAL_RE.finditer(clause):
            num_tok = m.group(1) or m.group(3) or ""
            val = _normalized_number(num_tok) if num_tok else None
            head = _en_target_head(m.group(4))
            if head and val is not None:
                is_up = m.group(2).casefold() in {"increase", "rise", "growth", "gain"}
                trends.setdefault((head, val), set()).add("up" if is_up else "down")
    return trends


def _normalize_comp_side(side: str, raw_clause: str) -> tuple[str, str, str]:
    s = side.strip(" ,，:：。！？!?.")
    if not s:
        return "", "", ""
    if m_num := re.match(r"^([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[%％]?)", s):
        if (dec := _normalized_number(m_num.group(1))) is not None:
            return "", "", f"num:{dec}"
    s_low = _canonical_entity_key(s)
    matched_ent = next((ent for ent in sorted(_extract_explicit_named_entities(raw_clause)) if ent in s_low), "")
    head = _zh_target_head(s) if _CJK_RE.search(s) else _en_target_head(s)
    norm_key = matched_ent or head or re.sub(r"^(?:the|a|an)\s+", "", s.casefold()).strip()
    return matched_ent, head, norm_key


def _extract_comparisons(prose: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for clause in re.split(r"[。！？!?；;\n]+|(?:,\s*(?:whereas|while|but)\b)|(?:[，,]\s*(?:而|但|然而))", prose):
        if not clause or not clause.strip():
            continue
        occupied: list[tuple[int, int]] = []
        for pol, pat in _COMPARATOR_PATTERNS:
            for m in pat.finditer(clause):
                if any(not (m.end() <= s or m.start() >= e) for s, e in occupied):
                    continue
                occupied.append((m.start(), m.end()))
                lhs_raw = re.split(r"[,，]", clause[: m.start()])[-1]
                rhs_raw = re.split(r"[,，]", clause[m.end() :])[0]
                lhs_ent, lhs_head, lhs_key = _normalize_comp_side(lhs_raw, lhs_raw)
                rhs_ent, _rhs_head, rhs_key = _normalize_comp_side(rhs_raw, rhs_raw)
                records.append({
                    "lhs_ent": lhs_ent, "lhs_head": lhs_head, "lhs_key": lhs_key,
                    "pol": pol, "rhs_ent": rhs_ent, "rhs_key": rhs_key, "match": m.group(0).strip(),
                })
    return records


def _detect_polarity_reversals(orig_prose: str, rev_prose: str) -> list[dict[str, Any]]:
    orig_comps = _extract_comparisons(orig_prose)
    rev_comps = _extract_comparisons(rev_prose)
    if not orig_comps or not rev_comps:
        return []
    reversals: list[dict[str, Any]] = []

    def _pair_sig(c: dict[str, str]) -> tuple[tuple[str, str, str], str] | None:
        a, b = c["lhs_ent"], c["rhs_ent"]
        if a and b and a != b:
            return ((a, b, c["lhs_head"]), c["pol"]) if a < b else ((b, a, c["lhs_head"]), _POLARITY_OPPOSITE[c["pol"]])
        return None

    orig_pairs: dict[tuple[str, str, str], set[str]] = {}
    for c in orig_comps:
        if ps := _pair_sig(c):
            orig_pairs.setdefault(ps[0], set()).add(ps[1])
    for c in rev_comps:
        if ps := _pair_sig(c):
            for key_cand in (ps[0], (ps[0][0], ps[0][1], "")):
                orig_pols = orig_pairs.get(key_cand, set())
                opp = _POLARITY_OPPOSITE[ps[1]]
                if opp in orig_pols and ps[1] not in orig_pols:
                    reversals.append({"pair": list(ps[0]), "before": opp, "after": ps[1]})

    orig_tuples = {(c["lhs_key"], c["pol"], c["rhs_key"]) for c in orig_comps}
    rev_tuples = {(c["lhs_key"], c["pol"], c["rhs_key"]) for c in rev_comps}
    added_rev = [c for c in rev_comps if (c["lhs_key"], c["pol"], c["rhs_key"]) not in orig_tuples]
    for oc in orig_comps:
        if (oc["lhs_key"], oc["pol"], oc["rhs_key"]) in rev_tuples:
            continue
        opp = _POLARITY_OPPOSITE[oc["pol"]]
        for rc in added_rev:
            if rc["pol"] != opp or rc["rhs_key"] != oc["rhs_key"]:
                continue
            if oc["lhs_ent"] and rc["lhs_ent"] and oc["lhs_ent"] != rc["lhs_ent"]:
                continue
            if oc["rhs_key"].startswith("num:") and oc["lhs_head"] and rc["lhs_head"] and oc["lhs_head"] != rc["lhs_head"]:
                continue
            entry = {"target": oc["lhs_key"] or rc["lhs_key"], "benchmark": oc["rhs_key"], "before": oc["match"], "after": rc["match"]}
            if entry not in reversals and not reversals:
                reversals.append(entry)
    return reversals


def _extract_split_info(prose: str) -> tuple[set[str], dict[Decimal, set[str]]]:
    doc_splits = {split_name for split_name, pat in _SPLIT_PATTERNS if pat.search(prose)}
    num_splits: dict[Decimal, set[str]] = {}
    for sentence in re.split(r"[。！？!?；;\n]+", prose):
        active_splits: set[str] = set()
        for clause in re.split(r"[,，]+", sentence):
            c_splits = {sp for sp, pat in _SPLIT_PATTERNS if pat.search(clause)}
            if c_splits:
                active_splits = c_splits
            if not active_splits:
                continue
            for m_num in _QUANT_NUMBER_RE.finditer(clause):
                dec = _normalized_number(_normalize_num_token(m_num.group(1)))
                if dec is not None:
                    num_splits.setdefault(dec, set()).update(active_splits)
    return doc_splits, num_splits
