"""Build hook to embed lightweight runtime schemas and templates into wheels.

Editable installs (``pip install -e .``) read directly from the repository root
with zero file duplication. Standard wheel/sdist builds copy only the minimal
JSON schemas, figure reference catalogs, and typesetter templates into
``cumcm_lab/_bundled_data/`` so standalone ``pip install qimen`` works offline.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

_REPO_ROOT = Path(__file__).resolve().parent
_RUNTIME_ASSET_DIRS: tuple[Path, ...] = (
    Path("schemas"),
    Path("references") / "figures",
    Path("templates") / "qimen",
    Path("templates") / "conference",
    Path(".agents") / "skills" / "qimen-typesetter" / "assets" / "templates",
)
_RUNTIME_ASSET_FILES: tuple[Path, ...] = (
    Path(".agents") / "skills" / "qimen-typesetter" / "scripts" / "latex" / "latex_runtime.py",
)


class _BuildPyWithBundledData(_build_py):
    def run(self) -> None:
        super().run()
        if getattr(self, "editable_mode", False):
            return
        dest_root = Path(self.build_lib) / "cumcm_lab" / "_bundled_data"
        for rel_dir in _RUNTIME_ASSET_DIRS:
            src_dir = _REPO_ROOT / rel_dir
            if not src_dir.is_dir():
                continue
            for src_file in sorted(src_dir.rglob("*")):
                if not src_file.is_file() or "__pycache__" in src_file.parts:
                    continue
                if src_file.suffix in {".pyc", ".pyo"}:
                    continue
                dst_file = dest_root / src_file.relative_to(_REPO_ROOT)
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
        for rel_file in _RUNTIME_ASSET_FILES:
            src_file = _REPO_ROOT / rel_file
            if src_file.is_file():
                dst_file = dest_root / rel_file
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)


setup(cmdclass={"build_py": _BuildPyWithBundledData})
