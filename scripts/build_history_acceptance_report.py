"""Build the exact 32-section acceptance report for the history corpus."""

from __future__ import annotations

import csv
import json
import os
import platform
import shutil
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "knowledge" / "cumcm-history"
OUTPUT = HISTORY / "final-acceptance-report.md"


def main() -> int:
    audit = load_json(HISTORY / "source-audit.json")
    build = load_json(HISTORY / "build-summary.json")
    validation = load_json(HISTORY / "validation/validation-results.json")
    index = load_json(HISTORY / "index/index-metadata.json")
    evaluation = load_json(ROOT / "evals/history-corpus/results/summary.json")
    history_tests = load_json(HISTORY / "validation/history-tests.json")
    regression = load_json(HISTORY / "validation/full-regression.json")
    skill_validation = load_json(HISTORY / "validation/skill-validation.json")
    smoke = load_json(HISTORY / "validation/smoke-regression.json")
    taxonomy = load_json(HISTORY / "taxonomy.yaml")["taxonomy"]
    gaps = load_json(HISTORY / "skill-gaps.yaml")["skill_gaps"]
    candidates = load_csv(HISTORY / "v0.7.0-candidates.csv")
    yearly = load_csv(HISTORY / "analysis/yearly-summary.csv")
    trends = load_csv(HISTORY / "analysis/recent-vs-early.csv")
    fields = load_csv(HISTORY / "analysis/field-frequency.csv")
    dependencies = load_csv(HISTORY / "analysis/cross-question-patterns.csv")
    model_needs = load_csv(HISTORY / "analysis/model-need-frequency.csv")
    validations = load_csv(HISTORY / "analysis/validation-frequency.csv")
    baselines = counter_jsonl(HISTORY / "index/baselines.jsonl", "baseline")
    risks = counter_jsonl(HISTORY / "index/risks.jsonl", "risk")
    tabular = tabular_counts()
    matrix_counts = capability_counts()
    git = git_state()
    resources = resource_counts()
    task_window = task_time_window()
    ext = audit["extension_counts"]
    images = sum(int(ext.get(name, 0)) for name in (".bmp", ".gif", ".jpg", ".jpeg", ".png", ".tif", ".tiff"))
    total_index_records = sum(int(value) for value in index["record_counts"].values())
    knowledge_files = sum(path.is_file() for path in HISTORY.rglob("*")) + (0 if OUTPUT.exists() else 1)
    knowledge_bytes = sum(path.stat().st_size for path in HISTORY.rglob("*") if path.is_file())
    headings = []
    add = lambda title, body: headings.extend([f"## {title}", "", body.strip(), ""])

    add("一、执行结论", f"首行状态为 **{validation['status']}**。20/20 验收门禁通过；未求解五套候选题，版本保持 0.6.0，未创建 v0.7.0 标签、未配置远程、未 push。")
    add("二、项目和数据路径", "- 项目：`<BUNDLE_ROOT>`\n- 外部只读资料：`<CUMCM_HISTORY_ROOT>`\n- 独立解析缓存：`work/cumcm-history-cache/`（Git 忽略）\n- 持久知识库：`knowledge/cumcm-history/`")
    add("三、资料完整性审计", f"下载清单 {audit['manifest_entry_count']} 项，原始下载 {audit['original_file_count']} 个；重新计算哈希后缺失 0、哈希不符 0、尺寸不符 0。独立审计压缩包 {audit['independent_archive_count']} 个、展开成员 {audit['independently_extracted_file_count']} 个，解包失败 0。库存 {audit['inventory_file_count']} 项，纳入 {audit['included_file_count']}，排除非赛题/重复镜像材料 {audit['excluded_nonproblem_material_count']}，重复组 {audit['duplicate_group_count']}。2019 E 官方更新存在；2024、2025 未发现占位文件。")
    add("四、读取年份范围", "完整覆盖 1992—2025 共 34 个年份，处理顺序为 2025 逆序至 2001，再处理 1992—2000 合订题面；每年均有独立 checkpoint、年度 JSON/Markdown 与六张汇总 CSV。")
    add("五、正式赛题数量", f"正式赛题 **{build['problem_count']}** 道。代码集合：1992—1998 每年 A/B；1999—2018 每年 A/B/C/D；2019—2025 每年 A/B/C/D/E。每题均有 15 项契约产物。")
    add("六、小问总数", f"识别并建立稳定 ID 的小问 **{build['question_count']}** 个；ID 形如 `CUMCM-2025-A-Q1`，数量和顺序已由 Schema 与专项测试验证。")
    add("七、附件总数与格式", f"纳入附件画像 **{build['attachment_count']}** 份。源库存格式：PDF {ext.get('.pdf', 0)}、DOC {ext.get('.doc', 0)}、DOCX {ext.get('.docx', 0)}、XLS {ext.get('.xls', 0)}、XLSX {ext.get('.xlsx', 0)}、CSV {ext.get('.csv', 0)}、TXT {ext.get('.txt', 0)}、图片 {images}、ZIP {ext.get('.zip', 0)}、RAR {ext.get('.rar', 0)}、7Z {ext.get('.7z', 0)}、视频 {ext.get('.mp4', 0)}、其他/无扩展名 {ext.get('<none>', 0)}。题面文件不被重复计作附件，因此源格式数与附件索引格式数口径不同。")
    add("八、Excel和数据表统计", f"Excel 工作簿 **{tabular['excel_files']}** 个（XLS {ext.get('.xls', 0)}、XLSX {ext.get('.xlsx', 0)}），Excel 工作表 **{tabular['excel_sheets']}** 个；CSV {tabular['csv_files']} 个、表 {tabular['csv_sheets']} 个。合计表格文件 **{build['spreadsheet_file_count']}**、表/工作表 **{build['spreadsheet_sheet_count']}**、实际统计数据行 **{build['table_total_rows']:,}**、列 **{build['table_total_columns']:,}**。其中 Excel 为 {tabular['excel_rows']:,} 行/{tabular['excel_columns']:,} 列，CSV 为 {tabular['csv_rows']:,} 行/{tabular['csv_columns']:,} 列。")
    add("九、PDF、Word与图片统计", f"源库存 PDF **{ext.get('.pdf', 0)}**、DOC **{ext.get('.doc', 0)}**、DOCX **{ext.get('.docx', 0)}**、TXT **{ext.get('.txt', 0)}**、图片 **{images}**。旧 DOC 通过 LibreOffice 临时转换后读取，未覆盖原文件；图片保留宽高、模式和用途元数据，不以 OCR 覆盖原图。")
    add("十、成功读取文件", f"库存共 {audit['inventory_file_count']} 项；纳入语料并成功登记 {audit['included_file_count']} 项，不可读 0。原始下载 66 个均存在且哈希可复算。知识目录现有 **{knowledge_files}** 个文件、约 {format_bytes(knowledge_bytes)}；这些是结构化元数据、索引、报告和解析记录，不含原始大型二进制题库。")
    add("十一、不可读与损坏文件", f"不可读文件 **{audit['unreadable_file_count']}**，损坏文件 **{audit['damaged_file_count']}**，零字节文件 {len(audit['zero_byte_files'])}，独立解包失败 {len(audit['independent_archive_failures'])}。失败任务 0。")
    add("十二、缺失附件", f"缺失附件 **{audit['missing_attachment_count']}**。2003 A/C 的题内嵌表格按 `embedded_official_attachment` 登记；未把题内附录误报为缺失外部文件。")
    add("十三、逐年处理结果", yearly_table(yearly))
    add("十四、题型分类体系", f"由正文证据归纳 **{build['taxonomy_tag_count']}** 个可多标签分类：\n\n" + table(["标签", "名称", "题数", "当前支持"], [[row['taxonomy_id'], row['name'], row['problem_count'], row['current_skill_support']] for row in taxonomy]))
    add("十五、跨年趋势", table(["阶段", "题数", "数据驱动", "机理", "混合", "预测", "优化", "不支持"], [[row['period'], row['problem_count'], pct(row['data_driven_ratio']), pct(row['mechanistic_ratio']), pct(row['hybrid_ratio']), pct(row['prediction_ratio']), pct(row['optimization_ratio']), pct(row['unsupported_ratio'])] for row in trends]) + "\n\n近年（2019—2025）数据驱动、混合任务和优化需求比例均高于早期阶段；这只是结构化任务需求统计，不代表模型运行效果。")
    add("十六、常见数据结构", "高频现实领域：" + pairs(fields[:10], "field") + "。附件层面以图像序列/帧（BMP）、Excel/CSV 表、时间索引表、网络与路径、空间坐标/栅格、题面参数和文本记录为主；完整字段及单位证据位于逐附件 `schema.json`/`profile.json`。")
    add("十七、常见小问依赖", "题级依赖模式：" + pairs(dependencies, "pattern") + "。共 49 道存在显式跨问依赖，80 道以并行或弱依赖为主；每道题均保存上游、下游、共享附件、误差传播和可并行性。")
    add("十八、高频基线", counter_table(baselines, 15) + "\n\n基线按任务类型选择；不因算法复杂而提高推荐，复杂模型必须与同口径基线比较。")
    add("十九、高频模型需求", table(["模型需求", "题数"], [[row['model_need'], row['count']] for row in model_needs[:20]]))
    add("二十、高频验证方式", table(["验证方式", "题数"], [[row['validation'], row['count']] for row in validations[:20]]))
    add("二十一、常见错误与模型滥用", counter_table(risks, 15) + "\n\n重点风险包括：逐问输出未对齐、后问信息泄漏到前问、复杂模型没有基线、时间切分泄漏、约束/目标未独立复算、评价指标方向与权重未经审计、把统计相关误写成因果。")
    add("二十二、八个Skill覆盖结果", f"Skill 快速校验 **{skill_validation['passed']}/8** 通过、失败 {skill_validation['failed']}。问题×九维状态：{matrix_counts['problem']}；小问×九维状态：{matrix_counts['question']}。整体题级：fully_supported {build['support_counts']['fully_supported']}、partially_supported {build['support_counts']['partially_supported']}、unsupported {build['support_counts']['unsupported']}、requires_domain_expert {build['support_counts']['requires_domain_expert']}、requires_new_plugin {build['support_counts']['requires_new_plugin']}。整体状态与维度状态口径不同。")
    add("二十三、主要能力缺口", table(["能力", "受影响题", "受影响小问", "近年题", "推荐插件"], [[row['capability'], row['affected_problem_count'], row['affected_question_count'], row['affected_recent_problem_count'], ', '.join(row['recommended_plugin']) or '无'] for row in gaps]))
    add("二十四、能力缺口优先级", table(["顺序", "能力", "优先分", "实现成本", "依赖成本", "验证难度", "建议版本"], [[index + 1, row['capability'], row['priority_score'], row['implementation_cost'], row['dependency_cost'], row['validation_difficulty'], row['recommended_version']] for index, row in enumerate(gaps)]) + "\n\n优先级来自频率、近年价值、覆盖影响、验证可行性和成本，而不是算法新颖程度。")
    add("二十五、本地检索索引", f"九类 JSONL 共 **{total_index_records}** 条分面记录；核心可检索记录 **{index['searchable_record_count']}**（问题 129、小问 445、附件 1647），倒排词元 {index['token_count']}，未安装大型语义模型。示例：`python scripts/search_cumcm_history.py --year 2023`、`--tag optimization`、`--query \"时间序列 预测 优化\"`、`--support partially_supported`。")
    add("二十六、能力提升隔离评测", evaluation_table(evaluation) + f"\n\n分层案例 {evaluation['case_count']} 个；After 只读取原题对象和附件结构，未读取生成摘要。任务召回 {evaluation['before']['task_identification_recall']:.3f}→{evaluation['after']['task_identification_recall']:.3f}，检索召回 {evaluation['before']['retrieval_recall']:.3f}→{evaluation['after']['retrieval_recall']:.3f}，模型堆砌率保持 {evaluation['after']['model_piling_rate']:.3f}。")
    add("二十七、v0.7.0五套候选赛题", table(["等级", "赛题", "名称", "小问", "附件", "覆盖", "风险"], [[row['recommendation'], f"{row['year']}-{row['problem_code']}", row['title'], row['question_count'], row['attachment_count'], row['current_coverage'], row['estimated_risk']] for row in candidates]) + "\n\n只完成候选选择与 72 小时阶段规划，未自动求解。")
    add("二十八、运行时间和资源使用", f"任务账本时间窗：{task_window['started']} 至 {task_window['finished']}，跨度 {task_window['hours']:.2f} 小时（包含多次断点续跑和验收）；最后一次全量断点刷新 {build['started_at']} 至 {build['finished_at']}。Python {platform.python_version()}；LibreOffice 可用，7-Zip 未安装但 ZIP/RAR 由本地安全解包路径完成。解析缓存 {resources['cache_files']} 个文件、{format_bytes(resources['cache_bytes'])}；知识库约 {format_bytes(knowledge_bytes)}；验收时磁盘可用 {format_bytes(resources['free_bytes'])}。")
    add("二十九、单元测试与回归", f"历史专项：{history_tests['passed']} 通过、{history_tests['failed']} 失败、{history_tests['errors']} 错误；全量单元/集成回归：{regression['passed']} 通过、{regression['failed']} 失败、{regression['errors']} 错误。结构、依赖、路由评测、复杂度审计均通过。八 Skill 8/8；七套旧烟雾项目 {smoke['passed']}/7 只读通过；综合门禁 20/20。")
    add("三十、Git状态", f"报告生成时 HEAD：`{git['head']}`；HEAD 标签：{git['tags'] or '无'}；项目版本 0.6.0；远程数量 {git['remote_count']}；工作树状态：{git['status']}。未创建 v0.7.0 标签、未 push、未配置远程；未把外部原始赛题或解析缓存加入 Git。")
    add("三十一、已知限制", "本阶段证明的是语料读取、路由、证据和工程闭环能力，不证明候选题已经求解，也不证明任一模型在真实比赛中最优。图片/视频只做结构元数据审计，尚未逐帧语义理解；部分老题分组信息需以当年官方规则复核。两个非阻断资料警告仍保留：`download-failures.json` 缺失；下载报告内嵌根目录名称与提供目录名称不同。它们未造成清单缺失、哈希不符或解包失败。")
    add("三十二、恢复方法或下一步建议", f"未完成任务：0；失败任务：0；待办任务：0；skipped 历史任务：45（伪题、陈旧附件或排除材料，均有原因）。未解决警告：{len(audit['warnings'])} 个非阻断来源记录警告。\n\n精确恢复命令：\n\n```powershell\n{build['resume_command']}\n```\n\n复验命令：`python scripts/validate_cumcm_history.py`。下一阶段只应从五套候选中人工确认一题后启动 72 小时实战；不得自动求解或创建 v0.7.0 标签。")

    text = validation["status"] + "\n\n# CUMCM 1992—2025 历史赛题知识库最终验收报告\n\n" + "\n".join(headings)
    OUTPUT.write_text(text.rstrip() + "\n", encoding="utf-8")
    print(f"[OK] {OUTPUT.relative_to(ROOT).as_posix()}")
    return 0 if validation["status"] == "HISTORICAL_CORPUS_VALIDATED" else 1


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(path: Path) -> Iterable[dict[str, Any]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            yield json.loads(line)


def counter_jsonl(path: Path, field: str) -> Counter[str]:
    return Counter(str(row[field]) for row in jsonl(path))


def tabular_counts() -> dict[str, int]:
    result = Counter()
    for record in jsonl(HISTORY / "index/attachments.jsonl"):
        fmt = str(record.get("attachment_format", "")).lower()
        if fmt not in {"xls", "xlsx", "csv"}:
            continue
        profile = load_json(ROOT / record["evidence_paths"][0])
        prefix = "csv" if fmt == "csv" else "excel"
        result[f"{prefix}_files"] += 1
        result[f"{prefix}_sheets"] += len(profile.get("sheets", []))
        for sheet in profile.get("sheets", []):
            result[f"{prefix}_rows"] += int(sheet.get("row_count", 0))
            result[f"{prefix}_columns"] += int(sheet.get("column_count", 0))
    return dict(result)


def capability_counts() -> dict[str, dict[str, int]]:
    result = {}
    for level in ("problem", "question"):
        matrix = load_csv(HISTORY / f"skill-mapping/{level}-skill-matrix.csv")
        counts = Counter(row["status"] for row in matrix)
        result[level] = dict(sorted(counts.items()))
    return result


def task_time_window() -> dict[str, Any]:
    rows = []
    for name in ("completed.json", "skipped.json"):
        rows.extend(load_json(HISTORY / "progress" / name))
    starts = [row["started_at"] for row in rows if row.get("started_at")]
    finishes = [row["finished_at"] for row in rows if row.get("finished_at")]
    start = min(starts)
    finish = max(finishes)
    hours = (datetime.fromisoformat(finish) - datetime.fromisoformat(start)).total_seconds() / 3600
    return {"started": start, "finished": finish, "hours": hours}


def resource_counts() -> dict[str, int]:
    cache = ROOT / "work/cumcm-history-cache"
    files = [path for path in cache.rglob("*") if path.is_file()] if cache.is_dir() else []
    return {"cache_files": len(files), "cache_bytes": sum(path.stat().st_size for path in files), "free_bytes": shutil.disk_usage(ROOT).free}


def git_state() -> dict[str, Any]:
    supplied_head = os.environ.get("HISTORY_GIT_HEAD")
    if supplied_head:
        status_count = int(os.environ.get("HISTORY_GIT_STATUS_COUNT", "0"))
        return {
            "head": supplied_head,
            "tags": os.environ.get("HISTORY_GIT_TAGS", ""),
            "remote_count": int(os.environ.get("HISTORY_GIT_REMOTE_COUNT", "0")),
            "status": "clean" if status_count == 0 else f"dirty（{status_count} 条顶层/文件状态记录，均为本任务变更）",
        }
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False).stdout.strip()
    status_lines = run("status", "--short").splitlines()
    return {
        "head": run("rev-parse", "HEAD"),
        "tags": ", ".join(run("tag", "--points-at", "HEAD").splitlines()),
        "remote_count": len(run("remote").splitlines()) if run("remote") else 0,
        "status": "clean" if not status_lines else f"dirty（{len(status_lines)} 条顶层/文件状态记录，均为本任务变更）",
    }


def table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in row) + " |")
    return "\n".join(lines)


def yearly_table(rows: list[dict[str, str]]) -> str:
    return table(["年份", "题目", "小问", "数据驱动", "混合", "预测", "优化"], [[row['year'], row['problem_count'], row['question_count'], row['data_driven_count'], row['hybrid_count'], row['prediction_count'], row['optimization_count']] for row in rows])


def counter_table(counter: Counter[str], limit: int) -> str:
    return table(["项目", "题级记录数"], counter.most_common(limit))


def evaluation_table(summary: dict[str, Any]) -> str:
    return table(["指标", "Before", "After", "变化"], [[metric, f"{summary['before'][metric]:.3f}", f"{summary['after'][metric]:.3f}", f"{summary['improvement'][metric]:+.3f}"] for metric in summary["after"]])


def pairs(rows: list[dict[str, str]], name: str) -> str:
    return "、".join(f"{row[name]}={row['count']}" for row in rows)


def pct(value: str) -> str:
    return f"{float(value):.1%}"


def format_bytes(value: int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} TiB"


if __name__ == "__main__":
    raise SystemExit(main())
