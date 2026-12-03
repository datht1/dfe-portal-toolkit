# Writes diag2.txt: where the Claude app mentions its local servers, and what its logs say about 'adr'.
# Prints file names and short matching lines only; lines with token/secret/password/key are skipped.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$out = Join-Path $here "diag2.txt"
$L = New-Object System.Collections.Generic.List[string]
$L.Add("diag2 " + (Get-Date -Format s) + "  user=" + $env:USERNAME + "  boot=" + (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString("s"))
$roots = @((Join-Path $env:APPDATA "Claude"))
Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Filter "Claude_*" -Directory -ErrorAction SilentlyContinue | ForEach-Object {
  $roots += (Join-Path $_.FullName "LocalCache\Roaming\Claude") }
function Safe([string]$s) { if ($s -match "(?i)token|secret|password|apikey|api_key|cookie|bearer") { return $null }; if ($s.Length -gt 260) { return $s.Substring(0,260) }; return $s }
foreach ($r in $roots) {
  $L.Add("`n==== ROOT $r")
  if (-not (Test-Path $r)) { continue }
  $L.Add("-- top-level entries")
  Get-ChildItem $r -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch "\.bak-" } | ForEach-Object {
    $L.Add("  " + $(if ($_.PSIsContainer) {"[dir] "} else {"      "}) + $_.Name + "  " + $_.LastWriteTime.ToString("s")) }
  $L.Add("-- files (not logs) that mention 'ensight_mcp' or 'adr_mcp' (max depth 3, < 5 MB)")
  Get-ChildItem $r -Recurse -Depth 3 -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -lt 5MB -and $_.Extension -match "json|toml|yaml|yml|txt|ini|cfg|conf" -and $_.Name -notmatch "\.bak-" -and $_.FullName -notmatch "\\logs\\" } |
    ForEach-Object {
      $e = (Select-String -Path $_.FullName -Pattern "ensight_mcp" -SimpleMatch -List -ErrorAction SilentlyContinue)
      $a = (Select-String -Path $_.FullName -Pattern "adr_mcp" -SimpleMatch -List -ErrorAction SilentlyContinue)
      if ($e -or $a) { $L.Add("  " + $_.FullName.Substring($r.Length) + "  ensight=" + [bool]$e + "  adr=" + [bool]$a + "  " + $_.LastWriteTime.ToString("s")) } }
  $logs = Join-Path $r "logs"
  if (Test-Path $logs) {
    $L.Add("-- logs (newest 15)")
    Get-ChildItem $logs -File | Sort-Object LastWriteTime -Descending | Select-Object -First 15 | ForEach-Object {
      $L.Add("  " + $_.Name + "  " + $_.Length + "  " + $_.LastWriteTime.ToString("s")) }
    $L.Add("-- log lines since boot that mention adr (max 40)")
    Get-ChildItem $logs -File | Sort-Object LastWriteTime -Descending | Select-Object -First 8 | ForEach-Object {
      $n = $_.Name
      Select-String -Path $_.FullName -Pattern "\badr\b|adr_mcp|adrmcp" -ErrorAction SilentlyContinue | Select-Object -Last 8 | ForEach-Object {
        $s = Safe($_.Line); if ($s) { $L.Add("  [" + $n + "] " + $s) } } }
    $L.Add("-- last 12 lines of the newest log that mentions 'ensight'")
    $f = Get-ChildItem $logs -File | Sort-Object LastWriteTime -Descending | Where-Object { Select-String -Path $_.FullName -Pattern "ensight" -List -ErrorAction SilentlyContinue } | Select-Object -First 1
    if ($f) { $L.Add("  file: " + $f.Name); Select-String -Path $f.FullName -Pattern "ensight" | Select-Object -Last 12 | ForEach-Object { $s = Safe($_.Line); if ($s) { $L.Add("  " + $s) } } }
  }
}
[System.IO.File]::WriteAllLines($out, $L)
Write-Host "Wrote $out"
