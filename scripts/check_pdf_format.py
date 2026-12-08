"""Read-only format check for the exported paper PDF (I-06).

Rules are labelled by where they come from, because they are not one kind of
requirement:

* ``official``  — 2026 大数据赛《论文格式及提交规范》（组委会 2026 年 10 月修订）
  与 2026-10-16《人工智能工具使用规定》的明文条款；
* ``template``  — 官方 Word 模板的版式设置，用于对齐，不当作统一硬性规定；
* ``user_goal`` — 用户设定的质量目标（正文 16–20 页），不阻断提交。

原文公告：https://m.saikr.com/contest/notice_detail/49567 与
https://m.saikr.com/contest/notice_detail/49194（核对日期 2026-10-23）。
检查对象是实际导出的 PDF，不是生成器内存里的草稿。缺少依赖或无法判断时输出
``NOT_CHECKABLE``，不写成通过。页码按规范认页脚居中的阿拉伯数字；Word 模板页脚
域会显示成「第 1 页 共 1 页」，那不是本检查要的写法。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any, Iterable, Sequence

PASS = "PASS"
FAIL = "FAIL"
WARN = "WARN"
NOT_CHECKABLE = "NOT_CHECKABLE"

A4_POINTS = (595.28, 841.89)
A4_TOLERANCE = 3.0
MM = 72.0 / 25.4
TEMPLATE_MARGIN = {"top": 20 * MM, "bottom": 20 * MM, "left": 25 * MM, "right": 25 * MM}
IDENTITY_PATTERNS = (
    (re.compile(r"(?:姓名|作者)\s*[:：]\s*\S"), "姓名"),
    (re.compile(r"(?:学校|院校)\s*[:：]\s*\S"), "学校"),
    (re.compile(r"指导教师\s*[:：]\s*\S"), "指导教师"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "邮箱"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "手机号"),
    (re.compile(r"(?:参赛)?队号\s*[:：]\s*[A-Za-z]{0,4}\d{4,}"), "队号"),
)
PAGE_NUMBER = re.compile(r"^\d{1,3}$")
# 一份填好的使用声明至少点名工具并给出用途/版本之一，或写明人工核对；
# 标题、括号占位和「按实际记录填写」之类的说明句都不算声明。
DECLARATION_BODY = re.compile(
    r"(?:ChatGPT|GPT-?\d|Claude|DeepSeek|Copilot|Gemini|文心|通义|豆包|Kimi|智谱|GLM|"
    r"AI工具使用详情|人工智能工具使用详情)"
    r"|(?:AI|人工智能)[^。\n]{0,40}(?:使用|用于|协助|辅助|生成|撰写|润色|校对|代码|翻译)"
    r"|(?:使用|借助|采用|借助了|使用了)[^。\n]{0,20}(?:AI|人工智能)"
)
# 模板、待填说明和括号占位常同时含「AI」「使用」「工具」，不能算已填声明。
PLACEHOLDER_DECLARATION = re.compile(r"待填|占位|按实际记录填写|据实填写|填写使用")
CODE_TOKENS = (
    "import ", "from ", "def ", "return ", "class ", "print(",
    "function ", "function(", "library(", "#include", "int main",
    "public static", "for ", "while ", "lambda ", "np.", "pd.", "plt.",
    "scipy", "pulp", "gurobi", "```", "#!",
)
APPENDIX_HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:[一二三四五六七八九十\d]+[、.． \t]+)?附[ \t]*录"
    r"(?![^\n]*(?:[.…·]{2,}[ \t]*\d+|[ \t]{2,}\d+)[ \t]*$)"
    r"(?:[ \t:：—–\-A-Za-z0-9\u4e00-\u9fff]{0,24})?[ \t]*$"
)
AI_HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:[一二三四五六七八九十\d]+[、.． \t]+)?(?:AI|人工智能)[ \t]*(?:工具)?[ \t]*使用声明[ \t]*$"
)

def mathorcup_submission_names(problem_code: str, team_number: str) -> dict[str, str]:
    """File names are the problem letter plus the team id, unchanged.

    The 2026 format PDF's example ``A2600001.pdf`` is problem ``A`` plus team
    id ``2600001``. The commitment form's team id starts with ``MCB`` (for
    example ``MCB2600001``), which then produces ``AMCB2600001.pdf``. This
    function does not insert, strip, or require either spelling.
    """

    problem = str(problem_code or "").strip()
    team = str(team_number or "").strip()
    if not problem or not team:
        raise ValueError("题号和参赛队号都不能空")
    if any(char in problem + team for char in '\\/:*?"<>|'):
        raise ValueError("题号或队号含有不能用于文件名的字符")
    stem = f"{problem}{team}"
    return {
        "paper": f"{stem}.pdf",
        "commitment_stem": f"{stem}承诺书",
        "support_rar": f"{stem}附件.rar",
        "support_zip": f"{stem}附件.zip",
        "ai_detail": "AI工具使用详情说明.pdf",
    }


RULES = {
    "PAGE_A4": ("official", "纸张为 A4（2026 官方模板约 210×297 mm）"),
    "FIRST_PAGE_CONTENT": ("official", "第一页有题目、摘要与关键词（2026 规范一.2）"),
    "TOC_SECOND_PAGE": ("official", "第二页为目录（2026 规范一.2）"),
    "PAGE_HEADER_ABSENT": ("official", "论文没有页眉（2026 规范一.3）"),
    "PAGE_NUMBERS": ("official", "正文页码从 1 起连续、页脚居中（2026 规范一.2）"),
    "ANONYMITY": ("official", "正文与 PDF 属性不含身份信息（2026 规范一.3）"),
    "AI_DECLARATION": ("official", "参考文献后有 AI 使用声明（2026-10-16 AI 规定第三节）"),
    "CODE_APPENDIX": ("official", "附录含自编源程序（2026 规范一.6）"),
    "BODY_PAGE_LIMIT": ("official", "正文不超过 30 页（2026 规范一.4）"),
    "GLYPH_INTEGRITY": ("official", "正文无缺字占位符或未定义字形（U+FFFD/Missing character）"),
    "BODY_PAGE_TARGET": ("user_goal", "正文 16–20 页（用户质量目标，非官方硬规则）"),
    "MARGIN_TEMPLATE": ("template", "页边距约 20/25 mm（官方模板设置，非硬性）"),
}


class Finding:
    def __init__(self, identifier: str, status: str, evidence: str) -> None:
        category, item = RULES[identifier]
        self.payload = {
            "id": identifier,
            "category": category,
            "item": item,
            "status": status,
            "evidence": evidence,
        }


def _blocks(page: Any) -> list[tuple[float, float, float, float, str]]:
    blocks = []
    for block in page.get_text("blocks"):
        text = str(block[4] or "").strip()
        if text:
            blocks.append((float(block[0]), float(block[1]), float(block[2]), float(block[3]), text))
    return blocks


def _bottom_labels(page: Any) -> list[str]:
    height, width = page.rect.height, page.rect.width
    labels = []
    for x0, y0, x1, y1, text in _blocks(page):
        if y0 < height - 70:
            continue
        center = (x0 + x1) / 2
        if abs(center - width / 2) > width * 0.2:
            continue
        if PAGE_NUMBER.match(text):
            labels.append(text)
    return labels


def _body_start(numbers: Sequence[list[str]], *, min_index: int = 1) -> int | None:
    for index, labels in enumerate(numbers):
        if index < min_index:
            continue
        if "1" in labels:
            return index
    return None


def inspect_pdf(pdf_path: Path) -> dict[str, Any]:
    """Inspect the exported PDF and return findings grouped by rule category."""

    import pymupdf as fitz

    pdf_path = Path(pdf_path)
    findings: list[Finding] = []
    with fitz.open(pdf_path) as document:
        page_count = document.page_count
        texts = [page.get_text() for page in document]
        sizes = [(page.rect.width, page.rect.height) for page in document]
        numbers = [_bottom_labels(page) for page in document]
        headers = []
        for index, page in enumerate(document):
            if index == 0:
                continue
            found = [
                text for x0, y0, x1, y1, text in _blocks(page)
                if y1 <= 46 and not PAGE_NUMBER.match(text)
            ]
            if found:
                headers.append({"page": index + 1, "text": found[0][:40]})
        metadata = dict(document.metadata or {})

        wrong = [index + 1 for index, (width, height) in enumerate(sizes)
                 if abs(width - A4_POINTS[0]) > A4_TOLERANCE or abs(height - A4_POINTS[1]) > A4_TOLERANCE]
        findings.append(Finding(
            "PAGE_A4",
            PASS if not wrong else FAIL,
            f"{page_count} 页全部 A4" if not wrong else f"非 A4 页面：{wrong[:8]}",
        ))

        # 官方封面把「摘要」「关键词」排成「摘　　要」「关 键 词」，PDF 取文本时
        # 中间夹空白；按去空白后的文本判断，避免把合规封面误判为缺项。
        first = re.sub(r"\s+", "", texts[0] if texts else "")
        has_abstract = "摘要" in first
        has_keywords = "关键词" in first or "关键字" in first
        findings.append(Finding(
            "FIRST_PAGE_CONTENT",
            PASS if has_abstract and has_keywords else FAIL,
            f"摘要={has_abstract}，关键词={has_keywords}",
        ))

        toc = "目录" in (texts[1] if len(texts) > 1 else "")
        findings.append(Finding(
            "TOC_SECOND_PAGE",
            PASS if toc else (NOT_CHECKABLE if page_count < 2 else FAIL),
            "第二页含目录" if toc else ("页数不足" if page_count < 2 else "第二页未找到目录"),
        ))

        findings.append(Finding(
            "PAGE_HEADER_ABSENT",
            PASS if not headers else FAIL,
            "无页眉" if not headers else json.dumps(headers[:5], ensure_ascii=False),
        ))

        min_body_index = 2 if (toc or page_count >= 3) else 1
        start = _body_start(numbers, min_index=min_body_index)
        if start is None:
            findings.append(Finding("PAGE_NUMBERS", FAIL,
                                    "未找到页脚居中的页码 1；" + json.dumps(numbers[:4], ensure_ascii=False)))
        else:
            broken = []
            for front_idx in range(start):
                if numbers[front_idx]:
                    broken.append({"page": front_idx + 1, "expected": None, "found": numbers[front_idx][:3]})
            for offset, index in enumerate(range(start, page_count)):
                expected = offset + 1
                labels = numbers[index]
                if not labels:
                    broken.append({"page": index + 1, "expected": expected, "found": []})
                elif str(expected) not in labels:
                    broken.append({"page": index + 1, "expected": expected, "found": labels[:3]})
            findings.append(Finding(
                "PAGE_NUMBERS",
                PASS if not broken else FAIL,
                f"正文从第 {start + 1} 页起编号 1–{page_count - start}" if not broken
                else json.dumps(broken[:6], ensure_ascii=False),
            ))

        identity: list[str] = []
        for index, text in enumerate(texts):
            for pattern, label in IDENTITY_PATTERNS:
                if label == "队号" and index == 0:
                    continue  # 首页保留官方模板的队号与赛道
                if pattern.search(text):
                    identity.append(f"第 {index + 1} 页：{label}")
        for key in ("author", "title", "subject", "keywords"):
            value = str(metadata.get(key) or "")
            for pattern, label in IDENTITY_PATTERNS:
                if value and pattern.search(value):
                    identity.append(f"PDF 属性 {key}：{label}")
        findings.append(Finding(
            "ANONYMITY",
            PASS if not identity else FAIL,
            "未发现姓名、学校、邮箱、手机号等身份信息" if not identity else "；".join(sorted(set(identity))[:8]),
        ))

        body_scan_start = start if start is not None else min_body_index
        reference_pages = [
            index for index, text in enumerate(texts)
            if index >= body_scan_start
            and re.search(r"(?m)^[ \t]*(?:[一二三四五六七八九十\d]+[、.． \t]+)?参[ \t]*考[ \t]*文[ \t]*献[ \t]*$", text)
        ]
        # 标题「AI 工具使用声明」本身也含 “AI”，不能凭它判通过。只认两种真实声明：
        # 存在声明章节标题，且标题之后有官方未使用原句或填好的说明（不是括号占位/待填）。
        tail = texts[reference_pages[-1]:] if reference_pages else []
        declaration_region = APPENDIX_HEADING_RE.split("\n".join(tail), maxsplit=1)[0]
        heading = AI_HEADING_RE.search(declaration_region)
        declaration = declaration_region[heading.end():] if heading is not None else ""
        tail_text = re.sub(r"\s+", "", declaration)
        unused_declared = heading is not None and ("本参赛队未使用任何AI工具" in tail_text)
        used_declared = (
            heading is not None
            and bool(DECLARATION_BODY.search(tail_text))
            and not PLACEHOLDER_DECLARATION.search(tail_text)
        )
        ai_found = unused_declared or used_declared
        if not reference_pages:
            findings.append(Finding("AI_DECLARATION", NOT_CHECKABLE, "未找到参考文献页，无法判断声明位置"))
        else:
            evidence = ("官方未使用原句" if unused_declared else
                        "参考文献后有使用说明" if used_declared else "")
            missing_msg = (
                "参考文献后未找到“AI 工具使用声明”章节标题"
                if heading is None
                else "参考文献后只有标题或占位，未见实际声明（未使用也须写明“本参赛队未使用任何AI工具”）"
            )
            findings.append(Finding(
                "AI_DECLARATION",
                PASS if ai_found else FAIL,
                evidence or missing_msg,
            ))

        appendix_pages = [
            index for index, text in enumerate(texts)
            if index >= body_scan_start and APPENDIX_HEADING_RE.search(text)
        ]
        appendix_tail = ""
        if appendix_pages:
            first_app_idx = appendix_pages[0]
            app_match = APPENDIX_HEADING_RE.search(texts[first_app_idx])
            first_tail = texts[first_app_idx][app_match.end():] if app_match else texts[first_app_idx]
            appendix_tail = "\n".join([first_tail, *texts[first_app_idx + 1 :]])
        code_found = any(token in appendix_tail for token in CODE_TOKENS)
        if not appendix_pages:
            findings.append(Finding("CODE_APPENDIX", FAIL, "未找到“附录”章节，自编源程序无处可放"))
        else:
            findings.append(Finding(
                "CODE_APPENDIX",
                PASS if code_found else FAIL,
                "附录含源程序" if code_found else "附录未检出源程序文本",
            ))

        body_end = reference_pages[0] if reference_pages else page_count
        body_pages = max(0, body_end - start) if start is not None else None
        if body_pages is None:
            findings.append(Finding("BODY_PAGE_LIMIT", NOT_CHECKABLE, "无法确定正文起点"))
            findings.append(Finding("BODY_PAGE_TARGET", NOT_CHECKABLE, "无法确定正文起点"))
        else:
            findings.append(Finding(
                "BODY_PAGE_LIMIT",
                FAIL if body_pages > 30 else PASS,
                f"正文 {body_pages} 页（上限 30 页）",
            ))
            target_status = PASS if 16 <= body_pages <= 20 else WARN
            findings.append(Finding(
                "BODY_PAGE_TARGET",
                target_status,
                f"正文 {body_pages} 页（目标 16–20 页）",
            ))

        margin_blocks = []
        if start is not None:
            for index in range(start, body_end):
                margin_blocks.extend(_blocks(document[index]))
        if not margin_blocks:
            findings.append(Finding("MARGIN_TEMPLATE", NOT_CHECKABLE, "正文页没有可测文本块"))
        else:
            wide_blocks = [b for b in margin_blocks if (b[2] - b[0]) >= sizes[0][0] * 0.5] or margin_blocks
            left_sorted = sorted(block[0] for block in wide_blocks)
            left = float(left_sorted[len(left_sorted) // 10])
            right = float(statistics.median(sizes[0][0] - block[2] for block in wide_blocks))
            off = abs(left - TEMPLATE_MARGIN["left"]) > 6 or abs(right - TEMPLATE_MARGIN["right"]) > 6
            findings.append(Finding(
                "MARGIN_TEMPLATE",
                WARN if off else PASS,
                f"正文左边界 {left:.1f}pt、右边界 {right:.1f}pt（模板 25 mm≈{TEMPLATE_MARGIN['left']:.1f}pt）",
            ))

        bad_glyphs: list[str] = []
        for index, text in enumerate(texts):
            for ch in ("\ufffd", "\ufffe", "\uffff", "\x00"):
                if ch in text:
                    bad_glyphs.append(f"第 {index + 1} 页含缺字替换符 {ch!r}")
        log_path = pdf_path.with_suffix(".log")
        if log_path.is_file():
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
            for match in re.finditer(r"Missing character:.*", log_text):
                bad_glyphs.append(match.group(0).strip()[:80])
        findings.append(Finding(
            "GLYPH_INTEGRITY",
            PASS if not bad_glyphs else FAIL,
            "未检出缺字或未定义字形" if not bad_glyphs else "；".join(bad_glyphs[:6]),
        ))

    counts = {status: sum(1 for item in findings if item.payload["status"] == status)
              for status in (PASS, FAIL, WARN, NOT_CHECKABLE)}
    blocking = [
        item.payload for item in findings
        if item.payload["status"] == FAIL and item.payload["category"] == "official"
    ]
    return {
        "schema_version": 1,
        "pdf": str(pdf_path),
        "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "pages": page_count,
        "findings": [item.payload for item in findings],
        "counts": counts,
        "official_blocking": blocking,
        "passed": not blocking,
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check an exported paper PDF against the MathorCup format rules (I-06).")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--requirements", help="requirements.md used as the rule source (recorded by SHA-256)")
    parser.add_argument("--out-json")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        report = inspect_pdf(Path(args.pdf))
    except ImportError as exc:
        report = {
            "schema_version": 1,
            "pdf": str(args.pdf),
            "status": NOT_CHECKABLE,
            "reason": "PyMuPDF unavailable: " + type(exc).__name__,
            "passed": False,
        }
    if args.requirements:
        path = Path(args.requirements)
        report["requirements"] = {
            "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
        }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out_json:
        Path(args.out_json).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
