param(
    [switch]$SkipSmoke,
    [switch]$FullStack
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe" }
}
function Resolve-LatexBin {
    $cmd = Get-Command xelatex -ErrorAction SilentlyContinue
    if ($cmd -and (Test-Path -LiteralPath $cmd.Source)) {
        return (Split-Path -Parent (Resolve-Path -LiteralPath $cmd.Source).Path)
    }
    $candidates = [System.Collections.Generic.List[string]]::new()
    if ($env:LOCALAPPDATA) {
        $candidates.Add((Join-Path $env:LOCALAPPDATA 'Programs\MiKTeX\miktex\bin\x64\xelatex.exe'))
    }
    if ($env:ProgramFiles) {
        $candidates.Add((Join-Path $env:ProgramFiles 'MiKTeX\miktex\bin\x64\xelatex.exe'))
    }
    foreach ($drive in @('C:', 'D:')) {
        $tlRoot = Join-Path $drive 'texlive'
        if (Test-Path -LiteralPath $tlRoot) {
            Get-ChildItem -LiteralPath $tlRoot -Directory -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending |
                ForEach-Object {
                    $candidates.Add((Join-Path $_.FullName 'bin\windows\xelatex.exe'))
                }
        }
    }
    foreach ($exe in $candidates) {
        if (Test-Path -LiteralPath $exe) {
            return (Split-Path -Parent (Resolve-Path -LiteralPath $exe).Path)
        }
    }
    return ''
}
function Resolve-PerlBin {
    $cmd = Get-Command perl -ErrorAction SilentlyContinue
    if ($cmd -and (Test-Path -LiteralPath $cmd.Source)) {
        return (Split-Path -Parent (Resolve-Path -LiteralPath $cmd.Source).Path)
    }
    $candidates = @(
        'C:\Program Files\Git\usr\bin\perl.exe',
        'C:\Program Files\Git\bin\perl.exe',
        'C:\Strawberry\perl\bin\perl.exe',
        'C:\msys64\usr\bin\perl.exe',
        'D:\Program Files\Git\usr\bin\perl.exe'
    )
    foreach ($exe in $candidates) {
        if (Test-Path -LiteralPath $exe) {
            return (Split-Path -Parent (Resolve-Path -LiteralPath $exe).Path)
        }
    }
    return ''
}
$python = $null
$launcher = Get-Command py -ErrorAction SilentlyContinue
if ($launcher) {
    $probe = & $launcher.Source -3.13 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) { $python = ($probe | Select-Object -Last 1).Trim() }
}
if (-not $python) {
    $command = Get-Command python -ErrorAction SilentlyContinue
    if ($command) {
        $probe = & $command.Source -c "import sys; print(sys.executable) if sys.version_info[:2] == (3,13) else sys.exit(1)" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = ($probe | Select-Object -Last 1).Trim() }
    }
}
if (-not $python) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { throw 'Install Python 3.13 from python.org, then run install.cmd again.' }
    Invoke-Checked $winget.Source @('install', '--exact', '--id', 'Python.Python.3.13', '--scope', 'user', '--silent', '--accept-source-agreements', '--accept-package-agreements')
    $python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Reopen this installer after Python installation.' }
}
$venv = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    Invoke-Checked $python @('-m', 'venv', (Join-Path $root '.venv'))
}
Invoke-Checked $venv @('-c', 'import sys; sys.exit(0 if sys.version_info[:2] == (3,13) else 1)')
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = ''
$env:QIMEN_BUNDLE_ROOT = $root
$env:CUMCM_BUNDLE_ROOT = $root
Invoke-Checked $venv @('-m', 'pip', 'install', '--upgrade', 'pip')
Invoke-Checked $venv @('-m', 'pip', 'install', '-c', (Join-Path $root 'constraints\windows-py313.txt'), '-e', ($root + '[modeling]'))
if ($FullStack) {
    Invoke-Checked $venv @('-m', 'pip', 'install', '-e', ($root + '[solvers,figure-workflow]'))
}
Invoke-Checked $venv @('-m', 'pip', 'check')
$qimen = Join-Path $root '.venv\Scripts\qimen.exe'
Invoke-Checked $venv @('-c', "import cumcm_lab, pathlib, sys; p=pathlib.Path(cumcm_lab.__file__).resolve(); r=pathlib.Path(r'''$root''').resolve(); sys.exit(0 if r in p.parents or p==r else 2)")
$latexBin = Resolve-LatexBin
$perlBin = Resolve-PerlBin
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$envPath = Join-Path $root '.venv'
$runtime = @{
    schema_version = 1
    python = $venv
    environment = $envPath
    bundle = $root
    latex_bin = $latexBin
    perl_bin = $perlBin
}
$runtimeJson = ($runtime | ConvertTo-Json) + "`n"
[System.IO.File]::WriteAllText((Join-Path $root 'runtime-local.json'), $runtimeJson, $utf8NoBom)
foreach ($entry in @('qimen', 'thesis')) {
    $module = if ($entry -eq 'qimen') { 'cumcm_lab.qimen_cli' } else { 'cumcm_lab.thesis' }
    $lines = [string[]]@(
        '@echo off',
        'setlocal',
        'chcp 65001 >nul',
        'set "PYTHONPATH="',
        'set "PYTHONNOUSERSITE=1"',
        'set "PYTHONDONTWRITEBYTECODE=1"',
        'set "PYTHONUTF8=1"',
        ('set "QIMEN_BUNDLE_ROOT=' + $root + '"'),
        ('set "CUMCM_BUNDLE_ROOT=' + $root + '"')
    )
    if ($latexBin) { $lines += ('set "PATH=' + $latexBin + ';%PATH%"') }
    if ($perlBin) { $lines += ('set "PATH=' + $perlBin + ';%PATH%"') }
    $lines += ('"' + $venv + '" -m ' + $module + ' %*')
    $lines += 'exit /b %errorlevel%'
    [System.IO.File]::WriteAllLines((Join-Path $root ($entry + '-local.cmd')), $lines, $utf8NoBom)
}
if ($latexBin) { $env:PATH = $latexBin + ';' + $env:PATH }
if ($perlBin) { $env:PATH = $perlBin + ';' + $env:PATH }
Invoke-Checked $qimen @('--help')
Invoke-Checked $qimen @('doctor')
if (-not $SkipSmoke) { Invoke-Checked $qimen @('smoke') }
Write-Host 'QIMEN installed. Use .\qimen.cmd or start.cmd. PDF publication also requires XeLaTeX, latexmk and Perl; doctor --strict checks them.'
