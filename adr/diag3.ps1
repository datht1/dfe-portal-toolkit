# Writes diag3.txt: every claude_desktop_config.json under the profile's Claude folders and the servers each one lists.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$L = New-Object System.Collections.Generic.List[string]
$L.Add("diag3 " + (Get-Date -Format s))
$roots = @((Join-Path $env:APPDATA "Claude"), (Join-Path $env:LOCALAPPDATA "Claude"), (Join-Path $env:LOCALAPPDATA "Claude-Data"), (Join-Path $env:LOCALAPPDATA "Claude-3p"))
Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Filter "Claude_*" -Directory -ErrorAction SilentlyContinue | ForEach-Object { $roots += $_.FullName }
foreach ($r in $roots) {
  $L.Add("`n== ROOT $r exists=" + (Test-Path $r))
  if (-not (Test-Path $r)) { continue }
  Get-ChildItem $r -ErrorAction SilentlyContinue | Select-Object -First 40 | ForEach-Object { $L.Add("   entry " + $_.Name + "  " + $_.LastWriteTime.ToString("s")) }
  Get-ChildItem $r -Recurse -Depth 5 -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "config.*\.json$|mcp.*\.json$|settings.*\.json$" -and $_.Name -notmatch "\.bak-" -and $_.Length -lt 5MB } | ForEach-Object {
    $hasE = [bool](Select-String -Path $_.FullName -Pattern "ensight" -SimpleMatch -List -ErrorAction SilentlyContinue)
    $hasA = [bool](Select-String -Path $_.FullName -Pattern "adr_mcp" -SimpleMatch -List -ErrorAction SilentlyContinue)
    $L.Add("  FILE " + $_.FullName.Substring($r.Length) + "  " + $_.Length + "b  " + $_.LastWriteTime.ToString("s") + "  ensight=$hasE adr=$hasA")
    if ($hasE) { try { $j = Get-Content $_.FullName -Raw | ConvertFrom-Json; $L.Add("     top keys: " + (($j.PSObject.Properties.Name) -join ", ")); if ($j.mcpServers) { $L.Add("     servers: " + (($j.mcpServers.PSObject.Properties.Name) -join ", ")) } } catch { $L.Add("     (not plain JSON)") } }
  }
  Get-ChildItem $r -Recurse -Depth 4 -Directory -Filter "logs" -ErrorAction SilentlyContinue | Select-Object -First 3 | ForEach-Object {
    $L.Add("  LOGDIR " + $_.FullName.Substring($r.Length))
    Get-ChildItem $_.FullName -File | Sort-Object LastWriteTime -Descending | Select-Object -First 6 | ForEach-Object { $L.Add("     " + $_.Name + "  " + $_.LastWriteTime.ToString("s")) }
    Get-ChildItem $_.FullName -File | Sort-Object LastWriteTime -Descending | Select-Object -First 6 | ForEach-Object { $n=$_.Name
      Select-String -Path $_.FullName -Pattern "adr_mcp|adrmcp|""adr""| adr " -ErrorAction SilentlyContinue | Select-Object -Last 5 | ForEach-Object {
        if ($_.Line -notmatch "(?i)token|secret|password|cookie|bearer") { $L.Add("     [" + $n + "] " + $_.Line.Substring(0, [Math]::Min(240, $_.Line.Length))) } } }
  }
}
[System.IO.File]::WriteAllLines((Join-Path $here "diag3.txt"), $L)
Write-Host "Wrote diag3.txt"
