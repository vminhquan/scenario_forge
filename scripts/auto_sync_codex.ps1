$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & (Join-Path $root 'scripts\_pyrun.cmd') 'scripts\auto_sync_codex.py'
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
