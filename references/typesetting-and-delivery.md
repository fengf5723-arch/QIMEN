# 多引擎排版、动态赛规注入与防漂移封卷

排版与打包只忠实呈现已冻结的科学内容，绝不因凑页数或改版式而改动数字、公式、单位与结论。

## 1. 动态赛规注入（`contest-profile.json` / `--contest-config`）

开赛或接手项目时，结合用户提供的官方通知/模板并主动联网核实当年最新规则。内置 `cumcm`、`mcm-icm`、`apmcm`、`mathorcup`、`huaweibei`、`huashubei` 基线配置；凡当年页数、目录、AI 声明或命名规则有更新（或参加未内置的新赛事），直接在项目根目录或 `outputs/` 写入 `contest-profile.json`（亦可在 CLI 传 `--contest-config <path>`）：

```json
{
  "contest_id": "apmcm",
  "display_name": "2026 APMCM",
  "language": "en",
  "english_only": true,
  "default_max_body_pages": 25,
  "default_max_total_pages": null,
  "recommends_toc": true,
  "placeholder_team_tokens": ["APMCM0000"],
  "book_page_policy": "apmcm_m_marker",
  "ai_declaration_policy": "placeholder_warning",
  "paper_pdf_template": "{problem}apmcm{team}.pdf"
}
```

（可选补充 `support_zip_template` 与 `ai_pdf_template` 控制支撑压缩包与 AI 声明 PDF 命名。）

## 2. 四目标洁净室排版（模板位于 `.agents/skills/qimen-typesetter/assets/templates/`）

- **XeLaTeX**：主模板 `main.tex`（配 `qimen-cumcm.cls`）、英文赛 `apmcm.tex`、大数据/挑战赛 `mathorcup.tex`（配 `qimen-paper.sty`）；亦可通过 `qimen paper export-latex` 从 Markdown 导出结构化工程。
- **6 套原创 Typst 竞赛模板**：`typst/{cumcm,huaweibei,huashubei,mathorcup,mcm-icm,apmcm}/template.typ`，一键导出并按需调用本机 `typst` 编译（缺编译器时如实记录状态，绝不静默下载或谎报成功）：
  ```bash
  qimen paper export-typst <paper.md> --out <dir> --contest cumcm|huaweibei|huashubei|mathorcup|mcm-icm|apmcm [--no-compile]
  ```
- **Word (`.docx`)**：运行 `qimen paper export-docx` 生成标准三线表与层级样式文档，交付前核对公式可编辑性与分页。
- **双栏 IEEE `IEEEtran` 会议论文转写**：运行 `qimen paper to-conference` 或 `qimen conference convert --source <project_or_md> --output <ieee_dir>` 生成 `main.tex`、`references.bib` 与 `conversion-audit.json`，并用 `qimen conference audit --dir <ieee_dir>` 复核证据绑定与零 CJK 残留（详见 `docs/CONFERENCE_EXPORT.md`）。

## 3. 三段式论文质检与防漂移封卷闭环

1. **三段式联合质检（`qimen paper qa`）**：串联静态源码/引用/模板占位符检查（`qimen paper check`）、反夸大与数字语言核查（`qimen paper lint`）及 PyMuPDF 2×2 拼版联络表渲染审计（`qimen paper visual-audit`，筛查空白页、边距侵入、未嵌入字体、断引 `??`/`[?]`、低分辨率插图与正文超页）：
   ```bash
   qimen paper qa --project <dir> --tex <main.tex> --pdf <main.pdf> [--contest <id>] [--contest-config <json>] --strict
   ```
2. **官方命名防漂移打包（`qimen delivery pack`）与离线体检报告（`qimen report`）**：
   ```bash
   qimen manifest collect --project <dir> --verify
   qimen delivery pack --project <dir> --contest <id> --problem-code <P> --team-number <T> [--contest-config <json>] [--emit-ai-tex <ai.tex>] [--ai-pdf <ai.pdf>] --strict
   qimen report --project <dir> --run
   ```
   - 默认拒绝覆盖非空交付目录（需显式 `--overwrite`）；自动剔除 `data/raw/`、`__pycache__`、`.venv`、`.git` 与编译中间文件生成干净支撑 ZIP，并校验成稿 PDF 与 `outputs/paper-qa.json` 指纹一致。
   - **改稿重跑铁律**：凡修改过 `.tex`/`.typ`/`.docx`（哪怕只改一处标点或措辞），必须重新编译并重跑 `qimen paper qa` 与 `qimen delivery pack`。
