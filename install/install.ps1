# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
# Cut To Edit installer for Windows (PowerShell).
#   irm https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/install.ps1 | iex
$ErrorActionPreference = "Stop"
$Repo = if ($env:CUTTOEDIT_REPO) { $env:CUTTOEDIT_REPO } else { "git+https://github.com/prashdev/Cut.To.Edit" }
Write-Host "==> Cut To Edit installer"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "==> Installing uv (Python package runner)"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "==> Pre-installing and downloading models (one time, ~500 MB)"
# Windows can't replace programs that are running: a forced install would delete half of Cut To Edit and stop there.
$Tool = Join-Path (uv tool dir) "cut-to-edit\"
$Bin = Join-Path (uv tool dir --bin) "cuttoedit"
if (Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ($_.ExecutablePath.StartsWith($Tool, "OrdinalIgnoreCase") -or $_.ExecutablePath.StartsWith($Bin, "OrdinalIgnoreCase")) }) {
  throw "Cut To Edit is open, so nothing was changed. Quit Claude, Codex, Antigravity and the Cut To Edit window completely (also from the system tray), then run this again."
}
uv tool install --python 3.12 --force $Repo | Out-Null
if ($LASTEXITCODE) { throw "Could not install Cut To Edit" }
# Apps start the installed program by its full path: fast, and works even when an app can't see uv on PATH.
$Exe = Join-Path (uv tool dir --bin) "cuttoedit.exe"
& $Exe setup

if (Get-Command claude -ErrorAction SilentlyContinue) {
  Write-Host "==> Claude Code"
  claude mcp remove cuttoedit -s user 2>$null
  claude mcp add cuttoedit -s user -- $Exe
}

$DesktopCfg = Join-Path $env:APPDATA "Claude\claude_desktop_config.json"
if (Test-Path (Split-Path $DesktopCfg)) {
  Write-Host "==> Claude Desktop ($DesktopCfg)"
  $cfg = if ((Test-Path $DesktopCfg) -and (Get-Item $DesktopCfg).Length -gt 0) { Get-Content $DesktopCfg -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
  if (-not $cfg.mcpServers) { $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
  $cfg.mcpServers | Add-Member -Force -NotePropertyName cuttoedit -NotePropertyValue ([pscustomobject]@{ command = $Exe; args = @() })
  $cfg | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 $DesktopCfg
}

$CodexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
if ((Test-Path $CodexDir) -or (Get-Command codex -ErrorAction SilentlyContinue)) {
  Write-Host "==> Codex (desktop app, CLI, IDE)"
  & $Exe setup-codex --program $Exe
}
if ((Test-Path "$env:USERPROFILE\.gemini\antigravity") -or (Get-Command agy -ErrorAction SilentlyContinue)) {
  Write-Host "==> Google Antigravity"
  & $Exe setup-antigravity --program $Exe
  if ($LASTEXITCODE) { throw "Check Antigravity setup" }
}
Write-Host "==> Done. Quit and reopen your AI app, put your clip in Downloads, then say: `"Edit my video with Cut To Edit, my clip is myclip.mp4`""
