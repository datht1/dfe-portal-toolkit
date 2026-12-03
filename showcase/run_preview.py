import subprocess, time, urllib.request, socket
SITE = r"D:\datht\DFE-TECH\Marketing\SimData_Portal\showcase\build_20261203_121045\public"
TN = "DFE showcase preview"
r = {}
subprocess.run(["schtasks", "/End", "/TN", TN], capture_output=True); subprocess.run(["schtasks", "/Delete", "/TN", TN, "/F"], capture_output=True)
ps = ("$n=0; Get-NetTCPConnection -State Listen -LocalPort (18760..18799) -ErrorAction SilentlyContinue | ForEach-Object { "
      "$p=Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; if ($p -and $p.Name -eq 'pythonw') { Stop-Process -Id $p.Id -Force; $n++ } }; $n")
r["killed_old_previews"] = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
time.sleep(1)
def free(p):
    s = socket.socket()
    try: s.bind(("127.0.0.1", p)); return True
    except OSError: return False
    finally: s.close()
port = next(p for p in range(18760, 18800) if free(p))
r["port"] = port
cmd = rf'"C:\venvs\adrmcp\Scripts\pythonw.exe" "D:\datht\DFE-TECH\Marketing\SimData_Portal\showcase\serve_preview.py" {port} "{SITE}"'
r["create"] = subprocess.run(["schtasks", "/Create", "/TN", TN, "/SC", "ONCE", "/ST", "23:59", "/TR", cmd, "/F"], capture_output=True, text=True).stdout.strip()
subprocess.run(["schtasks", "/Run", "/TN", TN], capture_output=True)
time.sleep(4)
for u in ["/", "/cases/drivaer-notchback-external-aero/", "/cases/drivaer-notchback-external-aero/report/media/scene_01.avz"]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}" + u, timeout=20) as f:
            b = f.read(); r[u] = (f.status, f.headers.get("Content-Type"), len(b), b[:80].decode("latin1") if u.endswith("/") else "")
    except Exception as e:
        r[u] = repr(e)
result = r
