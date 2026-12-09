"""Verify that a built QIMEN wheel runs standalone outside any repository checkout."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="qimen-wheel-iso-", ignore_cleanup_errors=True) as td:
        td_path = Path(td)
        try:
            import build  # noqa: F401
        except ModuleNotFoundError:
            from setuptools import build_meta

            build_meta.build_wheel(str(td_path))
        else:
            cmd = [sys.executable, "-m", "build", "--wheel", "--outdir", str(td_path)]
            try:
                import setuptools  # noqa: F401
            except ModuleNotFoundError:
                pass
            else:
                cmd.insert(4, "--no-isolation")
            subprocess.check_call(cmd, cwd=str(ROOT))
        wheels = sorted(td_path.glob("*.whl"))
        if not wheels:
            raise RuntimeError("No wheel produced by python -m build --wheel")
        whl = wheels[0]

        site_dir = td_path / "site_packages"
        with zipfile.ZipFile(whl) as zf:
            names = zf.namelist()
            assert any("_bundled_data/schemas/project-state.schema.json" in n for n in names), "Missing packaged schemas"
            assert any(
                "_bundled_data/.agents/skills/qimen-typesetter/assets/templates/typst/apmcm/template.typ" in n
                for n in names
            ), "Missing packaged Typst templates"
            assert any(
                "_bundled_data/templates/qimen/project.json" in n for n in names
            ), "Missing packaged qimen project template"
            assert any(
                "_bundled_data/templates/conference/ieee_conference.tex" in n for n in names
            ), "Missing packaged conference template"
            zf.extractall(site_dir)

        env = {k: v for k, v in os.environ.items() if "QIMEN" not in k and "CUMCM" not in k}
        env["PYTHONPATH"] = str(site_dir)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"

        raw_doc = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys; sys.argv=['qimen','doctor','--json']; from cumcm_lab.qimen_cli import main; raise SystemExit(main())",
            ],
            cwd=str(td_path),
            env=env,
            text=True,
            encoding="utf-8",
        )
        doctor = json.loads(raw_doc)
        assert doctor["CORE_READY"] == "PASS", doctor
        assert doctor["VALIDATION_READY"] == "PASS", doctor
        assert doctor["QIMEN_RUNTIME_ORIGIN"] == "PASS", doctor
        assert doctor["install_mode"] == "wheel", doctor
        assert not doctor["findings"], doctor["findings"]

        iso_proj = td_path / "iso_proj"
        for argv_list in (
            ["qimen", "--version"],
            ["qimen", "manifest", "--help"],
            ["qimen", "paper", "deai", "--help"],
            ["qimen", "paper", "visual-audit", "--help"],
            ["qimen", "report", "--help"],
            ["qimen", "project", "init", "--project", str(iso_proj)],
        ):
            subprocess.check_call(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    f"import sys; sys.argv={argv_list!r}; from cumcm_lab.qimen_cli import main; raise SystemExit(main())",
                ],
                cwd=str(td_path),
                env=env,
            )
        assert (iso_proj / "qimen-project.json").is_file(), "Missing qimen-project.json from isolated init"
        assert (iso_proj / "materials.json").is_file(), "Missing materials.json from isolated init"

        print(f"[OK] Standalone wheel isolation passed: {whl.name} (mode={doctor['install_mode']}, findings=0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
