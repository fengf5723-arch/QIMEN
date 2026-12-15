---
name: qimen-router
description: "统筹数学建模全流程、动态赛规接入与单项任务分流。主触发：开始建模、继续项目、72小时安排、查看进度；明确单项直接进对应技能。"
---

# 奇门·门枢（总控调度）

## 1. 任务路由表（单项任务直达，毕业论文独立走 `thesis` 与 `<BUNDLE_ROOT>/THESIS.md`）

| 任务目标 | 技能入口 | 核心参考与 CLI |
| --- | --- | --- |
| 比较赛题与完赛风险 | [qimen-selection](../qimen-selection/SKILL.md) | 联网查赛规 + `contest-profile.json` |
| 拆解小问与数据体检 | [qimen-analysis](../qimen-analysis/SKILL.md) | `<BUNDLE_ROOT>/references/modeling-and-baselines.md` |
| 直觉形式化与文献启发 | [qimen-insight](../qimen-insight/SKILL.md) | 公开关键词检索 + 5 分钟判别构想 |
| 模型设计与基线对照 | [qimen-modeling](../qimen-modeling/SKILL.md) | 同口径简单基线 + 防泄漏切分 |
| 代码求解与账本锁定 | [qimen-experiment](../qimen-experiment/SKILL.md) | 五大引擎 `run` / `qimen manifest collect --verify` |
| 25 套科研图与视觉审计 | [qimen-figure](../qimen-figure/SKILL.md) | `qimen figure list\|render\|audit --strict` |
| 论文起草与统稿 | [qimen-argument](../qimen-argument/SKILL.md) | `<BUNDLE_ROOT>/references/writing-and-deai.md` |
| 摘要打磨与防改反去 AI 味 | [qimen-trust](../qimen-trust/SKILL.md) | `qimen paper deai --verify-against --strict` |
| LaTeX / Typst / DOCX 排版 | [qimen-typesetter](../qimen-typesetter/SKILL.md) | `qimen paper export-typst\|export-latex\|export-docx` |
| 三段质检与对抗审稿 | [qimen-review](../qimen-review/SKILL.md) | `qimen paper qa --strict` + 独立科学审查 |
| 官方命名封卷与 IEEE 转写 | [qimen-delivery](../qimen-delivery/SKILL.md) | `qimen delivery pack --strict` / `qimen report` / `qimen conference` |
| 建模教学与赛后复盘 | [qimen-coach](../qimen-coach/SKILL.md) | `qimen smoke` + 方法迁移练习 |

## 2. QIMEN 2.0 两条核心铁律

1. **动态赛规与联网启发优先**：选题、文献启发与当年格式/提交规则，一律结合用户提供的官方通知/模板并主动联网搜索最新规则（私密赛题数据不外传），按需在项目根或 `outputs/` 写入 10 行 `contest-profile.json` 或传 `--contest-config <path>` 注入全工具链。
2. **默认五步查账封卷主线**：`qimen doctor` 体检环境 → 核对硬约束并跑同口径简单基线 → 自由编写 Python/MATLAB 代码或调用内置五大引擎（`prediction` / `optimization` / `evaluation` / `statistics` / `mechanistic`）求解 → `qimen manifest collect --project <dir> --verify` 锁 SHA-256 账本 → 25 套模板出图与 `qimen figure audit <dir>/figures --strict` → `qimen paper deai --verify-against --strict` 防改反 → `qimen paper qa --strict` 三段质检 → `qimen delivery pack --strict` & `qimen report --project <dir> --run` 封卷。

## 3. 协作节律与留痕

- 前期读题、数据体检、基线与立模保持单主线对齐口径；仅对文件互斥的独立计算/出图开 2–3 路有界并发；封卷前做一次独立只读对抗审稿。
- 仅在选题拍板、题意歧义或核心结论取舍时询问作者；进度留痕与看板按需运行 `qimen trace` 与 `qimen timeline <dir> --session auto`。
