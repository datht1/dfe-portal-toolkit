import subprocess
ps = r'''
$t = Get-CimInstance Win32_Process -Filter "ProcessId=124780"
"launcher124780: " + ($t | Select-Object Name, CommandLine | Out-String -Width 300)
Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq 124780 } | Select-Object ProcessId, Name, CreationDate | Out-String -Width 300
Stop-Process -Id 48508 -Force -ErrorAction SilentlyContinue
Stop-Process -Id 129264 -Force -ErrorAction SilentlyContinue
Start-Sleep 2
"after: " + ((Get-NetTCPConnection -LocalPort 8453 -State Listen -ErrorAction SilentlyContinue | Measure-Object).Count)
"real 8443 listening: " + ((Get-NetTCPConnection -LocalPort 8443 -State Listen -ErrorAction SilentlyContinue | Measure-Object).Count)
'''
a = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
result = {"out": a.stdout[-3000:], "err": a.stderr[-500:]}
