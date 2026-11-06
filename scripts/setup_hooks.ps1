# Install git pre-push hook for AI log submission (Windows PowerShell).
# Run once after cloning: powershell -ExecutionPolicy Bypass -File scripts\setup_hooks.ps1

$ErrorActionPreference = 'Stop'

$HookFile = '.git/hooks/pre-push'

# Git on Windows runs hooks via Git Bash, so the hook body must be bash.
$HookBody = @'
#!/usr/bin/env bash
# Pre-push: validate and preview recent Antigravity prompts. Submission is manual.
ROOT=$(git rev-parse --show-toplevel) || exit 0
cd "$ROOT" || exit 0
bash scripts/_pyrun.sh scripts/log_antigravity.py --auto --dry-run || true
exit 0
'@

# Windows PowerShell's UTF8 encoding adds a BOM, which breaks Git's shebang.
# Git Bash hooks also need LF line endings.
$HookBody = $HookBody -replace "`r`n", "`n"
[System.IO.File]::WriteAllText($HookFile, $HookBody, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "[ai-log] Git pre-push hook installed."

if (-not (Test-Path .ai-log)) { New-Item -ItemType Directory -Path .ai-log | Out-Null }
if (-not (Test-Path .ai-log/.gitkeep)) { New-Item -ItemType File -Path .ai-log/.gitkeep | Out-Null }

Write-Host "[ai-log] Setup complete. Configure AI_LOG_SERVER in your .env file."
