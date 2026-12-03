import subprocess
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
res = {}
with open(D + r"\restore_test.log", "w", encoding="utf-8") as f:
    p = subprocess.run([PY, D + r"\team_server_setup.py", "setup", "--config", D + r"\restore_test.json"], cwd=D, stdout=f, stderr=subprocess.STDOUT, text=True, timeout=1800)
    res["setup_rc"] = p.returncode
    if p.returncode == 0:
        p = subprocess.run([PY, D + r"\team_server_move.py", "restore", D + r"\instance\backups\20261201_191949", "--config", D + r"\restore_test.json"],
                           cwd=D, stdout=f, stderr=subprocess.STDOUT, text=True, timeout=1800)
        res["restore_rc"] = p.returncode
res["log_tail"] = open(D + r"\restore_test.log", encoding="utf-8", errors="replace").read()[-2500:]
result = res
