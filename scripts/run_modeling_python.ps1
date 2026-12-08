[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PythonArguments
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $projectRoot "config\modeling-runtime.json"
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$selectedPython = $null
$source = $null

if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
    $selectedPython = $venvPython
    $source = "project_venv"
} elseif (Test-Path -LiteralPath $configPath -PathType Leaf) {
    $config = Get-Content -LiteralPath $configPath -Raw -Encoding utf8 | ConvertFrom-Json
    if ($config.schema_version -ne 1) {
        throw "Unsupported modeling runtime config schema_version."
    }
    if ($config.python_command) {
        $configured = [string]$config.python_command
        if (-not [System.IO.Path]::IsPathRooted($configured)) {
            $projectCandidate = Join-Path $projectRoot $configured
            if (Test-Path -LiteralPath $projectCandidate -PathType Leaf) {
                $configured = $projectCandidate
            }
        }
        $resolved = Get-Command $configured -ErrorAction SilentlyContinue
        if ($resolved) {
            $selectedPython = $resolved.Source
            $source = "project_config"
        }
    }
}

if (-not $selectedPython) {
    $resolved = Get-Command python -ErrorAction SilentlyContinue
    if ($resolved) {
        $selectedPython = $resolved.Source
        $source = "system_fallback"
    }
}
if (-not $selectedPython) {
    throw "No usable Python runtime was found. Create .venv or configure python_command."
}
if ($selectedPython -match '[\/][.]cache[\/]codex-runtimes[\/]') {
    throw "Codex private runtime is not allowed as the project modeling runtime."
}

$env:MPLBACKEND = "Agg"
$env:PYTHONUTF8 = "1"
$env:CUMCM_MODELING_RUNTIME_SOURCE = $source
& $selectedPython @PythonArguments
exit $LASTEXITCODE
