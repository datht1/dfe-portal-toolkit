import subprocess, time, json
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
def r(args, t=900):
    try:
        p = subprocess.run([PY] + args, cwd=D, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=t)
        return (p.stdout + p.stderr)[-2500:]
    except Exception as e: return repr(e)
def sh(c, t=60):
    try:
        p = subprocess.run(c, capture_output=True, text=True, timeout=t, shell=True); return (p.stdout + p.stderr)[-1500:]
    except Exception as e: return repr(e)
res = {}
res["nslookup"] = sh("nslookup ws02.tail87b0f0.ts.net 100.100.100.100")
res["stop"] = r([D + r"\team_server_setup.py", "stop"])
res["listen_after_stop"] = sh('powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort 8443,54329,12136 -ErrorAction SilentlyContinue | Format-Table LocalPort,OwningProcess; Get-Process -Id (Get-NetTCPConnection -State Listen -LocalPort 12136 -ErrorAction SilentlyContinue).OwningProcess -ErrorAction SilentlyContinue | Format-List Id,Name,Path"')
res["cert"] = r(["-c", "import sys;sys.argv=['x'];sys.path.insert(0,r'%s');import team_server_setup as t;c=t.load_cfg(r'%s\\team_server.json');print(t.make_cert(c,force=True))" % (D, D)])
res["reinstall"] = r([D + r"\team_server_setup.py", "reinstall-task"], 1200)
res["task"] = sh('schtasks /Query /TN "DFE ADR team server" /XML | findstr /i "Command Hidden"')
result = res
