import subprocess, time, shutil, os
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
res = {}
p = subprocess.run([PY, D + r"\team_server_setup.py", "stop", "--config", D + r"\restore_test.json"], cwd=D, capture_output=True, text=True, timeout=600)
res["stop"] = (p.stdout + p.stderr)[-400:]
time.sleep(25)
q = subprocess.run(["schtasks", "/Delete", "/TN", "DFE ADR restore test", "/F"], capture_output=True, text=True)
res["task_delete"] = (q.stdout + q.stderr).strip()[-200:]
shutil.rmtree(D + r"\instance_restoretest", ignore_errors=True)
res["test_dir_gone"] = not os.path.exists(D + r"\instance_restoretest")
c = subprocess.run([PY, D + r"\team_server_setup.py", "check"], cwd=D, capture_output=True, text=True, timeout=600)
res["real_server_check"] = c.stdout[-900:]
result = res
