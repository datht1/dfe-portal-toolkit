#!/usr/bin/env python3
"""Build the DFE-TECH public simulation showcase (static site for Cloudflare Pages).

Input : cases.json + one ANONYMOUS ADR HTML export per case (public items only, no category).
Output: site/  (index.html, cases/<slug>/index.html, cases/<slug>/report/..., _headers, robots.txt, sitemap.xml, 404.html)
Then  : validate(site) - Cloudflare limits (25 MiB per file, 20,000 files), private-marker scan, local links.
Usage : python3 build_showcase.py [--out <new folder>]   (default site_<date>_<time>; never overwrites)
"""
import base64, html, json, os, re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_FILE = 25 * 1024 * 1024          # Cloudflare Pages asset limit (25 MiB)
SAFE_FILE = int(24.5 * 1024 * 1024)  # keep a margin
MAX_FILES = 20000
# Anything matching these must not reach a public page (checked in every text file we write or modify).
PRIVATE = [r"visibility=internal", r"status=draft", r"customer=", r"\b[A-Za-z]:\\\\?(datht|Users|ccfd)",
           r"127\.0\.0\.1:36588", r"192\.168\.\d+\.\d+", r"\bws02\b", r"tail87b0f0", r"adr_service", r"dfe_admin",
           r"magic_token", r"csrfmiddlewaretoken", r"'visibility':", r'data-tags=']

CSS = """
:root{--ink:#1f2a24;--muted:#5f6b65;--line:#d9e2dc;--bg:#f6f8f7;--accent:#2e7d5b}
*{box-sizing:border-box}body{margin:0;font-family:'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;color:var(--ink);background:var(--bg);line-height:1.55}
a{color:var(--accent)}header.top{background:#fff;border-bottom:1px solid var(--line)}
.wrap{max-width:1200px;margin:0 auto;padding:0 20px}
.top .wrap{display:flex;align-items:center;justify-content:space-between;height:60px}
.brand{font-weight:700;color:var(--ink);text-decoration:none;font-size:18px}.brand span{color:var(--accent)}
.top nav a{margin-left:18px;text-decoration:none;color:var(--muted);font-size:15px}
.hero{padding:44px 0 18px}.hero h1{margin:0 0 8px;font-size:34px;line-height:1.2}.hero p{margin:0;color:var(--muted);font-size:17px;max-width:760px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:22px;padding:22px 0 50px}
.card{background:#fff;border:1px solid var(--line);border-radius:8px;overflow:hidden;text-decoration:none;color:inherit;display:flex;flex-direction:column;transition:box-shadow .15s}
.card:hover{box-shadow:0 6px 22px rgba(31,42,36,.12)}.card img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block;border-bottom:1px solid var(--line)}
.card .body{padding:16px 18px 18px}.card h2{font-size:19px;margin:0 0 8px;line-height:1.3}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.chip{font-size:12.5px;border:1px solid var(--line);border-radius:999px;padding:2px 10px;color:var(--muted);background:#fff}
.kpis{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0}.kpi{flex:1 1 170px;background:#fff;border:1px solid var(--line);border-top:4px solid var(--muted);border-radius:6px;padding:10px 14px}
.kpi b{display:block;font-size:26px;color:var(--muted);line-height:1.1}.kpi span{display:block;font-weight:600;margin-top:4px;font-size:14px}.kpi small{color:var(--muted)}
.card .kpis{gap:8px}.card .kpis .kpi{flex:1 1 0;min-width:0;padding:8px 10px}.card .kpi b{font-size:20px}.card .kpi span{font-size:12.5px;font-weight:500;color:var(--muted)}.card .kpi small{display:none}
.crumb{font-size:14px;color:var(--muted);padding-top:22px}.crumb a{color:var(--muted)}
.case h1{font-size:30px;margin:6px 0 6px;line-height:1.25}.case .lead{max-width:900px;color:#33403a;font-size:16.5px}
.actions{margin:16px 0 10px;display:flex;gap:12px;flex-wrap:wrap}
.btn{display:inline-block;padding:10px 18px;border-radius:6px;text-decoration:none;font-weight:600;font-size:15px}
.btn.primary{background:var(--accent);color:#fff}.btn.ghost{border:1px solid var(--line);color:var(--ink);background:#fff}
.hint{font-size:13.5px;color:var(--muted);margin:6px 0 10px}
.frame{background:#fff;border:1px solid var(--line);border-radius:8px;overflow:hidden;margin-bottom:40px}
.frame iframe{display:block;width:100%;height:82vh;min-height:620px;border:0}
footer{border-top:1px solid var(--line);background:#fff;color:var(--muted);font-size:14px}footer .wrap{padding:18px 20px}
@media(max-width:640px){.hero h1{font-size:26px}.case h1{font-size:24px}.top nav a{margin-left:10px}}
"""


def esc(s): return html.escape(str(s), quote=True)


def page(title, body, site, depth, desc=""):
    up = "../" * depth
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(desc or site['tagline'])}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc or site['tagline'])}">
<link rel="stylesheet" href="{up}assets/site.css"><link rel="icon" href="{up}assets/favicon.png"></head>
<body><header class="top"><div class="wrap"><a class="brand" href="{up}index.html">DFE-TECH <span>Simulation Showcase</span></a>
<nav><a href="{up}index.html">Cases</a><a href="{esc(site['company_url'])}">dfe-tech.com</a></nav></div></header>
{body}
<footer><div class="wrap">&copy; DFE-TECH. Results shown are from DFE-TECH simulation work; 3D views run in your browser.
 <a href="{esc(site['company_url'])}">{esc(site['contact_text'])}</a></div></footer></body></html>
"""


def kpi_html(kpis):
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><b>{esc(k["value"])}</b><span>{esc(k["label"])}</span><small>{esc(k.get("note",""))}</small></div>'
        for k in kpis) + "</div>"


def sanitize(s: str, redact: dict) -> tuple:
    """Remove ADR item tags (internal metadata) from the page and apply the case's redaction list."""
    n = {}
    s, n["data_tags_attrs"] = re.subn(r'\s*data-tags="[^"]*"', "", s)
    s, n["plot_tag_dicts"] = re.subn(r"tags:\s*\{[^{}]*\},", "tags: {},", s)
    for old, new in (redact or {}).items():
        k = s.count(old); s = s.replace(old, new); n[f"redact:{old[:40]}"] = k
    return s, n


def shrink_videos(d: Path) -> list:
    """Cloudflare Pages refuses files over 25 MiB: re-encode oversized mp4 (H.264, 1080p kept, faststart) in place."""
    import subprocess, tempfile
    done = []
    for v in d.rglob("*.mp4"):
        size = v.stat().st_size
        if size <= SAFE_FILE:
            continue
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v)],
                                   capture_output=True, text=True, check=True).stdout.strip())
        kbps = int(20 * 8 * 1024 * 1024 / dur / 1000)       # aim at ~20 MiB
        tmp = Path(tempfile.gettempdir()) / ("shrink_" + v.name)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps*1.2)}k", "-bufsize", f"{kbps*2}k", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-an", str(tmp)], check=True)
        v.write_bytes(tmp.read_bytes()); tmp.unlink()
        done.append((v.name, size, v.stat().st_size))
    return done


def process_report(src: Path, dst: Path, title: str, redact: dict | None = None) -> dict:
    """Copy one ADR export and move inline 3D scenes (data: URIs in ansys-nexus-viewer src) into media files."""
    shutil.copytree(src, dst)
    shrunk = shrink_videos(dst)
    idx = dst / "index.html"
    s = idx.read_text(encoding="utf-8", errors="strict")
    n = {"scenes": 0, "videos_reencoded": shrunk}

    def repl(m):
        ext = (m.group("ext") or "avz").lower()
        data = base64.b64decode(m.group("b64"))
        n["scenes"] += 1
        name = f"media/scene_{n['scenes']:02d}.{ext}"
        (dst / name).write_bytes(data)
        return m.group("pre") + f'src="{name}"'
    pat = re.compile(r'(?P<pre><ansys-nexus-viewer\s+src_ext="(?P<ext>[A-Za-z0-9]+)"[^>]*?)src="data:application/octet-stream;base64,(?P<b64>[A-Za-z0-9+/=]+)"', re.S)
    s = pat.sub(repl, s)
    s, n["sanitized"] = sanitize(s, redact)
    s = re.sub(r"<title>.*?</title>", f"<title>{esc(title)} | interactive report | DFE-TECH</title>", s, count=1, flags=re.S)
    idx.write_text(s, encoding="utf-8")
    return n


def build(out: Path) -> dict:
    cfg = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    site = cfg["site"]
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; build into a new folder (default: site_<date>_<time>)")
    (out / "assets").mkdir(parents=True)
    (out / "assets" / "site.css").write_text(CSS.strip() + "\n", encoding="utf-8")
    from PIL import Image
    cards, report = [], {}
    for c in cfg["cases"]:
        src = (HERE / c["export_dir"]).resolve()
        cdir = out / "cases" / c["slug"]
        info = process_report(src, cdir / "report", c["title"], c.get("redact"))
        im = Image.open(src / "media" / c["hero"]).convert("RGB")
        im.thumbnail((1280, 720)); im.save(cdir / "hero.jpg", quality=85, optimize=True)
        if not (out / "assets" / "favicon.png").exists() and (src / "media" / "favicon.png").exists():
            pass   # do not reuse the ADR/Ansys favicon; a DFE-TECH one is added below
        chips = '<div class="chips">' + "".join(f'<span class="chip">{esc(x)}</span>' for x in c["chips"]) + "</div>"
        body = f"""<main class="wrap case"><div class="crumb"><a href="../../index.html">Cases</a> / {esc(c['title'])}</div>
<h1>{esc(c['title'])}</h1>{chips}<p class="lead">{esc(c['summary'])}</p>{kpi_html(c['kpis'])}
<div class="actions"><a class="btn primary" href="report/index.html" target="_blank" rel="noopener">Open the full interactive report</a>
<a class="btn ghost" href="{esc(site['company_url'])}">{esc(site['contact_text'])}</a></div>
<p class="hint">3D view: click the picture to start it, then drag to rotate, scroll to zoom, right-drag to pan. The report below is fully interactive.</p>
<div class="frame"><iframe src="report/index.html" title="{esc(c['title'])} interactive report" loading="lazy"></iframe></div></main>"""
        (cdir / "index.html").write_text(page(f"{c['title']} | DFE-TECH", body, site, 2, c["summary"][:160]), encoding="utf-8")
        cards.append(f"""<a class="card" href="cases/{esc(c['slug'])}/index.html"><img src="cases/{esc(c['slug'])}/hero.jpg" alt="{esc(c['title'])}" loading="lazy">
<div class="body"><h2>{esc(c['title'])}</h2>{chips}{kpi_html(c['kpis'])}</div></a>""")
        report[c["slug"]] = info
    body = f"""<main class="wrap"><section class="hero"><h1>{esc(site['title'])}</h1><p>{esc(site['tagline'])}</p></section>
<section class="grid">{''.join(cards)}</section></main>"""
    (out / "index.html").write_text(page(site["title"], body, site, 0), encoding="utf-8")
    (out / "404.html").write_text(page("Page not found | DFE-TECH", '<main class="wrap"><section class="hero"><h1>Page not found</h1><p><a href="/">Back to the cases</a></p></section></main>', site, 0), encoding="utf-8")
    # small DFE-TECH favicon (green square with D)
    fav = Image.new("RGB", (64, 64), (46, 125, 91))
    try:
        from PIL import ImageDraw, ImageFont
        d = ImageDraw.Draw(fav); d.text((20, 12), "D", fill="white", font=ImageFont.load_default(size=40))
    except Exception:
        pass
    fav.save(out / "assets" / "favicon.png")
    base = site["base_url"].rstrip("/")
    urls = [base + "/"] + [f"{base}/cases/{c['slug']}/" for c in cfg["cases"]]
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    (out / "_headers").write_text("""/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  X-Frame-Options: SAMEORIGIN
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Strict-Transport-Security: max-age=31536000
/cases/*/report/media/*
  Cache-Control: public, max-age=604800
/cases/*/report/ansys252/*
  Cache-Control: public, max-age=2592000
""", encoding="utf-8")
    return report


def validate(out: Path, modified_text: list) -> dict:
    files = [p for p in out.rglob("*") if p.is_file()]
    big = [(str(p.relative_to(out)), p.stat().st_size) for p in files if p.stat().st_size > SAFE_FILE]
    res = {"files": len(files), "bytes": sum(p.stat().st_size for p in files), "too_big": big,
           "too_many_files": len(files) > MAX_FILES, "private_hits": [], "broken_links": [], "inline_scene_left": []}
    for p in modified_text:
        t = p.read_text(encoding="utf-8", errors="replace")
        for pat in PRIVATE:
            for m in re.finditer(pat, t, re.I):
                res["private_hits"].append((str(p.relative_to(out)), pat, t[max(0, m.start()-60):m.end()+60].replace("\n", " ")))
        if "base64," in t and re.search(r'<ansys-nexus-viewer[^>]*\bsrc="data:', t):
            res["inline_scene_left"].append(str(p.relative_to(out)))
        for ref in re.findall(r'(?:src|href)\s*=\s*["\']([^"\'#?]+)', t):
            if re.match(r"^(https?:|mailto:|data:|javascript:|//|\{|\$)", ref) or "{{" in ref or "+" in ref:
                continue
            tgt = (out / ref.lstrip("/")) if ref.startswith("/") else (p.parent / ref)
            if not tgt.exists():
                res["broken_links"].append((str(p.relative_to(out)), ref))
    res["ok"] = not (big or res["too_many_files"] or res["private_hits"] or res["broken_links"] or res["inline_scene_left"])
    return res


if __name__ == "__main__":
    import time
    out = HERE / (sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else time.strftime("site_%Y%m%d_%H%M%S"))
    rep = build(out)
    mod = [out / "index.html", out / "404.html"] + [p for p in (out / "cases").glob("*/index.html")] + \
          [p for p in (out / "cases").glob("*/report/index.html")]
    v = validate(out, mod)
    v["broken_links"] = v["broken_links"][:40]; v["private_hits"] = v["private_hits"][:40]
    print(json.dumps({"build": rep, "validate": v}, indent=1, ensure_ascii=False))
    sys.exit(0 if v["ok"] else 2)
