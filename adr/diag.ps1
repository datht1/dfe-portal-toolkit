# Writes diag.txt next to this script: where the Claude app keeps its server list, and whether 'adr' is in it.
# No passwords are read or written.
$out = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "diag.txt"
$L = New-Object System.Collections.Generic.List[string]
$L.Add("diag " + (Get-Date -Format s) + "  user=" + $env:USERNAME)
$cands = @((Join-Path $env:APPDATA "Claude"))
Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Filter "Claude_*" -Directory -ErrorAction SilentlyContinue | ForEach-Object {
  $cands += (Join-Path $_.FullName "LocalCache\Roaming\Claude") }
foreach ($d in $cands) {
  $L.Add("`n== $d  exists=" + (Test-Path $d))
  if (-not (Test-Path $d)) { continue }
  Get-ChildItem $d -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "json" } | ForEach-Object {
    $L.Add("  file " + $_.Name + "  " + $_.Length + " bytes  " + $_.LastWriteTime.ToString("s")) }
  $f = Join-Path $d "claude_desktop_config.json"
  if (Test-Path $f) {
    try {
      $j = Get-Content $f -Raw | ConvertFrom-Json
      $L.Add("  top-level keys: " + (($j.PSObject.Properties.Name) -join ", "))
      if ($j.mcpServers) {
        foreach ($p in $j.mcpServers.PSObject.Properties) {
          $L.Add("  server " + $p.Name + " -> " + $p.Value.command + " " + (($p.Value.args) -join " ")) }
      } else { $L.Add("  (no mcpServers key)") }
    } catch { $L.Add("  PARSE ERROR: " + $_.Exception.Message) }
  }
}
$L.Add("`n== Claude processes")
Get-Process | Where-Object { $_.ProcessName -match "^claude" } | Group-Object Path | ForEach-Object { $L.Add("  " + $_.Count + " x " + $_.Name) }
$L.Add("`n== live self-test")
$env:PYTHONPATH = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:ADR_MCP_CONFIG = Join-Path $env:PYTHONPATH "adr_mcp_config.json"
try { (& "C:\venvs\adrmcp\Scripts\python.exe" -m adr_mcp.selftest --live 2>&1) | ForEach-Object { $L.Add("  " + $_) } } catch { $L.Add("  selftest error: " + $_.Exception.Message) }
[System.IO.File]::WriteAllLines($out, $L)
Write-Host "Wrote $out"
