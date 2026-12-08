@echo off
setlocal
set "PYTHONPATH=%~dp0src"
set "PYTHONDONTWRITEBYTECODE=1"
set "QIMEN_BUNDLE_ROOT=%~dp0"
python -m cumcm_lab.thesis %*
exit /b %errorlevel%
