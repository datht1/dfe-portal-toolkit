# Exercise set-password's Django step on the real server WITHOUT changing anything: adr_service gets its current password again.
import subprocess
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"
code = r'''
import sys, json, os, subprocess
sys.path.insert(0, r"%s")
import team_server_setup as ts
cfg = ts.load_cfg(r"%s\team_server.json"); sec = ts.get_secrets(cfg)
f = ts.Path(cfg["base_dir"]) / "secrets" / "_setpw.py"; f.write_text(ts.SETPW_PY, encoding="utf-8")
env = os.environ.copy(); env["DFE_NEW_PW"] = sec["service_password"]
p = subprocess.run([cfg["cpython"], str(f), cfg["nexus_home"], cfg["adr_db"], cfg["service_user"]], env=env, capture_output=True, text=True, timeout=300)
f.unlink()
print("SETPW", "SETPW_OK" in p.stdout)
chk = ts.check(cfg, sec, "")
print("LOGIN_SERVICE", chk["login_service"], "LOGIN_ADMIN", chk["login_admin"])
''' % (D, D)
p = subprocess.run([PY, "-c", code], cwd=D, capture_output=True, text=True, timeout=600)
result = {"rc": p.returncode, "out": p.stdout[-600:], "err": p.stderr[-600:]}
