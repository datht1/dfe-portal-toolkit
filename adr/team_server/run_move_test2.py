import subprocess as _sp, os as _os, shutil as _sh
_D = r"D:\datht\DFE-TECH\adr-automation\team_server"
if _os.path.exists(_D + r"\instance_restoretest\pgdata"):
    _sp.run([_D + r"\pgsql\bin\pg_ctl.exe", "stop", "-D", _D + r"\instance_restoretest\pgdata", "-m", "fast", "-w"], capture_output=True, timeout=120)
_sh.rmtree(_D + r"\instance_restoretest", ignore_errors=True)
import subprocess, time, shutil, os, glob, json
D = r"D:\datht\DFE-TECH\adr-automation\team_server"; PY = r"C:\venvs\adrmcp\Scripts\python.exe"; T = D + r"\restore_test.json"
res = {}
def r(args, t=1800):
    p = subprocess.run([PY] + args, cwd=D, capture_output=True, text=True, timeout=t); return p.returncode, (p.stdout + p.stderr)
rc, out = r([D + r"\team_server_move.py", "backup"]); res["backup"] = (rc, out[-300:])
bk = sorted(glob.glob(D + r"\instance\backups\*"))[-1]; res["backup_files"] = sorted(os.listdir(bk))
rc, out = r([D + r"\team_server_setup.py", "setup", "--config", T]); res["setup_test"] = rc
rc, out = r([D + r"\team_server_move.py", "restore", bk, "--config", T]); res["restore"] = (rc, out[-1200:])
rc, out = r([D + r"\team_server_setup.py", "stop", "--config", T]); time.sleep(25)
q = subprocess.run(["schtasks", "/Delete", "/TN", "DFE ADR restore test", "/F"], capture_output=True, text=True); res["task_del"] = q.returncode
shutil.rmtree(D + r"\instance_restoretest", ignore_errors=True); res["test_gone"] = not os.path.exists(D + r"\instance_restoretest")
rc, out = r([D + r"\team_server_setup.py", "check"]); res["real_check"] = out[-700:]
result = res
