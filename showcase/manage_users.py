#!/usr/bin/env python3
"""Manage showcase user accounts in Cloudflare D1 (through wrangler). Passwords are never printed or logged.

Run from a build folder (it holds wrangler.toml), or pass --dir. --local = local test DB, --remote = production.
  add-user EMAIL --name "Full Name" --org "Company" --groups g1,g2      (account without password = cannot sign in yet)
  set-password EMAIL            prompt twice (getpass)          | --generate FILE : random 20-char password written
                                                                   to FILE only (send it to the user, then delete FILE)
  set-groups EMAIL g1,g2        group "*" = every case
  disable EMAIL | enable EMAIL  disable also ends the user's sessions
  revoke EMAIL                  sign the user out everywhere (sessions are checked against session_ver)
  list                          email, name, org, groups, active, last login (no hashes)
  delete EMAIL --yes
Environment: WRANGLER (default "npx wrangler"), CLOUDFLARE_API_TOKEN for --remote.
"""
import argparse, getpass, hashlib, json, os, re, secrets, shlex, string, subprocess, sys, time
from pathlib import Path

ITER = None   # set in main(): PBKDF2_ITER env, else [vars] PBKDF2_ITER in the build's wrangler.toml, else 100000 (Workers max)
EMAIL = re.compile(r"^([a-z0-9][a-z0-9._-]{2,40}|[a-z0-9._%+'-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24})$")   # username or email (lower case)
GROUP = re.compile(r"^(\*|[a-z0-9][a-z0-9_-]{0,40})$")

def q(v):                          # SQL string literal (inputs are validated first; quotes doubled anyway)
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"

def d1(a, sql, read=False):
    toml = Path(a.dir) / "wrangler.toml"
    db = re.search(r'database_name\s*=\s*"([^"]+)"', toml.read_text()).group(1)
    # SQL goes through a private temp file, not the command line, so hashes never show in a process list (review F10)
    if read:                       # read-only queries carry no secrets: --command returns rows (remote --file does not)
        cmd = shlex.split(os.environ.get("WRANGLER", "npx wrangler")) + ["d1", "execute", db, "--remote" if a.remote else "--local", "--json", "--command", sql]
        p = subprocess.run(cmd, cwd=a.dir, capture_output=True, text=True)
        if p.returncode != 0:
            raise SystemExit("wrangler failed: " + (p.stderr or p.stdout)[-800:])
        out = json.loads(p.stdout[p.stdout.index("["):])
        return out[0].get("results", []) if out else []
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".sql")   # system temp (a.dir may forbid deletes)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(sql)
        cmd = shlex.split(os.environ.get("WRANGLER", "npx wrangler")) + ["d1", "execute", db, "--remote" if a.remote else "--local", "--json", "--file", tmp]
        if a.remote:
            cmd.insert(cmd.index("--json"), "-y")
        p = subprocess.run(cmd, cwd=a.dir, capture_output=True, text=True)
    finally:
        os.unlink(tmp)
    if p.returncode != 0:
        raise SystemExit("wrangler failed: " + (p.stderr or p.stdout)[-800:])
    try:
        out = json.loads(p.stdout[p.stdout.index("["):])
        return out[0].get("results", []) if out else []
    except ValueError:
        return []

def need_email(e):
    e = e.strip().lower()
    if not EMAIL.match(e): raise SystemExit(f"not a valid username or email: {e!r}")
    return e

def need_groups(s):
    gs = [g.strip() for g in s.split(",") if g.strip()]
    for g in gs:
        if not GROUP.match(g): raise SystemExit(f"bad group name {g!r} (a-z 0-9 _ -, or *)")
    return ",".join(dict.fromkeys(gs))

def hash_pw(pw):
    salt = secrets.token_hex(16)
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITER).hex(), salt

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".")
    g = ap.add_mutually_exclusive_group(required=True); g.add_argument("--local", action="store_true"); g.add_argument("--remote", action="store_true")
    ap.add_argument("op", choices=["add-user", "set-password", "set-groups", "disable", "enable", "revoke", "list", "delete", "sync-cases", "list-cases"])
    ap.add_argument("email", nargs="?"); ap.add_argument("value", nargs="?")
    ap.add_argument("--name", default=""); ap.add_argument("--org", default=""); ap.add_argument("--groups", default="")
    ap.add_argument("--generate", metavar="FILE"); ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    global ITER
    m = re.search(r'PBKDF2_ITER\s*=\s*"(\d+)"', (Path(a.dir) / "wrangler.toml").read_text()) if (Path(a.dir) / "wrangler.toml").exists() else None
    ITER = min(100000, max(10000, int(os.environ.get("PBKDF2_ITER") or (m.group(1) if m else "100000"))))
    now = int(time.time())
    if a.op == "list":
        rows = d1(a, "SELECT email, name, org, groups, active, last_login FROM users ORDER BY email", read=True)
        for r in rows:
            ll = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["last_login"])) if r.get("last_login") else "-"
            print(f'{r["email"]:<36} {r.get("name") or "":<24} {r.get("org") or "":<18} groups={r.get("groups") or "":<20} active={r["active"]} last={ll}')
        return
    if a.op == "sync-cases":       # private case -> groups rules from this build's catalog into D1 (review F4)
        cat = json.loads((Path(a.dir) / "functions" / "_lib" / "catalog.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
        priv = [c for c in cat["cases"] if not c["public"]]
        stmts = ["DELETE FROM case_access;"]
        for c in priv:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,80}", c["slug"]): raise SystemExit("bad slug in catalog")
            stmts.append(f"INSERT INTO case_access (slug, groups, users, updated_at) VALUES ({q(c['slug'])}, {q(need_groups(','.join(c['groups'])))}, "
                         f"{q(','.join(need_email(u) for u in c.get('users', [])))}, {now});")
        d1(a, "\n".join(stmts)); print(f"case_access synced: {len(priv)} private case(s)"); return
    if a.op == "list-cases":
        for r in d1(a, "SELECT slug, groups, users FROM case_access ORDER BY slug", read=True): print(f'{r["slug"]:<40} groups={r["groups"]} users={r["users"]}')
        return
    e = need_email(a.email or "")
    if a.op == "add-user":
        if len(a.name) > 100 or len(a.org) > 100: raise SystemExit("name/org too long")
        ver = secrets.randbelow(2**31) + 2      # random start: a re-created login never revives old cookies (review N1)
        d1(a, f"INSERT INTO users (email, name, org, groups, active, session_ver, created_at) VALUES ({q(e)}, {q(a.name)}, {q(a.org)}, {q(need_groups(a.groups))}, 1, {ver}, {now})")
        print(f"added {e} (no password yet: run set-password)")
    elif a.op == "set-password":
        if a.generate:
            alphabet = string.ascii_letters + string.digits + "-_.!@#"
            pw = "".join(secrets.choice(alphabet) for _ in range(20))
            fd = os.open(a.generate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # owner-only from the start (F10)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(f"{e}\n{pw}\n")
        else:
            g = d1(a, f"SELECT groups FROM users WHERE email = {q(e)}", read=True)
            if g and "admin" in (g[0].get("groups") or "").split(","):
                raise SystemExit("admin accounts get generated passwords only: use --generate FILE (review N5)")
            pw = getpass.getpass(f"New password for {e}: ")
            if pw != getpass.getpass("Repeat: "): raise SystemExit("passwords differ")
            if len(pw) < 12: raise SystemExit("use at least 12 characters")
        h, s = hash_pw(pw)
        if not d1(a, f"SELECT email FROM users WHERE email = {q(e)}", read=True): raise SystemExit(f"no such user {e}")
        d1(a, f"UPDATE users SET pw_hash = {q(h)}, pw_salt = {q(s)}, pw_iter = {ITER}, session_ver = session_ver + 1 WHERE email = {q(e)}")
        print(f"password set for {e}" + (f" (written to {a.generate})" if a.generate else ""))
    elif a.op == "set-groups":
        d1(a, f"UPDATE users SET groups = {q(need_groups(a.value or ''))} WHERE email = {q(e)}"); print("groups updated")
    elif a.op in ("disable", "enable"):
        d1(a, f"UPDATE users SET active = {0 if a.op == 'disable' else 1}, session_ver = session_ver + 1 WHERE email = {q(e)}"); print(a.op + "d", e)
    elif a.op == "revoke":
        d1(a, f"UPDATE users SET session_ver = session_ver + 1 WHERE email = {q(e)}"); print("sessions revoked for", e)
    elif a.op == "delete":
        if not a.yes: raise SystemExit("add --yes to delete")
        d1(a, f"DELETE FROM users WHERE email = {q(e)}"); print("deleted", e)

if __name__ == "__main__":
    main()
