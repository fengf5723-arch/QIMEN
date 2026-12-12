---
name: qimen-delivery
description: "整理论文、图表、代码与复现说明，核对材料完整性并制作本地交付包。主触发：打包交付、整理提交材料、生成交付包、核对材料完整性。"
---

# 奇门·封卷

## 做什么与输入

把现有论文、图表、代码、数据说明和 AI 使用记录整理成独立、不覆盖旧包的比赛交付包，并标明缺失或未核对项；精修档生产者交接见 [交接说明](references/producer-handoff.md)。

## 交付与防漂移（`qimen delivery pack`）

1. **冻结校验与封卷**：封卷前先跑 `qimen manifest collect --project <项目目录> --verify` 确认无哈希漂移，再执行：
   `qimen delivery pack --project <项目目录> --contest <apmcm|cumcm|mcm-icm|mathorcup> --problem-code <题号> --team-number <队号> [--paper-pdf <论文.pdf>] [--paper-tex <论文.tex>] [--ai-pdf <ai.pdf>] [--control-sheet <控制表>] [--output-dir <交付目录>] [--overwrite] [--strict]`
   - 默认拒绝覆盖非空输出目录（需显式 `--overwrite`）；`--strict` 同时校验证书时效与 sidecar SHA-256 冻结哈希，发现漂移即阻断退出且不写入交付目录。
   - 自动按赛事规范命名交付物并生成干净支撑 ZIP（排除原始数据、`.pyc`、`__pycache__`、`.venv`、`.git` 与编译中间文件），同步刷新 `DELIVERY_MANIFEST.md` 与 `delivery-manifest.json`；需独立 AI 声明时先用 `--emit-ai-tex <路径>` 生成并编译再传入 `--ai-pdf`。
   - 核实本次综合质检记录 `outputs/paper-qa.json`。质检失败先改稿。更新结果、重新收集清单或更换附件后要重新核对并打包，最后执行 `qimen report --project <项目目录> --run --strict`。
2. **改稿重跑铁律**：只要改动过 `.tex`（含纯文字微调），必须重编译并重跑 `qimen paper qa --project <项目目录> --tex <论文.tex> --pdf <论文.pdf> --contest <赛事> [--max-body-pages <正文页数上限>] --strict` 与 `qimen delivery pack`。
3. **成品核对**：
   - PDF 可用 `qimen paper visual-audit <论文.pdf> --out <目录> --grid 2x2 [--max-pages <页数>] [--max-body-pages <正文页数>] [--html] --strict` 筛查空白页、边距侵入、缺字、断引、低 DPI 与页数超限，并可用 `qimen report --project <项目目录> --run` 汇总成单文件离线网页报告；MathorCup 可跑 `<BUNDLE_ROOT>/scripts/check_pdf_format.py --pdf <论文.pdf>`。
   - 仅当用户要求 Word 交付时检查 `.docx`（国赛样式参考 [默认论文版式](../qimen-typesetter/references/latex-bootstrap.md#默认论文版式)），核对可编辑公式/表格、交叉引用与实际渲染，不以未授权转码代替成品阅读。
   - 复现交付在独立目录重跑核心入口；匿名核查正文、页眉页脚、元数据、批注与文件名；不替作者确认 AI 声明或补造结果。

默认轻量档；明说“精修/正式交付”再读 [精修细则](references/refine-mode.md)。

## 进度记录

开始与结束本阶段时运行 `<BUNDLE_ROOT>/qimen-local.cmd trace <PROJECT_ROOT> --skill qimen-delivery --event start|end --outputs "<交付物>" --note "<简述>"`。
