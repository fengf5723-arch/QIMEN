"""Evidence-oriented language lint without AI-probability claims."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .config import atomic_write_object


PATTERNS = {
    "EMPTY_SIGNIFICANCE": r"具有(?:十分|非常|重要)?意义|意义重大",
    "TEMPLATE_TRANSITION": r"首先.{0,20}其次.{0,20}(?:再次|最后)",
    "UNSUPPORTED_IMPROVEMENT": r"显著(?:提高|提升|改善)",
    "UNSUPPORTED_REASONABLE": r"科学合理|准确可靠",
    "INNOVATION_CLICHE": (
        r"本文创新性地|首次提出|突破性|"
        r"(?i:\b(?:innovative|novel|groundbreaking|excellent)\b|"
        r"significant improvement)"
    ),
    "MODEL_STACKING": r"采用.{0,30}(?:模型|算法).{0,30}(?:模型|算法).{0,30}(?:模型|算法)",
    "CAUSAL_UPGRADE": (
        r"(?:导致|造成|必然引起|决定了)|"
        r"(?i:\b(?:directly\s+causes?|causes|causal\s+effects?|causally\s+(?:determines?|causes?)|proves?\s+causality)\b)"
    ),
    "OPTIMALITY_UPGRADE": (
        r"全局最优|绝对最优|必然最优|"
        r"(?i:\b(?:globally\s+optimal|global\s+optimum|global\s+optimality|absolutely\s+optimal|guaranteed\s+optimal)\b)"
    ),
    "INTERNAL_PROCESS_LEAK": (
        r"\bH1\s*[-–—~]\s*H6\b|"
        r"(?:(?i:Human\s*Gate)|人工门禁|门禁|闸门)\s*[:：]?\s*H[1-6]\b|"
        r"\bH[1-6]\s*(?:门禁|闸门|(?i:gate)\b|人工确认|阶段)|"
        r"(?i:Human\s*Gate)|PAPER_DRAFTED|SUBMISSION_READY|"
        r"Claim Ledger|workflow status|governance|approval mechanics|"
        r"hash mechanics|internal verification"
    ),
    "EMPTY_PRAISE": r"效果良好|精度较高|性能优异|鲁棒性较强|具有较好推广价值",
    "EXPERIMENT_AS_PROOF": (
        r"数值实验.{0,8}证明|实验证明了|"
        r"(?i:\b(?:statistically\s+proves?|numerically\s+proves?|empirically\s+proves?|"
        r"experiments?\s+proves?|simulations?\s+proves?|(?:results?|data)\s+proves?\s+that|proves\s+that)\b)"
    ),
    "ACCURACY_OVERCLAIM": (
        r"(?i:\b(?:100\s*%\s*accura(?:te|cy)|perfectly\s+accurate|"
        r"error[- ]free\s+predict(?:ion|ions)|zero\s+error\s+on\s+all)\b)"
    ),
    "MACHINE_LOCAL_PATH": (
        r"(?:[A-Za-z]:\\Users\\[^\s\"'`<>]+|"
        r"[A-Za-z]:/Users/[^\s\"'`<>]+|"
        r"/home/[^\s\"'`<>]+|"
        r"/Users/[^\s\"'`<>]+)"
    ),
}

OPTIMALITY_CERTIFICATE_RE = re.compile(
    r"(?:(?:MIP\s*)?Gap\s*(?:[=:≈]|为)\s*0(?:\.0+)?(?![0-9.eE])(?:\s*[%％])?|"
    r"(?:最优性)?间隙\s*(?:[=:≈]|为)\s*0(?:\.0+)?(?![0-9.eE])(?:\s*[%％])?|"
    r"零间隙|穷举验证|全枚举验证|"
    r"(?:定理|命题|引理)\s*\d+\s*证明|"
    r"\bzero\s+(?:mip\s+|optimality\s+|duality\s+)?gap\b|"
    r"\bexhaustive\s+enumeration\b|"
    r"\b(?:theorem|proposition|lemma)\s+\d+(?:\.\d+)?\s+proves?\b)",
    re.IGNORECASE,
)

OPTIMALITY_NEGATION_RE = re.compile(
    r"(?:未证明|未达到|未收敛|未能|没有|未使用|未采用|并非|不能|无法|"
    r"超时|时间上限|达到上限|局部|近似|启发式|元启发|"
    r"遗传算法|模拟退火|粒子群|蚁群|禁忌搜索|进化算法|邻域搜索|贪心算法|"
    r"却宣称|仍宣称|"
    r"\b(?:not\s+proven|unproven|failed\s+to\s+converge|time\s+limit|reached\s+the\s+limit|"
    r"local\s+search|approximate|heuristic|metaheuristic|genetic\s+algorithm|"
    r"simulated\s+annealing|particle\s+swarm|ant\s+colony|tabu\s+search|"
    r"evolutionary\s+algorithm|greedy\s+algorithm|non-?convex|still\s+claims?)\b)",
    re.IGNORECASE,
)

CAUSAL_SUBJECT_RE = re.compile(
    r"(?:约束|松弛|步长|网格|复杂度|贪心|惩罚|权重|分母|截断|剪枝|视野|稀疏|退化|奇异|病态|共线|"
    r"\b(?:constraint|constraints|relaxation|step\s+size|grid|mesh|complexity|greedy|penalty|"
    r"denominator|truncation|pruning|sparsity|degeneracy|singularity|ill-?conditioning|"
    r"collinearity|omitting|omission|violating|violation)\b)",
    re.IGNORECASE,
)

CAUSAL_EFFECT_RE = re.compile(
    r"(?:冲突|违约|违反|不可行|无解|溢出|发散|震荡|退化|奇异|病态|局部最优|局部极值|延迟|等待|"
    r"\b(?:conflict|conflicts|violation|violations|infeasibility|infeasible|overflow|"
    r"divergence|diverge|oscillation|instability|degeneracy|singularity|ill-?conditioning|"
    r"local\s+optimum|delay|delays|waiting)\b)",
    re.IGNORECASE,
)

CAUSAL_DISQUALIFIER_RE = re.compile(
    r"(?:相关|相关性|样本|回归|显著|创新|重要意义|疾病|病因|死亡|治疗|必然|"
    r"\b(?:correlation|correlat(?:ed|es)|observational|sample|survey|regression|significant|"
    r"p-?value|disease|mortality|treatment|policy|income|gdp|sales|temperature|inevitabl[ey])\b)",
    re.IGNORECASE,
)

CAUSAL_DISCLAIMER_PREFIX_RE = re.compile(
    r"(?:\b(?:does\s+not\s+(?:imply|establish|prove|indicate|demonstrate|confirm)|"
    r"do\s+not\s+(?:imply|establish|prove|indicate|demonstrate|confirm)|"
    r"cannot\s+(?:establish|prove|infer|claim|confirm)|"
    r"no\s+evidence\s+of(?:\s+a)?|not\s+(?:a\s+)?|without\s+(?:implying|establishing|claiming)|"
    r"rather\s+than(?:\s+a)?|non-?)\s*$|"
    r"\b(?:does\s+not\s+(?:imply|establish|prove|indicate|demonstrate)|"
    r"do\s+not\s+(?:imply|establish|prove|indicate|demonstrate)|"
    r"cannot\s+(?:establish|prove|infer|claim)|no\s+evidence\s+of|not\s+evidence\s+of)\b)",
    re.IGNORECASE,
)

CLAUSE_SPLIT_RE = re.compile(
    r"(?:[；;]|，\s*(?:但|但是|然而|却|不过)|,\s*(?:but|however|yet|whereas|while)\b)",
    re.IGNORECASE,
)

OPTIMALITY_SUBCLAUSE_SPLIT_RE = re.compile(
    r"(?:[，,；;：:。！？!?\n]|但|但是|然而|却|不过|仍|而(?:本文|本模型|我们|该|此)|\b(?:but|however|yet|still|nonetheless)\b)",
    re.IGNORECASE,
)

OPTIMALITY_DISCLAIMER_PREFIX_RE = re.compile(
    r"(?:不能保证|无法保证|难以保证|不保证|未证明|并未证明|尚未证明|不能证明|无法证明|"
    r"未达到|并未达到|不具备|并非|不是|不声称|不能确保|无法确保|不意味着|不代表|未必是|不一定是|"
    r"\b(?:cannot\s+guarantee|can\s+not\s+guarantee|does\s+not\s+guarantee|do\s+not\s+guarantee|"
    r"not\s+guaranteed\s+to\s+be|no\s+guarantee\s+of|without\s+guaranteeing|"
    r"not\s+proven\s+to\s+be|not\s+proved\s+to\s+be|unproven|unverified|"
    r"cannot\s+claim|does\s+not\s+claim|do\s+not\s+claim|never\s+claims?|without\s+claiming|"
    r"not\s+necessarily|may\s+not\s+be|is\s+not|are\s+not|no\s+proof\s+of)\b)",
    re.IGNORECASE,
)

OPTIMALITY_AFFIRMATIVE_CLAIM_RE = re.compile(
    r"(?:宣称|声称|断言|表明已|说明已|证明了|求得了|"
    r"\b(?:claims?\s+that|still\s+claims?|nonetheless\s+(?:obtains?|achieves?|finds?)|"
    r"asserts?\s+that|proves?\s+it\s+is)\b)",
    re.IGNORECASE,
)

PROOF_THEOREM_RE = re.compile(
    r"\b(?:theorem|lemma|proposition|corollary)\s+\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)

PROOF_EMPIRICAL_WORD_RE = re.compile(
    r"\b(?:statistically|numerically|empirically|experiment|experiments|simulation|simulations|results?|data)\b",
    re.IGNORECASE,
)

PROOF_DISCLAIMER_PREFIX_RE = re.compile(
    r"\b(?:does\s+not|do\s+not|cannot|can\s+not|never|fails?\s+to|without)\b",
    re.IGNORECASE,
)

ACCURACY_DISCLAIMER_PREFIX_RE = re.compile(
    r"\b(?:not|never|cannot\s+be|can\s+not\s+be|unlikely\s+to\s+be|far\s+from|rarely|"
    r"no\s+(?:[a-z-]+\s+){0,4}(?:model|method|algorithm|forecast(?:er)?|predictor|system|estimator)\s+(?:is|can\s+be))\b",
    re.IGNORECASE,
)

CONSEQUENCE_SPLIT_RE = re.compile(
    r"(?:[，,]\s*(?:因此|所以|因而|故而|由此)\s*|,\s*(?:therefore|thus|hence|consequently)\b)",
    re.IGNORECASE,
)

_EN_ABBREV_RE = re.compile(
    r"(?:\b(?:e\.g|i\.e|vs|al|Fig|Eq|Tab|Ref|Sec|Dr|Mr|Ms|Prof|No|St))$",
    re.IGNORECASE,
)


def _sentence_boundaries(text: str) -> list[int]:
    """Return sorted boundary indices separating Chinese and English sentences."""
    bounds: list[int] = []
    for match in re.finditer(r"[。！？\n]|[.!?](?=\s+[A-Z0-9\"'(“‘\u4e00-\u9fff]|\s*$)", text):
        pos = match.start()
        ch = match.group(0)
        if ch in {"。", "！", "？", "\n"}:
            bounds.append(pos)
            continue
        if ch == "." and pos > 0 and text[pos - 1].isdigit() and pos + 1 < len(text) and text[pos + 1].isdigit():
            continue
        if ch == "." and _EN_ABBREV_RE.search(text[max(0, pos - 12) : pos]):
            continue
        bounds.append(pos)
    return bounds


def _sentence_around(text: str, start: int, end: int) -> tuple[str, int, int]:
    bounds = _sentence_boundaries(text)
    left = -1
    right = len(text)
    for pos in bounds:
        if pos < start:
            left = pos
        elif pos >= end:
            right = pos
            break
    base = left + 1
    return text[base:right], start - base, end - base


def _clause_around(text: str, start: int, end: int) -> tuple[str, int, int]:
    sentence, rel_start, rel_end = _sentence_around(text, start, end)
    seg_start = 0
    for match in CLAUSE_SPLIT_RE.finditer(sentence):
        if match.end() <= rel_start:
            seg_start = match.end()
        elif match.start() >= rel_end:
            return sentence[seg_start : match.start()], rel_start - seg_start, rel_end - seg_start
    return sentence[seg_start:], rel_start - seg_start, rel_end - seg_start


def _subclause_prefix(clause: str, rel_start: int) -> str:
    prefix = clause[:rel_start]
    last_end = 0
    for m_sub in OPTIMALITY_SUBCLAUSE_SPLIT_RE.finditer(prefix):
        last_end = m_sub.end()
    return prefix[last_end:]


def lint_language(text: str) -> list[dict[str, str | int]]:
    findings: list[dict[str, str | int]] = []
    for code, pattern in PATTERNS.items():
        for match in re.finditer(pattern, text, flags=re.DOTALL):
            clause, rel_start, _rel_end = _clause_around(text, match.start(), match.end())
            sub_prefix = _subclause_prefix(clause, rel_start)
            matched_text = match.group(0)
            if code == "OPTIMALITY_UPGRADE":
                if (
                    OPTIMALITY_DISCLAIMER_PREFIX_RE.search(sub_prefix)
                    and not OPTIMALITY_AFFIRMATIVE_CLAIM_RE.search(sub_prefix)
                ):
                    continue
                if OPTIMALITY_CERTIFICATE_RE.search(clause) and not OPTIMALITY_NEGATION_RE.search(clause):
                    continue
            if code == "CAUSAL_UPGRADE":
                if matched_text.isascii() and CAUSAL_DISCLAIMER_PREFIX_RE.search(sub_prefix):
                    continue
                if (
                    matched_text.casefold() in {"导致", "造成", "causes"}
                    and CAUSAL_SUBJECT_RE.search(clause)
                    and CAUSAL_EFFECT_RE.search(clause)
                    and not CAUSAL_DISQUALIFIER_RE.search(clause)
                ):
                    conseq_subject_missing = False
                    for cm in CONSEQUENCE_SPLIT_RE.finditer(clause):
                        if cm.end() <= rel_start:
                            new_subj = clause[cm.end() : rel_start].strip()
                            if len(new_subj) >= 2 and not CAUSAL_SUBJECT_RE.search(new_subj):
                                conseq_subject_missing = True
                    if not conseq_subject_missing:
                        continue
            if code == "EXPERIMENT_AS_PROOF" and matched_text.isascii():
                if PROOF_DISCLAIMER_PREFIX_RE.search(sub_prefix):
                    continue
                if (
                    not PROOF_EMPIRICAL_WORD_RE.search(matched_text)
                    and PROOF_THEOREM_RE.search(sub_prefix)
                    and not PROOF_EMPIRICAL_WORD_RE.search(clause)
                ):
                    continue
            if code == "ACCURACY_OVERCLAIM":
                if ACCURACY_DISCLAIMER_PREFIX_RE.search(sub_prefix):
                    continue
            findings.append(
                {"code": code, "text": matched_text, "offset": match.start()}
            )
    paragraphs = [item.strip() for item in text.split("\n\n") if item.strip()]
    seen: dict[str, int] = {}
    for index, paragraph in enumerate(paragraphs):
        normalized = re.sub(r"\s+", "", paragraph)
        if len(normalized) < 24:
            continue
        if normalized in seen:
            findings.append(
                {
                    "code": "DUPLICATE_PARAGRAPH",
                    "text": paragraph[:80],
                    "offset": index,
                }
            )
        seen[normalized] = index
    return findings


def lint_language_files(
    project: Path, question_id: str, paths: Iterable[Path]
) -> tuple[Path, dict[str, object]]:
    project_root = project.resolve()
    documents = []
    for raw_path in paths:
        path = Path(raw_path)
        resolved = (
            path.resolve()
            if path.is_absolute() or path.exists()
            else (project_root / path).resolve()
        )
        findings = lint_language(resolved.read_text(encoding="utf-8"))
        rel_str = (
            resolved.relative_to(project_root).as_posix()
            if resolved.is_relative_to(project_root)
            else resolved.as_posix()
        )
        documents.append(
            {"path": rel_str, "findings": findings}
        )
    payload: dict[str, object] = {
        "schema_version": 1,
        "question_id": question_id,
        "finding_count": sum(len(item["findings"]) for item in documents),
        "documents": documents,
        "ai_probability": None,
    }
    output = project / "analysis" / f"{question_id}-paper-language-lint.json"
    atomic_write_object(output, payload)
    return output, payload
