"""Regenerate the review checklist of mistakes found in published competition papers.

Reads ``cases.jsonl`` (and ``papers.jsonl`` for competition/award metadata) from the
competition library read-only and writes a Markdown checklist.  Categories are assigned
by transparent keyword rules (``CATEGORIES`` below); one weakness may fall into several
categories, so category counts do not sum to the number of weaknesses.  Examples are
anonymised: no case id, paper id, title, team or school is printed, and weaknesses that
the curator marked as an inference (``推断``) are counted but never used as examples.

Library root: ``--library`` > ``QIMEN_COMPETITION_LIBRARY`` > ``<home>/Downloads/数学建模竞赛库``
(``cases.jsonl`` directly in the root or under ``lib/``).

审阅时不要运行本脚本。要一份任务用的工作副本时，把输出写到任务目录，
不要写进已安装的 Skill::

    python <BUNDLE_ROOT>/.agents/skills/qimen-review/scripts/build_pitfalls_checklist.py --output <OUTPUT_ROOT>/winning-paper-pitfalls.md

替换仓库里的内置清单只在开发源码中进行，核对后提交，再重建候选。
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path
from typing import Sequence

ENV_VAR = "QIMEN_COMPETITION_LIBRARY"
DEFAULT_DIRNAME = "数学建模竞赛库"
MAX_EXAMPLE_CHARS = 110
INFERENCE_MARK = "推断"

#: (key, title, what to check in the current paper, regex over the weakness text)
CATEGORIES: tuple[tuple[str, str, str, str], ...] = (
    ("numbers", "数字或表述前后不一致（摘要/正文/表格/图）",
     "摘要、正文、表格、图中的同一数字逐一对到结果清单；同一方法、参数、样本口径全文只有一个版本。",
     r"不一致|不符|矛盾|对不上|前后不一|口径|与正文|与表|摘要.{0,12}(写|称)|误引|图\?\?"),
    ("code", "正文与代码/附录实现不符",
     "正文写的算法、参数、半径、阈值与附录代码逐项核对；代码实际调用的函数与正文描述一致。",
     r"代码|附录[^，。；]{0,10}(不同|不一致|不符|却|实际)|实现[^，。；]{0,6}(不同|不一致|不符)"),
    ("reproducibility", "关键参数、规则或数据处理缺失，无法复现",
     "每个参数有取值和来源，分级/阈值规则写明，数据清洗规则给出依据和影响。",
     r"未给出|没有给出|未交代|没有交代|无法复现|无法复核|无法落地|缺具体|没有取值|未说明|经验设定|未见依据"),
    ("baseline", "缺少基线或对照",
     "每个“提升/更优”都有同口径的简单基线（不调度、贪心、均值/多数类、等权等）。",
     r"(缺少|缺乏|没有|未|无)[^，。；]{0,12}(基线|基准|对照|对比|比较)|(基线|基准|对照)[^，。；]{0,6}(缺失|缺少|缺席)"),
    ("sensitivity", "敏感性或稳健性缺失、范围过窄",
     "承重参数都做了扰动，范围有依据，敏感性对象是模型与重优化解而非仅评价公式。",
     r"灵敏度|敏感性|稳健|鲁棒|只运行一次|单次求解|只测"),
    ("validation", "验证不独立：自评、泄漏或用模型自身输出当真值",
     "测试数据与训练/调参隔离，时间序列按时间划分，验证真值不来自被验证的模型本身。",
     r"泄漏|泄露|自洽性检验|自己的输出|自身的输出|同一批数据|同一模型|不是独立|非独立|污染|未来信息"),
    ("statistics", "统计检验缺失或误用",
     "“显著/影响”有对应检验、前提、效应量和区间；列联表稀疏、多重检验等问题有处理。",
     r"统计检验|假设检验|显著|[pP] ?值|卡方|置信区间|拟合优度|[tT] ?检验|检验[^，。；]{0,4}前提"),
    ("overclaim", "结论强于证据（接近随机却称效果好、无依据的“显著提升/最优”）",
     "结论强度与指标、基线差距和最优性证明一致；接近随机水平的指标不写成“较高”。",
     r"接近随机|称.{0,8}(较高|显著|最优|提升)|声称|夸大|多数类|全部预测为"),
    ("constraints", "目标、约束或求解器与模型不一致，解违反约束",
     "求解器优化的就是模型写的目标；解逐条满足硬约束与变量界；软/硬约束写法不互相抵消。",
     r"违反|越界|超出[^，。；]{0,8}(范围|上限|下限|约束|区间)|不满足[^，。；]{0,8}约束|约束[^，。；]{0,15}(冲突|矛盾|抵消|写成)|目标[^，。；]{0,12}(不一致|求解器)|求解器[^，。；]{0,12}(不一致|不同|并不)"),
    ("assumptions", "核心假设未检验或依赖主观判断",
     "承重假设有检验或对比情景；主观筛选、权重来源和替代假设有披露。",
     r"假设|主观|未经检验"),
)


def resolve_library(explicit: str | None) -> Path:
    if explicit:
        roots = [Path(explicit).expanduser()]
    elif os.environ.get(ENV_VAR):
        roots = [Path(os.environ[ENV_VAR]).expanduser()]
    else:
        roots = [Path.home() / "Downloads" / DEFAULT_DIRNAME]
    for root in roots:
        for candidate in (root, root / "lib"):
            if (candidate / "cases.jsonl").is_file():
                return candidate
    raise FileNotFoundError(f"LIBRARY_NOT_FOUND: no cases.jsonl under {roots[0]} (set --library or {ENV_VAR})")


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def anonymise(text: str) -> str:
    text = re.sub(r"CASE-[A-Z0-9-]+|PAPER-[A-Z0-9-]+", "某论文", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_EXAMPLE_CHARS:
        cut = text[:MAX_EXAMPLE_CHARS]
        for mark in "；。，":
            position = cut.rfind(mark)
            if position >= 40:
                cut = cut[:position]
                break
        text = cut + "……"
    return text


def classify(text: str) -> list[str]:
    return [key for key, _title, _check, pattern in CATEGORIES if re.search(pattern, text)]


def build(library: Path) -> str:
    cases = read_jsonl(library / "cases.jsonl")
    papers = {p.get("paper_id"): p for p in read_jsonl(library / "papers.jsonl")}
    weaknesses: list[tuple[str, str, list[str]]] = []
    competitions: collections.Counter[str] = collections.Counter()
    awards: collections.Counter[str] = collections.Counter()
    scopes: collections.Counter[str] = collections.Counter()
    for case in cases:
        paper = papers.get(case.get("paper_id"), {})
        competitions[str(paper.get("competition_id") or case.get("competition_id") or "unknown")] += 1
        awards[str(paper.get("award") or "unknown")] += 1
        scopes[str(case.get("evidence_scope") or "unknown")] += 1
        for item in case.get("weaknesses") or []:
            text = str(item).strip()
            if text:
                weaknesses.append((str(case.get("case_id")), text, classify(text)))
    per_category: dict[str, list[tuple[str, str, list[str]]]] = collections.defaultdict(list)
    for entry in weaknesses:
        for key in entry[2]:
            per_category[key].append(entry)
    uncategorised = sum(1 for entry in weaknesses if not entry[2])

    def fmt(counter: collections.Counter[str]) -> str:
        return "、".join(f"{k} {v}" for k, v in counter.most_common())

    lines = [
        "# 已发表竞赛论文中的常见错误（审稿核对清单）",
        "",
        "> 本文件由 `scripts/build_pitfalls_checklist.py` 从竞赛库 `cases.jsonl` 生成，审阅时只读。不要在安装副本中覆盖；更新内置清单只在开发源码中重新生成并提交。",
        f"> 数据：{len(cases)} 张经验卡，{len(weaknesses)} 条 weaknesses。来源竞赛：{fmt(competitions)}；"
        f"论文 award 字段：{fmt(awards)}；evidence_scope：{fmt(scopes)}。",
        "> 这些论文来自库中登记的官方论文集等来源，award 字段为 `official_paper_set` 表示“官方收录”，不等于某一奖项等级。"
        "样本以单一竞赛为主，计数只说明“这些问题在收录论文里也常见”，不代表总体比例。",
        "> 分类：按下列关键词规则自动归类，一条可属多类，计数不可相加；"
        f"未归类 {uncategorised} 条。含“推断”的条目是整理者推断，计入次数但不作示例。",
        "",
        "用法：审阅当前论文时逐类自查；命中项按 findings 格式给出位置、证据和复验方法。"
        "示例只说明错误形态，不得作为本题事实或引用来源。",
        "",
        "| 类别 | 条目数 | 涉及卡片数 | 其中推断 |",
        "|---|---:|---:|---:|",
    ]
    ordered = sorted(CATEGORIES, key=lambda c: -len(per_category.get(c[0], [])))
    for key, title, _check, _pattern in ordered:
        entries = per_category.get(key, [])
        inferred = sum(1 for entry in entries if INFERENCE_MARK in entry[1])
        lines.append(f"| {title} | {len(entries)} | {len({e[0] for e in entries})} | {inferred} |")
    lines.append("")
    for key, title, check, pattern in ordered:
        entries = per_category.get(key, [])
        lines.append(f"## {title}（{len(entries)}）")
        lines.append("")
        lines.append(f"- 自查：{check}")
        lines.append(f"- 归类规则：`{pattern}`")
        candidates = sorted(
            (e for e in entries if INFERENCE_MARK not in e[1]),
            key=lambda e: (len(e[2]), abs(len(e[1]) - 75), e[0]),
        )
        used_cases: set[str] = set()
        shown = 0
        for case_id, text, _keys in candidates:
            if case_id in used_cases:
                continue
            lines.append(f"- 示例：{anonymise(text)}")
            used_cases.add(case_id)
            shown += 1
            if shown == 2:
                break
        if shown == 0:
            lines.append("- 示例：无可用的非推断条目。")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--library", help=f"library root (default: ${ENV_VAR} or ~/Downloads/{DEFAULT_DIRNAME})")
    parser.add_argument("--output", type=Path, help="write Markdown here instead of stdout")
    args = parser.parse_args(argv)
    try:
        library = resolve_library(args.library)
        markdown = build(library)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8", newline="\n")
        print(f"wrote {args.output}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
