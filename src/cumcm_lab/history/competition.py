"""Evidence-backed competition-group rules for the historical CUMCM corpus."""

from __future__ import annotations

from enum import Enum
from typing import Any, Sequence


class CompetitionGroup(str, Enum):
    """Canonical competition groups used by metadata, indexes, and selection."""

    UNDERGRADUATE = "undergraduate"
    VOCATIONAL_COLLEGE = "vocational_college"
    HISTORICAL_MIXED = "historical_mixed"
    UNKNOWN = "unknown"


OFFICIAL_GROUP_HISTORY_URL = (
    "https://www.mcm.edu.cn/html_cn/node/fad09d48c5e5040aacdbc35a936b53eb.html"
)

FORMAT_EVIDENCE = {
    2010: "原始下载/2010/cumcm2010problemsc.rar!/format2010.doc",
    2011: "原始下载/2011/cumcm2011Problems.rar!/format2011.doc",
    2012: "原始下载/2012/cumcm2012problems.rar!/format2012.doc",
    2013: "原始下载/2013/cumcm2013problems.rar!/format2013.doc",
    2014: "原始下载/2014/http___www.mcm.edu.cn_problem_2014_cumcm2014problems.rar!/format2014.doc",
    2015: "原始下载/2015/CUMCM2015problems.rar!/format2015.doc",
    2016: "原始下载/2016/CUMCM2016Problems.rar!/format2016.doc",
    2017: "原始下载/2017/CUMCM2017Problems.rar!/CUMCM2017Problems/format2017.doc",
    2018: "原始下载/2018/CUMCM2018Problems.rar!/format2018.doc",
    2019: "原始下载/2019/CUMCM2019Problems.rar!/format2019.doc",
    2020: "原始下载/2020/CUMCM2020Probelms.rar!/format2020.doc",
    2021: "原始下载/2021/CUMCM2021Problems.rar!/format2021.doc",
    2022: "原始下载/2022/CUMCM2022Problems.rar!/format2022.doc",
    2023: "原始下载/2023/CUMCM2023Problems.rar!/format2023.doc",
    2024: "原始下载/2024/CUMCM2024Problems_中文版_授权镜像.rar!/format2024.doc",
    2025: "原始下载/2025/CUMCM2025Problems_中文版_授权镜像.zip!/format2025.doc",
}


def classify_competition_group(year: str | int, problem_code: str) -> CompetitionGroup:
    """Classify one problem without projecting modern groups onto pre-1999 years."""

    try:
        numeric_year = int(year)
    except (TypeError, ValueError):
        return CompetitionGroup.UNKNOWN
    code = str(problem_code).upper()
    if numeric_year < 1992 or numeric_year > 2025:
        return CompetitionGroup.UNKNOWN
    if 1992 <= numeric_year <= 1998:
        return (
            CompetitionGroup.HISTORICAL_MIXED
            if code in {"A", "B"}
            else CompetitionGroup.UNKNOWN
        )
    if 1999 <= numeric_year <= 2018:
        if code in {"A", "B"}:
            return CompetitionGroup.UNDERGRADUATE
        if code in {"C", "D"}:
            return CompetitionGroup.VOCATIONAL_COLLEGE
        return CompetitionGroup.UNKNOWN
    if code in {"A", "B", "C"}:
        return CompetitionGroup.UNDERGRADUATE
    if code in {"D", "E"}:
        return CompetitionGroup.VOCATIONAL_COLLEGE
    return CompetitionGroup.UNKNOWN


def competition_group_evidence(
    year: str | int,
    problem_code: str,
    source_paths: Sequence[str] = (),
) -> dict[str, Any]:
    """Return a compact evidence record explaining the classification."""

    group = classify_competition_group(year, problem_code)
    try:
        numeric_year = int(year)
    except (TypeError, ValueError):
        numeric_year = 0
    annual_source = str(source_paths[0]) if source_paths else ""
    if 1992 <= numeric_year <= 1998:
        return {
            "group": group.value,
            "rule_id": "CUMCM-PRE-GROUP-1992-1998",
            "source_kind": "official_history",
            "source_url": OFFICIAL_GROUP_HISTORY_URL,
            "source_path": annual_source,
            "evidence_excerpt": "官方竞赛历史说明自1999年起分本科组和专科组。",
            "classification_basis": "分组制度建立前的统一历史题，不反向标成本科组。",
        }
    if 1999 <= numeric_year <= 2009:
        return {
            "group": group.value,
            "rule_id": "CUMCM-AB-CD-1999-2009",
            "source_kind": "official_history_and_annual_problem_set",
            "source_url": OFFICIAL_GROUP_HISTORY_URL,
            "source_path": annual_source,
            "evidence_excerpt": "官方历史说明1999年起分本科/专科；年度官方题集按A、B与C、D发布。",
            "classification_basis": "A/B为本科组，C/D为专科组；无法落入该映射的题号保持unknown。",
        }
    if 2010 <= numeric_year <= 2018:
        return {
            "group": group.value,
            "rule_id": "CUMCM-AB-CD-2010-2018",
            "source_kind": "official_format_rule",
            "source_url": OFFICIAL_GROUP_HISTORY_URL,
            "source_path": FORMAT_EVIDENCE.get(numeric_year, annual_source),
            "evidence_excerpt": "本科组从A、B题任选；专科组从C、D题任选。",
            "classification_basis": "按当年官方论文格式规范映射。",
        }
    if 2019 <= numeric_year <= 2025:
        return {
            "group": group.value,
            "rule_id": "CUMCM-ABC-DE-2019-2025",
            "source_kind": "official_format_rule",
            "source_url": OFFICIAL_GROUP_HISTORY_URL,
            "source_path": FORMAT_EVIDENCE.get(numeric_year, annual_source),
            "evidence_excerpt": "本科组从A、B、C题任选；高职高专组从D、E题任选。",
            "classification_basis": "按当年官方论文格式规范映射。",
        }
    return {
        "group": CompetitionGroup.UNKNOWN.value,
        "rule_id": "CUMCM-GROUP-UNKNOWN",
        "source_kind": "none",
        "source_url": "",
        "source_path": annual_source,
        "evidence_excerpt": "缺少可支持分组映射的官方年份或题号。",
        "classification_basis": "证据不足，失败关闭为unknown。",
    }


def is_group_eligible(actual: str, requested: str) -> bool:
    """Apply the hard group gate used by formal topic selection."""

    return actual == requested and requested in {
        CompetitionGroup.UNDERGRADUATE.value,
        CompetitionGroup.VOCATIONAL_COLLEGE.value,
    }
