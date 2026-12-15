---
name: qimen-argument
description: "依据已锁定结果账本与当年赛规起草或统稿数学建模论文正文、摘要与政策备忘录。主触发：写论文、写摘要、全篇统稿、把实验结果写进正文。"
---

# 奇门·立论（论文起草与统稿）

## 1. 入稿前提与动态赛规

- 动笔前先跑 `qimen manifest collect --project <dir> --verify` 锁定 `outputs/results-manifest.json`；未算完的小问只写方法框架与显式待补项，绝不编造过渡数字或参考文献。
- 结合用户官方模板并主动联网核实当年赛事要求（语种、页数上限、目录、摘要页与 AI 声明），按需写入 `contest-profile.json` 或传 `--contest-config`。英文赛（MCM/ICM、APMCM 或 `english_only: true`）全程地道学术英文且零中文残留；中文赛严守自然书面学术中文。

## 2. 论证组织脊柱（详见 `<BUNDLE_ROOT>/references/writing-and-deai.md`）

- **逐问五步闭环**：现实痛点与边界 → 核心假设与符号说明 → 数学机理与承重公式（交代定义域与物理含义） → 同口径基线对照、灵敏度实验与明确数值答案 → 适用范围与局限。
- **先统稿后定摘要**：摘要独立成篇，直给研究方法、每问核心定量结论、相对简单基线的真实增益及稳健性区间；整篇修订先从现有正文提取反向提纲，理顺主次篇幅与图文距离。
- **政策备忘录（Policy Memo）**：直接给出已核实的决策取值、量化收益/风险与触发阈值，禁止出现“见程序输出”“调用函数返回值”等代码腔。

## 3. 证据校准与自检闭环

- 保留作者原始数学直觉的真实归属，不把机器扩写冒充作者原话。
- 初稿完成后立即运行数字与断言核查，并衔接 [qimen-trust](../qimen-trust/SKILL.md) 做零漂移去 AI 味打磨：
  ```bash
  qimen paper lint <稿件>
  qimen paper deai <稿件> --profile competition --emit-brief outputs/deai-brief.md
  ```
- 严守断言边界：相关不写因果，启发式或限时可行解不称全局最优，局部样本现象不泛化为普适定律。
