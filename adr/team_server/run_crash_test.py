import subprocess, time, configparser
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
def sh(c, t=120):
    try:
        p = subprocess.run(c, capture_output=True, text=True, timeout=t, shell=isinstance(c,str)); return (p.stdout + p.stderr)[-2000:]
    except Exception as e: return repr(e)
def check(): return sh([PY, D + r"\team_server_setup.py", "check"], 600)
res = {}
st = configparser.ConfigParser(); st.read(D + r"\instance\adr_db\nexus.status")
cur = st.get("nexus", "server0_pid", fallback="?"); res["current_backend_pid"] = cur
own = sh('powershell -NoProfile -Command "(Get-NetTCPConnection -State Listen -LocalPort 12136 -ErrorAction SilentlyContinue).OwningProcess"').strip()
res["pid_on_12136"] = own
if own and own.isdigit() and own != cur and str(st.get("nexus","server0_port",fallback="")) != "12136":
    res["kill_orphan"] = sh(f"taskkill /F /PID {own}")
else:
    res["kill_orphan"] = "skipped (not an orphan or unclear)"
pm = open(D + r"\instance\pgdata\postmaster.pid").readline().strip()
res["postmaster_pid"] = pm
res["kill_pg"] = sh(f"taskkill /F /T /PID {pm}")
t0 = time.time()
time.sleep(100)
res["serve_log"] = open(D + r"\instance\serve.log", encoding="utf-8", errors="replace").read()[-1500:]
res["after_crash_check"] = check()
res["recovered_after_s"] = round(time.time() - t0)
res["task"] = sh('schtasks /Query /TN "DFE ADR team server" /FO LIST | findstr /i Status')
result = res
