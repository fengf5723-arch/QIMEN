"""Synthetic public smoke wrapper; implementation lives in ``cumcm_lab.qimen_smoke``."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.public_smoke
    from scripts._bootstrap import bootstrap_bundle

ROOT = bootstrap_bundle(__file__)

from cumcm_lab.qimen_smoke import main as _pkg_main, run as _pkg_run  # noqa: E402


def run(output: Path) -> dict[str, Any]:
    return _pkg_run(output, root=ROOT)


def main(argv: list[str] | None = None) -> int:
    effective = list(sys.argv[1:] if argv is None else argv)
    if "--bundle-root" not in effective and not any(tok.startswith("--bundle-root=") for tok in effective):
        effective = ["--bundle-root", str(ROOT), *effective]
    return _pkg_main(effective)


if __name__ == "__main__":
    raise SystemExit(main())
