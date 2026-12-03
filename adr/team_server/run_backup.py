import subprocess
D = r"D:\datht\DFE-TECH\adr-automation\team_server"
p = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", D + r"\team_server_move.py", "backup"], cwd=D, capture_output=True, text=True, timeout=1800)
result = {"rc": p.returncode, "out": p.stdout[-1500:], "err": p.stderr[-1500:]}
