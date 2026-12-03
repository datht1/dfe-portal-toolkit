import subprocess, shutil
D = r"D:\datht\DFE-TECH\adr-automation\team_server"
p = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", D + r"\team_server_setup.py", "renew-cert"], cwd=D,
                   capture_output=True, text=True, timeout=1200)
res = {"rc": p.returncode, "out": p.stdout[-2500:], "err": p.stderr[-1500:]}
try:
    shutil.copy2(D + r"\instance\certs\dfe_tech_root_ca.crt", D + r"\client_kit\dfe_tech_root_ca.crt"); res["kit"] = "CA copied to client_kit"
except Exception as e:
    res["kit"] = repr(e)
result = res
