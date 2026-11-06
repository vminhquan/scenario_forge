param(
    [Parameter(Mandatory=$true)][string]$CarlaRoot,
    [Parameter(Mandatory=$true)][string]$Python,
    [int]$Port=8000,
    [switch]$SkipCarla
)
$ErrorActionPreference='Stop'
$repoRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot
if (-not (Test-Path -LiteralPath $Python)) { throw 'Python interpreter not found' }
if (-not (Test-Path -LiteralPath (Join-Path $CarlaRoot 'CarlaUE4.exe'))) { throw 'CARLA executable not found' }
$env:SFORGE_CARLA_ROOT=(Resolve-Path -LiteralPath $CarlaRoot).Path
$env:SFORGE_CARLA_PYTHON=(Resolve-Path -LiteralPath $Python).Path
$env:CARLA_HOST='127.0.0.1'
$env:CARLA_PORT='2000'
$env:SFORGE_DB_PATH='output/local_registry.db'
$env:SFORGE_LIBRARY_ROOT='output/local_library'
$env:SFORGE_OUTPUT_DIR='output'
$env:SFORGE_QDRANT_PATH='output/rag_index'
if (-not $SkipCarla) {
    $report=& $Python -m scripts.local_demo health
    if ($LASTEXITCODE -ne 0) {
        $existing=Get-Process CarlaUE4,CarlaUE4-Win64-Shipping -ErrorAction SilentlyContinue
        if ($existing) { throw 'CARLA process exists but RPC is unhealthy. Close that session before starting another.' }
        Start-Process -FilePath (Join-Path $CarlaRoot 'CarlaUE4.exe') -ArgumentList '-dx11','-windowed','-ResX=800','-ResY=600' -WindowStyle Normal
        $ready=$false
        $deadline=(Get-Date).AddSeconds(90)
        do {
            $report=& $Python -m scripts.local_demo health
            if ($LASTEXITCODE -eq 0) { $ready=$true; break }
            Start-Sleep -Seconds 2
        } while ((Get-Date) -lt $deadline)
        if (-not $ready) { throw 'CARLA did not become ready within startup budget.' }
    }
}
Write-Host "Local dashboard: http://127.0.0.1:$Port/api/v1/local/dashboard"
& $Python -m uvicorn src.main:app --host 127.0.0.1 --port $Port --log-level info
