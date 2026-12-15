"""Unit tests for declarative contest rule profiles and delegated QA/delivery rules."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from cumcm_lab import contest_profiles as cp
from cumcm_lab import delivery_check, delivery_pack, paper_check


EXPECTED_SIX_CONTESTS = (
    "apmcm",
    "cumcm",
    "mcm-icm",
    "mathorcup",
    "huaweibei",
    "huashubei",
)


class ContestProfilesRegistryTests(unittest.TestCase):
    def test_six_contests_registered_with_complete_frozen_metadata(self) -> None:
        self.assertEqual(tuple(cp.CONTEST_PROFILES.keys()), EXPECTED_SIX_CONTESTS)
        self.assertEqual(
            cp.DELIVERY_SUPPORTED_CONTESTS,
            ("apmcm", "cumcm", "mcm-icm", "mathorcup"),
        )
        self.assertEqual(delivery_pack.SUPPORTED_CONTESTS, cp.DELIVERY_SUPPORTED_CONTESTS)

        for cid, profile in cp.CONTEST_PROFILES.items():
            self.assertIsInstance(profile, cp.ContestProfile)
            self.assertEqual(profile.contest_id, cid)
            self.assertTrue(profile.display_name)
            self.assertIn(cid, profile.aliases)
            self.assertIn(profile.language, ("en", "zh"))
            self.assertEqual(profile.english_only, profile.language == "en")
            self.assertIn(
                profile.book_page_policy,
                ("apmcm_m_marker", "publisher_cite_page", "none"),
            )
            self.assertIn(
                profile.ai_declaration_policy,
                ("after_references_required", "placeholder_warning", "none"),
            )
            self.assertTrue(profile.placeholder_team_tokens, f"{cid} missing placeholder tokens")
            self.assertNotIn(
                "0000",
                profile.placeholder_team_tokens,
                "Bare '0000' must not be a substring placeholder token (collides with 0.0000/10000)",
            )
            with self.assertRaises(FrozenInstanceError):
                profile.display_name = "Mutated"  # type: ignore[misc]

    def test_specific_contest_policy_contracts(self) -> None:
        apmcm = cp.CONTEST_PROFILES["apmcm"]
        self.assertEqual(apmcm.language, "en")
        self.assertTrue(apmcm.english_only)
        self.assertEqual(apmcm.default_max_body_pages, 25)
        self.assertIsNone(apmcm.default_max_total_pages)
        self.assertTrue(apmcm.recommends_toc)
        self.assertEqual(apmcm.book_page_policy, "apmcm_m_marker")
        self.assertEqual(apmcm.ai_declaration_policy, "placeholder_warning")
        self.assertIn("APMCM0000", apmcm.placeholder_team_tokens)

        mcm = cp.CONTEST_PROFILES["mcm-icm"]
        self.assertEqual(mcm.language, "en")
        self.assertTrue(mcm.english_only)
        self.assertIsNone(mcm.default_max_body_pages)
        self.assertEqual(mcm.default_max_total_pages, 25)
        self.assertFalse(mcm.recommends_toc)
        self.assertEqual(mcm.book_page_policy, "none")
        self.assertEqual(mcm.ai_declaration_policy, "placeholder_warning")
        self.assertIn("MCM0000", mcm.placeholder_team_tokens)

        mc = cp.CONTEST_PROFILES["mathorcup"]
        self.assertEqual(mc.language, "zh")
        self.assertFalse(mc.english_only)
        self.assertEqual(mc.default_max_body_pages, 30)
        self.assertIsNone(mc.default_max_total_pages)
        self.assertTrue(mc.recommends_toc)
        self.assertEqual(mc.book_page_policy, "publisher_cite_page")
        self.assertEqual(mc.ai_declaration_policy, "after_references_required")
        self.assertIn("MC0000", mc.placeholder_team_tokens)

        for zh_cid, expected_tok in (
            ("cumcm", "T0000"),
            ("huaweibei", "GMCM0000"),
            ("huashubei", "HSB0000"),
        ):
            prof = cp.CONTEST_PROFILES[zh_cid]
            self.assertEqual(prof.language, "zh")
            self.assertFalse(prof.english_only)
            self.assertFalse(prof.recommends_toc)
            self.assertEqual(prof.book_page_policy, "none")
            self.assertEqual(prof.ai_declaration_policy, "none")
            self.assertIn(expected_tok, prof.placeholder_team_tokens)

    def test_contest_profiles_module_is_stdlib_only(self) -> None:
        src_path = Path(cp.__file__).resolve()
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(
                        alias.name.startswith("cumcm_lab"),
                        f"contest_profiles must not import internal module {alias.name}",
                    )
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(
                    node.level,
                    0,
                    f"contest_profiles must not use relative imports (line {node.lineno})",
                )
                self.assertFalse(
                    (node.module or "").startswith("cumcm_lab"),
                    f"contest_profiles must not import from {node.module}",
                )


class ContestNormalizationAndNamingTests(unittest.TestCase):
    def test_alias_normalization_and_acronym_collision_safety(self) -> None:
        cases = [
            ("apmcm", "apmcm"),
            ("APMCM", "apmcm"),
            ("2026 APMCM", "apmcm"),
            ("apmcm2026", "apmcm"),
            ("亚太杯", "apmcm"),
            ("亚太地区大学生数学建模竞赛", "apmcm"),
            ("cumcm", "cumcm"),
            ("2026 CUMCM", "cumcm"),
            ("cumcm2026", "cumcm"),
            ("国赛", "cumcm"),
            ("高教社杯", "cumcm"),
            ("全国大学生数学建模竞赛", "cumcm"),
            ("mcm-icm", "mcm-icm"),
            ("mcm_icm", "mcm-icm"),
            ("MCM/ICM", "mcm-icm"),
            ("MCM", "mcm-icm"),
            ("ICM", "mcm-icm"),
            ("2026 MCM/ICM", "mcm-icm"),
            ("COMAP", "mcm-icm"),
            ("美赛", "mcm-icm"),
            ("mathorcup", "mathorcup"),
            ("MathorCup", "mathorcup"),
            ("2026 MathorCup", "mathorcup"),
            ("Mathor杯", "mathorcup"),
            ("huaweibei", "huaweibei"),
            ("HuaweiBei", "huaweibei"),
            ("GMCM", "huaweibei"),
            ("2026 GMCM", "huaweibei"),
            ("NPMCM", "huaweibei"),
            ("华为杯", "huaweibei"),
            ("研赛", "huaweibei"),
            ("中国研究生数学建模竞赛", "huaweibei"),
            ("huashubei", "huashubei"),
            ("HuashuBei", "huashubei"),
            ("HuashuCup", "huashubei"),
            ("CMCM", "huashubei"),
            ("华数杯", "huashubei"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(cp.normalize_contest_name(raw), expected)
                self.assertEqual(paper_check._normalize_contest_name(raw), expected)
                self.assertEqual(delivery_check._normalize_contest(raw), expected)
                prof = cp.get_contest_profile(raw)
                self.assertIsNotNone(prof)
                assert prof is not None
                self.assertEqual(prof.contest_id, expected)

    def test_empty_and_unknown_contest_fallbacks(self) -> None:
        self.assertIsNone(cp.normalize_contest_name(None))
        self.assertIsNone(cp.normalize_contest_name(""))
        self.assertIsNone(cp.normalize_contest_name("   "))
        self.assertEqual(cp.normalize_contest_name(None, default="apmcm"), "apmcm")
        self.assertEqual(cp.normalize_contest_name("", default="apmcm"), "apmcm")
        self.assertIsNone(paper_check._normalize_contest_name(None))
        self.assertIsNone(paper_check._normalize_contest_name("   "))
        self.assertEqual(delivery_check._normalize_contest(""), "apmcm")
        self.assertEqual(delivery_check._normalize_contest("   "), "apmcm")

        self.assertEqual(cp.normalize_contest_name("Custom_Regional_Cup"), "custom-regional-cup")
        self.assertIsNone(cp.get_contest_profile("Custom_Regional_Cup"))
        self.assertIsNone(cp.get_contest_profile(None))

    def test_format_official_filenames_and_ai_declaration_labels(self) -> None:
        self.assertEqual(
            cp.format_official_filenames("APMCM", "b", "26311360"),
            {
                "paper_pdf": "Bapmcm26311360.pdf",
                "support_zip": "Bapmcm26311360fj.zip",
                "ai_pdf": "Bapmcm26311360ai.pdf",
            },
        )
        self.assertEqual(
            cp.format_official_filenames("MCM/ICM", "C", "2611111"),
            {
                "paper_pdf": "2611111.pdf",
                "support_zip": "2611111_support.zip",
                "ai_pdf": "2611111_ai.pdf",
            },
        )
        for cid in ("cumcm", "mathorcup", "huaweibei", "huashubei"):
            with self.subTest(contest=cid):
                expected = {
                    "paper_pdf": "T2026_A.pdf",
                    "support_zip": "T2026_A_support.zip",
                    "ai_pdf": "T2026_A_ai.pdf",
                }
                self.assertEqual(cp.format_official_filenames(cid, "A", "T2026"), expected)
                self.assertEqual(delivery_pack._official_filenames(cid, "A", "T2026"), expected)

        # Input sanitization & fallback defaults
        self.assertEqual(
            cp.format_official_filenames("", "!!!", "   "),
            {
                "paper_pdf": "Aapmcm0000.pdf",
                "support_zip": "Aapmcm0000fj.zip",
                "ai_pdf": "Aapmcm0000ai.pdf",
            },
        )

        # AI declaration TeX uses profile display_name
        for raw, expected_banner in (
            ("apmcm", "2026 APMCM AI Usage Declaration"),
            ("mcm", "2026 MCM/ICM AI Usage Declaration"),
            ("cumcm", "2026 CUMCM AI Usage Declaration"),
            ("mathorcup", "2026 MathorCup AI Usage Declaration"),
            ("华为杯", "2026 HuaweiBei AI Usage Declaration"),
            ("华数杯", "2026 HuashuBei AI Usage Declaration"),
        ):
            tex = delivery_pack.render_ai_declaration_tex(contest=raw, contest_year="2026")
            self.assertIn(expected_banner, tex)


class TexContestDetectionTests(unittest.TestCase):
    def test_detect_all_six_contests_from_documentclass_macros_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Filename detection
            self.assertEqual(cp.detect_contest_from_tex("", root / "Bapmcm26311360.tex"), "apmcm")
            self.assertEqual(cp.detect_contest_from_tex("", root / "mathorcup_2026.tex"), "mathorcup")
            self.assertEqual(cp.detect_contest_from_tex("", root / "cumcm_paper.tex"), "cumcm")
            self.assertEqual(cp.detect_contest_from_tex("", root / "mcm_icm_2611111.tex"), "mcm-icm")
            self.assertEqual(cp.detect_contest_from_tex("", root / "huaweibei_q1.tex"), "huaweibei")
            self.assertEqual(cp.detect_contest_from_tex("", root / "gmcm_2026.tex"), "huaweibei")
            self.assertEqual(cp.detect_contest_from_tex("", root / "huashubei_a.tex"), "huashubei")

            # Documentclass / package detection without cross-acronym false positives
            self.assertEqual(
                cp.detect_contest_from_tex(r"\documentclass{apmcmthesis}\begin{document}x\end{document}"),
                "apmcm",
            )
            self.assertEqual(
                cp.detect_contest_from_tex(
                    r"\documentclass{cumcmthesis}\baominghao{20260001}\begin{document}x\end{document}"
                ),
                "cumcm",
            )
            self.assertEqual(
                cp.detect_contest_from_tex(r"\documentclass{mcmthesis}\begin{document}x\end{document}"),
                "mcm-icm",
            )
            self.assertEqual(
                cp.detect_contest_from_tex(r"\documentclass{gmcmthesis}\begin{document}x\end{document}"),
                "huaweibei",
            )
            self.assertEqual(
                cp.detect_contest_from_tex(r"\documentclass{cmcmthesis}\begin{document}x\end{document}"),
                "huashubei",
            )
            self.assertEqual(
                cp.detect_contest_from_tex(r"\newcommand{\papertrack}{B}\begin{document}x\end{document}"),
                "mathorcup",
            )

            # \contestname{...} disambiguates MCM/ICM vs APMCM even when \teamcontrolnumber is shared
            mcm_tex = (
                r"\documentclass{article}"
                r"\newcommand{\contestname}{MCM}"
                r"\newcommand{\problemchosen}{C}"
                r"\newcommand{\teamcontrolnumber}{2611111}"
                r"\begin{document}Body\end{document}"
            )
            self.assertEqual(cp.detect_contest_from_tex(mcm_tex, root / "main.tex"), "mcm-icm")
            self.assertFalse(paper_check._is_apmcm(mcm_tex, root / "main.tex"))

            apmcm_tex = (
                r"\documentclass{article}"
                r"\newcommand{\contestname}{APMCM}"
                r"\newcommand{\problemchosen}{B}"
                r"\newcommand{\teamcontrolnumber}{26311360}"
                r"\begin{document}Body\end{document}"
            )
            self.assertEqual(cp.detect_contest_from_tex(apmcm_tex, root / "main.tex"), "apmcm")
            self.assertTrue(paper_check._is_apmcm(apmcm_tex, root / "main.tex"))

            # Commented-out macros do not trigger false contest detection
            commented = (
                "% \\documentclass{apmcmthesis}\n"
                "% \\newcommand{\\papertrack}{A}\n"
                "\\documentclass{article}\n\\begin{document}Plain\\end{document}\n"
            )
            self.assertIsNone(cp.detect_contest_from_tex(commented, root / "main.tex"))

            # Non-test parent folder fallback works, while test_* parent folders are ignored
            proj_tex = root / "apmcm_2026_proj" / "paper" / "main.tex"
            self.assertEqual(cp.detect_contest_from_tex(r"\documentclass{article}", proj_tex), "apmcm")
            pytest_dir_tex = root / "test_apmcm_fixture0" / "main.tex"
            self.assertIsNone(cp.detect_contest_from_tex(r"\documentclass{article}", pytest_dir_tex))


class DelegatedChecksCompatibilityTests(unittest.TestCase):
    def test_placeholder_tokens_and_no_false_positive_on_decimal_zeros(self) -> None:
        self.assertTrue(cp.has_placeholder_team_token(r"\teamnumber{GMCM0000}", "huaweibei"))
        self.assertTrue(cp.has_placeholder_team_token(r"\teamnumber{HSB0000}", "huashubei"))
        self.assertTrue(cp.has_placeholder_team_token(r"\teamcontrolnumber{MCM0000}", "mcm-icm"))
        self.assertFalse(cp.has_placeholder_team_token("RMSE = 0.0000 across 10000 trials", None))
        self.assertFalse(cp.has_placeholder_team_token("RMSE = 0.0000 across 10000 trials", "apmcm"))

    def test_delegated_book_page_and_ai_declaration_policies_in_run_paper_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # A book entry with [M] and 出版社 but no page number:
            # - cumcm / huaweibei / huashubei / mcm-icm -> no book page error
            # - apmcm -> [M] missing page error
            # - mathorcup -> publisher cite page error + missing AI declaration error
            tex_path = root / "paper.tex"
            tex_path.write_text(
                "\\documentclass{article}\n"
                "\\newcommand{\\teamnumber}{20268888}\n"
                "\\begin{document}\n"
                "\\section{Introduction}\n"
                "See \\cite{bk1}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{bk1} Author A. Optimization Theory[M]. Beijing: 科学出版社, 2022.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                paper_check.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
            ):
                for neutral_contest in ("cumcm", "huaweibei", "huashubei"):
                    rep = paper_check.run_paper_check(tex_path, contest=neutral_contest)
                    self.assertEqual(rep["contest"], neutral_contest)
                    self.assertEqual(rep["errors"], [], msg=(neutral_contest, rep))
                    self.assertEqual(rep["warnings"], [], msg=(neutral_contest, rep))

                rep_mcm = paper_check.run_paper_check(tex_path, contest="MCM/ICM")
                self.assertEqual(rep_mcm["contest"], "mcm-icm")
                self.assertEqual(rep_mcm["errors"], [])
                self.assertTrue(
                    any("AI Usage Declaration" in w for w in rep_mcm["warnings"]),
                    rep_mcm["warnings"],
                )

                rep_ap = paper_check.run_paper_check(tex_path, contest="2026 APMCM")
                self.assertEqual(rep_ap["contest"], "apmcm")
                self.assertTrue(any("bk1" in e for e in rep_ap["errors"]), rep_ap["errors"])

                rep_mc = paper_check.run_paper_check(tex_path, contest="MathorCup")
                self.assertEqual(rep_mc["contest"], "mathorcup")
                self.assertTrue(any("页码" in e for e in rep_mc["errors"]), rep_mc["errors"])
                self.assertTrue(any("AI 使用声明" in e for e in rep_mc["errors"]), rep_mc["errors"])

    def test_delivery_check_qa_problem_accepts_normalized_contest_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "paper.pdf"
            pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            pdf_sha = delivery_check.file_hash(pdf)
            qa_payload = {
                "workflow": "paper_qa",
                "status": "PASS",
                "contest": "2026 MCM/ICM",
                "pdf_sha256": pdf_sha,
                "stage_summary": {"visual_audit": "PASS"},
            }
            self.assertIsNone(delivery_check.qa_problem(qa_payload, pdf, None, "mcm"))
            self.assertIsNotNone(delivery_check.qa_problem(qa_payload, pdf, None, "apmcm"))

    def test_dynamic_contest_profile_json_and_config_override_in_paper_check_and_delivery(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "outputs").mkdir()
            (root / "paper").mkdir()
            cfg_path = root / "outputs" / "contest-profile.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "contest_id": "custom2026",
                        "display_name": "CustomCup 2026",
                        "language": "en",
                        "english_only": True,
                        "default_max_body_pages": 18,
                        "default_max_total_pages": 24,
                        "recommends_toc": True,
                        "placeholder_team_tokens": ["CUST0000"],
                        "book_page_policy": "apmcm_m_marker",
                        "ai_declaration_policy": "after_references_required",
                        "paper_pdf_template": "{problem}_custom_{team}.pdf",
                    }
                ),
                encoding="utf-8",
            )
            prof = cp.resolve_contest_profile(project_root=root / "paper")
            self.assertIsNotNone(prof)
            assert prof is not None
            self.assertEqual(prof.contest_id, "custom2026")
            self.assertEqual(prof.display_name, "CustomCup 2026")
            self.assertTrue(prof.english_only)
            self.assertEqual(prof.default_max_body_pages, 18)
            self.assertEqual(prof.default_max_total_pages, 24)
            self.assertTrue(prof.recommends_toc)
            self.assertEqual(prof.placeholder_team_tokens, ("CUST0000",))
            self.assertEqual(prof.book_page_policy, "apmcm_m_marker")
            self.assertEqual(prof.ai_declaration_policy, "after_references_required")
            self.assertEqual(prof.format_official_filenames("B", "9001")["paper_pdf"], "B_custom_9001.pdf")

            # Explicit --contest-config overrides built-in APMCM limits and naming
            explicit_cfg = root / "override.json"
            explicit_cfg.write_text(
                json.dumps({"contest_id": "apmcm", "default_max_body_pages": 20, "paper_pdf_template": "NEW_{problem}_{team}.pdf"}),
                encoding="utf-8",
            )
            ov_prof = cp.resolve_contest_profile("apmcm", config_path=explicit_cfg, max_body_pages=15)
            assert ov_prof is not None
            self.assertEqual(ov_prof.default_max_body_pages, 15)
            self.assertEqual(ov_prof.format_official_filenames("A", "1234")["paper_pdf"], "NEW_A_1234.pdf")

            # Verify paper_check honors dynamic contest-profile.json (book_page_policy + ai_declaration_policy + placeholder)
            tex = root / "paper" / "draft.tex"
            tex.write_text(
                "\\documentclass{article}\n\\newcommand{\\teamnumber}{CUST0000}\n\\begin{document}\n"
                "See \\cite{bk1}.\n\\begin{thebibliography}{9}\n"
                "\\bibitem{bk1} Smith J. Book[M]. NY: Springer, 2024.\n\\end{thebibliography}\n\\end{document}\n",
                encoding="utf-8",
            )
            with mock.patch.object(paper_check.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")):
                rep = paper_check.run_paper_check(tex)
            self.assertEqual(rep["contest"], "custom2026")
            self.assertTrue(any("bk1" in e for e in rep["errors"]), rep["errors"])
            self.assertTrue(any("AI 使用声明" in e for e in rep["errors"]), rep["errors"])
            self.assertTrue(any("placeholder" in w.lower() for w in rep["warnings"]), rep["warnings"])

            # Verify delivery_pack honors dynamic paper_pdf_template via --contest-config
            import pymupdf
            pdf = root / "paper" / "draft.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((72, 100), "Custom contest delivery test.")
                doc.save(pdf)
            pack = delivery_pack.build_delivery_pack(
                root, contest="apmcm", contest_config=explicit_cfg, problem_code="C", team_number="7788",
                paper_pdf=pdf, output_dir=root / "out_dyn",
            )
            self.assertEqual(pack["status"], "PASS", pack["findings"])
            pdf_deliv = next(d for d in pack["deliverables"] if d["role"] == "paper_pdf")
            self.assertEqual(pdf_deliv["filename"], "NEW_C_7788.pdf")

    def test_english_only_blocks_cjk_for_custom_and_mcm_icm_and_delivery_default_contest(self) -> None:
        import io
        import json
        from contextlib import redirect_stdout
        import pymupdf
        from cumcm_lab import qimen_doctor

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "outputs").mkdir()
            (root / "paper").mkdir()
            (root / "outputs" / "contest-profile.json").write_text(
                json.dumps({"contest_id": "custom_en", "english_only": True, "max_body_pages": 5}),
                encoding="utf-8",
            )
            tex = root / "paper" / "draft.tex"
            tex.write_text("\\documentclass{article}\n\\begin{document}\nHello world.\n\\end{document}\n", encoding="utf-8")
            pdf = root / "paper" / "draft.pdf"
            with pymupdf.open() as doc:
                doc.new_page(width=595.28, height=841.89).insert_text((72, 100), "English body 中文测试泄漏", fontname="china-s")
                doc.save(pdf)
            with mock.patch.object(paper_check.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")):
                rep_custom = paper_check.run_paper_check(tex, pdf=pdf)
                rep_mcm = paper_check.run_paper_check(tex, pdf=pdf, contest="mcm-icm")
            self.assertEqual(rep_custom["status"], "FAIL")
            self.assertTrue(any("Chinese text" in e for e in rep_custom["errors"]), rep_custom["errors"])
            self.assertEqual(rep_mcm["status"], "FAIL")
            self.assertTrue(any("Chinese text" in e for e in rep_mcm["errors"]), rep_mcm["errors"])

            # delivery pack omitting --contest must inherit contest-profile.json=cumcm cleanly without APMCM filename pollution
            cumcm_root = root / "cumcm_proj"
            (cumcm_root / "outputs").mkdir(parents=True)
            (cumcm_root / "paper").mkdir(parents=True)
            (cumcm_root / "outputs" / "contest-profile.json").write_text(json.dumps({"contest_id": "cumcm"}), encoding="utf-8")
            cpdf = cumcm_root / "paper" / "main.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((72, 100), "CUMCM test paper.")
                doc.save(cpdf)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = delivery_pack.main([
                    "pack", "--project", str(cumcm_root), "--problem-code", "A", "--team-number", "20260001",
                    "--paper-pdf", str(cpdf), "--output-dir", str(cumcm_root / "out_cumcm"), "--json",
                ])
            self.assertEqual(rc, 0, buf.getvalue())
            packed = json.loads(buf.getvalue())
            self.assertEqual(packed["contest"], "cumcm")
            by_role = {d["role"]: d["filename"] for d in packed["deliverables"]}
            self.assertEqual(by_role["paper_pdf"], "20260001_A.pdf")
            self.assertEqual(by_role["support_zip"], "20260001_A_support.zip")

            # qimen_doctor --json and --strict contracts
            ok_rep = {
                "CORE_READY": "PASS", "MODELING_READY": "PASS", "VALIDATION_READY": "PASS",
                "FIGURE_READY": "PASS", "PUBLICATION_READY": "PASS", "QIMEN_RUNTIME_ORIGIN": "PASS",
                "runtime_origin": {}, "findings": [],
            }
            warn_rep = {**ok_rep, "PUBLICATION_READY": "PARTIAL"}
            finding_rep = {**ok_rep, "findings": [{"id": "TEST", "severity": "WARN"}]}
            for flags, rep_obj, want_rc, want_json in (
                (["--json"], ok_rep, 0, True),
                (["--strict"], ok_rep, 0, False),
                (["--strict", "--json"], ok_rep, 0, True),
                (["--strict"], warn_rep, 1, False),
                (["--strict"], finding_rep, 1, False),
                ([], warn_rep, 0, False),
            ):
                out_buf = io.StringIO()
                with redirect_stdout(out_buf):
                    got = qimen_doctor.main(flags, runner=lambda _r=None, _o=rep_obj: _o)
                self.assertEqual(got, want_rc, (flags, out_buf.getvalue()))
                if want_json:
                    self.assertEqual(json.loads(out_buf.getvalue())["CORE_READY"], "PASS")
                else:
                    self.assertIn("CORE_READY = PASS", out_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
