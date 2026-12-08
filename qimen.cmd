@echo off
setlocal
if not exist "%~dp0.venv\Scripts\qimen.exe" (
  echo QIMEN is not installed. Run install.cmd first.
  exit /b 1
)
set "QIMEN_BUNDLE_ROOT=%~dp0"
set "CUMCM_BUNDLE_ROOT=%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
where perl >nul 2>&1
if errorlevel 1 (
  if exist "C:\Program Files\Git\usr\bin\perl.exe" set "PATH=C:\Program Files\Git\usr\bin;%PATH%"
)
where perl >nul 2>&1
if errorlevel 1 (
  if exist "C:\msys64\usr\bin\perl.exe" set "PATH=C:\msys64\usr\bin;%PATH%"
)
"%~dp0.venv\Scripts\qimen.exe" %*
exit /b %errorlevel%
