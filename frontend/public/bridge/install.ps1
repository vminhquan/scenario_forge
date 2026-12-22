# Scenario Forge Bridge installer (Windows PowerShell): uv, the Bridge CLI, then the Simulator Runner for the CARLA
# version picked in the menu. Run again to update.
#
#   irm https://<site>/bridge/install.ps1 | iex                               # menu
#   $env:SF_CARLA = "0.9.15"; irm https://<site>/bridge/install.ps1 | iex     # no menu (0.9.15 default | 0.9.16 | auto)
#
# $env:SF_CARLA_ROOT = "<CARLA folder>" when CARLA is not in a usual place (C:\CARLA_*, ~\Downloads\CARLA_*).
$ErrorActionPreference = "Stop"

# The Bridge wheel is served next to this script (frontend/public/bridge/). SF_SITE: the site it is served from.
$BridgeWheel = "scenario_forge_bridge-0.9.5-py3-none-any.whl"
$Site = if ($env:SF_SITE) { $env:SF_SITE } else { "https://c4-app-065.io.vn" }
$Source = if ($env:SF_BRIDGE_SOURCE) { $env:SF_BRIDGE_SOURCE } else { "$Site/bridge/$BridgeWheel" }

if ($Source.StartsWith("git+") -and -not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "Cần Git để tải Scenario Forge Bridge: winget install Git.Git (rồi mở PowerShell mới)"
    return
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Cài uv (trình quản lý Python, không cần quyền quản trị)…"
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
}
$env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"

Write-Host "Cài Scenario Forge Bridge…"
uv tool install --force --reinstall --quiet $Source
if ($LASTEXITCODE -ne 0) { Write-Host "Cài Scenario Forge Bridge thất bại."; return }
$Bin = Join-Path (uv tool dir --bin) "scenario-forge-bridge.exe"
& $Bin --version

$SetupArgs = @()
if ($env:SF_CARLA) { $SetupArgs += @("--carla", $env:SF_CARLA) }
if ($env:SF_CARLA_ROOT) { $SetupArgs += @("--carla-root", $env:SF_CARLA_ROOT) }
& $Bin setup-runner @SetupArgs
if ($LASTEXITCODE -ne 0) { Write-Host "Chưa chuẩn bị xong môi trường chạy test: chạy lại  scenario-forge-bridge setup-runner" }

uv tool update-shell *> $null
Write-Host "Mở PowerShell mới nếu lệnh scenario-forge-bridge chưa có."
