"""Anti-AI Visual Critic adapter layer.

The critic judges rendered figures against a figure claim and the Anti-AI
visual rules.  External vision models (GLM-5.3-Flash as scout/critic) connect
through the :class:`VisualCritic` protocol; when no model endpoint is
available this package ships a deterministic mock and a manual hand-off path.
Nothing here pretends that a real external model was called.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

MAX_VISUAL_REPAIR_ROUNDS = 3

PAPER_VALUES = {"HIGH", "MEDIUM", "LOW"}
AI_STYLE_RISKS = {"LOW", "MEDIUM", "HIGH"}
EXEMPLAR_LEVELS = {"BELOW", "CLOSE", "STRONG"}

BENCHMARK_DIMENSIONS: tuple[tuple[str, float], ...] = (
    ("claim_clarity", 0.18),
    ("mathematical_relevance", 0.15),
    ("information_density", 0.10),
    ("figure_type_suitability", 0.10),
    ("annotation_quality", 0.10),
    ("academic_consistency", 0.10),
    ("paper_integration", 0.07),
    ("ai_style_risk_inverse", 0.08),
    ("reproducibility", 0.07),
    ("exemplar_similarity", 0.05),
)


@dataclass(frozen=True)
class VisualCriticRequest:
    figure_id: str
    claim: str
    figure_type: str
    paper_context: str
    round_index: int = 1
    image_path: str | None = None
    prior_instructions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.figure_id.strip() or not self.claim.strip():
            raise ValueError("VisualCriticRequest needs figure_id and claim")
        if not self.figure_type.strip() or not self.paper_context.strip():
            raise ValueError("VisualCriticRequest needs figure_type and paper_context")
        if self.round_index < 1:
            raise ValueError("round_index starts at 1")


@dataclass(frozen=True)
class FigureCritique:
    """Structured FIGURE_VERDICT for one rendered figure."""

    figure_id: str
    round_index: int
    claim: str
    keep: tuple[str, ...]
    remove: tuple[str, ...]
    change: tuple[str, ...]
    missing: tuple[str, ...]
    why: str
    paper_value: str
    ai_style_risk: str
    evidence_clarity: int
    exemplar_level: str
    benchmark: dict[str, float] = field(default_factory=dict)
    mock: bool = False
    source: str = "unknown"

    @property
    def actionable(self) -> bool:
        return bool(self.change or self.remove or self.missing)

    @property
    def composite_benchmark(self) -> float:
        if not self.benchmark:
            return 0.0
        total = 0.0
        for dimension, weight in BENCHMARK_DIMENSIONS:
            total += weight * float(self.benchmark.get(dimension, 0.0))
        return round(total * 10.0, 1)  # dims are 0-10, composite is 0-100

    def to_dict(self) -> dict[str, Any]:
        return {
            "figure_id": self.figure_id,
            "round_index": self.round_index,
            "claim": self.claim,
            "keep": list(self.keep),
            "remove": list(self.remove),
            "change": list(self.change),
            "missing": list(self.missing),
            "why": self.why,
            "paper_value": self.paper_value,
            "ai_style_risk": self.ai_style_risk,
            "evidence_clarity": self.evidence_clarity,
            "exemplar_level": self.exemplar_level,
            "benchmark": dict(self.benchmark),
            "composite_benchmark": self.composite_benchmark,
            "mock": self.mock,
            "source": self.source,
        }


class VisualCritic(Protocol):
    def critique(self, request: VisualCriticRequest) -> FigureCritique:
        """Return one structured verdict for a rendered figure."""


def build_visual_critic_prompt(request: VisualCriticRequest) -> str:
    """Single source of the Flash Visual Critic prompt (mirrored in references)."""

    prior = ""
    if request.prior_instructions:
        listed = "\n".join(f"{index}. {item}" for index, item in enumerate(request.prior_instructions, 1))
        prior = f"\n上一轮已给出的修改指令（本轮必须检查是否落实）：\n{listed}\n"
    image = f"\n图像文件：{request.image_path}\n" if request.image_path else "\n（未提供图像文件时基于图形描述审稿）\n"
    dims = ", ".join(name for name, _ in BENCHMARK_DIMENSIONS)
    return f"""你是一名严格的中国大学生数学建模竞赛（CUMCM）评委与科学图表审稿人。
请按照优秀国赛论文的视觉证据标准审查下面这张图，识别并压制 AI 生成感。

Figure ID: {request.figure_id}
Figure Claim（评委看完此图应记住的一句话数学结论）: {request.claim}
图类型（taxonomy）: {request.figure_type}
论文上下文: {request.paper_context}{image}{prior}
检查要求：
1. 该图是否真的支撑上述 Claim？不支撑时优先 REMOVE/MERGE/降级到附录，而不是美化。
2. 信息风险：主结论是否一眼可见、是否信息过载、颜色是否承担过多含义、图例是否过多、
   是否与正文或其他图重复。
3. 学术风险：单位是否缺失、变量是否定义、坐标尺度是否误导、y 轴截断是否有说明、
   样本点与拟合线是否混淆、不确定区间是否缺失或伪造、图中数字是否与正文一致。
4. Anti-AI 装饰风险：渐变、发光、阴影、过度圆角、商业 UI 元素、科技装饰、
   不必要图标、假 3D、海报式标题、Dashboard 化、无意义多色。
只输出以下结构化 verdict（不要额外解释）：
CLAIM: <图实际支持的结论，一句话>
KEEP: <保留要点，用分号分隔；没有则写 NONE>
REMOVE: <应删除元素，用分号分隔；没有则写 NONE>
CHANGE: <编号修改项，每项一行，格式 "1) ...">
MISSING: <缺失的证据元素，用分号分隔；没有则写 NONE>
WHY: <一句话说明为何这样判定>
PAPER_VALUE: HIGH|MEDIUM|LOW
AI_STYLE_RISK: LOW|MEDIUM|HIGH
EVIDENCE_CLARITY: <0-100 整数>
EXEMPLAR_LEVEL: BELOW|CLOSE|STRONG
BENCHMARK: <{dims}，各 0-10，逗号分隔，如 claim_clarity=8, mathematical_relevance=9, ...>
"""


_RESPONSE_LINE = re.compile(r"^(CLAIM|KEEP|REMOVE|CHANGE|MISSING|WHY|PAPER_VALUE|AI_STYLE_RISK|EVIDENCE_CLARITY|EXEMPLAR_LEVEL|BENCHMARK)\s*:\s*(.*)$", re.MULTILINE)


def parse_visual_critic_response(
    text: str, *, figure_id: str, round_index: int, mock: bool = False, source: str = "external"
) -> FigureCritique:
    """Parse the structured verdict; unknown or missing fields fail loudly."""

    fields: dict[str, list[str]] = {}
    for match in _RESPONSE_LINE.finditer(text):
        key, value = match.group(1), match.group(2).strip()
        fields.setdefault(key, []).append(value)
    required = {"CLAIM", "WHY", "PAPER_VALUE", "AI_STYLE_RISK", "EVIDENCE_CLARITY", "EXEMPLAR_LEVEL"}
    missing_fields = sorted(required.difference(fields))
    if missing_fields:
        raise ValueError(f"Critic response lacks fields: {', '.join(missing_fields)}")
    paper_value = fields["PAPER_VALUE"][-1].upper()
    ai_style_risk = fields["AI_STYLE_RISK"][-1].upper()
    exemplar_level = fields["EXEMPLAR_LEVEL"][-1].upper()
    if paper_value not in PAPER_VALUES:
        raise ValueError(f"Invalid PAPER_VALUE: {paper_value}")
    if ai_style_risk not in AI_STYLE_RISKS:
        raise ValueError(f"Invalid AI_STYLE_RISK: {ai_style_risk}")
    if exemplar_level not in EXEMPLAR_LEVELS:
        raise ValueError(f"Invalid EXEMPLAR_LEVEL: {exemplar_level}")
    clarity_raw = fields["EVIDENCE_CLARITY"][-1]
    if not re.fullmatch(r"\d{1,3}", clarity_raw):
        raise ValueError(f"EVIDENCE_CLARITY must be an integer 0-100, got: {clarity_raw}")
    clarity = int(clarity_raw)
    if not 0 <= clarity <= 100:
        raise ValueError(f"EVIDENCE_CLARITY out of range: {clarity}")

    def split_list(key: str) -> tuple[str, ...]:
        raw = fields.get(key, ["NONE"])[-1]
        if raw.upper() == "NONE" or not raw:
            return ()
        return tuple(dict.fromkeys(item.strip() for item in re.split(r";|；", raw) if item.strip()))

    change_items = tuple(
        dict.fromkeys(
            item.strip()
            for raw in fields.get("CHANGE", [])
            for item in re.sub(r"^\d+\)\s*", "", raw, flags=re.MULTILINE).splitlines()
            if item.strip()
        )
    )
    benchmark: dict[str, float] = {}
    for raw in fields.get("BENCHMARK", []):
        for pair in re.split(r"[,，]", raw):
            if "=" not in pair:
                continue
            name, value = pair.split("=", 1)
            name = name.strip().lower()
            if name in {dimension for dimension, _ in BENCHMARK_DIMENSIONS}:
                benchmark[name] = float(value)
    return FigureCritique(
        figure_id=figure_id,
        round_index=round_index,
        claim=fields["CLAIM"][-1],
        keep=split_list("KEEP"),
        remove=split_list("REMOVE"),
        change=change_items,
        missing=split_list("MISSING"),
        why=fields["WHY"][-1],
        paper_value=paper_value,
        ai_style_risk=ai_style_risk,
        evidence_clarity=clarity,
        exemplar_level=exemplar_level,
        benchmark=benchmark,
        mock=mock,
        source=source,
    )


class MockVisualCritic:
    """Deterministic rule-based critic for pipeline smoke tests.

    Verdicts are heuristic and always marked ``mock=True`` with
    ``source="mock"``; they must never be presented as model output.
    """

    AI_DECORATION_TOKENS = ("渐变", "发光", "阴影", "3D", "图标", "渐变色", "glow", "shadow")

    def __init__(self, *, decoration_hints: tuple[str, ...] = ()) -> None:
        self._decoration_hints = tuple(hint.lower() for hint in decoration_hints)

    def critique(self, request: VisualCriticRequest) -> FigureCritique:
        context = f"{request.claim} {request.paper_context} {request.figure_type}".lower()
        decorations = [token for token in self.AI_DECORATION_TOKENS if token.lower() in context]
        decorations += [hint for hint in self._decoration_hints if hint in context]
        ai_style_risk = "HIGH" if decorations else "LOW"
        change: list[str] = []
        missing: list[str] = []
        keep: list[str] = ["数学结论以单一主视觉承载"]
        if "单位" not in context:
            missing.append("坐标轴单位")
        if request.round_index > 1 and request.prior_instructions:
            keep.append("上一轮修改已落实")
        else:
            change.append("1) 为主结论元素加注可直接核对的标注（数值/阈值定义）")
        if decorations:
            change.append("2) 删除装饰性元素：" + ", ".join(decorations))
        benchmark = {
            "claim_clarity": 7.0,
            "mathematical_relevance": 8.0,
            "information_density": 6.0,
            "figure_type_suitability": 8.0,
            "annotation_quality": 6.0,
            "academic_consistency": 7.0,
            "paper_integration": 6.0,
            "ai_style_risk_inverse": 3.0 if decorations else 9.0,
            "reproducibility": 8.0,
            "exemplar_similarity": 6.0,
        }
        return FigureCritique(
            figure_id=request.figure_id,
            round_index=request.round_index,
            claim=request.claim,
            keep=tuple(keep),
            remove=tuple(),
            change=tuple(change),
            missing=tuple(missing),
            why="Mock 判定：基于请求文本的确定性规则，仅供管线冒烟与接口验证。",
            paper_value="MEDIUM" if change else "HIGH",
            ai_style_risk=ai_style_risk,
            evidence_clarity=70 if not decorations else 55,
            exemplar_level="CLOSE",
            benchmark=benchmark,
            mock=True,
            source="mock",
        )


class ManualHandoffCritic:
    """Two-phase critic: export a prompt file, then collect a human/model reply.

    This is the honest path when no model endpoint is reachable: the request
    and prompt are written for an external reviewer (human or GLM-5.3-Flash in
    another tool), and the response file is parsed back into a FigureCritique.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def prepare_handoff(self, request: VisualCriticRequest) -> Path:
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._directory / f"{request.figure_id}.round{request.round_index}.request.md"
        if path.exists():
            raise FileExistsError(f"Handoff request already exists: {path}")
        payload = {
            "request": {
                "figure_id": request.figure_id,
                "claim": request.claim,
                "figure_type": request.figure_type,
                "paper_context": request.paper_context,
                "round_index": request.round_index,
                "image_path": request.image_path,
                "prior_instructions": list(request.prior_instructions),
            }
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n\n---\n\n"
            + build_visual_critic_prompt(request),
            encoding="utf-8",
        )
        return path

    def collect_response(
        self, response_path: Path, *, figure_id: str, round_index: int
    ) -> FigureCritique:
        text = response_path.read_text(encoding="utf-8")
        return parse_visual_critic_response(
            text, figure_id=figure_id, round_index=round_index, source="manual_handoff"
        )

    def critique(self, request: VisualCriticRequest) -> FigureCritique:
        response = self._directory / f"{request.figure_id}.round{request.round_index}.response.txt"
        if not response.is_file():
            prepared = self.prepare_handoff(request)
            raise RuntimeError(
                "Manual hand-off pending: review the prompt and write the verdict to "
                f"{response} (request exported to {prepared})"
            )
        return self.collect_response(response, figure_id=request.figure_id, round_index=request.round_index)


@dataclass(frozen=True)
class RepairRound:
    round_index: int
    critique: FigureCritique
    repair_instructions: tuple[str, ...]


@dataclass(frozen=True)
class RepairLoopResult:
    rounds: tuple[RepairRound, ...]
    stopped_because: str
    final_critique: FigureCritique


def run_repair_loop(
    request: VisualCriticRequest,
    critic: VisualCritic,
    *,
    max_rounds: int = MAX_VISUAL_REPAIR_ROUNDS,
) -> RepairLoopResult:
    """critique -> structured repair instructions -> re-critique, capped at 3.

    Re-rendering stays with the caller: each round's ``repair_instructions``
    drive one re-render before the next critique.  Two consecutive rounds with
    only cosmetic value (no change/remove/missing) stop the loop early.
    """

    if max_rounds < 1 or max_rounds > MAX_VISUAL_REPAIR_ROUNDS:
        raise ValueError(f"max_rounds must be within 1..{MAX_VISUAL_REPAIR_ROUNDS}")
    rounds: list[RepairRound] = []
    current = request
    cosmetic_streak = 0
    for round_index in range(1, max_rounds + 1):
        verdict = critic.critique(current)
        instructions = tuple((*verdict.change, *verdict.remove, *verdict.missing))
        rounds.append(RepairRound(round_index=round_index, critique=verdict, repair_instructions=instructions))
        if not verdict.actionable:
            return RepairLoopResult(
                rounds=tuple(rounds),
                stopped_because="no actionable findings; figure accepted",
                final_critique=verdict,
            )
        # Cosmetic-only: the figure is already accepted-quality (HIGH paper
        # value, high clarity, nothing missing) yet the critic still lists
        # polish notes.  Two such rounds in a row end the loop.
        cosmetic = verdict.paper_value == "HIGH" and not verdict.missing and verdict.evidence_clarity >= 80
        cosmetic_streak = cosmetic_streak + 1 if cosmetic else 0
        if cosmetic_streak >= 2:
            return RepairLoopResult(
                rounds=tuple(rounds),
                stopped_because="two consecutive rounds only produced cosmetic notes",
                final_critique=verdict,
            )
        if round_index == max_rounds:
            break
        current = VisualCriticRequest(
            figure_id=request.figure_id,
            claim=request.claim,
            figure_type=request.figure_type,
            paper_context=request.paper_context,
            round_index=round_index + 1,
            image_path=request.image_path,
            prior_instructions=instructions,
        )
    assert rounds
    return RepairLoopResult(
        rounds=tuple(rounds),
        stopped_because=f"repair budget of {max_rounds} rounds reached",
        final_critique=rounds[-1].critique,
    )


RenderFunction = Callable[[VisualCriticRequest, tuple[str, ...]], Any]
