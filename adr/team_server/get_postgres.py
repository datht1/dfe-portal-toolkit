"""Download the official PostgreSQL 17 Windows x64 binaries (EDB) and check the published SHA-256. Unpacks to .\pgsql."""
import hashlib, os, sys, zipfile, requests, json
D = os.path.dirname(os.path.abspath(__file__))
NAME = "postgresql-17.12-2-windows-x64-binaries.zip"
URL = "https://get.enterprisedb.com/postgresql/" + NAME
res = {"file": NAME}
want = requests.get(URL + ".sha256", timeout=60).text.split()[0].strip().lower()
res["sha256_published"] = want
z = os.path.join(D, NAME)
if not os.path.exists(z):
    with requests.get(URL, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(z + ".part", "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    os.replace(z + ".part", z)
h = hashlib.sha256()
with open(z, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
res["sha256_file"] = h.hexdigest(); res["mb"] = round(os.path.getsize(z) / 1e6, 1)
res["match"] = res["sha256_file"] == want
if res["match"] and not os.path.exists(os.path.join(D, "pgsql", "bin", "pg_ctl.exe")):
    with zipfile.ZipFile(z) as zz:
        zz.extractall(D)
res["pg_ctl"] = os.path.exists(os.path.join(D, "pgsql", "bin", "pg_ctl.exe"))
print(json.dumps(res))
