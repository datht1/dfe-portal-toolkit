import subprocess
D = r"D:\datht\DFE-TECH\adr-automation\team_server"
with open(D + r"\setup_run.log", "w", encoding="utf-8") as f:
    p = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", D + r"\team_server_setup.py", "setup"], cwd=D,
                       stdout=f, stderr=subprocess.STDOUT, text=True, timeout=3000)
result = {"rc": p.returncode, "log_tail": open(D + r"\setup_run.log", encoding="utf-8", errors="replace").read()[-3500:]}
