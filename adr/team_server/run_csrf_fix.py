import subprocess, time
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
def r(op, t=900):
    p = subprocess.run([PY, D + r"\team_server_setup.py", op], cwd=D, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=t)
    return (p.stdout + p.stderr)[-1500:]
res = {"before": r("check")}
res["stop"] = r("stop"); res["start"] = r("start"); res["after"] = r("check")
result = res
