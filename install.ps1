param(
    [switch]$SkipTest,
    [string]$PythonExe = "python",
    [string]$BinDir = (Join-Path $env:USERPROFILE ".local\bin")
)

$ErrorActionPreference = "Stop"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Required = @(
    "SKILL.md",
    "LICENSE",
    "references\workflow-guide.md",
    "scripts\orch_ctl.py",
    "scripts\test_orch_ctl.py"
)

$Targets = @(
    (Join-Path $env:USERPROFILE ".gemini\config\skills\dual-loop-orchestrator"),
    (Join-Path $env:USERPROFILE ".agents\skills\dual-loop-orchestrator"),
    (Join-Path $env:USERPROFILE ".codex\skills\dual-loop-orchestrator")
)

foreach ($Dst in $Targets) {
    if (Test-Path $Dst) {
        Remove-Item -Recurse -Force $Dst
    }
    foreach ($Rel in $Required) {
        $SrcFile = Join-Path $SourceDir $Rel
        $DstFile = Join-Path $Dst $Rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $DstFile) | Out-Null
        Copy-Item -Force $SrcFile $DstFile
    }
}

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$PrimaryCli = Join-Path $Targets[0] "scripts\orch_ctl.py"
$CmdFile = Join-Path $BinDir "dual-loop-orch.cmd"
"@echo off`r`n`"$PythonExe`" -B `"$PrimaryCli`" %*`r`n" | Set-Content -Encoding ASCII $CmdFile

if (-not $SkipTest) {
    & $PythonExe -B -m unittest discover -s (Join-Path $Targets[0] "scripts") -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "Installed dual-loop-orchestrator to all skill directories and CLI: $CmdFile"
