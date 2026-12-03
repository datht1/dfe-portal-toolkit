#!/usr/bin/env python3
"""Upload a build's private cases (private/<slug>/**) to the R2 bucket bound as PRIVATE (key "<slug>/<path>").
Usage: python3 r2_sync.py --local|--remote <build folder> [--only slug]   (WRANGLER env, default "npx wrangler")
Never touches public/. Re-running uploads everything again (objects are overwritten)."""
import os, re, shlex, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
TYPES = {"html": "text/html; charset=utf-8", "js": "text/javascript", "css": "text/css", "json": "application/json", "png": "image/png",
         "jpg": "image/jpeg", "svg": "image/svg+xml", "mp4": "video/mp4", "wasm": "application/wasm", "woff2": "font/woff2",
         "woff": "font/woff", "ttf": "font/ttf", "ico": "image/x-icon", "cur": "image/x-icon", "gif": "image/gif", "txt": "text/plain"}
def main():
    a = sys.argv[1:]
    mode = "--remote" if "--remote" in a else "--local"
    only = a[a.index("--only") + 1] if "--only" in a else None
    build = Path([x for x in a if not x.startswith("--") and x != only][0]).resolve()
    bucket = re.search(r'bucket_name\s*=\s*"([^"]+)"', (build / "wrangler.toml").read_text()).group(1)
    priv = build / "private"
    files = [p for p in priv.rglob("*") if p.is_file() and (not only or p.relative_to(priv).parts[0] == only)]
    w = shlex.split(os.environ.get("WRANGLER", "npx wrangler"))
    def put(p):
        key = p.relative_to(priv).as_posix()
        ct = TYPES.get(p.suffix.lower().lstrip("."), "application/octet-stream")
        for attempt in range(4):           # the local emulator's SQLite can be busy; remote can time out
            r = subprocess.run(w + ["r2", "object", "put", f"{bucket}/{key}", "--file", str(p), "--content-type", ct, mode],
                               cwd=build, capture_output=True, text=True)
            if r.returncode == 0:
                break
            time.sleep(2 * (attempt + 1))
        return key, r.returncode, (r.stderr or "")[-200:]
    with ThreadPoolExecutor(6 if mode == "--remote" else 3) as ex:
        res = list(ex.map(put, files))
    bad = [r for r in res if r[1] != 0]
    print(f"{len(res) - len(bad)}/{len(res)} uploaded to {bucket} ({mode})")
    for k, _, e in bad[:10]: print("FAILED", k, e)
    sys.exit(1 if bad else 0)
if __name__ == "__main__":
    main()
