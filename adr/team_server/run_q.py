import subprocess, time
res = {}
for name, cmd in [("test_task", ["schtasks", "/Query", "/TN", "DFE ADR restore test", "/FO", "CSV", "/NH"]),
                  ("real_task", ["schtasks", "/Query", "/TN", "DFE ADR team server", "/FO", "CSV", "/NH"]),
                  ("pg_test", [r"D:\datht\DFE-TECH\adr-automation\team_server\pgsql\bin\pg_ctl.exe", "status", "-D", r"D:\datht\DFE-TECH\adr-automation\team_server\instance_restoretest\pgdata"]),
                  ("procs", ["tasklist", "/FO", "CSV"])]:
    t = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        out = p.stdout + p.stderr
        if name == "procs":
            out = "\n".join(l for l in out.splitlines() if any(k in l.lower() for k in ("nginx", "postgres", "python", "pg_ctl", "cmd.exe")))
        res[name] = {"rc": p.returncode, "s": round(time.time() - t, 1), "out": out[-1500:]}
    except subprocess.TimeoutExpired:
        res[name] = {"timeout": True}
result = res
