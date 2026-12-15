# thesis：工科与数学毕业论文（2.0.0）

独立于竞赛轨道的本硕毕业论文入口（源码可直接运行 `thesis-source.cmd` 或 `PYTHONPATH=src python -m cumcm_lab.thesis`；双轨边界详见 [两套系统](docs/TWO_SYSTEMS.md)）。

## 1. 核心 CLI 入口

```bash
thesis init --project <dir> --type engineering|mathematics
thesis derive --expression "(x+1)**2" --variable x
thesis build --project <dir> [--run-id <id>] [--sections <sections.json>] [--no-render]
thesis status --project <dir>
```

- **严格隔离**：只读取当前论文项目的 `thesis-project.json`、`config/thesis.json` 与 `materials.json`，绝不套用 72 小时竞赛倒计时、A/B/C 小问模板或竞赛评分规则；修订生成新 `run_id`，不覆盖历史稿。
- **作者主导**：保留作者原始思路、术语定义与取舍决定；常规整理、SymPy 多项式/求导验算（`thesis derive`）、实验组织与章节初稿由系统推进，仅在实质性证明缺口、反例或核心结论取舍时请作者拍板。

## 2. 学科叙事脊柱

- **数学论文**：研究问题 → 定义与记号 → 命题/引理及依赖 → 推导与证明 → 前提与反例核查 → 结论边界。数值吻合不等于数学证明，不强制要求算法实验或数值基线章节。
- **工科论文**：需求与约束 → 候选方案对比 → 设计依据 → 架构/算法实现 → 实测或仿真对比与误差分析 → 适用范围。仅优化问题需声明目标函数；所有定量指标必须交代样本、参数与计算口径，不能用流程图代替验证结果。

## 3. 学校模板、零漂移去 AI 味与人工签核

- **学校模板绑定**：在 `school_format.docx_template` 或 `school_format.latex_template`（含 `{{TITLE}}` / `{{BODY}}`）指定高校官方模板；未配置时保持 `UNCONFIGURED` 并使用通用学位论文模板导出草稿，不宣称学校格式已验收通过。
- **零漂移去 AI 味（`--profile thesis`）**：支持 `.tex` / `.md` / `.docx`（自动跳过修订删除内容并扫描长表段落），详见 [写作与去 AI 红线](references/writing-and-deai.md)：
  ```bash
  qimen paper deai <稿件> --profile thesis --emit-brief <工单.md>
  qimen paper deai <改写稿> --profile thesis --verify-against <原稿> --strict
  ```
- **人工审查红线**：非平凡定理证明须经真实 `HUMAN_PROOF_REVIEW`，复杂忠实改写须经 `HUMAN_REWRITE_REVIEW`；工具链与 AI 宿主不代签人工学术审查，也不虚构外部商业查重/AIGC 检测百分比。
