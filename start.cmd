@echo off
if not exist "%~dp0.venv\Scripts\qimen.exe" call "%~dp0install.cmd"
if errorlevel 1 exit /b %errorlevel%
cd /d "%~dp0"
set "PATH=%~dp0.venv\Scripts;%PATH%"
set "QIMEN_BUNDLE_ROOT=%~dp0"
set "CUMCM_BUNDLE_ROOT=%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
where perl >nul 2>&1
if errorlevel 1 (
  if exist "C:\Program Files\Git\usr\bin\perl.exe" set "PATH=C:\Program Files\Git\usr\bin;%PATH%"
)
where perl >nul 2>&1
if errorlevel 1 (
  if exist "C:\msys64\usr\bin\perl.exe" set "PATH=C:\msys64\usr\bin;%PATH%"
)
cmd /k qimen --help
