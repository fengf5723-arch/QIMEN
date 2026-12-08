"""Unit tests for QIMEN clean-room Typst backend and 6 contest templates."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from cumcm_lab.paper_agent._typeset_typst import (
    CONTEST_TEMPLATE_IDS,
    KEYWORDS_TODO_PLACEHOLDER,
    TYPST_INSTALL_HINT,
    compile_typst_project,
    convert_latex_math_block,
    discover_typst,
    export_markdown_to_typst,
    latex_math_to_typst,
    markdown_to_typst,
    resolve_typst_contest_id,
)
from cumcm_lab.runtime.resources import locate_bundle_root


_COMPETITION_MATH_SAMPLES: list[tuple[str, str]] = [
    ("ij_subscripts", r"x_{ij} = a_{ik} b_{kj}"),
    ("ss_res", r"SS_{res} = \sum_{i=1}^{n} (y_i - \hat{y}_i)^2"),
    ("integral_dt", r"\int_0^T \frac{\partial T}{\partial t}\,dt"),
    ("aligned_linear", r"\begin{aligned} y &= ax+b \\ z &= cx+d \end{aligned}"),
    ("rmse", r"\mathrm{RMSE} = \sqrt{\frac{1}{n}\sum_{i=1}^{n}(y_i - \hat{y}_i)^2}"),
    ("operatorname_star", r"\operatorname*{argmax}_{x \in \mathcal{X}} f(x)"),
    ("operatorname_plain", r"\operatorname{diag}(\lambda_1, \dots, \lambda_n)"),
    ("heat_pde", r"\frac{\partial u}{\partial t} = \alpha \nabla^2 u"),
    ("slant_eps", r"x \leqslant y \geqslant z, \quad \epsilon \neq \varepsilon"),
    ("ll_gg_setminus", r"a \ll b \gg c, \quad A \setminus B"),
    ("cdots_dots", r"a_1 + \cdots + a_n \approx \dots"),
    ("section_dollar", r"\text{See } \S 2.1, \quad \textbf{Cost} = \$100"),
    ("label_eq", r"E = mc^2 \label{eq:einstein}"),
    ("tag_nonumber", r"a^2 + b^2 = c^2 \tag{3.1} \nonumber"),
    ("nested_frac", r"\frac{\frac{a}{b}}{\frac{c}{d}} + \frac{1}{1 + e^{-x}}"),
    ("left_right_delims", r"\left(\frac{a}{b}\right)^2 + \left[0, 1\right)"),
    ("cases_with_comma", r"f(x) = \begin{cases} ax+b & i, j > 0 \\ 0 & \text{otherwise} \end{cases}"),
    ("pmatrix", r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}"),
    ("bmatrix", r"\begin{bmatrix} x_{11} & x_{12} \\ x_{21} & x_{22} \end{bmatrix}"),
    ("Vmatrix", r"\begin{Vmatrix} u_1 & u_2 \\ v_1 & v_2 \end{Vmatrix}"),
    ("set_relations", r"A \cap B \cup C \subset D \subseteq E, \quad x \in A, \quad y \notin B"),
    ("binary_ops", r"x \times y \cdot z \pm \infty \mp \nabla f"),
    ("escaped_chars", r"50\% \ \& \ \#1 \ a\_b \ \$100"),
    ("math_fonts", r"\mathbb{R}^{n \times m}, \quad \mathcal{O}(n \log n), \quad \mathfrak{g}"),
    ("binomial", r"\binom{n}{k} p^k (1-p)^{n-k}"),
    ("underbrace", r"\underbrace{a + b + \cdots + z}_{26 \text{ terms}}"),
    ("overset_underset", r"\overset{\text{def}}{=} \underset{i}{\min} x_i"),
    ("accents", r"\hat{x} + \bar{y} + \tilde{z} + \vec{v} + \dot{q} + \ddot{q}"),
    ("roots_floor_ceil", r"\sqrt[3]{x^2 + y^2} + \lfloor x \rfloor + \lceil y \rceil"),
    ("left_brace_aligned", r"\left\{ \begin{aligned} x + y &= 1 \\[4pt] x - y &= 0 \end{aligned} \right."),
    ("unknown_cmd", r"\foo + \unknowncmd{z} + \mathrm{MAE}"),
    ("cjk_in_math", r"总成本 = \sum_{i=1}^{n} c_i x_i"),
    ("transpose_deg", r"A^\top B + A^\dagger C + 45^\circ"),
    ("text_escapes", r"\text{10\% of } \$200 \text{ \& } a\_b"),
    # --- Polish & adversarial formulas (total 76 verified on Typst 0.13.7 & 0.15.2) ---
    ("langle_rangle_basic", r"\langle x, y \rangle = \sum_{i=1}^n x_i y_i"),
    ("langle_rangle_scaled", r"\left\langle \frac{a}{b}, c \right\rangle + \langle x \rangle_i^2"),
    ("braket_full", r"\langle \psi \mid \hat{H} \mid \phi \rangle"),
    ("braket_unpaired_left", r"\langle \psi |"),
    ("braket_unpaired_right", r"| \phi \rangle"),
    ("env_equation", r"\begin{equation} E = mc^2 \label{eq:e1} \end{equation}"),
    ("env_equation_star", r"\begin{equation*} a^2 + b^2 = c^2 \end{equation*}"),
    ("env_gather", r"\begin{gather} x + y = 1 \\ x - y = 0 \end{gather}"),
    ("env_gather_star_trailing", r"\begin{gather*} \alpha + \beta = 1 \\ \gamma = 2 \\ \end{gather*}"),
    ("env_multline", r"\begin{multline} a + b + c \\ + d + e = f \end{multline}"),
    ("env_multline_star", r"\begin{multline*} x_1 + x_2 + x_3 \\ + x_4 = 0 \end{multline*}"),
    ("env_nested_eq_aligned", r"\begin{equation}\begin{aligned} u &= 1 \\ v &= 2 \end{aligned}\label{eq:nested}\end{equation}"),
    ("sqrt_ss_res_div_n", r"\sqrt{SS_{res}/n}"),
    ("ss_res_div_n_offset", r"1 + SS_{res}/n"),
    ("r2_ss_ratio", r"R^2 = 1 - SS_{res}/SS_{tot}"),
    ("ms_res_ratio", r"MS_{res} = SS_{res}/df_{res}"),
    ("ss_res_div_paren", r"s^2 = SS_{res}/(n-1)"),
    ("dx_over_dt", r"dx/dt = -k x"),
    ("partial_slash_deriv", r"\partial f / \partial t = D \nabla^2 f"),
    ("circumference_period", r"v = 2\pi r / T"),
    ("exp_ss_res_script", r"e^{-SS_{res}/n}"),
    ("cube_root_prod_div", r"\sqrt[3]{a_1 b_2 / (c + d)}"),
    ("norm_l1", r"\|x\|_1 = \sum_{i=1}^n |x_i|"),
    ("lasso_objective", r"\min_x \frac{1}{2}\|Ax - b\|_2^2 + \lambda \|x\|_1"),
    ("norm_inf", r"\|x\|_\infty = \max_i |x_i|"),
    ("cond_prob_bar", r"P(A \mid B) = \frac{P(A \cap B)}{P(B)}"),
    ("abs_sum", r"|x| + |y| \ge |x + y|"),
    ("aic_formula", r"\text{AIC} = 2k - 2\ln(\hat{L})"),
    ("diff_and_partial", r"diff + \partial x"),
    ("variance_exp", r"\operatorname{Var}(X) = \mathbb{E}[X^2] - (\mathbb{E}[X])^2"),
    ("pr_cond", r"\Pr(X \le x \mid Y = y)"),
    ("euler_limit", r"\lim_{n \to \infty} \left(1 + \frac{1}{n}\right)^n = e"),
    ("limsup_liminf", r"\limsup_{n \to \infty} a_n \ge \liminf_{n \to \infty} a_n"),
    ("double_integral", r"\iint_{\Omega} f(x,y)\,dx\,dy"),
    ("contour_integral", r"\oint_C \mathbf{F} \cdot d\mathbf{r}"),
    ("xrightarrow_both", r"X_n \xrightarrow[\text{a.s.}]{\text{n}\to\infty} X"),
    ("pmod_congruence", r"a \equiv b \pmod{m}"),
    ("array_env", r"\begin{array}{|c|r|} 1 & 2 \\ 3 & 4 \end{array}"),
    ("Bmatrix_vmatrix", r"\begin{Bmatrix} a & b \\ c & d \end{Bmatrix} + \begin{vmatrix} 1 & 0 \\ 0 & 1 \end{vmatrix}"),
    ("legacy_bf_quad", r"{\bf x}^\top {\bf A} {\bf x} \ge 0"),
    ("textcolor_cancel_hspace", r"\textcolor{red}{x^2} + \cancel{y} + \hspace{1em} z"),
    ("quantifiers_implies", r"\forall \varepsilon > 0, \exists \delta > 0 \implies |f(x)-L| < \varepsilon"),
]


def _discover_local_typst_py_dirs() -> list[tuple[str, Path]]:
    temp_root = Path(tempfile.gettempdir())
    found: list[tuple[str, Path]] = []
    for label, dirname in (("0.13.7", "qrev_typst013"), ("0.15.2", "qrev_typstpy")):
        candidate = temp_root / dirname
        if (candidate / "typst").is_dir():
            found.append((label, candidate))
    return found


class TypstTemplateComplianceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = locate_bundle_root()
        self.typst_root = (
            self.root / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "typst"
        )

    def test_all_six_templates_exist_with_uniform_entrypoint_and_anonymity(self) -> None:
        self.assertEqual(
            CONTEST_TEMPLATE_IDS,
            ("cumcm", "huaweibei", "huashubei", "mathorcup", "mcm-icm", "apmcm"),
        )
        for tid in CONTEST_TEMPLATE_IDS:
            tpl_path = self.typst_root / tid / "template.typ"
            self.assertTrue(tpl_path.is_file(), f"Missing template: {tpl_path}")
            content = tpl_path.read_text(encoding="utf-8")
            self.assertIn("#let qimen-paper(", content, tid)
            self.assertIn("#let qimen-table(", content, tid)
            for param in ("title:", "abstract:", "keywords:", "team-number:", "problem-code:", "contest-year:"):
                self.assertIn(param, content, f"{tid} missing {param}")
            self.assertIn('set document(title: "", author: ())', content, tid)
            self.assertNotIn("C:\\Users", content, tid)

    def test_cumcm_2026_strict_no_toc_chinese_headings_and_bold_fallback(self) -> None:
        content = (self.typst_root / "cumcm" / "template.typ").read_text(encoding="utf-8")
        # 2026 CUMCM electronic version MUST NOT include a table of contents (#outline)
        self.assertNotIn("outline(", content)
        self.assertNotIn("#outline", content)
        self.assertIn('paper: "a4"', content)
        self.assertIn("2.5cm", content)
        self.assertIn("SimSun", content)
        self.assertIn("SimHei", content)
        self.assertIn("Microsoft YaHei", content)
        self.assertIn("Times New Roman", content)
        self.assertIn("12pt", content)
        self.assertIn('numbering: "1"', content)
        self.assertIn("align(center", content)
        self.assertIn("摘　要", content)
        self.assertIn("关键词：", content)
        # Chinese level-1 heading numbering ("一、") and safe CJK bold fallback
        self.assertIn("_cn-heading-num", content)
        self.assertIn('"、"', content)
        self.assertIn("show strong: set text(font: _zh-bold-font", content)
        # No personal/school/region parameters in qimen-paper entrypoint; PDF author explicitly blanked
        sig_block = content.split("#let qimen-paper(", 1)[1].split(")", 1)[0]
        for forbidden in ("school:", "university:", "author:", "advisor:", "region:", "province:"):
            self.assertNotIn(forbidden, sig_block)
        self.assertIn('set document(title: "", author: ())', content)

    def test_all_chinese_templates_have_bold_cjk_fallback(self) -> None:
        for tid in ("cumcm", "huaweibei", "huashubei", "mathorcup"):
            content = (self.typst_root / tid / "template.typ").read_text(encoding="utf-8")
            self.assertIn("_zh-bold-font", content, tid)
            self.assertIn("Microsoft YaHei", content, tid)
            self.assertIn("show strong: set text(font: _zh-bold-font", content, tid)

    def test_mathorcup_template_has_team_track_metadata_and_no_header(self) -> None:
        content = (self.typst_root / "mathorcup" / "template.typ").read_text(encoding="utf-8")
        self.assertIn("队伍编号", content)
        self.assertIn("赛道", content)
        self.assertIn("header: none", content)
        self.assertIn("outline(", content)

    def test_english_templates_have_summary_sheet_and_apmcm_memo(self) -> None:
        for tid in ("mcm-icm", "apmcm"):
            content = (self.typst_root / tid / "template.typ").read_text(encoding="utf-8")
            self.assertIn("Summary Sheet", content, tid)
            self.assertIn("Team Control Number", content, tid)
            self.assertIn("Problem Chosen", content, tid)
            self.assertIn("Times New Roman", content, tid)
            self.assertIn("#let qimen-memo(", content, tid)
            for field in ("to:", "from:", "date:", "subject:"):
                self.assertIn(field, content, f"{tid} qimen-memo missing {field}")
        apmcm_content = (self.typst_root / "apmcm" / "template.typ").read_text(encoding="utf-8")
        self.assertIn("#2C3E50", apmcm_content)
        self.assertIn("#F4F6F9", apmcm_content)
        self.assertIn("MEMORANDUM", apmcm_content)


class ContestResolverAndDiscoveryTests(unittest.TestCase):
    def test_resolve_typst_contest_id_aliases(self) -> None:
        cases = [
            ("CUMCM", None, "cumcm"),
            ("国赛", None, "cumcm"),
            ("高教社杯", None, "cumcm"),
            ("华为杯", None, "huaweibei"),
            ("GMCM", None, "huaweibei"),
            ("华数杯", None, "huashubei"),
            ("MathorCup", None, "mathorcup"),
            ("MCM", None, "mcm-icm"),
            ("ICM", None, "mcm-icm"),
            ("MCM/ICM", None, "mcm-icm"),
            ("美赛", None, "mcm-icm"),
            ("APMCM", None, "apmcm"),
            ("亚太杯", None, "apmcm"),
            ("unknown-contest", "en", "mcm-icm"),
            ("unknown-contest", "zh", "cumcm"),
        ]
        for contest, lang, expected in cases:
            self.assertEqual(
                resolve_typst_contest_id(contest, language=lang),
                expected,
                f"Failed alias ({contest!r}, {lang!r})",
            )

    def test_discover_typst_missing_returns_honest_hint(self) -> None:
        with patch.dict(os.environ, {"QIMEN_TYPST_BIN": ""}, clear=False), patch(
            "cumcm_lab.paper_agent._typeset_typst.shutil.which", return_value=None
        ):
            info = discover_typst()
        self.assertFalse(info["available"])
        self.assertIsNone(info["executable"])
        self.assertIsNone(info["version"])
        self.assertEqual(info["install_hint"], TYPST_INSTALL_HINT)

    def test_discover_typst_mocked_available(self) -> None:
        fake_proc = subprocess.CompletedProcess(
            args=["/fake/typst", "--version"],
            returncode=0,
            stdout="typst 0.13.1 (abc1234)\n",
            stderr="",
        )
        with patch("cumcm_lab.paper_agent._typeset_typst.shutil.which", return_value="/fake/typst"), patch(
            "cumcm_lab.paper_agent._typeset_typst.subprocess.run", return_value=fake_proc
        ) as mock_run:
            info = discover_typst()
        self.assertTrue(info["available"])
        self.assertIn("typst 0.13.1", info["version"])
        self.assertEqual(info["install_hint"], TYPST_INSTALL_HINT)
        mock_run.assert_called_once()


class MathAndMarkdownConversionTests(unittest.TestCase):
    def test_latex_math_to_typst_core_constructs(self) -> None:
        self.assertEqual(latex_math_to_typst(r"\frac{a+b}{c}"), "(a + b)/(c)")
        self.assertEqual(latex_math_to_typst(r"\sqrt{x^2 + 1}"), "sqrt(x^2 + 1)")
        self.assertEqual(latex_math_to_typst(r"\sqrt[3]{y}"), "root(3, y)")
        self.assertEqual(
            latex_math_to_typst(r"\sum_{i=1}^{n} \alpha_i \cdot x_i \le \Omega"),
            "sum_(i=1)^(n) alpha_i dot.op x_i <= Omega",
        )
        self.assertEqual(
            latex_math_to_typst(r"\prod_{k=1}^{m} \int_{0}^{\infty} \frac{\partial f}{\partial t} dt"),
            "product_(k=1)^(m) integral_(0)^(infinity) (partial f)/(partial t) d t",
        )
        self.assertEqual(
            latex_math_to_typst(r"\hat{x} + \bar{y} + \tilde{z} + \mathbf{w}"),
            "hat(x) + macron(y) + tilde(z) + bold(w)",
        )
        self.assertEqual(
            latex_math_to_typst(r"\left( a \pm b \right) \approx c \neq d \equiv e"),
            "(a plus.minus b) approx c != d equiv e",
        )
        self.assertEqual(
            latex_math_to_typst(r"x \in A \subset B \to \text{optimal}"),
            'x in A subset B -> "optimal"',
        )
        self.assertEqual(
            latex_math_to_typst(r"\mathrm{RMSE} = \sqrt{\frac{1}{n}\sum_{i=1}^{n}(y_i - \hat{y}_i)^2}"),
            'upright("RMSE") = sqrt((1)/(n) sum_(i=1)^(n)(y_i - hat(y)_i)^2)',
        )
        self.assertEqual(latex_math_to_typst(r"\alpha\beta"), "alpha beta")
        self.assertIn(
            "cases(",
            latex_math_to_typst(r"f(x) = \begin{cases} 1 & x \ge 0 \\ 0 & x < 0 \end{cases}"),
        )

    def test_latex_math_multi_letter_vars_symbols_and_escapes(self) -> None:
        self.assertEqual(latex_math_to_typst(r"x_{ij}"), "x_(i j)")
        self.assertEqual(latex_math_to_typst(r"SS_{res}"), 'S S_("res")')
        self.assertEqual(latex_math_to_typst(r"ax+b"), "a x + b")
        self.assertEqual(latex_math_to_typst(r"\int_0^T f(t)\,dt"), "integral_0^T f(t) thin d t")
        self.assertEqual(
            latex_math_to_typst(r"\operatorname*{argmax}_{x} f(x)"),
            'op("argmax", limits: #true)_(x) f(x)',
        )
        self.assertEqual(latex_math_to_typst(r"\operatorname{diag}(a, b)"), 'op("diag")(a, b)')
        self.assertEqual(latex_math_to_typst(r"\textbf{Total}"), 'bold("Total")')
        # Epsilon / varepsilon mapping verified against Typst glyphs
        self.assertEqual(latex_math_to_typst(r"\epsilon \neq \varepsilon"), "epsilon.alt != epsilon")
        # 0.13 & 0.15 compatible symbols (no diff/sect/dots.c)
        self.assertEqual(
            latex_math_to_typst(r"\partial u \leqslant v \geqslant w"),
            "partial u lt.eq.slant v gt.eq.slant w",
        )
        self.assertEqual(
            latex_math_to_typst(r"a \ll b \gg c, A \setminus B, A \cap B"),
            "a lt.double b gt.double c, A without B, A inter B",
        )
        self.assertEqual(latex_math_to_typst(r"a_1 + \cdots + a_n"), "a_1 + dots.h.c + a_n")
        self.assertEqual(latex_math_to_typst(r"\S 2"), "section 2")
        # Escaped special characters inside math must not close $ or emit bare #/&/_/%
        self.assertEqual(latex_math_to_typst(r"\$100 + \#1 + a\_b + 50\% + A \& B"), r"\$100 + \#1 + a\_b + 50\% + A \& B")

    def test_latex_math_directives_and_unknown_command_degradation(self) -> None:
        warnings: list[str] = []
        body, lbl = convert_latex_math_block(r"E = mc^2 \label{eq:einstein} \tag{1.2} \nonumber \notag", warnings=warnings)
        self.assertEqual(body, "E = m c^2")
        self.assertEqual(lbl, "eq:einstein")
        self.assertTrue(any("\\tag" in w for w in warnings))

        unk_warnings: list[str] = []
        degraded = latex_math_to_typst(r"\mycustomop + x", warnings=unk_warnings)
        self.assertEqual(degraded, '"mycustomop" + x')
        self.assertTrue(any("mycustomop" in w for w in unk_warnings))

        # Display math block in Markdown moves \label{...} outside $ ... $
        doc_state: dict[str, object] = {}
        md = "$$\nE = mc^2 \\label{eq:rel}\n$$\n\n$$\nF = ma \\label{eq:rel}\n$$"
        typ = markdown_to_typst(md, doc_state=doc_state)
        self.assertIn("$ E = m c^2 $ <eq:rel>", typ)
        self.assertIn("$ F = m a $ <eq:rel-2>", typ)

    def test_prose_escapes_double_slash_block_comment_tilde_and_line_starts(self) -> None:
        md = (
            "A//B 双斜杠 /*注释*/ 完整保留，约 ~100 元，价格 $\\$100$。\n\n"
            "= 行首等号\n\n"
            "首行正文\n- 次行减号\n+ 次行加号\n/ 次行斜杠"
        )
        typ = markdown_to_typst(md)
        self.assertIn(r"A\/\/B 双斜杠 \/\*注释\*\/ 完整保留", typ)
        self.assertNotIn("_注释_", typ)
        self.assertIn(r"\~100", typ)
        self.assertIn(r"$\$100$", typ)
        self.assertIn(r"\= 行首等号", typ)
        self.assertIn(r"\- 次行减号", typ)
        self.assertIn(r"\+ 次行加号", typ)
        self.assertIn(r"\/ 次行斜杠", typ)

    def test_markdown_to_typst_blocks_tables_math_images_lists_and_memo(self) -> None:
        md = (
            "## 1 Model Formulation\n\n"
            "This paragraph has **bold**, *italic*, `code_var`, and inline math $\\frac{x}{y} \\le 1$.\n\n"
            "$$\n\\sum_{i=1}^{n} \\hat{x}_i = \\Omega\n$$\n\n"
            "Table 1: Key Parameters\n\n"
            "| Symbol | Meaning | Value |\n"
            "| --- | --- | --- |\n"
            "| $\\alpha$ | Decay rate | 0.25 |\n"
            "| $\\beta$ | Scale | 1.50 |\n\n"
            "![Figure 1: Trend Comparison](figures/trend.png)\n\n"
            "- First bullet\n"
            "- Second bullet\n\n"
            "1. Step one\n"
            "2. Step two\n\n"
            "```python\n"
            "def solve(x):\n"
            "    return x * 2\n"
            "```\n\n"
            "## Policy Memorandum: City Transit Reform\n\n"
            "TO: Municipal Transit Board\n"
            "DATE: November 2026\n"
            "SUBJECT: Peak Capacity Allocation\n\n"
            "We recommend deploying **12** express shuttles during peak hours.\n"
        )
        typ = markdown_to_typst(md, english=True, team_number="APMCM2026", contest_year="2026")
        self.assertIn("= Model Formulation", typ)
        self.assertIn("*bold*", typ)
        self.assertIn("_italic_", typ)
        self.assertIn("`code_var`", typ)
        self.assertIn("$(x)/(y) <= 1$", typ)
        self.assertIn("$ sum_(i=1)^(n) hat(x)_i = Omega $", typ)
        self.assertIn("#qimen-table(", typ)
        self.assertIn("caption: [Key Parameters]", typ)
        self.assertIn('#figure(image("figures/trend.png", width: 88%), caption: [Trend Comparison])', typ)
        self.assertIn("- First bullet", typ)
        self.assertIn("+ Step one", typ)
        self.assertIn("```python\ndef solve(x):", typ)
        self.assertIn("#qimen-memo(", typ)
        self.assertIn('to: "Municipal Transit Board"', typ)
        self.assertIn('from: "Team #APMCM2026"', typ)
        self.assertIn('subject: "Peak Capacity Allocation"', typ)
        self.assertIn("*12* express shuttles", typ)

    def test_polish_items_1_to_8_conversion_behaviors(self) -> None:
        # Item 1: \langle / \rangle dual-version safe (no angle.l / chevron.l)
        inner_prod = latex_math_to_typst(r"\langle x, y \rangle")
        self.assertEqual(inner_prod, "\u27e8 x, y \u27e9")
        self.assertNotIn("angle.l", inner_prod)
        self.assertNotIn("chevron", inner_prod)

        # Item 2: Currency amounts on same line never swallowed as inline math
        currency_md = (
            "$100 与 $200 的预算对比，costs $100 and $200, range $12.50 to $15.00, "
            "band $50-$80, 成本$100，满足$x > 0$，以及 $0 \\le x \\le 1$。"
        )
        currency_typ = markdown_to_typst(currency_md)
        self.assertIn(r"\$100 与 \$200", currency_typ)
        self.assertIn(r"costs \$100 and \$200", currency_typ)
        self.assertIn(r"\$12.50 to \$15.00", currency_typ)
        self.assertIn(r"\$50-\$80", currency_typ)
        self.assertIn(r"成本\$100，满足$x > 0$", currency_typ)
        self.assertIn("$0 <= x <= 1$", currency_typ)

        # Item 3: */ ... /* must not trigger italic
        slash_star_typ = markdown_to_typst("Keep */ test /* and /* ok */ but *italic* and *a/b* work.")
        self.assertIn(r"\*\/ test \/\*", slash_star_typ)
        self.assertIn(r"\/\* ok \*\/", slash_star_typ)
        self.assertIn("_italic_", slash_star_typ)
        self.assertIn(r"_a\/b_", slash_star_typ)

        # Item 4: References separated into individual hanging-indent paragraphs
        ref_md = (
            "## References\n\n"
            "[1] Smith J. Cold chain optimization. 2024.\n"
            "[2] Lee K. Robust routing models. 2025.\n"
        )
        ref_typ = markdown_to_typst(ref_md, english=True)
        self.assertEqual(ref_typ.count("#par(first-line-indent: 0pt, hanging-indent: 1.8em)["), 2)
        self.assertIn("]\n\n#par(first-line-indent: 0pt, hanging-indent: 1.8em)[", ref_typ)

        # Item 5: Unwrap equation / equation* / gather / gather* / multline / multline*
        eq_warnings: list[str] = []
        eq_body, eq_lbl = convert_latex_math_block(
            r"\begin{equation} E = mc^2 \label{eq:emc} \end{equation}",
            warnings=eq_warnings,
        )
        self.assertEqual(eq_body, "E = m c^2")
        self.assertEqual(eq_lbl, "eq:emc")
        self.assertEqual(eq_warnings, [])
        for env in ("equation*", "gather", "gather*", "multline", "multline*"):
            conv = latex_math_to_typst(rf"\begin{{{env}}} a + b = c \\ d = e \end{{{env}}}")
            self.assertNotIn("begin", conv)
            self.assertNotIn("end", conv)
            self.assertIn("a + b = c", conv)
            self.assertIn("d = e", conv)

        # Item 6: Prose \eqref & \ref resolved (forward & backward, EN & ZH) + safe unresolved fallback
        ref_doc_md = (
            "Forward ref \\eqref{eq:1} and Chinese 由\\eqref{eq:1}可知.\n\n"
            "$$\n\\begin{equation}\nE = mc^2 \\label{eq:1}\n\\end{equation}\n$$\n\n"
            "Backward \\eqref{eq:1} and missing \\eqref{eq:ghost} and \\ref{sec:missing}.\n"
        )
        ref_state: dict[str, object] = {}
        ref_doc_typ = markdown_to_typst(ref_doc_md, english=True, doc_state=ref_state)
        self.assertIn("$ E = m c^2 $ <eq:1>", ref_doc_typ)
        self.assertIn("Forward ref @eq:1", ref_doc_typ)
        self.assertIn("由#ref(<eq:1>)可知", ref_doc_typ)
        self.assertIn("Backward @eq:1", ref_doc_typ)
        self.assertNotIn(r"\eqref", ref_doc_typ)
        self.assertNotIn(r"\ref{", ref_doc_typ)
        self.assertNotIn("(eq:ghost)", ref_doc_typ)
        self.assertIn("Eq. (ghost)", ref_doc_typ)
        self.assertIn("Section missing", ref_doc_typ)

        # Item 7: Numerator/denominator grouping around '/'
        self.assertEqual(latex_math_to_typst(r"\sqrt{SS_{res}/n}"), 'sqrt((S S_("res")) / n)')
        self.assertEqual(latex_math_to_typst(r"1 + SS_{res}/n"), '1 + (S S_("res")) / n')
        self.assertEqual(latex_math_to_typst(r"SS_{res}/SS_{tot}"), '(S S_("res")) / (S S_("tot"))')
        self.assertEqual(latex_math_to_typst(r"dx/dt"), "(d x) / (d t)")
        self.assertEqual(latex_math_to_typst(r"\partial f / \partial t"), "(partial f) / (partial t)")
        self.assertEqual(latex_math_to_typst(r"1/2 x"), "1/2 x")

        # Item 8: GFM table escaped pipe \| and math | stay intact without extra columns
        tbl_md = (
            "Table 1: Norms and Costs\n\n"
            "| Metric | Formula |\n"
            "| --- | --- |\n"
            "| Norm | $\\|x\\|_1$ |\n"
            "| Cond | $P(A | B)$ |\n"
            "| Literal | a \\| b |\n"
            "| Price | $100 and $200 |\n"
        )
        tbl_typ = markdown_to_typst(tbl_md, english=True)
        self.assertIn("headers: ([Metric], [Formula],),", tbl_typ)
        self.assertIn("([Norm], [$||x||_1$],),", tbl_typ)
        self.assertIn("([Cond], [$P(A | B)$],),", tbl_typ)
        self.assertIn("([Literal], [a | b],),", tbl_typ)
        self.assertIn(r"([Price], [\$100 and \$200],),", tbl_typ)

        price_tbl_md = (
            "| Item | Low | High |\n"
            "| --- | --- | --- |\n"
            "| Plan A | $100 | $200 |\n"
        )
        price_tbl_typ = markdown_to_typst(price_tbl_md, english=True)
        self.assertIn("headers: ([Item], [Low], [High],),", price_tbl_typ)
        self.assertIn(r"([Plan A], [\$100], [\$200],),", price_tbl_typ)


class ExportAndCompileTests(unittest.TestCase):
    def _write_sample_paper(self, directory: Path, *, english: bool = False) -> Path:
        fig_dir = directory / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        (fig_dir / "result.png").write_bytes(b"\x89PNG\r\n\x1a\nfakepng")

        if english:
            md = (
                "# Optimal Grid Dispatch Under Uncertainty\n\n"
                "## Summary\n\n"
                "We develop a robust dispatch model achieving 14.2% cost reduction.\n\n"
                "**Keywords**: robust optimization; dispatch; sensitivity analysis\n\n"
                "## 1 Introduction\n\n"
                "We formulate $\\min \\sum_{i=1}^{n} c_i x_i$.\n\n"
                "Table 1: Summary Metrics\n\n"
                "| Metric | Value |\n"
                "| --- | --- |\n"
                "| Cost | 102.4 |\n\n"
                "![Figure 1: Dispatch Profile](figures/result.png)\n\n"
                "## Policy Memorandum\n\n"
                "TO: Energy Regulator\n"
                "SUBJECT: Reserve Margin Target\n\n"
                "Maintain at least **15%** spinning reserve.\n\n"
                "## References\n\n"
                "1. Verified Reference Entry (2025).\n"
            )
        else:
            md = (
                "# 基于多目标优化的调度方案研究\n\n"
                "## 摘要\n\n"
                "本文建立了多目标调度模型，在约束下降低成本 12.5%。\n\n"
                "**关键词**：多目标优化；路径规划；温升动力学\n\n"
                "## 1 问题重述与分析\n\n"
                "给定决策变量 $x_{ij}$ 与目标函数 $\\frac{1}{n}\\sum_{i=1}^{n} x_i$。\n\n"
                "表 1：主要符号说明\n\n"
                "| 符号 | 含义 | 单位 |\n"
                "| --- | --- | --- |\n"
                "| $x_i$ | 决策变量 | 无量纲 |\n\n"
                "![图 1：调度结果对比](figures/result.png)\n\n"
                "## 参考文献\n\n"
                "[1] 示例文献，2025。\n"
            )
        md_path = directory / "paper.md"
        md_path.write_text(md, encoding="utf-8")
        return md_path

    def test_keywords_all_markdown_variants_and_honest_missing_placeholder(self) -> None:
        variants = [
            ("**关键词**：冷链物流；路径优化；温控模型", False, ["冷链物流", "路径优化", "温控模型"]),
            ("**关键词：** 冷链物流；路径优化", False, ["冷链物流", "路径优化"]),
            ("关键词：冷链物流，路径优化", False, ["冷链物流", "路径优化"]),
            ("**Keywords**: cold chain; routing; MILP", True, ["cold chain", "routing", "MILP"]),
            ("**Keywords:** cold chain; routing", True, ["cold chain", "routing"]),
            ("Keywords: cold chain, routing", True, ["cold chain", "routing"]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for idx, (kw_line, is_en, expected) in enumerate(variants):
                src = base / f"v{idx}.md"
                out = base / f"out{idx}"
                head = "Summary" if is_en else "摘要"
                src.write_text(
                    f"# Title {idx}\n\n## {head}\n\nAbstract body text.\n\n{kw_line}\n\n## 1 Body\n\nHello.\n",
                    encoding="utf-8",
                )
                bundle = export_markdown_to_typst(
                    src, out, contest="apmcm" if is_en else "cumcm", compile_pdf=False
                )
                manifest = json.loads(Path(bundle["project_manifest"]).read_text(encoding="utf-8"))
                self.assertEqual(manifest["keywords"], expected, kw_line)
                main_text = Path(bundle["main_typ"]).read_text(encoding="utf-8")
                # Keyword line must be stripped from abstract body to avoid duplication
                abs_section = main_text.split("abstract: [", 1)[1].split("],\n  keywords:", 1)[0]
                self.assertNotIn("关键词", abs_section)
                self.assertNotIn("Keywords", abs_section)

            # Missing keywords must emit [KEYWORDS_TODO] + warning, NEVER fabricate defaults
            for is_en, contest_id in ((False, "cumcm"), (True, "apmcm")):
                src = base / f"nokw_{contest_id}.md"
                out = base / f"out_nokw_{contest_id}"
                head = "Summary" if is_en else "摘要"
                src.write_text(f"# No KW\n\n## {head}\n\nBody only.\n\n## 1 Sec\n\nText.\n", encoding="utf-8")
                bundle = export_markdown_to_typst(src, out, contest=contest_id, compile_pdf=False)
                manifest = json.loads(Path(bundle["project_manifest"]).read_text(encoding="utf-8"))
                self.assertEqual(manifest["keywords"], [KEYWORDS_TODO_PLACEHOLDER])
                self.assertTrue(any(KEYWORDS_TODO_PLACEHOLDER in w for w in bundle["conversion_warnings"]))
                main_text = Path(bundle["main_typ"]).read_text(encoding="utf-8")
                self.assertIn(KEYWORDS_TODO_PLACEHOLDER, main_text)
                self.assertNotIn("数学建模", main_text)
                self.assertNotIn("mathematical modeling", main_text)

    def test_image_rerun_overwrites_and_cleans_stale_hash_copies_and_chinese_slugs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_dir = base / "src"
            out_dir = base / "out"
            src_dir.mkdir()
            md_path = self._write_sample_paper(src_dir, english=False)
            stale_fig = out_dir / "figures" / "result_deadbeef.png"
            stale_fig.parent.mkdir(parents=True, exist_ok=True)
            stale_fig.write_bytes(b"old-stale-copy")

            b1 = export_markdown_to_typst(md_path, out_dir, contest="cumcm", compile_pdf=False)
            # Modify source figure content and re-export into the SAME output directory
            (src_dir / "figures" / "result.png").write_bytes(b"\x89PNG\r\n\x1a\nupdated-png-v2")
            b2 = export_markdown_to_typst(md_path, out_dir, contest="cumcm", compile_pdf=False)

            fig_files = sorted(p.name for p in (out_dir / "figures").iterdir())
            self.assertEqual(fig_files, ["result.png"])
            self.assertEqual((out_dir / "figures" / "result.png").read_bytes(), b"\x89PNG\r\n\x1a\nupdated-png-v2")

            # Readable Chinese semantic slug (not 01_section_01)
            sec_names = [Path(p).name for p in b2["sections"]]
            self.assertEqual(sec_names[0], "01_problem_restatement_analysis.typ")
            self.assertEqual(sec_names[1], "02_references.typ")
            self.assertEqual(len(b1["sections"]), 2)

    def test_export_cumcm_modular_layout_and_graceful_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_dir = tmp_dir / "src"
            out_dir = tmp_dir / "out"
            src_dir.mkdir()
            md_path = self._write_sample_paper(src_dir, english=False)

            with patch.dict(os.environ, {"QIMEN_TYPST_BIN": ""}, clear=False), patch(
                "cumcm_lab.paper_agent._typeset_typst.shutil.which", return_value=None
            ):
                bundle = export_markdown_to_typst(
                    md_path,
                    out_dir,
                    contest="国赛",
                    team_number="T2026",
                    problem_code="A",
                    contest_year="2026",
                    compile_pdf=True,
                )

            self.assertEqual(bundle["template_id"], "cumcm")
            self.assertIsNone(bundle["pdf"])
            self.assertFalse(bundle["compile_report"]["ok"])
            self.assertEqual(bundle["compile_report"]["status"], "TYPST_UNAVAILABLE")
            self.assertEqual(bundle["compile_report"]["install_hint"], TYPST_INSTALL_HINT)

            main_typ = Path(bundle["main_typ"])
            self.assertTrue(main_typ.is_file())
            self.assertTrue((out_dir / "template.typ").is_file())
            self.assertTrue((out_dir / "figures" / "result.png").is_file())
            self.assertEqual(len(bundle["sections"]), 2)

            main_text = main_typ.read_text(encoding="utf-8")
            self.assertIn('#import "template.typ": qimen-paper', main_text)
            self.assertIn("#show: qimen-paper.with(", main_text)
            self.assertIn('#include "sections/01_', main_text)
            self.assertIn('#include "sections/02_', main_text)
            self.assertIn('"多目标优化"', main_text)
            self.assertIn('"温升动力学"', main_text)
            self.assertNotIn("outline(", (out_dir / "template.typ").read_text(encoding="utf-8"))

            sec1_text = Path(bundle["sections"][0]).read_text(encoding="utf-8")
            self.assertIn('#import "../template.typ": qimen-table', sec1_text)
            self.assertIn("#qimen-table(", sec1_text)
            self.assertIn('image("../figures/result.png"', sec1_text)

            manifest = json.loads(Path(bundle["project_manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["template_id"], "cumcm")
            self.assertEqual(len(manifest["sections"]), 2)
            self.assertEqual(manifest["keywords"], ["多目标优化", "路径规划", "温升动力学"])
            self.assertTrue((out_dir / "typst-build.json").is_file())

    def test_export_apmcm_includes_memo_and_mocked_compile_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_dir = tmp_dir / "src"
            out_dir = tmp_dir / "out"
            src_dir.mkdir()
            md_path = self._write_sample_paper(src_dir, english=True)

            def fake_subprocess_run(cmd, *args, **kwargs):
                if "--version" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout="typst 0.13.1 (mock)\n", stderr="")
                if "compile" in cmd:
                    pdf_target = Path(cmd[-1])
                    pdf_target.write_bytes(b"%PDF-1.7\n%mock typst pdf\n%%EOF\n")
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected")

            with patch("cumcm_lab.paper_agent._typeset_typst.shutil.which", return_value="/mock/typst"), patch(
                "cumcm_lab.paper_agent._typeset_typst.subprocess.run", side_effect=fake_subprocess_run
            ):
                bundle = export_markdown_to_typst(
                    md_path,
                    out_dir,
                    contest="APMCM",
                    team_number="APMCM9999",
                    problem_code="B",
                    contest_year="2026",
                    compile_pdf=True,
                )

            self.assertEqual(bundle["template_id"], "apmcm")
            self.assertIsNotNone(bundle["pdf"])
            pdf_file = Path(bundle["pdf"])
            self.assertTrue(pdf_file.is_file())

            report = bundle["compile_report"]
            self.assertTrue(report["ok"])
            self.assertEqual(report["status"], "SUCCESS")
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["typst_version"], "typst 0.13.1 (mock)")
            self.assertEqual(len(report["pdf_sha256"]), 64)
            self.assertEqual(len(report["source_bundle_sha256"]), 64)
            self.assertIn("main.typ", report["source_files"])
            self.assertIn("template.typ", report["source_files"])

            build_json = json.loads((out_dir / "typst-build.json").read_text(encoding="utf-8"))
            self.assertEqual(build_json["pdf_sha256"], report["pdf_sha256"])
            self.assertEqual(build_json["source_bundle_sha256"], report["source_bundle_sha256"])

            memo_sec = [p for p in bundle["sections"] if "policy" in Path(p).name.lower()]
            self.assertEqual(len(memo_sec), 1)
            memo_text = Path(memo_sec[0]).read_text(encoding="utf-8")
            self.assertIn('#import "../template.typ": qimen-memo', memo_text)
            self.assertIn("#qimen-memo(", memo_text)
            self.assertIn('from: "Team #APMCM9999"', memo_text)

    def test_compile_typst_project_failure_records_exit_code_and_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            main_typ = out_dir / "main.typ"
            main_typ.write_text("= Broken\n#invalid(", encoding="utf-8")
            output_pdf = out_dir / "main.pdf"

            def fake_run(cmd, *args, **kwargs):
                if "--version" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout="typst 0.13.1\n", stderr="")
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="error: unclosed delimiter")

            with patch("cumcm_lab.paper_agent._typeset_typst.shutil.which", return_value="/mock/typst"), patch(
                "cumcm_lab.paper_agent._typeset_typst.subprocess.run", side_effect=fake_run
            ):
                report = compile_typst_project(main_typ, output_pdf)

            self.assertFalse(report["ok"])
            self.assertEqual(report["status"], "COMPILE_ERROR")
            self.assertEqual(report["exit_code"], 1)
            self.assertIsNone(report["pdf_sha256"])
            self.assertIn("unclosed delimiter", report["stderr"])
            build_json = json.loads((out_dir / "typst-build.json").read_text(encoding="utf-8"))
            self.assertEqual(build_json["status"], "COMPILE_ERROR")
            self.assertEqual(build_json["exit_code"], 1)

    def test_export_all_six_contests_and_no_compile_mode(self) -> None:
        contest_cases = [
            ("cumcm", False),
            ("huaweibei", False),
            ("huashubei", False),
            ("mathorcup", False),
            ("mcm-icm", True),
            ("apmcm", True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for tid, is_en in contest_cases:
                src_dir = base / f"src_{tid}"
                out_dir = base / f"out_{tid}"
                src_dir.mkdir()
                md_path = self._write_sample_paper(src_dir, english=is_en)
                bundle = export_markdown_to_typst(
                    md_path,
                    out_dir,
                    contest=tid,
                    team_number="T1234",
                    problem_code="C",
                    contest_year="2026",
                    compile_pdf=False,
                )
                self.assertEqual(bundle["template_id"], tid)
                self.assertIsNone(bundle["pdf"])
                self.assertIsNone(bundle["compile_report"])
                self.assertTrue(Path(bundle["main_typ"]).is_file())
                self.assertTrue((out_dir / "template.typ").is_file())
                self.assertTrue(Path(bundle["project_manifest"]).is_file())
                self.assertGreaterEqual(len(bundle["sections"]), 1)

    def test_discover_typst_respects_env_var_and_explicit_bin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "typst-fake.exe"
            fake_bin.write_bytes(b"mock")
            fake_proc = subprocess.CompletedProcess(
                args=[str(fake_bin), "--version"],
                returncode=0,
                stdout="typst 0.13.1\n",
                stderr="",
            )
            with patch.dict(os.environ, {"QIMEN_TYPST_BIN": str(fake_bin)}, clear=False), patch(
                "cumcm_lab.paper_agent._typeset_typst.subprocess.run", return_value=fake_proc
            ):
                env_info = discover_typst()
            self.assertTrue(env_info["available"])
            self.assertEqual(Path(env_info["executable"]).resolve(), fake_bin.resolve())

            missing_explicit = discover_typst(explicit_bin=str(Path(tmp) / "missing-typst.exe"))
            self.assertFalse(missing_explicit["available"])

    def test_image_path_traversal_stays_inside_output_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "secret.png"
            outside.write_bytes(b"\x89PNG\r\n\x1a\nfake")
            src_dir = base / "paper"
            out_dir = base / "out"
            src_dir.mkdir()
            typ = markdown_to_typst(
                "![Outside](../secret.png)",
                base_dir=src_dir,
                output_dir=out_dir,
            )
            self.assertIn('image("figures/secret.png"', typ)
            self.assertTrue((out_dir / "figures" / "secret.png").is_file())

    def test_english_mode_non_english_keywords_emit_todo_and_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cases = [
                ("apmcm", None, "**关键词**：冷链物流；路径优化；温控模型"),
                ("mcm-icm", None, "**Keywords**: 多目标优化；灵敏度分析"),
                ("cumcm", "en", "**关键词**：图论模型；动态规划"),
            ]
            for idx, (contest, lang, kw_line) in enumerate(cases):
                src = base / f"en_zhkw_{idx}.md"
                out = base / f"out_en_zhkw_{idx}"
                src.write_text(
                    f"# English Paper {idx}\n\n## Summary\n\nEnglish abstract.\n\n{kw_line}\n\n## 1 Intro\n\nBody.\n",
                    encoding="utf-8",
                )
                bundle = export_markdown_to_typst(
                    src, out, contest=contest, language=lang, compile_pdf=False
                )
                manifest = json.loads(Path(bundle["project_manifest"]).read_text(encoding="utf-8"))
                self.assertEqual(manifest["keywords"], [KEYWORDS_TODO_PLACEHOLDER], (contest, lang))
                self.assertTrue(
                    any("KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE" in w for w in bundle["conversion_warnings"]),
                    bundle["conversion_warnings"],
                )
                main_text = Path(bundle["main_typ"]).read_text(encoding="utf-8")
                self.assertIn(KEYWORDS_TODO_PLACEHOLDER, main_text)
                self.assertNotIn("冷链物流", main_text)
                self.assertNotIn("多目标优化", main_text)
                self.assertNotIn("图论模型", main_text)

            # Mixed English + Chinese keywords in English mode: keep English, drop Chinese, warn
            mixed_src = base / "mixed.md"
            mixed_out = base / "out_mixed"
            mixed_src.write_text(
                "# Mixed KW\n\n## Summary\n\nBody.\n\n**Keywords**: cold chain; MILP; 冷链物流\n\n## 1 Intro\n\nText.\n",
                encoding="utf-8",
            )
            mixed_bundle = export_markdown_to_typst(mixed_src, mixed_out, contest="apmcm", compile_pdf=False)
            mixed_manifest = json.loads(Path(mixed_bundle["project_manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(mixed_manifest["keywords"], ["cold chain", "MILP"])
            self.assertTrue(
                any("KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE" in w for w in mixed_bundle["conversion_warnings"])
            )


class RealTypstCompilerIntegrationTests(unittest.TestCase):
    """Run real Typst compiler regression across installed temp typst-py runtimes when present."""

    def test_real_typst_compiles_34_formulas_prose_and_all_six_templates(self) -> None:
        runtimes = _discover_local_typst_py_dirs()
        if not runtimes:
            self.skipTest("No local temp typst-py runtimes found; skipping real compiler integration test.")

        worker_script = (
            "import json, sys, tempfile\n"
            "from pathlib import Path\n"
            "ver_dir, src_dir, samples_json = sys.argv[1], sys.argv[2], sys.argv[3]\n"
            "sys.path.insert(0, ver_dir)\n"
            "sys.path.insert(0, src_dir)\n"
            "import typst\n"
            "try:\n"
            "    import pymupdf\n"
            "except Exception:\n"
            "    pymupdf = None\n"
            "from PIL import Image\n"
            "from cumcm_lab.paper_agent._typeset_typst import (\n"
            "    CONTEST_TEMPLATE_IDS, convert_latex_math_block, export_markdown_to_typst, markdown_to_typst\n"
            ")\n"
            "samples = json.loads(Path(samples_json).read_text(encoding='utf-8'))\n"
            "failures = []\n"
            "with tempfile.TemporaryDirectory() as td:\n"
            "    td_p = Path(td)\n"
            "    for name, tex in samples:\n"
            "        typ_math, lbl = convert_latex_math_block(tex, warnings=[])\n"
            "        lbl_s = f' <{lbl}>' if lbl else ''\n"
            "        p = td_p / f'{name}.typ'\n"
            "        p.write_text(f'#set math.equation(numbering: \"(1)\")\\n$ {typ_math} ${lbl_s}\\n', encoding='utf-8')\n"
            "        try:\n"
            "            pdf = typst.compile(str(p))\n"
            "            if not pdf.startswith(b'%PDF'):\n"
            "                failures.append(f'{name}: non-PDF output')\n"
            "        except Exception as exc:\n"
            "            failures.append(f'{name}: {exc} | typ={typ_math}')\n"
            "    prose_md = (\n"
            "        'A//B 双斜杠 /*注释*/ 完整保留，约 ~100 元，价格 $\\\\$100$。\\n\\n'\n"
            "        '预算 $100 与 $200，costs $100 and $200, range $12.50 to $15.00，保留 */ test /* 星号。\\n\\n'\n"
            "        '= 行首等号保留\\n\\n'\n"
            "        '首行正文\\n- 次行减号保留\\n+ 次行加号保留\\n/ 次行斜杠保留\\n'\n"
            "    )\n"
            "    prose_typ = markdown_to_typst(prose_md)\n"
            "    prose_f = td_p / 'prose.typ'\n"
            "    prose_f.write_text('#set text(font: (\"Times New Roman\", \"SimSun\", \"SimHei\"), size: 12pt)\\n' + prose_typ, encoding='utf-8')\n"
            "    prose_pdf = typst.compile(str(prose_f))\n"
            "    if pymupdf is not None:\n"
            "        doc = pymupdf.open(stream=prose_pdf, filetype='pdf')\n"
            "        txt = '\\n'.join(page.get_text() for page in doc)\n"
            "        for expected in (\n"
            "            'A//B 双斜杠 /*注释*/ 完整保留', '~100', '$100', '$100 与 $200',\n"
            "            'costs $100 and $200', '$12.50 to $15.00', '*/ test /*',\n"
            "            '= 行首等号保留', '- 次行减号保留', '+ 次行加号保留', '/ 次行斜杠保留',\n"
            "        ):\n"
            "            if expected not in txt:\n"
            "                failures.append(f'prose missing {expected!r} in {txt!r}')\n"
            "    # Verify Item 7 geometric layout of \\sqrt{SS_{res}/n}: both S glyphs on same numerator y-line\n"
            "    ss_typ_math, _ = convert_latex_math_block(r'\\sqrt{SS_{res}/n}', warnings=[])\n"
            "    ss_f = td_p / 'ss_layout.typ'\n"
            "    ss_f.write_text(f'$ {ss_typ_math} $\\n', encoding='utf-8')\n"
            "    ss_pdf = typst.compile(str(ss_f))\n"
            "    if pymupdf is not None:\n"
            "        doc_ss = pymupdf.open(stream=ss_pdf, filetype='pdf')\n"
            "        spans_ss = [\n"
            "            (sp['text'], sp['bbox'][1])\n"
            "            for blk in doc_ss[0].get_text('dict')['blocks']\n"
            "            for ln in blk.get('lines', [])\n"
            "            for sp in ln.get('spans', [])\n"
            "        ]\n"
            "        if not any('𝑆𝑆' in t for t, _ in spans_ss):\n"
            "            failures.append(f'sqrt(SS_res/n) numerator split across baseline: {spans_ss}')\n"
            "    src_root = td_p / 'papers'\n"
            "    (src_root / 'figures').mkdir(parents=True)\n"
            "    Image.new('RGB', (200, 120), color=(44, 62, 80)).save(src_root / 'figures' / 'chart.png')\n"
            "    zh_md = (\n"
            "        '# 城市冷链优化模型\\n\\n## 摘要\\n\\n保留 A//B 双斜杠 /*注释*/ 与 */ test /*，预算 $100 与 $200，降本 **19.4%**。\\n\\n'\n"
            "        '**关键词**：冷链物流；混合整数规划；灵敏度分析\\n\\n'\n"
            "        '## 1 问题重述与分析\\n\\n考虑 $x_{ij}$、$\\\\langle x, y \\\\rangle$ 与 $\\\\sqrt{SS_{res}/n}$，由\\\\eqref{eq:1}可知核心关系（缺失引用 \\\\eqref{eq:missing}）。\\n\\n'\n"
            "        '$$\\n\\\\begin{equation}\\n\\\\frac{\\\\partial T}{\\\\partial t} + ax+b = 0 \\\\label{eq:1}\\n\\\\end{equation}\\n$$\\n\\n'\n"
            "        '表 1：范数与成本对比\\n\\n| 指标 | 表达式 |\\n| --- | --- |\\n| Norm | $\\\\|x\\\\|_1$ |\\n| 协同 | $100 与 $200 |\\n\\n'\n"
            "        '![图 1：对比](figures/chart.png)\\n\\n'\n"
            "        '## 参考文献\\n\\n'\n"
            "        '[1] 张三. 城市冷链调度优化[J]. 系统工程学报, 2024.\\n'\n"
            "        '[2] 李四. 鲁棒混合整数规划方法[J]. 运筹学学报, 2025.\\n'\n"
            "    )\n"
            "    en_md = (\n"
            "        '# Coordinated Optimization\\n\\n## Summary\\n\\nKeep A//B /*comment*/ and */ test /*; costs $100 and $200 (from $12.50 to $15.00) with **19.4%** savings.\\n\\n'\n"
            "        '**Keywords**: cold chain; MILP; sensitivity\\n\\n'\n"
            "        '## 1 Introduction\\n\\nMinimize $\\\\sqrt{SS_{res}/n}$ with $\\\\langle x, y \\\\rangle$ and $\\\\operatorname*{argmax}_x f(x)$ as shown in \\\\eqref{eq:1} and \\\\ref{tab:1} (fallback \\\\eqref{eq:ghost}).\\n\\n'\n"
            "        '$$\\n\\\\begin{equation}\\nE = mc^2 \\\\label{eq:1}\\n\\\\end{equation}\\n$$\\n\\n'\n"
            "        'Table 1: Metrics\\n\\n| Metric | Formula |\\n| --- | --- |\\n| Norm | $\\\\|x\\\\|_1$ |\\n| Cost | $100 and $200 |\\n\\n'\n"
            "        '![Figure 1: Plot](figures/chart.png)\\n\\n'\n"
            "        '## Policy Memorandum\\n\\nTO: Director\\nSUBJECT: Rollout\\n\\nDeploy **12** units.\\n\\n'\n"
            "        '## References\\n\\n'\n"
            "        '[1] Smith J. Cold chain scheduling. Operations Research, 2024.\\n'\n"
            "        '[2] Lee K. Robust MILP methods. Management Science, 2025.\\n'\n"
            "    )\n"
            "    en_zhkw_md = (\n"
            "        '# English Paper With Chinese Keywords\\n\\n## Summary\\n\\nEnglish summary text.\\n\\n'\n"
            "        '**关键词**：冷链物流；路径优化\\n\\n'\n"
            "        '## 1 Model\\n\\nSimple model $x + y = 1$.\\n'\n"
            "    )\n"
            "    zh_p = src_root / 'zh.md'\n"
            "    en_p = src_root / 'en.md'\n"
            "    en_zhkw_p = src_root / 'en_zhkw.md'\n"
            "    zh_p.write_text(zh_md, encoding='utf-8')\n"
            "    en_p.write_text(en_md, encoding='utf-8')\n"
            "    en_zhkw_p.write_text(en_zhkw_md, encoding='utf-8')\n"
            "    for tid in CONTEST_TEMPLATE_IDS:\n"
            "        out_d = td_p / f'out_{tid}'\n"
            "        b = export_markdown_to_typst(en_p if tid in {'mcm-icm', 'apmcm'} else zh_p, out_d, contest=tid, compile_pdf=False)\n"
            "        try:\n"
            "            pdf = typst.compile(b['main_typ'], root=str(out_d))\n"
            "            if pymupdf is not None and tid in {'cumcm', 'apmcm'}:\n"
            "                from cumcm_lab.paper_visual_audit import _BROKEN_REF_RE, _RAW_LABEL_TAG_RE, _RAW_LATEX_CMD_RE\n"
            "                doc_c = pymupdf.open(stream=pdf, filetype='pdf')\n"
            "                txt = '\\n'.join(p.get_text() for p in doc_c).replace('\\u3000', ' ')\n"
            "                for forbidden in ('begin equation', 'end equation', '\\\\eqref', '\\\\ref{', '(eq:missing)', '(eq:ghost)'):\n"
            "                    if forbidden in txt:\n"
            "                        failures.append(f'{tid} leaked forbidden text {forbidden!r}')\n"
            "                for rx_name, rx in (('RAW_LATEX', _RAW_LATEX_CMD_RE), ('RAW_LABEL', _RAW_LABEL_TAG_RE), ('BROKEN_REF', _BROKEN_REF_RE)):\n"
            "                    m_rx = rx.search(txt)\n"
            "                    if m_rx:\n"
            "                        failures.append(f'{tid} visual-audit {rx_name} hit: {m_rx.group(0)!r}')\n"
            "                if tid == 'cumcm':\n"
            "                    for req in ('一、', '冷链物流', 'A//B 双斜杠 /*注释*/', '*/ test /*', '$100 与 $200', '⟨', '⟩', '‖'):\n"
            "                        if req not in txt:\n"
            "                            failures.append(f'cumcm missing {req!r}')\n"
            "                    lines_txt = [ln.strip() for ln in txt.splitlines() if ln.strip()]\n"
            "                    r1 = [i for i, ln in enumerate(lines_txt) if ln.startswith('[1]')]\n"
            "                    r2 = [i for i, ln in enumerate(lines_txt) if ln.startswith('[2]')]\n"
            "                    if not r1 or not r2 or r1[0] == r2[0]:\n"
            "                        failures.append(f'cumcm references not separated: r1={r1}, r2={r2}')\n"
            "                    fonts_used = {f[3] for p in doc_c for f in p.get_fonts()}\n"
            "                    if not any(('SimHei' in fn or 'YaHei' in fn or 'Hei' in fn) for fn in fonts_used):\n"
            "                        failures.append(f'cumcm missing bold CJK fallback font in {sorted(fonts_used)}')\n"
            "                if tid == 'apmcm':\n"
            "                    for req in ('costs $100 and $200', '$12.50 to $15.00', '*/ test /*', '⟨', '⟩', '‖', 'Equation'):\n"
            "                        if req not in txt:\n"
            "                            failures.append(f'apmcm missing {req!r}')\n"
            "                    lines_txt = [ln.strip() for ln in txt.splitlines() if ln.strip()]\n"
            "                    r1 = [i for i, ln in enumerate(lines_txt) if ln.startswith('[1]')]\n"
            "                    r2 = [i for i, ln in enumerate(lines_txt) if ln.startswith('[2]')]\n"
            "                    if not r1 or not r2 or r1[0] == r2[0]:\n"
            "                        failures.append(f'apmcm references not separated: r1={r1}, r2={r2}')\n"
            "        except Exception as exc:\n"
            "            failures.append(f'template {tid}: {exc}')\n"
            "    # Verify Item 9 real compilation on APMCM with pure Chinese keywords\n"
            "    out_zhkw = td_p / 'out_apmcm_zhkw'\n"
            "    b_zhkw = export_markdown_to_typst(en_zhkw_p, out_zhkw, contest='apmcm', compile_pdf=False)\n"
            "    if not any('KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE' in w for w in b_zhkw['conversion_warnings']):\n"
            "        failures.append('apmcm pure-CJK keywords missing KEYWORDS_NON_ENGLISH_IN_ENGLISH_MODE warning')\n"
            "    try:\n"
            "        pdf_zhkw = typst.compile(b_zhkw['main_typ'], root=str(out_zhkw))\n"
            "        if pymupdf is not None:\n"
            "            txt_zhkw = '\\n'.join(p.get_text() for p in pymupdf.open(stream=pdf_zhkw, filetype='pdf'))\n"
            "            if '[KEYWORDS_TODO]' not in txt_zhkw or '冷链物流' in txt_zhkw:\n"
            "                failures.append(f'apmcm pure-CJK keywords PDF mismatch: {txt_zhkw!r}')\n"
            "    except Exception as exc:\n"
            "        failures.append(f'apmcm pure-CJK compile failed: {exc}')\n"
            "print(json.dumps({'failures': failures, 'formula_count': len(samples), 'template_count': len(CONTEST_TEMPLATE_IDS)}, ensure_ascii=False))\n"
        )

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            worker_path = td_path / "typst_worker.py"
            samples_path = td_path / "samples.json"
            worker_path.write_text(worker_script, encoding="utf-8")
            samples_path.write_text(json.dumps(_COMPETITION_MATH_SAMPLES, ensure_ascii=False), encoding="utf-8")

            for ver_label, ver_dir in runtimes:
                proc = subprocess.run(
                    [sys.executable, "-B", str(worker_path), str(ver_dir), _SRC, str(samples_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"Typst {ver_label} worker crashed: {proc.stderr}")
                result = json.loads(proc.stdout)
                self.assertEqual(
                    result["failures"],
                    [],
                    f"Typst {ver_label} real compilation failures: {result['failures']}",
                )
                self.assertGreaterEqual(result["formula_count"], 72)
                self.assertEqual(result["template_count"], 6)


if __name__ == "__main__":
    unittest.main()
