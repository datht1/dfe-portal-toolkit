import subprocess, os, json
exec(open(r"D:\datht\DFE-TECH\adr-automation\team_server\run_check.py").read())
def sh(c):
    try:
        r = subprocess.run(c, capture_output=True, text=True, timeout=30, shell=isinstance(c,str))
        return (r.stdout + r.stderr)[-1500:]
    except Exception as e:
        return repr(e)
ts = None
for p in [r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe"]:
    if os.path.exists(p): ts = p
result["tailscale_exe"] = ts
if ts:
    result["ts_status"] = sh([ts, "status"])
    result["ts_ip"] = sh([ts, "ip"])
    result["ts_dns"] = sh([ts, "status", "--json"])[:1200]
result["svc"] = sh("sc query Tailscale")
result["fw"] = sh('netsh advfirewall firewall show rule name=all | findstr /i "8443"')
result["ipconfig"] = sh("ipconfig")[-1500:]
