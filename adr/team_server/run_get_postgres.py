import subprocess
p = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", r"D:\datht\DFE-TECH\adr-automation\team_server\get_postgres.py"],
                   capture_output=True, text=True, timeout=3000)
result = {"rc": p.returncode, "out": p.stdout[-1500:], "err": p.stderr[-1500:]}
