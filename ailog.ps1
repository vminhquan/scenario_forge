$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcher = Join-Path $repoRoot 'scripts\_pyrun.cmd'
$script = Join-Path $repoRoot 'scripts\sync_ai_log.py'

Push-Location $repoRoot
try {
    & $launcher $script @args
    if ($LASTEXITCODE -ne 0) {
        throw "AI log command failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}
