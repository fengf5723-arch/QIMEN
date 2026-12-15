---
name: qimen-delivery
description: "按当年官方赛规校验防漂移账本与质检回执，生成规范命名交付包、离线体检报告或 IEEE 会议论文包。主触发：打包封卷、整理提交材料、生成交付包、转IEEE会议论文。"
---

# 奇门·封卷（防漂移打包与会议转写）

## 1. 官方赛规核实与五步封卷闭环（详见 `<BUNDLE_ROOT>/references/typesetting-and-delivery.md`）

- 封卷前结合用户官方通知并主动联网核对本届提交命名格式、正文/总页数上限、支撑附件白名单及 AI 使用声明政策，按需在 `contest-profile.json` 或 `--contest-config` 中配置 `paper_pdf_template`、`ai_declaration_policy` 等字段。
- 严格按顺序执行防漂移封卷与离线体检报告生成：

```bash
qimen manifest collect --project <dir> --verify
qimen paper qa --project <dir> --tex <main.tex> --pdf <main.pdf> --contest <id> [--contest-config <json>] --strict
qimen delivery pack --project <dir> --contest <id> --problem-code <P> --team-number <T> [--contest-config <json>] [--emit-ai-tex <ai.tex>] [--ai-pdf <ai.pdf>] --strict
qimen report --project <dir> --run
```

## 2. 防漂移、隐私与改稿重跑铁律

- `qimen delivery pack` 默认拒绝覆盖非空目录（须显式 `--overwrite`）；`--strict` 强校验成稿 PDF 与最新 `outputs/paper-qa.json` 及 `outputs/results-manifest.json` SHA-256 指纹一致，并自动过滤 `data/raw/`、`__pycache__`、`.venv`、`.git` 与编译缓存生成干净支撑 ZIP。
- 全面排查正文、页眉页脚、PDF 元数据、代码注释与文件名中的学校/姓名等违规非匿名信息；AI 使用声明须经作者真实确认。
- **改稿重跑铁律**：只要改动过 `.tex`/`.typ`/`.docx` 或重跑过脚本（哪怕只改一字），必须重编译并重跑 `manifest collect --verify`、`paper qa --strict` 与 `delivery pack --strict`。

## 3. 双栏 IEEE 会议论文派生导出（按需扩展）

赛后需将竞赛成果整理为英文双栏 IEEE `IEEEtran` 会议草稿时（详见 `<BUNDLE_ROOT>/docs/CONFERENCE_EXPORT.md`）：

```bash
qimen conference convert --source <dir_or_md> --output <external_ieee_dir> [--compile]
qimen conference audit --dir <external_ieee_dir> --json
```
