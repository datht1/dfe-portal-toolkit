import subprocess, os
def sh(c, t=60):
    try:
        r = subprocess.run(c, capture_output=True, text=True, timeout=t, shell=isinstance(c,str)); return (r.stdout+r.stderr)
    except Exception as e: return repr(e)
ip = sh("ipconfig /all")
i = ip.find("Tailscale")
result = {
 "ts_adapter": ip[max(0,i-200):i+1500] if i>=0 else "no Tailscale adapter in ipconfig",
 "fw": sh('powershell -NoProfile -Command "Get-NetFirewallRule -DisplayName \'DFE ADR team server HTTPS 8443\' | Format-List DisplayName,Enabled,Profile,Direction,Action; Get-NetConnectionProfile | Format-List InterfaceAlias,NetworkCategory"'),
 "pythonw": os.path.exists(r"C:\venvs\adrmcp\Scripts\pythonw.exe"),
 "listen": sh('powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort 8443,54329,12136 -ErrorAction SilentlyContinue | Format-Table LocalAddress,LocalPort,OwningProcess"'),
 "procs": sh('tasklist /FI "IMAGENAME eq nginx.exe"') + sh('tasklist /FI "IMAGENAME eq postgres.exe"'),
 "ts_users": sh('powershell -NoProfile -Command "Get-Process tailscale-ipn -IncludeUserName -ErrorAction SilentlyContinue | Format-List Id,UserName"'),
 "ts_prefs": sh(r'reg query HKLM\SOFTWARE\Tailscale IPN /s'),
 "whoami": sh("whoami"),
}
