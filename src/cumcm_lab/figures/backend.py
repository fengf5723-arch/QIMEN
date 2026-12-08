"""Explicit scientific-figure backend discovery and optional smoke probes."""

from __future__ import annotations

import json
from importlib.util import find_spec
import os
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class BackendStatus:
    backend: str
    available: bool
    executable: str | None
    version: str | None
    detail: str


def _first_existing(paths: Iterable[Path]) -> Path | None:
    for path in paths:
        if path.is_file():
            return path
    return None


def find_matlab() -> Path | None:
    on_path = shutil.which("matlab")
    if on_path:
        return Path(on_path)
    candidates: list[Path] = []
    for drive in ("C:", "D:", "E:"):
        root = Path(f"{drive}\\Program Files\\MATLAB")
        if root.is_dir():
            candidates.extend(sorted(root.glob("R*/bin/matlab.exe"), reverse=True))
    return _first_existing(candidates)


def find_drawio() -> Path | None:
    for name in ("drawio", "draw.io"):
        found = shutil.which(name)
        if found:
            return Path(found)
    candidates = [
        Path("C:/Program Files/draw.io/draw.io.exe"),
        Path("C:/Program Files (x86)/draw.io/draw.io.exe"),
    ]
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(Path(local_appdata) / "Programs" / "draw.io" / "draw.io.exe")
    return _first_existing(candidates)


def origin_status() -> BackendStatus:
    """Check the external Python bridge and COM registration without launching Origin."""
    if os.name != "nt":
        return BackendStatus("origin", False, None, None, "Origin desktop automation requires Windows")
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Origin.Application\CLSID") as key:
            clsid = winreg.QueryValueEx(key, None)[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32") as key:
            server = winreg.QueryValueEx(key, None)[0]
    except OSError:
        return BackendStatus("origin", False, None, None, "未发现 Origin/OriginPro 桌面自动化服务")
    missing = [pkg for pkg in ("originpro", "OriginExt", "pandas") if find_spec(pkg) is None]
    if missing:
        return BackendStatus("origin", False, server, None, "缺少 " + ", ".join(missing) + '；请在当前环境安装 QIMEN 的 [origin] 可选依赖')
    return BackendStatus("origin", True, server, None, "Desktop and Python bridge detected; export not yet exercised")


def detect_backends() -> dict[str, BackendStatus]:
    try:
        import matplotlib

        matplotlib_status = BackendStatus(
            "matplotlib", True, None, matplotlib.__version__, "Python package import succeeded"
        )
    except Exception as exc:
        matplotlib_status = BackendStatus(
            "matplotlib", False, None, None, f"import failed: {type(exc).__name__}: {exc}"
        )
    matlab = find_matlab()
    drawio = find_drawio()
    return {
        "matplotlib": matplotlib_status,
        "origin": origin_status(),
        "matlab": BackendStatus(
            "matlab",
            matlab is not None,
            str(matlab) if matlab else None,
            None,
            "executable discovered; run an explicit smoke probe before production"
            if matlab
            else "executable not discovered",
        ),
        "drawio": BackendStatus(
            "drawio",
            drawio is not None,
            str(drawio) if drawio else None,
            None,
            "CLI discovered" if drawio else "CLI not discovered in PATH or standard locations",
        ),
        "academic_svg": BackendStatus(
            "academic_svg",
            True,
            None,
            "1",
            "deterministic editable-SVG scene renderer available",
        ),
    }


def run_matlab_smoke(executable: Path | None = None, timeout_seconds: int = 180) -> BackendStatus:
    matlab = executable or find_matlab()
    if matlab is None:
        return BackendStatus("matlab", False, None, None, "executable not discovered")
    with tempfile.TemporaryDirectory(prefix="cumcm-matlab-figure-") as directory:
        output = Path(directory) / "smoke.png"
        escaped = str(output).replace("'", "''")
        expression = (
            "disp(['MATLAB_RELEASE=' version('-release')]);"
            "disp(['MATLAB_VERSION=' version]);"
            "f=figure('Visible','off');plot(1:3,[1 4 9]);"
            f"exportgraphics(f,'{escaped}','Resolution',150);close(f);"
            f"assert(isfile('{escaped}'));disp('MATLAB_FIGURE_SMOKE=PASS');"
        )
        completed = subprocess.run(
            [str(matlab), "-batch", expression],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
        combined = (completed.stdout + "\n" + completed.stderr).strip()
        release = None
        for line in combined.splitlines():
            if line.startswith("MATLAB_RELEASE="):
                release = line.split("=", 1)[1].strip()
        passed = completed.returncode == 0 and output.is_file()
        return BackendStatus(
            "matlab",
            passed,
            str(matlab),
            release,
            combined[-1200:] if combined else f"exit code {completed.returncode}",
        )


def write_backend_report(path: Path, statuses: dict[str, BackendStatus]) -> Path:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite backend report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    value = {
        "schema_version": 1,
        "backends": {name: asdict(status) for name, status in sorted(statuses.items())},
    }
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
