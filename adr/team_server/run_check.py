import subprocess
D = r"D:\datht\DFE-TECH\adr-automation\team_server"
p = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", D + r"\team_server_setup.py", "check"], cwd=D, capture_output=True, text=True, timeout=600)
q = subprocess.run(["schtasks", "/Query", "/TN", "DFE ADR team server", "/FO", "LIST", "/V"], capture_output=True, text=True)
acl = subprocess.run(["icacls", D + r"\instance\secrets\team_secrets.json"], capture_output=True, text=True)
lan = subprocess.run([r"C:\venvs\adrmcp\Scripts\python.exe", "-c",
    "import requests;print(requests.get('https://192.168.1.30:8443/',verify=r'" + D + r"\instance\certs\server.crt',timeout=20).status_code)"],
    capture_output=True, text=True)
result = {"check_rc": p.returncode, "check": p.stdout[-1500:], "err": p.stderr[-600:],
          "task": "\n".join(l for l in q.stdout.splitlines() if any(k in l for k in ("Status", "Task To Run", "Schedule Type", "Last Result", "Run As User", "Stop Task"))),
          "acl": acl.stdout[-600:], "lan_ip_https": (lan.stdout + lan.stderr)[-300:]}
