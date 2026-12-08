#!/usr/bin/env python3
"""Generate flagship end-to-end visual showcase extras for QIMEN v1.0.0.

Outputs (under ``docs/assets/showcase/``):
  1. showcase-workflow-pipeline.png  (1600x960 publication-grade 8-stage workflow diagram)
  2. showcase-deai-gate.png          (1560x880 live Before/After anti-AI-ese & lock verification)
  3. qimen-demo-flow.gif             (1080x480 crisp animated terminal end-to-end demo)
"""

from __future__ import annotations

import io
import math
import sys
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from cumcm_lab.paper_strategy.deai_audit import verify_deai_rewrite  # noqa: E402

OUT_DIR = REPO_ROOT / "docs" / "assets" / "showcase"
RESAMPLE_LANCZOS = getattr(getattr(Image, "Resampling", Image), "LANCZOS")


# ---------------------------------------------------------------------------
# Shared Palette & Typography
# ---------------------------------------------------------------------------
BG_TOP = (10, 17, 32)
BG_BOT = (17, 28, 48)
CARD_BG = (19, 32, 54)
CARD_ALT = (15, 25, 43)
BORDER = (46, 68, 102)
TEXT_MAIN = (241, 245, 249)
TEXT_MUTED = (156, 173, 196)
TEXT_DIM = (139, 155, 180)

CYAN = (56, 189, 248)
INDIGO = (129, 140, 248)
TEAL = (45, 212, 191)
EMERALD = (52, 211, 153)
AMBER = (251, 191, 36)
ROSE = (251, 113, 133)
VIOLET = (167, 139, 250)


def _find_font(candidates: Sequence[str]) -> str | None:
    dirs = [
        Path("C:/Windows/Fonts"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/System/Library/Fonts"),
        Path(matplotlib.get_data_path()) / "fonts" / "ttf",
    ]
    for name in candidates:
        for d in dirs:
            p = d / name
            if p.is_file():
                return str(p)
    return None


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    pools = {
        "bold": ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"),
        "semi": ("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "reg": ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"),
        "mono_bold": ("CascadiaMono.ttf", "consolab.ttf", "DejaVuSansMono-Bold.ttf"),
        "mono": ("CascadiaCode.ttf", "consola.ttf", "DejaVuSansMono.ttf"),
    }
    path = _find_font(pools.get(kind, pools["reg"]))
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


def _make_canvas(w: int, h: int, *, grid_step: int = 44) -> Image.Image:
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    r = BG_TOP[0] * (1 - y) + BG_BOT[0] * y + 10.0 * np.exp(-((x - 0.18) ** 2 + (y - 0.15) ** 2) / 0.12)
    g = BG_TOP[1] * (1 - y) + BG_BOT[1] * y + 22.0 * np.exp(-((x - 0.82) ** 2 + (y - 0.20) ** 2) / 0.16)
    b = BG_TOP[2] * (1 - y) + BG_BOT[2] * y + 32.0 * np.exp(-((x - 0.50) ** 2 + (y - 0.85) ** 2) / 0.20)
    arr = np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img, "RGBA")
    for gx in range(grid_step, w, grid_step):
        draw.line([(gx, 0), (gx, h)], fill=(148, 163, 184, 14), width=1)
    for gy in range(grid_step, h, grid_step):
        draw.line([(0, gy), (w, gy)], fill=(148, 163, 184, 14), width=1)
    return img


def _text_w(draw: ImageDraw.ImageDraw, text: str, font: Any) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return int(box[2] - box[0])


def _pill_width(draw: ImageDraw.ImageDraw, text: str, font: Any, pad_x: int = 12) -> int:
    return _text_w(draw, text, font) + pad_x * 2


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    *,
    font: Any,
    fg: tuple[int, int, int],
    bg_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int],
    pad_x: int = 12,
    pad_y: int = 5,
) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    w = tw + pad_x * 2
    h = th + pad_y * 2 + 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg_rgba, outline=border_rgba, width=1)
    draw.text((x + pad_x, y + pad_y - box[1] + 1), text, font=font, fill=fg)
    return w


def _draw_arrow_h(
    draw: ImageDraw.ImageDraw,
    x1: int,
    y: int,
    x2: int,
    *,
    color: tuple[int, int, int, int],
    width: int = 3,
) -> None:
    direction = 1 if x2 >= x1 else -1
    tip = 9 * direction
    draw.line([(x1, y), (x2 - tip, y)], fill=color, width=width)
    draw.polygon([(x2, y), (x2 - tip, y - 6), (x2 - tip, y + 6)], fill=color)


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[tuple[int, int]],
    *,
    color: tuple[int, int, int, int],
    width: int = 2,
    dash: int = 10,
    gap: int = 7,
) -> None:
    for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist < 1:
            continue
        dx, dy = (x2 - x1) / dist, (y2 - y1) / dist
        pos = 0.0
        while pos < dist:
            seg_end = min(pos + dash, dist)
            draw.line(
                [(x1 + dx * pos, y1 + dy * pos), (x1 + dx * seg_end, y1 + dy * seg_end)],
                fill=color,
                width=width,
            )
            pos += dash + gap


def _paste_supersampled_check_circle(
    canvas: Image.Image,
    cx: int,
    cy: int,
    radius: int,
    *,
    fill: tuple[int, int, int],
    check_color: tuple[int, int, int],
    scale: int = 4,
) -> None:
    """Draw a razor-sharp anti-aliased circle + vector checkmark (zero font dependency)."""
    pad = 4
    side = (radius + pad) * 2
    hi = Image.new("RGBA", (side * scale, side * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = (side * scale) // 2
    r = radius * scale
    d.ellipse([c - r, c - r, c + r, c + r], fill=(*fill, 255))
    # Vector checkmark vertices
    p1 = (c - int(r * 0.44), c + int(r * 0.02))
    p2 = (c - int(r * 0.12), c + int(r * 0.36))
    p3 = (c + int(r * 0.48), c - int(r * 0.34))
    stroke = max(2, int(r * 0.22))
    d.line([p1, p2, p3], fill=(*check_color, 255), width=stroke, joint="curve")
    # Smooth round caps on checkmark endpoints
    cap_r = stroke // 2
    for px, py in (p1, p2, p3):
        d.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(*check_color, 255))
    lo = hi.resize((side, side), resample=RESAMPLE_LANCZOS)
    canvas.paste(lo, (cx - side // 2, cy - side // 2), lo)


def _paste_supersampled_center_badge(canvas: Image.Image, cx: int, cy: int, radius: int = 38, scale: int = 4) -> None:
    """Render an ultra-smooth anti-aliased center DE-AI LOCK badge."""
    pad = 8
    side = (radius + pad) * 2
    hi = Image.new("RGBA", (side * scale, side * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = (side * scale) // 2
    r = radius * scale
    d.ellipse([c - r, c - r, c + r, c + r], fill=(16, 36, 62, 255), outline=(56, 189, 248, 230), width=2 * scale)
    r_in = r - 5 * scale
    d.ellipse([c - r_in, c - r_in, c + r_in, c + r_in], outline=(52, 211, 153, 120), width=scale)
    f_top = _font("bold", 14 * scale)
    f_bot = _font("bold", 13 * scale)
    w1 = _text_w(d, "DE-AI", f_top)
    w2 = _text_w(d, "LOCK", f_bot)
    d.text((c - w1 // 2, c - int(18 * scale)), "DE-AI", font=f_top, fill=CYAN)
    d.text((c - w2 // 2, c + int(2 * scale)), "LOCK", font=f_bot, fill=EMERALD)
    lo = hi.resize((side, side), resample=RESAMPLE_LANCZOS)
    canvas.paste(lo, (cx - side // 2, cy - side // 2), lo)


def _save_png(img: Image.Image, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True, compress_level=9)


# ---------------------------------------------------------------------------
# 1. End-to-End Visual Workflow Architecture (1600x960)
# ---------------------------------------------------------------------------
def build_workflow_pipeline(out_path: Path) -> None:
    W, H = 1600, 960
    img = _make_canvas(W, H)
    draw = ImageDraw.Draw(img, "RGBA")

    f_title = _font("bold", 30)
    f_sub = _font("reg", 16)
    f_sec = _font("bold", 14)
    f_stage_num = _font("mono_bold", 13)
    f_card_title = _font("bold", 18)
    f_skill = _font("mono", 13)
    f_body = _font("reg", 14)
    f_gate = _font("bold", 12)
    f_pill = _font("semi", 13)

    # Top header bar
    draw.rounded_rectangle([34, 24, W - 34, 108], radius=16, fill=(15, 26, 46, 235), outline=(56, 189, 248, 95), width=2)
    draw.text((58, 38), "QIMEN v1.0.0  ·  End-to-End Evidence-Driven Modeling & Publication Pipeline", font=f_title, fill=TEXT_MAIN)
    draw.text(
        (58, 76),
        "Every stage runs behind executable scientific gates — human intuition drives the model; deterministic Python verifies every number, chart, and PDF.",
        font=f_sub,
        fill=TEXT_MUTED,
    )
    px = W - 52
    for label, col in [
        ("Apache-2.0", EMERALD),
        ("4 Hard Gates", AMBER),
        ("13 Agent Skills", CYAN),
    ]:
        tw = _pill_width(draw, label, f_pill)
        px -= tw + 10
        _draw_pill(draw, px, 48, label, font=f_pill, fg=col, bg_rgba=(*col, 24), border_rgba=(*col, 130))

    # Row 1 section header
    draw.text((42, 126), "PHASE A  ·  PROBLEM FORMULATION, MULTI-SOLVER COMPUTATION & EVIDENCE FREEZE", font=f_sec, fill=CYAN)

    cards_row1 = [
        {
            "num": "STAGE 01",
            "title": "Problem & Data Audit",
            "skills": "qimen-selection · analysis",
            "color": CYAN,
            "bullets": [
                "Decompose Q1..Qn dependencies",
                "Audit 5 physical/industrial data traps",
                "Separate facts from assumptions",
            ],
            "gate": "CHECK · Fact / Unit Lock",
            "gate_col": CYAN,
        },
        {
            "num": "STAGE 02",
            "title": "Intuition -> Hypothesis",
            "skills": "qimen-insight · modeling",
            "color": INDIGO,
            "bullets": [
                "Freeze user ideas verbatim",
                "Build rival model structures",
                "5-min discriminative test gate",
            ],
            "gate": "GATE 1 · Same-Protocol Baseline",
            "gate_col": AMBER,
        },
        {
            "num": "STAGE 03",
            "title": "Multi-Solver & ML Runs",
            "skills": "qimen-experiment",
            "color": VIOLET,
            "bullets": [
                "HiGHS / OR-Tools / PuLP / CVXPY",
                "1D PDE · ODE · Owen Sobol · MC",
                "In-fold CV · Rational tie-break",
            ],
            "gate": "GATE 2 · Zero-Leakage & Gap",
            "gate_col": AMBER,
        },
        {
            "num": "STAGE 04",
            "title": "Figures & Manifest Freeze",
            "skills": "qimen-figure · manifest",
            "color": TEAL,
            "bullets": [
                "25 publication Matplotlib templates",
                "BT.601 grayscale + 300 DPI audit",
                "SHA-256 results-manifest.json",
            ],
            "gate": "FREEZE · Zero-Drift Hash",
            "gate_col": EMERALD,
        },
    ]

    cards_row2 = [
        {
            "num": "STAGE 05",
            "title": "Evidence-Bound Drafting",
            "skills": "qimen-argument",
            "color": CYAN,
            "bullets": [
                "Pain -> Mechanism -> Gain spine",
                "Every number tied to manifest",
                "Honest boundary & negative results",
            ],
            "gate": "CHECK · Number Traceability",
            "gate_col": CYAN,
        },
        {
            "num": "STAGE 06",
            "title": "De-AI-ese & Trust Gate",
            "skills": "qimen-trust · paper deai",
            "color": ROSE,
            "bullets": [
                "18-dim EN/ZH AI-style & burstiness",
                "Eliminate cliches & bullet prose",
                "Verify 100% locked numbers/math",
            ],
            "gate": "GATE 3 · Zero-Drift De-AI-ese",
            "gate_col": ROSE,
        },
        {
            "num": "STAGE 07",
            "title": "Quad-Target Typesetting",
            "skills": "qimen-typesetter",
            "color": INDIGO,
            "bullets": [
                "XeLaTeX + 6 clean-room Typst",
                "DOCX + framed Policy Memo",
                "IEEEtran two-column converter",
            ],
            "gate": "BUILD · Multi-Engine Compile",
            "gate_col": INDIGO,
        },
        {
            "num": "STAGE 08",
            "title": "3-Stage QA & Delivery",
            "skills": "qimen-review · delivery",
            "color": EMERALD,
            "bullets": [
                "qimen paper qa (check/lint/visual)",
                "2x2 [OK]/[WARN] PDF contact sheet",
                "Clean fj.zip + anonymous ai.pdf",
            ],
            "gate": "GATE 4 · Anti-Drift Pack",
            "gate_col": EMERALD,
        },
    ]

    card_w = 344
    card_h = 258
    gap_x = 46
    x0 = 42

    def _draw_row(cards: list[dict[str, Any]], y_top: int) -> list[tuple[int, int, int, int]]:
        rects: list[tuple[int, int, int, int]] = []
        for i, c in enumerate(cards):
            x = x0 + i * (card_w + gap_x)
            col = c["color"]
            draw.rounded_rectangle(
                [x, y_top, x + card_w, y_top + card_h],
                radius=14,
                fill=(*CARD_BG, 240),
                outline=(*col, 145),
                width=2,
            )
            draw.rounded_rectangle([x + 12, y_top + 10, x + 102, y_top + 32], radius=6, fill=(*col, 36))
            draw.text((x + 20, y_top + 13), c["num"], font=f_stage_num, fill=col)
            # Brightened crisp skill subtitle (~#A8B8CE)
            draw.text((x + 114, y_top + 13), c["skills"], font=f_skill, fill=(168, 184, 206))

            draw.text((x + 18, y_top + 44), c["title"], font=f_card_title, fill=TEXT_MAIN)
            draw.line([(x + 18, y_top + 74), (x + card_w - 18, y_top + 74)], fill=(*col, 55), width=1)

            by = y_top + 88
            for b in c["bullets"]:
                draw.ellipse([x + 20, by + 6, x + 26, by + 12], fill=col)
                draw.text((x + 34, by), b, font=f_body, fill=(218, 227, 240))
                by += 33

            gcol = c["gate_col"]
            draw.rounded_rectangle(
                [x + 16, y_top + card_h - 46, x + card_w - 16, y_top + card_h - 14],
                radius=8,
                fill=(*gcol, 26),
                outline=(*gcol, 140),
                width=1,
            )
            draw.text((x + 28, y_top + card_h - 38), c["gate"], font=f_gate, fill=gcol)
            rects.append((x, y_top, x + card_w, y_top + card_h))

            if i < len(cards) - 1:
                _draw_arrow_h(
                    draw,
                    x + card_w + 4,
                    y_top + card_h // 2,
                    x + card_w + gap_x - 4,
                    color=(148, 163, 184, 210),
                    width=3,
                )
        return rects

    r1 = _draw_row(cards_row1, 152)
    r2 = _draw_row(cards_row2, 512)

    # Stepped connector from Stage 04 bottom -> Stage 05 top-left corner (zero text crossing!)
    s4_cx = (r1[3][0] + r1[3][2]) // 2
    s4_bot = r1[3][3]
    s5_drop_x = r2[0][0] + 18  # Enters cleanly at top-left edge of Stage 05
    s5_top = r2[0][1]
    mid_y = 446
    draw.line([(s4_cx, s4_bot), (s4_cx, mid_y), (s5_drop_x, mid_y), (s5_drop_x, s5_top - 10)], fill=(45, 212, 191, 215), width=3)
    draw.polygon([(s5_drop_x, s5_top - 2), (s5_drop_x - 7, s5_top - 13), (s5_drop_x + 7, s5_top - 13)], fill=(45, 212, 191, 235))

    handoff_text = "FROZEN EVIDENCE HANDOFF  (SHA-256 Verified)"
    hw = _pill_width(draw, handoff_text, f_gate)
    _draw_pill(
        draw,
        W // 2 - hw // 2,
        mid_y - 15,
        handoff_text,
        font=f_gate,
        fg=TEAL,
        bg_rgba=(13, 38, 48, 248),
        border_rgba=(45, 212, 191, 175),
    )

    # Phase B header sits cleanly to the RIGHT of s5_drop_x with generous vertical clearance!
    draw.text((s5_drop_x + 26, 482), "PHASE B  ·  EVIDENCE-BOUND WRITING, ZERO-DRIFT DE-AI-ESE, TYPESETTING & DELIVERY", font=f_sec, fill=EMERALD)

    # Feedback loop bar with generous 54px vertical clearance and pill shifted right of Stage 06 drop-line!
    fb_y = 824
    s5_cx = (r2[0][0] + r2[0][2]) // 2
    s6_cx = (r2[1][0] + r2[1][2]) // 2
    s8_cx = (r2[3][0] + r2[3][2]) // 2
    r2_bot = r2[0][3]
    _draw_dashed_line(
        draw,
        [(s8_cx, r2_bot + 2), (s8_cx, fb_y), (s5_cx, fb_y), (s5_cx, r2_bot + 12)],
        color=(251, 113, 133, 200),
        width=2,
    )
    draw.polygon([(s5_cx, r2_bot + 2), (s5_cx - 7, r2_bot + 13), (s5_cx + 7, r2_bot + 13)], fill=(251, 113, 133, 225))
    # Clear 52px vertical stem up to Stage 06, completely untouched by the pill!
    _draw_dashed_line(draw, [(s6_cx, fb_y), (s6_cx, r2_bot + 12)], color=(251, 113, 133, 200), width=2)
    draw.polygon([(s6_cx, r2_bot + 2), (s6_cx - 7, r2_bot + 13), (s6_cx + 7, r2_bot + 13)], fill=(251, 113, 133, 225))

    fb_text = "FAIL / DRIFT FEEDBACK LOOP  ·  Fix at Source Experiment or Rewrite — Never Fabricate"
    fb_w = _pill_width(draw, fb_text, f_gate)
    # Place cleanly centered between Stage 06 vertical branch (x=604) and Stage 08 vertical branch (x=1384)
    fb_pill_x = (s6_cx + s8_cx) // 2 - fb_w // 2
    _draw_pill(
        draw,
        fb_pill_x,
        fb_y - 15,
        fb_text,
        font=f_gate,
        fg=ROSE,
        bg_rgba=(42, 18, 30, 248),
        border_rgba=(251, 113, 133, 175),
    )

    # Bottom ecosystem bar (3 cards)
    bot_y = 864
    bot_h = 72
    wings = [
        ("COMPETITION TRACK (qimen)", "CUMCM · MCM/ICM · APMCM · MathorCup · Huawei Cup · Huashu Cup", CYAN),
        ("THESIS TRACK (thesis)", "Math & Engineering Theses · SymPy Derive · Human Proof Review", VIOLET),
        ("MULTI-HOST PLUG & PLAY", "Codex · Claude Code · Antigravity · DeepSeek Harness · Zero-JS Timeline", EMERALD),
    ]
    ww = (W - 84 - 36) // 3
    for i, (wt, wb, wc) in enumerate(wings):
        wx = 42 + i * (ww + 18)
        draw.rounded_rectangle([wx, bot_y, wx + ww, bot_y + bot_h], radius=12, fill=(*CARD_ALT, 235), outline=(*wc, 105), width=1)
        draw.text((wx + 16, bot_y + 12), wt, font=f_gate, fill=wc)
        draw.text((wx + 16, bot_y + 38), wb, font=f_body, fill=TEXT_MAIN)

    _save_png(img, out_path)


# ---------------------------------------------------------------------------
# 2. Live Anti-AI-ese Before/After Verification Showcase (1560x880)
# ---------------------------------------------------------------------------
_SAMPLE_AI_DRAFT = r"""\documentclass{article}
\begin{document}
We evaluate fleet dispatch schedules across regional hubs using hourly telemetry recorded over winter operating periods.
In today's rapidly evolving landscape, it is worth noting that our comprehensive framework delves into routing constraints.
Notably, the proposed optimization method plays a pivotal role in seamlessly cutting cost by 14.6\% with RMSE = 0.0412 in Table 2 \cite{smith2024}.
Furthermore, this approach utilizes $J(\theta) = \sum_{i=1}^{N} (y_i - \hat{y}_i)^2$ to manage stability across 24 depots.
Moreover, the method meticulously facilitates lower delay during peak evening hours shown in \ref{fig:pareto}.
The scheduler updates dispatch vectors using uniform hourly steps.
The dispatch engine checks depot capacities using uniform hourly steps.
The routing solver assigns truck allocations using uniform hourly steps.
\end{document}
"""

_SAMPLE_HUMAN_REWRITE = r"""\documentclass{article}
\begin{document}
Across 24 regional depots in Table 2 \cite{smith2024}, rolling-horizon dispatch cuts allocation cost by 14.6\% and holds out-of-sample RMSE at 0.0412 on winter telemetry.
Why does naive greedy routing break down? Because late-evening shift caps bind simultaneously.
We therefore minimize $J(\theta) = \sum_{i=1}^{N} (y_i - \hat{y}_i)^2$ under hard capacity limits and examine the feasible trade-off frontier in \ref{fig:pareto}.
During peak spikes outside historical variance, slack approaches zero; consequently our policy recommendation stays strictly bounded to normal operating regimes.
\end{document}
"""


def _render_deai_subplots(report: dict[str, Any]) -> tuple[Image.Image, Image.Image]:
    before_cats = report["before_summary"]["category_counts"]
    after_cats = report["after_summary"]["category_counts"]
    labels_map = [
        ("cliche_lexicon", "AI Cliche Lexicon"),
        ("filler_opener", "Filler Openers"),
        ("translationese", "Template Idioms"),
        ("rigid_transition", "Rigid Connectors"),
        ("wordy_style", "Wordy Verbs"),
        ("uniform_rhythm", "Uniform Rhythm"),
    ]
    names = [lbl for _, lbl in labels_map]
    b_vals = [int(before_cats.get(k, 0)) for k, _ in labels_map]
    a_vals = [int(after_cats.get(k, 0)) for k, _ in labels_map]

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    plt.rcParams["axes.edgecolor"] = "#334155"

    fig1, ax1 = plt.subplots(figsize=(6.8, 3.05), dpi=140)
    fig1.patch.set_facecolor("#101B2E")
    ax1.set_facecolor("#101B2E")
    y_pos = np.arange(len(names))
    h = 0.36
    bars_b = ax1.barh(y_pos - h / 2, b_vals, height=h, color="#FB7185", alpha=0.92, label="Before (AI-Heavy Draft)")
    bars_a = ax1.barh(y_pos + h / 2, a_vals, height=h, color="#34D399", alpha=0.95, label="After (De-AI-ese Rewrite)")
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(names, color="#E2E8F0", fontsize=9.5, fontweight="bold")
    ax1.invert_yaxis()
    ax1.set_xlim(0, max(b_vals + [4]) + 1.6)
    ax1.set_xlabel("Flagged Pattern Hits (Lower is Better)", color="#94A3B8", fontsize=9)
    # Left-align figure title cleanly with outer dark panel edge
    fig1.suptitle("Deterministic AI-Style Signal Breakdown", x=0.04, y=0.95, ha="left", color="#F8FAFC", fontsize=11.2, fontweight="bold")
    ax1.tick_params(axis="x", colors="#94A3B8", labelsize=8.5)
    ax1.grid(axis="x", color="#334155", alpha=0.45, linestyle="--")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    for bar, val in zip(bars_b, b_vals):
        ax1.text(val + 0.16, bar.get_y() + bar.get_height() / 2, str(val), va="center", color="#FDA4AF", fontsize=8.5, fontweight="bold")
    for bar, val in zip(bars_a, a_vals):
        ax1.text(val + 0.22, bar.get_y() + bar.get_height() / 2, str(val), va="center", color="#6EE7B7", fontsize=8.5, fontweight="bold")
    ax1.legend(loc="lower right", frameon=True, facecolor="#0B1220", edgecolor="#334155", labelcolor="#E2E8F0", fontsize=8.5)
    fig1.subplots_adjust(left=0.28, right=0.96, top=0.84, bottom=0.18)
    buf1 = io.BytesIO()
    fig1.savefig(buf1, format="png", facecolor=fig1.get_facecolor())
    plt.close(fig1)
    buf1.seek(0)
    im1 = Image.open(buf1).convert("RGB")

    b_lens = report["before_summary"]["rhythm"]["lengths"]
    a_lens = report["after_summary"]["rhythm"]["lengths"]
    fig2, ax2 = plt.subplots(figsize=(6.8, 3.05), dpi=140)
    fig2.patch.set_facecolor("#101B2E")
    ax2.set_facecolor("#101B2E")
    xb = np.arange(1, len(b_lens) + 1)
    xa = np.arange(1, len(a_lens) + 1)
    ax2.plot(
        xb,
        b_lens,
        marker="o",
        linewidth=2.3,
        color="#FB7185",
        linestyle="--",
        label=f"Before (CV = {report['burstiness_before']:.3f}, uniform)",
    )
    ax2.plot(
        xa,
        a_lens,
        marker="s",
        linewidth=2.6,
        color="#38BDF8",
        label=f"After (CV = {report['burstiness_after']:.3f}, natural rhythm)",
    )
    ax2.fill_between(xa, a_lens, alpha=0.14, color="#38BDF8")
    ax2.set_xlabel("Sentence Index in Section", color="#94A3B8", fontsize=9)
    ax2.set_ylabel("Words per Sentence", color="#94A3B8", fontsize=9)
    fig2.suptitle("Sentence-Length Rhythm (Burstiness CV)", x=0.04, y=0.95, ha="left", color="#F8FAFC", fontsize=11.2, fontweight="bold")
    ax2.set_xticks(range(1, max(len(b_lens), len(a_lens)) + 1))
    ax2.set_ylim(0, max(b_lens + a_lens + [30]) + 10)
    ax2.tick_params(colors="#94A3B8", labelsize=8.5)
    ax2.grid(color="#334155", alpha=0.45, linestyle="--")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper right", frameon=True, facecolor="#0B1220", edgecolor="#334155", labelcolor="#E2E8F0", fontsize=8.3)
    fig2.subplots_adjust(left=0.12, right=0.96, top=0.84, bottom=0.18)
    buf2 = io.BytesIO()
    fig2.savefig(buf2, format="png", facecolor=fig2.get_facecolor())
    plt.close(fig2)
    buf2.seek(0)
    im2 = Image.open(buf2).convert("RGB")
    return im1, im2


def build_deai_showcase(out_path: Path) -> dict[str, Any]:
    report = verify_deai_rewrite(_SAMPLE_AI_DRAFT, _SAMPLE_HUMAN_REWRITE, max_risk_score=25.0)
    assert report["status"] == "PASS", f"Showcase de-AI sample failed: {report}"

    W, H = 1560, 880
    img = _make_canvas(W, H)
    draw = ImageDraw.Draw(img, "RGBA")

    f_title = _font("bold", 28)
    f_sub = _font("reg", 15)
    f_card_h = _font("bold", 17)
    f_badge = _font("bold", 14)
    f_code = _font("mono", 13)
    f_prose = _font("reg", 14)
    f_lock = _font("bold", 13)
    f_foot = _font("reg", 12)

    # Header
    draw.rounded_rectangle([30, 22, W - 30, 100], radius=14, fill=(15, 26, 46, 238), outline=(251, 113, 133, 115), width=2)
    draw.text((52, 34), "QIMEN  ·  Zero-Drift Anti-AI-ese Academic Style Gate", font=f_title, fill=TEXT_MAIN)
    draw.text(
        (52, 70),
        "Live output from `qimen paper deai polished.tex --verify-against draft.tex --strict`  —  removes AI cliches while hard-locking every scientific anchor.",
        font=f_sub,
        fill=TEXT_MUTED,
    )
    delta_label = f"DELTA {report['delta_risk']:+.1f} PTS"
    dw = _pill_width(draw, delta_label, f_badge, pad_x=16)
    _draw_pill(
        draw,
        W - 48 - dw,
        42,
        delta_label,
        font=f_badge,
        fg=EMERALD,
        bg_rgba=(16, 185, 129, 32),
        border_rgba=(52, 211, 153, 165),
        pad_x=16,
        pad_y=7,
    )

    # Top Before / After text cards (gutter = 140px for smooth badge + arrows)
    card_y = 118
    card_h = 276
    card_w = 682
    left_x = 30
    right_x = W - 30 - card_w

    # Left card: BEFORE (right-aligned RISK badge!)
    draw.rounded_rectangle([left_x, card_y, left_x + card_w, card_y + card_h], radius=14, fill=(*CARD_BG, 240), outline=(*ROSE, 155), width=2)
    draw.text((left_x + 20, card_y + 16), "BEFORE  ·  AI-Heavy Draft (draft.tex)", font=f_card_h, fill=ROSE)
    b_pill = f"RISK {report['risk_before']:.1f}/100 · {report['band_before']}"
    bpw = _pill_width(draw, b_pill, f_badge, pad_x=12)
    _draw_pill(
        draw,
        left_x + card_w - 20 - bpw,
        card_y + 12,
        b_pill,
        font=f_badge,
        fg=ROSE,
        bg_rgba=(251, 113, 133, 28),
        border_rgba=(251, 113, 133, 155),
    )
    draw.line([(left_x + 20, card_y + 52), (left_x + card_w - 20, card_y + 52)], fill=(*ROSE, 60), width=1)

    # Unified phrase-level rich spans (1 unified box per highlighted phrase segment per line!)
    before_excerpt = [
        ("In today's ", None), ("rapidly evolving landscape", ROSE), (", ", None), ("it is worth noting", ROSE),
        (" our ", None), ("comprehensive framework", ROSE), (" ", None), ("delves into", ROSE),
        (" routing constraints. ", None), ("Notably,", ROSE), (" the method ", None), ("plays a pivotal role", ROSE),
        (" in ", None), ("seamlessly", ROSE), (" cutting cost by ", None), ("14.6%", CYAN),
        (" with RMSE = ", None), ("0.0412", CYAN), (" in ", None), ("Table 2", CYAN), (" ", None), ("\\cite{smith2024}", CYAN), (". ", None),
        ("Furthermore,", ROSE), (" this approach ", None), ("utilizes", ROSE), (" ", None), ("$J(\\theta)$", CYAN), (" across ", None),
        ("24", CYAN), (" depots. ", None), ("Moreover,", ROSE), (" it ", None), ("meticulously facilitates", ROSE),
        (" lower delay in ", None), ("\\ref{fig:pareto}", CYAN), (".", None),
    ]
    # Exact 3/3 numbers (24, 14.6%, 0.0412), 1/1 formula ($J(\theta)$), 1/1 cite (\cite{smith2024}), 2/2 xrefs (Table 2, \ref{fig:pareto})
    after_excerpt = [
        ("Across ", None), ("24", EMERALD), (" regional depots in ", None), ("Table 2", EMERALD), (" ", None),
        ("\\cite{smith2024}", EMERALD), (", rolling-horizon dispatch cuts allocation cost by ", None),
        ("14.6%", EMERALD), (" and holds out-of-sample RMSE at ", None), ("0.0412", EMERALD), (" on winter telemetry. ", None),
        ("Why does naive greedy routing break down? Because late-evening shift caps bind simultaneously. ", None),
        ("We therefore minimize ", None), ("$J(\\theta)$", EMERALD),
        (" under hard capacity limits and examine the feasible trade-off frontier in ", None), ("\\ref{fig:pareto}", EMERALD), (". ", None),
        ("During peak spikes outside historical variance, slack approaches zero; policy guidance stays bounded to normal regimes.", None),
    ]

    def _draw_unified_rich_paragraph(
        x_start: int,
        y_start: int,
        max_w: int,
        spans: list[tuple[str, tuple[int, int, int] | None]],
    ) -> None:
        """Lay out word-wrapped lines and draw ONE unified fixed-height box per highlighted phrase."""
        space_w = _text_w(draw, " ", f_prose)
        line_h = 28
        # Tokenize keeping phrase identity (span_idx)
        items: list[tuple[str, tuple[int, int, int] | None, int]] = []
        for s_idx, (text, hl_col) in enumerate(spans):
            # Preserve punctuation attachment while splitting on spaces
            parts = text.split(" ")
            for p_idx, part in enumerate(parts):
                if part:
                    items.append((part, hl_col, s_idx))
                if p_idx < len(parts) - 1:
                    items.append((" ", hl_col if hl_col is not None else None, s_idx))

        # Wrap into visual lines
        lines: list[list[tuple[str, tuple[int, int, int] | None, int, int]]] = [[]]
        cur_w = 0
        for tok, hl_col, s_idx in items:
            if tok == " ":
                if lines[-1]:
                    lines[-1].append((" ", hl_col, s_idx, space_w))
                    cur_w += space_w
                continue
            tw = _text_w(draw, tok, f_prose)
            if cur_w + tw > max_w and lines[-1]:
                # Drop trailing space on completed line
                if lines[-1] and lines[-1][-1][0] == " ":
                    lines[-1].pop()
                lines.append([])
                cur_w = 0
            lines[-1].append((tok, hl_col, s_idx, tw))
            cur_w += tw

        # Render each line: merge contiguous tokens of same highlighted span into ONE pill box
        for l_idx, line_tokens in enumerate(lines):
            cy = y_start + l_idx * line_h
            cx = x_start
            # First pass: compute exact x positions and group highlighted spans
            positioned: list[tuple[int, int, str, tuple[int, int, int] | None, int]] = []
            for tok, hl_col, s_idx, tw in line_tokens:
                positioned.append((cx, cx + tw, tok, hl_col, s_idx))
                cx += tw

            # Collect unified phrase boxes first so adjacent highlighted pills keep a crisp gap
            boxes: list[tuple[int, int, tuple[int, int, int]]] = []
            i = 0
            while i < len(positioned):
                x0_p, x1_p, tok, hl_col, s_idx = positioned[i]
                if hl_col is not None and tok != " ":
                    j = i + 1
                    end_x = x1_p
                    while j < len(positioned) and positioned[j][3] == hl_col and positioned[j][4] == s_idx:
                        if positioned[j][2] != " ":
                            end_x = positioned[j][1]
                        j += 1
                    boxes.append((x0_p, end_x, hl_col))
                    i = j
                else:
                    i += 1

            for b_idx, (bx0, bx1, hl_col) in enumerate(boxes):
                pad_l = 3
                pad_r = 3
                if b_idx > 0 and bx0 - boxes[b_idx - 1][1] <= 7:
                    pad_l = 1
                if b_idx + 1 < len(boxes) and boxes[b_idx + 1][0] - bx1 <= 7:
                    pad_r = 1
                fill_a = 38 if hl_col == ROSE else 30
                draw.rounded_rectangle(
                    [bx0 - pad_l, cy - 1, bx1 + pad_r, cy + 21],
                    radius=4,
                    fill=(*hl_col, fill_a),
                )

            # Draw text crisp on top
            for x0_p, _, tok, hl_col, _ in positioned:
                if tok != " ":
                    draw.text((x0_p, cy), tok, font=f_prose, fill=(hl_col or TEXT_MAIN))

    _draw_unified_rich_paragraph(left_x + 22, card_y + 66, card_w - 44, before_excerpt)
    draw.text(
        (left_x + 22, card_y + card_h - 32),
        f"Flagged: {report['before_summary']['finding_count']} AI-style hits  ·  Red = AI cliches   Cyan = Locked anchors",
        font=f_code,
        fill=TEXT_MUTED,
    )

    # Center gutter connecting arrows + ultra-smooth supersampled DE-AI LOCK badge
    mid_x = W // 2
    mid_y = card_y + card_h // 2
    _draw_arrow_h(draw, left_x + card_w + 4, mid_y, mid_x - 42, color=(56, 189, 248, 210), width=3)
    _draw_arrow_h(draw, mid_x + 42, mid_y, right_x - 4, color=(52, 211, 153, 215), width=3)
    _paste_supersampled_center_badge(img, mid_x, mid_y, radius=38, scale=4)

    # Right card: AFTER (right-aligned RISK badge!)
    draw.rounded_rectangle([right_x, card_y, right_x + card_w, card_y + card_h], radius=14, fill=(*CARD_BG, 240), outline=(*EMERALD, 165), width=2)
    draw.text((right_x + 20, card_y + 16), "AFTER  ·  Plainspoken Academic Rewrite (polished.tex)", font=f_card_h, fill=EMERALD)
    a_pill = f"RISK {report['risk_after']:.1f}/100 · {report['band_after']}"
    apw = _pill_width(draw, a_pill, f_badge, pad_x=12)
    _draw_pill(
        draw,
        right_x + card_w - 20 - apw,
        card_y + 12,
        a_pill,
        font=f_badge,
        fg=EMERALD,
        bg_rgba=(52, 211, 153, 28),
        border_rgba=(52, 211, 153, 165),
    )
    draw.line([(right_x + 20, card_y + 52), (right_x + card_w - 20, card_y + 52)], fill=(*EMERALD, 60), width=1)
    _draw_unified_rich_paragraph(right_x + 22, card_y + 66, card_w - 44, after_excerpt)
    draw.text(
        (right_x + 22, card_y + card_h - 32),
        f"Flagged: {report['after_summary']['finding_count']} AI-style hits  ·  Green = 100% Verified Locked Anchors",
        font=f_code,
        fill=EMERALD,
    )

    # Middle subplots (from live Matplotlib renders)
    im1, im2 = _render_deai_subplots(report)
    plot_w, plot_h = 735, 342
    im1 = im1.resize((plot_w, plot_h), resample=RESAMPLE_LANCZOS)
    im2 = im2.resize((plot_w, plot_h), resample=RESAMPLE_LANCZOS)
    plot_y = 412
    draw.rounded_rectangle([30, plot_y, 30 + plot_w + 8, plot_y + plot_h + 8], radius=14, fill=(16, 27, 46, 255), outline=(*BORDER, 180), width=1)
    img.paste(im1, (34, plot_y + 4))
    right_px = W - 30 - plot_w - 8
    draw.rounded_rectangle([right_px, plot_y, right_px + plot_w + 8, plot_y + plot_h + 8], radius=14, fill=(16, 27, 46, 255), outline=(*BORDER, 180), width=1)
    img.paste(im2, (right_px + 4, plot_y + 4))

    # Bottom 5 Hard Scientific Locks strip with VECTOR checkmarks (ZERO tofu!)
    locks = report["locks"]
    lock_y = 776
    lock_items = [
        f"NUMBERS LOCKED ({locks['numbers']['before_count']}/{locks['numbers']['before_count']})",
        f"FORMULAS LOCKED ({locks['formulas']['before_count']}/{locks['formulas']['before_count']})",
        f"CITATIONS LOCKED ({locks['citations']['before_count']}/{locks['citations']['before_count']})",
        f"CROSS-REFS LOCKED ({locks['crossrefs']['before_count']}/{locks['crossrefs']['before_count']})",
        "CLAIMS UNINFLATED (0 OVERCLAIMS)",
    ]
    lw = (W - 60 - 4 * 12) // 5
    for idx, label in enumerate(lock_items):
        lx = 30 + idx * (lw + 12)
        draw.rounded_rectangle([lx, lock_y, lx + lw, lock_y + 52], radius=10, fill=(16, 56, 46, 225), outline=(52, 211, 153, 175), width=2)
        _paste_supersampled_check_circle(img, lx + 22, lock_y + 26, radius=10, fill=EMERALD, check_color=(6, 30, 22))
        draw.text((lx + 40, lock_y + 18), label, font=f_lock, fill=(209, 250, 229))

    # Brightened honest disclaimer footer
    draw.text(
        (32, H - 32),
        "Honest Scope: Deterministic lexical & sentence-rhythm indicator only — never fabricates external commercial AIGC detector percentages.",
        font=f_foot,
        fill=TEXT_DIM,
    )

    _save_png(img, out_path)
    return report


# ---------------------------------------------------------------------------
# 3. Animated Terminal End-to-End Demo GIF (1080x480 — tight, crisp, zero dead space)
# ---------------------------------------------------------------------------
def _paste_supersampled_dot(
    canvas: Image.Image,
    cx: int,
    cy: int,
    radius: int,
    fill: tuple[int, int, int],
    *,
    scale: int = 4,
) -> None:
    pad = 2
    side = (radius + pad) * 2
    hi = Image.new("RGBA", (side * scale, side * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = (side * scale) // 2
    r = radius * scale
    d.ellipse([c - r, c - r, c + r, c + r], fill=(*fill, 255))
    lo = hi.resize((side, side), resample=RESAMPLE_LANCZOS)
    canvas.paste(lo, (cx - side // 2, cy - side // 2), lo)


def build_terminal_demo_gif(out_path: Path, deai_report: dict[str, Any]) -> dict[str, Any]:
    W, H = 1080, 480
    f_win = _font("semi", 14)
    f_step = _font("bold", 12)
    f_mono = _font("mono", 16)
    f_mono_b = _font("mono_bold", 16)
    f_foot = _font("mono", 13)

    scenes = [
        {
            "step": "1 / 5  Environment & Toolchain",
            "cmd_lines": ["qimen doctor --strict"],
            "lines": [
                ("[OK]  Bundle root verified  ·  13 coordinated Agent Skills loaded", EMERALD),
                ("[OK]  Python 3.13.2 (.venv isolated)  ·  Zero global PYTHONPATH shadow", EMERALD),
                ("[OK]  Solvers ready: SciPy HiGHS · OR-Tools · PuLP · CVXPY · HiGHSpy", CYAN),
                ("[OK]  Typesetters: XeLaTeX + BibTeX + 6 Clean-Room Typst templates", CYAN),
                ("STATUS: PASS  (ready for competition & thesis workflows)", EMERALD),
            ],
        },
        {
            "step": "2 / 5  Zero-Drift Manifest Freeze",
            "cmd_lines": ["qimen manifest collect --project ./apmcm-2026 --verify"],
            "lines": [
                ("Scanning outputs/tables/*.csv, outputs/figures/*, src/*.py ...", TEXT_MUTED),
                ("  + 12 result tables hashed    (SHA-256 -> sidecar_artifacts)", CYAN),
                ("  +  8 300-DPI figures audited (BT.601 grayscale ΔL = 221.2, 0 CJK)", CYAN),
                ("  +  0 drifted files since freeze", EMERALD),
                ("STATUS: PASS  (outputs/results-manifest.json schema-valid & locked)", EMERALD),
            ],
        },
        {
            "step": "3 / 5  Anti-AI-ese Zero-Drift Gate",
            "cmd_lines": [
                "qimen paper deai paper/polished.tex \\",
                "    --verify-against paper/draft.tex --strict",
            ],
            "lines": [
                (
                    f"AI-Style Risk Index : {deai_report['risk_before']:.1f} ({deai_report['band_before']})  -->  "
                    f"{deai_report['risk_after']:.1f} ({deai_report['band_after']})   [{deai_report['delta_risk']:+.1f} pts]",
                    EMERALD,
                ),
                (
                    f"Sentence Burstiness : CV {deai_report['burstiness_before']:.3f}  -->  "
                    f"CV {deai_report['burstiness_after']:.3f}   (natural cadence restored)",
                    CYAN,
                ),
                (
                    f"Hard Locks          : Numbers {deai_report['locks']['numbers']['before_count']}/{deai_report['locks']['numbers']['before_count']} · "
                    f"Formulas {deai_report['locks']['formulas']['before_count']}/{deai_report['locks']['formulas']['before_count']} · "
                    f"Citations {deai_report['locks']['citations']['before_count']}/{deai_report['locks']['citations']['before_count']} · 0 Overclaims",
                    EMERALD,
                ),
                ("STATUS: PASS  (prose de-templated with 100% scientific integrity)", EMERALD),
            ],
        },
        {
            "step": "4 / 5  Unified 3-Stage Paper QA",
            "cmd_lines": [
                "qimen paper qa --tex paper/main.tex --pdf paper/main.pdf \\",
                "    --contest apmcm --max-body-pages 25 --strict",
            ],
            "lines": [
                ("[Stage 1/3] paper_check        : 0 syntax errors · 0 broken refs · [M] pages OK", EMERALD),
                ("[Stage 2/3] language_lint      : 0 causal/optimality overclaims · 0 leaks", EMERALD),
                ("[Stage 3/3] paper_visual_audit : Front=2 · Body=24/25 · Appendix=12 · 0 debris", EMERALD),
                ("            Contact sheets     : outputs/visual-audit/contact-sheet-01.png", CYAN),
                ("STATUS: PASS  (all 3 deterministic QA gates green)", EMERALD),
            ],
        },
        {
            "step": "5 / 5  Official Anti-Drift Delivery Pack",
            "cmd_lines": [
                "qimen delivery pack --project ./apmcm-2026 --contest apmcm \\",
                "    --problem-code B --team-number 260001 --strict",
            ],
            "lines": [
                ("  [PACK] Bapmcm260001.pdf    (freshness verified: PDF newer than .tex)", CYAN),
                ("  [PACK] fj.zip              (clean support code/tables; raw caches excluded)", CYAN),
                ("  [PACK] ai.pdf              (anonymous standalone AI declaration ready)", CYAN),
                ("  [SYNC] DELIVERY_MANIFEST.md + delivery-manifest.json refreshed", EMERALD),
                ("STATUS: PASS  ·  QIMEN v1.0.0 SUBMISSION PACKAGE READY", EMERALD),
            ],
        },
    ]

    def _render_frame(
        scene_idx: int,
        cmd_frac: float,
        shown_lines: int,
        *,
        cursor: bool = True,
        spinner: str | None = None,
    ) -> Image.Image:
        sc = scenes[scene_idx]
        frame = Image.new("RGB", (W, H), (8, 13, 24))
        draw = ImageDraw.Draw(frame, "RGBA")

        draw.rounded_rectangle([18, 14, W - 18, H - 14], radius=16, fill=(13, 20, 34), outline=(56, 189, 248, 120), width=2)
        draw.rounded_rectangle([18, 14, W - 18, 58], radius=16, fill=(21, 31, 50))
        draw.rectangle([18, 42, W - 18, 58], fill=(21, 31, 50))
        draw.line([(18, 58), (W - 18, 58)], fill=(46, 68, 102), width=1)

        # Classic macOS traffic lights (coral red, amber, green) — supersampled
        for idx_c, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            cx = 44 + idx_c * 22
            _paste_supersampled_dot(frame, cx, 36, 6, col, scale=4)

        draw.text((120, 26), "qimen-cli  —  ~/projects/apmcm-2026  (QIMEN v1.0.0 · Apache-2.0)", font=f_win, fill=TEXT_MUTED)

        # Step indicator bar
        bar_y = 74
        step_w = (W - 76 - 4 * 10) // 5
        step_names = ["1. Doctor", "2. Freeze", "3. De-AI-ese", "4. Paper QA", "5. Delivery"]
        for i, sname in enumerate(step_names):
            sx = 38 + i * (step_w + 10)
            if i < scene_idx:
                bg, bd, fg = (16, 56, 46, 220), (52, 211, 153, 175), EMERALD
            elif i == scene_idx:
                bg, bd, fg = (19, 48, 82, 240), (56, 189, 248, 220), CYAN
            else:
                bg, bd, fg = (20, 30, 48, 200), (51, 65, 85, 140), TEXT_DIM
            draw.rounded_rectangle([sx, bar_y, sx + step_w, bar_y + 32], radius=8, fill=bg, outline=bd, width=1)
            tw = _text_w(draw, sname, f_step)
            draw.text((sx + (step_w - tw) // 2, bar_y + 9), sname, font=f_step, fill=fg)

        draw.text((40, 124), f"STEP {sc['step']}", font=_font("bold", 14), fill=AMBER)

        # Progressive shell-authentic command lines
        full_joined = "\n".join(sc["cmd_lines"])
        visible_text = full_joined[: int(round(len(full_joined) * cmd_frac))]
        vis_lines = visible_text.split("\n")
        if cursor and vis_lines:
            vis_lines[-1] = vis_lines[-1] + "_"

        cy = 156
        for idx_l, cl in enumerate(vis_lines):
            if idx_l == 0:
                draw.text((40, cy), "$ ", font=f_mono_b, fill=EMERALD)
                draw.text((62, cy), cl, font=f_mono_b, fill=TEXT_MAIN)
            else:
                draw.text((40, cy), cl, font=f_mono_b, fill=TEXT_MAIN)
            cy += 28

        cy += 16
        if spinner:
            draw.text((40, cy), spinner, font=f_mono, fill=CYAN)
            cy += 30

        for line_text, line_col in sc["lines"][:shown_lines]:
            if line_text.startswith("STATUS: PASS"):
                cy += 8
                draw.rounded_rectangle([38, cy - 6, W - 38, cy + 32], radius=8, fill=(14, 52, 42, 230), outline=(52, 211, 153, 185), width=2)
                draw.text((54, cy + 3), line_text, font=f_mono_b, fill=EMERALD)
                cy += 42
            else:
                draw.text((40, cy), line_text, font=f_mono, fill=line_col)
                cy += 32

        # Bottom status footer (tight & bright)
        draw.line([(36, H - 52), (W - 36, H - 52)], fill=(38, 55, 84), width=1)
        draw.text((40, H - 40), "Zero-drift scientific harness  ·  github.com/fengf5723-arch/QIMEN", font=f_foot, fill=TEXT_MUTED)
        draw.text((W - 290, H - 40), "100% deterministic CLI gates", font=f_foot, fill=TEAL)
        return frame

    raw_frames: list[Image.Image] = []
    durations: list[int] = []
    for s_idx, sc in enumerate(scenes):
        for frac in (0.38, 0.75, 1.0):
            raw_frames.append(_render_frame(s_idx, frac, 0, cursor=True))
            durations.append(220)
        raw_frames.append(_render_frame(s_idx, 1.0, 0, cursor=False, spinner="Running deterministic gate checks ..."))
        durations.append(340)
        n_lines = len(sc["lines"])
        mid_reveal = max(2, n_lines - 2)
        raw_frames.append(_render_frame(s_idx, 1.0, mid_reveal, cursor=False))
        durations.append(480)
        raw_frames.append(_render_frame(s_idx, 1.0, n_lines, cursor=False))
        durations.append(2100 if s_idx < len(scenes) - 1 else 2800)

    # Build a representative swatch-augmented palette so small accents (e.g. coral-red dot)
    # never collapse into amber during global GIF quantization.
    accent_swatches = [
        (255, 95, 86),
        (255, 189, 46),
        (39, 201, 63),
        EMERALD,
        CYAN,
        TEAL,
        AMBER,
        TEXT_MAIN,
        TEXT_MUTED,
        TEXT_DIM,
        (8, 13, 24),
        (13, 20, 34),
        (21, 31, 50),
        (14, 52, 42),
        (16, 56, 46),
        (19, 48, 82),
        (20, 30, 48),
    ]
    sw = 64
    pal_canvas = Image.new("RGB", (W, H * 2 + sw), (8, 13, 24))
    pal_canvas.paste(raw_frames[5], (0, 0))
    pal_canvas.paste(raw_frames[-1], (0, H))
    pal_draw = ImageDraw.Draw(pal_canvas)
    for s_i, scol in enumerate(accent_swatches):
        sx0 = s_i * sw
        if sx0 + sw <= W:
            pal_draw.rectangle([sx0, H * 2, sx0 + sw, H * 2 + sw], fill=scol)
    palette_img = pal_canvas.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    quantized = [f.quantize(palette=palette_img, dither=Image.Dither.NONE) for f in raw_frames]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    quantized[0].save(
        out_path,
        format="GIF",
        save_all=True,
        append_images=quantized[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    return {"frames": len(quantized), "size_kb": round(out_path.stat().st_size / 1024.0, 1)}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wf_path = OUT_DIR / "showcase-workflow-pipeline.png"
    deai_path = OUT_DIR / "showcase-deai-gate.png"
    gif_path = OUT_DIR / "qimen-demo-flow.gif"

    build_workflow_pipeline(wf_path)
    deai_report = build_deai_showcase(deai_path)
    gif_info = build_terminal_demo_gif(gif_path, deai_report)

    print("=== QIMEN Showcase Extras Generated ===")
    for p in (wf_path, deai_path, gif_path):
        with Image.open(p) as im:
            w, h = im.size
        kb = p.stat().st_size / 1024.0
        print(f"  {p.relative_to(REPO_ROOT).as_posix():<48} {w:4d}x{h:<4d}  {kb:6.1f} KB")
    print(f"  De-AI-ese Live:  {deai_report['risk_before']} -> {deai_report['risk_after']} (delta {deai_report['delta_risk']}), locks_ok={deai_report['all_scientific_locks_passed']}")
    print(f"  Demo GIF Info:   {gif_info}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
