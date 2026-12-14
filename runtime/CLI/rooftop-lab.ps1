#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path

if ($env:ROOFTOP_LAB_PYTHON -and (Test-Path $env:ROOFTOP_LAB_PYTHON)) {
    $PythonBin = $env:ROOFTOP_LAB_PYTHON
} elseif (Test-Path (Join-Path $RepoRoot ".venv\Scripts\python.exe")) {
    $PythonBin = Join-Path $RepoRoot ".venv\Scripts\python.exe"
} elseif (Test-Path (Join-Path $RepoRoot ".venv/bin/python3")) {
    $PythonBin = Join-Path $RepoRoot ".venv/bin/python3"
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    $PythonBin = "python3"
} else {
    $PythonBin = "python"
}

$PrevPyPath = $env:PYTHONPATH
if ($PrevPyPath) {
    $env:PYTHONPATH = "$RepoRoot$([System.IO.Path]::PathSeparator)$PrevPyPath"
} else {
    $env:PYTHONPATH = $RepoRoot
}

try {
    & $PythonBin -m app.cli @args
    exit $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $PrevPyPath
}
