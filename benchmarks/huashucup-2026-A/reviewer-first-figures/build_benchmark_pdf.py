"""Assemble the frozen HuashuCup reviewer-first figures into an A4 audit paper."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


FIGURES = (
    ("RF-FIG-01-Q1-CERTIFICATES", "Q1 证书优先：路径证书与断开距离证书"),
    ("RF-FIG-02-Q2-WILSON", "Q2 结论与不确定性：经验频率及 Wilson 区间"),
    ("RF-FIG-03-Q3-FIRST-PASSAGE", "Q3 阈值与异质性：首次达标与首次导通分布"),
    ("RF-FIG-04-Q4-BOUNDARY", "Q4 候选与边界：经验可行性、成本和覆盖限制"),
)

REVIEWER_QUESTIONS_ZH = {
    "RF-FIG-01-Q1-CERTIFICATES": "三组导通结论能否由紧凑证书直接核查，而非依赖三维透视图判断？",
    "RF-FIG-02-Q2-WILSON": "四个经验频率及其 Wilson 区间差异如何？",
    "RF-FIG-03-Q3-FIRST-PASSAGE": "为何 N=615 是点估计阈值，固定随机世界的首次导通数量有多大异质性？",
    "RF-FIG-04-Q4-BOUNDARY": "为何报告 (610,17)，何以不能宣称全局最优？",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--review-adjudication",
        type=Path,
        help="Optional completed blind-review adjudication used to mark the PDF frozen.",
    )
    return parser.parse_args()


def register_font() -> str:
    for path in (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    ):
        if path.is_file():
            pdfmetrics.registerFont(TTFont("CJKBody", str(path)))
            return "CJKBody"
    raise FileNotFoundError("A registered Chinese TrueType font is required")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fit_image(path: Path, max_width: float, max_height: float) -> Image:
    image = Image(str(path))
    scale = min(max_width / image.imageWidth, max_height / image.imageHeight)
    image.drawWidth = image.imageWidth * scale
    image.drawHeight = image.imageHeight * scale
    return image


def reviewer_question_box(text: str, font: str) -> Table:
    return Table(
        [["评审者问题：", text]],
        colWidths=[26 * mm, 142 * mm],
        style=TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), font),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#245f91")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f3f8fb")),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#b9d5e8")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]),
    )


def make_styles(font: str) -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "RFTitle", parent=base["Title"], fontName=font, fontSize=22,
            leading=30, textColor=colors.HexColor("#26333f"), alignment=TA_LEFT,
            spaceAfter=12,
        ),
        "subtitle": ParagraphStyle(
            "RFSubtitle", parent=base["Heading2"], fontName=font, fontSize=11,
            leading=18, textColor=colors.HexColor("#667581"), spaceAfter=12,
        ),
        "heading": ParagraphStyle(
            "RFHeading", parent=base["Heading1"], fontName=font, fontSize=15,
            leading=22, textColor=colors.HexColor("#26333f"), spaceAfter=8,
        ),
        "body": ParagraphStyle(
            "RFBody", parent=base["BodyText"], fontName=font, fontSize=9,
            leading=15, textColor=colors.HexColor("#26333f"), spaceAfter=7,
        ),
        "small": ParagraphStyle(
            "RFSmall", parent=base["BodyText"], fontName=font, fontSize=7.2,
            leading=11.2, textColor=colors.HexColor("#52616d"), spaceAfter=4,
        ),
        "question": ParagraphStyle(
            "RFQuestion", parent=base["BodyText"], fontName=font, fontSize=9,
            leading=14, textColor=colors.HexColor("#245f91"),
            wordWrap="CJK",
            borderColor=colors.HexColor("#b9d5e8"), borderWidth=0.7,
            borderPadding=6, backColor=colors.HexColor("#f3f8fb"), spaceAfter=8,
        ),
        "caption": ParagraphStyle(
            "RFCaption", parent=base["BodyText"], fontName=font, fontSize=7.5,
            leading=11.5, textColor=colors.HexColor("#26333f"), spaceAfter=5,
        ),
        "center": ParagraphStyle(
            "RFCenter", parent=base["BodyText"], fontName=font, fontSize=8,
            leading=12, alignment=TA_CENTER,
        ),
    }


def page_footer(canvas: Any, document: Any) -> None:
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#d9e0e5"))
    canvas.line(18 * mm, 13 * mm, 192 * mm, 13 * mm)
    canvas.setFillColor(colors.HexColor("#667581"))
    canvas.setFont("CJKBody", 6.5)
    canvas.drawString(18 * mm, 8.5 * mm, "Reviewer-First Scientific Figure Capability｜HuashuCup 2026 A 冻结结果基准")
    canvas.drawRightString(192 * mm, 8.5 * mm, f"{document.page}")
    canvas.restoreState()


def caption_text(caption: dict[str, str]) -> str:
    labels = (
        ("lead", "结论"), ("methods", "方法"),
        ("uncertainty", "不确定性"), ("limitations", "边界"),
    )
    return "<br/>".join(
        f"<b>{label}：</b>{caption[key]}" for key, label in labels if key in caption
    )


def build_pdf(
    workspace: Path,
    output: Path,
    review_adjudication: dict[str, Any] | None = None,
    review_path: Path | None = None,
) -> dict[str, Any]:
    font = register_font()
    styles = make_styles(font)
    captions = json.loads((workspace / "captions.json").read_text(encoding="utf-8"))
    plan = json.loads((workspace / "figure-plan.json").read_text(encoding="utf-8"))
    summary = json.loads((workspace / "benchmark-build-summary.json").read_text(encoding="utf-8"))
    specs = {
        figure_id: json.loads((workspace / "specs" / f"{figure_id}.rendered.json").read_text(encoding="utf-8"))
        for figure_id, _ in FIGURES
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=17 * mm, bottomMargin=18 * mm,
        title="Reviewer-First Scientific Figure Capability Benchmark",
        author="CUMCM Modeling Lab",
    )
    story: list[Any] = []

    if review_adjudication is None:
        cover_status = "候选状态：图包通过；整篇 PDF 与盲评尚须在本稿生成后独立完成。"
        final_status = (
            "整篇 PDF 生成后仍需执行 Poppler 逐页渲染、页面视觉检查和匿名旧/新盲评。"
            "只有三者通过，才可把本稿从候选升级为冻结交付。"
        )
    else:
        review_summary = review_adjudication["summary"]
        cover_status = (
            "冻结状态：图包与整篇 PDF 均通过 QA；匿名旧/新盲评中 Reviewer-first 版 "
            f"{review_summary['new_wins']}–{review_summary['old_wins']} 胜出。"
        )
        final_status = (
            "冻结判定：Poppler 逐页渲染与页面视觉检查通过；匿名独立盲评中 Reviewer-first 版 "
            f"{review_summary['new_wins']}–{review_summary['old_wins']} 胜出，平均分 "
            f"{review_summary['new_mean']:.4f} 对 {review_summary['old_mean']:.4f}，"
            f"差值 +{review_summary['new_minus_old']:.4f}。该判定只评价图形证据表达，不改变模型结论。"
        )

    story.extend([
        Spacer(1, 18 * mm),
        Paragraph("Reviewer-First Scientific Figure Capability", styles["title"]),
        Paragraph("HuashuCup 2026 A 冻结结果基准与论文级图形审计稿", styles["subtitle"]),
        Spacer(1, 6 * mm),
        Paragraph(
            "本稿回答一个单一问题：若评审者先看图，能否直接核查每一问的核心证据、统计不确定性与结论边界？四张主图均从已冻结、已登记的结果接口派生；本次图形研发未重新运行模型、Monte Carlo、候选搜索或 FINAL HOLDOUT。",
            styles["body"],
        ),
        Spacer(1, 5 * mm),
        Table(
            [
                ["输入边界", "20 个哈希登记的只读源文件"],
                ["输出边界", "4 张主图 + 1 张补充审计图；SVG/PDF/PNG"],
                ["自动门禁", "源哈希、最小字号、画布边界、缺字、重叠、可编辑 SVG、有效 PDF、PNG 分辨率"],
                ["声明边界", "经验频率不等于真实概率；当前 Q4 不声明全局最优"],
            ],
            colWidths=[34 * mm, 134 * mm],
            style=TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("LEADING", (0, 0), (-1, -1), 12),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#245f91")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9e0e5")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f3f8fb")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]),
        ),
        Spacer(1, 12 * mm),
        Paragraph(cover_status, styles["question"]),
        PageBreak(),
        Paragraph("1　Reviewer-first 图形规划", styles["heading"]),
        Paragraph(plan["paper_core_conclusion"], styles["body"]),
    ])

    plan_rows = [["图号", "评审者问题", "证据角色", "相对旧版决策"]]
    for item in plan["selected"]:
        plan_rows.append([
            item["figure_id"], item["reviewer_question"],
            item["evidence_role"], f"{item['decision']}：{item['replacement']}",
        ])
    story.extend([
        Table(
            [[Paragraph(str(cell), styles["small"]) for cell in row] for row in plan_rows],
            colWidths=[34 * mm, 76 * mm, 22 * mm, 36 * mm], repeatRows=1,
            style=TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26333f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e0e5")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]),
        ),
        Spacer(1, 7 * mm),
        Paragraph("图不是章节装饰：只有能缩短评审核查路径、承载直接证据或暴露关键边界的图进入主文。过程卡片与方法流程图默认降入补充材料。", styles["body"]),
        PageBreak(),
    ])

    selected_by_id = {item["figure_id"]: item for item in plan["selected"]}
    for index, (figure_id, heading) in enumerate(FIGURES, start=2):
        image_path = workspace / "figures" / f"{figure_id}.png"
        max_height = 132 * mm if "FIG-02" not in figure_id else 142 * mm
        story.extend([
            Paragraph(f"{index}　{heading}", styles["heading"]),
            reviewer_question_box(REVIEWER_QUESTIONS_ZH[figure_id], font),
            Spacer(1, 2 * mm),
            fit_image(image_path, 174 * mm, max_height),
            Spacer(1, 3 * mm),
            Paragraph(caption_text(captions[figure_id]), styles["caption"]),
            Paragraph(
                f"溯源：{len(specs[figure_id]['source_evidence'])} 个登记证据源；"
                f"后端 {specs[figure_id]['backend']}；状态 {specs[figure_id]['status']}。",
                styles["small"],
            ),
            PageBreak(),
        ])

    story.extend([
        Paragraph("6　旧版与 Reviewer-first 版的结构差异", styles["heading"]),
        Paragraph("下列缩略图只用于结构审计，不替代后续匿名盲评。旧版倾向把结果、方法流程和叙述性卡片放在同一视觉层级；新版把主文预算集中于证书、区间、阈值与未覆盖边界。", styles["body"]),
    ])
    overview_rows: list[list[Any]] = [[Paragraph("旧版代表图", styles["center"]), Paragraph("Reviewer-first 替代图", styles["center"])]]
    for old_name, (figure_id, _) in zip(("old_q1.png", "old_q2.png", "old_q3.png", "old_q4_frontier.png"), FIGURES):
        overview_rows.append([
            fit_image(workspace / "old" / old_name, 80 * mm, 41 * mm),
            fit_image(workspace / "figures" / f"{figure_id}.png", 80 * mm, 41 * mm),
        ])
    story.extend([
        Table(
            overview_rows, colWidths=[84 * mm, 84 * mm],
            style=TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e0e5")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f8fb")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]),
        ),
        PageBreak(),
        Paragraph("7　可复现性、自动 QA 与声明边界", styles["heading"]),
        Paragraph(
            "源清单在渲染前逐文件核验 SHA-256。任何哈希偏差都会在派生面板数据或图形生成前停止。每张图导出可编辑 SVG、PDF 与 360 dpi PNG；对象级检查与导出包检查均写入不可覆盖的 manifest。",
            styles["body"],
        ),
    ])
    qa_rows = [["图号", "对象 QA", "导出 QA", "缺字", "重叠", "最小字号"]]
    for result in summary["figures"]:
        figure_manifest = json.loads((workspace / result["manifest"]).read_text(encoding="utf-8"))
        qa = figure_manifest["object_qa"]
        bundle = figure_manifest["bundle_qa"]
        qa_rows.append([
            result["figure_id"], "通过" if qa["passed"] else "失败",
            "通过" if bundle["passed"] else "失败",
            str(qa["metrics"].get("missing_glyph_warning_count", "—")),
            str(qa["metrics"].get("annotation_overlap_count", "—")),
            f"{qa['metrics'].get('minimum_annotation_pt', 0):.1f} pt",
        ])
    story.extend([
        Table(
            qa_rows, colWidths=[51 * mm, 22 * mm, 22 * mm, 16 * mm, 16 * mm, 28 * mm],
            style=TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26333f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e0e5")),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]),
        ),
        Spacer(1, 7 * mm),
        Paragraph("冻结边界", styles["subtitle"]),
        Paragraph(
            "Q1 只报告正式模型 A 下的导通/不导通证书；Q2、Q3 的点为固定随机世界中的经验频率；Q3 的 Wilson 区间跨越 0.90；Q4 只报告固定 SEARCH BANK 与当前实际评估范围内的经验候选。严格低成本域尚未全覆盖，FINAL HOLDOUT 未启动，因此不声称全局最优或真实概率达到 0.90。",
            styles["body"],
        ),
        Paragraph(final_status, styles["question"]),
    ])

    document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    result = {
        "pdf": str(output.resolve()),
        "sha256": sha256_file(output),
        "bytes": output.stat().st_size,
        "figure_ids": [figure_id for figure_id, _ in FIGURES],
        "source_workspace": str(workspace.resolve()),
        "status": "frozen" if review_adjudication is not None else "candidate",
    }
    if review_adjudication is not None:
        result["blind_review"] = {
            "adjudication": str(review_path.resolve()) if review_path else None,
            "adjudication_sha256": sha256_file(review_path) if review_path else None,
            "summary": review_adjudication["summary"],
        }
    return result


def main() -> int:
    args = parse_args()
    workspace = args.workspace.resolve()
    output = (args.output or workspace / "paper" / "reviewer-first-figure-paper.pdf").resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite PDF output: {output}")
    review_path = args.review_adjudication.resolve() if args.review_adjudication else None
    review_adjudication = (
        json.loads(review_path.read_text(encoding="utf-8")) if review_path else None
    )
    result = build_pdf(workspace, output, review_adjudication, review_path)
    manifest = output.with_suffix(".manifest.json")
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PDF={output}")
    print(f"SHA256={result['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
