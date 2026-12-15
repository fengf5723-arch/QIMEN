# QIMEN 2.0

- **入口**：竞赛 `qimen`（`.agents/skills/qimen-*`，读 `qimen-router` 与 [路由表](references/routing-index.yaml)）；毕设 `thesis`（[THESIS.md](THESIS.md)）。
- **赛规**：联网查官方新规，写 `contest-profile.json` 或 `--contest-config` 覆盖语种、页数、目录与命名。
- **底线**：每问必答；模型须赢同口径基线；数字溯源 `outputs/results-manifest.json`；相关非因果、无证明非最优、零编造；`data/raw/` 只读。
- **主线**：核约束 → 基线 → 代码或五引擎（`prediction`/`optimization`/`evaluation`/`statistics`/`mechanistic`）→ 封卷：

```bash
qimen doctor
qimen manifest collect --project <d> --verify
qimen figure audit <d>/figs --strict
qimen paper deai <b> --verify-against <a> --strict
qimen paper qa --project <d> --tex <t> --pdf <p> --strict
qimen delivery pack --project <d> --contest <c> --strict
qimen report --project <d> --run
```

门禁：`python -B scripts/check_repo.py`。
