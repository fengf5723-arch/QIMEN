"""Lexical and structural style rules for QIMEN academic de-AI-ese auditing."""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "StyleRule",
    "STYLE_RULES",
    "THESIS_STYLE_RULES",
    "_ZH_NONSTAT_SIG_RE",
    "_STAT_CONTEXT_RE",
]


@dataclass(frozen=True)
class StyleRule:
    code: str
    category: str
    language: str  # "zh" | "en" | "both"
    weight: float
    pattern: re.Pattern[str]
    suggestion: str


def _rule(
    code: str, category: str, language: str, weight: float, pattern: str, suggestion: str, *, flags: int = 0
) -> StyleRule:
    return StyleRule(code, category, language, weight, re.compile(pattern, flags), suggestion)


STYLE_RULES: tuple[StyleRule, ...] = (
    _rule("ZH_FILLER_OPENER", "filler_opener", "zh", 2.0,
          r"(?:值得注意的是|需要指出的是|不难发现|显而易见|众所周知|综上所述|总而言之|总体而言|由此可见|可以预见|归根结底)",
          "Delete empty filler openers; lead directly with the evidence, mechanism, or quantitative finding."),
    _rule("ZH_BUZZWORD_CLICHE", "cliche_lexicon", "zh", 2.2,
          r"(?:赋能|重要抓手|全面助力|保驾护航|强有力支撑|至关重要|不可或缺|举足轻重|里程碑式|深刻洞察|深度融合|生态闭环|全方位|多维度)",
          "Replace corporate/AI buzzwords with concrete physical, statistical, or operational terms."),
    _rule("ZH_TRANSLATIONESE", "translationese", "zh", 2.2,
          r"(?:扮演着.{0,8}角色|在.{0,12}的大?背景下|作为一个.{0,12}框架|旨在.{0,12}提供|展现出.{0,8}潜力|进一步凸显了|为其提供了坚实的基础)",
          "Rewrite translationese into direct active academic Chinese stating what the model computes or constrains."),
    _rule("ZH_RIGID_TRANSITION", "rigid_transition", "zh", 1.8,
          r"(?:首先.{0,40}其次.{0,40}(?:再次|最后)|一方面.{0,45}另一方面|此外，值得注意的是|与此同时，本文还)",
          "Vary logical connectors and let domain dependency (problem -> constraint -> trade-off) drive paragraph flow."),
    _rule("ZH_EMPTY_HEDGING", "empty_hedging", "zh", 1.8,
          r"(?:在一定程度上|从某种意义上说|具有广阔的应用前景|具有深远的理论与现实意义|为相关领域提供了有益参考)",
          "Replace vague hedging with exact validity conditions, sensitivity bounds, or scope boundaries."),
    _rule("ZH_PARALLEL_STACKING", "parallel_stacking", "zh", 1.8,
          r"不仅.{2,24}而且.{2,24}(?:同时|还|更)",
          "Break stacked 'not only... but also... moreover' sentences into concise single-claim statements."),
    _rule("ZH_BUREAUCRATIC_ENUM", "rigid_transition", "zh", 2.2,
          r"(?:其一[，、\s].{2,90}其二|一是[，、\s]?.{2,90}二是|第一类是.{2,100}第二类是)",
          "Replace bureaucratic enumeration skeletons (其一/其二, 一是/二是) with substantive topical flow."),
    _rule("ZH_PREPOSITIONAL_PARALLEL", "parallel_stacking", "zh", 2.0,
          r"在[^，。；\n]{2,12}(?:上|层面|维度|方面|环节)[，,][^。！？\n]{4,70}[；;]\s*在[^，。；\n]{2,12}(?:上|层面|维度|方面|环节)[，,]",
          "Replace paired '在...上/层面/维度；在...上/层面/维度' parallel templates with direct subject-verb clauses."),
    _rule("ZH_COLON_PARALLEL_CLAUSE", "template_structure", "zh", 1.8,
          r"[:：][^。！？\n]{4,70}[；;][^。！？\n]{4,70}[；;][^。！？\n]{4,70}",
          "Avoid colon-led multi-semicolon listing templates; break into concise, varied sentences."),
    _rule("ZH_MACRO_HOOK_OR_PUFFERY", "filler_opener", "zh", 2.0,
          r"(?:截然不同.{0,28}(?:造成|导致)这一(?:落差|差异|现象)的关键|奠定了坚实(?:的)?基础|拓展了.{0,12}研究视角|弥补了既有研究(?:的)?不足)",
          "Delete macro contrast hooks and closing puffery; state the concrete mechanism or empirical gap."),
    _rule("ZH_ACADEMIC_CLICHE", "cliche_lexicon", "zh", 2.0,
          r"(?:折射出|精准契合|呈?梯级放大|转化效能|亟须|值得正视|弥合.{0,12}(?:落差|鸿沟|差距)|深层次剖析|全方位剖析)",
          "Replace inflated academic cliches with plainspoken verbs and measurable quantities."),
    _rule("EN_AI_LEXICON", "cliche_lexicon", "en", 2.4,
          r"\b(?:delve(?:s|d|ing)?\s+into|tapestry|pivotal|paramount|multifaceted|meticulously|seamlessly|holistic|"
          r"synergy|testament\s+to|ever[- ]evolving|rapidly\s+evolving|realm\s+of|landscape\s+of|"
          r"underscore(?:s|d)?\s+the\s+importance|beacon|intricate\s+interplay|comprehensive\s+framework|cutting[- ]edge)\b",
          "Replace overused LLM buzzwords with plain, domain-specific academic verbs and nouns.", flags=re.IGNORECASE),
    _rule("EN_FILLER_TRANSITION", "filler_opener", "en", 2.0,
          r"\b(?:it\s+is\s+(?:worth|important)\s+noting\s+that|notably,|interestingly,|crucially,|in\s+conclusion,|"
          r"to\s+summarize,|in\s+summary,|overall,|needless\s+to\s+say)\b",
          "Drop throat-clearing transition phrases and start the sentence with the concrete subject or result.", flags=re.IGNORECASE),
    _rule("EN_TEMPLATE_ROLE", "translationese", "en", 2.0,
          r"\b(?:plays?\s+a\s+(?:crucial|vital|key|pivotal|central)\s+role\s+in|"
          r"serves?\s+as\s+a\s+(?:crucial|vital|cornerstone|robust|powerful)|"
          r"not\s+only\s+[^.!?\n]{4,60}\s+but\s+also|paves?\s+the\s+way\s+for|sheds?\s+light\s+on)\b",
          "State the concrete mathematical or causal role directly instead of template idioms.", flags=re.IGNORECASE),
    _rule("EN_WORDY_NOMINALIZATION", "wordy_style", "en", 1.4,
          r"\b(?:utiliz(?:e|es|ed|ing|ation)|facilitat(?:e|es|ed|ing)|leverag(?:e|es|ed|ing)|"
          r"elucidat(?:e|es|ed|ing)|demonstrates?\s+a\s+remarkable)\b",
          "Prefer crisp plainspoken verbs ('use', 'enable', 'apply', 'clarify', 'shows').", flags=re.IGNORECASE),
    _rule("EN_MECHANICAL_CONNECTOR", "rigid_transition", "en", 1.4,
          r"(?:^|[.!?]\s+)(?:Furthermore|Moreover|Additionally|Consequently|Nevertheless),",
          "Avoid repeating mechanical sentence-initial adverbs; connect ideas via shared technical nouns.", flags=re.MULTILINE),
)

THESIS_STYLE_RULES: tuple[StyleRule, ...] = (
    _rule("ZH_THESIS_CONNECTOR_CLICHE", "cliche_lexicon", "zh", 1.6,
          r"(?:进而(?:实现|推动|促进|提升|导致|引发|增强)|由此折射|层层递进)",
          "Replace formulaic thesis connectors (进而实现/由此折射/层层递进) with explicit causal or empirical links."),
)

_ZH_NONSTAT_SIG_RE = re.compile(r"显著(?:提升|增强|改善|促进|推动|优于|高于|低于|降低|减少)")
_STAT_CONTEXT_RE = re.compile(
    r"(?:[pPtTFχ]|alpha|α|β|CI|置信|显著性水平|检验|回归|相关系数|方差分析|<\s*0\.0[015]|=\s*0\.\d)"
)
