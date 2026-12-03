import http.client, json, re, os
H, P = "localhost", 8788; ORIG = f"http://{H}:{P}"; R = []
def req(method, path, cookie=None, body=None, origin=True, accept="text/html"):
    c = http.client.HTTPConnection(H, P, timeout=60); h = {"Accept": accept}
    if cookie: h["Cookie"] = cookie
    if body is not None:
        h["Content-Type"] = "application/json"
        if origin: h["Origin"] = ORIG
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse(); d = r.read(); c.close(); return r.status, {k.lower(): v for k, v in r.getheaders()}, d
def check(n, ok, info=""): ok = bool(ok); R.append(ok); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {info}"))
ADMIN_PW = {}
def apost(cookie, body, who="dfe_admin", origin=True):
    return req("POST", "/api/admin/users", cookie, body={**body, "admin_password": ADMIN_PW.get(who, "")}, origin=origin)
def pw(u): return open(os.path.expanduser(f"~/t4/pw_{u}.txt")).read().split("\n")[1]
def login(user, password):
    s, h, d = req("POST", "/api/login", body={"email": user, "password": password})
    m = re.match(r"(__Host-dfe_session=[^;]+)", h.get("set-cookie", "")); return s, (m.group(1) if m else None)
SALES, PRIV, PUB = "/cases/test-sales-case/", "/cases/test-private-case/", "/cases/drivaer-notchback-external-aero/"
# usernames log in
s, SA = login("dfe_sales", pw("dfe_sales")); check("U1 dfe_sales logs in by username", s == 200 and SA, s)
s, TE = login("DFE_Techs", pw("dfe_techs")); check("U2 username is case-insensitive", s == 200 and TE, s)
ADMIN_PW["dfe_admin"] = pw("dfe_admin"); s, AD = login("dfe_admin", pw("dfe_admin")); check("U3 dfe_admin logs in", s == 200 and AD, s)
# role access
s,_,_ = req("GET", SALES + "hero.jpg", SA, accept="*/*"); check("S1 sales sees sales case", s == 200, s)
s,_,_ = req("GET", PRIV + "hero.jpg", SA, accept="*/*"); check("S2 sales does NOT see testco case", s == 404, s)
s,_,_ = req("GET", PUB, SA); check("S3 sales sees public case", s == 200, s)
s,_,d = req("GET", "/api/cards", SA, accept="application/json"); check("S4 sales cards = sales case only", [c["slug"] for c in json.loads(d)["cards"]] == ["test-sales-case"], d)
s,_,d = req("GET", "/api/cards", TE, accept="application/json"); check("T1 techs see all private cards", sorted(c["slug"] for c in json.loads(d)["cards"]) == ["test-private-case", "test-sales-case"], d)
s,_,_ = req("GET", PRIV + "report/media/scene_01.avz", TE, accept="*/*"); check("T2 techs read private scene", s == 200, s)
s,_,d = req("GET", "/api/me", AD, accept="application/json"); check("A0 /api/me is_admin for admin", json.loads(d).get("is_admin") is True, d)
s,_,d = req("GET", "/api/me", TE, accept="application/json"); check("A0b techs not admin", json.loads(d).get("is_admin") is False, d)
# admin page guard
s,h,_ = req("GET", "/admin/"); check("G1 anonymous /admin/ -> login", s == 302 and "/login/" in h.get("location", ""), (s, h.get("location")))
s,_,_ = req("GET", "/admin/", TE); check("G2 techs /admin/ -> 404", s == 404, s)
s,_,_ = req("GET", "/admin/", SA); check("G3 sales /admin/ -> 404", s == 404, s)
s,h,d = req("GET", "/admin/", AD); check("G4 admin /admin/ 200 + CSP + no-store", s == 200 and b"admin-root" in d and "default-src" in h.get("content-security-policy","") and "no-store" in h.get("cache-control",""), (s, h))
for p in ["/admin", "/ADMIN/", "/admin/index.html", "//admin/", "/%61dmin/"]:
    st,_,d = req("GET", p, TE); check(f"G5 techs {p} not served", st != 200 or b"admin-root" not in d, st)
# admin API guard
s,_,_ = req("GET", "/api/admin/users", accept="application/json"); check("P1 anonymous API 404", s == 404, s)
s,_,_ = req("GET", "/api/admin/users", TE, accept="application/json"); check("P2 techs API 404", s == 404, s)
s,_,_ = req("POST", "/api/admin/users", TE, body={"action": "create", "login": "evil1", "groups": "*,admin", "admin_password": pw("dfe_techs")}); check("P3 techs cannot create", s == 404, s)
s,_,_ = apost(AD, {"action": "create", "login": "x1", "groups": "sales"}, origin=False); check("P4 admin POST without Origin 403", s == 403, s)
s,_,d = req("GET", "/api/admin/users", AD, accept="application/json"); j = json.loads(d)
check("P5 admin list has no hashes/salts", j["ok"] and "dfe_sales" in [u["login"] for u in j["users"]] and b"pw_hash" not in d and b"pw_salt" not in d, list(j)[:5])
# create / login / update / reset / disable / delete
s,_,d = apost(AD, {"action": "create", "login": "new.customer@acme.example", "name": "New <b>Customer</b>", "org": "ACME", "groups": "sales"}); j = json.loads(d)
check("C1 create returns one-time password", s == 200 and len(j.get("password","")) == 20, (s, d))
NEWPW = j.get("password")
s,_,_ = apost(AD, {"action": "create", "login": "new.customer@acme.example", "groups": "sales"}); check("C2 duplicate login 409", s == 409, s)
for bad in [{"login": "a", "groups": ""}, {"login": "bad login", "groups": ""}, {"login": "ok_name", "groups": "x y"}, {"login": "ok_name", "groups": "<script>"}]:
    s,_,_ = apost(AD, {"action": "create", **bad}); check(f"C3 rejects {bad}", s == 400, s)
s, NC = login("new.customer@acme.example", NEWPW); check("C4 new user logs in with the shown password", s == 200 and NC, s)
s,_,d = req("GET", "/api/admin/users", AD, accept="application/json"); u = [x for x in json.loads(d)["users"] if x["login"] == "new.customer@acme.example"][0]
check("C5 name sanitised (no < >)", "<" not in u["name"] and ">" not in u["name"], u["name"])
s,_,_ = req("GET", SALES + "hero.jpg", NC, accept="*/*"); check("C6 new sales user sees sales case", s == 200, s)
s,_,_ = apost(AD, {"action": "update", "login": "new.customer@acme.example", "groups": "testco"})
st,_,_ = req("GET", SALES + "hero.jpg", NC, accept="*/*"); check("C7 group change ends old session (session_ver)", s == 200 and st == 404, (s, st))
s,_,d = apost(AD, {"action": "reset", "login": "new.customer@acme.example"}); NEW2 = json.loads(d).get("password")
s1,_ = login("new.customer@acme.example", NEWPW); s2, NC2 = login("new.customer@acme.example", NEW2)
check("C8 reset: old password fails, new works", s == 200 and s1 == 401 and s2 == 200, (s, s1, s2))
s,_,_ = apost(AD, {"action": "update", "login": "new.customer@acme.example", "active": False})
st,_,_ = req("GET", PRIV + "hero.jpg", NC2, accept="*/*"); s3,_ = login("new.customer@acme.example", NEW2)
check("C9 disable ends session and blocks login", s == 200 and st == 404 and s3 == 401, (s, st, s3))
s,_,_ = apost(AD, {"action": "delete", "login": "new.customer@acme.example"}); check("C10 delete", s == 200, s)
s,_,_ = apost(AD, {"action": "delete", "login": "dfe_admin"}); check("C11 cannot delete self", s == 409, s)
s,_,_ = apost(AD, {"action": "update", "login": "dfe_admin", "groups": "*"}); check("C12 last admin cannot drop admin", s == 409, s)
s,_,_ = apost(AD, {"action": "update", "login": "dfe_admin", "active": False}); check("C13 last admin cannot disable self", s == 409, s)
s,_,_ = apost(AD, {"action": "update", "login": "nobody_here", "groups": "x"}); check("C14 unknown login 404", s == 404, s)
s,_,_ = apost(AD, {"action": "explode", "login": "dfe_sales"}); check("C15 unknown action 400", s == 400, s)
c = http.client.HTTPConnection(H, P, timeout=60); c.request("POST", "/api/admin/users", body="null", headers={"Content-Type": "application/json", "Origin": ORIG, "Cookie": AD}); r = c.getresponse(); r.read()
check("C16 null body 400", r.status == 400, r.status)
s,_,d = req("GET", "/api/admin/users", AD, accept="application/json"); acts = [l["action"] for l in json.loads(d)["log"]]
check("L1 audit log records actions", all(a in acts for a in ["create", "update", "reset-password", "delete"]), acts)
# ---- review 2 fixes
s,_,_ = req("POST", "/api/admin/users", AD, body={"action": "create", "login": "nopw_try", "groups": "*,admin"}); check("N2a admin POST without own password -> 403", s == 403, s)
s,_,_ = req("POST", "/api/admin/users", AD, body={"action": "create", "login": "nopw_try", "groups": "*,admin", "admin_password": "wrong-password-xx"}); check("N2b wrong own password -> 403", s == 403, s)
s,_,d = apost(AD, {"action": "update", "login": "dfe_sales", "active": "false"}); check("N7 string 'false' for active -> 400", s == 400, (s, d))
s,_,d = apost(AD, {"action": "create", "login": "temp.user", "groups": "sales"}); T1 = json.loads(d)["password"]
s, TC = login("temp.user", T1)
apost(AD, {"action": "delete", "login": "temp.user"})
s,_,d = apost(AD, {"action": "create", "login": "temp.user", "groups": "*"})
s2,_,d2 = req("GET", PRIV + "hero.jpg", TC, accept="*/*"); s3,_,d3 = req("GET", "/api/me", TC, accept="application/json")
check("N1 old cookie dead after delete + re-create (even with more rights)", s == 200 and s2 == 404 and json.loads(d3) == {"signed_in": False}, (s, s2, d3))
apost(AD, {"action": "delete", "login": "temp.user"})
# N3: two admins demote each other at the same moment -> at least one admin must remain
s,_,d = apost(AD, {"action": "create", "login": "admin2", "groups": "*,admin"}); ADMIN_PW["admin2"] = json.loads(d)["password"]
s, A2 = login("admin2", ADMIN_PW["admin2"])
import threading; out = {}
def t1(): out["a"] = apost(AD, {"action": "update", "login": "admin2", "groups": "*"})[0]
def t2(): out["b"] = apost(A2, {"action": "update", "login": "dfe_admin", "groups": "*"}, who="admin2")[0]
ths = [threading.Thread(target=t1), threading.Thread(target=t2)]; [t.start() for t in ths]; [t.join() for t in ths]
cnt = subprocess_count = None
import subprocess
r = subprocess.run([os.environ["WRANGLER"], "d1", "execute", "dfe-showcase", "--local", "--json", "--command",
    "SELECT COUNT(*) AS n FROM users WHERE active=1 AND (',' || groups || ',') LIKE '%,admin,%'"], cwd=os.path.expanduser("~/t4"), capture_output=True, text=True)
n = json.loads(r.stdout[r.stdout.index("["):])[0]["results"][0]["n"]
check("N3 concurrent mutual demotion leaves >= 1 admin", n >= 1, (out, n))
print("SUMMARY", sum(R), "/", len(R))
