#!/usr/bin/env bash
# Turnkey macOS / Linux virtual environment installer for QIMEN (Python 3.10+).
# Usage:
#   ./install.sh                # Modeling stack (.[modeling])
#   ./install.sh --full-stack   # Full stack (.[modeling,solvers,figure-workflow])
#   ./install.sh --skip-smoke   # Skip synthetic smoke check
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FULL_STACK=0
SKIP_SMOKE=0

for arg in "$@"; do
  case "$arg" in
    --full-stack) FULL_STACK=1 ;;
    --skip-smoke) SKIP_SMOKE=1 ;;
    -h|--help)
      echo "Usage: ./install.sh [--full-stack] [--skip-smoke]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      echo "Usage: ./install.sh [--full-stack] [--skip-smoke]" >&2
      exit 2
      ;;
  esac
done

PYTHON_BIN=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      PYTHON_BIN="$(command -v "$candidate")"
      break
    fi
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "ERROR: Python 3.10+ is required. Install Python 3.10+ and re-run ./install.sh." >&2
  exit 1
fi

VENV_DIR="$ROOT/.venv"
if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

VENV_PY="$VENV_DIR/bin/python"
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=""
export QIMEN_BUNDLE_ROOT="$ROOT"
export CUMCM_BUNDLE_ROOT="$ROOT"

"$VENV_PY" -m pip install --upgrade pip
if [ "$FULL_STACK" -eq 1 ]; then
  "$VENV_PY" -m pip install -e "$ROOT[modeling,solvers,figure-workflow]"
else
  "$VENV_PY" -m pip install -e "$ROOT[modeling]"
fi
"$VENV_PY" -m pip check

"$VENV_DIR/bin/qimen" --version
"$VENV_DIR/bin/qimen" doctor
if [ "$SKIP_SMOKE" -eq 0 ]; then
  "$VENV_DIR/bin/qimen" smoke
fi

echo ""
echo "QIMEN installed into $VENV_DIR."
echo "Activate with: source \"$VENV_DIR/bin/activate\""
echo "Then run: qimen doctor --strict"
