import http.client, json, sys, re, subprocess, os
H, P = "localhost", 8788
ORIG = f"http://{H}:{P}"
R = []
def req(method, path, cookie=None, body=None, origin=True, accept="text/html"):
    c = http.client.HTTPConnection(H, P, timeout=60)
    h = {"Accept": accept}
    if cookie: h["Cookie"] = cookie
    if body is not None:
        h["Content-Type"] = "application/json"
        if origin: h["Origin"] = ORIG
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, dict((k.lower(), v) for k, v in r.getheaders()), data
def check(name, cond, info=""):
    R.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {info}"))
def pw(u): return open(os.path.expanduser(f"~/t4/pw_{u}.txt")).read().split("\n")[1]
def login(email, u, origin=True):
    s, h, d = req("POST", "/api/login", body={"email": email, "password": pw(u)}, origin=origin)
    ck = h.get("set-cookie", "")
    m = re.match(r"(__Host-dfe_session=[^;]+)", ck)
    return s, (m.group(1) if m else None), ck, d
PUB, PRV = "/cases/drivaer-notchback-external-aero/", "/cases/test-private-case/"
# A anonymous
s,h,d = req("GET","/"); check("A1 landing 200, public card, no private", s==200 and b"drivaer-notchback" in d and b"test-private" not in d and b"TEST private" not in d, s)
for p in [PUB, PUB+"report/", PUB+"report/media/scene_01.avz", PUB+"hero.jpg"]:
    s,h,d = req("GET",p,accept="*/*"); check(f"A2 public {p[-28:]} 200", s==200, s)
s,h,d = req("GET",PRV); check("A3 private page -> 302 login", s==302 and h.get("location","").startswith("/login/?next="), (s,h.get("location")))
for p in ["report/media/scene_01.avz","hero.jpg","report/index.html","report/"]:
    s,h,d = req("GET",PRV+p,accept="*/*"); check(f"A4 private {p} -> no data", s in (302,404) and len(d)<20000 and b"nexus" not in d.lower(), (s,len(d)))
s,h,d = req("GET","/cases/no-such-case/"); check("A5 unknown case looks like private (302)", s==302, s)
for p in ["/cases/test-private-case", "/cases/TEST-PRIVATE-CASE/report/media/scene_01.avz", "/cases//test-private-case/report/media/scene_01.avz",
          "/cases/./test-private-case/report/media/scene_01.avz", "/cases/%74est-private-case/report/media/scene_01.avz",
          "/cases/test-private-case/report/../hero.jpg", "/cases/x/../test-private-case/hero.jpg", "/cases/test-private-case/index",
          "/cases%2Ftest-private-case/hero.jpg", "/cases/test-private-case%2Fhero.jpg", "/%63ases/test-private-case/hero.jpg",
          "/CASES/test-private-case/hero.jpg", "/assets/%2e%2e/cases/test-private-case/hero.jpg", "/assets/..%2fcases/test-private-case/hero.jpg",
          "/cases/test-private-case%252Fhero.jpg", "/cases/test-private-case/report/media/../../hero.jpg", "/private/test-private-case/hero.jpg",
          "/test-private-case/hero.jpg", "/cases/drivaer-notchback-external-aero/%2e%2e/test-private-case/hero.jpg", "/cases/drivaer-notchback-external-aero/../test-private-case/hero.jpg"]:
    # follow redirects (as a browser would) up to 3 hops, then require: no private bytes
    path=p; hops=0
    while True:
        s,h,d = req("GET",path,accept="*/*")
        if s in (301,302,307,308) and hops<3 and not h.get("location","").startswith("/login/"):
            path=h["location"]; hops+=1; continue
        break
    check(f"A6 trick {p} -> no private data", s!=200 and len(d)<20000, (s,len(d),path))
s,h,d = req("GET","/api/me",accept="application/json"); check("A7 /api/me anonymous", json.loads(d)=={"signed_in":False}, d)
s,h,d = req("GET","/api/cards",accept="application/json"); check("A8 /api/cards anonymous empty", json.loads(d)=={"cards":[]}, d)
for p in ["/sitemap.xml","/llms.txt","/robots.txt"]:
    s,h,d = req("GET",p,accept="*/*"); check(f"A9 {p} has no private case", s==200 and b"test-private" not in d, s)
# B login
s,ck,raw,d = login("alice@testco.example","alice",origin=False); check("B1 login without Origin -> 403", s==403 and not ck, s)
s,h,d = req("POST","/api/login",body={"email":"alice@testco.example","password":"wrong-password-123"}); check("B2 wrong password 401 generic", s==401 and b"Wrong email or password" in d, (s,d))
s,h,d = req("POST","/api/login",body={"email":"nobody@x.example","password":"whatever-123456"}); check("B3 unknown email same answer", s==401 and b"Wrong email or password" in d, (s,d))
s,A,raw,d = login("alice@testco.example","alice"); check("B4 alice login 200 + HttpOnly SameSite cookie", s==200 and A and "HttpOnly" in raw and "SameSite=Lax" in raw, (s,raw))
s,h,d = req("GET","/api/me",cookie=A,accept="application/json"); check("B5 /api/me alice", json.loads(d).get("name")=="alice", d)
s,h,d = req("GET","/api/cards",cookie=A,accept="application/json"); check("B6 alice cards include private", [c["slug"] for c in json.loads(d)["cards"]]==["test-private-case"], d)
s,h,d = req("GET",PRV,cookie=A); check("B7 alice private page 200 noindex no-store", s==200 and "no-store" in h.get("cache-control","") and "noindex" in h.get("x-robots-tag",""), (s,h.get("cache-control")))
s,h,d = req("GET",PRV+"report/media/scene_01.avz",cookie=A,accept="*/*"); check("B8 alice private scene 200 full", s==200 and len(d)==16712089, (s,len(d)))
# C bob other group
s,B,raw,d = login("bob@other.example","bob"); check("C1 bob login", s==200 and B, s)
s,h,d = req("GET",PRV,cookie=B); check("C2 bob private page 404", s==404, s)
s,h,d = req("GET",PRV+"report/media/scene_01.avz",cookie=B,accept="*/*"); check("C3 bob private scene 404", s==404, s)
s,h,d = req("GET","/api/cards",cookie=B,accept="application/json"); check("C4 bob cards empty", json.loads(d)["cards"]==[], d)
s,h,d = req("GET",PUB,cookie=B); check("C5 bob public 200", s==200, s)
# D staff
s,S,raw,d = login("staff@dfe.example","staff"); s2,h,d = req("GET",PRV+"hero.jpg",cookie=S,accept="*/*"); check("D1 staff (*) sees private", s==200 and s2==200, (s,s2))
# E disabled / revoke / tamper
s,X,raw,d = login("dave@testco.example","dave"); check("E1 disabled user cannot sign in", s==401 and not X, s)
forged = A[:-3] + ("AAA" if not A.endswith("AAA") else "BBB")
s,h,d = req("GET",PRV+"hero.jpg",cookie=forged,accept="*/*"); check("E2 tampered cookie rejected", s==404, s)
payload = A.split("=",1)[1].split(".")[0]
import base64; pj = json.loads(base64.urlsafe_b64decode(payload+"==")); pj["e"]="staff@dfe.example"
fake = "__Host-dfe_session=" + base64.urlsafe_b64encode(json.dumps(pj).encode()).decode().rstrip("=") + "." + A.split(".")[1]
s,h,d = req("GET",PRV+"hero.jpg",cookie=fake,accept="*/*"); check("E3 swapped email with old signature rejected", s==404, s)
subprocess.run(["python3", os.environ["MU"], "--local", "--dir", os.path.expanduser("~/t4"), "revoke", "alice@testco.example"], capture_output=True, env=os.environ)
s,h,d = req("GET",PRV+"hero.jpg",cookie=A,accept="*/*"); check("E4 revoked session rejected", s==404, s)
# G rate limit
for i in range(5): req("POST","/api/login",body={"email":"carol@testco.example","password":"bad-%d-xxxxxx"%i})
s,C,raw,d = login("carol@testco.example","carol"); check("G1 6th try locked (429) even with right password", s==429 and not C, (s,d))
# H logout
s,A2,raw,d = login("alice@testco.example","alice")
s,h,d = req("POST","/api/logout",cookie=A2,body={}); check("H1 logout clears cookie", s==200 and "Max-Age=0" in h.get("set-cookie",""), h.get("set-cookie"))
s,h,d = req("POST","/api/logout",cookie=A2,body={},origin=False); check("H2 logout without Origin 403", s==403, s)
# Range on private video (seeking) for alice (re-login: earlier session was revoked)
s,A3,raw,d = login("alice@testco.example","alice")
vid = [l for l in os.listdir(os.path.expanduser("~/t4/private/test-private-case/report/media")) if l.endswith("_movie.mp4")][0]
s,h,d = req("GET",PRV+"report/media/"+vid,cookie=A3,accept="*/*")
full=len(d); check("R1 private video full 200 for alice", s==200 and full>1000000 and h.get("content-type")=="video/mp4", (s,full,h.get("content-type")))
c = http.client.HTTPConnection(H,P,timeout=60); c.request("GET",PRV+"report/media/"+vid,headers={"Cookie":A3,"Range":"bytes=100-199"}); r=c.getresponse(); d=r.read()
check("R2 Range bytes=100-199 -> 206, 100 bytes, Content-Range", r.status==206 and len(d)==100 and r.getheader("Content-Range")==f"bytes 100-199/{full}", (r.status,len(d),r.getheader("Content-Range")))
c = http.client.HTTPConnection(H,P,timeout=60); c.request("GET",PRV+"report/media/"+vid,headers={"Range":"bytes=0-99"}); r=c.getresponse(); d=r.read()
check("R3 Range without login -> 404", r.status==404 and len(d)<20000, r.status)
s,h,d = req("GET",PRV+"report/",cookie=A3); check("R4 private report dir -> index.html (ADR page)", s==200 and b"ansys-nexus-viewer" in d and h.get("content-type","").startswith("text/html"), (s,len(d)))
s,h,d = req("GET",PRV+"report/media/scene_01.avz",cookie=A3,accept="*/*"); check("R5 private scene from R2 = 16712089 bytes", s==200 and len(d)==16712089, (s,len(d)))
# headers
s,h,d = req("GET","/"); check("I1 security headers on static", h.get("x-content-type-options")=="nosniff" and h.get("x-frame-options")=="SAMEORIGIN", h)
# ---- review fixes
import threading
s,h,d = req("GET","/cases/%0a/x",accept="*/*"); check("F6a control char path -> 404 not 500", s==404, s)
s,h,d = req("GET",PUB+"report/media/a%20b.png",accept="*/*"); check("F6b real %20 in name: no redirect loop", s in (404,200), s)
s,h,d = req("GET",PRV+"report/media/a%20b.png",cookie=None,accept="*/*"); check("F6c private %20 anonymous -> 404", s==404, s)
c = http.client.HTTPConnection(H,P,timeout=60); c.request("POST","/api/login",body="null",headers={"Content-Type":"application/json","Origin":ORIG}); r=c.getresponse(); r.read()
check("F7 null body -> 400", r.status==400, r.status)
s,E,raw,d = login("erin@testco.example","erin")
check("F12 cookie is __Host- + Secure + Path=/", E and E.startswith("__Host-dfe_session=") and "Secure" in raw and "Path=/" in raw, raw)
s,h,d = req("POST","/api/logout",cookie=E,body={}); s2,h2,d2 = req("GET",PRV+"hero.jpg",cookie=E,accept="*/*")
check("F5 copied cookie dead after logout", s==200 and s2==404, (s,s2))
s,E2,raw,d = login("erin@testco.example","erin")
subprocess.run(["python3", os.environ["MU"], "--local", "--dir", os.path.expanduser("~/t4"), "set-groups", "erin@testco.example", "other"], capture_output=True, env=os.environ)
s,h,d = req("GET",PRV+"hero.jpg",cookie=E2,accept="*/*"); check("F4a group removed in D1 -> access gone at once", s==404, s)
subprocess.run(["python3", os.environ["MU"], "--local", "--dir", os.path.expanduser("~/t4"), "set-groups", "erin@testco.example", "testco"], capture_output=True, env=os.environ)
s,h,d = req("GET",PRV+"hero.jpg",cookie=E2,accept="*/*"); check("F4b group back -> access back", s==200, s)
# case rule removed in D1 (as an old deployment would still have it in its catalog)
subprocess.run([os.environ["WRANGLER"],"d1","execute","dfe-showcase","--local","--command","UPDATE case_access SET groups='' WHERE slug='test-private-case'"], cwd=os.path.expanduser("~/t4"), capture_output=True)
s,h,d = req("GET",PRV+"hero.jpg",cookie=E2,accept="*/*"); check("F4c case rule emptied in D1 -> denied (catalog ignored)", s==404, s)
s,h,d = req("GET","/api/cards",cookie=E2,accept="application/json"); check("F4d cards follow D1 rule", json.loads(d)["cards"]==[], d)
subprocess.run(["python3", os.environ["MU"], "--local", "--dir", os.path.expanduser("~/t4"), "sync-cases"], capture_output=True, env=os.environ)
s,h,d = req("GET",PRV+"hero.jpg",cookie=E2,accept="*/*"); check("F4e sync-cases restores the rule", s==200, s)
# F2 parallel burst against one email: at most 5 password checks, rest 429, then the right password is locked out
res=[]
def hit(i):
    st,_,_ = req("POST","/api/login",body={"email":"bob@other.example","password":"wrong-%d-xxxxxx"%i}); res.append(st)
ts=[threading.Thread(target=hit,args=(i,)) for i in range(20)]; [t.start() for t in ts]; [t.join() for t in ts]
check("F2 burst of 20: <=5 got 401, rest 429", res.count(401)<=5 and res.count(429)>=15, sorted(res))
s,B2,raw,d = login("bob@other.example","bob"); check("F2b right password locked after burst", s==429 and not B2, s)
s,h,d = req("GET","/api/me",accept="application/json"); check("F9 nosniff + HSTS on /api", h.get("x-content-type-options")=="nosniff" and "max-age" in h.get("strict-transport-security",""), h)
s,h,d = req("GET",PRV,cookie=E2); check("F9b CSP on private case page", "default-src 'self'" in h.get("content-security-policy",""), h.get("content-security-policy"))
s,h,d = req("GET","/"); check("F9c CSP on landing (static _headers)", "default-src 'self'" in h.get("content-security-policy",""), h.get("content-security-policy"))
s,h,d = req("GET","/"); check("F8 JSON-LD has no raw '<' inside", all("<" not in blk for blk in re.findall(r'application/ld\+json">(.*?)</script>', d.decode())), "")
print("SUMMARY", sum(ok for _,ok in R), "/", len(R))
