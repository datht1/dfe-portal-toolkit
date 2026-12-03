"""DFE-TECH ADR team server: PostgreSQL + HTTPS + own secret key + own accounts (ADR 25.2, Windows).

Run with a Python 3.10+ that has `requests` and `cryptography` (e.g. C:\\venvs\\adrmcp\\Scripts\\python.exe):
    python team_server_setup.py setup   [--config team_server.json]   # idempotent: does only the missing steps
    python team_server_setup.py start | stop | status | check

Secrets (database passwords, ADR admin and service passwords, Django secret key) are generated here, written to
<base>\\secrets\\team_secrets.json (readable by the current Windows user only) and NEVER printed.
Nothing runs as a Windows service and no admin rights are needed; see README_team_server.md for autostart,
firewall and backups on the target machine.
"""
from __future__ import annotations

import argparse
import datetime
import ipaddress
import json
import os
import re
import secrets
import socket
import string
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "base_dir": str(HERE / "instance"),          # everything of this server lives below here
    "pg_bin": str(HERE / "pgsql" / "bin"),        # unpacked PostgreSQL binaries
    "pg_port": 54329,                             # PostgreSQL listens on 127.0.0.1 only
    "db_name": "dfe_adr",
    "db_user": "dfe_adr",
    "https_port": 8443,
    "server_hostname": "127.0.0.1",               # the name users type; must be in the certificate
    "extra_names": ["localhost"],                 # more DNS names / IPs for the certificate
    "allow_remote_access": False,                 # True on the real team server (plus a firewall rule)
    "server_name": "DFE-TECH Simulation Hub",
    "admin_user": "dfe_admin",                    # superuser for /admin/
    "service_user": "adr_service",                # login for the ADR MCP tools (group engineers)
    "cert_file": "",                              # optional: company certificate + key instead of self-signed
    "key_file": "",
    "cei_bin": r"C:\Program Files\ANSYS Inc\v252\CEI\bin",
    "ansys_version": 252,
    "task_name": "DFE ADR team server",          # Task Scheduler task that runs `serve`
}


def load_cfg(path: str | None) -> dict:
    cfg = dict(DEFAULTS)
    cfg["_config_path"] = str(Path(path).resolve()) if path else str(HERE / "team_server.json")
    if path and Path(path).exists():
        cfg.update(json.loads(Path(path).read_text(encoding="utf-8")))
    b = Path(cfg["base_dir"])
    cfg.update(pg_data=str(b / "pgdata"), pg_log=str(b / "postgres.log"), adr_db=str(b / "adr_db"),
               cert_dir=str(b / "certs"), secrets_file=str(b / "secrets" / "team_secrets.json"),
               launcher=str(Path(cfg["cei_bin"]) / f"adr_launcher{cfg['ansys_version']}.bat"),
               cpython=str(Path(cfg["cei_bin"]) / f"cpython{cfg['ansys_version']}.bat"),
               nexus_home=str(Path(cfg["cei_bin"]).parent / f"nexus{cfg['ansys_version']}"))
    return cfg


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW: no console a user could close (03-Dec 11:32)


def run(args: list[str], env: dict | None = None, input_text: str | None = None, check: bool = True, timeout: int = 600):
    """Run a command. Never pass secrets in args: use env or stdin."""
    p = subprocess.run(args, env=env, input=input_text, capture_output=True, text=True, timeout=timeout,
                       creationflags=NO_WINDOW)
    if check and p.returncode != 0:
        raise RuntimeError(f"{Path(args[0]).name} failed ({p.returncode}): {(p.stderr or p.stdout)[-800:]}")
    return p


# ---------------------------------------------------------------- secrets
def _pw(n: int = 28) -> str:
    alphabet = string.ascii_letters + string.digits + "-_.~"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def restrict_to_user(path: Path) -> None:
    """Windows: remove inherited rights; only the current user (and SYSTEM) may read."""
    if os.name == "nt":
        user = os.environ.get("USERNAME", "")
        run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F" if path.is_dir() else f"{user}:F",
             "/grant:r", "SYSTEM:(OI)(CI)F" if path.is_dir() else "SYSTEM:F"], check=False)


def get_secrets(cfg: dict) -> dict:
    f = Path(cfg["secrets_file"])
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    f.parent.mkdir(parents=True, exist_ok=True)
    restrict_to_user(f.parent)
    s = {"pg_superuser_password": _pw(), "db_password": _pw(), "admin_password": _pw(20), "service_password": _pw(),
         "django_secret_key": "".join(secrets.choice(string.ascii_letters + string.digits + "!@#%^&*(-_=+)")
                                      for _ in range(60)),
         "created": datetime.datetime.now().isoformat(timespec="seconds")}
    f.write_text(json.dumps(s, indent=1), encoding="utf-8")
    restrict_to_user(f)
    log(f"secrets created in {f} (not shown)")
    return s


# ---------------------------------------------------------------- PostgreSQL
def pg(cfg: dict, exe: str) -> str:
    return str(Path(cfg["pg_bin"]) / f"{exe}.exe")


def pg_env(cfg: dict, sec: dict) -> dict:
    e = os.environ.copy()
    e["PGPASSWORD"] = sec["pg_superuser_password"]
    return e


def pg_running(cfg: dict) -> bool:
    return run([pg(cfg, "pg_ctl"), "status", "-D", cfg["pg_data"]], check=False).returncode == 0


def pg_init(cfg: dict, sec: dict) -> None:
    data = Path(cfg["pg_data"])
    if (data / "PG_VERSION").exists():
        return
    data.parent.mkdir(parents=True, exist_ok=True)
    pwfile = data.parent / "secrets" / "pg_init.tmp"
    pwfile.write_text(sec["pg_superuser_password"] + "\n", encoding="utf-8")
    try:
        run([pg(cfg, "initdb"), "-D", str(data), "-U", "postgres", f"--pwfile={pwfile}", "-A", "scram-sha-256",
             "-E", "UTF8", "--locale=C"], timeout=600)
    finally:
        pwfile.unlink(missing_ok=True)
    conf = data / "postgresql.conf"
    conf.write_text(conf.read_text(encoding="utf-8") +
                    f"\n# DFE-TECH team server\nlisten_addresses = '127.0.0.1'\nport = {cfg['pg_port']}\n"
                    "password_encryption = 'scram-sha-256'\n", encoding="utf-8")
    restrict_to_user(data)
    log("PostgreSQL cluster initialised")


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as so:
        try:
            so.bind(("127.0.0.1", port)); return True
        except OSError:
            return False


def pg_start(cfg: dict) -> None:
    if pg_running(cfg):
        return
    if not port_free(int(cfg["pg_port"])):
        raise RuntimeError(f"Port {cfg['pg_port']} on 127.0.0.1 is in use; set another pg_port in team_server.json.")
    # No pipes here: the server process inherits them and run() would wait for it to exit. Output goes to the log.
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    rc = subprocess.run([pg(cfg, "pg_ctl"), "start", "-D", cfg["pg_data"], "-l", cfg["pg_log"], "-w", "-t", "60"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=flags, timeout=120).returncode
    if rc != 0 or not pg_running(cfg):
        raise RuntimeError(f"PostgreSQL did not start; see {cfg['pg_log']}")
    log(f"PostgreSQL started on 127.0.0.1:{cfg['pg_port']}")


def pg_stop(cfg: dict) -> None:
    if pg_running(cfg):
        run([pg(cfg, "pg_ctl"), "stop", "-D", cfg["pg_data"], "-m", "fast", "-w", "-t", "60"], timeout=120)
        log("PostgreSQL stopped")


def psql(cfg: dict, sec: dict, sql: str, db: str = "postgres") -> str:
    p = run([pg(cfg, "psql"), "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1",
             "-p", str(cfg["pg_port"]), "-U", "postgres", "-d", db], env=pg_env(cfg, sec), input_text=sql)
    return p.stdout.strip()


def pg_role_db(cfg: dict, sec: dict) -> None:
    u, d = cfg["db_user"], cfg["db_name"]
    assert re.fullmatch(r"[a-z_][a-z0-9_]*", u) and re.fullmatch(r"[a-z_][a-z0-9_]*", d)
    if psql(cfg, sec, f"SELECT 1 FROM pg_roles WHERE rolname='{u}';") != "1":
        pw = sec["db_password"].replace("'", "''")
        try:
            psql(cfg, sec, f"CREATE ROLE {u} LOGIN PASSWORD '{pw}';")
        except RuntimeError:   # psql may echo the statement (with the password): do not pass its text on
            raise RuntimeError(f"CREATE ROLE {u} failed; run psql by hand to see why.") from None
        log(f"role {u} created")
    if psql(cfg, sec, f"SELECT 1 FROM pg_database WHERE datname='{d}';") != "1":
        psql(cfg, sec, f"CREATE DATABASE {d} OWNER {u} ENCODING 'UTF8';")
        log(f"database {d} created")


# ---------------------------------------------------------------- TLS
CA_NAME = "dfe_tech_root_ca.crt"


def _names(cfg: dict) -> list:
    return list(dict.fromkeys([cfg["server_hostname"]] + list(cfg.get("extra_names", [])) + ["127.0.0.1"]))


def make_ca(cfg: dict):
    """Private DFE-TECH root CA (10 years). Its certificate is installed once on each PC; its key stays in secrets."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    d = Path(cfg["cert_dir"]); d.mkdir(parents=True, exist_ok=True)
    ca_crt, ca_key = d / CA_NAME, Path(cfg["base_dir"]) / "secrets" / "dfe_tech_root_ca.key"
    if ca_crt.exists() and ca_key.exists():
        return (x509.load_pem_x509_certificate(ca_crt.read_bytes()),
                serialization.load_pem_private_key(ca_key.read_bytes(), password=None))
    k = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "DFE-TECH"),
                      x509.NameAttribute(NameOID.COMMON_NAME, "DFE-TECH Simulation Hub Root CA")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
         .not_valid_after(now + datetime.timedelta(days=3650))
         .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                      data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                      encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
         .sign(k, hashes.SHA256()))
    ca_key.parent.mkdir(parents=True, exist_ok=True)
    ca_key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                       serialization.NoEncryption()))
    restrict_to_user(ca_key)
    ca_crt.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    log(f"DFE-TECH root CA created: {ca_crt} (install this file on each PC; the key stays in secrets)")
    return c, k


def make_cert(cfg: dict, force: bool = False) -> tuple[str, str]:
    """Server certificate signed by the DFE-TECH root CA (or the company certificate from the config)."""
    if cfg["cert_file"] and cfg["key_file"]:
        return cfg["cert_file"], cfg["key_file"]
    d = Path(cfg["cert_dir"]); crt, key = d / "server.crt", d / "server.key"
    if not force and crt.exists() and key.exists() and (d / CA_NAME).exists():
        return str(crt), str(key)
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    ca_cert, ca_key = make_ca(cfg)
    san = []
    for n in _names(cfg):
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            san.append(x509.DNSName(n))
    k = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    subj = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "DFE-TECH"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cfg["server_hostname"])])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(subj).issuer_name(ca_cert.subject).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
         .not_valid_after(now + datetime.timedelta(days=825))
         .add_extension(x509.SubjectAlternativeName(san), critical=False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=True,
                                      data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
                                      encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
         .sign(ca_key, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                    serialization.NoEncryption()))
    restrict_to_user(key)
    # server certificate followed by the CA certificate (full chain for nginx)
    crt.write_bytes(c.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM))
    log(f"server certificate for {', '.join(_names(cfg))} signed by the DFE-TECH root CA (valid 825 days)")
    return str(crt), str(key)


def trust_file(cfg: dict) -> str | bool:
    """What clients verify against: the company chain (system store) or the DFE-TECH root CA."""
    if cfg["cert_file"]:
        return True
    ca = Path(cfg["cert_dir"]) / CA_NAME
    return str(ca) if ca.exists() else str(Path(cfg["cert_dir"]) / "server.crt")


def set_password(cfg: dict, user: str) -> None:
    """Interactive: the person at the keyboard types a new password for an ADR account (never shown, never logged)."""
    import getpass
    pw = getpass.getpass(f"New password for ADR user '{user}': ")
    if len(pw) < 10 or pw != getpass.getpass("Type it again: "):
        raise SystemExit("Not changed: passwords differ or are shorter than 10 characters.")
    f = Path(cfg["base_dir"]) / "secrets" / "_setpw.py"
    f.write_text(SETPW_PY, encoding="utf-8")
    try:
        env = os.environ.copy(); env["DFE_NEW_PW"] = pw
        p = subprocess.run([cfg["cpython"], str(f), cfg["nexus_home"], cfg["adr_db"], user], env=env,
                           capture_output=True, text=True, timeout=300)
    finally:
        f.unlink(missing_ok=True)
    if "SETPW_OK" not in p.stdout:
        raise SystemExit("Not changed: " + (p.stdout + p.stderr)[-300:])
    sec = json.loads(Path(cfg["secrets_file"]).read_text(encoding="utf-8"))
    key = {cfg["admin_user"]: "admin_password", cfg["service_user"]: "service_password"}.get(user)
    if key:   # keep the secrets file in step (backups carry it to a new machine)
        sec[key] = pw
        Path(cfg["secrets_file"]).write_text(json.dumps(sec, indent=1), encoding="utf-8")
    print(f"Password for '{user}' changed." + (" Secrets file updated." if key else ""))


SETPW_PY = r'''
import os, sys
nexus_home, db_dir, user = sys.argv[1:4]
for p in ("nexus_launcher", "template_editor", "", "django"):
    sys.path.insert(0, os.path.join(nexus_home, p) if p else nexus_home)
import launcher_setup
srv = launcher_setup.NexusServer(launcher_setup.NexusServer.read_parameters(db_dir))
os.environ.update(srv.generate_environment()); os.environ["DJANGO_SETTINGS_MODULE"] = "ceireports.settings"
import django; django.setup()
from django.contrib.auth.models import User
u = User.objects.filter(username=user).first()
if u is None:
    print("no such user"); sys.exit(1)
u.set_password(os.environ["DFE_NEW_PW"]); u.is_active = True; u.save()
print("SETPW_OK")
'''


# ---------------------------------------------------------------- ADR
def db_url(cfg: dict, sec: dict) -> str:
    from urllib.parse import quote
    return f"postgresql://{cfg['db_user']}:{quote(sec['db_password'], safe='')}@127.0.0.1:{cfg['pg_port']}/{cfg['db_name']}"


def adr(cfg: dict, op: str, *extra: str, check: bool = True, timeout: int = 900):
    """ADR launcher command. Output goes to a file, not a pipe: processes the launcher starts or stops can inherit
    pipe handles and then subprocess would wait for them forever (seen with `stop`)."""
    logp = Path(cfg["base_dir"]) / "adr_cli.log"
    with open(logp, "a+", encoding="utf-8", errors="replace") as f:
        start = f.tell()
        f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} {op}\n"); f.flush()
        try:
            rc = subprocess.run([cfg["launcher"], op, "--db_directory", cfg["adr_db"], *extra], stdin=subprocess.DEVNULL,
                                stdout=f, stderr=subprocess.STDOUT, timeout=timeout, creationflags=NO_WINDOW).returncode
        except subprocess.TimeoutExpired:
            rc = -9
        f.flush(); f.seek(start); out = f.read()
    if check and rc != 0:
        raise RuntimeError(f"adr_launcher {op} failed ({rc}): {out[-800:]}")
    return subprocess.CompletedProcess(args=[op], returncode=rc, stdout=out, stderr="")


def adr_create_and_configure(cfg: dict, sec: dict, crt: str, key: str) -> None:
    d = Path(cfg["adr_db"])
    if not (d / "db.sqlite3").exists() and not (d / "nexus.conf").exists():
        adr(cfg, "create")
        log("ADR database folder created")
    adr(cfg, "save_config", "--server_port", str(cfg["https_port"]), "--server_hostname", cfg["server_hostname"],
        "--acls", "yes", "--allow_remote_access", "yes" if cfg["allow_remote_access"] else "no",
        "--allow_iframe_embedding", "no", "--server_name", cfg["server_name"],
        "--ssl_certificate", crt, "--ssl_key", key)
    # the PostgreSQL URL holds the db password: written straight into nexus.conf (not on a command line)
    import configparser
    conf = d / "nexus.conf"
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(conf, encoding="utf8")
    cp.set("server", "database_url", db_url(cfg, sec))
    with open(conf, "w", encoding="utf8") as fp:
        cp.write(fp)
    # own Django secret key (the launcher reads it from view_report.nexdb)
    (d / "view_report.nexdb").write_text(sec["django_secret_key"] + "\n", encoding="utf-8")
    restrict_to_user(d)
    log("ADR configured: PostgreSQL, HTTPS, ACLs on, own secret key")


ACCOUNTS_PY = r'''
import json, os, sys
nexus_home, db_dir, secrets_file, admin_user, service_user = sys.argv[1:6]
for p in ("nexus_launcher", "template_editor", "", "django"):
    sys.path.insert(0, os.path.join(nexus_home, p) if p else nexus_home)
import launcher_setup
params = launcher_setup.NexusServer.read_parameters(db_dir)
srv = launcher_setup.NexusServer(params)
os.environ.update(srv.generate_environment())
os.environ["DJANGO_SETTINGS_MODULE"] = "ceireports.settings"
import django
django.setup()
from django.conf import settings
from django.contrib.auth.models import User, Group, Permission
sec = json.load(open(secrets_file, encoding="utf-8"))
out = {"engine": settings.DATABASES["default"]["ENGINE"], "secret_is_default": settings.SECRET_KEY.startswith("h1kuvl)j#"),
       "acls": bool(getattr(settings, "ENABLE_ACLS", False))}
nexus_group, _ = Group.objects.get_or_create(name="nexus")
if nexus_group.permissions.count() == 0:
    nexus_group.permissions.set(Permission.objects.all())
eng, _ = Group.objects.get_or_create(name="engineers")
a, _ = User.objects.get_or_create(username=admin_user)
a.is_superuser = a.is_staff = a.is_active = True
a.set_password(sec["admin_password"]); a.save(); nexus_group.user_set.add(a); eng.user_set.add(a)
s, _ = User.objects.get_or_create(username=service_user)
s.is_superuser = True; s.is_staff = False; s.is_active = True
s.set_password(sec["service_password"]); s.save(); eng.user_set.add(s)
n = User.objects.filter(username="nexus").first()
if n is not None:   # stock account with the published password 'cei': no usable password, inactive
    n.set_unusable_password(); n.is_active = False; n.save()
out["users"] = {u.username: {"super": u.is_superuser, "active": u.is_active, "groups": sorted(g.name for g in u.groups.all())}
                for u in User.objects.all().order_by("username")}
print("ACCOUNTS_JSON " + json.dumps(out))
'''


def adr_accounts(cfg: dict) -> dict:
    f = Path(cfg["base_dir"]) / "secrets" / "_accounts.py"
    f.write_text(ACCOUNTS_PY, encoding="utf-8")
    try:
        p = run([cfg["cpython"], str(f), cfg["nexus_home"], cfg["adr_db"], cfg["secrets_file"], cfg["admin_user"],
                 cfg["service_user"]], timeout=600)
    finally:
        f.unlink(missing_ok=True)
    m = re.search(r"ACCOUNTS_JSON (\{.*\})", p.stdout)
    if not m:
        raise RuntimeError("account set-up gave no result: " + p.stdout[-500:] + p.stderr[-500:])
    return json.loads(m.group(1))


def task_xml(cfg: dict, logon: bool) -> str:
    # pythonw = no console window. A visible console was closed by hand on 03-Dec 11:32 and took the server down.
    py = sys.executable if sys.executable.lower().endswith("pythonw.exe") else sys.executable[:-len("python.exe")] + "pythonw.exe"
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
    trig = (f"<Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT1M</Delay></LogonTrigger></Triggers>"
            if logon else "<Triggers/>")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>DFE-TECH ADR team server (PostgreSQL + ADR). Created by team_server_setup.py.</Description></RegistrationInfo>
  {trig}
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate><StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Enabled>true</Enabled><Hidden>true</Hidden>
  </Settings>
  <Actions Context="Author"><Exec><Command>{py}</Command>
    <Arguments>"{Path(__file__).resolve()}" serve --config "{cfg['_config_path']}"</Arguments>
    <WorkingDirectory>{HERE}</WorkingDirectory></Exec></Actions>
</Task>"""


def register_task(cfg: dict) -> dict:
    """Run the server from Task Scheduler (outside any terminal or tool process), and at logon if allowed."""
    out = {}
    f = Path(cfg["base_dir"]) / "team_server_task.xml"
    for logon in (True, False):
        f.write_text(task_xml(cfg, logon), encoding="utf-16")
        p = run(["schtasks", "/Create", "/TN", cfg["task_name"], "/XML", str(f), "/F"], check=False)
        if p.returncode == 0:
            out["task"] = "registered" + (" with logon trigger" if logon else " (no logon trigger: needs admin)")
            break
        out["task_error"] = (p.stderr or p.stdout).strip()[-200:]
    return out


def task_running(cfg: dict) -> bool:
    p = run(["schtasks", "/Query", "/TN", cfg["task_name"], "/FO", "CSV", "/NH"], check=False)
    return p.returncode == 0 and '"Running"' in p.stdout


def wait_task_stopped(cfg: dict, seconds: int = 240) -> None:
    """After `adr stop`: wait until the scheduled `serve` has finished (it stops PostgreSQL last)."""
    for _ in range(seconds // 3):
        if not task_running(cfg) and not pg_running(cfg):
            return
        time.sleep(3)
    raise RuntimeError("The server task did not stop in time; run `stop` again or end the task in Task Scheduler.")


def task_run(cfg: dict) -> None:
    if task_running(cfg):   # a second start would be ignored by Task Scheduler (MultipleInstancesPolicy IgnoreNew)
        wait_task_stopped(cfg)
    if not port_free(int(cfg["https_port"])) and not task_running(cfg):
        kill_stray_nginx(cfg)
    run(["schtasks", "/Run", "/TN", cfg["task_name"]])


def trusted_origins(cfg: dict) -> str:
    """Browsers send an Origin header on the login POST; Django (behind ADR's nginx) accepts only listed origins."""
    names = []
    for n in _names(cfg):
        names += [n, n.lower(), n.upper()] if not re.fullmatch(r"[0-9.]+", n) else [n]
    return ",".join(dict.fromkeys(f"https://{n}:{cfg['https_port']}" for n in names))


def stop_flag(cfg: dict) -> Path:
    return Path(cfg["base_dir"]) / "stop.flag"


def serve(cfg: dict) -> int:
    """Run by the scheduled task (pythonw, no console). Supervises PostgreSQL + ADR: if either dies without a `stop`
    request (stop.flag), both are restarted; at most 6 restarts per hour, then it gives up and logs why."""
    if sys.stdout is None or sys.stderr is None:            # pythonw: no console streams
        sys.stdout = sys.stderr = open(Path(cfg["base_dir"]) / "serve.log", "a", encoding="utf-8", buffering=1)
    os.environ["CEI_NEXUS_TRUSTED_ORIGINS"] = trusted_origins(cfg)   # the launcher passes its environment on
    stop_flag(cfg).unlink(missing_ok=True)
    restarts: list[float] = []
    rc = 0
    while True:
        log("serve: starting PostgreSQL + ADR")
        pg_start(cfg)
        if not port_free(int(cfg["https_port"])):
            kill_stray_nginx(cfg)
        logf = open(Path(cfg["base_dir"]) / "adr_launcher.log", "a", encoding="utf-8")
        proc = subprocess.Popen([cfg["launcher"], "start", "--db_directory", cfg["adr_db"]], stdin=subprocess.DEVNULL,
                                stdout=logf, stderr=logf, creationflags=NO_WINDOW)
        reason = ""
        while True:
            time.sleep(10)
            if stop_flag(cfg).exists():
                reason = "stop"; break
            if proc.poll() is not None:
                reason = f"ADR launcher exited ({proc.returncode})"; break
            if not pg_running(cfg):
                reason = "PostgreSQL stopped"; break
        if reason == "stop":
            try:
                proc.wait(timeout=240)          # `stop` asks the launcher to stop; give it time
            except subprocess.TimeoutExpired:
                proc.kill()
            rc = proc.returncode or 0
            pg_stop(cfg); kill_stray_nginx(cfg); logf.close()
            stop_flag(cfg).unlink(missing_ok=True)
            log("serve: stopped on request")
            return rc
        log(f"serve: {reason}; restarting")
        adr(cfg, "stop", check=False, timeout=300)
        try:
            proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            proc.kill()
        kill_stray_nginx(cfg); pg_stop(cfg); logf.close()
        now = time.time()
        restarts = [t for t in restarts if now - t < 3600] + [now]
        if len(restarts) > 6:
            log("serve: more than 6 restarts in an hour; giving up (see adr_launcher.log, postgres.log)")
            return 1
        time.sleep(15)


def wait_https(cfg: dict, seconds: int = 300) -> None:
    import requests
    url = f"https://127.0.0.1:{cfg['https_port']}/"
    for _ in range(seconds // 3):
        time.sleep(3)
        try:
            if requests.get(url, verify=False, timeout=5).status_code < 500:
                log(f"ADR answers on {url}")
                return
        except Exception:
            pass
    raise RuntimeError("ADR did not answer in time; see instance\\adr_launcher.log")


def kill_stray_nginx(cfg: dict) -> int:
    """After a stop: ADR's nginx can outlive its launcher (seen 03-Dec). Kill an nginx.exe still listening on OUR port."""
    if os.name != "nt":
        return 0
    ps = (f"$c = Get-NetTCPConnection -LocalPort {int(cfg['https_port'])} -State Listen -ErrorAction SilentlyContinue; "
          "$n = 0; foreach ($x in $c) { $p = Get-Process -Id $x.OwningProcess -ErrorAction SilentlyContinue; "
          "if ($p -and $p.Name -eq 'nginx') { Stop-Process -Id $p.Id -Force; $n++ } }; $n")
    p = run(["powershell", "-NoProfile", "-Command", ps], check=False, timeout=60)
    try:
        return int(p.stdout.strip().splitlines()[-1])
    except Exception:
        return 0


def adr_stop(cfg: dict) -> None:
    adr(cfg, "stop", check=False, timeout=300)
    log("ADR stop requested")


# ---------------------------------------------------------------- checks
def check(cfg: dict, sec: dict, crt: str) -> dict:
    import requests
    import urllib3
    base = f"https://{cfg['server_hostname']}:{cfg['https_port']}"
    out = {}
    verify = trust_file(cfg)
    try:
        r = requests.get(base + "/", verify=verify, timeout=30)
        out["https_verified"] = r.status_code
    except Exception as e:
        out["https_verified"] = f"FAILED: {type(e).__name__}"
    urllib3.disable_warnings()
    try:
        out["http_plain"] = requests.get(f"http://127.0.0.1:{cfg['https_port']}/", timeout=10).status_code
    except Exception as e:
        out["http_plain"] = f"refused ({type(e).__name__})"

    def login(user, pw):   # like a browser: Origin + Referer headers on the POST
        s = requests.Session(); s.verify = verify
        r = s.get(base + "/login/", timeout=30)
        tok = s.cookies.get("csrftoken") or ""
        r = s.post(base + "/login/", data={"username": user, "password": pw, "csrfmiddlewaretoken": tok, "next": "/"},
                   headers={"Referer": base + "/login/", "Origin": base}, timeout=30)
        ok = re.search(r"Hello,\s*" + re.escape(user) + r"\s*!", s.get(base + "/", timeout=30).text) is not None
        s.close(); return ok
    out["login_admin"] = login(cfg["admin_user"], sec["admin_password"])
    out["login_service"] = login(cfg["service_user"], sec["service_password"])
    out["login_nexus_cei_refused"] = not login("nexus", "cei")
    # the same browser-style login through every address users may type (Origin must be trusted)
    per_name = {}
    for n in _names(cfg):
        b2 = f"https://{n}:{cfg['https_port']}"
        try:
            s2 = requests.Session(); s2.verify = verify
            s2.get(b2 + "/login/", timeout=30)
            r2 = s2.post(b2 + "/login/", data={"username": cfg["service_user"], "password": sec["service_password"],
                                               "csrfmiddlewaretoken": s2.cookies.get("csrftoken") or "", "next": "/"},
                         headers={"Referer": b2 + "/login/", "Origin": b2}, timeout=30, allow_redirects=False)
            per_name[n] = r2.status_code      # 302 = signed in, 403 = CSRF/origin refused
            s2.close()
        except Exception as e:
            per_name[n] = type(e).__name__
    out["browser_login_by_name"] = per_name
    try:   # the ADR Python client, as the MCP tools will use it
        if not cfg["cert_file"]:
            os.environ["REQUESTS_CA_BUNDLE"] = str(trust_file(cfg))
        from ansys.dynamicreporting.core.utils import report_remote_server as rs
        srv = rs.Server(url=base, username=cfg["service_user"], password=sec["service_password"])
        srv.validate()
        out["client_acls_enabled"] = bool(srv.acls_enabled)
        out["client_api"] = srv.get_api_version().get("version")
    except Exception as e:
        out["client"] = f"{type(e).__name__}: {str(e)[:150]}"
    out["pg_listens_only_local"] = "listen_addresses = '127.0.0.1'" in Path(cfg["pg_data"], "postgresql.conf").read_text()
    out["secret_key_file_is_own"] = Path(cfg["adr_db"], "view_report.nexdb").read_text().strip() == sec["django_secret_key"]
    return out


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("op", choices=["setup", "start", "stop", "status", "check", "serve", "renew-cert", "set-password", "reinstall-task"])
    ap.add_argument("user", nargs="?", default="")
    ap.add_argument("--config", default=str(HERE / "team_server.json"))
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    Path(cfg["base_dir"]).mkdir(parents=True, exist_ok=True)
    if a.op == "stop":
        stop_flag(cfg).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        adr_stop(cfg)
        try:
            wait_task_stopped(cfg, 180)
        except RuntimeError:
            pass
        pg_stop(cfg)
        n = kill_stray_nginx(cfg)
        if n:
            log(f"stopped {n} leftover nginx process(es) on port {cfg['https_port']}")
        return 0
    sec = get_secrets(cfg)
    if a.op == "setup":
        pg_init(cfg, sec); pg_start(cfg); pg_role_db(cfg, sec)
        crt, key = make_cert(cfg)
        adr_create_and_configure(cfg, sec, crt, key)
        p = adr(cfg, "migrate", check=False, timeout=1800)
        if p.returncode != 0:
            raise RuntimeError("ADR migrate failed: " + (p.stdout + p.stderr)[-800:])
        log("ADR schema created in PostgreSQL")
        if not port_free(int(cfg["https_port"])):
            raise RuntimeError(f"Port {cfg['https_port']} is in use; set another https_port in team_server.json.")
        acc = adr_accounts(cfg)
        print(json.dumps({"accounts": acc}, indent=1))
        pg_stop(cfg)                      # from here on the scheduled task owns PostgreSQL and ADR
        t = register_task(cfg); print(json.dumps(t))
        task_run(cfg); wait_https(cfg)
        print(json.dumps({"check": check(cfg, sec, crt)}, indent=1))
        return 0
    crt = cfg["cert_file"] or str(Path(cfg["cert_dir"]) / "server.crt")
    if a.op == "serve":
        return serve(cfg)
    if a.op == "start":
        task_run(cfg); wait_https(cfg); return 0
    if a.op == "status":
        print(json.dumps({"postgres_running": pg_running(cfg), "adr_status": adr(cfg, "status", check=False).stdout[-600:]},
                         indent=1)); return 0
    if a.op == "check":
        print(json.dumps(check(cfg, sec, crt), indent=1)); return 0
    if a.op == "renew-cert":   # new server certificate (CA created if missing); ADR restarted to load it
        make_cert(cfg, force=True)
        stop_flag(cfg).write_text("renew-cert", encoding="utf-8")
        adr_stop(cfg); wait_task_stopped(cfg); task_run(cfg); wait_https(cfg)
        print(json.dumps(check(cfg, sec, crt), indent=1)); return 0
    if a.op == "reinstall-task":   # re-register the scheduled task (after a script update), then restart
        print(json.dumps(register_task(cfg))); task_run(cfg); wait_https(cfg)
        print(json.dumps(check(cfg, sec, crt), indent=1)); return 0
    if a.op == "set-password":
        set_password(cfg, a.user or cfg["admin_user"]); return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
