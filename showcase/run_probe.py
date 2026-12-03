import subprocess, urllib.request
r = {}
with urllib.request.urlopen("http://127.0.0.1:8765/", timeout=20) as f: r["root"] = f.read().decode("utf-8","replace")[:1500]
r["task"] = subprocess.run('schtasks /Query /TN "DFE showcase preview" /V /FO LIST | findstr /i "Task.To.Run Start.In Status"', shell=True, capture_output=True, text=True).stdout
result = r
