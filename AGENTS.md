# QIMEN 工程规则

能用代码检查的规则已写成检查，这里只保留判断底线。

## 入口与底线

- 72h 竞赛默认轻量档；明说“精修”再读 [精修档](docs/refine-mode.md)。毕业论文走 [THESIS.md](THESIS.md)。
- 技能在 `.agents/skills/`，跨阶段先读 `qimen-router`，按 `references/routing-index.yaml` 按需读取。
- 每问必答；复杂模型须对照同口径基线；数字图表仅来自真实运行，相关不写因果，无证明不说最优，不编造。
- 缺依据的方向/矩阵/假设问作者；`data/raw/` 只读，赛题私密。
- 只改本仓库（`dist/`/`release/`/缓存非源码）；反复错误写成测试或 lint。

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
python -B scripts/check_agent_text.py --strict
python -B scripts/check_structure.py
python -B -m unittest tests.<module>
python -B scripts/validate_results.py --project <dir>
```

交付前跑 `qimen paper qa` 与 `qimen delivery pack`。
