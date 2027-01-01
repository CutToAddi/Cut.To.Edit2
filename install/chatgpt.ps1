# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
# Cut To Edit for ChatGPT (Windows, PowerShell).
# Installs Cut To Edit (first time only), then starts it with a private HTTPS address you paste into ChatGPT.
#   irm https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/chatgpt.ps1 | iex
$ErrorActionPreference = "Stop"
$Repo = if ($env:CUTTOEDIT_REPO) { $env:CUTTOEDIT_REPO } else { "git+https://github.com/prashdev/Cut.To.Edit" }
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
Write-Host "==> Cut To Edit for ChatGPT"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "==> Installing uv (Python package runner)"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}

if (-not (Get-Command cuttoedit -ErrorAction SilentlyContinue) -or $env:CUTTOEDIT_UPDATE -eq "1") {
  Write-Host "==> Installing Cut To Edit and downloading models (one time, ~700 MB)"
  # Windows can't replace programs that are running: a forced install would delete half of Cut To Edit and stop there.
  $Tool = Join-Path (uv tool dir) "cut-to-edit\"
  $Bin = Join-Path (uv tool dir --bin) "cuttoedit"
  if (Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ($_.ExecutablePath.StartsWith($Tool, "OrdinalIgnoreCase") -or $_.ExecutablePath.StartsWith($Bin, "OrdinalIgnoreCase")) }) {
    throw "Cut To Edit is open, so nothing was changed. Quit Claude, Codex, Antigravity and the Cut To Edit window completely (also from the system tray), then run this again."
  }
  uv tool install --python 3.12 --force $Repo | Out-Null
  if ($LASTEXITCODE) { throw "Could not install Cut To Edit" }
  & (Join-Path (uv tool dir --bin) "cuttoedit.exe") setup
}

# Also connect the Codex desktop app (if installed) so it runs Cut To Edit directly, without the tunnel.
$CodexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
if (Test-Path $CodexDir) {
  try {
    $CteExe = Join-Path (uv tool dir --bin) "cuttoedit.exe"
    & $CteExe setup-codex --program $CteExe | Out-Null
    Write-Host "==> Codex desktop app connected too (restart Codex to use it)"
  } catch { }
}

# A double-click launcher for next time.
$Launcher = Join-Path ([Environment]::GetFolderPath("Desktop")) "Cut To Edit for ChatGPT.bat"
Set-Content -Encoding ASCII $Launcher "@echo off`r`nset PATH=%USERPROFILE%\.local\bin;%PATH%`r`ncuttoedit chatgpt`r`npause"
Write-Host "==> Next time, just double-click 'Cut To Edit for ChatGPT' on your Desktop"

cuttoedit chatgpt
