<#
.SYNOPSIS
  Install the ADR MCP server on this computer and register it with the Claude desktop app.
.DESCRIPTION
  1. Finds a Python 3.10 - 3.12 (py -3.12 > py -3.11 > py -3.10 > base of C:\venvs\ensightmcp).
  2. Creates the venv C:\venvs\adrmcp (kept if it exists) and installs requirements.txt.
  3. Creates adr_mcp_config.json from the example if it is missing (you then type the ADR login into it).
  4. Runs the self-test (add -LiveTest to also log in to the ADR server and run read-only calls).
  5. Adds/updates "adr" under mcpServers in %APPDATA%\Claude\claude_desktop_config.json
     and, when the Store (MSIX) build of the app is installed, also in
     %LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude\claude_desktop_config.json
     (a timestamped backup is written first; other servers are left untouched).
  Restart the Claude desktop app afterwards. Re-run after moving this folder.
.EXAMPLE
  .\install.ps1
  .\install.ps1 -NoConfig -LiveTest     # venv + live test only, do not touch the Claude config
#>
param(
  [string]$VenvDir = "C:\venvs\adrmcp",
  [string]$Python = "",
  [string]$ConfigPath = (Join-Path $env:APPDATA "Claude\claude_desktop_config.json"),
  [string]$ServerName = "adr",
  [switch]$NoConfig,
  [switch]$LiveTest
)
$ErrorActionPreference = "Stop"
$Toolkit = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "== ADR MCP install ==  toolkit: $Toolkit"

function Test-Py([string]$exe) {
  if (-not $exe) { return $false }
  try { $v = & $exe -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null } catch { return $false }
  if (-not $v) { return $false }
  $p = $v.Trim().Split(".")
  # ansys-dynamicreporting-core 0.10.x supports Python 3.10 - 3.12
  return ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10 -and [int]$p[1] -le 12)
}

$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
  $cands = @()
  if ($Python) { $cands += $Python }
  foreach ($v in @("3.12", "3.11", "3.10")) {
    try { $pyl = & py "-$v" -c "import sys;print(sys.executable)" 2>$null; if ($pyl) { $cands += $pyl.Trim() } } catch {}
  }
  foreach ($cfg in @("C:\venvs\ensightmcp\pyvenv.cfg", "C:\venvs\fluentmcp\pyvenv.cfg")) {
    if (Test-Path $cfg) {
      $homeLine = (Get-Content $cfg | Where-Object { $_ -match "^home\s*=" }) -replace "^home\s*=\s*", ""
      if ($homeLine) { $cands += (Join-Path $homeLine.Trim() "python.exe") }
    }
  }
  $base = $cands | Where-Object { Test-Py $_ } | Select-Object -First 1
  if (-not $base) { throw "No Python 3.10 - 3.12 found. Install Python 3.12 or pass -Python <path to python.exe>." }
  Write-Host "Creating venv $VenvDir from $base"
  New-Item -ItemType Directory -Force -Path (Split-Path $VenvDir) | Out-Null
  & $base -m venv $VenvDir
  if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
} else {
  Write-Host "Using existing venv $VenvDir"
}

& $VenvPy -m pip install --upgrade pip --quiet
& $VenvPy -m pip install -r (Join-Path $Toolkit "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed (proxy? offline?). See output above." }

$UserCfg = Join-Path $Toolkit "adr_mcp_config.json"
if (-not (Test-Path $UserCfg)) {
  Copy-Item (Join-Path $Toolkit "adr_mcp_config.example.json") $UserCfg
  Write-Host "`nCreated $UserCfg" -ForegroundColor Yellow
  Write-Host "  -> open it in Notepad and type the ADR url, username and password. Claude never sees the password." -ForegroundColor Yellow
}

$env:PYTHONPATH = $Toolkit
Write-Host "`n== Self-test =="
$testArgs = @("-m", "adr_mcp.selftest")
if ($LiveTest) { $testArgs += "--live" }
Push-Location $Toolkit
& $VenvPy @testArgs
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) { Write-Warning "Self-test reported failures (see above). Fix before relying on the server." }

if ($NoConfig) { Write-Host "Skipping Claude config (-NoConfig)."; exit $rc }

# The Store (MSIX) build of the Claude app keeps its config in a per-package folder, not in %APPDATA%\Claude.
# Register in every config location that exists, so whichever build is running picks the server up.
$targets = @($ConfigPath)
Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Filter "Claude_*" -Directory -ErrorAction SilentlyContinue | ForEach-Object {
  $p = Join-Path $_.FullName "LocalCache\Roaming\Claude\claude_desktop_config.json"
  if ((Test-Path (Split-Path $p)) -and ($targets -notcontains $p)) { $targets += $p }
}
# Newer builds moved the app data again (seen on WS02: AppData\Local\Claude-Data, Claude-3p, Claude).
# Any existing claude_desktop_config.json there that already lists local servers is one the app reads.
foreach ($root in @("Claude-Data", "Claude-3p", "Claude")) {
  $rp = Join-Path $env:LOCALAPPDATA $root
  if (Test-Path $rp) {
    Get-ChildItem $rp -Recurse -Depth 3 -Filter "claude_desktop_config.json" -File -ErrorAction SilentlyContinue | ForEach-Object {
      if ((Select-String -Path $_.FullName -Pattern "mcpServers" -SimpleMatch -List -ErrorAction SilentlyContinue) -and ($targets -notcontains $_.FullName)) { $targets += $_.FullName }
    }
  }
}
Write-Host "`nConfig files to update:"; $targets | ForEach-Object { Write-Host "  $_" }
foreach ($ConfigPath in $targets) {
Write-Host "`n== Registering '$ServerName' in $ConfigPath =="
New-Item -ItemType Directory -Force -Path (Split-Path $ConfigPath) | Out-Null
if (Test-Path $ConfigPath) {
  $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
  Copy-Item $ConfigPath "$ConfigPath.bak-$stamp"
  Write-Host "Backup: $ConfigPath.bak-$stamp"
  $raw = [System.IO.File]::ReadAllText($ConfigPath)
  if ($raw.Trim()) {
    try { $cfgObj = $raw | ConvertFrom-Json }
    catch { throw "Cannot parse $ConfigPath ($($_.Exception.Message)). Fix the JSON or add the entry by hand (README). Nothing was changed." }
  } else { $cfgObj = [pscustomobject]@{} }
} else { $cfgObj = [pscustomobject]@{} }
if (-not ($cfgObj.PSObject.Properties.Name -contains "mcpServers")) {
  $cfgObj | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{})
} elseif ($null -eq $cfgObj.mcpServers) {
  $cfgObj.mcpServers = [pscustomobject]@{}
}
$envObj = [ordered]@{
  PYTHONPATH       = $Toolkit
  ADR_MCP_CONFIG   = $UserCfg
  PYTHONUNBUFFERED = "1"
}
foreach ($n in @("AWP_ROOT252", "CEI_HOME", "TMP", "TEMP", "COMSPEC", "SystemRoot")) {
  $val = [Environment]::GetEnvironmentVariable($n)
  if ($val) { $envObj[$n] = $val }
}
$entry = [pscustomobject]@{
  command = $VenvPy
  args    = @("-m", "adr_mcp")
  env     = [pscustomobject]$envObj
}
if ($cfgObj.mcpServers.PSObject.Properties.Name -contains $ServerName) {
  $cfgObj.mcpServers.$ServerName = $entry
  Write-Host "Updated existing '$ServerName' entry."
} else {
  $cfgObj.mcpServers | Add-Member -NotePropertyName $ServerName -NotePropertyValue $entry
}
$json = $cfgObj | ConvertTo-Json -Depth 32
# UTF-8 without BOM (the Claude app's JSON parser rejects a BOM)
[System.IO.File]::WriteAllText($ConfigPath, $json, (New-Object System.Text.UTF8Encoding $false))
$null = [System.IO.File]::ReadAllText($ConfigPath) | ConvertFrom-Json
Write-Host "Config written and re-parsed OK."
}
Write-Host "`nNext: 1) fill in adr_mcp_config.json   2) fully quit and restart the Claude desktop app (tray icon > Quit)"
Write-Host "      3) ask Claude to run adr_status.   Live check any time:  .\install.ps1 -NoConfig -LiveTest"
