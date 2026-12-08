param(
    [Parameter(Mandatory=$true)][string]$PythonExecutable,
    [string]$EnvironmentPath,
    [string]$LatexBin,
    [string]$PerlBin,
    [switch]$SkipSmoke
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
if(-not $EnvironmentPath){$EnvironmentPath=Join-Path $root '.venv'}
if(Test-Path -LiteralPath $EnvironmentPath){throw 'Environment must be new; no existing runtime is overwritten.'}
function Invoke-Checked([string]$Exe,[string[]]$Arguments){
    & $Exe @Arguments
    if($LASTEXITCODE -ne 0){throw "Command failed: $Exe ($LASTEXITCODE)"}
}
Invoke-Checked $PythonExecutable @('-I','-S','-B','-c','import sys; assert sys.version_info[:2] == (3,13), sys.version')
Invoke-Checked $PythonExecutable @('-m','venv',$EnvironmentPath)
$python=Join-Path $EnvironmentPath 'Scripts/python.exe'
$env:PYTHONNOUSERSITE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONUTF8='1'
$env:PYTHONPATH=''
$env:QIMEN_BUNDLE_ROOT=$root
$env:CUMCM_BUNDLE_ROOT=$root
Invoke-Checked $python @('-m','pip','--isolated','install','--no-cache-dir','--index-url','https://pypi.org/simple','-c',(Join-Path $root 'constraints/canonical-py313-lock.txt'),'-e',($root+'[modeling]'))
Invoke-Checked $python @('-m','pip','check')
Invoke-Checked (Join-Path $EnvironmentPath 'Scripts/qimen.exe') @('--help')
Invoke-Checked (Join-Path $EnvironmentPath 'Scripts/cumcm-lab.exe') @('--help')
if(-not $SkipSmoke){
    Invoke-Checked $python @((Join-Path $root 'scripts/public_smoke.py'))
}
# No registry, global PATH, marketplace or plugin changes.

# Generated installation artifacts only; never alter canonical scientific files.
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$runtime = @{schema_version=1; python=$python; environment=$EnvironmentPath; bundle=$root; latex_bin=$LatexBin; perl_bin=$PerlBin}
$runtimeJson = ($runtime | ConvertTo-Json) + "`n"
[System.IO.File]::WriteAllText((Join-Path $root 'runtime-local.json'), $runtimeJson, $utf8NoBom)
foreach($entry in @('qimen','thesis')){
    $module = if($entry -eq 'qimen'){'cumcm_lab.qimen_cli'}else{'cumcm_lab.thesis'}
    $lines = [string[]]@('@echo off','setlocal','chcp 65001 >nul','set "PYTHONPATH="','set "PYTHONNOUSERSITE=1"','set "PYTHONDONTWRITEBYTECODE=1"','set "PYTHONUTF8=1"',('set "QIMEN_BUNDLE_ROOT='+$root+'"'),('set "CUMCM_BUNDLE_ROOT='+$root+'"'))
    if($LatexBin){$lines += ('set "PATH='+$LatexBin+';%PATH%"')}
    if($PerlBin){$lines += ('set "PATH='+$PerlBin+';%PATH%"')}
    $lines += ('"'+$python+'" -m '+$module+' %*')
    $lines += 'exit /b %errorlevel%'
    [System.IO.File]::WriteAllLines((Join-Path $root ($entry+'-local.cmd')), $lines, $utf8NoBom)
}
